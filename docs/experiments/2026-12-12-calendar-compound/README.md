# When today and tomorrow share one request

The personal desktop already knew how to calculate both dates. At 22:51 JST on December 12, the combined question reached the single-reference router as one utterance. It returned “Router selected a non-calendar request”. Inkling received the entire question both times and correctly answered Saturday and Sunday. Neither run added a calendar contract. Reopening the same personal pathways after the change produced both dates in order with zero teacher calls. [Original and corrected traces](personal.json)

| Personal request | Original Inkling fallback | Corrected ANPM | Inkling positions, original → corrected |
| --- | ---: | ---: | --- |
| First stored question, 22:51:04 | 4,821.246 ms | 13.875 ms | 80 / 243 → 0 / 0 |
| Second stored question, 22:51:16 | 4,477.907 ms | 0.788 ms | 80 / 219 → 0 / 0 |

The first corrected replay includes first-use module initialization. The two personal cases use their exact original clocks. The before and after measurements come from different sessions. They are individual observations.

## What changed

The planner recognizes two to four independently complete calendar questions. A question mark or an “and” that opens a new question can separate them. The “and” within “weekday and ISO date” remains part of that format. Shared trailing zones and conditional clauses can alter the meaning of earlier words. Those requests stay together. Specific supported zones on every clause can be bound independently.

For a compound request the client snapshots one reference instant, re-enters the ordinary admission path once per clause and returns results in the original order. Each clause records its route, teach-or-hit decision, program, local timezone, answer and teacher positions. Learned date graphs continue to compute against the request clock. Clause splitting and assembly are supplied planner logic.

## Matched before and after experiment

A working smoke check on the screenshot question preceded the expanded matrix. We then froze ten inputs and their grading rules, extracted a copy of the public request client with only the new calendar dispatch removed, and hashed that copy. We ran the full matrix on the extracted client before running the matrix on the revised client. Both arms used the same installed router, compiler, model and archived personal calendar receipts. Each case started with an isolated copy of just the specified contracts, a fixed UTC instant of 2026-12-31 15:30, and Tokyo as the default timezone. At that instant Tokyo is already on January 1. Los Angeles is still on December 31. [Frozen panel](panel.json) · [Prior client fingerprint](harness-before.sha256) · [Driver](experiment.py)

| Check | Before | After |
| --- | --- | --- |
| Today alone, tomorrow alone, single request containing “weekday and ISO date” | 3/3 local and correct | 3/3 local and correct |
| Two known dates in the screenshot order, reversed, or in two separately specified zones | 3 full-question fallbacks | 3/3 correct with 0 teacher positions, 0.831–0.961 ms |
| Only the today contract present | Whole request reached Inkling and the store stayed at one contract | ANPM computed Friday; Inkling received only “what day will it be tomorrow ?” and returned Saturday. Its validated lesson grew the store from one to two. |
| Shared trailing timezone, crossing the date line, arithmetic as a second question | 3/3 whole-question deferrals | 3/3 whole-question deferrals |
| All expected route decisions | 6/10 | 10/10 |

The partially learned request took 2,830.214 ms and evaluated 64 prompt plus 116 decode positions. After reopening the store, that same compound completed in 1.233 ms without Inkling. All seven determinate cases returned the requested ordered dates after the change. The three negative controls evaluate the decision to defer. Those controlled fallback calls produced no visible text before the 256-token ordinary fallback budget was exhausted. They receive no credit for a useful teacher answer. The same limit affected the old client's four additional full-question fallbacks under this year-boundary fixture. [Baseline results](before.json) · [Corrected results](after.json)

Timings exclude opening the store, saving the experiment report and rendering the desktop interface. Another research job was using the same local inference service during part of this study. Separate warm control runs would be necessary for a controlled latency comparison. [Focused regressions](unit-tests.log)
