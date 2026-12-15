# V2 · Can a teacher update both the semantic reader and the pathways?

15 December 2026 JST · Ubuntu 20.04 on WSL2 · C++20 Release · local Inkling 2 Mini · NVIDIA RTX 4070, 12 GiB

**Decision.** Make Assist the default in the native engine and desktop. Keep the earlier native reader as a fallback and retain Off, Shadow and Inkling-only comparisons. Fit the small semantic model (LSM) from independently checked observations in the background. Keep the graph verifier in charge of execution. A published model on a research copy stays on that copy.

[Implementation log](progress.md) · [Component ownership](../../implementation-language.md) · [Desktop before](ui/corrected.png) · [Desktop after](ui/paired.png) · [Phase 3](phase3/README.md) · [Native scenes](scenes/README.md)

## What actually runs

```mermaid
flowchart TD
    Q[Conversation and current input] --> H{Request mode}
    H -- Bypass --> T[Current teacher via native transport]
    H -- Assist --> L[Store-local semantic model]
    L --> G[Predicted spans and relations]
    G --> P[Type, scope and evidence checks]
    P --> R{Verified plan?}
    R -- Yes --> E[Read native store, resolve links and evaluate]
    R -- Missing supported slot --> C[Ask for clarification and retain context]
    R -- Unmatched or unresolved --> F[Existing readers and fallback policy]
    F -- Local --> O[Answer and trace]
    F -- Teacher required --> T
    E --> O
    C --> O
    T --> O
    T -. Eligible fallback observation .-> J[Durable queue]
    subgraph Background
      J --> A[Ask teacher for roles, examples and contrasts]
      A --> V{Independently verified?}
      V -- No --> W[Withhold and record reason]
      V -- Yes --> B[Train candidate with prior evidence and rehearsal]
      B --> D{Reload and check retention and serving}
      D -- Fail --> W
      D -- Pass --> N[Publish version and admit verified graph or link]
      N --> S[Scheduled or manual sleep review]
    end
    N -. Next request .-> L
    S -. Retain or improve layout .-> E
```

The diagram follows a text request. Some existing executable routes can complete before model evaluation. Shadow records a proposal without giving it control. Images have their own [native controller and worker](scenes/README.md). Their teacher evidence is checked against object and material identities. Sleep remains separately scheduled. A prompt never waits for a complete consolidation search.

**What is learned.** The [C++ supervisor](../../../src/v2_supervision.cpp) can teach spans, argument ownership, relations and requested outputs. For a supported dimensional relationship it can also select between addition and absolute difference, connect that result to the shared duration multiplier and store a compact program. The [trainer](lsm/README.md) reuses the existing tokenizer and sparse model. Inkling remains frozen. A route miss is evidence to review. It does not authorize the teacher to publish weights, a new operation or an answer directly.

**Limits.** The current automatic text verifiers cover two-item unit prices, competitive placings and paired rates over time. These are engineered verification families. The dimension parser, operation alphabet and older readers still constrain coverage. New input words are learned from examples, without a list of direction names. A teacher proposal can be wrong, an ambiguous span can be withheld and the LSM can still miss an unfamiliar subject. Full answers are kept in the research evidence, outside the execution program. This study gives no evidence that the teacher's transformer weights or hidden activations were recovered.

## Evidence from the growing checkpoint

The starting copy held 170 active root records. The personal desktop checkpoint was left alone. We used separate branches for the controlled study and public stream. The counts below must not be added together across those branches.

| Panel | Initial result | After supervised review | Interpretation |
|---|---:|---:|---|
| [Six source requests](training/questions.json) | [0/6](evaluation/questions-store.json) | [4/6](round2/paired/questions.json) | Two motions, a price and a placing served offline. The remaining price and distinction between official result and crossing order were withheld. |
| [Purchase and race wording](panels/language.json) | [5/8](evaluation/language-verified.json) on first opening | [6/8](round2/paired/language.json) | Four protected controls deferred. Later gains measure repair on opened examples. |
| [Motion wording](panels/motion.json) | [0/6](evaluation/motion-verified.json) on first opening | [4/6](round2/paired/motion.json) | Final pass also asked 1/3 desired clarifications and deferred the delayed start. |
| [Fresh motion transfer](panels/transfer/motion.json) | [1/4](round2/final/transfer-motion-corrected.json) at first opening | [1/4](round2/paired/transfer-motion.json) on repeat | The 42-mile answer was correct. ANPM asked for the missing duration and deferred a different target. |
| [Fresh controls](panels/transfer/controls.json) | [1/4 strict](round2/final/transfer-controls-corrected.json) | [1/4 strict](round2/paired/transfer-controls.json) | Two incomplete purchases needed clarification and received silence. One race deferred correctly. One qualifying-only answer violated a strict abstention target, even though it explicitly said the final result was unknown. |

