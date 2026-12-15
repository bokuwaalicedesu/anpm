# Warm Inkling control for the blind lunet subtotal

“How much would 3 lunets cost at $1.25 per item?” was a held-out question about the fictional unit. Before this separate timing control, the acquired ANPM program had supplied 33 individual buttons to its learned subtotal pathway. For the Inkling-only comparison, the system message supplied the [original lesson](../lesson.txt) defining a lunet. Both routes received the same user question. The frozen correct total was $41.25. [Original panel](../panel.json)

| Route | Scored wall time | Native prompt / decode positions | Answer |
| --- | ---: | ---: | --- |
| Inkling only, second identical request | 11,164.57 ms | 94 / 507 | 33 buttons, $41.25 |
| ANPM, original public desktop harness | 7.19 ms | 0 / 0 | $41.25 |
| ANPM, original local HTTP API | 9.97 ms | 0 / 0 | $41.25 |

The Inkling warmup took 9,730.99 ms and yielded the same calculation. The native engine confirmed zero cached prompt positions on both requests. The timing covers the Python client’s call through receipt of the full response. The scored native trace records 425.90 ms in prompt processing and 9,250.82 ms in generation. Other wall time remains unattributed. The original ANPM traces used the persistent learned graph with the teacher disconnected. Each route has one scored timing, measured at different times. Training is excluded from all three rows. [Warmup](warmup.json) · [Scored native trace](scored.json) · [Original ANPM traces](../after.json) · [Comparison and methodology](comparison.json)

Reproduce the two native calls from the WSL checkout, with the instrumented local Inkling server on port 18769. Supply an empty output directory to preserve the original evidence.

```sh
PYTHONPATH=scripts bash scripts/dev.sh run python \
    docs/experiments/2026-12-13-example-induction/replication/bypass/measure.py \
    "$(mktemp -d)"
```
