import { useEffect, useRef } from "react";
import type { Answer, Source } from "../api";
import { Icon } from "./Icon";

interface Props {
  answer: Answer;
  active: string | null;
  onClose: () => void;
}

/** The slides behind one answer. */
export function Sources({ answer, active, onClose }: Props) {
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    panel.current
      ?.querySelector(active ? `[data-label="${active}"]` : "header")
      ?.scrollIntoView({ block: active ? "center" : "nearest" });
  }, [active, answer]);
  return (
    <aside ref={panel} className="sources" aria-label="Sources">
      <header>
        <h2>Sources</h2>
        <button type="button" className="square-button" aria-label="Close sources" onClick={onClose}>
          <Icon name="close" />
        </button>
      </header>
      {answer.cited.length ? (
        <p className="quiet">Check the answer against these slides.</p>
      ) : (
        <p className="quiet">The answer does not point to any slide.</p>
      )}
      {answer.cited.map((source, i) => (
        <Slide key={source.label} source={source} number={i + 1} active={active === source.label} />
      ))}
      {answer.uncited.length > 0 && (
        <details>
          <summary>Searched but not used ({answer.uncited.length})</summary>
          {answer.uncited.map((source) => (
            <Slide key={source.label} source={source} />
          ))}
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

function Slide({ source, number, active }: { source: Source; number?: number; active?: boolean }) {
  return (
    <section className="slide" data-label={source.label} data-active={active || undefined}>
      <h3>
        {number && <span className="cite">{number}</span>}
        {source.location}
      </h3>
      {source.heading && <small>{source.heading}</small>}
      <div>{source.text}</div>
    </section>
  );
}
