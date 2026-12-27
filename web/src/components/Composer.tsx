import { type FormEvent, type KeyboardEvent, type ReactNode, type RefObject, useState } from "react";
import type { Draft, Info } from "../api";
import { DetailFields, detailCount, draftLength, GrowingText, SubjectMenu } from "./Fields";
import { Icon } from "./Icon";

interface Props {
  info: Info;
  draft: Draft;
  onChange: (change: Partial<Draft>) => void;
  onSend: () => void;
  onStop: () => void;
  busy: boolean;
  stopping: boolean;
  inputRef: RefObject<HTMLTextAreaElement | null>;
  children?: ReactNode; // shown just above the box
}

export function Composer(props: Props) {
  const { info, draft, onChange, onSend, onStop, busy, stopping, inputRef } = props;
  const [open, setOpen] = useState(false);
  const details = detailCount(draft);
  const over = draftLength(draft) - info.max_chars;
  const canSend = !busy && draft.question.trim() !== "" && over <= 0;

  const send = () => {
    if (!canSend) return;
    setOpen(false);
    onSend();
  };
  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    send();
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send();
    }
  };

  return (
    <div className="dock">
      {props.children}
      <form className="composer" onSubmit={onSubmit}>
        <GrowingText
          ref={inputRef}
          autoFocus
          aria-label="Your question"
          placeholder="Ask about your lecture notes"
          value={draft.question}
          onChange={(e) => onChange({ question: e.target.value })}
          onKeyDown={onKeyDown}
        />
        {open && <DetailFields draft={draft} onChange={onChange} />}
        <div className="bar">
          <SubjectMenu
            subjects={info.subjects}
            value={draft.subject}
            onChange={(subject) => onChange({ subject })}
          />
          <button
            type="button"
            className="pill"
            aria-expanded={open}
            data-on={open || details > 0 || undefined}
            onClick={() => setOpen(!open)}
          >
            <Icon name="plus" />
            {details ? `${details} detail${details > 1 ? "s" : ""}` : "Add details"}
          </button>
          {over > 0 && (
            <span className="over" role="status">
              {over.toLocaleString("en")} characters too long
            </span>
          )}
          {busy ? (
            <button
              type="button"
              className="send"
              aria-label="Stop"
              title="Stop"
              disabled={stopping}
              onClick={onStop}
            >
              <span className="square" />
            </button>
          ) : (
            <button className="send" aria-label="Send" title="Send" disabled={!canSend}>
              <Icon name="send" />
            </button>
          )}
        </div>
      </form>
      <p className="hint">
        Each question is answered on its own, so write it in full. Check the slides, and every
        calculation.
      </p>
    </div>
  );
}