The [first panels](panels/frozen.sha256) and [separate transfer panels](panels/transfer/frozen.sha256) were fixed before their respective openings. The writers knew the problem families. These small internal tests do not estimate population accuracy. Offline requests ran in a new network namespace with read-only inference. The [native comparison driver](verification/paired.cpp) fails if a teacher call appears or if any repeated answer or grade changes. Four passes per final panel give one first pass and three warm repeats. Warm medians include both answered and deferred requests. On the opened language panel the median was 11.75 ms and p95 was 22.64 ms. On the opened motion panel they were 14.45 and 101.70 ms. Timing samples are small and machine load varied.

### How one unsafe lesson changed the design

1. In the [automatic run](round2/live.log), one of nine requests was served locally. Eight produced Inkling observations. The ordinary native maintenance owner reviewed them. Two proposals bound an incidental phrase as the arithmetic relation. Numeric substitutions alone preserved that mistake. In the [failure trace](round2/pre-control.json), east/east, west/west and unspecified directions all produced 18 miles.
2. Requiring input-side grounding and agreement between nominations [withheld both lessons](round2/status.json). The opened motion panel rose to [3/6](round2/final/motion-corrected.json) from other lessons. The unsafe answers disappeared. For Pat and Kim, one teacher pass picked “east” and another picked “the”.
3. The [new verifier](../../../src/v2_supervision.cpp) discovers parallel rate clauses by their aligned word positions. Before approving a paired relation, it changes one cue at a time and then swaps both. With 6 and 3 mph over 2 hours, Inkling supplied 6 miles for both equal-direction variants and 18 for the swap. [Recorded proof](round2/paired/evidence.json). The verifier used 11 receipts for this lesson, including 3 new calls with 432 prompt and 564 decode positions. The [incremental review](round2/paired-review.json) took 16.876 s including 488 ms for the [candidate fit and checks](round2/paired/fit.json). Those checks cover 16 examples, 550 rehearsal rows, 6 retention examples and 11 serving checks. This last update made 179 span updates and zero learned relation-weight updates. The new dendrite is a separately verified executable link.
4. The first paired version [wrongly answered 56 miles](round2/paired/unsafe-before-tail-check.json) even after a runner stopped early. Requiring the verified boundary after the second speed fixed that control. On [12 diagnostic variations](round2/paired/interventions.json), both 9 and 5 mph for 4 hours and the reversed bearings yielded 56 miles, with zero teacher calls. Six unsupported controls deferred. Four answerable variants still deferred, including changed names, both same-direction variants and an individual-distance question. The negative trials disqualify the sum operation. A distinct valid path is still needed to answer them.

### A clean replay revealed interference between domains

The [chronological replay](verification/README.md) used 14 observations and 85 recorded probes. An update about “the same way” accidentally removed uncertainty over “line” in a different race question. ANPM then answered Eve from official standings without evidence about who crossed the line second. The new serving check protects prior withheld language gaps. The [first candidate was vetoed](verification/protected/rejection.json). A [bounded retry](verification/preserve/retry-fit.json) preserved the affected token’s 25 feature groups and learned the new motion example. The [final checkpoint](verification/preserve/status.json) admitted eight observations with 16 supervised examples and withheld six. A [desktop capture](ui/replay.png) shows the published retry. All 50 answer and grade pairs matched the earlier incremental study across six panels, including the remaining failures. This measures repeatability of observed behavior. Neither the binary nor the correctness score is 50/50.

## Memory and actual costs

[Native measurements](verification/memory.json) from [the measurement program](verification/memory.cpp). The two C++ allocations have different purposes. The mutable store supports growth. A separately built packed snapshot contains a lookup directory and executable payload. Both are in RAM when instantiated. The model column is the size of a file, which cannot be equated with process memory. The first row uses the shared base model. Later rows use the active model from each study copy.

| Study stage | Pathways | Link files | C++ resident store | C++ packed index | LSM file |
|---|---:|---:|---:|---:|---:|
| Start | 170 | 69 | 429,832 B | 403,208 B | 3,069,022 B |
| First review | 173 | 71 | 430,438 B | 403,358 B | 3,466,539 B |
| Agreement check | 174 | 72 | 430,640 B | 403,408 B | 3,606,428 B |
| Paired interventions | 175 | 73 | 430,842 B | 403,458 B | 3,703,731 B |
| [Final chronological replay](verification/preserve/memory.json) | 175 | 73 | 430,842 B | 403,458 B | 3,706,348 B |

