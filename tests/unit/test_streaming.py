"""Streaming answers to the app (on_stream callback), no server."""

from __future__ import annotations

from ai_answerme.application.answering import QuestionAnswerer, RoutedAnswerer
from ai_answerme.generation.llm import GenerationResult
from ai_answerme.ui.presenter import streaming_view
from tests.unit.test_generation import CONFIG, FakeRetriever, _chunk
from tests.unit.test_llm_client import _fake_server
from tests.unit.test_routing import _router


def _chunks(*pieces):
    """Ollama stream lines: (kind, text) pieces, then a done chunk."""
    lines = []
    for kind, text in pieces:
        key = "thinking" if kind == "thinking" else "content"
        lines.append({"message": {key: text}, "done": False})
    lines.append(
        {
            "message": {"content": ""},
            "done": True,
            "eval_count": 3,
            "eval_duration": 100_000_000,
            "prompt_eval_count": 50,
            "done_reason": "stop",
        }
    )
    return lines


def test_ollama_chat_reports_thinking_and_answer_pieces(monkeypatch):
    from ai_answerme.generation.llm import OllamaChat

    _fake_server(
        monkeypatch,
        [
            _chunks(
                ("thinking", "hmm "), ("thinking", "ok"), ("answer", "A PCB "), ("answer", "[S1]")
            )
        ],
    )
    events = []
    result = OllamaChat("m", think=True).generate(
        [{"role": "user", "content": "q"}], on_stream=lambda kind, text: events.append((kind, text))
    )
    assert events == [
        ("thinking", "hmm "),
        ("thinking", "ok"),
        ("answer", "A PCB "),
        ("answer", "[S1]"),
    ]
    assert result.text == "A PCB [S1]"  # thinking never enters the answer text


def test_without_a_callback_the_result_is_unchanged(monkeypatch):
    from ai_answerme.generation.llm import OllamaChat

    _fake_server(monkeypatch, [_chunks(("answer", "A PCB "), ("answer", "[S1]"))])
    result = OllamaChat("m").generate([{"role": "user", "content": "q"}])
    assert result.text == "A PCB [S1]"


class StreamingGenerator:
    """Fake answer model that streams its reply in two pieces when asked to."""

    def __init__(self, reply: str):
        self.reply = reply
        self.streamed = False

    def generate(self, messages, on_stream=None):
        if on_stream is not None:
            self.streamed = True
            half = len(self.reply) // 2
            on_stream("answer", self.reply[:half])
            on_stream("answer", self.reply[half:])
        return GenerationResult(self.reply, {"total_seconds": 0.1, "done_reason": "stop"})

    def model_info(self):
        return {"model": "fake"}


def test_answerer_passes_the_callback_to_the_answer_model():
    gen = StreamingGenerator("A PCB stores state [S1].")
    answerer = QuestionAnswerer(FakeRetriever([_chunk(1)]), gen, CONFIG, {})
    pieces = []
    answer = answerer.answer("What is a PCB?", on_stream=lambda k, t: pieces.append(t))
    assert "".join(pieces) == "A PCB stores state [S1]."
    assert answer.text == "A PCB stores state [S1]."


def test_answerer_without_callback_calls_generate_with_messages_only():
    gen = StreamingGenerator("A [S1]")
    QuestionAnswerer(FakeRetriever([_chunk(1)]), gen, CONFIG, {}).answer("Q?")
    assert gen.streamed is False


def test_routed_answerer_streams_through_the_chosen_route():
    retriever = FakeRetriever([_chunk(1)])
    fast = QuestionAnswerer(retriever, StreamingGenerator("fast [S1]"), CONFIG, {})
    worked = QuestionAnswerer(retriever, StreamingGenerator("worked [S1]"), CONFIG, {})
    routed = RoutedAnswerer(_router(), {"fast": fast, "worked": worked})
    pieces = []
    answer = routed.answer("Calculate the size.", on_stream=lambda k, t: pieces.append(t))
    assert "".join(pieces) == "worked [S1]" and answer.route == "worked"


def test_streaming_view_applies_the_link_guard_and_shows_a_cursor():
    text = streaming_view("See ![x](http://evil.example/a.png) and [site](http://e.x) [S1]")
    assert "evil.example" not in text and "http://e.x" not in text
    assert "[S1]" in text and text.endswith("▌")


def test_streaming_view_hides_reasoning_tags():
    assert "secret" not in streaming_view("<think>secret plan</think>Answer")
    assert "secret" not in streaming_view("<think>secret plan still open")
