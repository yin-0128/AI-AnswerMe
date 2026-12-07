"""Question answering workflow: retrieve -> assemble evidence -> generate -> check citations.

Retrieval and generation stay independent modules. This layer wires them together from
``configs/generation.json`` (which names the retrieval config it uses).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from ai_answerme.domain.answer import GeneratedAnswer
from ai_answerme.domain.corpus import SourceDocument
from ai_answerme.generation.citations import (
    evidence_coverage,
    is_insufficient,
    parse_citations,
    strip_reasoning,
)
from ai_answerme.generation.context import assemble_context
from ai_answerme.generation.llm import Generator, OllamaChat
from ai_answerme.generation.prompts import build_messages
from ai_answerme.retrieval.chunking import chunk_corpus
from ai_answerme.retrieval.retrievers import build_retriever

_UNIT = {"pptx": "slide", "pdf": "page"}


def load_config(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


@dataclass
class QuestionAnswerer:
    retriever: object  # anything with .search(query, k, subject_id)
    generator: Generator
    config: dict
    unit_by_source: dict[str, str]
    retrieval_config_version: str | None = None

    def answer(
        self,
        question: str,
        subject_id: str | None = None,
        marks: int | float | None = None,
        retrieval_query: str | None = None,
    ) -> GeneratedAnswer:
        """``retrieval_query`` overrides the text used for search (default: ``question``),
        e.g. to search without earlier parts that are still shown to the model."""
        ctx = self.config["context"]
        t0 = time.perf_counter()
        hits = self.retriever.search(
            retrieval_query or question, ctx["max_chunks"], subject_id=subject_id
        )
        retrieval_ms = (time.perf_counter() - t0) * 1000
        evidence = assemble_context(hits, ctx["max_chunks"], ctx["max_words"], self.unit_by_source)
        messages = build_messages(self.config["prompt_version"], question, evidence, marks)
        result = self.generator.generate(messages)
        text = strip_reasoning(result.text)
        cited, invalid = parse_citations(text, {e.label for e in evidence})
        return GeneratedAnswer(
            question=question,
            subject_id=subject_id,
            text=text,
            insufficient_evidence=is_insufficient(text),
            evidence_coverage=evidence_coverage(text),
            cited_labels=cited,
            invalid_labels=invalid,
            evidence=evidence,
            model={"name": self.config["llm"]["model"]},
            prompt_version=self.config["prompt_version"],
            config_version=self.config["config_version"],
            timing={"retrieval_ms": round(retrieval_ms, 1), **result.stats},
        )


def build_answerer(
    config: dict,
    project_root: Path,
    docs: list[SourceDocument],
    generator: Generator | None = None,
    embedder=None,
) -> tuple[QuestionAnswerer, dict]:
    """Returns (answerer, info). ``generator``/``embedder`` overrides are for tests."""
    retrieval_cfg = load_config(project_root / config["retrieval_config"])
    chunks = chunk_corpus(docs, retrieval_cfg["chunking"])
    retriever, retriever_info = build_retriever(
        retrieval_cfg["retriever"],
        chunks,
        project_root / "data/indexes/embeddings",
        retrieval_cfg["chunking"]["version"],
        embedder,
    )
    info: dict = {"retrieval_config": retrieval_cfg, "retriever_info": retriever_info}
    if generator is None:
        llm = config["llm"]
        if llm["runtime"] != "ollama":
            raise ValueError(f"unknown generation runtime: {llm['runtime']}")
        generator = OllamaChat(
            llm["model"],
            llm.get("base_url", "http://127.0.0.1:11434"),
            llm.get("options"),
            llm.get("think", False),
            llm.get("keep_alive"),
        )
    info["model_info"] = generator.model_info()
    units = {d.source_id: _UNIT.get(str(d.file_format), "page") for d in docs}
    answerer = QuestionAnswerer(
        retriever, generator, config, units, retrieval_cfg.get("config_version")
    )
    return answerer, info
