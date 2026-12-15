# Learning one missing clause or a justified clarification

In the earlier two-tank experiment the store held the *remaining-after-loss* program. Its graph used `base × (1 − rate / 100)`. It lacked an admitted *new-total-after-increase* program. The arithmetic engine already supported both addition and subtraction. The old scheduler required every clause to have a compatible program and gave both questions to Inkling when one was missing. This study changes that decision and tests three separate ways of learning from an unsuccessful attempt to answer. [Earlier live trace](../2026-12-12-fallback-audit/mixed-live.json) · [Current runtime](../../../scripts/moc_numeric_desktop.py)

## One known operation and one missing operation

The numeric store began with exactly one previously qualified graph. The pair asked for the remaining volume after losing 10% of 200 litres, followed by the new volume after gaining 10% on 200 litres. The model control used the identical combined user prompt. Each benchmark included the complete public Python call. Only the second bypass was scored, the model was resident, and cross-request prompt caching was disabled. The figures below are individual observations on the RTX 4070.

| Route | User-visible answer | Inkling work, prompt + decode | Wall time |
|---|---|---:|---:|
| Inkling only, second bypass | 180 litres; 220 litres | 183 + 700 | 13,597.89 ms |
| Mixed first encounter | 180 litres from ANPM; 220 litres from Inkling | 163 + 330 | 7,180.81 ms |
| Identical pair after interpreter restart | 180 litres; 220 litres from ANPM | 0 + 0 | 6.03 ms |
| Reverse order and change both inputs | 100 litres; 72 litres from ANPM | 0 + 0 | 0.61 ms |

The first graph executed locally. The **only user text sent to Inkling** was “A tank held 200 litres and increased by 10 percent. What is the new volume?” The single-clause teacher returned its two-line answer. The existing compiler proved the equation and the store grew from one graph to two during that request. The parent kept each clause’s author, input, answer, call ID if applicable, and admission decision. The assembled answer followed the user's order. The mixed run evaluated 390 fewer model positions than the bypass (44.2% of 883). This counts evaluated positions. It does not directly measure FLOPs or establish a general speedup. [Control calls](control.json) · [Request traces and individual checks](results.json) · [Native mixed request view](desktop-mixed.png)

The current split supports two to four explicitly separated, independently worded percentage questions, with at least one qualified graph available at preflight. A request that refers to “the earlier result” keeps both clauses together for Inkling. A fully unfamiliar compound also uses the original full-request fallback. The new route uses existing teacher validation for each unfamiliar clause and preserves completed local results in its trace if another clause fails. [Boundaries and regression tests](../../../tests/test_numeric_desktop.py)

## Learning what is missing

Each clarification has its own versioned contract. Its two-node program checks an observed condition and selects a response action with current request bindings. The packed program uses five bytes: a two-byte graph header, two opcodes and one operand reference. The text of the model reply is outside the executable graph. Digests, index ownership, validation receipts and checkpoint records have separate costs. [Guards, admission and rendering](../../../scripts/moc_clarification.py) · [Binary graph codec](../../../scripts/moc_graph_codec.py)

| Independently checked situation | Teaching signal | What changes the next decision |
|---|---|---|
| A percentage change is specified but its base and desired quantity are missing in a supported phrasing | Completed Inkling response selects the matching clarification from a small supplied menu. Inkling may answer normally or give a different response. | ANPM asks for the starting value and target quantity, and asks about direction when a new total is requested. A complete supported calculation can use a positive graph. |
| The user asks for a supported oven temperature, and no picture is attached | A bounded parser validates the ordinary teacher’s visible response identifying an absent picture or explicitly requesting one. No menu is sent in this case. | The negative graph runs only while the request actually lacks an attachment. |
| An oven photo is present and fresh OCR cannot supply the labelled setting | The independently checked oven label, OCR geometry and absence of a usable numerical reading must agree with Inkling’s selected clarification. | ANPM rechecks the new pixels and OCR, then requests a clearer image or a typed reading. A readable supported display takes the positive conversion path. |

