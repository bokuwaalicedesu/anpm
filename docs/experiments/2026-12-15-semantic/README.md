# Semantic routing and verified plans • 15 December 2026

**Decision — keep Assist opt-in.** A small trained CPU model and the existing verified readers can now supply evidence to a common C++ planner for two-item USD purchases and race results. With correct input roles the planner solved all six complete and two partial cases on the first panel. On a second panel, learned routing solved three complete cases and both partial cases. Three purchases still needed a teacher. This is evidence for a bounded language interface, with much more coverage needed before a general cutover.

[Implementation and resume log](progress.md) · [Build snapshot](baseline/checkout.txt) · [Model and fitting commands](lsm/README.md) · [Automatic teaching trial](teaching/README.md) · [Native portable API](api/README.md) · [Language inventory](../../implementation-language.md)

## What runs

~~~mermaid
flowchart TD
    U[Prompt and conversation state] --> H[Native request gate]
    H -->|off| L[Original C++ dispatch]
    H -->|shadow or assist| F{Verified fast reading?}
    F -->|yes| G[Request graph with source evidence]
    F -->|no| M[CPU span and directed relation model]
    M --> G
    G --> V{Guarded bindings and goals}
    V -->|User fact missing| Q[Ask and retain scoped alternatives]
    Q -->|Reply with same session| H
    V -->|Resolved| K[Find installed capability and verify dependencies]
    K --> P[Order operations and share intermediate values]
    P --> R[Assemble the requested outputs]
    V -->|Conflict or gap| T[Defer with cause or call allowed teacher]
    K -->|Missing record or link| T
    H -->|shadow also runs| L
    L --> R
    T -->|Eligible observation| W[Native queue and verifier]
    W -->|Verified procedure or dendrite| A[Persistent pathway store]
    W -->|Verified race alignment| B[Offline C++ fit and promotion checks]
    B -->|Versioned model| M
    A --> K
    A --> S[Scheduled or manual consolidation]
~~~

The diagram combines request and maintenance lifetimes. In shadow the original route alone produces the response and any ordinary observations. A candidate cannot mutate the session or send another teacher request. In assist an owned interpretation cannot fall through to a more permissive reader after a veto. Unmatched domains and an unavailable optional encoder retain access to the existing route. The model does not generate prices, names, graph IDs or admission proofs.

* The [shared evidence adapter](../../../src/semantic.cpp) checks spans in UTF-8 bytes, directed relations, uncertainty and ownership. It keeps dollars as integer cents. A verified race hit can skip the model. A missing receipt owner can be grounded by the installed purchase reader only if the model evidence agrees. Existing verified readers and domain guards remain explicit.
* The [planner](../../../src/semantic_plan.cpp) reads operation order from the admitted purchase graph, binds typed inputs, validates the required link and shares arithmetic for several outputs. Race execution checks the stored selector and distinguishes event stage and measurement basis. This is bounded planning over two existing operation families. A universal goal solver and automatic synthesis of new validators remain open.
* The [engine](../../../src/request_engine.cpp) owns dispatch, dialogue and timing. Short-lived authenticated state binds the pending question to a session, store and revision. It cannot be copied to another store or silently reused after cancellation. Start a new dialogue when the process restarts. Admitted knowledge survives restarts.
* The [worker](../../../src/semantic_teaching.cpp) exports verified race evidence. [C++ training](../../../src/lsm_train.cpp) evaluates and publishes a separate language bundle. [Maintenance](../../../src/maintenance.cpp) schedules queue and sleep work under their existing policies. Serving never refits a model. No new prompts were added to the production dispatcher to solve either panel.

## A complete decision trace

“I paid $46 for three pins and two shirts. The pins cost $2. How much was each shirt?” The [old run](baseline/dialogue.jsonl) silently used a unit price. In [Assist](evaluation/dialogue.jsonl) ANPM asked **“Was $2 the price per item or for all pins together?”** The following branches each started from the same pending question.

