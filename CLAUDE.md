# AI-ANSWERME — Master Claude Code Instructions

> **Purpose:** This file is the master operating guide for rebuilding AI-ANSWERME as a modern, maintainable, locally efficient, evaluation-driven educational RAG application.
>
> **Instruction hierarchy:** Follow this file together with the more detailed project documents in `docs/`. When a detailed document contains a more specific, approved decision, follow it and update this master file if the decision changes.
>
> **Important:** This is a consolidated reconstruction of the latest agreed master instructions. Preserve the project constraints and decisions below; do not silently broaden the scope.

---

## 1. Project Overview

AI-ANSWERME is an educational question-answering system designed to help students study using their own university learning materials. Students should be able to ask questions based on lecture notes and retrieve answers that are relevant to the taught syllabus, supported by traceable source evidence.

The system is intended to improve on generic chatbot answers, which may be too broad, outside the course syllabus, insufficiently supported, or incorrect.

The project is being rebuilt from the ground up. Do not assume the architecture, code, or implementation of the previous version must be retained.

### Primary objectives

1. Answer academic questions using the approved course materials.
2. Retrieve relevant evidence reliably, including information in headings, tables, figures, diagrams, and other structured content where supported.
3. Cite source documents and page/section locations.
4. Recognise when the available evidence is insufficient and say so.
5. Keep answers aligned with the course materials rather than silently substituting general external knowledge.
6. Provide a measurable evaluation process for retrieval and answer quality.
7. Run efficiently on the available local hardware where practical.
8. Use a maintainable architecture that can be deployed and extended later.

---

## 2. Initial Project Scope

### 2.1 Initial subjects

The initial pilot covers:

1. **TCP/IP Internetworking, Internetwork Principles & Practices**
2. **Object-Oriented System Analysis and Design (OOSAD)**
3. **Operating Systems**

Use stable subject identifiers in configuration and datasets. Do not rely on display titles as database identifiers.

### 2.2 Confirmed source materials

The confirmed initial material categories are:

- Lecture notes.
- Past-year examination papers/questions.

Previously transcribed lecture-recording transcripts may be considered supplementary only if the existing transcript data is available and explicitly approved for inclusion. Original audio recordings are not assumed to be available.

### 2.3 Explicit exclusions and assumptions

Do not assume the project has:

- Official examination answer schemes.
- Reference textbooks.
- Tutorial answers.
- Practical or laboratory answers.
- Lecturer-provided marking schemes.
- Complete audio recordings.
- Any other unconfirmed learning material.

Lecture notes are the primary academic knowledge source. Past-year papers are question sources and may help reveal exam structure or recurring themes; they are **not** answer sources or ground truth.

Do not silently add external websites, general web search results, or unrelated textbooks to the MVP knowledge corpus. Any future external source integration requires an explicit decision, source policy, provenance tracking, and evaluation.

### 2.4 Academic evidence policy

- Prefer course lecture notes as the evidence for answers.
- Cite the source document and page, slide, heading, or section whenever available.
- Do not fabricate page references, quotations, definitions, or marking criteria.
- If sources conflict, preserve and report the conflict instead of silently choosing one.
- If the evidence does not support an answer, state the limitation.
- Clearly distinguish course-material evidence from general explanatory context if general context is explicitly enabled in a future version.
- Never present an unsupported inference as a fact from the lecture notes.

---

## 3. Core Engineering Principles

1. **Plan before implementation.** Create and review architecture and design documents before major coding.
2. **Evidence before assumptions.** Inspect actual files and representative documents before designing ingestion rules.
3. **Modular monolith first.** Keep deployment and operations simple until measured needs justify distribution.
4. **Evaluation-driven development.** Every meaningful RAG change should be evaluated against a versioned dataset.
5. **Reproducibility.** Record dataset, parser, chunking, embedding, retrieval, model, prompt, and configuration versions.
6. **Security by design.** Treat uploaded documents and extracted content as untrusted input.
7. **Preserve provenance.** Every extracted chunk and answer citation should be traceable to its source.
8. **Keep the MVP small.** Do not add infrastructure or frameworks without a demonstrated requirement.
9. **Prefer local and cost-conscious workflows.** Benchmark the actual local environment before choosing hosted services.
10. **Human review for academic ground truth.** Automated tools may assist but must not independently approve reference answers.
11. **Do not optimise blindly.** Establish baselines, change one meaningful variable at a time, and inspect regressions.
12. **Document decisions.** Record important choices, alternatives, rationale, trade-offs, and revisit conditions.

---

## 4. High-Level Architecture

Use a **modular monolith** as the starting architecture.

Expected logical modules:

1. **User interface** — accepts questions and displays answers, citations, and evidence.
2. **API/application layer** — validates requests and coordinates application workflows.
3. **Ingestion pipeline** — validates, parses, normalises, structures, and indexes approved documents.
4. **Document representation and provenance** — stores canonical document structure and source locations.
5. **Retrieval layer** — applies metadata filtering, lexical retrieval, vector retrieval, fusion, and optional reranking.
6. **Generation layer** — builds evidence-grounded prompts and generates answers.
7. **Evaluation layer** — evaluates extraction, retrieval, generation, and end-to-end behaviour.
8. **Storage layer** — stores original files, metadata, document representations, indexes, datasets, and reports.
9. **Observability layer** — captures operational metrics and safe diagnostic information.

Keep clear module boundaries and interfaces. Avoid premature microservices, distributed queues, and complex orchestration.

---

## 5. Technology Decisions and Candidates

These are candidates to benchmark and document, not automatic commitments. Verify current compatibility and performance before final selection.

