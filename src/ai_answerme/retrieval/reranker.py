"""Second-stage reranking: the base retriever proposes candidates, a cross-encoder rescores them.

The scorer is Qwen3-Reranker (a causal LM used as a yes/no judge, scored as in the model card:
P("yes") from the last-token logits of "yes" and "no"). It runs with transformers + torch,
lazily loaded, on the device from configuration. The default is the CPU, so the answer model
keeps the GPU (ADR-0004).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from ai_answerme.domain.corpus import Chunk
from ai_answerme.retrieval.bm25 import ScoredChunk

DEFAULT_INSTRUCTION = (
    "Given a university exam question, judge whether the lecture slide contains material "
    "needed to answer it"
)

_PREFIX = (
    "<|im_start|>system\nJudge whether the Document meets the requirements based on the Query "
    'and the Instruct provided. Note that the answer can only be "yes" or "no".'
    "<|im_end|>\n<|im_start|>user\n"
)
_SUFFIX = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"


class PairScorer(Protocol):
    def score(self, query: str, documents: Sequence[str]) -> list[float]: ...

    def model_info(self) -> dict: ...


def chunk_document(chunk: Chunk) -> str:
    """Text shown to the reranker: heading path, then the chunk text."""
    heading = " > ".join(chunk.heading_path)
    return f"{heading}\n{chunk.text}" if heading else chunk.text


class Qwen3Reranker:
    def __init__(
        self,
        model: str = "Qwen/Qwen3-Reranker-0.6B",
        device: str = "cpu",
        instruction: str = DEFAULT_INSTRUCTION,
        max_length: int = 2048,
        batch_size: int = 8,
        revision: str | None = None,
    ):
        self.model_id = model
        self.device = device
        self.instruction = instruction
        self.max_length = max_length
        self.batch_size = batch_size
        self.revision = revision
        self._model = None
        self._tokenizer = None

    def _load(self) -> None:
        if self._model is not None:
            return
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self._torch = torch
        self._tokenizer = AutoTokenizer.from_pretrained(
            self.model_id, revision=self.revision, padding_side="left"
        )
        dtype = torch.float16 if self.device.startswith("cuda") else torch.float32
        self._model = (
            AutoModelForCausalLM.from_pretrained(self.model_id, revision=self.revision, dtype=dtype)
            .to(self.device)
            .eval()
        )
        self._yes = self._tokenizer.convert_tokens_to_ids("yes")
        self._no = self._tokenizer.convert_tokens_to_ids("no")
        self._prefix_ids = self._tokenizer.encode(_PREFIX, add_special_tokens=False)
        self._suffix_ids = self._tokenizer.encode(_SUFFIX, add_special_tokens=False)

    def _encode(self, query: str, docs: Sequence[str]):
        body_max = self.max_length - len(self._prefix_ids) - len(self._suffix_ids)
        pairs = [f"<Instruct>: {self.instruction}\n<Query>: {query}\n<Document>: {d}" for d in docs]
        enc = self._tokenizer(
            pairs,
            padding=False,
            truncation="longest_first",
            return_attention_mask=False,
            max_length=body_max,
        )
        enc["input_ids"] = [self._prefix_ids + ids + self._suffix_ids for ids in enc["input_ids"]]
        enc = self._tokenizer.pad(enc, padding=True, return_tensors="pt")
        return {k: v.to(self.device) for k, v in enc.items()}

    def score(self, query: str, documents: Sequence[str]) -> list[float]:
        self._load()
        torch = self._torch
        scores: list[float] = []
        with torch.inference_mode():
            for i in range(0, len(documents), self.batch_size):
                inputs = self._encode(query, documents[i : i + self.batch_size])
                # only the last position is needed; full logits are batch x seq x vocab
                logits = self._model(**inputs, logits_to_keep=1).logits[:, -1, :]
                pair = torch.stack([logits[:, self._no], logits[:, self._yes]], dim=1)
                probs = torch.nn.functional.log_softmax(pair.float(), dim=1)[:, 1].exp()
                scores.extend(round(float(p), 6) for p in probs)
        return scores

    def model_info(self) -> dict:
        info = {"model": self.model_id, "device": self.device, "max_length": self.max_length}
        try:
            from huggingface_hub import model_info

            info["revision"] = self.revision or model_info(self.model_id).sha
        except Exception as exc:  # offline: the cached snapshot is still used
            info["revision"] = self.revision
            info["revision_error"] = type(exc).__name__
        return info


class RerankingRetriever:
    """Rescores the base retriever's top ``candidates``; ties keep the base order.

    ``fuse="rrf"`` combines the base ranking and the reranker ranking with reciprocal rank
    fusion instead of using the reranker order alone.
    """

    def __init__(
        self, base, scorer: PairScorer, candidates: int, fuse: str | None = None, rrf_k: int = 60
    ):
        if fuse not in (None, "rrf"):
            raise ValueError(f"unknown fusion: {fuse}")
        self.base = base
        self.scorer = scorer
        self.candidates = candidates
        self.fuse = fuse
        self.rrf_k = rrf_k

    def search(self, query: str, k: int, subject_id: str | None = None) -> list[ScoredChunk]:
        hits = self.base.search(query, max(k, self.candidates), subject_id=subject_id)
        if not hits:
            return []
        scores = self.scorer.score(query, [chunk_document(h.chunk) for h in hits])
        order = sorted(range(len(hits)), key=lambda i: (-scores[i], hits[i].rank))
        reranked = [
            ScoredChunk(hits[i].chunk, scores[i], rank) for rank, i in enumerate(order, start=1)
        ]
        if self.fuse == "rrf":
            from ai_answerme.retrieval.retrievers import reciprocal_rank_fusion

            return reciprocal_rank_fusion([hits, reranked], k, self.rrf_k)
        return reranked[:k]
