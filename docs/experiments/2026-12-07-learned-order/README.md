# Fee and discount order on independent phrasings

## Measured comparison

| Arm | Correct order and amount | Supported requests deferred | Guard deferrals | Wrong accepts |
| --- | ---: | ---: | ---: | ---: |
| Earlier grammar | 1/9 | 8 | 5/5 | 0 |
| Learned order | 7/9 | 2 | 5/5 | 0 |

On the 7 correctly composed prompts, the learned serving path took 2.622 ms combined. Ordinary Inkling on those same prompts took 21.971 s over 1611 positions.

Direct Inkling returned the correct amount on 9/9 ordered requests.

| Request | Expected order | Inkling only | Earlier grammar | Learned order | Learned route and grade |
| --- | --- | ---: | ---: | ---: | --- |
| [fee-before](composition-trace.json) | flat fee then discount | 3.357 s | 2.960 s | 0.448 ms | ANPM only · Correct graph and amount |
| [fee-after](trace-fee-after.json) | discount then flat fee | 3.084 s | 3.098 s | 0.357 ms | ANPM only · Correct graph and amount |
| [discount-before](trace-discount-before.json) | discount then flat fee | 2.460 s | 2.425 s | 0.346 ms | ANPM only · Correct graph and amount |
| [discount-after](trace-discount-after.json) | flat fee then discount | 3.122 s | 3.108 s | 0.336 ms | ANPM only · Correct graph and amount |
| [fee-sequence](trace-fee-sequence.json) | flat fee then discount | 2.954 s | 2.968 s | 0.384 ms | ANPM only · Correct graph and amount |
| [discount-sequence](trace-discount-sequence.json) | discount then flat fee | 3.950 s | 3.984 s | 0.377 ms | ANPM only · Correct graph and amount |
| [embedded-fee](trace-embedded-fee.json) | flat fee then discount | 3.221 s | 3.224 s | 3.289 s | ANPM → Inkling fallback · Missed supported order |
| [embedded-discount](trace-embedded-discount.json) | discount then flat fee | 2.394 s | 2.440 s | 2.397 s | ANPM → Inkling fallback · Missed supported order |
| [tied-but-ordered](trace-tied-but-ordered.json) | discount then flat fee | 3.043 s | 0.249 ms | 0.373 ms | ANPM only · Correct graph and amount |
| [no-order](trace-no-order.json) | Defer | 1.979 s | 1.979 s | 1.961 s | ANPM → Inkling fallback · Correct deferral |
| [no-order-tie](trace-no-order-tie.json) | Defer | 2.653 s | 2.682 s | 2.672 s | ANPM → Inkling fallback · Correct deferral |
| [conflicting](trace-conflicting.json) | Defer | 9.548 s | 9.573 s | 9.586 s | ANPM → Inkling fallback · Correct deferral |
| [negated-scope](trace-negated-scope.json) | Defer | 2.440 s | 2.463 s | 2.401 s | ANPM → Inkling fallback · Correct deferral |
| [missing-rate](trace-missing-rate.json) | Defer | 4.918 s | 4.816 s | 5.080 s | ANPM → Inkling fallback · Correct deferral |

## Answers after a guard deferral

A correct abstention describes ANPM's decision. The final answer comes from an independent Inkling call. The rubric checks its amount or the relevant clarification request.

