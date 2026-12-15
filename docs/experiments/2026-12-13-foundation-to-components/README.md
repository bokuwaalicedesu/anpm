# Can an ordinary definition start a useful course?

Six ordinary introductory questions triggered six verified specialist lessons in a fresh ANPM. After closing and reopening the store, ANPM handled three new requests with Inkling disabled. Removing one applied component at a time caused six of six predictable deferrals while the original definitions remained available.

## What the user and the worker did

The only user messages during training were “What is basic arithmetic?”, “What is economics?”, “What is Python programming?”, “What is human anatomy?”, “What is chemistry?” and “What is nutrition?”. Each definition required its own teacher answer, a source-supported result, and a missing-evidence control. The learner signed the relationship to that specific definition and teacher. Only then could the background worker enroll the subject.

The course catalog names six supported subjects and the specialist lesson appropriate to each. For example, economics enrolls an additive tax on a tax-exclusive price with stated integer-cent rounding. The Python lesson uses an unrelated geometry interface. A project specification never enters the curriculum. Each downstream artifact must pass its own verifier before ANPM can use it. The definition, specialist lesson and final composition have separate receipts.

| Ordinary subject | Applied lessons Inkling verified | Verified targets | Teacher positions during specialist teaching | Specialist wall time |
| --- | --- | ---: | ---: | ---: |
| Basic arithmetic | Extend a unit value by a count | 1 | 153 | 3.96 s |
| Economics | Apply a fictional levy with half-up cent rounding | 1 | 585 | 7.92 s |
| Python programming | Read, validate, calculate and print named integer results | 1 | 314 | 4.38 s |
| Human anatomy | Two sourced anatomical relationships | 2 | 1,728 | 24.61 s |
| Chemistry | Two sourced substance relationships | 2 | 1,926 | 40.20 s |
| Nutrition | Seven sourced food–nutrient relationships | 7 | 1,633 | 19.32 s |

Six primers consumed 3,319 teacher positions including their corroboration and negative controls. Specialist lessons consumed another 6,339 positions across 24 observed calls. Individual durations include scheduling on the shared inference service. The sum of worker durations and the sum of user-facing durations overlap in clock time.

## Fresh teacher-blocked requests

| Frozen question | Observed result | End-to-end ANPM request |
| --- | --- | ---: |
| Write a linen-receipt CLI with a fictional 8.75% add-on tax, total then tax | Emitted program executed with 80 cents × 5 and printed `total=435`, then `tax=35` | 15.442 ms |
| How does the dietary calcium from cheese support the structure of bones? | cheese → calcium → hydroxyapatite → bones | 1.110 ms |
| Explain the digestion and absorption of starch from pasta. | pasta → starch → simple sugars → small intestine | 0.909 ms |

The three responses used zero teacher positions. Latencies are individual observations. The app time covers source generation. The independent Python execution ran afterward. A voucher exemption with multiple rates and a question asking whether yogurt guarantees strong bones each reached the disabled teacher. The teacher-call sentinel raised before any inference. Each food answer traversed nutrition, chemistry and anatomy in order.

On six separate disposable copies, withholding any one of the three applicable components forced a fallback. All six definitions stayed present. A separate recovery check discarded each completed job acknowledgement in a copy of the store. Reopening the existing definitions rebuilt six jobs, and the worker reverified all six target sets with zero further teacher positions.

## Reproduce in WSL

Start the native Inkling observer on its normal port. Run from the checkout with a new output directory.

```bash
study=docs/experiments/2026-12-13-foundation-to-components
out=$(mktemp -d)
for phase in prime wait test ablate recover
do
    bash scripts/dev.sh run env PYTHONPATH=scripts python "$study/study.py" "$phase" "$out" || break
done
python3 "$out/linen-receipt.py" 80 5
```

The [frozen panel](panel.json) and [digest](panel.sha256) precede the teacher runs. Each phase starts a new caller process. The run used Ubuntu 20.04.6 under WSL2, Python 3.12.16, the native Inkling 2 Mini 8GB-32K observer and a GeForce RTX 4070 with 12,282 MiB VRAM. The supervised worker retained the project's 10% memory reserve. An explicit one-item queue and one-second maximum wait made the isolated experiment finish promptly. The study disabled unrelated Five-W exploration and automatic consolidation to isolate component enrollment. Those features retain their own controls in the desktop.

## Controls and scope

The personal ANPM uses the existing automatic router-teaching schedule. Manual mode queues available lessons for an explicit worker run. `ANPM_COMPONENT_CURRICULUM=off` disables enrollment and pauses already queued component jobs across processes launched with that setting. Re-enable it and resume the normal teaching service to process them. A persisted job is keyed by teacher adapter, definition source and catalog version. A different, expired or unconfirmed source cannot authorize that job. Repeating an eligible definition can recover a missed enrollment. A transient service failure leaves the work pending for retry.

Subject aliases, catalog assignments, integer IR, supported question forms and educational source cards are authored. Inkling supplies independently verified definitions, component expressions, coding actions and sourced relationships. This test demonstrates automatic enrollment and bounded composition for six known subjects. It does not estimate curriculum discovery, arbitrary new programming skills, clinical recommendations or performance on an open population of prompts.

The [applied receipts](fresh/applied.json) link each definition to the teacher observations and committed target IDs. See the [held-out answers](fresh/evaluation.json), [executed program](fresh/linen-receipt.py), [component ablations](fresh/ablation.json) and [restart recovery](fresh/recovery.json).

## Repeating the original six applications through the automatic cycle

A copy of this automatically taught six-subject store then received one ordinary “What is RAM?” question. Its background teacher acquired the conditional RAM lesson. On the earlier frozen panel, before showing either food wording to Inkling, ANPM answered the two RAM and two goods questions. Both food prompts needed the teacher. We submitted just those two through normal inference. Both produced an admitted wording lesson. Reopening the store served **6/6** with zero teacher positions and still deferred both unsupported claims. The earlier **0/6** result came from the historical definitions-only control. The current **4/6 → 6/6** was observed against the original prompts, so it measures recovery after first exposure. [Original panel before](original-panel/before/scores.json) · [First food encounter](original-panel/learning-5.json) · [Second food encounter](original-panel/learning-6.json) · [Repeat](original-panel/after/scores.json)
