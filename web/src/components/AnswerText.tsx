import "katex/dist/katex.min.css";
import { memo, useMemo } from "react";
import Markdown, { type Components } from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import { normaliseMath, remarkCitations } from "../markdown";

interface Props {
  text: string;
  labels: string[]; // numbered 1, 2, 3… in this order
  active?: string | null;
  onCite?: (label: string) => void; // absent while the answer is still arriving
}

/** The answer as formatted text. Raw HTML is never rendered, and links are shown as text. */
export const AnswerText = memo(function AnswerText({ text, labels, active, onCite }: Props) {
  const components = useMemo<Components>(
    () => ({
      a: ({ children }) => <>{children}</>,
      img: ({ alt }) => <>{alt}</>,
      table: ({ children }) => (
        <div className="table">
          <table>{children}</table>
        </div>
      ),
      cite: ({ node, children }) => {
        const label = String(node?.properties["data-label"] ?? node?.properties.dataLabel ?? "");
        const number = labels.indexOf(label) + 1;
        if (!number) return <>{children}</>; // a label the notes did not supply
        if (!onCite) return <span className="cite">{number}</span>;
        return (
          <button
            type="button"
            className="cite"
            aria-label={`Show slide ${number}`}
            aria-pressed={active === label}
            onClick={() => onCite(label)}
          >
            {number}
          </button>
        );
      },
    }),
    [labels, active, onCite],
  );
  return (
    <div className="prose">
      <Markdown
        skipHtml={false}
        remarkPlugins={[remarkGfm, [remarkMath, { singleDollarTextMath: false }], remarkCitations]}
        rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: "ignore", trust: false }]]}
        components={components}
      >
        {normaliseMath(text)}
      </Markdown>
    </div>
  );
});
