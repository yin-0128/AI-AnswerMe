"""Write context sentences for every chunk (contextual enrichment, accuracy-strategy.md S3).

    python scripts/enrich_chunks.py --config configs/experiments/retrieval-0.8-dense-ctx.json
    python scripts/enrich_chunks.py --config ... --limit 20      # spot check first
    python scripts/enrich_chunks.py --config ... --subject operating_systems

Offline and resumable: sentences already in
data/processed/enrichment/<chunking_version>/<enrichment_version>.jsonl are kept, so the run
can be stopped and restarted. Only lecture-note chunks are read; no evaluation data is used.
Needs processed documents (scripts/ingest_corpus.py) and a running Ollama server.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.evaluation.retrieval_eval import load_documents  # noqa: E402
from ai_answerme.generation.llm import OllamaChat  # noqa: E402
from ai_answerme.retrieval.chunking import chunk_corpus  # noqa: E402
from ai_answerme.retrieval.enrichment import (  # noqa: E402
    PROMPT_VERSION,
    ContextStore,
    generate_contexts,
    store_path,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--limit", type=int, help="write at most this many new sentences")
    parser.add_argument("--subject", help="only chunks of this subject_id")
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    cfg = config["retriever"].get("enrichment")
    if not cfg:
        parser.error("the config has no retriever.enrichment block")
    writer_cfg = cfg["writer"]
    if writer_cfg["runtime"] != "ollama":
        parser.error(f"unknown writer runtime: {writer_cfg['runtime']}")

    processed = PROJECT_ROOT / "data/processed"
    chunks = chunk_corpus(load_documents(processed), config["chunking"])
    path = store_path(processed / "enrichment", config["chunking"]["version"], cfg["version"])
    store = ContextStore(path)
    # Neighbours are computed over the whole deck, so filters only choose which chunks to do.
    todo = [c for c in chunks if store.get(c) is None]
    if args.subject:
        todo = [c for c in todo if c.subject_id == args.subject]
    if args.limit is not None:
        todo = todo[: args.limit]
    selected = {c.chunk_id for c in todo}

    writer = OllamaChat(
        writer_cfg["model"],
        writer_cfg.get("base_url", "http://127.0.0.1:11434"),
        writer_cfg.get("options"),
        think=writer_cfg.get("think", False),
    )
    meta = {
        "enrichment": cfg,
        "prompt_version": PROMPT_VERSION,
        "writer": writer.model_info(),
        "chunking": config["chunking"],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(
        f"{len(chunks)} chunks, {len(chunks) - len(store.rows)} without a sentence; "
        f"writing {len(todo)} to {path}"
    )

    started = time.perf_counter()

    def progress(i, n, chunk, context):
        if i == 1 or i % 25 == 0 or i == n:
            rate = (time.perf_counter() - started) / i
            print(
                f"[{i}/{n}] {rate:.1f} s each, ~{rate * (n - i) / 60:.0f} min left | "
                f"{chunk.source_id}#p{chunk.pages[0]}: {context}",
                flush=True,
            )

    done = generate_contexts(chunks, writer, store, cfg, progress, only=selected)
    print(
        f"Wrote {done} sentences in {(time.perf_counter() - started) / 60:.1f} min; "
        f"{len(store.rows)} of {len(chunks)} chunks now have one."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
