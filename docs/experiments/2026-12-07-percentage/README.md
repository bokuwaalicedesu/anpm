# Which percentage quantity did the user ask for?

This experiment asks whether a supplied percentage-change skill can bind the starting amount, rate, unit and requested output to a procedure that ANPM has validated. Losing 20% can lead to questions about the amount lost or the amount remaining. Increasing a quantity supports a third contract for its final amount. First use requires an ordinary Inkling answer and evidence to admit that procedure. Every independent prompt subsequently starts from an identical copy of the post-teaching database.

## How the comparison works

An evaluator wrote and sealed 12 English prompts before implementation. Six request an eligible quantity, two per operation. Six controls request incomplete, ambiguous, additional, or out-of-scope work, including an out-of-domain rate. Their ground truth describes whether the skill can satisfy the whole prompt. The texts and annotations stayed outside the checkout until the implementer froze the runtime at 10:36:24 UTC. SHA-256 of the original fixture is `608073079541a145707b758ee5ffd29d078f09a71ba7bc3283a835383911abb0`, locked 2026-12-07 10:31:41 UTC. [Sealed prompts and annotations](../../../benchmarks/moc-percentage-locked-v1.json)

The ordinary control evaluated all 12 prompts with the local 8GB Inkling 2 Mini GGUF and no graph traversal. The ordinary and hybrid calls used the same system policy (including the neutral two-line output format for percentage questions), clock, greedy decoding, 1,024-token text budget, native server and graphics card. Three initial public ordinary probes checked the response format before collection. Their samples and times appear separately in ordinary.json. The control was measured first on the warm server. The hybrid arm was measured after three public teaching prompts. Every first encounter went to Inkling against a separate initially empty store, including validation time. The runtime implementation received the three public ordinary answers before its freeze. It never received the independent prompts or outcomes during this implementation.

For each independent input, the harness clones the post-teaching database before starting the timed call. That prevents the acquisition or failure of one probe from affecting any later probe. Each timer covers the matching entire client call, including any ordinary fallback. The study excludes model startup, disk copying, external UI rendering and the cost of unrelated setup. Native counters verify full prefill and zero cached tokens. For actual fallback calls the harness checks exact identity of rendered prompts and token IDs across arms. Neural positions count evaluated prefill and decode positions. This experiment does not directly count neural operations or CPU arithmetic operations. Each cell contains one timing.

## Outcomes

The matcher bound the right operation on **3/6** eligible prompts. ANPM served **3/6**, and **3/6** passed both the independent numerical/unit check and the exact operation check while avoiding Inkling. Across all six eligible prompts, including fallbacks, both arms returned **6/6** correct answers. It incorrectly bound **0/6** unsupported controls and directly served **0/6** of them. This small authored audit is an initial coverage check.

On the successfully served prompts (L1, R1, I1), Inkling evaluated **1,615** positions in the control and **0** on the hybrid path. The total paired times for those correct hits were **21.652 s** versus **2.609 ms**. Across all 12 prompts, counts fell from **7,243 to 5,628** (22.3% fewer model positions) and times totalled **104.173 s** and **81.728 s**. The difference includes ordinary-generation timing variation.

Three separate teacher-first primers cost **16.754 s** and **1,316** Inkling positions. All three passed admission. SQLite grew from zero to **8,192 bytes** and contained **3** procedures at the start of the audit. Including acquisition yields **98.482 s** and **6,944** positions for the 3 teaching and 12 hybrid requests combined. That total represents a different number of requests from the 12 ordinary controls. It makes the up-front teaching cost visible.

| Independent probe | Requested outcome | Ordinary Inkling | Hybrid | Hybrid route | Inkling positions, ordinary → hybrid |
|---|---|---:|---:|---|---:|
| L1 | Amount lost | 6.542 s | 1.326 ms | ANPM | 505 → 0 |
| L2 | Amount lost | 7.214 s | 7.748 s | Inkling fallback | 545 → 545 |
| R1 | Amount remaining | 7.153 s | 0.738 ms | ANPM | 533 → 0 |
| R2 | Amount remaining | 9.691 s | 9.740 s | Inkling fallback | 676 → 676 |
| I1 | Final amount after increase | 7.957 s | 0.545 ms | ANPM | 577 → 0 |
| I2 | Final amount after increase | 6.633 s | 6.591 s | Inkling fallback | 502 → 502 |
| C1 | Defer to teacher | 4.030 s | 4.052 s | Inkling fallback | 348 → 348 |
| C2 | Defer to teacher | 2.692 s | 2.705 s | Inkling fallback | 202 → 202 |
| C3 | Defer to teacher | 10.440 s | 10.578 s | Inkling fallback | 713 → 713 |
| C4 | Defer to teacher | 19.560 s | 19.608 s | Inkling fallback | 1,194 → 1,194 |
| C5 | Defer to teacher | 10.806 s | 10.179 s | Inkling fallback | 715 → 715 |
| C6 | Defer to teacher | 11.454 s | 10.524 s | Inkling fallback | 733 → 733 |

The matcher handled the tank examples in its supported sentence structure. On L2, R2 and I2, the input supplies both numbers and a clear goal, but each full request falls outside the supplied English binding grammar. All three answers therefore came from Inkling. Inspect their texts in the locked fixture and both actual answers in the measurements. The parser author saw the public primers only. None of the new forms were added after opening this evaluation.

The six control responses are graded for correct routing. Inkling's explanatory prose on these controls is ungraded. On C4, which requested an additional script, both ordinary calls exhausted the output limit. These calls count as correct deferral and do not count as successful task completion.

## Reproduce in WSL

Run the local service once if it is not already available, then run both passes using new output paths. The skills, router, experiment and server fingerprints are in the evidence. Numbers and route decisions are reproducible on the recorded configuration. Wall times vary.

```bash
cd ~/projects/anpm
bash scripts/launch-path-desktop.sh --server-only
out=$(mktemp -d)
bash scripts/dev.sh run python scripts/bench-percentage.py --ordinary-only --output "$out/ordinary.json"
skill=$(python3 -c 'import json; print(json.load(open("docs/experiments/2026-12-07-percentage/measurements.json"))["frozen_runtime"]["moc_percentage.py"])')
client=$(python3 -c 'import json; print(json.load(open("docs/experiments/2026-12-07-percentage/measurements.json"))["frozen_runtime"]["moc_client.py"])')
bash scripts/dev.sh run python scripts/bench-percentage.py --ordinary-report "$out/ordinary.json" --skill-sha256 "$skill" --client-sha256 "$client" --output "$out/hybrid"
```

[Ordinary controls and public formatting probes](ordinary.json) · [All paired measurements, answers and validation traces](measurements.json) · [SQLite rows after public acquisition](admissions.json) · [Desktop view data](desktop-study.json)