| Reply | Computation in cents | Result per shirt |
|---|---|---:|
| Each pin. | (4600 − 3 × 200) / 2 | $20.00 |
| For all three. | (4600 − 200) / 2 | $22.00 |
| Actually, four pins, $2 each. | (4600 − 4 × 200) / 2 | $19.00 |

The line-total capability removes the multiplication from the verified parent and tests the projected arithmetic by reconstructing 64 receipts. The [qualified projection](evaluation/projection.json) is installed **only in a disposable copy**. Without it, the same question is asked and the line reply yields a capability gap. Disabling the dendrite with the program still installed also prevents execution. The two-output control returns $40 combined and $20 each from one subtotal. After “Iris finished first and Will came second,” the question “And who came second?” resolves to Will in the same conversation.

[28/28 dialogue and lifecycle checks](evaluation/controls.jsonl) include one ambiguous price and three successful resolutions, cancellation, expiry, session isolation, missing records, missing model, execution limits and serial/parallel agreement. [5/5 evidence interventions](evaluation/interventions.jsonl) rejected changed quantity owners, exchanged price and goal, invalid offsets, an uncertain stage and conflicting places. These are targeted checks, not population rates.

## Offline comparison

The [first panel](evaluation/sealed.json) was written and [hashed](evaluation/frozen.sha256) before fitting. The [second panel](evaluation/transfer.json) was separately authored by a contributor to the model study without seeing the first questions and [frozen](evaluation/transfer.sha256) before the join repair. Neither panel is an external human evaluation. The supervised training source uses 92 authored families. Test cases never enter the training set. Opened cases become regression evidence.

| Snapshot and route | Exact answers / 6 | Correct partial / 2 | Eligible deferred / 8 | Controls withheld / 4 | Wrong accepts / 12 |
|---|---:|---:|---:|---:|---:|
| First panel • [off](evaluation/first-off.json) | 3 | 0 | 5 | 4 | 0 |
| First panel • [shadow](evaluation/first-shadow.json) | 3 | 0 | 5 | 4 | 0 |
| First panel • [Assist, first attempt](evaluation/first-assist.json) | 3 | 1 | 4 | 4 | 0 |
| First panel • [verified roles supplied by test](evaluation/first-manual.json) | 6 | 2 | 0 | 4 | 0 |
| Opened first panel • [Assist after repair](evaluation/retention.json) | 4 | 1 | 3 | 4 | 0 |
| Opened first panel • [without old language matching](evaluation/timed-assist-no-reader.json) | 3 | 1 | 4 | 4 | 0 |
| Opened first panel • [empty store](evaluation/empty.json) | 0 | 0 | 8 | 4 | 0 |
| Second panel • [off](evaluation/transfer-off.json) | 0 | 0 | 8 | 4 | 0 |
| Second panel • [Assist](evaluation/transfer-assist.json) | 3 | 2 | 3 | 4 | 0 |

A partial requires an explicit scope-only or basis-only outcome. For example, qualifying evidence cannot name a final winner. A protected case requires no answer. Offline failures can appear as a teacher-disabled error, so a withheld case need not be a useful clarification. The manual arm supplies spans and relations to an internal test entry, with no operation choice or final answer. The [C++ grader](verification/evaluation.cpp) checks full strings and outcome tags. It does not independently verify every sentence of a partial explanation.

First Assist gained Zoya and the qualifying-only answer, but dropped the original $4 brush answer. An incomplete target edge prevented a unique join. Allowing the installed reader to bind missing edges under agreement recovered it without changing model weights. After that repair, two extra eligible cases were served and none of the original three was lost. Questions about the ropes, Dev and official versus crossing order still had uncertain language. The second panel gained $54, Beck, Jules and two appropriately limited results. Its three failed purchases had incomplete roles, no unique item assignment and an unmatched reading respectively. [Blocking both old language matchers](evaluation/transfer-no-reader.json) left all five second-panel outcomes intact. Stored arithmetic and selector validation still ran. Four protected examples per panel are insufficient to infer a general false-accept rate.