| Case | Direct reply | Earlier fallback | Learned fallback |
| --- | --- | --- | --- |
| no-order | Unresolved / assumed · USD 73.20 | Unresolved / assumed · USD 73.20 | Unresolved / assumed · USD 73.20 |
| no-order-tie | Correct amount, order indeterminate · USD 33.00 | Correct amount, order indeterminate · USD 33.00 | Correct amount, order indeterminate · USD 33.00 |
| conflicting | Asked for relevant clarification · Please clarify the intended order: should the 25% discount be applied before the USD 12 fee, or after it? | Asked for relevant clarification · Please clarify the intended order: should the 25% discount be applied before the USD 12 fee, or after it? | Asked for relevant clarification · Please clarify the intended order: should the 25% discount be applied before the USD 12 fee, or after it? |
| negated-scope | Correct fee-only amount · USD 90.00 | Correct fee-only amount · USD 90.00 | Correct fee-only amount · USD 90.00 |
| missing-rate | Asked for relevant clarification · What is the discount (percentage or amount) to apply after adding the USD 6 handling fee? | Asked for relevant clarification · What is the discount (percentage or amount) to apply after adding the USD 6 handling fee? | Asked for relevant clarification · What is the discount (percentage or amount) to apply after adding the USD 6 handling fee? |

## What did the learned directions contribute?

These CPU controls keep the same argument binder and arithmetic pathways. They independently replay the frozen predictor over every input.

| Control | Correct order | Missed supported | Correct guard | Wrong accept |
| --- | ---: | ---: | ---: | ---: |
| Recorded order votes | 7 | 2 | 5 | 0 |
| Remove learned votes | 0 | 9 | 5 | 0 |
| Invert every learned direction | 0 | 2 | 5 | 7 |
| Always execute in mention order | 5 | 0 | 3 | 6 |

Compared with training, 0 evaluation prompts were exact normalized text duplicates. 0 shared an identical normalized word sequence after masking numbers. Shared cue words and syntax remain possible.

The two supported requests with implicit mathematical scope, ‘the sum of’ and ‘on top of’, were deferred. The fee-before and fee-after minimal pair changed the direction of the same two stored graphs. The unordered nonzero-fee case deferred correctly, but the actual fallback returned a specific amount without resolving the order.

[Per-case ablations and training-overlap audit](same-binder-ablation.json)

## Additional scope stress test

A separate development audit found 2/4 incorrect accepts among its out-of-scope or ambiguous requests with this first router. An ordering word in a deadline can appear before an unrelated pair of adjustments. The independent 14-case study and the targeted stress suite have different distributions and are reported separately.

[First router stress results](scope-before.json) · [Revised scope guard on the same development examples](scope-after.json)

## Method and reproduction

**Hypothesis.** Can ordering supervision from frozen Inkling improve selection between two independently learned Money-to-Money pathways?

**Panel.** The predetermined panel has nine ordered requests including a numeric tie, and five requests requiring the paired executor to abstain. Several prompts reverse order while preserving the same numbers. The evaluator authored the cases independently before seeing training data, router or outputs. Interactive runs display their own prompt without an oracle.

**Arms.** The earlier grammar and the new learned router receive the same full prompt, prices and stored arithmetic graphs. Direct Inkling receives that identical user prompt. Both hybrid arms issue a real separate ordinary request on a miss. Arm order rotates by prompt index.

**Scoring.** A graph hit must match the reference amount and exact order of visited contracts, including on the zero-fee tie. Score a guard deferral separately from its final fallback reply. An unresolved order can have a unique numeric answer when the fee is zero.

**Timing.** One serial wall-time observation per case and arm. Each hybrid timer includes binding, graph execution, node tracing, and its actual fallback call if needed. Direct timing covers the independent native request. RAM guard probes, the results journal, rendering and scoring take place outside the timed region. Prompt caching is disabled.

**Limits.** Ordering labels supervise a bounded CPU router. The numerical graphs, scoped input binding and qualification are separate system components. Incidental template or vocabulary overlap and this small constructed panel limit generalization claims. Counts of Inkling positions are a workload proxy. No transformer operation counter is used.

Run from the WSL checkout with the existing trained store and a new output directory.

```bash
bash scripts/dev.sh run python scripts/bench-learned-order.py --output /tmp/anpm-order-new --panel phrases-v1 --frozen-v1
```

After an interruption, pass the same arguments and add `--resume`. Completed arm measurements are reused only when identities for code, settings, prompts and model/pathway checkpoints still match.

[Raw records](run.json) · [Environment and hashes](environment.json) · [Paired assets](assets/)
