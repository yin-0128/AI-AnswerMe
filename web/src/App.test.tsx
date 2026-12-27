import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Question, StreamEvent } from "./api";
import { App } from "./App";

/** A stand-in for the local app: `emit` sends the next line of the running answer. */
let calls: { method: string; path: string; body: unknown }[];
let emit: (event: StreamEvent) => Promise<void>;
let finish: () => Promise<void>;
let refuse: { status: number; detail: string } | null;
let saved: Question[];

const head = { id: "c1", title: "Paging", updated: new Date().toISOString() };
const asked: Question = {
  id: "q1",
  question: "What is paging?",
  background: "",
  earlier: "",
  figure: "",
  marks: null,
  subject: "os",
  notices: [],
  answer: null,
  error: null,
  rating: null,
  note: "",
};
const slide = { label: "S2", location: "Lecture 4, slide 9", heading: "Paging", text: "Frames." };
const answered: Question = {
  ...asked,
  answer: {
    text: "Memory in frames [S2].",
    insufficient: false,
    warnings: [],
    seconds: 3,
    cited: [slide],
    uncited: [],
    facts: [],
    searched: [],
  },
};
const info = {
  subjects: [
    { id: "all", name: "All subjects" },
    { id: "os", name: "Operating Systems" },
  ],
  examples: [{ subject: "os", question: "Explain a deadlock." }],
  config: "test",
  ratings: true,
  max_chars: 100,
};

const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

function server(input: string, init: RequestInit = {}) {
  const path = input.replace("/api", "");
  const method = init.method ?? "GET";
  const body = init.body ? JSON.parse(init.body as string) : undefined;
  calls.push({ method, path, body });
  if (path === "/info") return reply(info);
  if (path === "/chats") return reply(saved.length ? [head] : []);
  if (method === "GET") return reply({ ...head, questions: saved, running: null });
  if (method === "DELETE" || path === "/stop") return new Response(null, { status: 204 });
  if (path.endsWith("/rating")) return reply({ ...answered, ...body });
  if (refuse) return reply({ detail: refuse.detail }, refuse.status);
  const pipe = new TransformStream<Uint8Array, Uint8Array>();
  const writer = pipe.writable.getWriter();
  const settle = () => act(() => new Promise((done) => setTimeout(done, 20)));
  emit = async (event) => {
    void writer.write(new TextEncoder().encode(`${JSON.stringify(event)}\n`));
    await settle();
  };
  finish = async () => {
    void writer.close();
    await settle();
  };
  return new Response(pipe.readable);
}

const sent = (method: string) => calls.filter((c) => c.method === method);
const box = () => screen.getByLabelText<HTMLTextAreaElement>("Your question");
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));

async function askPaging() {
  render(<App />);
  await screen.findByText("What are you studying?");
  fireEvent.change(box(), { target: { value: "What is paging?" } });
  fireEvent.keyDown(box(), { key: "Enter" });
  await waitFor(() => expect(sent("POST")).toHaveLength(1));
}

async function openSaved() {
  saved = [answered, { ...answered, id: "q2", question: "And a page fault?" }];
  history.replaceState(null, "", "/#c1");
  render(<App />);
  await screen.findByRole("heading", { name: "And a page fault?" });
}

beforeEach(() => {
  calls = [];
  saved = [];
  refuse = null;
  localStorage.clear();
  history.replaceState(null, "", "/");
  vi.stubGlobal("fetch", async (input: string, init?: RequestInit) => server(input, init));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

test("asking shows progress, the arriving answer, then its sources", async () => {
  await askPaging();
  expect(box().value).toBe("What is paging?"); // kept until the app accepts it
  await emit({ type: "started", chat: head, question: asked });
  expect(box().value).toBe("");
  expect(location.hash).toBe("#c1");
  screen.getByText("Searching your notes");
  await emit({ type: "text", text: "Memory in" });
  screen.getByText("Memory in");
  await emit({ type: "done", question: answered, saved: true });
  await finish();
  press("Show slide 1");
  screen.getByText("Lecture 4, slide 9");
  fireEvent.keyDown(screen.getByText("Lecture 4, slide 9"), { key: "Escape" });
  expect(screen.queryByText("Lecture 4, slide 9")).toBeNull();
});

test("a refused question stays in the box, with the reason", async () => {
  refuse = { status: 409, detail: "Another answer is being written." };
  await askPaging();
  await screen.findByText("Another answer is being written.");
  expect(box().value).toBe("What is paging?");
});

test("a stopped answer can be tried again", async () => {
  await askPaging();
  await emit({ type: "started", chat: head, question: asked });
  press("Stop");
  await waitFor(() => expect(calls.some((c) => c.path === "/stop")).toBe(true));
  await emit({ type: "done", question: asked, saved: true });
  await finish();
  press("Try again");
  await waitFor(() => expect(calls.at(-1)?.path).toBe("/chats/c1/questions/q1/retry"));
});

test("a question can be edited and asked again", async () => {
  await openSaved();
  fireEvent.click(screen.getAllByRole("button", { name: "Edit question" })[0]!);
  const edit = screen.getByRole("textbox", { name: "Edit question" });
  fireEvent.change(edit, { target: { value: "What is segmentation?" } });
  press("Ask again");
  await waitFor(() => expect(sent("PUT")).toHaveLength(1));
  expect(sent("PUT")[0]).toMatchObject({
    path: "/chats/c1/questions/q1",
    body: { question: "What is segmentation?", subject: "os" },
  });
});

test("a deleted question can be brought back, and is only deleted after the wait", async () => {
  await openSaved();
  vi.useFakeTimers();
  const remove = () => fireEvent.click(screen.getAllByRole("button", { name: "Delete question" })[0]!);
  remove();
  expect(screen.queryByRole("heading", { name: "What is paging?" })).toBeNull();
  press("Undo");
  screen.getByRole("heading", { name: "What is paging?" });
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(sent("DELETE")).toHaveLength(0);
  remove();
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(sent("DELETE").map((c) => c.path)).toEqual(["/chats/c1/questions/q1"]);
});

test("deleting the only question deletes its chat", async () => {
  await openSaved();
  vi.useFakeTimers();
  fireEvent.click(screen.getAllByRole("button", { name: "Delete question" })[0]!);
  press("Delete question");
  screen.getByText("What are you studying?");
  press("Undo"); // opens it again
  await act(() => vi.advanceTimersByTimeAsync(100));
  press("Delete question");
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(sent("DELETE").map((c) => c.path)).toEqual(["/chats/c1/questions/q1", "/chats/c1"]);
  screen.getByText("What are you studying?");
});

test("ratings are sent and shown", async () => {
  await openSaved();
  fireEvent.click(screen.getAllByRole("button", { name: "Wrong answer" })[0]!);
  await screen.findByLabelText("What was wrong?");
  expect(sent("PUT")[0]?.body).toEqual({ rating: "down", note: "" });
});

test("a question that is too long cannot be sent", async () => {
  render(<App />);
  await screen.findByText("What are you studying?");
  fireEvent.change(box(), { target: { value: "x".repeat(103) } });
  screen.getByText("3 characters too long");
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Send" }).disabled).toBe(true);
});

test("when the app is not running, the page says so and can reconnect", async () => {
  vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
  render(<App />);
  await screen.findByText("AI-ANSWERME is not running");
  vi.stubGlobal("fetch", async (input: string, init?: RequestInit) => server(input, init));
  press("Try again");
  await screen.findByText("What are you studying?");
});
