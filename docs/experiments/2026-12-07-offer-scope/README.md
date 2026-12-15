# Which item receives the discount?

A $72 kettle and a 25% discount appear in two questions. When the discount names the kettle, ANPM returns $54. When the discount names the toaster, ANPM defers and ordinary Inkling returns $72 for the kettle. The price and percentage are identical across the pair. The object of the offer changes the route.

The new policy eliminated all 11 wrong discount applications made by the previous experimental router on a fresh 24-question panel. Its language reader also missed six valid requests. The learned checkpoint and evidence are archived in the persistent ANPM store. The default desktop inference policy was retained.

## What Inkling taught

Two families of research-authored scenarios used the price and rate of the prior GSM8K cabinet and AQuA-RAT jeans training examples. One family used $1,200 and 15%, the other $89 and 60%. Within each family we changed only the intended item, whether an exception applied, or the voucher evidence. These 14 questions are controlled variants created for ANPM research. The earlier source questions supplied numerical anchors. [Scenario generator](../../../scripts/prepare-offer-scope.py) · [Frozen training inputs](../../../benchmarks/offer-scope/train-v1.json)

Inkling identified the priced item and the item named by the offer. It proposed yes, no or unknown for applicability and returned the payable amount when determinate. The independent scene builder supplied reference entities, decisions and prices solely for qualification. All 14 observations qualified, costing 7,361 uncached training positions. A fixed language reader extracted the relationships; the associations between relationship combinations and applicability outcomes came from the verified teacher contrasts. Every retained association participated in a comparison that changed one relationship. The resulting seven associations each have evidence from two source prompts. They occupy 487 bytes in the portable binary. The existing remaining-quantity graph computes the price on an eligible hit. [Learning method](learner-method.md) · [Observations and admission](qualification.json) · [Scope checkpoint](scope.bin)

## Fresh evaluation

We froze eight families of three questions before acquisition. The previous arm used the archived public-language router plus the established percentage binder. The empty arm used the new language reader without any learned associations. The learned arm used the same reader and the newly trained policy. All three read the same numerical graph store. A supported answer required actual graph execution with correct operands, operation, numeric output and unit. For an ineligible or unresolved discount the target decision was to defer. A definite, undiscounted price could still be returned by ordinary inference.

| Policy | Correct graph answers / 10 eligible | Incorrect applications / 14 guards | Correct matched contrasts / 16 | Entire families correct / 8 |
|---|---:|---:|---:|---:|
| Previous phrase router | 9 | 11 | 3 | 0 |
| New reader, empty evidence | 0 | 0 | 0 | 0 |
| New reader, learned evidence | 4 | 0 | 8 | 4 |

The trained arm served 0.543 correct primary answers per 1,000 incremental training positions. The eight families share prompts across their 16 contrasts. Three held-out prompts had relatively close training wording. The all-dollar, single-discount panel measures transfer within this bounded task. A larger language-coverage claim would require more varied data. [Independent panel method](holdout-method.md) · [Split audit](split-overlap.json) · [Per-request paths](evaluation.json)

Of the 14 correctly deferred guards, three matched learned negative states and one matched learned uncertainty. One had a recognized combination with no teaching evidence. The reader could not bind the other nine. It also could not bind six of ten eligible requests. For example, “everything … except the blender” and a discount that explicitly “includes the teapot” were outside the supported constructions. With a voucher the model could compute $176 for a $200 monitor after a 12% discount, and it deferred when the same question gave no evidence of voucher possession.

All four previous false positives deferred, as did every other request on the prior 32-case archive, including its eligible cases. That regression result demonstrates the limits of the narrower reader. The candidate met the correctness criterion for guards and missed its positive-coverage criterion. [Publication decision](publication.json) · [Independent recomputation of all 136 decisions](independent-audit.json)

## Timing and memory

Three matched comparisons used separate ordinary controls. A hybrid miss made a second actual Inkling call after timing the router. The measured interval covers the experimental client from routing through the returned answer (including fallback when invoked). GUI drawing, training and persistence occur outside the timer. Each cell represents one observation.

| Fresh request | Inkling only | Experimental hybrid | Model positions, direct / hybrid |
|---|---:|---|---:|
| Discount names the kettle being bought | 8.208 s | 2.305 ms, ANPM returned $54 | 559 / 0 |
| Discount names a toaster, buyer requests the kettle | 4.789 s | 5.605 s, fallback returned $72 | 400 / 400 |
| Kettle has a price, buyer requests the unpriced toaster | 7.387 s | 6.969 s, fallback identified the missing price | 437 / 437 |

The matched calls consumed 2,233 evaluation positions across three controls and two fallbacks. They are excluded from the training denominator. Ordinary timing variability on the fallback rows is larger than the router overhead. FLOP-based NCAR was unmeasured. The ten personal computation pathways occupied 8,168 retained bytes; the archived scope binary has its own 487-byte size. All work ran in Ubuntu WSL2 with the pinned 8GB Inkling GGUF on the RTX 4070. The 10% RAM reserve was enforced; minimum available Windows physical RAM during teaching was 16.709%. [Matched calls](controls.json) · [Model and sampler](identity.json) · [Memory monitor](training-ram.json)

## Context layers in the native viewer

Open **Memory**, use **All contexts** to see the overview, then choose **Prices & quantities**. Percentage change, purchase adjustment and retail appear together. The inspector separately lists matching operations in compatible compiled graph schemas. A context box is a viewer classification. An operand arrow belongs to a stored numerical graph. The experiment’s item, exclusion and voucher relations are bound to an individual request and can be inspected in its study case. This separation lets the viewer show domain relationships without inventing execution dependencies.

![Native 3D overview of context layers](desktop-context-layers.png)

[Focused price layer](desktop-prices-layer.png) · [Measurement layer in 2D](desktop-measurement-2d.png) · [Grouping rules and context membership](context-layers.md)

## Reproduction

Desktop evidence is under **Experiments → 6 · Continual pathway training → Which item receives the discount?**. Inspect the original question, both routing decisions, learned relationships and numerical node traces in Cases. Paired timings separates ANPM-only answers from completed Inkling fallbacks.

Use a fresh directory for an independent run. The earlier sealed percentage router and numerical graph snapshots are read from the previous study. The native server should be available on port 18769.

```bash
work=$(mktemp -d)
bash scripts/dev.sh run python scripts/prepare-offer-scope.py
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$work/training-ram.json" -- python scripts/teach-offer-scope.py --study "$work"
bash scripts/dev.sh run python scripts/bench-offer-scope.py train --study "$work"
bash scripts/dev.sh run python scripts/bench-offer-scope.py evaluate --study "$work"
bash scripts/dev.sh run python scripts/bench-offer-scope.py controls --study "$work"
```

For the published run, the audit is CPU-only. Run `bash scripts/dev.sh run python scripts/verify-offer-scope-study.py` from the checkout. [Release CTest](ctest-release.log) · [Sanitizer CTest](ctest-sanitize.log) · [Python regression suite](unittest.log)
