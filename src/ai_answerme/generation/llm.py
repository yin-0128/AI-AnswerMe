"""Answer-model client for a local Ollama server (ADR-0004: qwen3:8b on GPU).

Streams /api/chat so time to first token can be measured. Uses the standard library HTTP
client, so no new dependency.

Optional tools (calculation-aid-design.md, option A): the model may call a tool such as
``calculate``; the result is sent back and the model continues. The loop is bounded: after
``max_tool_calls`` calls the model must answer without tools. Every call is recorded.
"""

from __future__ import annotations

import json
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol


class GenerationError(RuntimeError):
    pass


@dataclass
class GenerationResult:
    text: str
    stats: dict = field(default_factory=dict)
    tool_calls: list[dict] = field(default_factory=list)  # {name, arguments, result, error}
    # Reasoning text when thinking is on. Never part of the answer; kept so a cut-off answer
    # can be finished from its working (generation/rescue.py).
    thinking: str = ""


@dataclass(frozen=True)
class Tool:
    schema: dict  # Ollama/OpenAI function schema
    run: Callable[[dict], str]  # arguments -> result text; raises ValueError when refused


# Streaming callback for a live display: (kind, text) with kind "thinking" (reasoning, never
# part of the answer) or "answer". It only observes; the returned result is the same.
StreamCallback = Callable[[str, str], None]


class Generator(Protocol):
    # OllamaChat.generate also takes ``on_stream``; callers pass it only when they stream.
    def generate(self, messages: list[dict]) -> GenerationResult: ...

    def model_info(self) -> dict: ...