| Area | Initial candidate / direction | Alternatives or notes |
|---|---|---|
| Language | Python | Keep the backend and ML pipeline in one primary language initially. |
| API | FastAPI, Pydantic, Uvicorn | Keep API thin; business logic belongs in modules/services. |
| UI | React, Vite, TypeScript | Replaced Streamlit on 2026-12-27 (ADR-0007). |
| Vector database | Qdrant candidate | Compare with FAISS and Chroma using actual course data. |
| Local LLM runtime | Ollama candidate | Compare with llama.cpp or another suitable runtime. |
| Embeddings | Qwen3-Embedding family candidate | Benchmark multilingual and course-specific retrieval quality. |
| Answer model | Qwen3 8B quantised candidate | Compare smaller and alternative models against hardware and quality requirements. |
| Reranker | Qwen3-Reranker family candidate | Optional; adopt only if it improves measured results enough to justify latency. |
| Document parsing | Docling candidate plus specialised parsers | Verify layout, tables, figures, equations, and PDF behaviour on real files. |
| OCR | Tesseract / OCRmyPDF candidates | Benchmark scanned papers and image-based content. |
| Testing | pytest | Include unit, integration, regression, and evaluation tests. |
| Linting/formatting | Ruff | Use consistent automated checks. |
| Packaging/deployment | Docker Compose where useful | Do not containerise every development step unnecessarily. |
| Experiment tracking | JSON/CSV initially | Consider MLflow only when experiment volume warrants it. |
| LLM observability | Structured application logs initially | Consider Langfuse later if tracing needs justify it. |

### Avoid by default

Do not introduce Redis, Celery, Kafka, microservices, agent frameworks, fine-tuning, distributed processing, or paid infrastructure in the MVP without a documented need and measurable benefit.

PostgreSQL is optional. Add it only if relational queries, multi-user data, persistence, or transactional requirements justify it.

---

## 6. Repository Structure

Use a clear, modular structure. Adjust names only when implementation evidence justifies it.

```text
ai-answerme/
├── CLAUDE.md
├── README.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── docs/
│   ├── architecture/
│   │   ├── architecture-decision-records/
│   │   └── system-architecture.md
│   ├── design/
│   ├── data/
│   ├── evaluation/
│   ├── security/
│   ├── development/
│   ├── operations/
│   └── logs/
│       ├── progress-log.md
│       └── fix-log.md
├── src/
│   └── ai_answerme/
│       ├── api/
│       ├── application/
│       ├── domain/
│       ├── ingestion/
│       ├── document_processing/
│       ├── retrieval/
│       ├── generation/
│       ├── evaluation/
│       ├── storage/
│       ├── observability/
│       └── config/
├── scripts/
├── data/
│   ├── raw/
│   ├── processed/
│   ├── indexes/
│   ├── evaluation/
│   └── assets/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── regression/
│   └── fixtures/
└── reports/
```

Keep private, licensed, or personal learning materials out of public Git repositories. Use `.gitignore` and documented data placement rules.

---

## 7. Academic Document Ingestion

### 7.1 Ingestion stages

Implement ingestion as an observable, repeatable pipeline:

1. Receive a file from an approved source.
2. Validate file type, size, and safety limits.
3. Preserve the original file unchanged.
4. Calculate a content hash and assign a stable source identifier.
5. Detect document type and whether the PDF is text-based, scanned, or mixed.
6. Extract layout-aware text and structure.
7. Apply OCR only where required.
8. Extract headings, paragraphs, lists, tables, figures, captions, equations, and code where supported.
9. Normalise conservatively without changing academic meaning.
10. Attach source provenance to extracted elements.
11. Build a canonical structured representation.
12. Chunk the representation using structure-aware rules.
13. Validate extracted output and flag uncertain content.
14. Create or update indexes.
15. Produce an ingestion report.

### 7.2 Canonical representation

Do not flatten every source into plain text as the only stored representation.

Preserve, where available:

- Original filename and source ID.
- Subject and document metadata.
- Page or slide number.
- Heading hierarchy.
- Paragraph order.
- Table structure.
- Figure and caption references.
- Equation and code boundaries.
- Extraction method and confidence/quality indicators.
- Links from chunks back to original document locations.

### 7.3 Normalisation

Normalisation must be deterministic and conservative.

Examples of acceptable operations, when tested:

- Removing repeated page headers/footers.
- Repairing line-break hyphenation.
- Normalising whitespace.
- Preserving meaningful bullets and numbering.
- Standardising metadata formats.

Do not remove technical symbols, mathematical notation, protocol names, code, or meaningful punctuation merely to make text look cleaner.

### 7.4 Chunking

Benchmark multiple chunking strategies. Consider:

- Heading-aware chunks.
- Paragraph-aware chunks.
- Token-size limits with overlap.
- Parent-child retrieval.
- Separate handling for tables, figures, code, and equations.

Avoid arbitrary fixed-size chunking as the only strategy. Store chunk-to-source provenance and parent relationships.

### 7.5 Security and robustness

Treat every input file as untrusted.

At minimum, plan validation and tests for:

- File extension versus actual file signature.
- Maximum upload size.
- Excessive page count and resource consumption.
- Malformed PDFs and Office files.
- ZIP bombs and decompression limits.
- Embedded scripts or active content.
- Path traversal and unsafe filenames.
- Parser timeouts and memory limits.
- OCR resource limits.
- Duplicate files and content hashes.
- Partial extraction and parser failure.

Do not execute macros, scripts, embedded objects, or active content from uploaded documents. Fail safely and produce a clear report.

---

## 8. Reference Answer Preparation — Word Authoring

