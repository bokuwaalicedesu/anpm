# Who answers, what can be learned, and when Inkling takes over

The handover describes two complementary engines, reusable subpaths, and validation before activating a pathway. Its first algorithm tries a known pathway and gives the request to the teacher if it cannot return a valid result. Selective learning from bounded, checkable procedures belongs to the original design. The current percentage grammar, its two-line teacher contract, and the decision to require every part of a compound percentage request to qualify before executing any of them are prototype choices. A planner that gives *only an unresolved subtask* to Inkling would extend today's implementation. [Original architecture and learning model](../../HANDOVER.md#5-learning-and-execution-model) · [Original research levels](../../HANDOVER.md#6-four-research-layers-do-not-confuse-them)

## When can the teacher leave a lesson?

The percentage example has two different decisions in time. **Before Inkling runs**, the application must bind the base quantity, change rate, unit and requested result to a supported contract. On the single-percentage route, a successful lookup returning no record makes that first encounter eligible for a lesson. Explicit control bypasses the learner. An ambiguous request has no complete contract to learn. A known graph that fails in execution goes to fallback with its failure reason. That failure does not automatically authorize overwriting a saved pathway.

**After Inkling answers**, an eligible attempt may still be rejected. The current percentage compiler requires a completed native call, the numerical result with a unit, and one bounded arithmetic equation. It checks the result and unit against an independent arithmetic rule, lifts literals into roles, proves the required polynomial identity in base and rate, and re-evaluates the compiled graph on the original inputs. Success writes a checkpoint. The user can receive the teacher’s visible answer even when the graph fails verification. [Single-request decision and error paths](../../../scripts/moc_client.py) · [Allowed expressions and proof](../../../scripts/moc_teacher_graph.py)

| Condition | Concrete example | Outcome |
|---|---|---|
| Bound first encounter, valid lesson | 200 litres increased by 10%. Requested new volume. Inkling supplied `200 + 200 * 0.10 = 220 litres`. | The observed first encounter returned 220 litres and admitted one graph. |
| No complete binding | “A rate changed by 10 percent. How much?” The starting quantity and requested result are underspecified. | The recorded caller got Inkling’s clarification. The existing graph count stayed at one. |
| Eligible input, failed proof | As a negative control we supplied the real compiler with `200 + 10 + 10 = 220 litres`. At 100 litres and 10%, the same expression structure gives 120. The correct total is 110. | The proof rejected the expression. We constructed this candidate specifically to test the verifier. |
| Correct numerical answer outside the current grammar | In the earlier T5 study Inkling wrote `60 kg * (1 + 0.175) = 70.5 kg`. The left-hand unit was embedded in the expression. | The independent numerical grade passed. That study's strict equation check could not compile the wording. |

Eligibility is handler-specific. Grounded curriculum lessons, for example, can require independent grading of an answer or artifact, a typed graph proposed by the teacher and agreement with the bound source data. The ordinary live grounded fallback marks the teacher answer as ineligible for that training flow. A model response by itself does not train every route. [Archived percentage requests](../2026-12-12-prompt-flow/examples.json) · [Actual T5 teacher response](../2026-12-07-percentage-budget/percentage-budget.json) · [Negative control and archived oven cases](routes.json) · [Grounded admission code](../../../scripts/moc_grounded.py)

The table records the pre-change runtime. The later [subtask and clarification study](../2026-12-12-subtask-learning/README.md) tests what happens when some independent clauses are known or a missing-input action has been learned.

## Three meanings of fallback in the diagram

| Decision that failed | What ANPM knew | What happened |
|---|---|---|
| Bind roles, units and requested result | A percentage is mentioned, but “A rate changed by 10 percent. How much?” leaves the base and the target unknown. | No complete contract lookup. The teacher received the request and identified the missing information. |
| Find an admitted program and check its prerequisites | “What is the oven setting in Fahrenheit?” specifies a target. In case M1 the required picture was missing. | The guard deferred before any graph operation ran. The teacher received the full question and the reason. |
| Evaluate graph nodes with their ordered inputs | Case C1 supplied a picture. The source and OCR nodes ran and found the “SET TEMPERATURE” label. The text under that label did not identify a numerical value and unit. | Conversion could not consume that operand. The grounded handler sent the full question, OCR text and coordinates, and the gate reason to Inkling. Inkling reported that the value was unreadable. |

