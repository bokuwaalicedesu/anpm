# Learning from the two missed purchase requests after the exam

The original unseen result stands. This study starts **after** the first independent score. Only the two missed prompt texts entered [the training inputs](inputs.json). The teacher received no answer key or panel labels. The [combined nomination](combined.json) used the same production module hashes as the sealed generation-1 trial. Later nominations with different hashes measure a separate engineering change.

## What the unchanged learner did

Each question began with its own full copy of generation 1. The foreground answered through ordinary Inkling fallback. We disabled the automatic job queue and sleep scheduling in the study process, then invoked the ordinary background qualifier exactly once per source. This kept the jobs reproducible and prevented a duplicate job. The teacher was allowed its existing interventions and corrections. No investigator retry, phrase edit or model fine-tuning entered this result. Both questions reuse the existing numerical graph.

| Source | Inkling’s grounded calculation | Inkling foreground call | Background qualification wall time | Frozen learner on repeat |
|---|---|---:|---:|---|
| U05, tickets | ($63 − 2 × $4) ÷ 5 = $11 per ticket | 3.123 s | 36.456 s | Deferred |
| U07, cards | ($14.40 − 8 × $0.75) ÷ 3 = $2.80 per card | 3.975 s | 53.175 s | ANPM answered $2.80 |

These are one-time teaching measurements. The first clock covers the model call alone. The second covers the qualifier, including new probes, stored history and publication. It is not request serving latency. The foreground summary has no populated request wall clock. We report the available native teacher clock explicitly.

**Why U05 failed.** Inkling identified “Our club” as the buyer and independently verified that changing the buyer did not change the price. The compiler converted this span to a buyer slot. Its active grammar required a multiword buyer to start with an article and did not preserve the verified possessive phrase. Consequently even the source itself failed binding. The role compiler withheld that source. The attempted U05 generation reported “admitted” because it stored an extra opposite-scope check. Its payload remained identical to generation 1. Counting new generations would incorrectly count this as learned. Inspect the withheld source ID and the repeat lookup.

**Why U07 succeeded.** The accepted relationship keeps the 75-cent rate with eight stamps and gives the remainder to three cards. Changing the owners, amounts, price scope and denomination passed the independent teaching checks. The binding and source IDs appear in the combined record. A later input is priced from its operands.

## Simultaneous offline candidate

We copied the two raw teacher journals, excluding both individual trial generations, into a third generation-1 clone. One qualification pass recompiled the union with the teacher API and network connections disabled. The system qualified the language of **1/2** new sources, retained all 62 old sources, checked 400 instances and reused the original price graph. Both opposite-scope guards were included. The compressed role program increased from 8,747 to 8,822 bytes. The packed program is only part of the retained memory. An independently checked generation or an activation with another label should be reported separately.

- [Individual U05 receipts, hashes and publication outcome](U05/summary.json)
- [Individual U07 receipts, hashes and publication outcome](U07/summary.json)
- [Frozen simultaneous candidate and repeat bindings](combined.json)
- [Candidate binary](combined.apm)
- [Training memory supervisor](ram.json)
- [Incremental teacher request IDs and costs](incremental-cost.json)

## Incremental cost and reproduction

The separate post-exam run used **34 new Inkling calls and 10,766 evaluated positions**. The foreground accounted for two calls and 580 positions. The 32 background calls used 10,186 positions. Summed model-call elapsed time was 94.697 s. Every receipt finished normally, and the engine reported zero cached prompt positions. The 10% available-memory supervisor observed minima of 80.963% in Linux and 43.205% on the Windows host. These incremental totals exclude the original study, offline compilation and comparisons. SHA-256 hashes, native IDs and job times establish the cohort. The pre-exam ledger is preserved.

Run from the WSL checkout. A new nomination must use an unused label. The replay needs the preserved generation-1 clone, including its earlier source evidence, under the study cache. A nomination writes to a new shadow only. To reproduce the frozen result, use its recorded code hashes.

```sh
export PYTHONPATH="$PWD/scripts:$PWD/tests"
R=docs/experiments/2026-12-14-purchase-relations/recovery
python3 "$R/census.py" --verify
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$R/recheck-ram.json" -- python "$R/replay.py" nominate recheck
```

The replay script also has an explicit activation mode for an approved nomination. It checks the previous generation, evidence, code and nomination hashes. The isolated coaching and nomination in this report made no changes to the personal store.

## Subsequent compiler correction and activation

After the frozen nomination above, we retained the complete signed subject whenever the original grammar could not generalize from an article. The code now also reports the outcome for the individual source and stores further verified controls for an unchanged image on SSD. Recompilation used the original native receipts with network and teacher calls disabled. It produced 64 verified sources, 406 internal checks and an 8,888-byte reader. The repaired candidate passed all 30 purchase controls, all 401 developer checks and both held lessons. Activation added one checkpoint containing the same packed program as the reviewed candidate. The user’s 102 original checkpoints and the previous generation retained their hashes.

[Corrected nomination](fixed.json) · [Activation](fixed-activation.json) · [Further variants](../evaluation/recombine/coached.verified.json) · [Before, first test and coached repeat](../README.md)

### Foreground setup correction

A later [queued duration study](../../2026-12-14-phase3-resumed/interval/post-exam/README.md) uncovered a legacy selector in the request API. Passing a directory, as the two foreground calls here did, selects the legacy study adapter. The starting G1 misses were verified separately on the actual RAM clone. We used the two resulting native Inkling answers as teaching observations and invoked normal qualification on independent RAM copies. The nomination, lookup and activation checks used the RAM store. This exercise measures the qualifier and the resulting bindings, without establishing that the two foreground submissions automatically queued those jobs.