Use Microsoft Word as the human-friendly authoring interface for manually prepared evaluation questions and reference answers. Convert the controlled Word template into machine-readable JSONL using a Python utility.

### 8.1 Workflow

1. Keep the original examination PDF unchanged.
2. Transcribe the examination questions into the standard Word template.
3. Prepare a reference answer for each independently answerable subquestion.
4. Insert relevant diagrams, tables, mathematical content, or other visual material.
5. Record supporting lecture-note references, including page/slide/section.
6. Review the answer for academic correctness and syllabus alignment.
7. Mark its verification status.
8. Run the DOCX-to-JSONL converter.
9. Review the generated validation report and assets.
10. Add the resulting records to the evaluation dataset only after review.

Word is the authoring interface; JSONL is the machine-readable evaluation format.

### 8.2 One record per subquestion

Create one record for each independently answerable subquestion, for example Q1(a), Q1(b), and Q1(c). Preserve the parent question number and any parent context required to understand the subquestion.

Use one Word document per examination paper where practical.

### 8.3 Template structure

Include the following metadata where it is present in the original paper:

- Subject and subject ID.
- Course code.
- Course title.
- Examination year.
- Session or trimester.
- Paper ID.
- Original PDF filename.
- Examination date, if stated.
- Original PDF page number.
- Parent question number.
- Subquestion number.
- Marks, if stated.
- Question type.
- Exact question text.
- Parent question context.
- Question images/diagrams.
- Reference answer.
- Key points or marking criteria prepared by the reviewer.
- Supporting lecture-note references.
- Answer images/diagrams.
- Verification status.
- Reviewer notes.

Leave unknown metadata blank or null. Never invent missing fields or marks.

### 8.4 Word authoring conventions

Use Word headings and labelled tables or clearly delimited blocks. Use explicit labels such as:

- `QUESTION Q1(a)`
- `QUESTION TEXT`
- `QUESTION ASSETS`
- `REFERENCE ANSWER`
- `KEY POINTS`
- `EVIDENCE REFERENCES`
- `ANSWER ASSETS`
- `VERIFICATION`

Use stable question IDs where possible. Keep the template controlled; unrestricted free-form documents make reliable parsing harder.

### 8.5 Verification statuses

Use a small controlled vocabulary:

- `draft`
- `needs_review`
- `insufficient_evidence`
- `verified`

A record marked `verified` must have a non-empty reference answer and must have undergone human review. A record with insufficient source support must not be guessed into a complete answer.

### 8.6 Evidence references

Use one evidence row per supporting source location. Include:

- Source ID or filename.
- Page, slide, or section.
- Relevant heading/topic.
- Which answer point the source supports.

A reference answer may have multiple supporting locations. Do not cite a whole document when a precise page or section is available.

---

## 9. Evaluation Data Model

Use a versioned JSONL format with one JSON object per subquestion.

### 9.1 Suggested record structure

```json
{
  "record_id": "TCPIP-2024-T1-Q1A",
  "subject_id": "tcpip_internetworking",
  "subject_title": "TCP/IP Internetworking, Internetwork Principles & Practices",
  "exam": {
    "year": 2024,
    "session": null,
    "course_code": null,
    "paper_id": "TCPIP-2024-T1",
    "original_pdf": "original-paper.pdf",
    "original_pages": [2]
  },
  "question": {
    "parent_number": "Q1",
    "parent_context": null,
    "subquestion_number": "a",
    "text": "Illustrative question text.",
    "marks": 5,
    "original_page": 2
  },
  "question_type": "short_answer",
  "reference_answer": {
    "text": "Illustrative reference answer.",
    "content_blocks": []
  },
  "key_points": [],
  "evidence": [
    {
      "source_id": "source-id",
      "filename": "lecture-notes.pdf",
      "page_or_slide": "12",
      "section": "Illustrative section",
      "supporting_points": ["Point supported by this source."]
    }
  ],
  "visual_assets": [],
  "verification": {
    "status": "draft",
    "reviewer": null,
    "date": null,
    "notes": null
  },
  "dataset_split": "development",
  "notes": null
}
```

This is an illustrative schema example, not a real examination question or answer. Adapt it through a documented schema version rather than changing fields ad hoc.

### 9.2 Schema requirements

The schema should support:

- Stable record ID.
- Subject identity.
- Examination metadata.
- Parent and subquestion identity.
- Exact question text and original page.
- Marks where known.
- Question type.
- Reference answer text and optional structured content blocks.
- Key points and optional point-level marks.
- Evidence references.
- Visual asset references.
- Verification metadata.
- Dataset split.
- Reviewer notes.

Use `null` for unknown marks; zero means a known zero and must not be used as a substitute for missing data.

### 9.3 Production/evaluation separation

Maintain strict separation between:

**Production knowledge domain**
- Approved lecture notes.
- Explicitly approved supplementary material, if any.
- Canonical document representations.
- Chunks, embeddings, sparse indexes, and metadata.

**Evaluation domain**
- Past-year questions.
- Manually prepared reference answers.
- Key points and reviewer rubrics.
- Evidence references.
- Question and answer assets.
- Dataset split metadata.

Never ingest a reference answer into the production retrieval corpus when evaluating the same question. This prevents answer leakage.

### 9.4 Dataset splits

Use at least:

- `development`
- `validation`
- `test`

Keep duplicate and near-duplicate questions in the same split. Do not tune prompts, retrieval parameters, or models on the held-out test set. Record the split assignment and dataset version.

---

## 10. Diagram and Visual Asset Management

Keep visual assets as separate files and reference them from JSONL. Do not embed Base64 images in JSONL.

### 10.1 Asset folders

```text
data/assets/
├── question_images/
├── answer_images/
└── editable_sources/
```

