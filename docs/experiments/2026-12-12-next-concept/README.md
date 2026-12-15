# Can ANPM learn which comparison a new question requires?

**Decision. Freeze the established conditional planner as the default. Preserve the learned comparison router as an opt-in experiment.** On six independently written comparison requests the baseline answered zero locally and the candidate answered five correctly on ANPM. Both deferred “falls below” at equality. The fixed promotion rule required a correct local example of every comparison direction and boundary convention. The strict-below case missed that rule. The experiment used isolated copies of the same 15-pathway, seven-dendrite store. Each case verified the checkpoint and link hashes. [Decision, artifact identities and gates](architecture-freeze.json) · [Predeclared protocol](protocol.md)

## Where the learned decision fits

The existing binder still tries the complete question first. On a miss, an explicitly enabled model can nominate a comparison within a supported two-branch oven/retail request. It scores strict above, strict below, inclusive above, inclusive below and abstention. The checker requires a qualified phrase or supported modifier composition, sufficient confidence and separation from the next score, one temperature reference, matching units, both quantities, a USD unit price and the requested outputs. The same typed executor binds the photo, computes the reading, selects one arm and resolves the admitted retail port. The model fills one operation slot. General planning over arbitrary concepts remains an open question. [Model and guards](../../../scripts/moc_next_concept.py) · [Public integration](../../../scripts/moc_conditional_plan.py) · [Interactive diagram as SVG](../2026-12-12-prompt-flow/conditional-router.svg)

![How the trained comparison reaches the existing conditional executor](../2026-12-12-prompt-flow/conditional-router.png)

## What happened on real requests

Both arms received the identical prompt, image, unit price and clock. Every call used a new interpreter and a copy of the same seed. Arm order alternated between cases. Times are single request wall-clock observations, including OCR and the actual Inkling call on fallback. The first column is the established ANPM dispatcher, so its times on these six requests include fallback. [Full answers, routes, timings and teacher receipts](evaluation.json)

| Frozen wording | Established planner | With learned nomination | What was served with the candidate |
|---|---:|---:|---|
| Exceeds 400 °F, reading 400 | 7.761 s | 134 ms | ANPM, four bags, $7.00 |
| At or above 400 °F, reading 400 | 7.015 s | 154 ms | ANPM, two bags, $6.80 |
| Falls below 400 °F, reading 400 | 8.794 s | 8.834 s | Inkling fallback, five bags, $30.45 |
| At or below 400 °F, reading 400 | 6.919 s | 146 ms | ANPM, eight bags, $16.80 |
| Hotter than 402 °F, reading 401 | 12.101 s | 171 ms | ANPM, five bags, $14.00 |
| Does not exceed 402 °F, reading 401 | 9.274 s | 172 ms | ANPM, four bags, $16.60 |

Across the ten paired public requests (these six, one known control, two unresolved cases and one broader sentence), Inkling evaluated **6,081 positions with the established binder and 2,950 with the candidate**. The difference is 3,131 prompt-plus-decode positions on this particular workload. Acquisition cost 10,229 Inkling positions across ten calls. Input positions, decode positions and FLOPs have different costs. The existing canonical question remained local. Both arms deferred the unresolved references and the broader sentence. The published grades for a deferral assess ANPM's decision to hand off the question. [Paired results](evaluation.json) · [Inputs and independent oracles](sealed-public.json)

## What was learned beyond an exact phrase dictionary?

Inkling supplied below/equal/above truth tables for 60 lessons. All 60 observations qualified against the supplied independent labels after the receipt parser accounted for punctuation. The fit produced a 4,893-byte artifact, including 2,560 signed 8-bit weights and five transformations inferred from paired linguistic examples. Training and the experiment were conducted in Ubuntu 20.04 WSL2 using the local Inkling GGUF. [Teaching details, model costs and limitations](training-method.md) · [Visible teacher receipts](training.json)

A normalized teacher-phrase dictionary solved **the same 5/6**. That accounts for the gain on the main panel. In a separate diagnostic, the full phrases “not hotter than”, “equal to or colder than” and “not cooler than” were absent from the training dictionary. Across five reading/phrase cases the trained candidate composed the appropriate operation **5/5**, while the exact dictionary answered **0/5**. Both deferred the sixth uncertain wording. The diagnostic was written after inspecting the fitted rules. It establishes behavior on those examples, and should be repeated on independent text before claiming broader generalization. [Dictionary control](dictionary-control.json) · [Composition traces](guard-combinations.json)

On 23 independently frozen guard cases, correct local numeric answers rose from **4 to 9**. Both arms produced the expected two local clarifications, and neither incorrectly accepted a request. The guard evaluator used real local ANPM/OCR and intercepted teacher fallback before inference. Its observations cover route safety and supply no Inkling answers or measured teacher latencies. [Guard cases, method and outcomes](guard-notes.md)

## Reproduce the freeze

The native desktop's **Pipeline → Conditional router** scene shows training, nomination, the typed branch and partial fallback. **Experiments → Learned concept nomination** contains the paired requests, operator scores, training receipts, guards and freeze decision. [Desktop comparison](desktop-routing.png) · [Teaching and guard view](desktop-teaching.png) · [Native pipeline](desktop-pipeline.png)

Run from the WSL checkout. The freeze verifier checks every archived member by SHA-256. The optional replay extracts into a temporary directory and runs an opt-in learned hit and an ordinary default hit against the archived code, model and seed. The full paired protocol also requires the existing native Inkling service and OCR runtime.

```bash
d=docs/experiments/2026-12-12-next-concept
bash scripts/dev.sh run python "$d/verify-freeze.py" --replay
out=$(mktemp -d)
bash scripts/dev.sh run python "$d/evaluate-public.py" --model "$d/model.json" --output "$out/evaluation.json"
```

For an explicitly experimental session, set `ANPM_NEXT_CONCEPT_MODEL` to the absolute WSL path of `model.json` before starting the desktop process. An ordinary desktop launch leaves the model disabled. The model weights and system dependencies for Inkling are external to the archive. The application code, experimental model, teacher labels, routing guards, test prompts, fixture identities and reproducible seed are pinned. [Architecture archive](frozen-architecture.tar.gz) · [Fresh-process verification](restored-replay.log)