“Ordered operands” simply identifies which producer supplies each input. A subtraction reads a particular left value and a particular right value; a temperature conversion expects a value with a source unit. On the C1 route the OCR work remained useful in the teacher request, even though ANPM could not answer. On the compound-percentage route the application checks that **all** clauses have qualified graphs before it schedules any arithmetic. These routes cooperate at different boundaries. [Original no-image trace](../2026-12-07-context-composition/oven/runs/M1-desktop.json) · [Original unreadable-image trace](../2026-12-07-context-composition/oven/runs/C1-desktop.json) · [Compound preflight and teacher handoff](../../../scripts/moc_numeric_desktop.py) · [Forwarding observations](../../../scripts/moc_grounded_desktop.py)

## What a subtask-level hybrid would do

For two independently bound clauses, the planner could execute a known clause locally, request only the second clause from Inkling, and preserve the original answer order. If the second clause consumes the first result, the handoff would need a typed value with its unit, scope and provenance. If the split or dependency is ambiguous, the complete question still belongs with the teacher. This kind of cooperation can operate on typed values at the application boundary. Resuming a transformer at an intermediate layer would be a separate experiment requiring compatible neural sequence state. Any new subpath would pass its own admission checks before future use.

An experiment should compare whole-request fallback and subtask-only delegation on the same prompts. Record which clauses actually ran locally, the text and values supplied to Inkling, the teacher's evaluated positions, the final answer grade, whether the missing graph was learned and whether a repeat can run locally. Count wrong partial answers separately. These criteria test the user's intended cooperation directly.

## Live test of one known clause and one missing clause

We imported only the previously qualified *remaining after loss* graph into an isolated store and established that it answered the first clause alone. Then we used the existing two-clause entry point. Its literal `||` marks the boundary between the independently worded questions. This removes natural-language splitting as a possible explanation for the outcome.

| Request | Engine that answered | Observed result | Evaluated Inkling positions | Saved graphs |
|---|---|---|---:|---:|
| 200 litres minus 10%, remaining volume | ANPM | 180 litres | 0 + 0 | 1 → 1 |
| Remaining volume after losing 10% of 200 litres **and** new volume after gaining 10% on 200 litres | Inkling, full two-clause request | 180 litres and 220 litres | 183 prompt + 700 decode | 1 → 1 |
| Ask the missing increase question by itself | Inkling, then ANPM admitted the equation | 220 litres | 163 prompt + 330 decode | 1 → 2 |
| Repeat the exact two-clause request | ANPM | 180 litres and 220 litres, in input order | 0 + 0 | 2 → 2 |

The offline boundary check observed a qualified hit for the first part, a missing graph for the second part, and zero calls to the arithmetic scheduler. The live test forwarded the original two-clause string once to the real model, with no intermediate answer supplied. Inkling returned both correct answers. That combined reply left the store unchanged. Only the subsequent single-clause request admitted the missing graph. On the last request ANPM supplied both results and recorded one cross-pathway value transfer. This is direct evidence of composition among admitted graphs and a concrete gap in mixed ANPM/Inkling execution. [Live handoffs, checkpoint IDs, answers and node events](mixed-live.json) · [Live recorder](mixed_live.py) · [Independent preflight instrumentation](routes.json)

## Warm-up and KV reuse

We excluded the first bypass and scored the second in each of five blocks. Both used the same prompt as the following empty-store request. We checked the rendered prompt and all input and sampled ID hashes, the visible answer, model-evaluated positions and the server's separate cached-prefix counter. A resident model, reused GPU allocations and within-request attention state are distinct from the reuse of *previous requests’* prompt positions. The original desktop percentage harness explicitly sends `cache_prompt=false`. The same setting remained active for both routes in these five blocks.