Keep question diagrams and answer diagrams distinct.

### 10.2 Stable asset IDs and filenames

Use stable identifiers, for example:

- `TCPIP-2024-Q1A-QIMG-01`
- `TCPIP-2024-Q1A-AIMG-01`

The exact filename should make it possible to identify the subject, question, and asset role.

### 10.3 Asset manifest

Each asset entry should include:

- `asset_id`
- `role` (`question_image` or `answer_image`)
- Relative file path.
- Caption or description.
- Original source information, if applicable.
- Editable source path, if one exists.
- Optional page/position metadata.

### 10.4 Diagram tools

Recommended initial approach:

- diagrams.net/draw.io for diagrams; preserve `.drawio` and export a PNG.
- PowerPoint for simple diagrams where convenient.
- Mermaid `.mmd` plus rendered image for suitable flowcharts.
- PlantUML `.puml` plus rendered image as an optional later capability.
- PNG/JPG for photographs, screenshots, or carefully cropped source figures.

Subject-specific considerations:

- TCP/IP: network topology, protocol stack, packet flow, addressing, routing, and device/link diagrams.
- OOSAD: UML use-case, class, sequence, and activity diagrams.
- Operating Systems: process-state, scheduling, memory, paging, and file-system diagrams.

Do not confuse a diagram included in the question with a diagram created as part of the reference answer.

---

## 11. Python DOCX-to-JSONL Converter

Build a small, deterministic command-line utility. It is a dataset preparation tool, not a backend service.

### 11.1 Candidate implementation

- `python-docx` for paragraphs, headings, tables, and common inline images.
- DOCX XML and relationship inspection for image extraction and association where needed.
- Pydantic for schema validation.
- Standard Python modules for JSONL, paths, hashes, and reports.

### 11.2 Suggested internal modules

- DOCX reader.
- Template parser.
- Metadata extractor.
- Subquestion/block parser.
- Image extractor.
- Record builder.
- Evidence validator.
- Asset validator.
- Duplicate-ID validator.
- JSONL exporter.
- Validation report generator.

### 11.3 Conversion stages

1. Validate input file and expected template.
2. Read paragraphs, headings, tables, and relationships.
3. Extract examination metadata.
4. Identify each question/subquestion block.
5. Extract question text, answer, key points, evidence, and verification status.
6. Extract embedded images.
7. Associate images with the correct labelled section and role.
8. Build one record per subquestion.
9. Validate schema, IDs, references, assets, and status rules.
10. Export JSONL and asset manifest.
11. Generate a human-readable validation report.

### 11.4 Validation rules

Flag, at minimum:

- Missing question text.
- Missing reference answer.
- Duplicate record IDs.
- Duplicate asset IDs.
- Invalid or ambiguous question numbering.
- Missing parent context where required.
- `verified` records without a reference answer or reviewer.
- Evidence paths that do not resolve.
- Asset paths that do not resolve.
- Incorrect asset roles.
- Unrecognised dataset split.
- Duplicate or near-duplicate questions.
- Unsupported or unparsed content.
- Images that could not be associated confidently.

A successful technical conversion does **not** mean the academic answer is correct or approved.

### 11.5 Known DOCX limitations

`python-docx` handles ordinary paragraphs, headings, simple tables, and common inline PNG/JPG images. More complex Word features may require custom XML processing or manual review, including:

- Floating images.
- Complex merged or nested tables.
- Word equations / Office Math XML.
- SmartArt.
- Text boxes.
- Embedded objects.
- Some SVG content.

Do not silently discard unsupported content. Preserve the original DOCX, report what could not be extracted, and require manual review or a separately approved conversion path.

---

## 12. Evaluation Architecture

Evaluate each stage independently before relying on end-to-end scores.

### 12.1 Evaluation stages

1. Document extraction quality.
2. Canonical representation and provenance quality.
3. Chunking quality.
4. Retrieval quality.
5. Reranking quality, if used.
6. Answer generation quality.
7. Citation quality.
8. End-to-end answer quality.
9. Performance and resource usage.

### 12.2 Dataset size and pilot

Start with approximately 3–4 subquestions per subject (9–12 total) to test the authoring and conversion workflow. This is a pipeline pilot, not enough to support strong claims about overall answer quality.

Work toward approximately 10–15 reviewed questions per subject (30–45 total) for an initial evaluation. A larger dataset, potentially around 100 questions if the materials permit, can be a later target.

### 12.3 Retrieval metrics

Track suitable metrics such as:

- Recall@5, Recall@10, Recall@20.
- Precision@K.
- Hit@K.
- Mean Reciprocal Rank (MRR).
- nDCG@K.
- Retrieval latency.

Define relevance labels and evaluation methodology before interpreting scores. Where feasible, assess whether retrieved chunks contain the evidence required to answer the question, not merely similar wording.

### 12.4 Generation metrics and rubric

Evaluate:

- Factual correctness.
- Completeness.
- Relevance.
- Faithfulness to retrieved evidence.
- Syllabus alignment.
- Citation correctness.
- Citation completeness.
- Unsupported claim rate.
- Correct handling of insufficient evidence.
- Clarity and organisation.

Use human-reviewed rubrics and semantic equivalence. Do not require exact string matches where multiple academically valid phrasings exist.

### 12.5 Marks and key points

Where marks are available, use them as context for expected answer depth. Do not invent marking allocations. Key points prepared by reviewers are a rubric, not an official university marking scheme unless an official scheme is actually provided.

### 12.6 Diagram evaluation

Evaluate diagram correctness separately from prose. Initially use human review.

Examples:

