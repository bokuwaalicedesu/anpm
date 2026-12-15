# Final offline check across all 64 public sources and their paired variants

This check measures what the growing ANPM could actually serve after the separate interventions. It does not replace the original disconnected tests or the first score on unfamiliar wording. Each public source and its paired question retained the wording from its original streaming window. We tested all 128 on a disposable copy of the same final personal store.

| Group | Local immediately after each streaming window | Local after the targeted interventions | Still needed a teacher |
|---|---:|---:|---:|
| 64 originals | 0 | 4 | 60 |
| 64 changed questions | 0 | 4 | 60 |

All eight local responses had the correct values and input bindings. The other 120 requests deferred. There were zero teacher positions, network attempts or erroneous local answers. Deferrals do not count as correctly answered questions.

## Before and after coaching

| Source and learned calculation | Public original | Paired wording, first source-only intervention | Paired wording in final check |
|---|---|---|---|
| 131, largest multiple under a strict bound | 49 | 54 | 54 |
| 138, time outside two disjoint intervals | 35 minutes | Deferred | 23 minutes |
| 145, units digit of a power | 1 | Deferred | 3 |
| 187, combined price from one price and a multiplier | $2,000.00 | Deferred | $925.00 |

The first source-only interventions transferred to **one** of those four changed questions. F138, F145 and F187 entered separate coaching rounds after their first scores. Their success in the final table is therefore repeat performance. There was no subsequent blind improvement demonstrated for the other 60 source families.

## Timing and checkpoint

The fixed sequence placed each original immediately before its corresponding changed wording. All requests ran in new conversations in the same offline process. Median local response times were 5.922 ms for the four originals and 2.323 ms for the four variants. Median deferral times were 9.778 ms and 9.879 ms respectively. There is only one measurement per prompt. Initialization, route selection and this order can affect the results. These are descriptive times without a paired Inkling latency comparison.

Reopening the final checkpoint gave 132 resident records, **374,365 retained bytes** including the index and **420,549 checkpoint bytes**. This working set is for the entire growing store, including unrelated interventions and older versions. Raw evidence and link files are separate. It should not be attributed entirely to these four procedures.

The [input freeze](panel.freeze.json) identifies source panels, reference manifests and report hashes. The [checkpoint snapshot](snapshot.json) records code, durable records and typed-link hashes, resident memory and the empty teaching queue. The audit validated the original and copied records, disabled the teacher, ran in a loopback-only network namespace and checked that no tracked record or module changed across the measurement.

[Full disconnected trace](offline.json) · [Per-case results and input roles](summary.json) · [Initial source-only integer checks](../independent/integers-targets.after.json) · [Initial source-only duration checks](../independent/interval-targets.after.json) · [Initial source-only price checks](../independent/relative-targets.after.json)

To verify the archived results offline in WSL, run the following from the checkout.

```sh
D=docs/experiments/2026-12-14-phase3-resumed/final
PYTHONPATH="$PWD/scripts" bash scripts/dev.sh run python "$D/audit.py" verify
```
