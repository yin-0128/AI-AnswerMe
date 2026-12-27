"""The student app's web API with a fake answerer (no Ollama, no corpus, no built page)."""

from __future__ import annotations

import json
import threading

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from ai_answerme.api.app import create_app  # noqa: E402
from ai_answerme.application.chat_service import Assistant, ChatService  # noqa: E402
from ai_answerme.domain.answer import EvidenceItem, GeneratedAnswer  # noqa: E402
from ai_answerme.generation.llm import GenerationError  # noqa: E402
from ai_answerme.observability.tracing import TraceWriter  # noqa: E402
from ai_answerme.storage.chats import ChatStore, MemoryChatStore  # noqa: E402

PORT = 8501
URL = f"http://127.0.0.1:{PORT}"
SUBJECTS = {"operating_systems": "Operating Systems"}


class FakeModel:
    """Streams like the worked route: reasoning, then the answer."""

    def __init__(self) -> None:
        self.down = False
        self.hold: threading.Event | None = None  # wait here after the first output
        self.started = threading.Event()
        self.calls: list[dict] = []

    def __call__(self, question, subject_id, marks, retrieval_query=None, on_stream=None):
        self.calls.append({"question": question, "subject": subject_id, "marks": marks})
        on_stream("thinking", "secret reasoning")
        on_stream("answer", "Answer to: ")
        self.started.set()
        while self.hold is not None and not self.hold.wait(0.01):
            on_stream("answer", ".")
        if self.down:
            raise GenerationError("Ollama request to http://127.0.0.1:11434 failed")
        item = EvidenceItem(
            label="S1",
            chunk_id="c1",
            subject_id="operating_systems",
            source_id="os_notes_02",
            pages=[9],
            location="operating_systems:os_notes_02 slide 9",
            text=f"Searched for: {retrieval_query}",
            retrieval_rank=1,
            retrieval_score=0.9,
        )
        return GeneratedAnswer(
            question=question,
            subject_id=subject_id,
            text=f"Answer to: {question} [S1] ![x](http://evil.example/p.png)",
            insufficient_evidence=False,
            cited_labels=["S1"],
            invalid_labels=[],
            evidence=[item],
            model={"name": "fake"},
            prompt_version="p",
            config_version="c",
            timing={"total_seconds": 1.0},
        )


@pytest.fixture
def model():
    return FakeModel()


@pytest.fixture
def closed():
    return []


@pytest.fixture
def client(model, closed, tmp_path):
    service = ChatService(
        lambda: Assistant(model, "retrieval-t"),
        SUBJECTS,
        ChatStore(tmp_path / "chats"),
        TraceWriter(tmp_path / "traces"),
    )
    app = create_app(
        service, port=PORT, config_version="test-config", close=lambda: closed.append(1)
    )
    with TestClient(app, base_url=URL, raise_server_exceptions=False) as c:
        yield c


def events(response) -> list[dict]:
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines()]


def ask(client, question="What is a PCB?", **body) -> tuple[dict, dict]:
    """(chat, question) after the answer is complete."""
    found = events(client.post("/api/questions", json={"question": question, **body}))
    assert found[0]["type"] == "started" and found[-1]["type"] == "done"
    return found[0]["chat"], found[-1]["question"]


# --- Asking ---


def test_answer_is_streamed_with_its_sources(client):
    response = client.post("/api/questions", json={"question": "What is a PCB?"})
    found = events(response)
    kinds = [e["type"] for e in found]
    assert kinds[0] == "started" and "text" in kinds and kinds[-1] == "done"
    assert "secret reasoning" not in response.text
    answer = found[-1]["question"]["answer"]
    assert answer["text"].startswith("Answer to: What is a PCB? [S1]")
    assert "http://evil.example" not in response.text  # threat model T13
    assert answer["cited"][0]["location"] == "Operating Systems notes 02, slide 9"
    assert found[-1]["saved"] is True


