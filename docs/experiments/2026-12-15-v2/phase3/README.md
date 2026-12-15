# Phase 3 continuation · requests 194–201

Can the automatic teaching loop add a usable relationship when the examples come from the existing mixed public training stream? The comparison starts from a growing store with 170 active pathways, 69 context links and one archived consolidation backup. The previous batch ended at ordinal 193. We reviewed the next eight prompts for suitability and used every one, in order. Each request is an independent turn.

**The first model update regressed from one local response to zero.** A prepublication serving test and a learned result role fixed that regression. The corrected result is **one local response out of eight, both before and after**. The one response changed implementation. There was no net gain in request coverage. These are training-prompt repeats, not an independent benchmark. The changed-number check below tests a narrower kind of transfer.

## Evidence and provenance

- [Review and source hashes](reviewed.json), [frozen prompts](training.json) and [source provenance](provenance.json) contain user inputs only. No target answer, reward or assistant message was passed in. Row 201 includes a known value inside the original inverse problem. The corpus is a public stimulus mixture. It does not establish what Inkling originally trained on.
- [Native stream reader](../../../../src/phase3_main.cpp) checks the previous batch's hash, last ID, offset and length. It streams the same sorted round-robin order, verifies the manifest and every compressed training shard entered, and compares each selected ID and prompt digest to the review. [Integrity checks](integrity-tests.log) include six negative cases and a byte-identical second freeze. [The continuation record](continuation.json) starts the next review at 202.
- [The original eight Inkling observations](observations.json) all matched durable manual-review queue items by prompt, answer, teacher request ID and work ID. Each receipt has a nonempty visible answer and ended normally. The old trainer's nested `foreground_teacher_calls` array is empty on these direct acquisitions. Count the eight distinct `native_request` IDs in the [receipts](receipts/results.json), not that legacy field. We supplied no previous pending, done or unanswered jobs from the growing store.
- These eight calls consumed **1,543 prompt positions and 3,764 decode positions**. The sum of the trainer's answer timers was **79.857 s**. A [separate supervisor](ram-1403533.json) sampled every 0.5 s with a 10% reserve. Its minima were 27.659% available on Windows and 76.898% on Linux. A supervisor interval and the sum of individual request timers use different clocks and scopes. The values are reported independently.
- Both offline passes ran in a network namespace with no external interfaces. Each request used native read-only Assist, the teacher disabled and one monotonic measurement around the engine call. We rejected a pass if a foreground teacher call appeared or the serving snapshot changed. Offline refusals are timed decisions. Their latency does not include obtaining an answer elsewhere.

## What went wrong

The [initial paired run](pairs.json) shows why exact role recognition on training data was insufficient. The old semantic model rejected the interpretation of 194. The existing three-input pathway still returned 9 miles. After learning, the new model took ownership but rejected the requested output. The prompt states “miles per hour” twice and asks for “the distance.” The unit is derivable from compatible rates and elapsed hours. The learned branch wrongly required a separate explicit output unit. The verifier had tested the expressions and labels without running the full serving decision.

The [initial events](learning/initial/status.json) show one published update, four withheld proposals and three input-budget errors. The follow-up work used 12 teacher calls, 2,785 prompt positions and 927 decode positions. The growing store was preserved. This experiment used only disposable copies.

The correction fits a `RESULT_LENGTH` role from verified output evidence and retains unit compatibility checks. A new C++ callback evaluates the reloaded candidate before publication. Its [recorded serving test](learning/checked/fits/9e6ba31e6f3cc56800be99a0d036cf57063ba5225a8505fe0167b66a71a23508.json) checked both complete variants against their expected results. The [three teaching rows](learning/checked/verified/9e6ba31e6f3cc56800be99a0d036cf57063ba5225a8505fe0167b66a71a23508.json) comprise the source, one changed verb and one incomplete request. The incomplete request is excluded from those two complete-answer checks.

A sibling copy began with the same [baseline file hashes](learning/initial/baseline-files.sha256) and [eight original queue records](learning/checked/observations.sha256). It reused existing probe evidence and needed one additional teacher call costing 194 prompt positions and 1 decode position. This is a repair replay, not a cold training cost estimate. The [corrected events](learning/checked/status.json) recorded one publication and seven withholds. The two original model generations and the two sets of diagnostic results remain separate.

## Corrected comparison with the 128-token encoder

The [paired results](checked/pairs.json) include native request IDs, reasons, plans, measured wall times and the model version for each side. The Inkling column is the original connected acquisition. The before/after columns are offline. Each timing is a single observation. No model speedup can be inferred from refusal times.

| Ordinal and task | Before, ms | Inkling, ms | After, ms | After decision |
| --- | ---: | ---: | ---: | --- |
| 194 · Two runners | 70.01 | 3,289.62 | 28.55 | 9 miles via learned direction and scale |
| 195 · Tensor conversion | 96.42 | 9,537.91 | 55.56 | No admitted program |
| 196 · Constrained writing | 54.90 | 6,189.40 | 61.75 | No admitted program |
| 197 · Conditional probability | 55.77 | 12,753.09 | 49.25 | No supported relation |
| 198 · Rewrite email | 9.66 | 8,117.80 | 8.73 | Token budget |
| 199 · Summarize article | 9.06 | 19,832.07 | 8.72 | Token budget |
| 200 · Explain a passage | 9.11 | 11,098.63 | 9.24 | Token budget |
| 201 · Invert a word problem | 82.98 | 9,038.32 | 58.84 | Candidate failed dimensional checks |