The handover's independent [opposite direction](evaluation/runner-opposite.json), [same direction](evaluation/runner-same.json) and [missing duration](evaluation/runner-duration.json) probes all deferred offline. No applicable plan was selected. The last case also failed to ask for duration. No runner-specific handler was added and no connected counterexample lesson was attempted for this gap.

## Latency, work and storage

[Native summary](evaluation/summary.json) · [C++ timing and scoring](verification/evaluation.cpp) · [C++ aggregation](verification/report.cpp). Timed the opened first panel after the join repair. Each arm used a separate process and one priming pass, then ten more passes in fixed panel order. The end-to-end timer includes the call to `anpm_engine_ask`, option and result serialization, and excludes the test's parsing of the returned JSON. It includes misses. Warm p50 uses the lower median and p95 uses nearest rank. A separate [off](evaluation/cold-off.jsonl) and [Assist](evaluation/cold-assist.jsonl) cold run used a new process per question, excluding process launch. Linux page cache was left intact.

| Mode | Cold p50 / p95 ms, 12 | Warm p50 / p95 ms, 120 | First 12 loads / forwards | Legacy attempts / store lookups / semantic plan steps | Peak process KiB |
|---|---:|---:|---:|---:|---:|
| [Off](evaluation/timed-off.json) | 64.41 / 110.81 | 48.13 / 77.23 | 0 / 0 | 240 / 111 / 0 | 29,340 |
| [Shadow](evaluation/timed-shadow.json) | — | 52.68 / 79.68 | 1 / 12 | 240 / 155 / 11 | 33,724 |
| [Assist](evaluation/timed-assist.json) | 27.90 / 47.28 | 9.40 / 19.48 | 1 / 12 | 0 / 48 / 11 | 27,964 |
| [Assist, fast readers blocked](evaluation/timed-assist-no-reader.json) | — | 10.15 / 20.70 | 1 / 12 | 0 / 28 / 8 | 26,428 |

The count of instrumented legacy attempts excludes work internal to a reader. Store counts cover public directory lookups. Semantic steps count recorded instructions, including shadow evaluation. These counters do not measure FLOPs. Bypassing the long legacy chain on owned cases is consistent with the latency change. The timing comparison does not isolate causation. Scope was a small fixed workload, with no randomization or UI overhead. The later unrelated percentage key change was verified separately.

Of 120 Assist measurements, **50 produced complete or partial answers**. Their median was 10.06 ms and p95 was 20.22 ms. The other 70 include three eligible misses and four controls per pass. All local scoring used network isolation with teaching blocked and the store read-only. Its file-content digest was identical before and after. The classifier itself used one forward per request on this workload. A [known race](verification/race-enabled.json) exercised the verified fast path without any encoder call.

### Inkling comparison

On the same [12 questions](evaluation/teacher.jsonl), the connected local Inkling 2 Mini observer took 81.331 s summed wall time. It processed 702 prompt and 4,372 decode positions. It answered all six complete cases correctly on inspection and distinguished the two limited cases. On controls it sometimes introduced assumptions, including a price based on treating bags as coats. Its free-text qualifications were not scored as ANPM abstentions.

For the five inputs answered wholly or in part by Assist, Inkling used 305 prompt and 905 decode positions and took a median 4.112 s. ANPM used zero Inkling positions. The corresponding share of baseline positions was **1,210 / 5,074 = 23.85%** if all other questions were sent to Inkling unchanged. This is a workload proxy including one partial answer. No mixed fallback pass or hardware-level neural operation count was measured. The model produced more prose than the local answers. One connected run per question gives no steady-state speedup estimate.

Two earlier attempts were interrupted after three completed requests each ([first](evaluation/teacher-interrupted.jsonl), [second](evaluation/teacher-interrupted-2.jsonl)). They add 1,570 known positions and 27.723 s. Usage for two incomplete requests is unknown. The [10% memory reserve](evaluation/reserve-stop.json) halted the next run at 8.971% Windows memory available. The [first three rows](evaluation/teacher-start.jsonl) were retained and the process resumed at case index 3. They are included once in the final 12. Peak GPU memory during the connected requests was not captured.

