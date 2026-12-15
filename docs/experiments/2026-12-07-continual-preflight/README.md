# Inkling controls for a handling fee and a discount

Retrospective prepared on 2026-12-13 from the two native receipts saved on 2026-12-07. The system prompt asked Inkling to put the total on the first line and the equation on the second. Each case ran once. Both reached an end-of-sequence token and reported zero cached input positions. [Original prompts, outputs and engine timings](preflight-control.json)

| Case | Inkling’s total | Equation it returned | Elapsed time | Prompt / decode positions |
| --- | ---: | --- | ---: | ---: |
| Add a USD 7 handling fee to USD 64 | USD 71 | `64 + 7 = 71` | 3,246.28 ms | 138 / 138 |
| Discount USD 80 by 15% | USD 68 | `80 - 80 * 0.15 = 68` | 7,117.17 ms | 135 / 391 |

Both totals agree with the stated inputs. The saved material covers only the teacher controls. It provides no paired ANPM timing, order-composition result or admission decision.