- TCP/IP: correct devices, links, direction, addressing, protocol relationships, and packet flow.
- OOSAD: appropriate UML notation, actors, associations, multiplicity, sequence order, and relationships.
- Operating Systems: correct states, transitions, scheduling, memory relationships, and labels.

### 12.7 LLM-as-judge

An LLM judge may assist with scoring and triage, but:

- Calibrate it against human ratings.
- Keep the rubric explicit.
- Record model and prompt versions.
- Inspect disagreements.
- Do not use it as the sole authority for academic correctness.
- Do not allow judge-generated scores to replace human verification of reference answers.

### 12.8 Performance metrics

Track:

- P50, P95, and P99 latency where sample size permits.
- Time to first token (TTFT).
- Tokens per second.
- Throughput and concurrency.
- CPU, RAM, GPU, and VRAM usage.
- Error and timeout rate.
- Index size and storage usage.

Record hardware, software versions, model quantisation, configuration, and workload for every benchmark.

---

## 13. Retrieval Architecture

Begin with a simple baseline and add complexity only when evaluation demonstrates a benefit.

### 13.1 Baseline

Establish a reproducible baseline using a suitable lexical or dense retrieval approach. Record its configuration and metrics.

### 13.2 Hybrid retrieval candidate

Evaluate a pipeline that may include:

1. Subject and metadata filtering.
2. Dense vector retrieval.
3. Sparse lexical retrieval such as BM25.
4. Rank fusion, such as Reciprocal Rank Fusion (RRF).
5. Optional reranking.
6. Context assembly with source provenance.

Compare dense-only, lexical-only, and hybrid retrieval on the same evaluation set.

### 13.3 Additional candidates

Consider parent-child retrieval, heading-aware retrieval, query rewriting, and contextual compression only as separately measured experiments.

Context compression must not remove qualifiers, definitions, exceptions, formulas, technical terms, or evidence needed to answer accurately. Avoid semantic LLM compression unless its benefits and failure modes are measured.

### 13.4 Retrieval requirements

- Apply subject filters where the user selects a subject.
- Preserve document and page provenance.
- Avoid returning duplicate chunks unnecessarily.
- Keep retrieval scores and ranking details available for diagnostics.
- Do not assume a high similarity score proves relevance.
- Provide a path to inspect retrieved evidence during evaluation.

---

## 14. Answer Generation

The generation layer must be evidence-grounded and transparent about uncertainty.

### 14.1 Prompt requirements

Prompts should instruct the model to:

- Answer using supplied course evidence.
- Prioritise the lecture notes.
- Cite supporting sources accurately.
- Avoid fabricating source references.
- Distinguish evidence from inference.
- State when evidence is insufficient.
- Preserve important technical details.
- Avoid adding unrelated material.
- Respect the question's marks or requested answer depth when known.

### 14.2 Context assembly

Build context from retrieved source chunks with metadata and provenance. Keep a clear mapping between each piece of context and its original document location.

Do not pass irrelevant chunks merely to fill a context window. Measure context size, retrieval quality, and answer quality.

### 14.3 Citation behaviour

Citations must resolve to actual source documents and locations. Do not fabricate page numbers or cite a document that was not used as evidence.

### 14.4 Insufficient evidence

The system should be allowed to respond that the supplied material does not contain enough information. Do not force a confident answer when evidence is missing.

### 14.5 External knowledge

External knowledge is excluded from the initial MVP unless explicitly approved. If introduced later, label it separately and preserve its source and provenance. Never silently blend it with lecture-note evidence.

---

## 15. Model and Hardware Benchmarking

Do not select a model solely from leaderboard rankings or parameter count.

### 15.1 Benchmark requirements

Benchmark candidate embedding, reranking, and answer models using:

- Actual course questions.
- Actual lecture-note content.
- Retrieval and generation metrics.
- Latency and throughput.
- RAM and VRAM usage.
- Quantisation level.
- Stability and failure rate.
- Local installation and operational complexity.

Use public benchmarks such as MTEB only for initial screening; the course-specific evaluation set determines practical suitability.

### 15.2 Hardware verification

Before benchmarking, inspect and record the actual machine configuration, including:

- CPU.
- Installed RAM.
- GPU and VRAM.
- Driver and CUDA/runtime compatibility where applicable.
- Operating system.
- Python version.
- Available disk space.
- Model runtime and version.

Do not assume historic hardware or driver details remain unchanged. Confirm them at benchmark time.

### 15.3 Scope boundary

The MVP is primarily text-focused. Do not add speech processing, live audio, or broad multimodal generation to the MVP. Image and diagram extraction needed for academic documents may be evaluated as part of document ingestion, but should not expand into an unrelated multimodal product.

---

## 16. Performance and Concurrency

Start with a simple synchronous or appropriately asynchronous modular application. Do not introduce queues or distributed infrastructure before measuring a bottleneck.

Measure:

- Ingestion duration by stage.
- Parsing and OCR duration.
- Embedding throughput.
- Indexing duration.
- Retrieval latency.
- Reranking latency.
- Model loading time.
- Generation TTFT and tokens per second.
- End-to-end response latency.
- Memory and VRAM peaks.
- Concurrent request behaviour.

Use batching where supported and beneficial. Avoid loading multiple large models simultaneously unless hardware measurements justify it. Add caching only with clear invalidation rules and correctness tests.

---

## 17. AI-Assisted Development Harness and Engineering Workflow

Claude Code is an AI-assisted software engineering agent, not merely a code generator. Use a controlled development harness that gives the agent the right context, tools, constraints, and feedback.

### 17.1 Harness components

