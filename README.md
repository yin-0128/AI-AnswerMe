<div align="center">

# AI-AnswerMe

**A study assistant that answers from your own lecture notes, shows you the slide, and says so when the notes don't cover it.**

[![CI](https://github.com/yin-0128/AI-AnswerMe/actions/workflows/ci.yml/badge.svg)](https://github.com/yin-0128/AI-AnswerMe/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![React and TypeScript](https://img.shields.io/badge/page-React%20%2B%20TypeScript-3178C6?logo=react&logoColor=white)
![Runs locally with Ollama](https://img.shields.io/badge/runs-100%25%20locally-2ea44f)
![Status: working pilot](https://img.shields.io/badge/status-working%20pilot-orange)

[Why](#why-this-exists) · [The app](#what-you-can-do-with-it) · [How it works](#how-it-works) · [Results](#how-good-is-it) · [Lessons](#problems-worth-reading-about) · [Quick start](#quick-start) · [Docs](#documentation)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/app-demo-dark.png">
  <img src="docs/images/app-demo.png" width="820" alt="The app answering a question about deadlock. Each point ends with a number. The first number is selected, and the slide it refers to is open beside the answer.">
</picture>

<sub>The real app, showing a sample answer and made-up notes. The course slides are private and are not in this repository.</sub>

</div>

**In short**

- **What it does:** you ask an exam question. It finds the right slides in your notes, writes an answer from them, and numbers each point so you can open the slide and check.
- **How well it does:** 52% on 166 past exam questions it was never tuned on. It is good at short answers (68%) and weak at calculations (43%).
- **What is different:** every idea was measured before it was kept, and [the ones that failed](#what-didnt-work) are written down too.
- **Where it runs:** entirely on one PC with an 8 GB graphics card. No question or slide leaves the machine.

## Why this exists

Ask a general chatbot an exam question and you usually get a confident answer. What you can't tell is whether it matches *your* syllabus, uses *your* lecturer's method, or is simply wrong.

AI-AnswerMe works like an open-book exam. For every question, it has to find the right slides first, answer only from them, and point to the ones it used. If the slides don't cover the topic, the right answer is "the notes don't say".

It currently covers three university subjects, using 41 lecture files (about 2,170 slides and pages):

| Subject | Course code |
|---|---|
| Operating Systems | UCCD2103 |
| Object-Oriented System Analysis and Design | UCCD2003 |
| TCP/IP Internetworking | UCCN2243 |

## What you can do with it

- **Ask** about one subject or all three, and add the marks, background or figure details if the question needs them.
- **Check** any point: click its number and the slide opens beside the answer.
- **Stay in control:** stop, edit or retry a question. A deleted chat can be brought back for a few seconds.
- **Leave and come back:** chats are saved on your PC, and an answer keeps going if you reload the page.
- **Rate** answers, so that later work can start from real mistakes.

Each question is answered on its own. The app doesn't remember earlier questions in a chat, because that is how it was tested.

## How it works

This technique is called **retrieval-augmented generation (RAG)**: search first, then let a language model write the answer from what the search found.

```mermaid
flowchart TD
    Q([Your question]) --> S[Search the lecture notes]
    S --> C{Do the slides<br/>cover the topic?}
    C -- No --> N([The notes don't cover this])
    C -- Yes --> R{What kind of<br/>question is it?}
    R -- Explain, define, compare --> F[Fast route<br/>answers directly]
    R -- Calculate, draw, configure --> W[Worked route<br/>reasons step by step first]
    F --> V[Check every citation]
    W --> V
    V --> A([Answer with slide references])
```

1. **Search small, read big.** Slides are split into short passages, because a short passage is easier to match to a question. The model is then given the whole slide, so it doesn't lose the context.
2. **Check before answering.** A quick first call asks whether the slides mention the topic at all. If not, the app declines instead of guessing.
3. **Match the effort to the question.** An explanation takes about 7 seconds. A calculation gets a slower route where the model works the problem through first, typically in a minute or two.
4. **Check the citations.** Labels like `[S1]` must point to a slide the model was actually given. Any that don't are flagged to the student.

**An example.** You ask *"What four conditions are needed for deadlock?"* It needs no calculation, so it takes the fast route. The search picks the eight best-matching slides from the Operating Systems notes, and the check finds one that covers deadlock. The model writes the four conditions and labels each with its slide. The app turns those labels into the numbers you can click.

### What it is built with

| Part | Choice |
|---|---|
| Answer model | `qwen3:8b` (4-bit) on [Ollama](https://ollama.com) |
| Search model | `qwen3-embedding:0.6b`, with exact search in NumPy (no vector database needed at this size) |
| Reading the files | [Docling](https://github.com/docling-project/docling) for PDF, `python-pptx` for slides, RapidOCR for text inside pictures |
| App | [React](https://react.dev) page with a local [FastAPI](https://fastapi.tiangolo.com) backend |
| Quality checks | 463 Python tests and 21 page tests, plus linting and dependency audits, on every push |

The reasons behind the main choices are in the [architecture decision records](docs/architecture/architecture-decision-records/).

## How good is it?

**It scores 52% on past exam questions it had never been tuned on.** That is useful for revision, but not good enough to trust without checking the slides.

The test was 166 questions from 11 past papers, kept aside until the design was settled. A correct answer earns 1 point and a partly correct one earns half.

| Question type | Score | | Subject | Score |
|---|---|---|---|---|
| Short answer | 68% | | Object-Oriented Analysis and Design | 64% |
| Explanation | 54% | | Operating Systems | 52% |
| Diagram (described in words) | 53% | | TCP/IP Internetworking | 45% |
| Calculation | 43% | | | |

**Where it is weak:**

- **Calculations** are the hardest type, and made up 37% of this test. The model often picks the right method, then slips on a number or runs out of space.
- **Knowing when to decline** is uneven. During development it declined 39 of 44 questions written to fall outside the notes. On this test it declined only 2 of the 7 questions the notes don't cover.

**How the scores were made:** the reference answers were drafted by an AI from the slides and accepted by the project owner. An AI reader (Claude) scored the answers. On an earlier test, the owner scored 24 answers without seeing those scores, and the two agreed on 83% of them. Treat the numbers as a careful pilot, not an official mark.

Full breakdown: [generation design §3k](docs/design/generation-design.md).

## What didn't work

Most ideas that sound like improvements weren't. Each one below was measured against the version in use, in most cases with the pass mark written down *before* the run. None became the default.

| Idea | What happened |
|---|---|
| Add keyword search to meaning-based search | Search got worse in all three subjects: the best slide was ranked lower |
| Re-rank the results with a second model | Helped one subject, hurt another |
| Rewrite the question before searching | Helped TCP/IP, hurt Operating Systems |
| Give the model a calculator | It used the calculator in only a handful of answers, and scores fell |
| Swap in a newer 8–9B model | Two were tried: 24% and 21%, against 45% for the current one |
| Finish answers that ran out of space | The rescued answers scored 22%; the pass mark was 40% |
| Tell the model to list the question's numbers first | Better on the practice papers, not confirmed on others: calculations fell from 55% to 47% |
| Use a search model almost seven times larger | It found fewer of the right slides: 67% in the top 8, against 73% |

One idea did pass: *search small, read big*. On the unseen papers, it raised the share of relevant slides found in the top 10 results from 66% to 69%, and from 48% to 57% for TCP/IP.

The details are in the [retrieval](docs/design/retrieval-design.md) and [generation](docs/design/generation-design.md) design notes.

## Problems worth reading about

**The same question gave different answers.** In two identical test runs, 44 of 86 answers changed, even with randomness turned off. The model server was reusing memory from the previous question, which shifted the numbers very slightly, and long answers drifted apart. Unloading the model between test questions made repeated runs match. Without that, no comparison in this project would mean much.

**An 8 GB card was too small, until it wasn't.** Calculations need a long working memory, and part of the model spilled over to the slower processor. Two memory settings brought it all back onto the graphics card, and writing speed rose from 14 to 45 tokens a second.

**The PDFs had hidden text.** Words from some slides came out twice, with stray letters. The files held an invisible second copy of the text. Two PDF readers were compared on real pages, and the slower one was chosen because it removed the copies.

**A refusal counted as an answer.** The model sometimes wrote "this cannot be answered" without the agreed marker, so the app showed it as a normal answer. The fix was checked against 1,286 saved answers. Only 5 changed, and all 5 were real refusals.

More of these are in the [fix log](docs/logs/fix-log.md).

## Quick start

> [!NOTE]
> The lecture notes and exam papers are private, so a fresh clone has nothing to search. You can run the tests straight away. To use the app, add your own notes.

**1. Install and run the tests** (needs Python 3.12; no notes, models or GPU)

```bash
git clone https://github.com/yin-0128/AI-AnswerMe.git
cd AI-AnswerMe
py -3.12 -m venv .venv
.venv\Scripts\activate            # Linux/macOS: python3.12 -m venv .venv && source .venv/bin/activate
pip install -c constraints.txt -e ".[dev,app]"
pytest
```

**2. Get the models** (needs [Ollama](https://ollama.com))

```bash
ollama pull qwen3:8b
ollama pull qwen3-embedding:0.6b
```

**3. Add notes and ask something** (the page also needs [Node.js 22](https://nodejs.org), and is built the first time you start the app)

Put PDF or PowerPoint files in `data/raw/lecture_notes/<subject_id>/`. The subject IDs are `operating_systems`, `oosad` and `tcpip_internetworking`. Then:

```bash
python scripts/ingest_corpus.py                       # read the files
python -m ai_answerme.api --open                      # start the app (Windows: or double-click "Start AI-ANSWERME.bat")
```

Or ask from the terminal:

```bash
python scripts/ask.py "What is a process control block?" --subject operating_systems
```

It has only been tested on Windows 11 with an 8 GB NVIDIA card. Two Ollama settings and the GPU build of PyTorch make a large difference to speed, so follow the [setup guide](docs/operations/setup-and-deployment.md) for a full install.

## Find your way around

```text
src/ai_answerme/
├── ingestion/             checks each file before it is opened
├── document_processing/   turns slides and PDFs into structured text
├── retrieval/             finds the right slides
├── generation/            prompts, routing, citations, the decline check
├── application/           joins the steps into one answer, and runs the chats
├── evaluation/            datasets, metrics and scoring
└── api/                   the local server behind the app
web/                       the app's page (React)
configs/                   every experiment as a versioned file
scripts/                   command-line tools
tests/                     run on made-up data only
docs/                      design notes, decisions and logs
```

## Documentation

| If you want to know… | Read |
|---|---|
| Which document covers what | [Documentation guide](docs/README.md) |
| What problem this solves, and what it leaves out | [Problem statement](docs/architecture/problem-statement.md) |
| How the pieces fit together | [System architecture](docs/architecture/system-architecture.md) |
| How quality is measured fairly | [Evaluation framework](docs/evaluation/evaluation-framework.md) and [dataset rules](docs/evaluation/dataset-governance.md) |
| How untrusted files are handled | [Threat model](docs/security/threat-model.md) |
| How the project got here, day by day | [Progress log](docs/logs/progress-log.md) and [fix log](docs/logs/fix-log.md) |
| How to work on the code | [Development workflow](docs/development/development-workflow.md) and [CLAUDE.md](CLAUDE.md), the engineering guide |

## What's next

The limit is mostly the small local model. Giving it the right slides by hand raised its score by about 5 points at most over all practice questions ([details](docs/design/search-improvement-design.md)). So the most promising steps are:

1. Try a stronger answer model, which needs a larger graphics card.
2. Split questions with several parts and answer each part separately.
3. Use ratings from real study sessions to decide what to fix first.

## About this project

AI-AnswerMe began as a final year project in Computer Science. This version was rebuilt from scratch in December 2026, with two goals: answers that can be checked, and quality that is measured.

It was built with [Claude Code](https://claude.com/claude-code), an AI coding assistant, which wrote most of the code and is named in the commits. The project owner set the goals and limits, supplied the material, reviewed the reference answers, tested the app, and decided what to keep and what to drop. [CLAUDE.md](CLAUDE.md) holds the working rules the assistant had to follow.

---

<sub>AI-AnswerMe is a study aid, not a marking scheme: always check the cited slides. No licence has been chosen yet, so please ask before reusing the code.</sub>
