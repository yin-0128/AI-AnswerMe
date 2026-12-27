import { expect, test } from "vitest";
import { groupByDate } from "./dates";
import { labelsIn, normaliseMath } from "./markdown";

test("labels are numbered by first use, in every form the app accepts", () => {
  expect(labelsIn("a [S2] b [S1, S2] c [ s3 ] d [S] e [x]")).toEqual(["S2", "S1", "S3"]);
});

test("every way of writing a formula becomes the same one", () => {
  expect(normaliseMath(String.raw`\(x\) and \[y\] and $z+1$`)).toBe("$$x$$ and $$y$$ and $$z+1$$");
});

test("a formula on its own line is a block, even when written over several lines", () => {
  expect(normaliseMath("So:\n\\[ a\n = b \\]\nDone")).toBe("So:\n$$\na = b\n$$\nDone");
});

test("dollar signs that are not formulas, and code, are left alone", () => {
  for (const text of ["$HOME and $PATH", "costs $5 or $10", "`$a$`", "```\n$a$\n```"])
    expect(normaliseMath(text)).toBe(text);
});

test("chats are grouped by calendar day", () => {
  const now = new Date(2026, 11, 27, 0, 30);
  const chat = (day: number, hour: number) => ({
    id: `${day}`,
    title: "",
    updated: new Date(2026, 11, day, hour).toISOString(),
  });
  const groups = groupByDate([chat(27, 0), chat(26, 23), chat(20, 1), chat(19, 23)], now);
  expect(groups.map(([name, chats]) => [name, chats.map((c) => c.id)])).toEqual([
    ["Today", ["27"]],
    ["Yesterday", ["26"]],
    ["Previous 7 days", ["20"]],
    ["Older", ["19"]],
  ]);
});
