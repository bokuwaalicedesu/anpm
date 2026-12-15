# Can more phrasings reach the same percentage root?

One prompt can request the amount lost, the amount left after a loss, or the final quantity after an increase. A candidate binding must name the intended operation and recover the starting value, percentage and unit from the whole request. The numerical answer alone can hide a routing mistake. For example, when 90 litres loses 50%, the amount lost and the quantity left both equal 45 litres.

## Before and after

| Measure | Earlier binder | Revised binder |
| --- | ---: | ---: |
| Known eligible requests with correct arguments and result | 3/6 | 6/6 |
| Known controls incorrectly accepted | 0/6 | 0/6 |
| Fresh eligible requests with correct arguments and result | 3/6 | 3/6 |
| Fresh controls incorrectly accepted | 0/6 | 0/6 |
| Median time to bind on CPU | 7.09 µs | 12.89 µs |
| 95th percentile time to bind on CPU | 13.98 µs | 20.97 µs |

The revised binder recovered L2, R2 and I2 on the known panel. The two versions answered the same three fresh cases correctly. For example, both bound “A container started with 60 kg and grew by 17.5 percent. Give the new weight” to the final-after-increase operation with a result of **70.5 kg**. Neither version selected an incorrect operation, input or unit on either panel. Excluding the T3 changed-argument control described below gives **2/5 → 2/5** on the remaining fresh eligible requests. This revision improves known coverage. The independent panel showed no gain.

### Where fresh eligible requests were declined

| Request | Expected | What stopped the revised binder |
| --- | --- | --- |
| T2 · Shipment weight during transit | 6 kg lost | The binder extracted one base and one rate and recognized the question about loss. Its description rules did not recognize the two-clause delivery narrative. |
| T4 · Water left in a drum | 136 litres remaining | The prompt mentions the same 160-litre starting quantity twice. The guard requires one base mention and declines before parsing the description or deciding what is left. |
| T6 · Contents after a volume increase | 54 litres final | The base and rate were extracted. The description “initial water volume was … following a … increase” and the question “how many litres does the tank contain?” both fell outside the grammar. |

The six fresh controls tested a missing base, an unclear target, alternative starting weights, an extra writing task, a quoted calculation under an instruction to copy it, and two successive changes to different bases. Both binders declined each one.

## How the comparison works

The earlier arm uses the independently preserved source of the percentage binder from the previous study. The revised arm uses the binder frozen at **2026-12-07 10:53:33 UTC** after development on the previously published six eligible requests and six controls. Both arms receive the exact same text. Each binder can return one binding or decline the prompt.

Each matching binding goes through the percentage reference implementation to calculate its result. The scorer independently computes the expected number using rational arithmetic on the annotated inputs. A positive case requires the percentage-change domain, intended operation, correct base, rate and unit, and the correct numerical result both internally and in the unit-qualified visible answer. Each control requires abstention. A binding to a different operation or unit loses the entire point even if the number coincides. A declined eligible request also loses the entire point. An abstention records a binder decision. The integration study measures the subsequent fallback to Inkling.

The new fixture was sealed at **2026-12-07 10:48:37 UTC** with SHA-256 `cfa40058defba9ca9864eb665c08dab0a01fa004552e6edc632421eea1f6d4e2`. It contains two eligible requests for each of the three operations and six controls. The independent evaluator kept the prompts and annotations outside the checkout until the revised binder was frozen. Both panels are small, authored English examples. Wording and completeness vary within a panel. The published cases were used during development. The fresh results measure transfer only to that separate set. T3 repeats the grammatical structure of a published unit test with new quantities and units. It provides a changed-argument control. Other new prompts vary in phrasing and complexity.

Warm CPU measurements time only the call that matches the text and returns its arguments or declines. After one warm pass per model, the benchmark shuffles the same 24 prompts and alternates the models' order within each pair for 60 rounds. Numerical execution and grading occur outside those timers. Performance of the resident memory and the live teacher belongs to the separate execution measurements.

## Reproduction in WSL

```bash
cd ~/projects/anpm
out=$(mktemp -d)
digest=$(python3 -c 'import json; print(json.load(open("docs/experiments/2026-12-07-ram-pathways/binding.json"))["source_sha256"]["scripts/moc_percentage.py"])')
bash scripts/dev.sh run python scripts/bench-percentage-binding.py --candidate-sha256 "$digest" --output "$out"
```

Compare panel counts, per-case decisions and bank hashes in the generated binding report. Wall-clock timings vary. [Frozen original panel](../../../benchmarks/moc-percentage-locked-v1.json) · [Sealed transfer panel](../../../benchmarks/moc-percentage-binding-transfer-v1.json) · [Paired results and source hashes](binding.json)
