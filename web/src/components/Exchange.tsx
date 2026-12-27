import { type FormEvent, memo, useEffect, useMemo, useRef, useState } from "react";
import type { Draft, Info, Question } from "../api";
import { labelsIn } from "../markdown";
import { AnswerText } from "./AnswerText";
import { DetailFields, detailCount, draftLength, GrowingText, SubjectMenu } from "./Fields";
import { Icon } from "./Icon";

export interface Live {
  chatId: string;
  questionId: string;
  stage: "loading" | "searching" | "working";
  seconds: number;
  text: string;
}

export interface Actions {
  startEdit: (id: string | null) => void;
  saveEdit: (id: string, draft: Draft) => void;
  remove: (id: string) => void;
  retry: (id: string) => void;
  rate: (id: string, rating: Question["rating"], note: string) => void;
  cite: (id: string, label: string | null) => void;
}

interface Props {
  info: Info;
  question: Question;
  editing: boolean;
  live: Live | null; // this question is being answered here
  running: boolean; // being answered, perhaps started before the page was reloaded
  busy: boolean; // any answer is being written
  source: string | null | undefined; // the open slide; undefined when the panel is closed
  actions: Actions;
}

export const Exchange = memo(function Exchange(props: Props) {
  const { info, question, editing, live, running, busy, source, actions } = props;
  return (
    <article>
      {editing ? (
        <EditForm info={info} question={question} busy={busy} actions={actions} />
      ) : (
        <Asked info={info} question={question} actions={actions} />
      )}
      {!editing &&
        (running ? (
          <Writing live={live} />
        ) : (
          <Reply info={info} question={question} busy={busy} source={source} actions={actions} />
        ))}
    </article>
  );
});

function Asked({ info, question, actions }: Pick<Props, "info" | "question" | "actions">) {
  const [open, setOpen] = useState(false);
  const subject = info.subjects.find((s) => s.id === question.subject)?.name;
  const extras = [
    ["Background", question.background],
    ["Earlier parts", question.earlier],
    ["Figure or table", question.figure],
  ].filter(([, text]) => text);
  return (
    <div className="asked">
      <div className="bubble">
        <h2>{question.question}</h2>
        {extras.length > 0 && (
          <>
            <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
              {open ? "Hide details" : "Show details"}
            </button>
            {open &&
              extras.map(([name, text]) => (
                <p key={name}>
                  <small>{name}</small>
                  {text}
                </p>
              ))}
          </>
        )}
      </div>
      <div className="tools">
        <span>
          {subject}
          {question.marks !== null && ` · ${question.marks} marks`}
        </span>
        <button
          type="button"
          className="square-button"
          aria-label="Edit question"
          title="Edit"
          onClick={() => actions.startEdit(question.id)}
        >
          <Icon name="edit" />
        </button>
        <button
          type="button"
          className="square-button"
          aria-label="Delete question"
          title="Delete"
          onClick={() => actions.remove(question.id)}
        >
          <Icon name="trash" />
        </button>
      </div>
    </div>
  );
}

function EditForm({ info, question, busy, actions }: Omit<Props, "live" | "running" | "source" | "editing">) {
  const { background, earlier, figure, marks, subject } = question;
  const [draft, setDraft] = useState<Draft>({
    question: question.question,
    background,
    earlier,
    figure,
    marks,
    subject,
  });
  const [open, setOpen] = useState(detailCount(draft) > 0);
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    form.current?.scrollIntoView({ block: "nearest" });
  }, []);
  const change = (part: Partial<Draft>) => setDraft({ ...draft, ...part });
  const over = draftLength(draft) - info.max_chars;
  const canSave = !busy && draft.question.trim() !== "" && over <= 0;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (canSave) actions.saveEdit(question.id, draft);
  };
  return (
    <form
      ref={form}
      className="composer editing"
      onSubmit={submit}
      onKeyDown={(e) => e.key === "Escape" && actions.startEdit(null)}
    >
      <GrowingText
        autoFocus
        aria-label="Edit question"
        value={draft.question}
        onFocus={(e) => e.target.setSelectionRange(e.target.value.length, e.target.value.length)}
        onChange={(e) => change({ question: e.target.value })}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
        }}
      />
      {open && <DetailFields draft={draft} onChange={change} />}
      <div className="bar">
        <SubjectMenu
          subjects={info.subjects}
          value={draft.subject}
          onChange={(id) => change({ subject: id })}
        />
        <button type="button" className="pill" aria-expanded={open} onClick={() => setOpen(!open)}>
          <Icon name="plus" />
          Details
        </button>
        {over > 0 && <span className="over">{over.toLocaleString("en")} characters too long</span>}
        <span className="end">
          <button type="button" className="button" onClick={() => actions.startEdit(null)}>
            Cancel
          </button>
          <button className="button primary" disabled={!canSave}>
            Ask again
          </button>
        </span>
      </div>
    </form>
  );
}