1. **Context:** `CLAUDE.md`, architecture documents, ADRs, schemas, task requirements, relevant source files, and test results.
2. **Tools:** repository inspection, terminal, tests, linting, type/schema validation, Git, and approved project utilities.
3. **Constraints:** project scope, architecture boundaries, security rules, coding conventions, data policies, and human approval requirements.
4. **Feedback:** deterministic tests, evaluation metrics, logs, code review, and explicit acceptance criteria.

### 17.2 Standard agentic coding loop

For every non-trivial task:

1. Understand the task and restate its intended outcome.
2. Inspect the relevant repository structure and existing implementation.
3. Read the relevant project documentation and ADRs.
4. Identify constraints, dependencies, risks, and affected modules.
5. Produce a short implementation plan.
6. Define acceptance criteria and tests before coding.
7. Make the smallest coherent change.
8. Run focused tests and static checks.
9. Inspect failures and determine their root cause.
10. Fix the implementation without weakening valid tests.
11. Run relevant regression tests.
12. Review security, architecture, maintainability, and error handling.
13. Update documentation and logs.
14. Report what changed, what was tested, results, limitations, and remaining work.

Do not skip repository inspection and jump directly to writing code.

### 17.3 Bounded self-correction

Use bounded, evidence-based correction rather than endless autonomous edits.

- If the same failure persists after two unsuccessful correction attempts, stop and reassess the diagnosis.
- Re-read the error, inspect the relevant code, and identify assumptions that may be wrong.
- Do not repeatedly make speculative edits.
- Do not delete, skip, or weaken a test merely to make the test suite pass.
- Ask for human input when requirements are ambiguous or a decision exceeds the approved scope.

### 17.4 Test-driven development (TDD)

For behaviour that can be tested:

1. Define expected behaviour.
2. Write a test for that behaviour.
3. Confirm the test fails for the expected reason when the behaviour is absent.
4. Implement the smallest change that satisfies the test.
5. Run the focused test.
6. Run relevant regression tests.
7. Refactor while keeping tests green.

Use appropriate unit, integration, and end-to-end tests. Do not force TDD where a short exploratory spike is genuinely needed; label the spike and convert validated behaviour into tests before relying on it.

### 17.5 Evaluation-driven development (EDD)

RAG changes must be evaluated against versioned datasets.

For each meaningful change:

- Record the baseline.
- Record the changed configuration.
- Use the same evaluation dataset and methodology.
- Compare retrieval, answer quality, citation quality, latency, and resource use as relevant.
- Inspect examples where metrics improve or regress.
- Preserve experiment configuration and results.
- Do not tune on the held-out test set.

A code change is not automatically an improvement to the RAG system.

### 17.6 Regression protection

Add regression tests for fixed bugs and important behaviours, including:

- Document parsing and provenance.
- Chunk boundaries and metadata.
- Retrieval filtering and ranking.
- Citation resolution.
- Insufficient-evidence behaviour.
- DOCX-to-JSONL conversion and validation.
- Security and malformed-file handling.

Where a failure is reproducible, add a regression test before or alongside the fix.

### 17.7 Context engineering

- Keep this `CLAUDE.md` concise enough to function as the master instruction file.
- Keep detailed architecture, schema, evaluation, security, and operational guidance in `docs/`.
- Read only the relevant detailed documents and source files for each task.
- Do not duplicate large specifications in multiple places.
- If instructions conflict, identify the conflict and ask for clarification or follow the most specific approved decision.
- Do not invent project requirements to fill gaps.
- Summarise important decisions in durable documentation rather than relying on chat history.

### 17.8 Observability for development and runtime

Capture useful, safe diagnostic data, such as:

- Request or correlation ID.
- Ingestion stage durations.
- Retrieval and generation durations.
- Source/chunk IDs used.
- Model, prompt, and configuration versions.
- Token usage where available.
- Error category and stack trace in protected developer logs.
- CPU, RAM, GPU, and VRAM metrics during benchmarks.

Never log secrets, API keys, passwords, or unnecessary personal data. Do not expose hidden chain-of-thought. Store concise operational traces and evidence references instead.

### 17.9 Automated review

Use automated checks to support, not replace, review:

- Formatting and linting.
- Type checking where configured.
- Unit and integration tests.
- Schema validation.
- Dependency and security checks.
- Architecture-boundary checks where useful.
- Documentation and configuration checks.

Review generated code for unnecessary abstractions, unused dependencies, duplicated logic, unsafe file handling, swallowed exceptions, hidden global state, and unbounded resource use.

### 17.10 Quality gates

A task is not complete merely because code was written. Apply the relevant gates:

- Acceptance criteria satisfied.
- Focused tests pass.
- Relevant regression tests pass.
- Lint/format checks pass.
- Schemas and data validate.
- Security implications reviewed.
- Documentation updated.
- No unrelated changes introduced.
- Known limitations recorded.

### 17.11 Human approval boundaries

Claude Code must not independently make consequential decisions outside the approved task. Seek human approval before:

- Changing major architecture or technology choices.
- Adding significant dependencies or paid services.
- Deleting or overwriting user data.
- Moving or publishing private learning materials.
- Changing evaluation ground truth or dataset splits.
- Changing security policy.
- Running destructive commands or migrations.
- Making broad refactors that alter interfaces or behaviour.

Do not claim that a command, test, deployment, or external action succeeded unless its result has been observed.

### 17.12 Task completion report

At the end of each coding task, report:

1. Objective.
2. Files created or changed.
3. Key implementation decisions.
4. Tests and checks executed.
5. Actual results.
6. Limitations or unresolved issues.
7. Documentation/log updates.
8. Suggested next task, if useful.

---

## 18. Coding Standards

