"""Bounded tool loop in OllamaChat (calculation-aid-design.md, option A), no server."""

import json

from ai_answerme.generation.calculator import TOOL_SCHEMA, calculate
from ai_answerme.generation.llm import OllamaChat, Tool
from tests.unit.test_generation import _Stream

CALC = {"calculate": Tool(TOOL_SCHEMA, lambda args: calculate(args["expression"]))}


def _reply(content="", calls=None, eval_count=10):
    message = {"content": content}
    if calls:
        message["tool_calls"] = [{"function": {"name": n, "arguments": a}} for n, a in calls]
    return [
        {
            "message": message,
            "done": True,
            "eval_count": eval_count,
            "eval_duration": 100_000_000,
            "prompt_eval_count": 50,
            "done_reason": "stop",
        }
    ]


def _fake_server(monkeypatch, replies):
    requests = []
    queue = list(replies)

    def fake_open(self, path, payload=None):
        requests.append(json.loads(json.dumps(payload)))
        lines = queue.pop(0)
        return _Stream("".join(json.dumps(x) + "\n" for x in lines).encode())

    monkeypatch.setattr(OllamaChat, "_open", fake_open)
    return requests


def test_tool_result_is_sent_back_and_recorded(monkeypatch):
    requests = _fake_server(
        monkeypatch,
        [
            _reply(calls=[("calculate", {"expression": "4000 - 24"})]),
            _reply("Payload = 3976 bytes [S1]"),
        ],
    )
    result = OllamaChat("m", tools=CALC).generate([{"role": "user", "content": "q"}])
    assert result.text == "Payload = 3976 bytes [S1]"
    assert result.tool_calls == [
        {
            "name": "calculate",
            "arguments": {"expression": "4000 - 24"},
            "result": "3976",
            "error": None,
        }
    ]
    assert requests[0]["tools"][0]["function"]["name"] == "calculate"
    assert requests[1]["messages"][-1] == {
        "role": "tool",
        "tool_name": "calculate",
        "content": "3976",
    }
    assert result.stats["output_tokens"] == 20 and result.stats["model_requests"] == 2


def test_refused_expressions_and_unknown_tools_return_errors(monkeypatch):
    requests = _fake_server(
        monkeypatch,
        [
            _reply(
                calls=[("calculate", {"expression": "__import__('os')"}), ("shell", {"cmd": "dir"})]
            ),
            _reply("done"),
        ],
    )
    result = OllamaChat("m", tools=CALC).generate([{"role": "user", "content": "q"}])
    assert [c["error"] is not None for c in result.tool_calls] == [True, True]
    assert all(m["content"].startswith("error:") for m in requests[1]["messages"][-2:])


def test_string_arguments_are_parsed(monkeypatch):
    _fake_server(
        monkeypatch,
        [_reply(calls=[("calculate", '{"expression": "2**10"}')]), _reply("1024")],
    )
    result = OllamaChat("m", tools=CALC).generate([{"role": "user", "content": "q"}])
    assert result.tool_calls[0]["result"] == "1024"


def test_calls_stop_at_the_cap_and_the_last_request_offers_no_tools(monkeypatch):
    call = _reply(calls=[("calculate", {"expression": "1 + 1"})])
    requests = _fake_server(monkeypatch, [call, call, call, _reply("answer")])
    result = OllamaChat("m", tools=CALC, max_tool_calls=3).generate([{"role": "user"}])
    assert len(result.tool_calls) == 3 and result.text == "answer"
    assert ["tools" in r for r in requests] == [True, True, True, False]


def test_without_tools_there_is_one_plain_request(monkeypatch):
    requests = _fake_server(monkeypatch, [_reply("plain")])
    result = OllamaChat("m").generate([{"role": "user"}])
    assert result.text == "plain" and result.tool_calls == []
    assert "tools" not in requests[0] and "model_requests" not in result.stats


def test_tool_calls_reach_the_answer_summary_and_report(tmp_path):
    from ai_answerme.application.answering import QuestionAnswerer
    from ai_answerme.evaluation.generation_eval import run_generation_eval, write_report
    from ai_answerme.generation.llm import GenerationResult
    from tests.unit.test_generation import CONFIG, FakeRetriever, _chunk, _dataset, _record

    class ToolGenerator:
        def generate(self, messages):
            calls = [
                {
                    "name": "calculate",
                    "arguments": {"expression": "612 + 745"},
                    "result": "1357",
                    "error": None,
                },
                {
                    "name": "calculate",
                    "arguments": {"expression": "x"},
                    "result": None,
                    "error": "not allowed: Name",
                },
            ]
            return GenerationResult("1357 [S1]", {"done_reason": "stop"}, calls)

        def model_info(self):
            return {}

    answerer = QuestionAnswerer(FakeRetriever([_chunk(1)]), ToolGenerator(), CONFIG, {})
    result = run_generation_eval(CONFIG, answerer, _dataset(tmp_path, [_record("R1")]))
    assert result["summary"]["tool_use"] == {
        "answers_using_tools": 1,
        "calls": 2,
        "refused_calls": 1,
    }
    text = write_report(result, tmp_path / "r").read_text(encoding="utf-8")
    assert "`612 + 745` = 1357" in text and "refused: not allowed: Name" in text


def test_config_with_an_unknown_tool_is_refused(tmp_path):
    import pytest

    from ai_answerme.application.answering import build_answerer
    from tests.unit.test_generation import CONFIG

    (tmp_path / "configs").mkdir()
    (tmp_path / "configs/r.json").write_text(
        json.dumps({"chunking": {"version": "t"}, "retriever": {"type": "bm25"}}), encoding="utf-8"
    )
    config = {
        **CONFIG,
        "retrieval_config": "configs/r.json",
        "llm": {"runtime": "ollama", "model": "m", "tools": ["shell"]},
    }
    with pytest.raises(ValueError, match="unknown tools"):
        build_answerer(config, tmp_path, [], retriever=object())