Pathway residency rose **1,010 B** and the packed snapshot grew **250 B**. The model file grew **634,709 B** (619.83 KiB) in the intervention branch and **637,326 B** (622.39 KiB) in the chronological replay. These figures exclude the observer, GPU weights and the proof archive. All four copies reported zero checkpoint errors and zero pending checkpoint records. A file count alone does not show that a dendrite executed. See the [request trace](round2/paired/direction-controls.json) for the scale dependency.

The [development ledger](training/probe-ledger.json) covers 50 distinct teacher probes across the first attempts, 10,253 input positions and 4,294 decode positions. It includes discarded attempts. The later live cycle added 53 review calls with 9,814 input and 5,549 decode positions between [start](round2/start.json) and [finish](round2/finish.json). [Revisiting the evidence](round2/status.json) on a clean branch needed two new calls before paired verification. A checkpoint's cost display counts new work by events on its own branch. It excludes cached receipts, interrupted work and foreground calls. Do not interpret that counter as the cost to recreate the entire study.

## Phase 3 and deployment

The [next eight public prompts](phase3/README.md) used the same teacher and completed at EOS with 5,307 total model positions. The original promotion lost one correct result. The reloaded candidate must now pass an execution check against a temporary graph as well as language-model checks. The [last run on the final binaries](verification/phase3/pairs.json) reproduced **1/8 before and 1/8 after**. On ordinal 194 the older local route took 69.63 ms, the new learned route 23.08 ms, and the recorded direct teacher call 3,289.62 ms. These are individual wall times. The [changed values](phase3/release512/challenges/opposite.json) gave 45 miles in a separate run. No new request coverage was established on this batch. The [cursor](phase3/continuation.json) starts at 202.

The desktop defaults to **Inference → V2 reader → assist**. **Learning** shows the selected store’s actual queue, LSM version, costs, reasons and sleep state. [Earlier withheld state](ui/corrected.png) and [published state](ui/paired.png) use isolated copies. Study lessons are not silently transferred to a personal checkpoint. The automatic handler follows the existing queue policy on the configured growing store. Use `ANPM_ROUTER_TEACHING=manual` for an isolated review, `ANPM_SEMANTIC_TEACHING=off` to suppress V2 teaching, and the existing sleep settings for scheduled consolidation. A successful background lesson takes effect on a later request.

The [native ownership map](../../implementation-language.md) describes the application boundary. The desktop remains Tk. Historical Python benchmark reruns are explicitly separate. The isolated Three.js renderer still runs JavaScript. The [scene tests](scenes/native-final.log) used a temporary bounded Linux service because this WSL session lacked the user service bus. A normal desktop image run with a user bus was not exercised. The service guard remains in place.

## Verification and reproduction

* [Release](verification/release.log) and [ASan/UBSan](verification/sanitize.log) passed 27/27 each. The [model replacement test](verification/pinning.log) passed 20 repeats after fixing a stale mapping caused by rapid inode reuse. [Desktop and curriculum checks](ui/README.md), [worker update tests](lsm/README.md), [scene acceptance and controls](scenes/README.md), and [binary digests](verification/final-binaries.sha256) are separate evidence.
* Rebuild in Ubuntu-20.04 from the WSL checkout. The following replay uses real Inkling receipts, verifies hashes and trains in temporary empty stores with networking disabled. It includes mismatched adapter, damaged receipt, disabled link, missing duration and paired-direction tests. [Five tests passed](verification/loop.log) using the matching study base. Four run without a previous checkpoint.

```bash
cd /home/david/projects/anpm
bash scripts/dev.sh check
bash scripts/dev.sh sanitize
export ANPM_TEST_LESSON_BASE="$HOME/.cache/anpm/v2/store"
ANPM_TEST_LESSON_REPLAY=1 ANPM_TEACHER_ADAPTER=native \
  bash scripts/dev.sh run unshare -Urn python tests/test_semantic_learning_loop.py -v
```

For a new monitored run, start the pinned observer using `bash scripts/launch-path-desktop.sh --server-only`. Check `anpm-train --ram-guard` and use its process supervisor with the 10% threshold. [The log](progress.md) describes an actual reserve stop. Use a disposable copy with existing credentials and active workloads excluded. [Review commands and study-specific steps](progress.md) identify which results can be replayed from receipts alone. Historical study files retain earlier binaries and earlier outcomes.

