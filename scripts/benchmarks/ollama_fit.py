"""Spike: do the embedder and an answer model fit in VRAM together, and how fast is it?

    python scripts/benchmarks/ollama_fit.py --models qwen3:8b qwen3:4b --num-ctx 8192

For each answer model: unload everything, load the embedder, then generate once with the
answer model (streaming) and record the GPU/CPU split reported by Ollama (/api/ps), total
VRAM used (nvidia-smi), load time, time to first token and generation tokens/s.
Prompt is synthetic (no course content). Results print as JSON.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time
import urllib.request

BASE = "http://127.0.0.1:11434"
PROMPT = (
    "Using only the evidence below, explain in about 150 words how a process moves between "
    "the Ready, Running and Blocked states.\n\nEvidence: A process in the Running state moves "
    "to Blocked when it must wait for an event, to Ready when its time slice expires, and a "
    "Blocked process moves to Ready when the event occurs."
)


def call(path: str, payload: dict | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, headers={"Content-Type": "application/json"}
    )
    return urllib.request.urlopen(req, timeout=600)


def vram_used_mib() -> int:
    out = subprocess.run(
        ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(out.stdout.strip().splitlines()[0])


def unload_all() -> None:
    for m in json.load(call("/api/ps")).get("models", []):
        call("/api/generate", {"model": m["name"], "keep_alive": 0}).read()
    time.sleep(2)


def bench(model: str, embedder: str, num_ctx: int) -> dict:
    unload_all()
    baseline = vram_used_mib()
    call("/api/embed", {"model": embedder, "input": ["warm up"]}).read()
    t0 = time.perf_counter()
    ttft = None
    final = {}
    payload = {
        "model": model,
        "prompt": PROMPT,
        "stream": True,
        "think": False,
        "options": {"num_ctx": num_ctx, "temperature": 0, "seed": 1},
    }
    with call("/api/generate", payload) as resp:
        for line in resp:
            chunk = json.loads(line)
            if ttft is None and chunk.get("response"):
                ttft = time.perf_counter() - t0
            if chunk.get("done"):
                final = chunk
    ps = {m["name"]: m for m in json.load(call("/api/ps")).get("models", [])}
    entry = ps.get(model, {})
    size, size_vram = entry.get("size", 0), entry.get("size_vram", 0)
    return {
        "model": model,
        "num_ctx": num_ctx,
        "loaded_with": sorted(ps),
        "model_gpu_share": round(size_vram / size, 3) if size else None,
        "model_size_mib": round(size / 2**20),
        "vram_used_total_mib": vram_used_mib(),
        "vram_baseline_mib": baseline,
        "first_call_seconds_incl_load": round(time.perf_counter() - t0, 2),
        "load_seconds": round(final.get("load_duration", 0) / 1e9, 2),
        "ttft_seconds_incl_load": round(ttft, 2) if ttft else None,
        "eval_tokens": final.get("eval_count"),
        "tokens_per_second": round(final["eval_count"] / (final["eval_duration"] / 1e9), 1)
        if final.get("eval_duration")
        else None,
        "prompt_tokens": final.get("prompt_eval_count"),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--models", nargs="+", default=["qwen3:8b", "qwen3:4b"])
    ap.add_argument("--embedder", default="qwen3-embedding:0.6b")
    ap.add_argument("--num-ctx", type=int, default=8192)
    args = ap.parse_args()
    version = json.load(call("/api/version"))["version"]
    results = [bench(m, args.embedder, args.num_ctx) for m in args.models]
    print(json.dumps({"ollama": version, "results": results}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
