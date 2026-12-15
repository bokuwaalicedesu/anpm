# Independent choice and position tests

Each request enters the desktop’s ordinary grounded inference path with an empty conversation. The scorer opens a disposable copy of the named persistent store in a fresh process, disables Inkling, automatic teaching and sleep, and runs in a separate loopback-only network namespace. It records the route, output, stages, elapsed wall time and attempted network connections. The first request in each arm includes lazy startup. Deferral time ends at the decision that Inkling is needed.

The six original eligible questions are available to the learning worker. Six number changes retain the coached wording, including agreement, cardinality of any listed alternatives and the numerical implications of “both.” Eight previously used controls test shifts in the mathematics. Eight independently written questions use new wording, changes in information order and unfamiliar contexts. Eight matched controls alter a requirement such as repetition, occupancy, order or the requested output. Four more independently written questions and four controls were reserved for final confirmation. No independent question or control supplies a teaching example. The [main freeze](freeze.json) and [reserve freeze](reserve/freeze.json) identify exact questions and creation times.

The oracle enumerates Cartesian products. A local success requires the independently correct count in the returned answer, the expected choice and position values at their respective executed graph inputs, and zero model positions. The eight original controls and every independent control must defer. Archive source-path timings and post-teaching offline timings separately. Cases presented to the teacher cannot establish fresh language transfer.

Run the following commands from the WSL checkout using an unused output path. Add `--reserve` to score the second freeze in a separate process.

```bash
D=docs/experiments/2026-12-13-choice-role-teaching/evaluation
snap="$HOME/.cache/anpm/study/2026-12-13-choice-role-teaching/before"
PARENT_NET="$(readlink /proc/self/ns/net)" bash scripts/dev.sh run unshare -Urn -- python "$D/evaluate.py" "$snap" /tmp/choice-roles-before.json
```

A separate six-prompt presentation test applies a documented transformation to the changed-number questions. It moves the complete question to the opposite end, uppercases the text and inserts extra spacing between sentences. The order and content of assertions remain fixed. This test uses knowledge of the implemented normalization. Its score is reported separately from the independently written questions. [Transformation and frozen inputs](presentation/freeze.py) · [Presentation baseline](presentation/before.json)

## First qualified release

The 67-record checkpoint earned 6/6 on coached questions, 8/8 deferrals on original controls, 5/6 on changed quantities and 5/6 on the question-position diagnostic. Eight independent positives all deferred and all eight independent boundary cases also deferred. No wrong local answer or teacher socket was observed. The tag-printer number change selected the same stored wording contract. Its numerical substitution fell outside the guard's supported evidence. This checkpoint was assessed before the separate final reserve was opened. [Primary traces](after-frames.json) · [Question-position diagnostic](presentation/after-frames.json)

## Final 71-record release

| Evaluation group | Original | Updated code, original memory | Qualified memory |
| --- | ---: | ---: | ---: |
| Six requests used for coaching | 0/6 | 0/6 | 6/6 |
| Original boundary controls deferred | 8/8 | 8/8 | 8/8 |
| Changed numbers in coached wording | 0/6 | 0/6 | 6/6 |
| Independently written questions | 0/8 | 0/8 | 0/8 |
| Independent controls deferred | 8/8 | 8/8 | 8/8 |
| Final sealed wording | 0/4 | 0/4 | 0/4 |
| Final sealed controls deferred | 4/4 | 4/4 | 4/4 |
| Question moved, case/spacing and numbers changed | 0/6 | 0/6 | 6/6 |

The 50 final requests made zero teacher socket connections. Eighteen executed the graph and returned the correct count with the expected choice and position values at the actual input nodes. All 20 controls and all 12 independently worded eligible questions deferred. In the matched six source requests Inkling's initial fallbacks took 5.366–8.041 s and 1,922 foreground positions in total. The trained local routes used zero Inkling positions. The first local case in a new process took 22.755 ms. The next five took 0.275–0.360 ms. These are single observations. Across all 18 local answers the median was 0.334 ms. The separately recorded background reviews ran after the native foreground answers. [Per-request grades and timings](scores.json) · [Native before/after comparison](native/connected-pairs.png) · [Bound operands in the desktop inference inspector](native/inference-role-bindings.png)

The advisory predictor fitted ten unique durable role records using their Inkling-labelled source spans. On the 12 independent eligible prompts it predicted both operands correctly eight times, gave one wrong pair and abstained three times. The wrong prediction counted only two alternatives in a three-item list. It proposed an operand assignment on eight of the 12 independent controls. On one puzzle-lock pair it supplied the same numbers when colors could repeat and when they could not. The count graph would require different mathematics in those two cases. All scope/permission decisions in the actual route were graded separately. [Training receipt IDs, pair predictions and held-out cases](shadow-after.json) · [Frozen feature policy](../role-cues/protocol.md)

Open the WSLg desktop on architecture 30 with `bash scripts/dev.sh run python scripts/path_desktop.py --study choice-role-teaching`. The native inspector links the verified wording record to the numerical counting graph and displays the source of each bound operand. Separate experiments show matched fallback timings and the two clauses Inkling qualified independently. [Summary](../desktop-study.json) · [Matched connected requests](../connected/desktop-study.json) · [Clause recombination](../clause-composition/desktop-study.json)

After the final serving safeguards were applied, all 50 outcomes, returned answers and operand grades matched the first scored 71-record release. The nine clause-family outcomes also matched, including both new two-clause combinations and every negative control. All three original-memory control runs still deferred. In the final matched six the first local call took 17.040 ms and the other five took 0.217–0.327 ms. The display uses the final timing run. Across the 18 successful local requests its median was 0.262 ms. [Exact per-arm comparison](post-veto-regression.json) · [Final ordinary route traces](after-veto.json) · [Final recombination traces](../clause-composition/worker-offline-post-veto.json)
