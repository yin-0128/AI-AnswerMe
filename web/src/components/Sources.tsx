import { useEffect, useMemo, useRef, useState } from "react";
import type { Answer, Source } from "../api";
import { type Block, readSlide } from "../slide";
import { Icon } from "./Icon";

interface Props {
  answer: Answer;
  active: string | null;
  onClose: () => void;
}

/** The slides behind one answer. */
export function Sources({ answer, active, onClose }: Props) {
  const panel = useRef<HTMLElement>(null);
  const first = answer.cited[0]?.label;
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  useEffect(() => {
    const label = active ?? first;
    setOpen(new Set(label ? [label] : []));
  }, [answer, active, first]);
  useEffect(() => {
    panel.current
      ?.querySelector(active ? `[data-label="${active}"]` : "header")
      ?.scrollIntoView({ block: active ? "start" : "nearest" });
  }, [active, answer]);
  const toggle = (label: string) =>
    setOpen((all) => {
      const next = new Set(all);
      if (!next.delete(label)) next.add(label);
      return next;
    });
  const slide = (source: Source, number?: number) => (
    <Slide
      key={source.label}
      source={source}
      number={number}
      active={active === source.label}
      open={open.has(source.label)}
      onToggle={() => toggle(source.label)}
    />
  );
  return (
    <aside ref={panel} className="sources" aria-label="Sources">
      <header>
        <h2>Sources</h2>
        <button type="button" className="square-button" aria-label="Close sources" onClick={onClose}>
          <Icon name="close" />
        </button>
      </header>
      <p className="quiet">
        {answer.cited.length
          ? "Check the answer against these slides."
          : "The answer does not point to any slide."}
      </p>
      {answer.cited.map((source, i) => slide(source, i + 1))}
      {answer.uncited.length > 0 && (
        <details>
          <summary>Searched but not used ({answer.uncited.length})</summary>
          {answer.uncited.map((source) => slide(source))}
        </details>
      )}
      <details>
        <summary>How this was answered</summary>
        <table>
          <thead>
            <tr>
              <th>Slide</th>
              <th>Match</th>
            </tr>
          </thead>
          <tbody>
            {answer.searched.map((row) => (
              <tr key={row.label}>
                <td>
                  {row.location}
                  {row.cited && <Icon name="check" />}
                </td>
                <td>{row.score}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {answer.facts.map((fact) => (
          <p key={fact}>{fact}</p>
        ))}
      </details>
    </aside>
  );
}

interface SlideProps {
  source: Source;
  number?: number;
  active: boolean;
  open: boolean;
  onToggle: () => void;
}

function Slide({ source, number, active, open, onToggle }: SlideProps) {
  const { title, parents, blocks } = useMemo(
    () => readSlide(source.heading, source.text, source.location),
    [source],
  );
  return (
    <section className="slide" data-label={source.label} data-active={active || undefined}>
      <h3>
        <button type="button" aria-expanded={open} onClick={onToggle}>
          {number && <span className="cite">{number}</span>}
          <span>
            {title || source.location}
            {title && <small>{source.location}</small>}
          </span>
          <Icon name="chevron" />
        </button>
      </h3>
      {open && (
        <div className="slide-text">
          {parents && <p className="under">{parents}</p>}
          {blocks.map((block, i) => (
            <Part key={i} block={block} />
          ))}
          {!blocks.length && <p className="under">This slide has only a title.</p>}
        </div>
      )}
    </section>
  );
}

function Part({ block }: { block: Block }) {
  switch (block.type) {
    case "lines":
      if (block.lines.length === 1) return <p>{block.lines[0]!.text}</p>;
      return (
        <ul>
          {block.lines.map((line, i) => (
            <li key={i} data-level={line.level || undefined}>
              {line.text}
            </li>
          ))}
        </ul>
      );
    case "table":
      return (
        <div className="table">
          <table>
            <tbody>
              {block.rows.map((row, i) => (
                <tr key={i}>
                  {row.map((cell, j) => (
                    <td key={j}>{cell}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case "code":
      return <pre>{block.text}</pre>;
    case "notes":
      return (
        <div className="aside">
          <h4>Lecturer's notes</h4>
          <p>{block.text}</p>
        </div>
      );
    case "figure":
      return (
        <div className="aside figure">
          <h4>Text in the figure</h4>
          <p>
            {block.lines.map((line, i) => (
              <span key={i}>{line} </span>
            ))}
          </p>
          <small>Read from the picture automatically, so words may be out of order.</small>
        </div>
      );
  }
}
