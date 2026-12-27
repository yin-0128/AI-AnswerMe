import { expect, test } from "vitest";
import { readSlide } from "./slide";

const read = (text: string, heading = "OS > Title") => readSlide(heading, text, "Notes 02, slide 9");

test("the title is not repeated, and a page number at the end is left out", () => {
  expect(read("Title\nA process\n9")).toEqual({
    title: "Title",
    parents: "OS",
    blocks: [{ type: "lines", lines: [{ text: "A process", level: 0 }] }],
  });
});

test("bullets keep their levels, and a line broken inside a sentence is joined", () => {
  expect(read("Title\n• Process:\n  - Choose from the\noptions\n    Cost, -5").blocks).toEqual([
    {
      type: "lines",
      lines: [
        { text: "Process:", level: 0 },
        { text: "Choose from the options", level: 1 },
        { text: "Cost, -5", level: 2 },
      ],
    },
  ]);
});

test("a program stays in one piece, and commands get their own lines", () => {
  expect(read("Title\nint x = 1;\ndo\n  x++;\n} while (x);").blocks).toHaveLength(1);
  expect(read("Title\nR1(config)#int fa0/0 R1(config-if)#ip nat inside").blocks).toEqual([
    { type: "code", text: "R1(config)#int fa0/0\nR1(config-if)#ip nat inside" },
  ]);
});

test("tables, commands, notes and figure text are told apart", () => {
  const text = [
    "Title",
    "| A | B |",
    "|---|---|",
    "| 1 |  |",
    "Router(config)# ip route",
    "for (i = 0; i < n; i++) {",
    "[Speaker notes] First",
    "",
    "second",
    "[Figure text (OCR)]",
    "Ready",
  ].join("\n");
  expect(read(text).blocks).toEqual([
    { type: "table", rows: [["A", "B"], ["1", ""]] },
    { type: "code", text: "Router(config)# ip route\nfor (i = 0; i < n; i++) {" },
    { type: "notes", text: "First\n\nsecond" },
    { type: "figure", lines: ["Ready"] },
  ]);
});
