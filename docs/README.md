# Documentation guide

New here? Read the [project README](../README.md) first, then the [system architecture](architecture/system-architecture.md).

## How it works now

| Document | What it covers |
|---|---|
| [Problem statement](architecture/problem-statement.md) | Scope, non-goals and acceptance criteria |
| [System architecture](architecture/system-architecture.md) | Modules, data flows and what is kept apart |
| [Decision records](architecture/architecture-decision-records/) | Why the main technology choices were made (ADR-0001 to 0007) |
| [Ingestion](design/ingestion-design.md) | How notes become searchable text |
| [Data schema](data/data-schema.md) | The stored records |
| [Web app](design/web-frontend-plan.md) | The page and its local server: the plan it was built from |
| [Setup and running](operations/setup-and-deployment.md) | Install, settings, speed and memory |
| [Threat model](security/threat-model.md) | Risks and what is done about them |
| [Development workflow](development/development-workflow.md) | Checks, CI and Git |

## How quality is measured

| Document | What it covers |
|---|---|
| [Evaluation framework](evaluation/evaluation-framework.md) | Metrics and experiment rules |
| [Dataset rules](evaluation/dataset-governance.md) | Splits, labels, verification and versions |
| [Word template](data/docx-authoring-template.md) and [converter](data/docx-to-jsonl-converter.md) | How exam questions and reference answers are written and converted |

## Experiments

These are long because they record every experiment in date order. Start with the status line at the top of each.

| Document | State |
|---|---|
| [Search](design/retrieval-design.md) | In use: parent-child search. §5 onwards is the experiment record |
| [Answers](design/generation-design.md) | In use: `route-1.3-pc`. §3 onwards is the experiment record |
| [Search improvement plan](design/search-improvement-design.md) | Closed: search work stopped 2026-12-23 |
| [Calculation improvement plan](design/calculation-improvement-design.md) | Closed: neither experiment adopted |
| [Calculator tool](design/calculation-aid-design.md) | Closed: not adopted |
| [Automatic answer judge](design/judge-design.md) | Built; used for diagnosis only |
| [Accuracy strategy](design/accuracy-strategy.md) | History: the plan of 2026-12-07 |

Experiments whose code was removed still have their config files as a record. Running one stops with a message naming the commit to check out.

## History

The [progress log](logs/progress-log.md) records what was done each day, oldest first. The [fix log](logs/fix-log.md) records bugs and their causes.