def test_details_reach_the_model_but_earlier_parts_not_the_search(client, model):
    _, question = ask(
        client,
        "Find X in Figure 1.",
        background="A shop.",
        earlier="(i) Name one.",
        figure="Two tills.",
        marks=5,
        subject="operating_systems",
    )
    assert model.calls == [
        {
            "question": "A shop.\nEarlier parts of this question:\n(i) Name one.\n"
            "Figure (as described): Two tills.\nFind X in Figure 1.",
            "subject": "operating_systems",
            "marks": 5,
        }
    ]
    assert question["answer"]["cited"][0]["text"] == (
        "Searched for: A shop.\nFigure (as described): Two tills.\nFind X in Figure 1."
    )
    assert question["notices"] == []


def test_question_naming_a_figure_without_details_is_flagged_but_answered(client):
    _, question = ask(client, "Based on Figure 1.1, find X.")
    assert "figure or table" in question["notices"][0] and question["answer"]


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"question": "  "}, 400),
        ({"question": "q" * 3000, "background": "b" * 3000}, 400),
        ({"question": "q" * 4001}, 422),
        ({"question": "q", "subject": "cooking"}, 400),
        ({"question": "q", "marks": -1}, 422),
        ({"question": "q", "extra": 1}, 422),
        ({"question": "q", "chat_id": "../../secret"}, 404),
        ({}, 422),
    ],
)
def test_bad_questions_are_refused_and_not_saved(client, body, status):
    response = client.post("/api/questions", json=body)
    assert response.status_code == status and response.json()["detail"]
    assert client.get("/api/chats").json() == []


def test_model_failure_is_plain_kept_and_can_be_tried_again(client, model, tmp_path):
    model.down = True
    chat, question = ask(client)
    assert "Ollama" in question["error"] and "127.0.0.1" not in question["error"]
    (path,) = (tmp_path / "traces").glob("*.jsonl")
    assert json.loads(path.read_text(encoding="utf-8"))["outcome"] == "error"
    model.down = False
    url = f"/api/chats/{chat['id']}/questions/{question['id']}/retry"
    assert events(client.post(url))[-1]["question"]["answer"]
    (saved,) = client.get(f"/api/chats/{chat['id']}").json()["questions"]
    assert saved["error"] is None and saved["answer"]


def test_failed_start_is_reported_and_tried_again(tmp_path, model):
    attempts = []

    def load():
        attempts.append(1)
        if len(attempts) == 1:
            raise GenerationError("Ollama request to http://127.0.0.1:11434 failed")
        return Assistant(model)

    service = ChatService(load, SUBJECTS, MemoryChatStore())
    boxes = {"question": "What is a PCB?"}
    assert "Ollama" in list(service.ask(None, boxes, None, "all"))[-1]["question"]["error"]
    assert list(service.ask(None, boxes, None, "all"))[-1]["question"]["answer"]
    list(service.ask(None, boxes, None, "all"))
    assert len(attempts) == 2  # loaded once


# --- Chats ---


def test_chats_can_be_read_renamed_and_deleted(client):
    chat, _ = ask(client)
    ask(client, "What is a thread?", chat_id=chat["id"])
    second, _ = ask(client, "What is a TCB?")
    assert [c["title"] for c in client.get("/api/chats").json()] == [
        "What is a TCB?",
        "What is a PCB?",
    ]
    url = f"/api/chats/{chat['id']}"
    assert [q["question"] for q in client.get(url).json()["questions"]] == [
        "What is a PCB?",
        "What is a thread?",
    ]
    assert client.patch(url, json={"title": " Week  3 "}).json()["title"] == "Week 3"
    assert client.patch(url, json={"title": " "}).status_code == 400
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    assert [c["id"] for c in client.get("/api/chats").json()] == [second["id"]]


def test_editing_replaces_only_that_question(client):
    chat, first = ask(client)
    _, second = ask(client, "What is a thread?", chat_id=chat["id"])
    url = f"/api/chats/{chat['id']}/questions/{first['id']}"
    edited = events(client.put(url, json={"question": "What is a TCB?"}))[-1]["question"]
    assert "What is a TCB?" in edited["answer"]["text"] and edited["id"] == first["id"]
    saved = client.get(f"/api/chats/{chat['id']}").json()["questions"]
    assert [q["question"] for q in saved] == ["What is a TCB?", "What is a thread?"]
    assert saved[1] == second