| Route | Median per request | Min–max, 5 observations | Evaluated prompt + decode | Reused prefix |
|---|---:|---:|---:|---:|
| Inkling only, scored second bypass | 8,960.424 ms | 8,830.917–8,966.255 ms | 163 + 330 | 0 |
| Empty ANPM → Inkling answers → admission | 9,008.779 ms | 8,946.463–9,022.513 ms | 163 + 330 | 0 |
| ANPM answers the identical request | 0.495 ms | 0.480–0.649 ms | 0 + 0 | No model call |
| ANPM answers the changed 60 kg, 17.5% request | 0.457 ms | 0.432–0.592 ms | 0 + 0 | No model call |

Values are elapsed time around the complete public Python call. Each accepted first encounter includes binding, the real model call, verification, default synchronous checkpointing and scheduling discovery. Across the five learning requests the median elapsed **outside** the timed native call was 27.40 ms, which includes routing, validation, persistence and other request work. Attributing a difference between route medians to checkpointing alone would require tighter instrumentation. The fixed-order sample, local machine load and short series limit generalization. Model startup, GUI painting, history writes, and completion of the background worker are outside the primary timer. [Five raw blocks and environment](benchmark.json) · [Reproduction and assertions](warm_bypass.py)

We also enabled cross-request prompt caching for two otherwise identical bypass calls on the same running server. Both reused **159 of 163** prompt positions and evaluated four. The second took **8,147.673 ms** and still evaluated all 330 decode positions. Its sampled IDs and answer matched the primary control. The server log reported restoring a checkpoint covering 159 positions. This probe distinguishes genuine prefix reuse from general warm-up. [Probe records](benchmark.json)

### Both measured routes with a genuinely warm prefix

In a second study both model-bound routes used prefix caching. Before **each** scored route, we sent an identical bypass primer and excluded its time. The scoring order alternated across four pairs. Each ANPM teacher call started with an empty graph store. The server reused the same 159 positions, evaluated four additional prompt positions and evaluated 330 decode positions in all eight scored native calls. Every rendered prompt, prompt ID sequence, sampled ID sequence and answer matched the cache-disabled comparison.

| Route | Median per request | Min–max, 4 observations |
|---|---:|---:|
| Inkling only, scored second bypass | 8,808.918 ms | 8,739.888–8,903.241 ms |
| Empty ANPM → Inkling answers → admission | 8,749.188 ms | 8,654.901–8,937.726 ms |
| Same input answered by the admitted ANPM graph | 0.663 ms | 0.512–0.889 ms |

The four paired differences for teacher plus admission minus bypass were −85.0, −143.8, +34.5 and +24.4 ms. Their changing signs and overlapping ranges limit inference about overhead from end-to-end timing alone. Prefix reuse reduced the evaluated prompt positions from 163 to four; generation still evaluated 330 positions in both routes. The earlier two-call cache-on probe and this four-pair experiment ran at different times. The paired measurements above provide the comparison under equal cache conditions. [Genuinely warm matched pairs](prefix-pairs.json) · [Record and verify the paired trials](prefix_pairs.py) · [Desktop case inspection](desktop-mixed-case.png)

## Reproduction

Run these commands from the WSL checkout. The final two scripts assert the historical whole-request routing shown here and require the pre-subtask implementation. To run current routing, use the [new study protocol](../2026-12-12-subtask-learning/README.md#reproduce). Output paths in `/tmp` preserve the original observations. Keep the GPU free of other inference workloads during the timing runs. Each script uses a disposable store for admission tests. The primary and prefix-enabled protocols use the same local observer and model. Prefix caching is enabled only for the designated experiment calls.

```bash
bash scripts/launch-path-desktop.sh --server-only
study=docs/experiments/2026-12-12-fallback-audit
bash scripts/dev.sh run python "$study/warm_bypass.py" --trials 5 --output /tmp/anpm-second-bypass.json
bash scripts/dev.sh run python "$study/prefix_pairs.py" --pairs 4 --output /tmp/anpm-prefix-pairs.json
bash scripts/dev.sh run python "$study/routes.py" --output /tmp/anpm-routing-cases.json
bash scripts/dev.sh run python "$study/mixed_live.py" --output /tmp/anpm-mixed-clauses.json
```

In the WSLg desktop, **Pipeline → Warmed comparison** opens this study. The historical token traces remain accessible from the original Pipeline route selector. [Native study screenshot](desktop-control.png) · [Original pipeline examples](../2026-12-12-prompt-flow/README.md)
