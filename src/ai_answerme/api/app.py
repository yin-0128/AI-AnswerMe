"""The web API (docs/design/web-frontend-plan.md §2) and the built page from ``web/dist``."""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from ai_answerme.api.guard import LocalOnly
from ai_answerme.application.chat_service import (
    ALL_SUBJECTS,
    DETAILS,
    MAX_NOTE_CHARS,
    MAX_QUESTION_CHARS,
    MAX_TITLE_CHARS,
    Busy,
    ChatError,
    ChatService,
    NotFound,
    NotSaved,
)

log = logging.getLogger("ai_answerme.api")

SHORT_NAMES = {
    "oosad": "OOSAD",
    "operating_systems": "Operating Systems",
    "tcpip_internetworking": "TCP/IP",
}
# General topics from the notes, not exam questions.
EXAMPLES = [
    ("operating_systems", "How does a process differ from a thread?"),
    ("tcpip_internetworking", "How does ARP find a MAC address?"),
    ("oosad", "When do use cases include or extend?"),
    ("operating_systems", "What four conditions are needed for deadlock?"),
    ("tcpip_internetworking", "Calculate four equal subnets of 192.168.10.0/24."),
    ("oosad", "What are the main ideas of object orientation?"),
]

Box = Annotated[str, Field(max_length=MAX_QUESTION_CHARS)]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuestionBody(_Body):
    question: Box
    background: Box = ""
    earlier: Box = ""
    figure: Box = ""
    marks: Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)] | None = None
    subject: Annotated[str, Field(max_length=64)] = ALL_SUBJECTS

    def boxes(self) -> dict[str, str]:
        return {k: getattr(self, k) for k in ("question", *DETAILS)}


class AskBody(QuestionBody):
    chat_id: Annotated[str, Field(max_length=64)] | None = None


class RenameBody(_Body):
    title: Annotated[str, Field(max_length=MAX_TITLE_CHARS)]


class RatingBody(_Body):
    rating: Literal["up", "down"] | None
    note: Annotated[str, Field(max_length=MAX_NOTE_CHARS)] = ""


def exit_soon() -> None:
    """End the program shortly after the reply has been sent. Nothing is lost: chats, traces and
    ratings are written and closed as they happen."""
    threading.Timer(0.5, os._exit, args=(0,)).start()


def _stream(events: Iterator[dict]) -> StreamingResponse:
    """One JSON object per line. If the page is closed, the answer is still finished and saved."""
    lines = (json.dumps(event, ensure_ascii=False) + "\n" for event in events)
    return StreamingResponse(lines, media_type="application/x-ndjson")


def create_app(
    service: ChatService,
    *,
    port: int,
    config_version: str,
    dist: Path | None = None,
    close: Callable[[], None] = exit_soon,
) -> FastAPI:
    # No generated API pages: they load scripts from outside.
    app = FastAPI(title="AI-ANSWERME", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(LocalOnly, port=port)

    @app.exception_handler(ChatError)
    def chat_error(_: Request, exc: ChatError) -> JSONResponse:
        status = {NotFound: 404, Busy: 409, NotSaved: 500}.get(type(exc), 400)
        return JSONResponse({"detail": str(exc)}, status_code=status)

    @app.exception_handler(RequestValidationError)
    def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        log.info("invalid request: %s", [(e["loc"], e["type"]) for e in exc.errors()])
        return JSONResponse(
            {"detail": "Something in this request is missing or too long."}, status_code=422
        )

    @app.exception_handler(Exception)
    def unexpected(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            {"detail": "Something went wrong. The details are in the application log."},
            status_code=500,
        )

    @app.get("/api/info")
    def info() -> dict:
        names = {sid: SHORT_NAMES.get(sid, title) for sid, title in service.subjects.items()}
        return {
            "app": "ai-answerme",
            "subjects": [
                {"id": ALL_SUBJECTS, "name": "All subjects"},
                *({"id": sid, "name": name} for sid, name in names.items()),
            ],
            "examples": [
                {"subject": sid, "question": q} for sid, q in EXAMPLES if sid in service.subjects
            ],
            "config": config_version,
            "ratings": service.writer is not None,
            "max_chars": MAX_QUESTION_CHARS,
        }

    @app.get("/api/chats")
    def chats() -> list[dict]:
        return service.chats()

    @app.get("/api/chats/{chat_id}")
    def chat(chat_id: str) -> dict:
        return service.chat(chat_id)

    @app.patch("/api/chats/{chat_id}")
    def rename(chat_id: str, body: RenameBody) -> dict:
        return service.rename(chat_id, body.title)

    @app.delete("/api/chats/{chat_id}", status_code=204)
    def delete_chat(chat_id: str) -> None:
        service.delete_chat(chat_id)

    @app.post("/api/questions")
    def ask(body: AskBody) -> StreamingResponse:
        return _stream(service.ask(body.chat_id, body.boxes(), body.marks, body.subject))

    @app.put("/api/chats/{chat_id}/questions/{question_id}")
    def edit(chat_id: str, question_id: str, body: QuestionBody) -> StreamingResponse:
        return _stream(service.edit(chat_id, question_id, body.boxes(), body.marks, body.subject))

    @app.post("/api/chats/{chat_id}/questions/{question_id}/retry")
    def retry(chat_id: str, question_id: str) -> StreamingResponse:
        return _stream(service.retry(chat_id, question_id))

    @app.delete("/api/chats/{chat_id}/questions/{question_id}", status_code=204)
    def delete_question(chat_id: str, question_id: str) -> None:
        service.delete_question(chat_id, question_id)

    @app.put("/api/chats/{chat_id}/questions/{question_id}/rating")
    def rate(chat_id: str, question_id: str, body: RatingBody) -> dict:
        return service.rate(chat_id, question_id, body.rating, body.note)

    @app.post("/api/stop", status_code=204)
    def stop() -> None:
        service.stop()

    @app.post("/api/close", status_code=204)
    def close_app() -> None:
        service.stop()
        close()

    if dist is not None:
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{name:path}", include_in_schema=False)
        def page(name: str):
            if name.startswith("api/"):
                return JSONResponse({"detail": "Not found."}, status_code=404)
            # Only the few files at the top of the build; anything else shows the page.
            files = {p.name: p for p in dist.iterdir() if p.is_file()}
            path = files.get(name, dist / "index.html")
            return FileResponse(path, headers={"Cache-Control": "no-cache"})

    return app