def test_deleting_the_last_question_deletes_the_chat(client):
    chat, first = ask(client)
    _, second = ask(client, "What is a thread?", chat_id=chat["id"])
    base = f"/api/chats/{chat['id']}"
    assert client.delete(f"{base}/questions/{first['id']}").status_code == 204
    assert [q["id"] for q in client.get(base).json()["questions"]] == [second["id"]]
    client.delete(f"{base}/questions/{second['id']}")
    assert client.get("/api/chats").json() == []


def test_rating_is_saved_with_the_chat_and_the_trace(client, tmp_path):
    chat, question = ask(client)
    url = f"/api/chats/{chat['id']}/questions/{question['id']}/rating"
    client.put(url, json={"rating": "down", "note": "Wrong slide"})
    (saved,) = client.get(f"/api/chats/{chat['id']}").json()["questions"]
    assert (saved["rating"], saved["note"]) == ("down", "Wrong slide")
    line = (tmp_path / "traces/feedback.jsonl").read_text(encoding="utf-8")
    assert json.loads(line)["note"] == "Wrong slide"
    assert client.put(url, json={"rating": None}).json()["rating"] is None
    assert client.put(url, json={"rating": "great"}).status_code == 422


def test_chat_saved_by_the_first_app_opens(client, tmp_path):
    """The file format is shared, so chats made before the web front end keep working."""
    turn = {
        "id": "t1",
        "boxes": {"question": "Q", "background": "", "earlier": "", "figure": ""},
        "marks": None,
        "subject": "all",
        "trace_id": "x",
        "notices": [],
        "view": {
            "text": "A [S1]",
            "cited": [
                {
                    "label": "S1",
                    "location": "os_notes_02 slide 9",
                    "heading": "H",
                    "excerpt": "e",
                    "text": "T",
                }
            ],
            "uncited": [],
            "insufficient": False,
            "warnings": [],
            "route": None,
            "seconds": 2.0,
        },
        "details": {
            "rows": [{"Label": "S1", "Slide": "s", "Rank": 1, "Score": "0.900", "Cited": "yes"}],
            "facts": ["f"],
        },
        "error": None,
        "rating": 0,
        "note": "n",
    }
    chat_id = "a" * 32
    head = {"version": 1, "id": chat_id, "title": "Old", "updated": "2026-12-27T10:00:00+00:00"}
    folder = tmp_path / "chats"
    folder.mkdir()
    text = json.dumps(head) + "\n" + json.dumps(turn) + "\n"
    (folder / f"{chat_id}.jsonl").write_text(text, encoding="utf-8")
    (question,) = client.get(f"/api/chats/{chat_id}").json()["questions"]
    assert question["rating"] == "down" and question["answer"]["searched"][0]["cited"]


# --- While an answer is being written ---


@pytest.fixture
def running(client, model):
    """An answer that keeps going until ``model.hold`` is set."""
    model.hold = threading.Event()
    result: list = []
    thread = threading.Thread(
        target=lambda: result.append(
            events(client.post("/api/questions", json={"question": "What is a PCB?"}))
        )
    )
    thread.start()
    assert model.started.wait(5)
    yield thread, result
    model.hold.set()
    thread.join(5)


def test_stop_ends_the_answer_and_keeps_the_question(client, running):
    thread, result = running
    (chat,) = client.get("/api/chats").json()
    assert client.get(f"/api/chats/{chat['id']}").json()["running"]
    assert client.post("/api/stop").status_code == 204
    thread.join(5)
    question = result[0][-1]["question"]
    assert question["answer"] is None and question["error"] is None
    after = client.get(f"/api/chats/{chat['id']}").json()
    assert after["running"] is None and len(after["questions"]) == 1


def test_second_question_is_refused_while_one_is_running(client, running):
    response = client.post("/api/questions", json={"question": "What is a thread?"})
    assert response.status_code == 409 and "still being written" in response.json()["detail"]
    assert len(client.get("/api/chats").json()) == 1


def test_asking_right_after_stop_waits_for_the_model(client, model, running):
    client.post("/api/stop")
    model.hold.set()
    assert ask(client, "What is a thread?")[1]["answer"]


