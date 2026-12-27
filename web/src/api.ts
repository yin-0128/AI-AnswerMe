/** The local API (src/ai_answerme/api/app.py). */

export interface Info {
  subjects: { id: string; name: string }[];
  examples: { subject: string; question: string }[];
  config: string;
  ratings: boolean;
  max_chars: number;
}

export interface ChatHead {
  id: string;
  title: string;
  updated: string;
}

export interface Source {
  label: string;
  location: string;
  heading: string;
  text: string;
}

export interface Answer {
  text: string;
  insufficient: boolean;
  warnings: string[];
  seconds: number | null;
  cited: Source[];
  uncited: Source[];
  facts: string[];
  searched: { label: string; location: string; score: string; cited: boolean }[];
}

/** What the student types. */
export interface Draft {
  question: string;
  background: string;
  earlier: string;
  figure: string;
  marks: number | null;
  subject: string;
}

export interface Question extends Draft {
  id: string;
  notices: string[];
  answer: Answer | null;
  error: string | null;
  rating: "up" | "down" | null;
  note: string;
}

export interface Chat extends ChatHead {
  questions: Question[];
  running: string | null;
}

export type StreamEvent =
  | { type: "started"; chat: ChatHead; question: Question }
  | { type: "status"; stage: "loading" | "searching" | "working"; seconds: number }
  | { type: "text"; text: string }
  | { type: "done"; question: Question; saved: boolean };

/** `status` 0 means the app itself could not be reached. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("The app is not responding.", 0);
  }
  if (response.ok) return response;
  const detail = await response.json().then(
    (reply: { detail?: unknown }) => reply.detail,
    () => null,
  );
  throw new ApiError(
    typeof detail === "string" ? detail : "Something went wrong.",
    response.status,
  );
}

const json = async <T>(method: string, path: string, body?: unknown) =>
  (await send(method, path, body)).json() as Promise<T>;

/** Read the answer as it arrives: one JSON object per line. */
async function stream(
  method: string,
  path: string,
  body: unknown,
  onEvent: (event: StreamEvent) => void,
): Promise<void> {
  const response = await send(method, path, body);
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  let last = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      const lines = (rest + value).split("\n");
      rest = lines.pop() ?? "";
      for (const line of lines) {
        const event = JSON.parse(line) as StreamEvent;
        last = event.type;
        onEvent(event);
      }
    }
  } catch {
    throw new ApiError("The connection to the app was lost.", 0);
  }
  if (last !== "done") throw new ApiError("The connection to the app was lost.", 0);
}

const question = (chat: string, id: string) => `/chats/${chat}/questions/${id}`;

export const api = {
  info: () => json<Info>("GET", "/info"),
  chats: () => json<ChatHead[]>("GET", "/chats"),
  chat: (id: string) => json<Chat>("GET", `/chats/${id}`),
  rename: (id: string, title: string) => json<ChatHead>("PATCH", `/chats/${id}`, { title }),
  deleteChat: (id: string) => send("DELETE", `/chats/${id}`),
  deleteQuestion: (chat: string, id: string) => send("DELETE", question(chat, id)),
  rate: (chat: string, id: string, rating: Question["rating"], note: string) =>
    json<Question>("PUT", `${question(chat, id)}/rating`, { rating, note }),
  ask: (chatId: string | null, draft: Draft, on: (e: StreamEvent) => void) =>
    stream("POST", "/questions", { ...draft, chat_id: chatId }, on),
  edit: (chat: string, id: string, draft: Draft, on: (e: StreamEvent) => void) =>
    stream("PUT", question(chat, id), draft, on),
  retry: (chat: string, id: string, on: (e: StreamEvent) => void) =>
    stream("POST", `${question(chat, id)}/retry`, undefined, on),
  stop: () => send("POST", "/stop"),
  close: () => send("POST", "/close"),
};
