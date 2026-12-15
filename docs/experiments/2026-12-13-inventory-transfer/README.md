# Why the apple transfer missed twice

In the two actual personal requests, Inkling answered “You have 5 apples now (2 + 3 = 5).” Both traces reported insufficient reference score or margin. Both background reviews correctly proposed `inventory_count` and withheld a serving rule because the observation lacked an independently admitted matching contract. The earlier story grammar could bind actions and two counts but could not bind the source phrase “from another person” and the trailing “now” together. The problem remained after merely recognizing the broad task. [Personal traces and worker decisions](original-history.json)

## First encounters and repeats

We froze the test panel and recorded the original binder hash before changing the parser. The isolated persistent store began empty. The real native Inkling observer used the desktop harness, a single 4,096-position slot and the local 8GB-32K quantization. The experimental store disabled offline router jobs to measure foreground count-graph acquisition separately. Each real query and both changed-input probes ran through the ordinary model and returned at EOS. Each visible answer contained a numerical count and an explicit equation. The independent grader checked both values, the operands, addition sign, unit, response boundary, positive model counters and distinct request IDs. For each action, ANPM tested the supplied two-operation family (addition and subtraction) against the teacher examples and stored the surviving operation in a three-node graph. [Frozen prompts](panel.json) · [Before binder hash and panel hash](freeze.sha256) · [Actual teacher receipts](train.json)

| Action and original operands | First request including learning | Primary Inkling wall | Two probes and qualification | ANPM repeat after reopen |
| --- | ---: | ---: | ---: | ---: |
| Get, 2 + 3 | 5,305.60 ms | 2,032.35 ms | 3,266.35 ms | 7.69 ms |
| Receive, 8 + 2 | 6,580.55 ms | 1,893.74 ms | 4,686.51 ms | 0.177 ms |

The first repeat includes process-lazy initialization. Both repeats returned the correct “apples now” answer using zero Inkling positions. Changed-input probes preserved the action, owner, source, unit and query wording, substituting 31 + 7 and 48 + 11 for each initial pair. Those four observations independently yielded 38 and 59 for both actions. Admission grew memory from zero to one graph to two. Each contract retains its action, allowing separate evidence for “receive.” A name used as source is a bound role and can change on a later request. [Held-out execution and graph snapshots](after.json)

## Held-out answers, transfer and controls

To control for stored knowledge, we ran separate processes on exactly the same two admitted checkpoints. One loaded the captured pre-change binder. The other loaded the new binder. The six fresh supported prompts had different counts and included a different named giver, first-person reinsertion, singular/plural forms, a singular result, and an alternate placement of “now.” The pre-change binder sent all six to the teacher boundary. The new binder served **6/6** locally; the fresh median was **0.138 ms**, range **0.131–0.143 ms**, one request per prompt. The grader verified the output string and unit agreement, the two input values and the ordered addition-input edge IDs, and zero native calls and positions. [Prior binder on trained store](prior-on-trained.json) · [Graded evidence](verified.json)

All twelve controls reached the original whole-question teacher boundary unchanged, with zero locally evaluated numerical nodes, zero new graph admissions and no local answer. The set covers self-transfer, outgoing gifts, someone else receiving, collecting on another person's behalf, a conditional, a debt, unknown parcel contents, boxes versus individual fruit, a different starting owner, mismatched incoming or requested units, and negation. The instrument deliberately stopped these native calls before any model computation, so the measured result concerns routing; the controls have no Inkling answer or latency measurement. [All case-level route traces](after.json)

The hash and native timings from the two original personal failures remain separate from these measurements. Their full request times were 50.67 and 1.74 seconds; their prompt and predicted-token engine timings were about 1.70 and 1.72 seconds. Those samples do not isolate the cause of the extra waiting time in the first personal call. This study covers the bounded English outside-source grammar and two tested action/unit contracts.

## Reproduction

Run from the WSL checkout. Choose a fresh output directory and keep the bundled original measurements intact.

```bash
study=docs/experiments/2026-12-13-inventory-transfer
run=$(mktemp -d)
PYTHONPATH=scripts bash scripts/dev.sh run python "$study/exercise.py" train --store "$run/store" --out "$run/train.json"
PYTHONPATH=scripts bash scripts/dev.sh run python "$study/exercise.py" prior-frozen --store "$run/store" --out "$run/prior-on-trained.json"
PYTHONPATH=scripts bash scripts/dev.sh run python "$study/exercise.py" frozen --store "$run/store" --out "$run/after.json"
python3 "$study/report.py"
```

The last command regrades the archived evidence and rebuilds the desktop manifest. The two packed checkpoint records are in `store`. The archived pre-change binder is included to reproduce the ablation. The measured comparison is in **Experiments → Can ANPM learn apples received from another person?** [Experiment manifest](desktop-study.json)

## Personal store and native desktop

We recovered the original screenshot’s completed Inkling response from the desktop history, then qualified it on two changed-count questions. The proof records the original teacher request ID and both new IDs. The native **Run prompt** button subsequently returned “5 apples now.” in 10.42 ms for the exact input and “13 apples now.” in 0.49 ms for a different sender and 9 + 4 apples. Each request used zero Inkling positions. [Recovered numerical graph](personal-recovery.json) · [Desktop verification](desktop.json)

All 447 project Python tests passed across the per-module harness, including the transfer regressions. [Project verification](project-tests.log)