class OllamaChat:
    def __init__(
        self,
        model: str,
        base_url: str = "http://127.0.0.1:11434",
        options: dict | None = None,
        think: bool = False,
        keep_alive: str | int | None = None,
        timeout: float = 600.0,
        tools: dict[str, Tool] | None = None,
        max_tool_calls: int = 8,
        format: dict | str | None = None,
    ):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.options = options or {}
        self.think = think
        self.keep_alive = keep_alive
        self.timeout = timeout
        self.tools = tools or {}
        self.max_tool_calls = max_tool_calls
        # Structured output: a JSON schema (or "json") that Ollama constrains the reply to.
        # Used by the answer judge (evaluation/judge.py); answer generation leaves it unset.
        self.format = format

    def _open(self, path: str, payload: dict | None = None):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            f"{self.base_url}{path}", data=data, headers={"Content-Type": "application/json"}
        )
        try:
            return urllib.request.urlopen(request, timeout=self.timeout)
        except OSError as exc:
            raise GenerationError(
                f"Ollama request to {self.base_url}{path} failed: {exc}. Is `ollama serve` "
                f"running and is `{self.model}` pulled?"
            ) from exc

    def _chat(
        self, messages: list[dict], tools: list[dict] | None, on_stream: StreamCallback | None
    ) -> dict:
        """One streamed /api/chat request: text, tool calls, final chunk and timing."""
        payload: dict = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "think": self.think,
            "options": self.options,
        }
        if tools:
            payload["tools"] = tools
        if self.format is not None:
            payload["format"] = self.format
        if self.keep_alive is not None:
            payload["keep_alive"] = self.keep_alive
        parts: list[str] = []
        thoughts: list[str] = []
        calls: list[dict] = []
        final: dict = {}
        ttft = None
        t0 = time.perf_counter()
        try:
            with self._open("/api/chat", payload) as response:
                for line in response:
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    if "error" in chunk:
                        raise GenerationError(f"Ollama error: {chunk['error']}")
                    message = chunk.get("message", {})
                    piece = message.get("content", "")
                    if piece and ttft is None:
                        ttft = time.perf_counter() - t0
                    parts.append(piece)
                    if message.get("thinking"):
                        thoughts.append(message["thinking"])
                    if on_stream is not None:
                        if message.get("thinking"):
                            on_stream("thinking", message["thinking"])
                        if piece:
                            on_stream("answer", piece)
                    calls.extend(message.get("tool_calls") or [])
                    if chunk.get("done"):
                        final = chunk
        except OSError as exc:
            raise GenerationError(f"Ollama stream failed: {exc}") from exc
        return {
            "text": "".join(parts),
            "thinking": "".join(thoughts),
            "tool_calls": calls,
            "final": final,
            "ttft": ttft,
            "seconds": time.perf_counter() - t0,
        }

    def _run_tool(self, call: dict) -> dict:
        function = call.get("function", {})
        name = function.get("name")
        arguments = function.get("arguments") or {}
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments = {"raw": arguments}
        record = {"name": name, "arguments": arguments, "result": None, "error": None}
        tool = self.tools.get(name)
        if tool is None:
            record["error"] = f"unknown tool {name!r}"
        else:
            try:
                record["result"] = tool.run(arguments)
            except (ValueError, KeyError, TypeError) as exc:
                record["error"] = str(exc) or type(exc).__name__
        return record

    def generate(
        self, messages: list[dict], on_stream: StreamCallback | None = None
    ) -> GenerationResult:
        messages = list(messages)
        records: list[dict] = []
        rounds: list[dict] = []
        t0 = time.perf_counter()
        while True:
            offer = self.tools and len(records) < self.max_tool_calls
            schemas = [t.schema for t in self.tools.values()] if offer else None
            reply = self._chat(messages, schemas, on_stream)
            rounds.append(reply)
            if not offer or not reply["tool_calls"]:
                break
            messages.append(
                {"role": "assistant", "content": reply["text"], "tool_calls": reply["tool_calls"]}
            )
            for call in reply["tool_calls"]:
                record = self._run_tool(call)
                records.append(record)
                content = (
                    record["result"] if record["error"] is None else f"error: {record['error']}"
                )
                messages.append({"role": "tool", "tool_name": record["name"], "content": content})
        total = time.perf_counter() - t0
        last = rounds[-1]["final"]
        eval_count = sum(r["final"].get("eval_count") or 0 for r in rounds)
        eval_ns = sum(r["final"].get("eval_duration") or 0 for r in rounds)
        ttft_round = next((r for r in rounds if r["ttft"] is not None), None)
        ttft = None
        if ttft_round is not None:  # time from the start to the first answer text
            before = sum(r["seconds"] for r in rounds[: rounds.index(ttft_round)])
            ttft = before + ttft_round["ttft"]
        stats = {
            "total_seconds": round(total, 3),
            "ttft_seconds": round(ttft, 3) if ttft is not None else None,
            "load_seconds": round(
                sum((r["final"].get("load_duration") or 0) for r in rounds) / 1e9, 3
            ),
            "prompt_tokens": last.get("prompt_eval_count"),
            "output_tokens": eval_count if rounds and any(r["final"] for r in rounds) else None,
            "tokens_per_second": round(eval_count / (eval_ns / 1e9), 1)
            if eval_ns and eval_count
            else None,
            "done_reason": last.get("done_reason"),
        }
        if self.tools:
            stats["model_requests"] = len(rounds)
        thinking = "".join(r["thinking"] for r in rounds)
        return GenerationResult(rounds[-1]["text"], stats, records, thinking)

    def unload(self) -> None:
        """Ask Ollama to unload the model now (cold-model evaluation: the next request loads
        it fresh, with an empty prompt cache)."""
        with self._open("/api/generate", {"model": self.model, "keep_alive": 0}) as r:
            r.read()

    def model_info(self) -> dict:
        with self._open("/api/tags") as r:
            tags = json.loads(r.read().decode("utf-8"))
        digest = next(
            (m.get("digest") for m in tags.get("models", []) if m.get("name") == self.model), None
        )
        with self._open("/api/show", {"model": self.model}) as r:
            details = json.loads(r.read().decode("utf-8")).get("details", {})
        with self._open("/api/version") as r:
            version = json.loads(r.read().decode("utf-8")).get("version")
        return {
            "runtime": f"ollama {version}",
            "model": self.model,
            "digest": digest,
            "quantization": details.get("quantization_level"),
            "parameter_size": details.get("parameter_size"),
            "think": self.think,
            "options": self.options,
            **(
                {"tools": sorted(self.tools), "max_tool_calls": self.max_tool_calls}
                if self.tools
                else {}
            ),
        }
