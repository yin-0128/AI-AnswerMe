# Calculation aid design (accuracy strategy S2): proposal for owner review

> **Removed from the code on 2026-12-23** (not adopted); the last commit with it is `76eebd4`.
>
> **Status:** option A approved by the owner and implemented, 2026-12-09 (generation-design.md §3e). Result: not adopted. qwen3:8b called the tool in only 4 of 38 (fast) and 2 of 38 (thinking) worked answers, and the worked-route scores fell (21% and 30%, against 37%). The owner also accepted the bounded tool loop under "no agent frameworks" (§6). It refines S2 in `accuracy-strategy.md` using the error analysis of the `eval-all-v0.5` baselines (generation-design.md §3d).

## 1. Problem

Worked problems (calculation, diagram, configuration) are the weakest area:
- **Fast mode** gets 1 of 18 calculations right.
- **Thinking mode** gets 8 of 18, but at about 33–150 s per question, and 14 answers were cut off.

The S2 idea is that the model writes the method and code does the arithmetic. Before building it, the errors were sorted by kind, to see how much a calculator can fix.

## 2. Error analysis (Claude's reading)

These are the thinking-mode (`gen-0.8-think`) answers to worked problems that were not correct, plus where fast mode differs. The cut-off answers are left out; the larger output budget (`route-0.2`) addresses those.

| Kind of error | Examples | Would a calculator fix it? |
|---|---|---|
| **Arithmetic or bit manipulation** (method right, numbers wrong) | OS Q5(b) race-condition values (x = 4, z = 20 computed wrongly); TCP/IP Q3(a)(i) EUI-64 (U/L bit not flipped); Q3(a)(ii) /106 network address (masking 22 bits); OS Q3(c)(i) reading positions in a 24-bit table | **Yes**, if the model writes the step as an expression |
| **Wrong constants or lookups** (fast mode) | CFS nice-to-weight values, segment base 868 instead of 612 | Partly: only if the value is copied from the question or slide into the expression |
| **Wrong procedure** | OS Q4(a) aborts B and A after the deadlock is already resolved; Q4(b) root page table from the 10-bit example instead of the given sizes; Q3(a) SCAN order; Buddy merges | **No.** The setup is wrong, and the evaluator would compute the wrong thing exactly |
| **Wrong concept or reasoning** | OS 7-state chain Q1(b)(iii)–(v); semaphore deadlock Q5(c) (says deadlock; answer is none); TCP/IP NAT on the wrong router Q2(a)(i) | **No** |
| **Diagram notation incomplete** | OOSAD activity, ERD and class diagrams (missing guard, aggregation, crow's foot) | **No** |

**Conclusion:** a calculator fixes about **4–6 of the roughly 20 non-cut-off failures**. It is worth having, because those errors are cheap to fix and common in fast mode, but it won't fix most errors. Most failures are procedure and concept errors. For those, the levers are the evidence (the right worked example in context; S3 retrieval enrichment) and the model's reasoning (thinking mode, a larger budget).

## 3. Options

| Option | How | Pros | Cons |
|---|---|---|---|
| **A. Calculator tool** (recommended first) | The model may call `calculate(expression)` through Ollama tool calling. A safe evaluator built on Python's `ast` allows only arithmetic, powers, integer and bit operations, and functions such as `ceil`, `log2`, `int(x, 2)`, `bin` and `hex`. Results go back to the model, which writes the answer. | Safe (no code execution); general across subjects; the steps stay visible; small: one module and a loop of at most N tool calls | Fixes arithmetic only; the model must decide to call it; each call adds a round trip; qwen3:8b tool-call reliability needs measuring |
| **B. Model writes a program** | The model writes Python that solves the problem; a sandbox runs it | Handles procedures such as VLSM and table walks | Executes model-written code: needs a real sandbox (process isolation, no file or network access, time and memory limits). Against the security rules unless strongly isolated. Not recommended for the MVP |
| **C. Topic helpers** | Deterministic functions such as `vlsm_plan`, `eui64`, `subnet_of(addr, prefix)`, `segment_translate` and `buddy_allocate`, exposed as tools | Exact for their topic; can also check answers | Per-topic engineering; risk of fitting the exam papers; each helper must follow the lecture method (for example best-fit and nearest-to-0 in Buddy). Consider only for topics that recur in past papers, after A |
| **D. Self-check pass** | A second call asks the model to recheck each number | No new code paths | Doubles latency; the same model tends to repeat its own errors |

## 4. Proposed first experiment (option A)

1. **`generation/calculator.py`:** an `ast` whitelist evaluator.
   - Allowed: numbers, the operators `+ - * / // % **` and `<< >> & | ^ ~`, parentheses, and the functions `ceil`, `floor`, `log2`, `round`, `int(s, base)`, `bin`, `hex`.
   - Limits: expression length, exponent size, and a result size limit.
   - Nothing else is allowed: no names, attributes, calls outside the whitelist, or comprehensions.
   - Unit tests include malicious inputs (`__import__`, very large powers, deep nesting).
2. **Tool loop in `generation/llm.py`:**
   - Pass `tools=[calculate]` to `/api/chat`. For each `tool_calls` entry, evaluate it and append a `tool` message, repeating until the model answers.
   - At most 8 calls; past that, it answers without the tool.
   - The tool calls and their results are recorded in the answer trace, so they show in the report and can be reviewed.
3. **Prompt `answer-0.6`:** for numeric steps, call `calculate` and copy its results. Everything else is unchanged.
4. **Configs:**
   - `gen-0.16-calc`: fast mode plus the calculator. Tests whether the tool alone lifts fast mode on worked problems, which would avoid thinking mode's latency.
   - `gen-0.17-think-calc`: thinking mode plus the calculator.
5. **Measure:**
   - Cold runs (`--cold`) on the development split, scored with `scripts/score_generation_run.py`. Unchanged answers keep their scores.
   - The numeric check gives a first look.
   - Compare against the cold `route-0.1` / `route-0.2` runs per question type, with latency.
6. **Adopt if:** calculation accuracy improves with no regression on the other types, and the latency cost is acceptable. Then route worked problems to the better of the two configs.

## 5. Risks

- **Tool-call reliability:** qwen3:8b may ignore the tool, call it with invalid expressions, or loop. Mitigations: the call cap, tracing every call, and measuring how often it is used.
- **A false sense of correctness:** an exact result from a wrong setup looks authoritative. The answer must still show the method so a student can check it.
- **Thinking mode with tools in Ollama:** to be verified on the installed version (0.30.11) before relying on it.
- **Fitting the development papers:** the error analysis comes from 3 papers. Confirm on the validation split when it exists (S1.2).

## 6. Decisions needed

1. Approve option A as the first experiment, or choose another.
2. Is a small tool loop acceptable under "no agent frameworks"? It is a bounded loop in our own code, with no framework, no autonomy beyond the calculator and no new dependency.
