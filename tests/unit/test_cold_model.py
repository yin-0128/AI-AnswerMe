"""Cold-model evaluation: unload the answer model before each question (repeatable answers).

Ollama reuses cached prompt prefixes; reused and freshly computed values differ slightly, so
the same request can give different answers depending on earlier requests (progress log
2026-12-09). Loading the model fresh for every question makes answers repeatable.
"""

import json

from ai_answerme.application.answering import QuestionAnswerer, llm_config
from ai_answerme.evaluation.generation_eval import run_generation_eval, write_report
from ai_answerme.generation.llm import OllamaChat
from tests.unit.test_generation import (
    CONFIG,
    FakeGenerator,
    FakeRetriever,
    _chunk,
    _dataset,
    _record,
    _Stream,
)


def test_llm_overrides_are_merged_without_changing_the_config():
    config = {"llm": {"model": "m", "keep_alive": "30m", "options": {"num_ctx": 8192}}}
    merged = llm_config(config, {"keep_alive": 0})
    assert merged["keep_alive"] == 0 and merged["options"] == {"num_ctx": 8192}
    assert config["llm"]["keep_alive"] == "30m"
    assert llm_config(config, None) == config["llm"]


def test_unload_asks_ollama_to_drop_the_model(monkeypatch):
    sent = []

    def fake_open(self, path, payload=None):
        sent.append((path, payload))
        return _Stream(json.dumps({"done": True}).encode())

    monkeypatch.setattr(OllamaChat, "_open", fake_open)
    OllamaChat("qwen3:8b", keep_alive=0).unload()
    assert sent == [("/api/generate", {"model": "qwen3:8b", "keep_alive": 0})]


def test_keep_alive_zero_is_sent_with_each_request(monkeypatch):
    sent = {}

    def fake_open(self, path, payload=None):
        sent.update(payload or {})
        return _Stream(json.dumps({"message": {"content": "x"}, "done": True}).encode())

    monkeypatch.setattr(OllamaChat, "_open", fake_open)
    OllamaChat("qwen3:8b", keep_alive=0).generate([{"role": "user"}])
    assert sent["keep_alive"] == 0  # 0 is a real value, not "unset"


def test_cold_model_runs_are_marked_in_the_report(tmp_path):
    answerer = QuestionAnswerer(FakeRetriever([_chunk(1)]), FakeGenerator("A [S1]"), CONFIG, {})
    result = run_generation_eval(
        CONFIG, answerer, _dataset(tmp_path, [_record("R1")]), info={"cold_model": True}
    )
    assert "load_seconds_p50" in result["summary"]["latency"]
    text = write_report(result, tmp_path / "r").read_text(encoding="utf-8")
    assert "Cold model" in text
