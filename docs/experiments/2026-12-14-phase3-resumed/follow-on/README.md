# Prompts 170–193 after the first intervention

We continued the same ordered training split for three more eight-source windows. The immediately preceding checkpoint included the initial three duration language bindings from source 138. The separate arithmetic handlers for 131 and 145 had yet to be connected. The methods and clocks match the [earlier study](../stream-129-169.md). Every source and corresponding challenge was eligible. None of their rubrics entered training.

| Ordinals | Calls | Evaluated positions | Supervised elapsed time |
|---|---:|---:|---:|
| 170–177 | 25 | 18,224 | 191.016 s |
| 178–185 | 25 | 16,848 | 157.982 s |
| 186–193 | 24 | 14,797 | 178.056 s |
| **Total** | **74** | **49,869** | **527.054 s** |

Inkling completed all 24 foreground answers. Sources 174 and 181 required a second call after exhausting the first allowance. All attempts are included. The 26 foreground calls accounted for 25,554 evaluated positions, the 24 initial reviews for 9,278, and 24 follow-up proposals for 15,037. Median request latency was 11.564 s. Median additional first-review wait was 1.877 s.

Every source and every changed question still fell back in both offline arms. Median fresh deferral time was 8.469 ms before and 9.758 ms after. No sockets were opened. The worker reported 21 missing verified bindings and three ambiguous or compound nominations. For example, in 187 Inkling priced both laptops at $2,000 from one $500 price and a multiplier of three. ANPM knew a receipt calculation for an *unknown individual price* but had no verified binding from those facts to the *cost of both*. A route based solely on the shopping topic could select the wrong procedure.

No numerical or language checkpoints were added in these three windows. The live baseline and final snapshot each contained 112 resident records accounting for 331,611 bytes. The separate worker journal retained reviews and proposals. Minimum available physical memory was 72.665% in WSL and 32.832% on Windows. No RAM stop was needed.

Combining both sets of public windows yields 64 eligible requests, 199 Inkling calls and 124,956 evaluated positions. All 64 generated proposals. No corresponding fresh question was served offline during the streaming arms. The measured wall times of the eight supervisors add to 1,251.269 seconds. These totals exclude separate interventions on particular sources and other studies. Ordinal 194 is the next source.

[In-order preflight](preflight.json) · [Batch costs](measured.json) · [Combined cost and decisions](../both-streams.json)

```sh
D=docs/experiments/2026-12-14-phase3-resumed
python3 "$D/measure.py" --verify
python3 "$D/follow-on/measure.py" --verify
python3 "$D/combine.py" --verify
```
