/**
 * Laying out a slide's text. The words are never changed: only the title (shown as the card's
 * name), bullet signs, table bars and the parser's own tags are replaced by formatting.
 */

export type Block =
  | { type: "lines"; lines: { text: string; level: number }[] }
  | { type: "table"; rows: string[][] }
  | { type: "code"; text: string }
  | { type: "figure"; lines: string[] } // read from a picture, so its order may be wrong
  | { type: "notes"; text: string };

export interface Slide {
  title: string;
  parents: string; // the headings above the title
  blocks: Block[];
}

const FIGURE = "[Figure text (OCR)]";
const NOTES = "[Speaker notes]";
const TABLE_ROW = /^\|.*\|$/;
const TABLE_RULE = /^\|[\s:|-]+\|$/;
const BULLET = /^(?:[·•●▪◦]\s*|[-–]\s+(?=\D))/;
const CODE = [
  /^\S+@\S+:\S*[#$]/, // Linux prompt
  /^(?:Router|Switch|R\d|S\d)\w*(?:\([\w-]+\))?[#>]/, // Cisco prompt
  /^[A-Z]:\\\S*>/, // Windows prompt
  /^#include\b/,
  /^[{}]+;?$/,
  /[=)\]]\s*\{$/,
  /[=(].*;$/,
];

const SENTENCE = /^[A-Z][a-z]+ [a-z]+ [a-z]+ /;

/** Commands that the parser put on one line go back on their own lines. */
const NEXT_COMMAND = / (?=(?:Router|Switch|R\d|S\d)\w*(?:\([\w-]+\))?[#>]|\S+@\S+:\S*[#$] )/g;

/** Which lines are code. Up to 4 short lines between two code lines belong to the program. */
function codeLines(lines: string[]): boolean[] {
  const code = lines.map((line) => {
    const text = line.trim();
    return !SENTENCE.test(text) && CODE.some((form) => form.test(text));
  });
  let last = -1;
  code.forEach((isCode, i) => {
    if (!isCode) return;
    const between = lines.slice(last + 1, i);
    const short = between.every((line) => line.length < 60 && !/[.|\]]$|^\s*[·•]/.test(line));
    if (last >= 0 && between.length <= 4 && short) code.fill(true, last, i);
    last = i;
  });
  return code;
}

/** Lines the slide wrapped in the middle of a sentence: "… sent to the" + "gateway". */
const UNFINISHED = /(?:,|\b(?:a|an|the|of|to|in|on|and|or|for|by|with|from|is|are|that))$/;
const continues = (before: string, line: string) =>
  UNFINISHED.test(before) && /^[a-z]/.test(line);

export function readSlide(heading: string, text: string, location: string): Slide {
  const lines = text.split("\n");
  const first = lines[0]?.trim() ?? "";
  const titled = first !== "" && heading.endsWith(first);
  if (titled) lines.shift();
  const parts = heading.split(" > ");
  const title = titled ? first : (parts.at(-1) ?? "");
  const parents = heading.slice(0, heading.length - title.length).replace(/ > $/, "");
  const page = /(\d+)$/.exec(location)?.[1];
  while (lines.length && ["", page].includes(lines.at(-1)!.trim())) lines.pop(); // page number

  const blocks: Block[] = [];
  let zone: "slide" | "figure" | "notes" = "slide";
  const code = codeLines(lines);
  for (const [i, raw] of lines.entries()) {
    let line = raw.trim();
    if (line === FIGURE) {
      zone = "figure";
      blocks.push({ type: "figure", lines: [] });
      continue;
    }
    if (line.startsWith(NOTES)) {
      zone = "notes";
      blocks.push({ type: "notes", text: "" });
      line = line.slice(NOTES.length).trim();
    }
    const last = blocks.at(-1);
    if (zone === "notes" && last?.type === "notes") {
      last.text += last.text ? `\n${line}` : line;
      continue;
    }
    if (!line) {
      if (code[i] && last?.type === "code") last.text += "\n";
      continue;
    }
    if (TABLE_ROW.test(line)) {
      if (TABLE_RULE.test(line) && line.includes("-")) continue;
      const row = line
        .slice(1, -1)
        .split("|")
        .map((cell) => cell.trim());
      if (last?.type === "table") last.rows.push(row);
      else blocks.push({ type: "table", rows: [row] });
    } else if (zone === "figure") {
      if (last?.type === "figure") last.lines.push(line);
      else blocks.push({ type: "figure", lines: [line] });
    } else if (code[i]) {
      const text = raw.trimEnd().replace(NEXT_COMMAND, "\n");
      if (last?.type === "code") last.text += `\n${text}`;
      else blocks.push({ type: "code", text });
    } else {
      const indent = raw.length - raw.trimStart().length;
      const item = { text: line.replace(BULLET, ""), level: Math.min(4, Math.floor(indent / 2)) };
      const before = last?.type === "lines" ? last.lines.at(-1) : undefined;
      if (before && continues(before.text, line)) before.text += ` ${line}`;
      else if (last?.type === "lines") last.lines.push(item);
      else blocks.push({ type: "lines", lines: [item] });
    }
  }
  return {
    title,
    parents,
    blocks: blocks.filter((b) => (b.type === "figure" ? b.lines.length : true)),
  };
}