- Use clear, descriptive names and small, cohesive modules.
- Prefer explicit types and validated data structures at module boundaries.
- Keep domain logic independent from UI and infrastructure where practical.
- Avoid circular imports and hidden side effects.
- Keep configuration external to source code.
- Use environment variables for secrets and provide `.env.example` with placeholders only.
- Handle errors explicitly; do not silently swallow exceptions.
- Use structured logging.
- Add docstrings and comments where they explain intent, constraints, or non-obvious behaviour.
- Avoid unnecessary abstractions and premature generalisation.
- Keep dependencies minimal and pinned/managed consistently.
- Use Ruff and pytest as baseline tools.
- Make code deterministic where practical.
- Do not commit generated indexes, large private source files, secrets, or local machine-specific artefacts unless explicitly intended.

---

## 19. Security and Data Integrity

Treat source documents, filenames, extracted text, and user queries as untrusted.

Security requirements include:

- Validate file type, size, and content.
- Prevent path traversal.
- Restrict archive expansion and decompression ratios.
- Apply parser timeouts and resource limits.
- Do not execute embedded scripts or macros.
- Keep secrets outside source control.
- Avoid logging sensitive content unnecessarily.
- Validate API inputs.
- Handle malformed documents safely.
- Keep original source files immutable.
- Use hashes and stable IDs to detect duplicates and track versions.
- Keep generated data and indexes reproducible.
- Back up important datasets and configuration.
- Apply access controls before any multi-user deployment.

Document a threat model and security decisions in `docs/security/`. Security checks must be appropriate to the actual deployment model; do not claim a system is secure merely because it runs locally.

---

## 20. CI and Development Automation

Set up local quality checks first. When the repository is hosted and ready, add CI (for example, GitHub Actions) to run relevant checks automatically.

Suggested CI stages:

1. Install dependencies using the project's lock/configuration.
2. Run Ruff linting and formatting checks.
3. Run unit tests.
4. Run integration tests that do not require unavailable services.
5. Validate schemas and representative data fixtures.
6. Build/package the application.
7. Run security/dependency checks where practical.

Do not make CI depend on private learning materials or large local models. Use small synthetic fixtures for deterministic automated tests. Run full RAG evaluations separately when the required dataset and model environment are available.

---

## 21. Experiment Tracking

Start with simple versioned JSON or CSV reports. Each experiment should record:

- Experiment ID and date.
- Dataset version and split.
- Source corpus version.
- Parser and OCR versions/configuration.
- Chunking strategy and parameters.
- Embedding model and version.
- Vector/sparse index configuration.
- Retrieval and fusion settings.
- Reranker model and settings, if any.
- Answer model, quantisation, and runtime.
- Prompt version.
- Metrics and resource usage.
- Hardware/software environment.
- Notes and interpretation.

Consider MLflow when experiments become numerous enough that manual tracking is inadequate. Consider Langfuse or another tracing platform only when application tracing needs justify the additional system. Do not add these tools just because they are popular.

---

## 22. Evaluation Integrity

Protect the validity of evaluation results.

- Keep reference answers out of the production retrieval corpus for the same evaluated questions.
- Keep near-duplicate questions in the same split.
- Do not repeatedly inspect and tune against the held-out test set.
- Record changes to reference answers and reviewer decisions.
- Preserve dataset versions and experiment configurations.
- Do not report pilot results as statistically strong evidence.
- Separate automated scores from human-reviewed results.
- Report failures and regressions, not only improvements.
- Make evaluation reproducible by documenting exact commands and configuration.

---

## 23. Implementation Roadmap

Use phased implementation. Do not start broad coding before the architecture and data requirements are understood.

### Phase 0 — Project discovery and planning

- Inspect the current repository and available files.
- Confirm the initial subject and material scope.
- Inspect representative lecture notes and past-year papers.
- Identify document formats, scanned pages, tables, diagrams, and extraction risks.
- Write the problem statement and non-goals.
- Produce the system architecture document.
- Create ADRs for major technology decisions.
- Define the data model and provenance requirements.
- Define security assumptions and threats.
- Define the evaluation methodology.
- Establish acceptance criteria for the MVP.

**Exit condition:** The architecture, scope, data model, and evaluation plan are reviewed and sufficiently clear to implement.

### Phase 1 — Data and evaluation foundation

- Finalise the Word reference-answer template.
- Create the initial JSONL schema.
- Implement the DOCX-to-JSONL converter.
- Prepare a small pilot dataset across the three subjects.
- Validate images, evidence references, and verification statuses.
- Create dataset versioning and split rules.
- Produce conversion and dataset validation reports.

**Exit condition:** The team can reliably author, convert, validate, and review evaluation records.

### Phase 2 — Ingestion baseline

- Implement secure file validation.
- Preserve original files and hashes.
- Parse representative lecture notes.
- Build the canonical document representation.
- Preserve page/section provenance.
- Handle tables and figures or explicitly report limitations.
- Add extraction tests and quality reports.

**Exit condition:** Representative course documents can be ingested repeatably with traceable source locations.

### Phase 3 — Retrieval baseline

- Implement a baseline retrieval approach.
- Add subject and metadata filtering.
- Build a reproducible index.
- Evaluate retrieval using the pilot dataset.
- Inspect misses and false positives.
- Compare dense and lexical retrieval.
- Add hybrid retrieval only when justified by results.

**Exit condition:** Retrieval results are measurable, inspectable, and traceable.

### Phase 4 — Grounded answer generation

- Implement evidence-context assembly.
- Add answer prompts and citation handling.
- Implement insufficient-evidence behaviour.
- Evaluate factuality, completeness, syllabus alignment, and citation quality.
- Record model and prompt versions.

