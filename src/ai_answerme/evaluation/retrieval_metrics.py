"""Retrieval metrics against page-level relevance labels (docs/evaluation/evaluation-framework.md).

Labels are ``relevant_locations`` from evaluation records: (source_id, page) -> relevance,
2 = contains the answer, 1 = partial or supporting.

Definitions (fixed before looking at scores):
- A chunk's relevance is the highest label of any page it covers (0 if none).
- *Required pages* are the relevance-2 pages; a record with none uses its relevance-1 pages.
- Hit@K: 1 if any of the top K chunks covers a required page.
- Recall@K: fraction of required pages covered by the top K chunks (page-level). Records
  with many labelled pages (e.g. 15 subnetting slides) cannot reach 1.0 at small K.
- Precision@K: fraction of the top K chunks with relevance >= 1.
- MRR: 1 / rank of the first chunk covering a required page within the retrieved list.
- nDCG@K: graded gain 2^rel - 1; the ideal ranking uses every chunk of the subject.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

Labels = dict[tuple[str, int], int]


def labels_from_record(record: dict) -> Labels:
    labels: Labels = {}
    for loc in record["relevant_locations"]:
        for page in loc["pages"]:
            key = (loc["source_id"], page)
            labels[key] = max(labels.get(key, 0), loc["relevance"])
    return labels


def required_pages(labels: Labels) -> set[tuple[str, int]]:
    top = max(labels.values(), default=0)
    return {k for k, v in labels.items() if v == top and v > 0}


def chunk_relevance(source_id: str, pages: Sequence[int], labels: Labels) -> int:
    return max((labels.get((source_id, p), 0) for p in pages), default=0)


def _dcg(relevances: Sequence[int]) -> float:
    return sum((2**rel - 1) / math.log2(i + 2) for i, rel in enumerate(relevances))


def record_metrics(
    ranked: Sequence[tuple[str, Sequence[int]]],
    labels: Labels,
    candidate_pool: Sequence[tuple[str, Sequence[int]]],
    ks: Sequence[int],
    ndcg_k: int,
) -> dict[str, float]:
    """``ranked``: (source_id, pages) of retrieved chunks, best first.
    ``candidate_pool``: every chunk that could have been retrieved (for ideal nDCG)."""
    required = required_pages(labels)
    covers = [{(s, p) for p in pages} & required for s, pages in ranked]
    rels = [chunk_relevance(s, pages, labels) for s, pages in ranked]

    out: dict[str, float] = {}
    for k in ks:
        covered = set().union(*covers[:k]) if covers[:k] else set()
        out[f"hit@{k}"] = 1.0 if covered else 0.0
        out[f"recall@{k}"] = len(covered) / len(required) if required else 0.0
        out[f"precision@{k}"] = sum(1 for r in rels[:k] if r > 0) / k
    first = next((i for i, c in enumerate(covers) if c), None)
    out["mrr"] = 1.0 / (first + 1) if first is not None else 0.0
    ideal = sorted((chunk_relevance(s, p, labels) for s, p in candidate_pool), reverse=True)
    idcg = _dcg(ideal[:ndcg_k])
    out[f"ndcg@{ndcg_k}"] = _dcg(rels[:ndcg_k]) / idcg if idcg else 0.0
    return out


def mean_metrics(rows: Sequence[dict[str, float]]) -> dict[str, float]:
    if not rows:
        return {}
    return {key: round(sum(r[key] for r in rows) / len(rows), 4) for key in rows[0]}
