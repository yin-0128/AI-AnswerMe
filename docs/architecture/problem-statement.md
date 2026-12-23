# Problem Statement, Scope and MVP Acceptance Criteria

**Status:** in use as the project scope (written in Phase 0) · **Last updated:** 2026-12-06

## 1. Problem

Students revising for university exams often use generic chatbots. Their answers can be:

- broader than the taught syllabus, or outside it;
- missing the lecturer's terminology, notation or emphasis;
- unsupported by any source the student can check;
- confidently wrong.

AI-ANSWERME answers questions **from the student's own lecture notes**. Each answer cites the document and page or slide it relies on. When the notes do not contain enough evidence, the system says so.

## 2. Users

- **Primary:** a single student, the project owner, studying the three pilot subjects on a local machine.
- **Secondary (later):** classmates using a shared deployment. This needs access control and a revised threat model (see [threat-model.md](../security/threat-model.md)).

## 3. In scope (MVP)

| Item | Detail |
|---|---|
| Subjects | `tcpip_internetworking`, `oosad`, `operating_systems` |
| Knowledge corpus | Lecture notes only: 13 PDFs (TCP/IP) and 28 PPTX files (OOSAD, OS), 2,174 pages/slides |
| Question sources | Past-year exam papers. They supply questions for evaluation only, never answers. |
| Capabilities | Subject-filtered question answering, citations to document plus page/slide, inspectable evidence, insufficient-evidence responses |
| Evaluation | Versioned, human-reviewed dataset; stage-wise retrieval and answer metrics |
| Runtime | Local machine (Ryzen 5 5600G, 32 GB RAM, RTX 4060 8 GB) |

## 4. Non-goals (MVP)

- Web search, external websites, textbooks, or any unapproved source in the corpus.
- Lecture-recording transcripts. They are excluded from the corpus ([ADR-0002](architecture-decision-records/ADR-0002-exclude-transcripts-from-mvp-corpus.md)).
- Speech or audio processing, and broad multimodal generation.
- Model fine-tuning.
- Distributed infrastructure (Redis, Celery, Kafka, microservices), agent frameworks, paid services.
- Multi-user accounts and public deployment.
- Official marking schemes or grades. None exist; reviewer key points are a rubric, not an official scheme.

## 5. MVP acceptance criteria

The MVP is accepted when all of the following hold. Numeric thresholds are set **after** the Phase 3/4 baselines exist. They are not invented now.

1. **Ingestion:** every lecture-note file ingests repeatably (same input and config give an identical chunk set and hashes). Each chunk resolves to a source file plus page/slide. Pages or slides that could not be extracted appear in an ingestion report.
2. **Retrieval:** on the pilot evaluation set, Recall@K and MRR are reported for at least a lexical baseline and a dense baseline, with configurations recorded.
3. **Citations:** every citation in a generated answer resolves to a real chunk that was in the supplied context. Fabricated or unresolvable citations are counted and must be 0 in the reported run.
4. **Insufficient evidence:** questions labelled `insufficient_evidence` are evaluated separately, and the abstention rate is reported.
5. **Answer quality:** human rubric scores (correctness, completeness, faithfulness, syllabus alignment) are reported per subject for the evaluation set, with the model and prompt versions.
6. **Usability:** a user can choose a subject, ask a question, read the answer and open the cited evidence in the Streamlit UI.
7. **Performance:** P50/P95 end-to-end latency and peak VRAM are measured on the target machine and documented.
8. **Engineering:** Ruff and pytest pass. Setup is reproducible from the README. No private materials are in Git.

## 6. Constraints

- Lecture notes are private course material. They stay local and out of Git.
- 8 GB of VRAM limits model size and concurrency (see [ADR-0004](architecture-decision-records/ADR-0004-local-model-runtime.md)).
- There are no official answer schemes, so reference answers are prepared and verified by a human reviewer ([dataset-governance.md](../evaluation/dataset-governance.md)).