def test_deleted_chat_does_not_come_back_when_its_answer_ends(client, running):
    (chat,) = client.get("/api/chats").json()
    client.delete(f"/api/chats/{chat['id']}")
    running[0].join(5)
    assert client.get("/api/chats").json() == []


# --- Safety ---


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "evil.example"},  # DNS rebinding
        {"Host": "127.0.0.1:9999"},
        {"Origin": "http://evil.example"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},  # another port on this computer
    ],
)
def test_requests_from_elsewhere_are_refused(client, headers):
    chat, _ = ask(client)
    assert client.get("/api/chats", headers=headers).status_code == 403
    assert client.delete(f"/api/chats/{chat['id']}", headers=headers).status_code == 403
    assert client.post("/api/close", headers=headers).status_code == 403
    assert len(client.get("/api/chats").json()) == 1


def test_requests_from_the_page_itself_are_accepted(client):
    headers = {"Origin": URL, "Sec-Fetch-Site": "same-origin"}
    assert client.post("/api/stop", headers=headers).status_code == 204


def test_large_requests_are_refused(client):
    response = client.post("/api/questions", content=b"x" * 70_000)
    assert response.status_code == 413


def test_security_headers_are_on_every_reply(client):
    for path in ("/api/info", "/api/chats/nothing"):
        headers = client.get(path).headers
        assert "default-src 'none'" in headers["content-security-policy"]
        assert "http" not in headers["content-security-policy"]
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["cache-control"] == "no-store"


def test_close_ends_the_program(client, closed):
    assert client.post("/api/close").status_code == 204
    assert closed == [1]


def test_unexpected_errors_show_no_details(client, monkeypatch):
    def broken(self):
        raise RuntimeError("C:/private/path")

    monkeypatch.setattr(ChatService, "chats", broken)
    response = client.get("/api/chats")
    assert response.status_code == 500 and "private" not in response.text


# --- The page and the starter ---


def test_page_is_served_and_nothing_outside_it(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("PAGE", encoding="utf-8")
    (dist / "assets/a.js").write_text("JS", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("SECRET", encoding="utf-8")
    service = ChatService(lambda: None, SUBJECTS, MemoryChatStore())
    app = create_app(service, port=PORT, config_version="c", dist=dist)
    with TestClient(app, base_url=URL) as c:
        assert c.get("/").text == "PAGE" and c.get("/assets/a.js").text == "JS"
        assert c.get("/api/nothing").status_code == 404
        for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/%2e%2e/%2e%2e/secret.txt"):
            assert "SECRET" not in c.get(path).text


def test_info_lists_subjects_and_hides_ratings_without_a_log():
    service = ChatService(lambda: None, SUBJECTS, MemoryChatStore())
    with TestClient(create_app(service, port=PORT, config_version="c"), base_url=URL) as c:
        info = c.get("/api/info").json()
    assert [s["name"] for s in info["subjects"]] == ["All subjects", "Operating Systems"]
    assert {e["subject"] for e in info["examples"]} == {"operating_systems"}
    assert info["ratings"] is False


def test_starter_arguments():
    from ai_answerme.api.__main__ import HOST, PROJECT_ROOT, parse_args

    assert HOST == "127.0.0.1"
    args = parse_args([])
    assert args.chat_dir == PROJECT_ROOT / "data/chats"
    assert args.trace_dir == PROJECT_ROOT / "data/traces"
    assert parse_args(["--chat-dir", "tmp/c"]).chat_dir == PROJECT_ROOT / "tmp/c"


def test_page_is_built_only_when_its_source_is_newer(tmp_path):
    import os

    from ai_answerme.api.__main__ import build_needed

    (tmp_path / "src").mkdir()
    source = tmp_path / "src/main.tsx"
    source.write_text("x", encoding="utf-8")
    assert build_needed(tmp_path)
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist/index.html").write_text("x", encoding="utf-8")
    os.utime(source, (1, 1))
    assert not build_needed(tmp_path)
    os.utime(source, (4e9, 4e9))
    assert build_needed(tmp_path)


def test_starter_listens_on_this_computer_only():
    """Threat model T12: the app has no login, so no option may expose it to the network."""
    from ai_answerme.api import __main__ as starter

    assert starter.HOST == "127.0.0.1"
    assert "host" not in vars(starter.parse_args([]))
