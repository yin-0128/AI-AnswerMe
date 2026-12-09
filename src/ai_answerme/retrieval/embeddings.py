"""Text embeddings through a local Ollama server (ADR-0004 candidate runtime).

Uses the standard library HTTP client, so no new dependency. Vectors are L2-normalised
here, so cosine similarity is a dot product. Qwen3-Embedding expects an instruction on
queries only ("Instruct: <task>\\nQuery: <text>"); documents are embedded as they are.

Chunk vectors are cached per model and chunking version in
``data/indexes/embeddings/<model>/<chunking_version>.npz`` keyed by the SHA-256 of each
chunk's text, so only new or changed chunks are re-embedded.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import numpy as np


class EmbeddingError(RuntimeError):
    pass


class Embedder(Protocol):
    model: str

    def embed(self, texts: Sequence[str]) -> np.ndarray: ...


def l2_normalise(vectors: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (vectors / norms).astype(np.float32)


def format_query(text: str, instruction: str | None) -> str:
    return f"Instruct: {instruction}\nQuery: {text}" if instruction else text


class OllamaEmbedder:
    def __init__(
        self,
        model: str,
        base_url: str = "http://127.0.0.1:11434",
        batch_size: int = 32,
        timeout: float = 120.0,
        options: dict | None = None,
    ):
        """``options`` are Ollama runtime options, e.g. ``{"num_gpu": 0}`` to run on CPU."""
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.batch_size = batch_size
        self.timeout = timeout
        self.options = options

    def _post(self, path: str, payload: dict) -> dict:
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except OSError as exc:  # URLError, timeouts, connection refused
            raise EmbeddingError(
                f"Ollama request to {self.base_url}{path} failed: {exc}. Is `ollama serve` "
                f"running and is `{self.model}` pulled?"
            ) from exc

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        out: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = list(texts[start : start + self.batch_size])
            payload: dict = {"model": self.model, "input": batch}
            if self.options:
                payload["options"] = self.options
            data = self._post("/api/embed", payload)
            vectors = data.get("embeddings")
            if not isinstance(vectors, list) or len(vectors) != len(batch):
                raise EmbeddingError(f"unexpected embed response for {len(batch)} inputs")
            out.extend(vectors)
        return l2_normalise(np.asarray(out, dtype=np.float32))

    def model_info(self) -> dict:
        """Model digest and quantisation, recorded in experiment reports."""
        tags = self._post_get("/api/tags")
        digest = next(
            (m.get("digest") for m in tags.get("models", []) if m.get("name") == self.model), None
        )
        details = self._post("/api/show", {"model": self.model}).get("details", {})
        version = self._post_get("/api/version").get("version")
        return {
            "runtime": f"ollama {version}",
            "model": self.model,
            "digest": digest,
            "quantization": details.get("quantization_level"),
            "parameter_size": details.get("parameter_size"),
        }

    def _post_get(self, path: str) -> dict:
        try:
            with urllib.request.urlopen(f"{self.base_url}{path}", timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except OSError as exc:
            raise EmbeddingError(f"Ollama request to {self.base_url}{path} failed: {exc}") from exc


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def cache_path(cache_root: Path, model: str, chunking_version: str) -> Path:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", model)
    return cache_root / slug / f"{chunking_version}.npz"


def embed_with_cache(
    texts: Sequence[str], embedder: Embedder, path: Path
) -> tuple[np.ndarray, int]:
    """Vectors for ``texts`` (rows in the same order); returns (vectors, newly_embedded)."""
    hashes = [_text_hash(t) for t in texts]
    known: dict[str, np.ndarray] = {}
    if path.is_file():
        with np.load(path, allow_pickle=False) as cached:
            if str(cached["model"]) == embedder.model:
                known = dict(zip(cached["hashes"].tolist(), cached["vectors"], strict=True))
    missing = sorted({h for h in hashes if h not in known})
    if missing:
        by_hash = {h: t for h, t in zip(hashes, texts, strict=True)}
        fresh = embedder.embed([by_hash[h] for h in missing])
        known.update(zip(missing, fresh, strict=True))
    vectors = np.stack([known[h] for h in hashes]) if hashes else np.zeros((0, 0), np.float32)
    if missing or not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        # Keep every known vector, not only this call's texts: plain and enriched chunk texts
        # share the file, and dropping one set forced a full re-embed on the next build.
        unique = sorted(known)
        tmp = path.with_name(path.stem + ".tmp.npz")
        np.savez(
            tmp,
            model=np.array(embedder.model),
            hashes=np.array(unique),
            vectors=np.stack([known[h] for h in unique]) if unique else vectors,
        )
        tmp.replace(path)
    return vectors, len(missing)
