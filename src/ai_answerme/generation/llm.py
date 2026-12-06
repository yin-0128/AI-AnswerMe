"""Answer-model client for a local Ollama server (ADR-0004: qwen3:8b on GPU).

Streams /api/chat so time to first token can be measured. Uses the standard library HTTP
client, so no new dependency.
"""

from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Protocol


class GenerationError(RuntimeError):
    pass


@dataclass
class GenerationResult:
    text: str
    stats: dict = field(default_factory=dict)


class Generator(Protocol):
    def generate(self, messages: list[dict]) -> GenerationResult: ...

    def model_info(self) -> dict: ...


class OllamaChat:
    def __init__(
        self,
        model: str,
        base_url: str = "http://127.0.0.1:11434",
        options: dict | None = None,
        think: bool = False,
        keep_alive: str | None = None,
        timeout: float = 600.0,
    ):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.options = options or {}
        self.think = think
        self.keep_alive = keep_alive
        self.timeout = timeout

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

    def generate(self, messages: list[dict]) -> GenerationResult:
        payload: dict = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "think": self.think,
            "options": self.options,
        }
        if self.keep_alive is not None:
            payload["keep_alive"] = self.keep_alive
        parts: list[str] = []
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
                    piece = chunk.get("message", {}).get("content", "")
                    if piece and ttft is None:
                        ttft = time.perf_counter() - t0
                    parts.append(piece)
                    if chunk.get("done"):
                        final = chunk
        except OSError as exc:
            raise GenerationError(f"Ollama stream failed: {exc}") from exc
        total = time.perf_counter() - t0
        eval_ns = final.get("eval_duration") or 0
        stats = {
            "total_seconds": round(total, 3),
            "ttft_seconds": round(ttft, 3) if ttft is not None else None,
            "load_seconds": round((final.get("load_duration") or 0) / 1e9, 3),
            "prompt_tokens": final.get("prompt_eval_count"),
            "output_tokens": final.get("eval_count"),
            "tokens_per_second": round(final["eval_count"] / (eval_ns / 1e9), 1)
            if eval_ns and final.get("eval_count")
            else None,
            "done_reason": final.get("done_reason"),
        }
        return GenerationResult("".join(parts), stats)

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
        }
