"""Retrieval experiment runner: chunk the corpus, index, query with evaluation questions, score.

Every run writes a self-describing report (config, corpus version, dataset version and hash,
environment, per-record results with the retrieved chunks) so results are reproducible and
misses can be inspected. The held-out ``test`` split is refused unless explicitly allowed.
"""

from __future__ import annotations

import hashlib
import json
import platform
import statistics
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ai_answerme.domain.corpus import Chunk, SourceDocument
from ai_answerme.domain.evaluation import HELD_OUT_SPLITS
from ai_answerme.evaluation.retrieval_metrics import (
    chunk_relevance,
    labels_from_record,
    mean_metrics,
    record_metrics,
    required_pages,
)
from ai_answerme.retrieval.chunking import chunk_corpus
from ai_answerme.retrieval.retrievers import build_retriever


class HeldOutSplitError(RuntimeError):
    pass


@dataclass
class RetrievalPaths:
    processed_root: Path
    dataset: Path
    reports_dir: Path
    indexes_root: Path | None = None  # embedding caches; default <processed_root>/../indexes


def load_documents(processed_root: Path) -> list[SourceDocument]:
    files = sorted((processed_root / "documents").rglob("*.json"))
    return [SourceDocument.model_validate_json(f.read_text(encoding="utf-8")) for f in files]


def previous_parts(records: list[dict]) -> dict[str, list[str]]:
    """Question text of the earlier parts that share a record's stem, in paper order.

    Parts belong together when they have the same paper, parent number and (non-empty)
    parent context, e.g. Q1(b)(i)-(v) under one scenario. Only question text is used, never
    answers, so nothing from a reference answer can reach the query.
    """
    seen: dict[tuple, list[str]] = {}
    out: dict[str, list[str]] = {}
    for record in records:
        q = record["question"]
        if not q.get("parent_context"):
            out[record["record_id"]] = []
            continue
        key = (record["exam"]["paper_id"], q["parent_number"], q["parent_context"])
        earlier = seen.setdefault(key, [])
        out[record["record_id"]] = list(earlier)
        earlier.append(f"({q.get('subquestion_number') or ''}) {q['text']}")
    return out