Six local requests exercised exact repeats and changed inputs across all three lessons, after restart. All six used zero Inkling positions and requested the same kind of information as the independently recorded ordinary teacher. Wording differed, and the percentage clarification omitted the model’s optional algebraic explanation. The narrow guards and clarification actions are supplied by the implementation. This experiment tests selecting, admitting and reusing those actions; it is not evidence of unrestricted induction of new response policies. [Ordinary teacher outputs without suggested actions](ordinary.json) · [Local clarification case](desktop-clarification.png)

Supplying the full percentage calculation produced **100 litres** locally. Supplying a readable 205 °C photo produced **401 °F** locally. A separate question asking for half of 12 percent correctly went to Inkling and returned **6%** without asking for a starting amount. OCR still costs time: a local clarification from an unreadable photo took **164 ms** on repeat, versus **0.25 ms** for a missing-photo repeat. On the changed C1 photo a person can read 135 °C (275 °F). ANPM and the ordinary text-only Inkling control both received an inconclusive OCR observation. The clarification check passed for the available evidence; the numerical image task remained unsolved. [Independent pixel labels](../../../benchmarks/context-roots/oven-holdout-v1.json)

## What failed on the first implementation

The pilot passed 12 of 16 route and answer checks. With no picture, the teacher repeatedly selected “provide a clearer image” from a menu. The verifier withheld that lesson. We switched that condition to the ordinary teacher answer and a bounded absence check, keeping the other two action-selection policies separate. The pilot also exposed an OCR mismatch across interpreters while its guard was being edited. The final guard covers repeated short noise glyphs and rejects numeric fragments, competing fields and recognized display modes. The final study checks the runtime source digests before and after measurement. All 16 final cases passed their declared checks. These are repeated development-panel cases, so they measure the stated behaviors and regressions, not a held-out estimate of population accuracy. [Pilot](pilot.json) · [Fixed prompts and inputs](panel.json) · [Final observations](results.json)

## Storage and reproduction methodology

The controlled study used two temporary durable stores, one seeded with a single numerical graph and the other with three previously qualified oven/temperature graphs and their links. There were no negative records at the start. Acquisition and repeat verification used separate Python processes reading the same files. Model work and SSD checkpointing inside the synchronous requests are included. Waiting for asynchronous dendrite discovery between trials, GUI painting and pre/post measurement inspection are excluded. The verifier monitors the 10% available-memory floor; minimum observed availability was 46.378% on the Windows host and 82.502% in Linux. [RAM monitor](ram.json)

After measurement, the three clarifications were taught through the ordinary desktop inference entry point using the persistent WSL ANPM and its existing sync policy. Its resident index grew from **4,195 to 4,915 bytes** across **12 to 15** records. The checkpoint payload grew from 5,968 to 7,324 bytes. All twelve previous record IDs remained present. Reopening the store returned all three learned clarifications with no Inkling positions. [Persistent-store receipts and recovery](persistent.json) · [Memory reserve during deployment](personal-ram.json)

## Reproduce

Run from the Ubuntu-20.04 WSL checkout. The commands below produce fresh teacher references and results in an isolated directory. The same `study.py` can run with the archived references by omitting `--references`. The desktop displays the archived results at **Pipeline → Subtask study**.

```bash
bash scripts/launch-path-desktop.sh --server-only
study=docs/experiments/2026-12-12-subtask-learning
run=$(mktemp -d)
bash scripts/dev.sh run python "$study/control.py" --output "$run/control.json"
bash scripts/dev.sh run python "$study/ordinary.py" --output "$run/ordinary.json"
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$run/ram.json" -- python "$study/study.py" --references "$run" --output "$run/results.json"
```

[Source for the control](control.py) · [Source for the ordinary teacher comparison](ordinary.py) · [Study driver and checks](study.py) · [Desktop timings](desktop.png)
