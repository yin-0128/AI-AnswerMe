"""The Ollama answer client: request payload, text and timing, without a server."""

import json

from ai_answerme.generation.llm import OllamaChat
from tests.unit.test_generation import _Stream


def _reply(content=""):
    """The chunks of one short, finished reply."""
    return [
        {
            "message": {"content": content},
            "done": True,
            "eval_count": 10,
            "eval_duration": 100_000_000,
            "prompt_eval_count": 50,
            "done_reason": "stop",
        }
    ]


def _fake_server(monkeypatch, replies):
    """Serve ``replies`` (one list of chunks per request) and record each request payload."""
    requests = []
    queue = list(replies)

    def fake_open(self, path, payload=None):
        assert path == "/api/chat"
        requests.append(json.loads(json.dumps(payload)))
        return _Stream("".join(json.dumps(c) + "\n" for c in queue.pop(0)).encode())

    monkeypatch.setattr(OllamaChat, "_open", fake_open)
    return requests


def test_one_plain_request_and_its_statistics(monkeypatch):
    chunks = [
        {"message": {"thinking": "hidden working"}},
        {"message": {"content": "The PCB "}},
        {
            "message": {"content": "holds state [S1]"},
            "done": True,
            "done_reason": "stop",
            "eval_count": 10,
            "eval_duration": 100_000_000,
            "prompt_eval_count": 50,
            "load_duration": 2_000_000_000,
        },
    ]
    requests = _fake_server(monkeypatch, [chunks])
    messages = [{"role": "user", "content": "q"}]
    chat = OllamaChat("m", options={"num_ctx": 8192}, think=True, keep_alive=0)
    result = chat.generate(messages)
    assert result.text == "The PCB holds state [S1]"  # reasoning is never part of the answer
    assert requests == [
        {
            "model": "m",
            "messages": messages,
            "stream": True,
            "think": True,
            "options": {"num_ctx": 8192},
            "keep_alive": 0,
        },
    ]
    assert result.stats["ttft_seconds"] is not None
    timing = {"total_seconds", "ttft_seconds"}
    assert {k: v for k, v in result.stats.items() if k not in timing} == {
        "load_seconds": 2.0,
        "prompt_tokens": 50,
        "output_tokens": 10,
        "tokens_per_second": 100.0,
        "done_reason": "stop",
    }