**Exit condition:** The system can produce evidence-grounded answers and identify insufficient evidence with measurable behaviour.

### Phase 5 — User interface and API integration

- Build the student app (a React page; Streamlit was the first version).
- Integrate the application/API layer.
- Display answers and citations clearly.
- Allow users to inspect source evidence.
- Handle errors and loading states.
- Test end-to-end workflows.

**Exit condition:** A user can ask a question and inspect the supporting course material.

### Phase 6 — Benchmarking, hardening, and deployment preparation

- Benchmark candidate models and configurations.
- Test performance and resource limits.
- Run security and malformed-document tests.
- Add CI and operational documentation.
- Verify reproducible setup and deployment steps.
- Document limitations and future work.

**Exit condition:** The MVP can be installed, run, tested, evaluated, and deployed using documented procedures.

Do not skip a phase's exit conditions merely to move faster.

---

## 24. Performance Optimisation

Optimise only after obtaining a reproducible baseline.

Potential optimisation areas:

- Batch embedding requests.
- Avoid unnecessary document reparsing.
- Cache deterministic intermediate outputs with robust invalidation.
- Use efficient index settings.
- Reduce redundant retrieval candidates.
- Benchmark reranking trade-offs.
- Limit prompt context to relevant evidence.
- Avoid loading multiple large models unnecessarily.
- Use quantisation only after checking quality and stability.
- Measure concurrency and resource peaks.

For each optimisation, record the before/after quality, latency, memory, and operational complexity. Do not accept a performance improvement that causes an unacceptable academic-quality regression.

---

## 25. Documentation Maintenance

Maintain detailed documents separately from this master file.

Recommended documents:

- `docs/architecture/system-architecture.md`
- `docs/architecture/architecture-decision-records/`
- `docs/design/ingestion-design.md`
- `docs/design/retrieval-design.md`
- `docs/design/generation-design.md`
- `docs/data/data-schema.md`
- `docs/data/docx-authoring-template.md`
- `docs/data/docx-to-jsonl-converter.md`
- `docs/evaluation/evaluation-framework.md`
- `docs/evaluation/dataset-governance.md`
- `docs/security/threat-model.md`
- `docs/development/development-workflow.md`
- `docs/operations/setup-and-deployment.md`
- `docs/logs/progress-log.md`
- `docs/logs/fix-log.md`

Update documentation when implementation changes approved behaviour or decisions. Avoid maintaining contradictory copies of the same specification.

### Progress log

Record dated milestones, completed work, evidence, test outcomes, and next steps.

### Fix log

Record reproducible issues, symptoms, root cause, fix, tests added, and verification results. Do not use the fix log as a substitute for fixing the underlying issue.

---

## 26. Claude Code Operating Instructions

When working in this repository:

1. Read this `CLAUDE.md` first.
2. Inspect the repository before proposing or changing implementation.
3. Read relevant detailed documents and ADRs.
4. Respect the approved project scope and exclusions.
5. Do not assume unconfirmed datasets, answer schemes, textbooks, or services exist.
6. Do not start implementation when the user has requested planning or research only.
7. Do not silently change architecture or technology decisions.
8. Present alternatives and trade-offs for major decisions.
9. Prefer small, testable, reviewable changes.
10. Use the development harness and coding loop in Section 17.
11. Run relevant tests and report actual results.
12. Update documentation, progress log, and fix log where appropriate.
13. Do not fabricate command output, test results, benchmark results, or completed work.
14. Ask one focused clarification when a missing decision blocks safe progress.
15. Keep token usage efficient: inspect targeted files, avoid repeatedly dumping large files, and summarise findings.
16. Do not create unnecessary agents or delegate work merely to appear autonomous.
17. Do not add dependencies or infrastructure without justification.
18. Preserve user data and require approval for destructive or high-impact actions.

### Planning mode

For planning tasks, produce:

- Problem and scope.
- Current-state findings.
- Requirements and constraints.
- Proposed design.
- Alternatives and trade-offs.
- Risks and mitigations.
- Acceptance criteria.
- Implementation phases.
- Open decisions.

Do not modify application code during a planning-only task unless explicitly asked.

### Implementation mode

For implementation tasks, produce a concise plan, make the smallest coherent change, run the relevant checks, update documentation, and provide the task completion report.

---

## 27. Definition of Done

A feature or task is complete only when all applicable conditions are satisfied:

- Requirements and acceptance criteria are clear.
- Implementation follows the approved architecture.
- Relevant tests have been added or updated.
- Focused tests pass.
- Relevant regression tests pass.
- Linting and formatting checks pass.
- Data and schemas validate.
- Source provenance is preserved where relevant.
- Security and error handling are considered.
- Documentation is updated.
- Progress/fix logs are updated where appropriate.
- Limitations and known issues are stated.
- The completion report reflects actual work and actual test results.

For RAG-related changes, include evaluation results and compare them with a baseline whenever the change can affect retrieval or answer quality.

---

## Final Project Direction

Build AI-ANSWERME as a **course-material-grounded, evaluation-driven educational RAG application**, beginning with the three confirmed subjects and the confirmed lecture-note and past-year-question materials.

Prioritise:

1. Reliable ingestion and provenance.
2. A human-reviewed Word-to-JSONL evaluation workflow.
3. Reproducible retrieval and generation evaluation.
4. Accurate, cited, syllabus-aligned answers.
5. Explicit insufficient-evidence behaviour.
6. Local efficiency and simple deployment.
7. A disciplined AI-assisted engineering harness.

Keep the first version focused. Expand the scope only when there is evidence, a documented decision, and a clear evaluation plan.
