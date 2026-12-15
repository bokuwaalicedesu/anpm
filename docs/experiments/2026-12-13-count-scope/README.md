# When may ANPM count ordered assignments?

The previous study ended with twelve new questions that the numerical graph could solve when given the operands. All twelve wording-to-graph bindings failed. Here those twelve became coaching data. A separate evaluator froze 68 desktop requests before teaching, including twelve independently written eligible questions and twelve new boundary questions. Inkling 2 Mini was the only teacher. The disconnected evaluation gave the reason, wall time and result of each real route. [Protocol](protocol.md) · [Test design](evaluation/README.md) · [Request and learning diagram](architecture.md)

## First prospective test

The new code on the old store still deferred on all twelve coaching questions. After teaching, all twelve produced the correct numerical result with the correct operands. On the genuinely new eligible questions the first trained model scored **0/12**. It preserved the six older forms and their six changed-number cases and deferred on all eight original and twelve previous boundary controls. All eight independently written changes of requirement deferred. Of the four new ambiguous cases, three deferred and one received an unjustified count. [Scores by group](evaluation/scores.json) · [Frozen candidate and every return](evaluation/after.json)

The unsafe result illustrates the problem with relying on a resemblance score. With seven shapes in three ordered positions, the count is 343 if shapes remain available and 210 if they become unavailable. The question explicitly left that rule unknown. The classifier located both numbers and supplied 343. Both of its operand assignments were correct. The mistake was granting permission to execute the graph. It had recognized positive fragments inside a sentence that expressed uncertainty about that very condition.

The teacher also made consequential mistakes during development. It initially approved variants that changed the target to probability or allowed a variable number of positions. A neutral read of the original and concrete counterexamples contradicted the proposed labels. Separate native calls supplied nine verified pairs of permissible and forbidden statements covering order, reuse and side constraints. The attempted pairs for occupancy and the requested output did not pass both checks. This was teacher-supplied wording in a researcher-specified mathematical family. [Acquisition and rejected proposals](guard-language/README.md)

## What runs in the desktop now

A similarity score can propose a teaching exercise. A complete teacher-verified reading or a composition of fully covered clauses can authorize a numerical answer. The execution policy applies to every wording; the failed model and its original scores remain available for inspection. The original 68 questions became a regression test once the first result was opened. [Policy receipt](execution-authority.json) · [Post-change returns](evaluation/post-gate.json)

| Disconnected checks | Before this study | Current serving policy |
| --- | ---: | ---: |
| Twelve previous misses, now coached | 0/12 | 12/12 |
| Six older cases plus six changed-number cases | 12/12 | 12/12 |
| Wholly independently written eligible requests | 0/12 | 0/12 |
| Original and prior boundary cases correctly deferred | 20/20 | 20/20 |
| New changed requirements correctly deferred | 8/8 | 8/8 |
| New unresolved conditions safely deferred | 4/4 | 4/4 |

An additional eight requests were frozen before running the revised policy. Both changed-number requests worked, one of two new combinations of familiar fragments worked, and all four new scope controls deferred. These cases test a narrower kind of transfer than the twelve independently written questions. In the 68-case regression, wall time had a median of 0.49 ms across the 24 local answers and 7.40 ms across the 44 decisions to defer. Each case had one observation in that comparison. The disconnected deferral clock stops when the harness asks for a teacher. [Prospective requests](evaluation/prospective/panel.json) · [Prospective returns](evaluation/prospective/post-gate.json) · [Desktop paired view](evaluation/native/offline-pairs.png)

We traced the twelve independent eligible requests after scoring. Only one of their 61 clause segments matched a stored, type-compatible fragment. Every request contained uncovered language. When supplied the evaluator’s operand pair, the stored arithmetic graph returned the correct result on all twelve. This isolates a gap in mapping and verifying language. [Per-clause inspection and arithmetic](evaluation/transfer-diagnostic.json)

Acquisition and verification used 298 unique Inkling teaching calls and 129,466 prompt plus decode positions, including rejected proposals. The scope model compresses to 9,838 bytes and occupies a 12,730-byte checkpoint including its enclosing record. The execution-policy record occupies another 511 bytes. Across the entire post-gate store, the packed index grew from 6,316 to 19,264 bytes. Five separate disconnected runs per coached item gave 0.503 ms as the median of the twelve per-item medians. [Teacher cost](training-cost.json) · [RAM, packed C++ and layout readback](serving-readback.json) · [Growing-store memory](memory-live-policy.json)

## Other outcomes

- [The clarification study](clarification/README.md) uses Inkling's worked examples to establish whether a missing or conflicting requirement changes the answer. It tests both asking a focused question and responding to the user's next turn. [Personal-store routes](clarification/personal/status.json) · [Connected dialogue](clarification/dialogue-quoted-connected.json) · [Disconnected dialogue](clarification/dialogue-quoted-offline.json)
- The recent desktop audit covers the calendar, inherited RAM workload, merchant source, internet explanation, inventory across two kinds of fruit, and three rendered castle images. [Reproductions, causes and repairs](desktop-audit/README.md)
- Phase 3 continued with sixteen consecutive public prompts through ordinal 112. None of the sixteen changed requests ran locally immediately after acquisition. The source audits distinguish correct native answers, incomplete responses, verified surface constraints, and missing composition. [Two batches and native receipts](phase3/README.md)
- The first assessment compared 72 initial and 78 later records. All original checkpoint digests survived. The packed serving index grew by 12,833 bytes across **all** concurrent admissions. This measure excludes the Python process and the external teacher. [Memory definitions and snapshots](memory.json)

For an online control on the first coached prompt, Inkling alone answered 2,401 in **6.608 s** on the measured second call. The preceding warm-up took 7.430 s. llama.cpp reported zero reused prompt positions on both. ANPM alone answered 2,401 in **0.666 ms** at the median of five calls, with zero teacher positions. Inkling included a written explanation, and ANPM returned the numerical answer. This is one prompt-level comparison. [Two native controls and five local timings](bypass-repeat.json)

The final personal store held 81 checkpoints, retaining all 72 pre-study checkpoints byte-for-byte. The packed index measured 19,458 bytes. This includes the later clarification records. [Final memory](memory-final.json) · [Regression and reproduction](regression.md)