def build_query(
    record: dict, include_parent_context: bool, earlier_parts: list[str] | None = None
) -> str:
    q = record["question"]
    parts = [q.get("parent_context")] if include_parent_context else []
    if earlier_parts:
        parts.append("Earlier parts of this question:\n" + "\n".join(earlier_parts))
    if q.get("figure_text"):
        parts.append(f"Figure (as described): {q['figure_text']}")
    parts.append(q["text"])
    return "\n".join(p for p in parts if p)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_retrieval_eval(
    config: dict,
    paths: RetrievalPaths,
    split: str | None = None,
    allow_test: bool = False,
    embedder=None,
) -> dict:
    """``embedder`` overrides the configured embedding runtime (used by tests)."""
    split = split or config["evaluation"]["split"]
    if split in HELD_OUT_SPLITS and not allow_test:
        raise HeldOutSplitError(
            f"the {split} split is held out; pass allow_test only for final runs"
        )

    docs = load_documents(paths.processed_root)
    if not docs:
        raise FileNotFoundError(f"no processed documents under {paths.processed_root}")
    manifest_path = paths.processed_root / "corpus_manifest.json"
    corpus_version = (
        json.loads(manifest_path.read_text("utf-8"))["corpus_version"]
        if manifest_path.is_file()
        else None
    )
    chunks = chunk_corpus(docs, config["chunking"])
    chunk_file = paths.processed_root / "chunks" / f"{config['chunking']['version']}.jsonl"
    chunk_file.parent.mkdir(parents=True, exist_ok=True)
    chunk_file.write_text(
        "".join(c.model_dump_json() + "\n" for c in chunks), encoding="utf-8", newline="\n"
    )

    indexes_root = paths.indexes_root or paths.processed_root.parent / "indexes"
    t0 = time.perf_counter()
    index, retriever_info = build_retriever(
        config["retriever"],
        chunks,
        indexes_root / "embeddings",
        config["chunking"]["version"],
        embedder,
        enrichment_root=paths.processed_root / "enrichment",
        documents=docs,
        processed_root=paths.processed_root,
    )
    index_seconds = time.perf_counter() - t0

    records = [
        json.loads(line)
        for line in paths.dataset.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    earlier = previous_parts(records) if config["query"].get("include_previous_parts") else {}
    records = [r for r in records if r["dataset_split"] == split and r["relevant_locations"]]
    ks = config["evaluation"]["ks"]
    ndcg_k = config["evaluation"]["ndcg_k"]
    depth = max(max(ks), ndcg_k)
    pages_with_chunks = {(c.source_id, p) for c in chunks for p in c.pages}
    pool_by_subject: dict[str, list[tuple[str, list[int]]]] = {}
    for c in chunks:
        pool_by_subject.setdefault(c.subject_id, []).append((c.source_id, c.pages))

    rows, latencies = [], []
    for record in records:
        query = build_query(
            record, config["query"]["include_parent_context"], earlier.get(record["record_id"])
        )
        labels = labels_from_record(record)
        t = time.perf_counter()
        hits = index.search(query, depth, subject_id=record["subject_id"])
        latencies.append((time.perf_counter() - t) * 1000)
        ranked = [(h.chunk.source_id, h.chunk.pages) for h in hits]
        metrics = record_metrics(
            ranked, labels, pool_by_subject.get(record["subject_id"], []), ks, ndcg_k
        )
        required = required_pages(labels)
        rows.append(
            {
                "record_id": record["record_id"],
                "subject_id": record["subject_id"],
                "question_type": record["question_type"],
                "query": query,
                # Search-only rewrite (retriever type "rewrite"); None for other retrievers.
                "rewritten_query": getattr(index, "last_rewrite", None),
                # Glossary terms added to the search (retriever type "glossary", §5k).
                "glossary": getattr(index, "last_glossary", None),
                "metrics": metrics,
                "required_pages": sorted(f"{s}#p{p}" for s, p in required),
                "unreachable_required_pages": sorted(
                    f"{s}#p{p}" for s, p in required if (s, p) not in pages_with_chunks
                ),
                "retrieved": [_hit_summary(h.chunk, h.score, h.rank, labels) for h in hits],
            }
        )

    by_subject: dict[str, list[dict]] = {}
    for row in rows:
        by_subject.setdefault(row["subject_id"], []).append(row["metrics"])
    return {
        "experiment_id": datetime.now().strftime("%Y%m%d-%H%M%S"),
        "config": config,
        "split": split,
        "dataset": {"path": paths.dataset.name, "sha256": _sha256(paths.dataset)},
        "corpus_version": corpus_version,
        "chunks": {
            "file": str(chunk_file.relative_to(paths.processed_root.parent.parent)),
            "count": len(chunks),
            "median_words": statistics.median(c.token_count for c in chunks) if chunks else 0,
            "max_words": max((c.token_count for c in chunks), default=0),
            "split_pages": len({c.parent_id for c in chunks if c.parent_id}),
        },
        "retriever_info": retriever_info,
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "timing": {
            "index_seconds": round(index_seconds, 3),
            "query_ms_p50": round(statistics.median(latencies), 2) if latencies else None,
            "query_ms_max": round(max(latencies), 2) if latencies else None,
        },
        "records": len(rows),
        "metrics": mean_metrics([r["metrics"] for r in rows]),
        "metrics_by_subject": {
            s: {"records": len(m), **mean_metrics(m)} for s, m in sorted(by_subject.items())
        },
        "per_record": rows,
    }


def _retriever_summary(cfg: dict) -> str:
    if cfg["type"] == "hybrid":
        parts = " + ".join(
            _retriever_summary(c) + (f" ×{c['weight']}" if c.get("weight", 1.0) != 1.0 else "")
            for c in cfg["components"]
        )
        return f"RRF(k={cfg.get('rrf_k', 60)}, candidates={cfg['candidates']}) of [{parts}]"
    if cfg["type"] == "rerank":
        fuse = f", fused with the base ranking ({cfg['fuse']})" if cfg.get("fuse") else ""
        return (
            f"rerank {cfg['reranker']['model']} over top {cfg['candidates']} of "
            f"[{_retriever_summary(cfg['base'])}]{fuse}"
        )
    if cfg["type"] == "rewrite":
        return (
            f"RRF(k={cfg.get('rrf_k', 60)}, candidates={cfg.get('candidates', 60)}) of "
            f"[{_retriever_summary(cfg['base'])}] searched with the query and with search "
            f"terms {cfg['rewriter']['prompt_version']} ({cfg['rewriter']['model']})"
        )
    if cfg["type"] == "parent_child":
        ch = cfg["children"]
        fuse = (
            f", RRF(k={cfg.get('rrf_k', 60)}) with the page ranking"
            if cfg.get("fuse_with_parent")
            else ""
        )
        return (
            f"parent-child: [{_retriever_summary(cfg['base'])}] over child chunks {ch['version']} "
            f"({ch['min_words']}-{ch['max_words']} words, top {cfg['candidates']}), "
            f"returning pages{fuse}"
        )
    if cfg["type"] == "glossary":
        return (
            f"[{_retriever_summary(cfg['base'])}] with course glossary "
            f"{cfg['glossary']['version']} (search-only query expansion)"
        )
    if cfg["type"] == "dense":
        ctx = (
            f" + context sentences {cfg['enrichment']['version']}" if cfg.get("enrichment") else ""
        )
        return f"dense {cfg['embedder']['model']}{ctx}"
    return f"bm25 k1={cfg['k1']} b={cfg['b']}"


def _hit_summary(chunk: Chunk, score: float, rank: int, labels) -> dict:
    return {
        "rank": rank,
        "chunk_id": chunk.chunk_id,
        "location": f"{chunk.source_id}#p{','.join(map(str, chunk.pages))}",
        "score": score,
        "relevance": chunk_relevance(chunk.source_id, chunk.pages, labels),
        "heading": " > ".join(chunk.heading_path),
    }


def write_report(result: dict, reports_dir: Path, show_top: int = 5) -> Path:
    reports_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{result['experiment_id']}-{result['config']['config_version']}"
    (reports_dir / f"{stem}.json").write_text(
        json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    cfg = result["config"]
    m = result["metrics"]
    keys = list(m)
    lines = [
        f"# Retrieval experiment {result['experiment_id']}",
        "",
        f"- Config `{cfg['config_version']}`: chunking `{cfg['chunking']['version']}` "
        f"(strategy {cfg['chunking']['strategy']}, max {cfg['chunking']['max_words']} words), "
        f"retriever `{cfg['retriever']['type']}`: {_retriever_summary(cfg['retriever'])}",
        f"- Retriever info: {result['retriever_info'] or '-'}",
        f"- Corpus `{result['corpus_version']}` · dataset `{result['dataset']['path']}` "
        f"(sha256 {result['dataset']['sha256'][:12]}) · split `{result['split']}` · "
        f"{result['records']} records",
        f"- Chunks: {result['chunks']['count']} (median {result['chunks']['median_words']} words,"
        f" max {result['chunks']['max_words']}, {result['chunks']['split_pages']} pages split)",
        f"- Timing: index {result['timing']['index_seconds']} s, "
        f"query p50 {result['timing']['query_ms_p50']} ms",
        "- Pilot-sized dataset: indicative only, not statistically strong evidence.",
        "",
        "| scope | records | " + " | ".join(keys) + " |",
        "|---|---|" + "---|" * len(keys),
        f"| all | {result['records']} | " + " | ".join(f"{m[k]:.3f}" for k in keys) + " |",
    ]
    for subject, sm in result["metrics_by_subject"].items():
        lines.append(
            f"| {subject} | {sm['records']} | " + " | ".join(f"{sm[k]:.3f}" for k in keys) + " |"
        )
    lines += ["", "## Per record", ""]
    for row in result["per_record"]:
        rm = row["metrics"]
        lines.append(
            f"### {row['record_id']} ({row['question_type']}) — MRR {rm['mrr']:.2f}, "
            f"recall@10 {rm['recall@10']:.2f}"
            if "recall@10" in rm
            else f"### {row['record_id']} — MRR {rm['mrr']:.2f}"
        )
        lines.append(f"- Query: {row['query'][:200]!r}")
        if row.get("rewritten_query"):
            lines.append(f"- Search terms (rewrite, search only): {row['rewritten_query']!r}")
        if row.get("glossary"):
            g = row["glossary"]
            lines.append(
                f"- Glossary (search only): {', '.join(g['entries'])} added {g['added']!r}"
            )
        lines.append(f"- Required: {', '.join(row['required_pages'])}")
        if row["unreachable_required_pages"]:
            lines.append(
                f"- **No indexed text on:** {', '.join(row['unreachable_required_pages'])}"
            )
        for hit in row["retrieved"][:show_top]:
            lines.append(
                f"  {hit['rank']}. rel {hit['relevance']} · {hit['location']} · "
                f"{hit['score']:.2f} · {hit['heading'][:70]}"
            )
        lines.append("")
    path = reports_dir / f"{stem}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