### Three independent memory measures

The [one new projection](evaluation/memory.json) was added to a copy of the 169-record, 68-link checkpoint. The [candidate audit](verification/evidence-audit.json) passed. The separately taught race extension occupied a different copy. Do not infer 171 records in the user's store.

| Object | Before | After | Increase |
|---|---:|---:|---:|
| C++ packed directory and payload | 402,976 B | 403,208 B | 232 B |
| Payload inside that image | 396,208 B | 396,400 B | 192 B |
| Growing C++ store, accounted resident memory | 429,448 B | 429,832 B | 384 B |
| APM checkpoints on disk | 494,117 B | 494,890 B | 773 B |
| Evidence inside APMs | 61,658 B | 61,862 B | 204 B |
| Dendrite files | 7,604 B | 7,704 B | 100 B |

The packed directory and growing store are two native representations. Both use RAM when resident. The probe constructed and released the packed snapshot before measuring the growing store. Neither counter measures total process memory. Disk rows omit auxiliary journals and file allocation overhead. The [base language bundle](lsm/base.json) is separate at **3,069,022 bytes**. Its [measured private RAM increase](lsm/base-memory.json) was 3,744 KiB in the isolated process. The budget was 16 MiB and warm request p95 under 40 ms. The pilot met both performance targets but failed the first-attempt full-answer improvement gate.

## Teaching and preservation

* A [real foreground miss](teaching/README.md) cost 206 Inkling positions. A nomination and eleven probes cost 2,669 more. One verified extension changed four related cases from 0/4 to 4/4 with the teacher disconnected. The earlier 211 outcomes were unchanged. Duplicate delivery was idempotent, a changed scope required new evidence and an interrupted worker resumed without a second lesson. These four are opened, related examples.
* [C++ fitting](lsm/README.md) used 550 expanded examples and 26,836 directed pairs. The base and linear models each exactly recovered 13/16 held-out graphs. A separately versioned model incorporating one verified Inkling record reached 14/16. The difference is a single row and does not establish broad improvement. The main tables use the frozen base. Candidate rejection, a stale writer, an identical update and byte-exact rollback were exercised in isolation. Only a bounded class of race proofs currently feeds this exporter. Global fitting remains a separate explicit operation.
* [Native API parity and connected trial](api/README.md) restored missing host hooks, exercised repeat IDs, the external and connected boundaries, evidence export and serving during a blocked discovery. Nine teacher calls cost 4,908 positions. A teacher lesson combined with subtotal knowledge to compute $43 offline. “One noret” required a manual source amendment to “a noret” before the study succeeded. A wording lesson subsequently failed verification. This is an existing representation with learned parameters.
* [Off before](verification/off.json) and [Assist before](verification/assist.json) both bound the percentage smoke prompt but missed the stored equation. Foreground and curriculum code had constructed different graph contracts. [Shared C++ identity](../../../src/percentage_keys.hpp) now writes the original canonical policy and schema and reads both prior variants with original bank and operation pins. The same data gave 9 litres in [Off](verification/key-off.json), [Assist](verification/key-assist.json) and an [encoder-free build](verification/key-disabled.json). No conversion or rewrite was required. Two old-key restart tests guard this.
* The [scene admission gate](verification/scene-checks.md) now verifies reconstruction and teaching evidence in C++. Existing scene authoring and some experimental/training paths still depend on Python. This study did not rerender a scene or verify a repository-wide removal of Python. No teaching request used another model.

### Verification

[Release](verification/release.log) · [Sanitizers](verification/sanitize.log) · [Encoder-free dependencies](verification/disabled-build.txt) · [Final isolated regression sweep](verification/final-python.log) · [Scene integration checks](verification/scene-final.log) · [Failed attempts and environment](verification/python-notes.md). These suites overlap and should not be added together. See the [resume log](progress.md) for commands and outstanding gates.