const STAGES = {
  loading: "Loading your notes. This happens once after starting.",
  searching: "Searching your notes",
  working: "Working through the problem",
};

function Writing({ live }: { live: Live | null }) {
  const text = live?.text ?? "";
  const labels = useMemo(() => labelsIn(text), [text]);
  if (text) {
    return (
      <div className="reply writing">
        <AnswerText text={text} labels={labels} />
      </div>
    );
  }
  const stage = live?.stage ?? "searching";
  return (
    <div className="reply">
      <p className="status" role="status">
        <i />
        {live ? STAGES[stage] : "Still answering"}
        {stage === "working" && live!.seconds > 0 && <time>{live!.seconds} s</time>}
      </p>
      {stage === "working" && live!.seconds >= 8 && (
        <p className="quiet">Calculations and diagrams can take a few minutes.</p>
      )}
    </div>
  );
}

function Reply({ info, question, busy, source, actions }: Omit<Props, "live" | "running" | "editing">) {
  const { answer } = question;
  const labels = useMemo(() => answer?.cited.map((s) => s.label) ?? [], [answer]);
  const onCite = useMemo(
    () => (label: string) => actions.cite(question.id, label),
    [actions, question.id],
  );
  const notices = question.notices.map((text) => (
    <p key={text} className="notice">
      <Icon name="alert" />
      {text}
    </p>
  ));
  if (!answer) {
    return (
      <div className="reply">
        {notices}
        {question.error ? (
          <p className="notice error" role="alert">
            <Icon name="alert" />
            {question.error}
          </p>
        ) : (
          <p className="quiet">Stopped before the answer was finished.</p>
        )}
        <button
          type="button"
          className="button"
          disabled={busy}
          onClick={() => actions.retry(question.id)}
        >
          <Icon name="retry" />
          Try again
        </button>
      </div>
    );
  }
  const count = answer.cited.length;
  return (
    <div className="reply">
      {notices}
      {answer.insufficient && (
        <p className="notice">
          <Icon name="alert" />
          Your notes do not cover this fully. Check them, or ask your lecturer.
        </p>
      )}
      <AnswerText text={answer.text} labels={labels} active={source} onCite={onCite} />
      {answer.warnings.map((text) => (
        <p key={text} className="notice">
          <Icon name="alert" />
          {text}
        </p>
      ))}
      <div className="foot">
        <button
          type="button"
          className="pill"
          aria-expanded={source !== undefined}
          onClick={() => actions.cite(question.id, null)}
        >
          <Icon name="book" />
          {count ? `${count} source${count > 1 ? "s" : ""}` : "Slides searched"}
        </button>
        {info.ratings && <Rating question={question} actions={actions} />}
      </div>
      {info.ratings && question.rating === "down" && <Note question={question} actions={actions} />}
    </div>
  );
}

function Rating({ question, actions }: Pick<Props, "question" | "actions">) {
  const button = (value: "up" | "down", name: string) => (
    <button
      type="button"
      className="square-button"
      aria-label={name}
      title={name}
      aria-pressed={question.rating === value}
      onClick={() =>
        actions.rate(question.id, question.rating === value ? null : value, question.note)
      }
    >
      <Icon name={value} />
    </button>
  );
  return (
    <>
      {button("up", "Right answer")}
      {button("down", "Wrong answer")}
    </>
  );
}

function Note({ question, actions }: Pick<Props, "question" | "actions">) {
  const [note, setNote] = useState(question.note);
  const saved = note.trim() === question.note;
  const save = () => {
    if (!saved) actions.rate(question.id, "down", note.trim());
  };
  return (
    <label className="note">
      <input
        value={note}
        maxLength={500}
        aria-label="What was wrong?"
        placeholder="What was wrong? (optional, stays on this computer)"
        onChange={(e) => setNote(e.target.value)}
        onBlur={save}
        onKeyDown={(e) => e.key === "Enter" && save()}
      />
      {note && saved && <small role="status">Saved</small>}
    </label>
  );
}
