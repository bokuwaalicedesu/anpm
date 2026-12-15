# Interrupted pilot for paired grounded requests

Retrospective prepared on 2026-12-13 from the saved 2026-12-07 collection. The paired run started with an empty pathway store. Its one recorded request asked for the quoted price of oats and the subtotal for eight bags. The harness supplied a pinned Janie’s Mill quote of USD 6.55 for a one-pound bag. Inkling returned USD 52.40 before tax and shipping, and the recorded answer grader passed all six checks. [Run receipt](run.json) · [Quote used](first/quote.json) · [Captured environment](environment.json)

The first answer was ready in **7,400.42 ms**. A second model call proposed the operand graph. The two calls together used **2,628 positions**, and total recorded request time was **33,127.00 ms**, including **25,714.87 ms** for the compiler. The pilot’s admission policy accepted the graph. Reported resident pathway memory rose from 408 B with zero resident records to 1,237 B. [Timing, grading, graph and memory fields](run.json)

The run file marks the collection as interrupted when admission was strengthened to require an independent grade of rendered candidate behavior before checkpointing. The archive contains a first pass for the oats case only. It provides no second-pass timing, six-case success rate or evidence that a candidate in this pilot passed that later requirement.
