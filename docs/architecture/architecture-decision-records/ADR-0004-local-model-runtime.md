# ADR-0004: Local-first model runtime

- **Status:** Proposed. Benchmark pending (Phase 4/6).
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
