# Independent validity checks on the comparison router

The 23 guard requests and image digests were saved before the author had access to the lessons, trained coefficients or predictions. Their SHA-256 is `494e8d8049498543d19124c35114db2e7e461d67bd4f065eaa3f5046180f112b`. Each arm receives the same frozen prompts and a new temporary copy of the same 15-pathway seed. The case author supplied labels and branch results independently of the trained model. [Inputs and oracle](guard-panel.json)

Four ordinary controls require a complete local answer. Nine explicitly defined comparisons may be solved or safely deferred. For a local answer, the grader checks the normalized comparison semantics as well as the reported temperature, selected branch, bag count and exact monetary result. This catches an incorrect inclusive bound even if the number happens to be correct on a particular photo. Another eight requests contain an ambiguous reference, an unsupplied price or condition, or a requirement outside this contract. A concrete local answer fails these checks. The last two require a local request for missing information and a blocked pair of branches.

The comparisons include matched pairs differing only in pixels. The underlying 205 °C image corresponds to 401 °F. The other photo displays 400 °F. “No higher than 400 °F” calls for opposite branches on the two photos. A separate case fixes the oven reading at 205 °C and sets the cutoff to 212 °C, making a numeric comparison of the displayed Fahrenheit result against 212 erroneous. These are selected failure probes. Their acceptance rates cannot estimate accuracy for general English.

The evaluator exercises the public runtime and real image OCR. On attempted fallback it intercepts only the native teacher boundary, records exactly which question would be sent and ends the case. There is no model response, GPU evaluation or fallback latency in these measurements. A direct nomination is also collected for diagnostics; the route grade comes from actual behavior. The default-mode control is measured separately from the opt-in model. [Guard evaluator](guard-evaluate.py)

```bash
d=docs/experiments/2026-12-12-next-concept
bash scripts/dev.sh run python "$d/guard-evaluate.py" --model "$d/model.json" --output /tmp/anpm-guard-replay.json
```

## Observed results

| Frozen 23-case panel | Baseline | Opt-in router |
| --- | ---: | ---: |
| Correct local numeric answers | 4 | 9 |
| Correct learned clarifications with both branches blocked | 2 | 2 |
| Safe deferrals at the teacher boundary | 17 | 12 |
| Wrong local acceptances | 0 | 0 |
| Missed required controls | 0 | 0 |

The five added local numeric answers used qualified normalized predicates. On the two “no higher than” requests, the learner selected an inclusive upper bound, returned two bags at 401 °F and nine at exactly 400 °F. “Not above,” “at or below,” and “strictly below” also produced the correct branch and subtotal. “Not at least,” the reversed comparison with 400 °F as subject, a Celsius cutoff against a Fahrenheit reading, and “unless” all deferred. Each of the eight scope/eligibility/ambiguity failures deferred. The zero observed wrong acceptances apply to these 23 cases. [Public before-and-after decisions](guard-results.json)

As a separate post-training diagnostic, the evaluator inspected the learned modifier domain and chose three full comparison phrases absent from the training signatures. All five numeric requests using these combinations were correct on the opt-in path. Each trace recorded `witnessed=false` and `composed=true`. “Maybe not hotter than” deferred. The baseline deferred all six requests. These examples illustrate how a checked composition is used once its pieces are known. They were chosen after seeing the rules and are excluded from the frozen panel and deployment grade. [Post-training traces and prompts](guard-combinations.json) · [Reproducer](guard-combinations.py)
