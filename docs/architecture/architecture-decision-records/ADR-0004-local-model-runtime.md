# ADR-0004: Local-first model runtime

- **Status:** Accepted for the MVP (2026-12-07): Ollama, qwen3:8b on GPU, qwen3-embedding:0.6b with CPU queries. The model pair is unchanged since; answer quality is measured in [generation-design.md](../../design/generation-design.md).
- **Date:** 2026-12-06

## Context

Target hardware (verified 2026-12-04): RTX 4060 with 8,188 MiB VRAM (about 6.6 GB free at idle), 32 GB RAM, Ryzen 5 5600G. Ollama 0.30.11 is installed. The installed `torch` is the CPU build (`2.12.1+cpu`), so GPU inference through PyTorch would need a CUDA build.

## Proposed decision

- Serve the **answer LLM** through Ollama. Candidate: a Qwen3 ~8B model at 4-bit quantisation (roughly 5–6 GB VRAM), compared against a smaller model (~4B).
- Serve **embeddings** through Ollama or a local sentence-transformers model. Candidate: the Qwen3-Embedding family (smallest size first). Compare against a small established baseline embedder.
- Add a **reranker** (Qwen3-Reranker candidate) only if the Phase 3 evaluation shows a gain that justifies the latency.
- Keep at most one large model resident in VRAM at a time. Embedding runs offline at index time.

## Alternatives

- **llama.cpp server:** more control, more setup. Fallback if Ollama limits arise.
- **Hosted API (e.g. Gemini, Claude):** better quality, but costs money and sends course content off-machine. Excluded from the MVP by the local-first principle. It could serve as an optional *judge* or a comparison point only with explicit approval.

## Decision criteria (measured, not assumed)

Answer-quality rubric scores, citation validity, abstention correctness, TTFT, tokens/s, peak VRAM, and stability on the evaluation set.

## Consequences

Model choice stays reversible. All runs record the model tag, quantisation and runtime version.

## Evidence so far (2026-12-07, embeddings only)

- **Model.** The owner approved Ollama plus Qwen3-Embedding for the dense-retrieval experiment. Model: `qwen3-embedding:0.6b`, digest `ac6da0dfba84`, Q8_0, 1024 dimensions, Ollama 0.30.11. It runs 100% on the GPU.
- **Speed.** Embedding all 2,094 unique chunks from cold takes 54 s. A single query takes about 0.12–0.14 s (p50 136 ms in the experiment).
- **VRAM.** Ollama reports 2.4 GB resident with a 4,096 context. An ~8B Q4 answer model (5–6 GB) alongside it would almost fill the 8 GB card. Phase 4 must measure this, and may need to unload the embedder or use a smaller context.
- **Use `http://127.0.0.1:11434`, not `localhost`.** On this Windows machine `localhost` adds about 2.2 s per request (see fix log).
- **Reproducibility.** Re-embedding the same text on the GPU changes vectors slightly (max absolute difference 0.007). Results are exactly reproducible only from the cached vectors, which `data/indexes/embeddings/` provides.
- **Retrieval quality.** See [retrieval-design.md §5](../../design/retrieval-design.md). Status stays *Proposed* until the answer model is benchmarked.

## Evidence so far (2026-12-07, answer models)

Owner approved pulling `qwen3:8b` (8.2B, Q4_K_M, digest `500a1f067a9f`) and `qwen3:4b` (4.0B, Q4_K_M, `359d7dd4bcda`). Ollama 0.30.11. Spike: `scripts/benchmarks/ollama_fit.py` (synthetic prompt). Other programs already used about 1.6 GB of VRAM at baseline.

| Model | num_ctx | Loaded with embedder? | GPU share | Total VRAM used | Warm speed |
|---|---|---|---|---|---|
| qwen3:8b | 8192 | **No.** Ollama evicted the embedder | 100% | 7.5 GB of 8.2 GB | 46 tok/s |
| qwen3:8b | 4096 | No | 100% | 7.0 GB | 46.5 tok/s |
| qwen3:4b | 8192 | Yes | 100% | 7.7 GB | 80 tok/s |

- **The first cold run of the 8B is slow:** 12 tok/s and a TTFT of 36 s including loading. Warm reloads take about 4 s.
- **Consequence for Phase 4.** The 8B and the embedder do not fit on the GPU together. Every question would swap models, about 4 s each way. Options to measure:
  - (a) embed queries on the CPU (the 0.6B embedder);
  - (b) a smaller embedder context;
  - (c) the 4B answer model, which fits.
- **Problem with qwen3:4b.** `"think": false` is not honoured for it: the reasoning appears inside `response` ("Hmm, the user wants me to…"). The 8B honours the flag. Before using the 4B, test a `/no_think` prompt, an instruct-only tag, or the Ollama update offered (0.40.21). Updating changes the runtime version, so it needs owner approval.

## Owner decision (2026-12-07): qwen3:8b on GPU, query embeddings on CPU

- **Decision.** The owner chose option (a). `configs/retrieval.json` is now `retrieval-0.4-dense-cpuq`, with `query_options: {"num_gpu": 0}`. Chunk vectors still come from the GPU-built cache, and re-indexing uses the default device.
- **Measured** with Ollama 0.30.11 and qwen3:8b loaded:
  - Ollama keeps both models resident: qwen3:8b at 100% GPU, and the embedder at 0% GPU, using about 2.2 GB of system RAM.
  - The 8B is not evicted. A follow-up generation call takes 0.31 s.
  - Query embedding on the CPU takes 140–165 ms warm for a short query, and 272 ms p50 for the evaluation queries, which include parent context. The GPU p50 was 135 ms. The first CPU call takes 1.3 s while the model loads.
- **Ranking parity** on `eval-all-v0.3` (development, 17 records), CPU queries vs GPU queries:
  - Hit@5, Recall@20 and MRR are identical. nDCG@10 is 0.460 vs 0.467.
  - 6 of 17 top-20 lists are identical. The other 11 differ by small reorderings of near-tied chunks, first appearing at rank 3–18.
  - One record changes a metric: OS Q1B-I, where a relevant chunk moves from rank 10 to 11.
  - This is the same order of effect as the GPU's own run-to-run variation (max vector difference 0.007).
- **Status of this ADR:** the runtime (Ollama) and the model pair are decided for the MVP. The 4B answer model was never compared on answer quality. Two other models were (2026-12-17, generation-design.md §3l), and neither was adopted.
