/** Preparing an answer for display: citation labels and formulas. */

interface Node {
  type: string;
  value?: string;
  children?: Node[];
  data?: Record<string, unknown>;
}

// [S1], and the grouped form [S1, S3]: the same forms as generation/citations.py
const CITATION = /\[\s*(S\d+(?:\s*[,;]\s*S\d+)*)\s*\]/gi;
const split = (group: string) => group.toUpperCase().split(/\s*[,;]\s*/);

/** Remark plugin: turn labels in normal text into <cite data-label>. Code is left alone. */
export function remarkCitations() {
  const cite = (text: string): Node[] => {
    const parts: Node[] = [];
    let end = 0;
    for (const match of text.matchAll(CITATION)) {
      if (match.index > end) parts.push({ type: "text", value: text.slice(end, match.index) });
      for (const label of split(match[1]!)) {
        parts.push({
          type: "citation",
          data: { hName: "cite", hProperties: { "data-label": label } },
          children: [{ type: "text", value: `[${label}]` }],
        });
      }
      end = match.index + match[0].length;
    }
    if (end < text.length) parts.push({ type: "text", value: text.slice(end) });
    return parts;
  };
  const walk = (node: Node) => {
    if (!node.children) return;
    node.children = node.children.flatMap((child) => {
      if (child.type === "text") return cite(child.value ?? "");
      walk(child);
      return [child];
    });
  };
  return walk;
}

/** Labels in the order they first appear, for numbering an answer that is still arriving. */
export function labelsIn(text: string): string[] {
  const all = [...text.matchAll(CITATION)].flatMap((m) => split(m[1]!));
  return [...new Set(all)];
}

const CODE = /(```[\s\S]*?(?:```|$)|`[^`\n]*`)/;
const formula = (_: string, tex: string) => `$$${tex.trim().replace(/\s*\n\s*/g, " ")}$$`;

/**
 * Write every formula as $$…$$ on one line, the only form the page treats as one. The model also
 * writes \(…\), \[…\] and $…$. A lone $ stays text, so "$HOME and $PATH" or prices are not
 * formulas. A formula alone on its line is set as a block.
 */
export function normaliseMath(text: string): string {
  return text
    .split(CODE)
    .map((part, i) =>
      i % 2
        ? part
        : part
            .replace(/\$\$([\s\S]+?)\$\$/g, formula)
            .replace(/\\\[([\s\S]+?)\\\]/g, formula)
            .replace(/\\\((.+?)\\\)/g, formula)
            .replace(/(?<![\\$\w])\$(?![\s$])([^$\n]*[^$\s\\])\$(?![\w$])/g, formula)
            .replace(
              /^([ \t]*)\$\$([^$\n]+)\$\$[ \t]*$/gm,
              (_, indent: string, tex: string) => `${indent}$$\n${indent}${tex}\n${indent}$$`,
            ),
    )
    .join("");
}
