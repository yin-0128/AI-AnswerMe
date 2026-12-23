"""Question answering workflow: retrieve -> assemble evidence -> generate -> check citations.

Retrieval and generation stay independent modules. This layer wires them together from
``configs/generation.json`` (which names the retrieval config it uses). A routing config
(``"routing"`` key, generation/routing.py) instead picks one generation config per question.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from ai_answerme.domain.answer import EvidenceItem, GeneratedAnswer
from ai_answerme.domain.corpus import SourceDocument
from ai_answerme.generation.abstention_check import AbstentionChecker, refusal_text
from ai_answerme.generation.citations import (
    evidence_coverage,
    is_insufficient,
    parse_citations,
    strip_reasoning,
)
from ai_answerme.generation.context import assemble_context
from ai_answerme.generation.llm import Generator, OllamaChat, StreamCallback
from ai_answerme.generation.prompts import build_messages
from ai_answerme.generation.routing import QuestionRouter, RoutingConfigError
from ai_answerme.retrieval.chunking import chunk_corpus
from ai_answerme.retrieval.retrievers import build_retriever

_UNIT = {"pptx": "slide", "pdf": "page"}

# Experiments that were measured, not adopted and removed on 2026-12-23. Their configs stay as
# records of the reported results; running one needs the code at LAST_WITH_EXPERIMENTS.
LAST_WITH_EXPERIMENTS = "76eebd4"
_REMOVED = {
    "query_expansion": "query expansion (generation-design.md §3c)",
    "rescue_on_length": "cut-off rescue (calculation-improvement-design.md, E1)",
    "llm.tools": "calculator tool (calculation-aid-design.md)",
    "abstention_check.retry_refusal": "retry after a refusal (generation-design.md)",
}


class RemovedSettingError(ValueError):
    pass


def reject_removed_settings(config: dict) -> None:
    """Refuse a config that needs a removed experiment, rather than quietly ignoring it."""
    for path, name in _REMOVED.items():
        value = config
        for key in path.split("."):
            value = (value or {}).get(key)
        if value:
            raise RemovedSettingError(
                f"config {config.get('config_version')} uses {name}, which was removed. "
                f"Check out commit {LAST_WITH_EXPERIMENTS} to run it."
            )


def source_units(docs: list[SourceDocument]) -> dict[str, str]:
    """source_id -> "slide" or "page", the unit used in evidence locations."""
    return {d.source_id: _UNIT.get(str(d.file_format), "page") for d in docs}


def load_config(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def llm_config(config: dict, overrides: dict | None) -> dict:
    """The config's ``llm`` block with ``overrides`` applied (the config is not changed).

    Used for run-time settings that must not change the answer model, such as
    ``{"keep_alive": 0}`` for cold-model evaluation (scripts/eval_generation.py --cold)."""
    return {**config["llm"], **(overrides or {})}


@dataclass
class QuestionAnswerer:
    retriever: object  # anything with .search(query, k, subject_id)
    generator: Generator
    config: dict
    unit_by_source: dict[str, str]
    retrieval_config_version: str | None = None
    checker: AbstentionChecker | None = None  # pre-answer check (config abstention_check)

    def _evidence(self, search: str, subject_id: str | None) -> list[EvidenceItem]:
        ctx = self.config["context"]
        hits = self.retriever.search(search, ctx["max_chunks"], subject_id=subject_id)
        return assemble_context(hits, ctx["max_chunks"], ctx["max_words"], self.unit_by_source)

    def answer(
        self,
        question: str,
        subject_id: str | None = None,
        marks: int | float | None = None,
        retrieval_query: str | None = None,
        on_stream: StreamCallback | None = None,
    ) -> GeneratedAnswer:
        """``retrieval_query`` overrides the text used for search (default: ``question``),
        e.g. to search without earlier parts that are still shown to the model.

        ``on_stream`` receives the answer model's output as it is generated (the app's live
        display). Only the answer model streams; the check does not. The returned answer is
        the same with or without it."""
        search = retrieval_query or question
        t0 = time.perf_counter()
        evidence = self._evidence(search, subject_id)
        retrieval_ms = (time.perf_counter() - t0) * 1000
        verdict = self.checker.check(question, evidence) if self.checker else None
        check_timing = {"check_seconds": verdict.seconds} if verdict else {}
        if verdict is not None and not verdict.covered:
            # Refuse without calling the answer model (abstention_check.py).
            return GeneratedAnswer(
                question=question,
                subject_id=subject_id,
                text=refusal_text(verdict),
                search_query=search,
                insufficient_evidence=True,
                cited_labels=[],
                invalid_labels=[],
                evidence=evidence,
                model={"name": self.config["llm"]["model"]},
                prompt_version=self.config["prompt_version"],
                config_version=self.config["config_version"],
                timing={"retrieval_ms": round(retrieval_ms, 1), **check_timing},
                abstention_check=verdict.as_dict(),
            )
        messages = build_messages(self.config["prompt_version"], question, evidence, marks)
        if on_stream is None:
            result = self.generator.generate(messages)
        else:
            result = self.generator.generate(messages, on_stream=on_stream)
        text = strip_reasoning(result.text)
        cited, invalid = parse_citations(text, {e.label for e in evidence})
        return GeneratedAnswer(
            question=question,
            subject_id=subject_id,
            text=text,
            search_query=search,
            insufficient_evidence=is_insufficient(text),
            evidence_coverage=evidence_coverage(text),
            cited_labels=cited,
            invalid_labels=invalid,
            evidence=evidence,
            model={"name": self.config["llm"]["model"]},
            prompt_version=self.config["prompt_version"],
            config_version=self.config["config_version"],
            timing={
                "retrieval_ms": round(retrieval_ms, 1),
                **check_timing,
                **result.stats,
            },
            abstention_check=verdict.as_dict() if verdict else None,
        )


def build_answerer(
    config: dict,
    project_root: Path,
    docs: list[SourceDocument],
    generator: Generator | None = None,
    embedder=None,
    retriever=None,
    llm_overrides: dict | None = None,
    checker_generator: Generator | None = None,
) -> tuple[QuestionAnswerer, dict]:
    """Returns (answerer, info). ``generator``/``embedder``/``checker_generator`` overrides
    are for tests; ``retriever`` reuses an already built retriever (routed)."""
    reject_removed_settings(config)
    retrieval_cfg = load_config(project_root / config["retrieval_config"])
    if retriever is None:
        chunks = chunk_corpus(docs, retrieval_cfg["chunking"])
        retriever, retriever_info = build_retriever(
            retrieval_cfg["retriever"],
            chunks,
            project_root / "data/indexes/embeddings",
            retrieval_cfg["chunking"]["version"],
            embedder,
            enrichment_root=project_root / "data/processed/enrichment",
            documents=docs,
            processed_root=project_root / "data/processed",
        )
    else:
        retriever_info = {"shared": True}
    info: dict = {"retrieval_config": retrieval_cfg, "retriever_info": retriever_info}
    if generator is None:
        llm = llm_config(config, llm_overrides)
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
    checker = None
    check = config.get("abstention_check")
    if check:
        if checker_generator is None:
            llm = llm_config(config, llm_overrides)
            # Same model and num_ctx as the answer model (no reload), thinking off, short reply.
            options = {k: v for k, v in (llm.get("options") or {}).items() if k == "num_ctx"}
            options.update(check.get("options") or {"num_predict": 200, "temperature": 0})
            checker_generator = OllamaChat(
                llm["model"],
                llm.get("base_url", "http://127.0.0.1:11434"),
                options,
                False,
                llm.get("keep_alive"),
            )
        checker = AbstentionChecker(checker_generator, check["prompt_version"])
        info["abstention_check"] = check
    units = source_units(docs)
    answerer = QuestionAnswerer(
        retriever,
        generator,
        config,
        units,
        retrieval_cfg.get("config_version"),
        checker,
    )
    return answerer, info


@dataclass
class RoutedAnswerer:
    """Routes each question to one of several answerers (generation/routing.py)."""

    router: QuestionRouter
    answerers: dict[str, QuestionAnswerer]

    def answer(
        self,
        question: str,
        subject_id: str | None = None,
        marks: int | float | None = None,
        retrieval_query: str | None = None,
        on_stream: StreamCallback | None = None,
    ) -> GeneratedAnswer:
        # Route on the search text: the question without earlier parts (routing.py).
        decision = self.router.route(retrieval_query or question)
        answer = self.answerers[decision.route].answer(
            question, subject_id, marks, retrieval_query=retrieval_query, on_stream=on_stream
        )
        return answer.model_copy(update={"route": decision.route, "route_rule": decision.rule})


def build_routed_answerer(
    config: dict,
    project_root: Path,
    docs: list[SourceDocument],
    generators: dict[str, Generator] | None = None,
    embedder=None,
    llm_overrides: dict | None = None,
    checker_generators: dict[str, Generator] | None = None,
) -> tuple[RoutedAnswerer, dict]:
    """Build one answerer per route from a routing config; they share one retriever, so all
    routes must name the same retrieval config. ``generators`` and ``checker_generators``
    (per route) are for tests. A top-level ``abstention_check`` applies to every route."""
    routing = config["routing"]
    router = QuestionRouter.from_config(routing)
    route_configs = {
        name: load_config(project_root / path) for name, path in routing["routes"].items()
    }
    if config.get("abstention_check"):
        route_configs = {
            name: {**c, "abstention_check": config["abstention_check"]}
            for name, c in route_configs.items()
        }
    retrieval = {c["retrieval_config"] for c in route_configs.values()}
    if len(retrieval) != 1:
        raise RoutingConfigError(f"routes must share one retrieval config, got {sorted(retrieval)}")
    answerers: dict[str, QuestionAnswerer] = {}
    info: dict = {"routes": {}}
    retriever = None
    for name, route_config in route_configs.items():
        answerer, route_info = build_answerer(
            route_config,
            project_root,
            docs,
            generator=(generators or {}).get(name),
            embedder=embedder,
            retriever=retriever,
            llm_overrides=llm_overrides,
            checker_generator=(checker_generators or {}).get(name),
        )
        retriever = answerer.retriever
        answerers[name] = answerer
        if "retriever_info" in route_info and not route_info["retriever_info"].get("shared"):
            info["retrieval_config"] = route_info["retrieval_config"]
            info["retriever_info"] = route_info["retriever_info"]
        info["routes"][name] = {
            "config_version": route_config["config_version"],
            "prompt_version": route_config["prompt_version"],
            "context": route_config["context"],
            "model_info": route_info["model_info"],
        }
    return RoutedAnswerer(router, answerers), info
