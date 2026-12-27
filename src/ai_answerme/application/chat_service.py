"""The student's chats: ask, edit, retry, stop, delete and rate (docs/design/web-frontend-plan.md).

The web API (``ai_answerme.api``) is a thin layer over this module. Each question is answered on
its own: the model does not see the other questions of a chat, as in the evaluation.

An answer is produced in a background thread, one at a time, because the graphics card holds one
answer model. The question is saved before it is answered, and the answer is saved when it is
ready even if the page was closed meanwhile.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field

from ai_answerme.application.presenter import (
    describe_error,
    friendly_location,
    neutralise_links,
    present,
    retrieval_details,
    safe_partial,
    short_label,
)
from ai_answerme.application.question_input import compose_question, missing_figure
from ai_answerme.domain.answer import GeneratedAnswer
from ai_answerme.observability.tracing import (
    TraceWriter,
    answer_trace,
    error_trace,
    new_trace_id,
)
from ai_answerme.storage.chats import Chat, ChatStore

log = logging.getLogger("ai_answerme.chat")

MAX_QUESTION_CHARS = 4000  # all question boxes together, so the prompt fits the model's context
MAX_TITLE_CHARS = 80
MAX_NOTE_CHARS = 500
ALL_SUBJECTS = "all"
DETAILS = ("background", "earlier", "figure")  # optional boxes beside the question
TEXT_REFRESH_SECONDS = 0.06  # send the growing answer at most this often
STOP_WAIT_SECONDS = 30.0  # a stopped answer ends at the model's next output

# (question, subject_id or None, marks or None, retrieval_query=, on_stream=) -> answer
AnswerFn = Callable[..., GeneratedAnswer]


@dataclass(frozen=True)
class Assistant:
    """What is ready once the notes and the search index are loaded."""

    answer: AnswerFn
    retrieval_version: str | None = None


class ChatError(Exception):
    """A request that cannot be carried out; the message is shown to the student."""


class NotFound(ChatError):
    pass


class Busy(ChatError):
    pass


class NotSaved(ChatError):
    pass


class _Stopped(BaseException):
    """Raised inside the model's output loop to end it. Not an ``Exception``, so no layer in
    between can mistake it for a failed answer."""


@dataclass
class Run:
    """One answer being produced. ``events`` ends with None."""

    chat_id: str
    question_id: str
    events: queue.SimpleQueue = field(default_factory=queue.SimpleQueue)
    stop: threading.Event = field(default_factory=threading.Event)
    finished: threading.Event = field(default_factory=threading.Event)


def _unanswered(boxes: dict[str, str], marks: float | None, subject: str) -> dict:
    return {
        "boxes": boxes,
        "marks": marks,
        "subject": subject,
        "trace_id": None,
        "notices": [],
        "view": None,
        "details": None,
        "error": None,
        "rating": None,
        "note": "",
    }


def _source_payload(source: dict) -> dict:
    return {
        "label": source["label"],
        "location": friendly_location(source["location"]),
        "heading": source["heading"],
        "text": source["text"],
    }


def question_payload(turn: dict) -> dict:
    """A saved question as the page shows it."""
    view, details = turn["view"], turn["details"]
    answer = None
    if view is not None:
        answer = {
            "text": view["text"],
            "insufficient": view["insufficient"],
            "warnings": view["warnings"],
            "seconds": view["seconds"],
            "cited": [_source_payload(s) for s in view["cited"]],
            "uncited": [_source_payload(s) for s in view["uncited"]],
            "facts": details["facts"] if details else [],
            "searched": [
                {
                    "label": r["Label"],
                    "location": friendly_location(r["Slide"]),
                    "score": r["Score"],
                    "cited": bool(r["Cited"]),
                }
                for r in (details["rows"] if details else [])
            ],
        }
    return {
        "id": turn["id"],
        **turn["boxes"],
        "marks": turn["marks"],
        "subject": turn["subject"],
        "notices": turn["notices"],
        "answer": answer,
        "error": turn["error"],
        "rating": {0: "down", 1: "up"}.get(turn["rating"]),
        "note": turn["note"],
    }


def chat_head(chat: Chat) -> dict:
    return {"id": chat.id, "title": chat.title, "updated": chat.updated}


class ChatService:
    def __init__(
        self,
        load: Callable[[], Assistant],
        subjects: dict[str, str],
        store: ChatStore,
        writer: TraceWriter | None = None,
    ) -> None:
        """``load`` is called once, on first use or by ``preload``; a failure (e.g. Ollama not
        running) is shown to the student and tried again with the next question."""
        self._load = load
        self._assistant: Assistant | None = None
        self._load_lock = threading.Lock()
        self.subjects = subjects
        self.store = store
        self.writer = writer
        self._lock = threading.RLock()  # chat files and ``_run``
        self._run: Run | None = None

    # --- Starting up ---

    def _ready(self) -> Assistant:
        with self._load_lock:
            if self._assistant is None:
                self._assistant = self._load()
            return self._assistant

    def preload(self) -> None:
        """Load in the background, so that the first question does not wait for it."""

        def work() -> None:
            try:
                self._ready()
            except Exception:  # reported when a question is asked
                log.warning("the assistant is not ready yet", exc_info=True)

        threading.Thread(target=work, daemon=True).start()

    # --- Chats ---

    def chats(self) -> list[dict]:
        return [chat_head(c) for c in self.store.list()]

    def _chat(self, chat_id: str) -> Chat:
        chat = self.store.load(chat_id)
        if chat is None:
            raise NotFound("This chat no longer exists.")
        return chat

    @staticmethod
    def _turn(chat: Chat, question_id: str) -> dict:
        for turn in chat.turns:
            if turn["id"] == question_id:
                return turn
        raise NotFound("This question no longer exists.")

    def _save(self, chat: Chat, touch: bool = True) -> None:
        if not self.store.save(chat, touch=touch):
            raise NotSaved("This chat could not be saved. Check that the disk is not full.")

    def chat(self, chat_id: str) -> dict:
        with self._lock:
            chat = self._chat(chat_id)
            run = self._run
            running = run.question_id if run is not None and run.chat_id == chat_id else None
        return {
            **chat_head(chat),
            "questions": [question_payload(t) for t in chat.turns],
            "running": running,
        }

    def rename(self, chat_id: str, title: str) -> dict:
        title = " ".join(title.split())[:MAX_TITLE_CHARS]
        if not title:
            raise ChatError("Please type a name.")
        with self._lock:
            chat = self._chat(chat_id)
            chat.title = title
            self._save(chat, touch=False)
            return chat_head(chat)

    def delete_chat(self, chat_id: str) -> None:
        with self._lock:
            self._stop_if(chat_id)
            if not self.store.delete(chat_id):
                raise NotSaved("The chat could not be deleted.")

    def delete_question(self, chat_id: str, question_id: str) -> None:
        """A chat without questions is deleted too."""
        with self._lock:
            chat = self._chat(chat_id)
            self._turn(chat, question_id)
            self._stop_if(chat_id, question_id)
            chat.turns = [t for t in chat.turns if t["id"] != question_id]
            if chat.turns:
                self._save(chat, touch=False)
            else:
                self.delete_chat(chat_id)

    def rate(self, chat_id: str, question_id: str, rating: str | None, note: str) -> dict:
        with self._lock:
            chat = self._chat(chat_id)
            turn = self._turn(chat, question_id)
            if self.writer is None or turn["trace_id"] is None:
                raise ChatError("This answer cannot be rated.")
            turn["rating"] = {"down": 0, "up": 1}.get(rating)
            turn["note"] = note.strip()[:MAX_NOTE_CHARS] if rating == "down" else ""
            if not self.writer.write_feedback(
                turn["trace_id"], turn["boxes"]["question"], rating, turn["note"]
            ):
                raise NotSaved("Your rating could not be saved.")
            self._save(chat, touch=False)
            return question_payload(turn)

    # --- Questions and answers ---

    def _checked(self, boxes: dict[str, str], subject: str) -> dict[str, str]:
        boxes = {k: (boxes.get(k) or "").strip() for k in ("question", *DETAILS)}
        if not boxes["question"]:
            raise ChatError("Please type a question.")
        if subject != ALL_SUBJECTS and subject not in self.subjects:
            raise ChatError("Please choose a subject from the list.")
        length = len(compose_question(**boxes).question)
        if length > MAX_QUESTION_CHARS:
            raise ChatError(
                f"The question and its details hold {length:,} characters in total. "
                f"Please shorten them to {MAX_QUESTION_CHARS:,} or fewer."
            )
        return boxes

    def ask(
        self, chat_id: str | None, boxes: dict[str, str], marks: float | None, subject: str
    ) -> Iterator[dict]:
        boxes = self._checked(boxes, subject)
        with self._free():
            if chat_id is None:
                chat = Chat(short_label(neutralise_links(boxes["question"])[0], MAX_TITLE_CHARS))
            else:
                chat = self._chat(chat_id)
            turn = {"id": new_trace_id(), **_unanswered(boxes, marks, subject)}
            chat.turns.append(turn)
            return self._start(chat, turn)

    def edit(
        self,
        chat_id: str,
        question_id: str,
        boxes: dict[str, str],
        marks: float | None,
        subject: str,
    ) -> Iterator[dict]:
        """Replace the question and answer it again. The chat's other questions stay as they are."""
        boxes = self._checked(boxes, subject)
        with self._free():
            chat = self._chat(chat_id)
            turn = self._turn(chat, question_id)
            turn.update(_unanswered(boxes, marks, subject))
            return self._start(chat, turn)

    def retry(self, chat_id: str, question_id: str) -> Iterator[dict]:
        with self._free():
            chat = self._chat(chat_id)
            turn = self._turn(chat, question_id)
            turn.update(_unanswered(turn["boxes"], turn["marks"], turn["subject"]))
            return self._start(chat, turn)

    def _free(self) -> threading.RLock:
        """Wait for a stopped answer to end; refuse while another one is being written."""
        run = self._run
        if run is not None and (not run.stop.is_set() or not run.finished.wait(STOP_WAIT_SECONDS)):
            raise Busy("Another answer is still being written. Stop it first, or wait.")
        return self._lock

    def _start(self, chat: Chat, turn: dict) -> Iterator[dict]:
        if self._run is not None:  # two requests at the same moment
            raise Busy("Another answer is still being written. Stop it first, or wait.")
        self._save(chat)
        run = Run(chat.id, turn["id"])
        run.events.put(
            {"type": "started", "chat": chat_head(chat), "question": question_payload(turn)}
        )
        self._run = run
        threading.Thread(target=self._work, args=(run, turn), daemon=True).start()
        return iter(run.events.get, None)

    def _work(self, run: Run, turn: dict) -> None:
        try:
            self._answer(run, turn)
        except _Stopped:
            pass  # the question stays without an answer and can be tried again
        except Exception:
            log.exception("could not finish an answer")
            turn["error"] = "Something went wrong. The details are in the application log."
        finally:
            saved = True
            with self._lock:
                self._run = None
                chat = self.store.load(run.chat_id)
                index = next(
                    (i for i, t in enumerate(chat.turns if chat else []) if t["id"] == turn["id"]),
                    None,
                )
                if index is not None:  # else deleted meanwhile: do not bring it back
                    chat.turns[index] = turn
                    saved = self.store.save(chat)
            run.events.put({"type": "done", "question": question_payload(turn), "saved": saved})
            run.events.put(None)
            run.finished.set()

    def _answer(self, run: Run, turn: dict) -> None:
        boxes = turn["boxes"]
        composed = compose_question(**boxes)
        if missing_figure(boxes["question"], boxes["background"], boxes["figure"]):
            turn["notices"] = [
                "Your question names a figure or table, which the assistant cannot see. If its "
                "details are not in your text, edit the question and add them under “Figure or "
                "table”."
            ]
        subject_id = None if turn["subject"] == ALL_SUBJECTS else turn["subject"]
        trace_id = new_trace_id()
        try:
            if self._assistant is None:
                run.events.put({"type": "status", "stage": "loading", "seconds": 0})
            assistant = self._ready()
            answer = assistant.answer(
                composed.question,
                subject_id,
                turn["marks"],
                retrieval_query=composed.search,
                on_stream=self._listener(run),
            )
        except Exception as exc:  # shown plainly; the full trace goes to the developer log
            log.exception("answering failed")
            if self.writer is not None:
                self.writer.write(
                    error_trace(composed.question, subject_id, exc, trace_id=trace_id)
                )
            turn["error"] = describe_error(exc)
            return
        trace = answer_trace(
            answer, trace_id=trace_id, retrieval_config_version=assistant.retrieval_version
        )
        written = self.writer.write(trace) if self.writer is not None else False
        turn["trace_id"] = trace_id
        turn["view"] = asdict(present(answer))
        turn["details"] = asdict(retrieval_details(answer, trace, trace_id if written else None))

    @staticmethod
    def _listener(run: Run) -> Callable[[str, str], None]:
        """Receives the model's output. Reasoning is reported only as seconds, never as text."""
        if run.stop.is_set():
            raise _Stopped
        run.events.put({"type": "status", "stage": "searching", "seconds": 0})
        started = time.monotonic()
        text = ""
        last_text = 0.0
        last_second = -1

        def on_stream(kind: str, piece: str) -> None:
            nonlocal text, last_text, last_second
            if run.stop.is_set():
                raise _Stopped
            now = time.monotonic()
            if kind == "thinking":
                second = int(now - started)
                if second != last_second:
                    last_second = second
                    run.events.put({"type": "status", "stage": "working", "seconds": second})
                return
            text += piece
            if now - last_text >= TEXT_REFRESH_SECONDS:
                last_text = now
                run.events.put({"type": "text", "text": safe_partial(text)})

        return on_stream

    def _stop_if(self, chat_id: str, question_id: str | None = None) -> None:
        run = self._run
        if run is not None and run.chat_id == chat_id and question_id in (None, run.question_id):
            run.stop.set()

    def stop(self) -> None:
        """Ask the running answer to end; it does so at the model's next output."""
        run = self._run
        if run is not None:
            run.stop.set()
