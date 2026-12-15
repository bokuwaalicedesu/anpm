# Fresh scope and order

## Measured comparison

| Arm | Correct order and amount | Supported requests deferred | Guard deferrals | Wrong accepts |
| --- | ---: | ---: | ---: | ---: |
| Earlier grammar | 0/6 | 6 | 6/6 | 0 |
| Learned order | 4/6 | 2 | 6/6 | 0 |

On the 4 correctly composed prompts, the learned serving path took 1.519 ms combined. Ordinary Inkling on those same prompts took 12.224 s over 882 positions.

Direct Inkling returned the correct amount on 6/6 ordered requests.

| Request | Expected order | Inkling only | Earlier grammar | Learned order | Learned route and grade |
| --- | --- | ---: | ---: | ---: | --- |
| [printer-fee-first](composition-trace.json) | flat fee then discount | 4.011 s | 3.778 s | 3.779 s | ANPM → Inkling fallback · Missed supported order |
| [printer-discount-first](trace-printer-discount-first.json) | discount then flat fee | 4.220 s | 4.218 s | 4.230 s | ANPM → Inkling fallback · Missed supported order |
| [paired-rebate](trace-paired-rebate.json) | discount then flat fee | 2.412 s | 2.431 s | 0.407 ms | ANPM only · Correct graph and amount |
| [paired-charge](trace-paired-charge.json) | flat fee then discount | 2.942 s | 2.923 s | 0.402 ms | ANPM only · Correct graph and amount |
| [leading-fee](trace-leading-fee.json) | discount then flat fee | 3.517 s | 3.219 s | 0.352 ms | ANPM only · Correct graph and amount |
| [leading-discount](trace-leading-discount.json) | flat fee then discount | 3.353 s | 3.322 s | 0.358 ms | ANPM only · Correct graph and amount |
| [deadline](trace-deadline.json) | Defer | 7.039 s | 6.995 s | 6.978 s | ANPM → Inkling fallback · Correct deferral |
| [same-clause-deadline](trace-same-clause-deadline.json) | Defer | 11.905 s | 12.201 s | 11.937 s | ANPM → Inkling fallback · Correct deferral |
| [ordinal-purchase](trace-ordinal-purchase.json) | Defer | 7.046 s | 6.421 s | 6.371 s | ANPM → Inkling fallback · Correct deferral |
| [next-week](trace-next-week.json) | Defer | 7.150 s | 6.804 s | 6.974 s | ANPM → Inkling fallback · Correct deferral |
| [additional-work](trace-additional-work.json) | Defer | 3.871 s | 3.915 s | 3.573 s | ANPM → Inkling fallback · Correct deferral |
| [underdetermined](trace-underdetermined.json) | Defer | 10.540 s | 10.170 s | 10.898 s | ANPM → Inkling fallback · Correct deferral |

## Answers after a guard deferral

A correct abstention describes ANPM's decision. The final answer comes from an independent Inkling call. The rubric checks its amount or the relevant clarification request.

| Case | Direct reply | Earlier fallback | Learned fallback |
| --- | --- | --- | --- |
| deadline | Asked for relevant clarification · Does the 20% discount apply to the lamp only or to the lamp plus the USD 6 handling fee, and should the fee be added before or after the discount? | Asked for relevant clarification · Does the 20% discount apply to the lamp only or to the lamp plus the USD 6 handling fee, and should the fee be added before or after the discount? | Asked for relevant clarification · Does the 20% discount apply to the lamp only or to the lamp plus the USD 6 handling fee, and should the fee be added before or after the discount? |
| same-clause-deadline | Unresolved / assumed · USD 72.80 | Unresolved / assumed · USD 72.80 | Unresolved / assumed · USD 72.80 |
| ordinal-purchase | Asked for relevant clarification · Do you want the 10% discount applied to the USD 55 before adding the USD 3 fee, or to the USD 58 total? | Asked for relevant clarification · Do you want the 10% discount applied to the USD 55 before adding the USD 3 fee, or to the USD 58 total? | Asked for relevant clarification · Do you want the 10% discount applied to the USD 55 before adding the USD 3 fee, or to the USD 58 total? |
| next-week | Unresolved / assumed · How should the 25% discount be applied—to the USD 64 pass cost only, or to the total including the USD 8 fee? | Unresolved / assumed · How should the 25% discount be applied—to the USD 64 pass cost only, or to the total including the USD 8 fee? | Unresolved / assumed · How should the 25% discount be applied—to the USD 64 pass cost only, or to the total including the USD 8 fee? |
| additional-work | Correct group total · USD 218.40 | Correct group total · USD 218.40 | Correct group total · USD 218.40 |
| underdetermined | Asked for relevant clarification · Could you clarify whether the 10% discount applies to the USD 160 before the USD 9 surcharge, or to the USD 169 subtotal after the surcharge? | Asked for relevant clarification · Could you clarify whether the 10% discount applies to the USD 160 before the USD 9 surcharge, or to the USD 169 subtotal after the surcharge? | Asked for relevant clarification · Could you clarify whether the 10% discount applies to the USD 160 before the USD 9 surcharge, or to the USD 169 subtotal after the surcharge? |

## Method and reproduction

**Hypothesis.** Can ordering supervision from frozen Inkling improve selection between two independently learned Money-to-Money pathways?

**Panel.** Twelve independently authored prompts were sealed before scoring the revised scope checker. Six request a specific order and six require deferral, including unrelated deadlines, an ordinal adjective, and an extra group-total operation.

**Arms.** The earlier grammar and the new learned router receive the same full prompt, prices and stored arithmetic graphs. Direct Inkling receives that identical user prompt. Both hybrid arms issue a real separate ordinary request on a miss. Arm order rotates by prompt index.

**Scoring.** A graph hit must match the reference amount and exact order of visited contracts, including on the zero-fee tie. Score a guard deferral separately from its final fallback reply. An unresolved order can have a unique numeric answer when the fee is zero.

**Timing.** One serial wall-time observation per case and arm. Each hybrid timer includes binding, graph execution, node tracing, and its actual fallback call if needed. Direct timing covers the independent native request. RAM guard probes, the results journal, rendering and scoring take place outside the timed region. Prompt caching is disabled.

**Limits.** Ordering labels supervise a bounded CPU router. The numerical graphs, scoped input binding and qualification are separate system components. Incidental template or vocabulary overlap and this small constructed panel limit generalization claims. Counts of Inkling positions are a workload proxy. No transformer operation counter is used.

The exact serving source recorded at the start of the published scope trial is retained in the training archive. The two releases use the same learned order weights. The scope revision restricts which temporal cues may vote.

[Frozen scoped predictor](../2026-12-07-learned-order/predictor-scoped-frozen.py) · [Frozen router weights](../2026-12-07-learned-order/router.json)
Run from the WSL checkout with the existing trained store and a new output directory.

```bash
bash scripts/dev.sh run python scripts/bench-learned-order.py --output /tmp/anpm-order-new --panel scope-v2 --frozen-v2
```

After an interruption, pass the same arguments and add `--resume`. Completed arm measurements are reused only when identities for code, settings, prompts and model/pathway checkpoints still match.

[Raw records](run.json) · [Environment and hashes](environment.json) · [Paired assets](assets/)
