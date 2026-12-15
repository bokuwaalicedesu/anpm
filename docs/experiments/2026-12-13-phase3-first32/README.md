# Teaching a growing ANPM from the first Phase 3 corpus prompts

This study asks two questions. After observing Inkling answer 32 public training prompts, can the same ANPM answer fresh versions on its own? How often should the application pause acquisition to let the verified teaching queue catch up?

## What the desktop compares

In **Experiments**, choose **27 · Phase 3 corpus teaching**. The study selector covers disconnected transfer, original training requests, connected route timing, teaching intervals and the two limit investigations. An offline deferral means the router requested a teacher who was unreachable. A connected fallback includes Inkling generating an answer. The existing kelvo check is a positive control for the local graph executor.

## Acquisition and evaluation

The first export includes conversation, educational passages, mathematical word problems, programming requests, output constraints, general instruction following, rewriting and summarization. The starting store included 45 ordinary pathway checkpoints and the existing auxiliary memories. The evaluator wrote and sealed one variant per row, four underspecified requests and two controls of an existing pathway before the first teacher response. These observations concern the small, ordered export, rather than a random sample of the full corpus. [Protocol and freeze](protocol.md) · [Teacher procedure](teaching-method.md) · [Training corpus and source selection](../2026-12-13-phase3-corpus/README.md)

All 32 original requests reached Inkling. At the initial 1,024-token allowance, 26 completed and six exhausted it. The router returned “Empty or oversized request” for 15 inputs the desktop had accepted. The live classifier now evaluates the entire desktop input. On the identical original inputs the length rejection count fell from 15 to zero. These longer inputs still deferred at recognition or input binding. [Input limit, regression, and same-store comparison](limits/README.md)

## What transferred

After the original and recovery passes, all 32 teacher requests had complete visible answers. Achieving that took 40 foreground model calls. Four original clips finished with the fitted allowance and two required a visible continuation. Separately, Inkling made 32 router verification calls and 32 five-W inquiry calls. Across the 104 native calls, it processed 38,106 prompt and 40,389 decode positions. The engine spent 768.209 seconds on answers and retries and 194.592 seconds on teaching follow-ups. These are sums over measured native calls. [Per-call audit](teaching-totals.json)

The background worker saved 32 teaching proposals. In 28 cases a domain label lacked a matching independently verified procedure, three were classified as unclear and one needed several independently verified tasks. The 45 existing pathway files and the 6,796-byte router model were identical before and after this cohort. Their graph checkpoints occupied 30,372 bytes. The complete store directory grew by 216,464 logical bytes across 104 additional files. Of these, 64 were completed reviews, 32 were probe records, and eight recorded unsuccessful generations. The only pre-existing file with a changed digest was the last-cycle status record. No prior file disappeared. Measured resident pathway memory on open stayed at 15,916 bytes. [Snapshot sizes](snapshot-sizes.json) Separate reconstruction of the packed C++ serving index produced 4,079 bytes both times. [Admission decisions](results.json) · [Packed index and teacher accounting](teaching-totals.json)

The cheesecake example shows the gap. Inkling correctly divided 2,800 by 350 to get eight slices, then took 25% to get two. The router nominated basic math. The five-W follow-up described reviewing a fallback. It did not supply an executable connection from whole-cake calories and slice calories to the fraction eaten. The changed-input question still needed Inkling to get six slices. [Original trace](rows/03.json) · [Verified lesson decisions](results.json) · [Fresh connected answers](online-controls.json)

**Correct fresh answers went from 0/32 to 0/32.** All 32 exact repeats also deferred. Four missing-input controls deferred. The existing kelvo price pathway returned $21.00 and deferred on the per-strip price. The final disconnected serving process made zero network connection attempts. Its median time to defer on the 32 fresh questions was 5.92 ms. The existing price calculation took 3.83 ms. [Final offline fresh tests](evaluation/final-after.json) · [Final exact repeats](evaluation/final-after-originals.json)

## Measured connected route times

| Fresh case | Inkling alone, scored second run | ANPM with its teacher connected | Outcome |
| --- | ---: | ---: | --- |
| Changed cheesecake quantities | 4.690 s | 4.868 s | Fell back and answered six slices |
| Rewrite a research disagreement | 8.924 s | 8.504 s | Fell back and preserved the objection in a collegial rewrite |
| Summarize a missing passage | 2.087 s | 2.405 s | Fell back and asked for the passage |
| Existing kelvo price | — | 4.17 ms | Two existing pathways returned $21.00 locally |

Each model pair used one ordinary request and two direct calls with identical rendered-input digests. Only the second direct call is scored. The occasional faster fallback is consistent with variability across single timings. Three examples cannot establish a general overhead. [Timing, complete responses and input hashes](online-controls.json)

## How often should the teacher review?

The next eight corpus inputs all produced complete teacher answers. Acquiring them took 97.43 seconds in total. We released the same eight observations to the ordinary verification worker in groups of one, four or eight. The first live arm ran on the personal store. The other five used its matching checkpoint. Every arm made real teacher calls, completed 16 reviews, processed 7,610 verification positions, wrote eight proposals and promoted zero pathways. The separate eight fresh variants all deferred before and after. Two missing-input cases also deferred.

| Prompts between reviews | Whole eight-prompt review, median of two live runs | Estimated median wait from an answer to final review |
| ---: | ---: | ---: |
| 1 | 37.54 s | 4.75 s |
| 4 | 38.29 s | 35.73 s |
| 8 | 39.06 s | 81.78 s |

The lowest median beat the runner-up by 1.96%. The protocol required 5% and a win in both blocks. A window of one is a reasonable choice when interactive feedback matters. All three produced the same durable decisions. The study cannot rank pathways learned per hour on a sample with zero admissions. [Paired runs, memory and methodology](batching/README.md) · [Machine-readable comparison](batching/summary.json)

## Can the same growing ANPM learn when its verifier covers the task?

After the scheduling experiment we selected two unused public training inputs that fit an existing definition verifier. Their subjects were absent from the store. We froze a fresh paraphrase, a required factual relationship and an unanswerable local-measurement control for each. This is a deliberately selected positive control. Its success rate belongs to this pair only.

| Teaching input | Teacher and foreground qualification | Fresh offline request | ANPM wall time |
| --- | ---: | --- | ---: |
| Can you explain gravity? | 6.155 s | What do we mean by gravity? | 31.089 ms |
| What is an electric motor? | 4.097 s | Give me a definition of an electric motor. | 1.722 ms |

Correct fresh definitions went from 0/2 to 2/2 with zero teacher positions. ANPM described attraction between masses and conversion of electrical energy into mechanical motion, respectively. Both controls deferred when asked for an actual instrument reading in the room. The first offline request included cold initialization. The later background agenda admitted eight additional explanation facets. The separate packed explanation store grew from 38 to 48 records and from 26,644 to 33,183 bytes. The 45 ordinary APM checkpoints remained intact. Only the two fresh definitions and two controls were independently graded. [Frozen selection and protocol](targeted/protocol.md) · [Traces and results](targeted/positive-control.json)

## Evidence

- [Starting checkpoint inventory](before.json) and [initial model identity and server configuration](teaching-before.json)
- [Original per-prompt responses and timing](rows) and [recovery attempts](recovery)
- [Background verification receipts](review) and [first pass before recovery](first-pass)
- [Frozen questions](evaluation/panel.json), [independent grading criteria](evaluation/oracle.json), [disconnected evaluator](evaluation/score.py)
- [Paired connected control procedure](online_controls.py) and [teaching-window protocol](batching/protocol.md)