The [changed-number trace](challenges/checked/opposite.json) binds rates 9 and 6 and duration 3. The first graph adds the rates to 15. Its scale dendrite passes 15 and 3 to another graph, producing 45 miles with zero Inkling positions. The [legacy route](challenges/before/opposite.json) could already produce 45 miles. The initial new route [failed on this variant](challenges/initial/opposite.json). The corrected branch also refused [same direction](challenges/checked/same.json) and [unspecified direction](challenges/checked/unspecified.json). Same direction is solvable with a difference rule, but the experiment taught this copy only the opposite-direction relationship. Refusal prevents incorrectly returning 45. Missing direction requires more information. The [three challenge prompts](challenges/input.tsv) were frozen before running them. They are analyst-written contrasts after examining the original failure.

## Storage and limits

The original files count all nested `.apm` records. That total is 171 → 173, including one retained file under `sleep-v1/component-originals` throughout. The updated runner distinguishes **170 → 172 active root pathways** and **69 → 70 links**. Root record file payloads changed from 494,890 to 495,968 bytes. Link files changed from 7,704 to 7,805 bytes. Those are serialized file lengths. They do not measure RAM. The corrected LSM file is 3,399,748 bytes. A [separate input-length experiment](lsm-budget/README.md) diagnoses the three previously unencodable inputs.

## Reproduction and safe continuation

Set `B` to the native build directory. Use an unmodified disposable snapshot with no pre-existing queue jobs and no ongoing workers. The trainer requires a manually marked scratch copy. Never mark a personal store. Use a fresh study directory so that measured data cannot overwrite a previous run. The active endpoint, event destination and teacher identity must match the intended local Inkling service. Acquisition and review are the only connected steps.

```bash
P=docs/experiments/2026-12-15-v2/phase3
C=$HOME/.local/share/anpm/corpora/phase3-v1/prepared
R=docs/experiments/2026-12-14-phase3-resumed/follow-on/186-193/training.json
T=$(mktemp -d)
cp "$P/reviewed.json" "$T/"
cp -a "$BASELINE_COPY" "$T/store"
printf 'anpm.phase3.disposable.v1\n' > "$T/store/.phase3-copy"
opts=(--study "$T" --prepared "$C" --prior "$R" --store "$T/store")
unshare -Urn "$B/anpm-phase3" freeze "${opts[@]}"
unshare -Urn "$B/anpm-phase3" before "${opts[@]}"
ANPM_ROUTER_TEACHING=manual "$B/anpm-phase3" teach "${opts[@]}" --trainer "$B/anpm-train"
ANPM_ROUTER_TEACHING=manual "$B/anpm-learn" --store "$T/store" --review-pending
unshare -Urn "$B/anpm-phase3" after "${opts[@]}"
```

The native trainer resumes across durable row receipts and refuses a different batch or teacher identity. A process that dies before writing a receipt can require a repeated teacher call. For a paired repair replay, use `recheck` with `--store` pointing to the unchanged pre-training copy and `--trained` to a separate repaired store containing matching observations. A study should hold one build fixed within each paired pass. Historical measurements above used the earlier limit and the indicated versions. A newly built executable can give different results.
## Final release replay · 512-token LSM

The [final offline pairs](release512/pairs.json) use the same eight observations, two unchanged stores and [the release binaries](release512/binaries.sha256). No further teacher acquisition or model fitting took place. The serving comparison still answered **1/8 before and 1/8 after**. The prior copy returned 9 miles by its existing pathway in 75.716 ms. The trained copy selected the new relation, then followed the scale dendrite to return 9 miles in 24.591 ms. The earlier direct Inkling measurement for this request was 3,289.623 ms. These single observations do not estimate a stable speed ratio.

All eight prompts reached a forward pass on this build. The pre-training copy still exceeded the 32-span cap on the 400-token source article. The trained copy returned `unmatched` on all seven unsupported requests. Both copies refused those seven with the teacher disconnected. The model change affected span counts without conferring new article-writing ability.

The [different-number case](release512/challenges/opposite.json) yielded 45 miles in 24.353 ms. Its [same-direction](release512/challenges/same.json) and [missing-direction](release512/challenges/unspecified.json) contrasts remained unanswered. The trace makes a limitation visible. Inkling suggested “between” as the length cue, and the encoder also tagged “hours” as a target. The requested calculation succeeded under these circumstances, but “between” alone cannot distinguish distance from a time interval or another relationship. A future counterfactual should keep the numbers and direction fixed, then change the requested dimension. Success on this small set should not be read as complete language grounding.

The deployed model also retained [10/12 development graphs](release512/dev.json), [6/6 retention graphs](release512/retention.json) and [13/16 on the previously opened panel](release512/sealed.json). The [release predictor](release512/predictor.json) reproduced all 16 digests from the bounded-input comparison using the same base model.
