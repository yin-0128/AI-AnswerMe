import { useLayoutEffect, useRef } from "react";
import type { Draft, Info } from "../api";
import { Icon } from "./Icon";
import { Menu } from "./Menu";

type Change = (change: Partial<Draft>) => void;

export const emptyDraft = (subject: string): Draft => ({
  question: "",
  background: "",
  earlier: "",
  figure: "",
  marks: null,
  subject,
});

export const detailCount = (draft: Draft) =>
  [draft.background, draft.earlier, draft.figure].filter((text) => text.trim()).length +
  (draft.marks === null ? 0 : 1);

/** The rough total, to warn before the app refuses it. */
export const draftLength = (draft: Draft) =>
  draft.question.length + draft.background.length + draft.earlier.length + draft.figure.length;

export function GrowingText(props: React.ComponentProps<"textarea">) {
  const own = useRef<HTMLTextAreaElement>(null);
  const ref = (props.ref as React.RefObject<HTMLTextAreaElement | null>) ?? own;
  useLayoutEffect(() => {
    const box = ref.current;
    if (!box) return;
    box.style.height = "auto";
    box.style.height = `${box.scrollHeight}px`;
  }, [props.value, ref]);
  return <textarea rows={1} {...props} ref={ref} />;
}

export function SubjectMenu({
  subjects,
  value,
  onChange,
}: {
  subjects: Info["subjects"];
  value: string;
  onChange: (id: string) => void;
}) {
  const name = subjects.find((s) => s.id === value)?.name ?? "All subjects";
  return (
    <Menu
      label={`Subject: ${name}`}
      className="pill"
      items={subjects.map((s) => ({
        label: s.name,
        checked: s.id === value,
        onSelect: () => onChange(s.id),
      }))}
    >
      {name}
      <Icon name="chevron" />
    </Menu>
  );
}

export function DetailFields({ draft, onChange }: { draft: Draft; onChange: Change }) {
  return (
    <div className="details">
      <label>
        Background
        <textarea
          value={draft.background}
          placeholder="The scenario or case before the question"
          onChange={(e) => onChange({ background: e.target.value })}
        />
      </label>
      <label>
        Earlier parts
        <textarea
          value={draft.earlier}
          placeholder={"(i) …\n(ii) …"}
          onChange={(e) => onChange({ earlier: e.target.value })}
        />
      </label>
      <label>
        Figure or table
        <textarea
          value={draft.figure}
          placeholder="Describe it, or type the values row by row"
          onChange={(e) => onChange({ figure: e.target.value })}
        />
      </label>
      <label>
        Marks
        <input
          type="number"
          min={0}
          max={100}
          step="any"
          value={draft.marks ?? ""}
          placeholder="Optional"
          onChange={(e) =>
            onChange({
              marks:
                e.target.value === ""
                  ? null
                  : Math.min(100, Math.max(0, Number(e.target.value) || 0)),
            })
          }
        />
      </label>
      <p>The assistant sees only what is typed. It cannot see your paper.</p>
    </div>
  );
}
