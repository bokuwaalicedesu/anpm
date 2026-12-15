# Learning “falls below” from an Inkling fallback

A user can introduce an unfamiliar way to refer to a known comparison. The public request path now teaches the association from the original fallback, checks the meaning at new thresholds, and makes it available on a subsequent request. The example uses two admitted roots: the oven reader and retail subtotal. A third, new faculty such as tracking how temperature changes over time would require its own inputs and executable pathway.

## What happened in WSL

| Request | Answered by | Foreground time | Inkling positions | Result |
|---|---|---:|---:|---|
| Original question, learning off, second control | Inkling fallback | 8.879 s | 646 | 400 °F, 5 bags, $30.45 |
| First encounter with “falls below,” learning on | Inkling fallback | 9.252 s | 646 | 400 °F, 5 bags, $30.45 |
| Same question, fresh process after learning | ANPM and local OCR | 135.4 ms | 0 | 400 °F, 5 bags, $30.45 |
| Changed photo, threshold, price and quantities | ANPM and local OCR | 152.2 ms | 0 | 401 °F, 8 bags, $11.60 |
| Above the threshold, different price | ANPM and local OCR | 137.4 ms | 0 | 399 °F, 4 bags, $8.60 |
| “Is approximately” with no tolerance | Inkling fallback | 32.933 s | 1,818 | No local comparison admitted |
| “Was previously below” with no past reading | Inkling fallback | 14.677 s | 954 | No local comparison admitted |
| First encounter with “exceeds” | Inkling fallback | 9.764 s | 692 | 400 °F, 4 bags, $7.00 |
| Changed inputs using “exceeds” | ANPM and local OCR | 156.2 ms | 0 | 401 °F, 6 bags, $12.60 |
| “Exceeds” at equality | ANPM and local OCR | 143.9 ms | 0 | 399 °F, 2 bags, $6.40 |
| Extra transfer question with “that temperature,” “else” and “each bag costs” | ANPM and local OCR | 135.5 ms | 0 | 399 °F, 3 bags, $12.57 |

The test used 11 separate client processes and the same growing store. All 11 routing or calculation expectations passed. All six local answers had the required selected branch and computed values. The first two rows used identical native prompt and decode counts and zero reused prompt positions. The learning-disabled warmup took 9.510 s and is excluded from the table. Each row is one observation. Serving times include request handling and OCR. They exclude the interpreter launch and background qualification. The controls assess appropriate deferral. Their grades describe routing and do not grade Inkling’s free-form explanations. [Case-level results and environment](results.json) · [Independent receipt checks](verify.py)

## What the router learned

The sentence structure, named output fields, eligible comparison word forms and four possible operations are supplied. The learner determines which operation the complete predicate means within this oven-reading, temperature-unit and retail frame. The original answer establishes only one observed branch. With 400 °F against a 400 °F threshold, both strict comparisons yield false. A single correct answer therefore cannot distinguish their meanings.

Inkling evaluated each predicate at two different thresholds. At each threshold the worker presented three readings in shuffled order, including equality. The worker reconstructed the operator from each truth table and checked its prediction against the grounded branch in the visible answer. It admitted “falls below” as strict less-than and “exceeds” as strict greater-than. The hot record is a 32-byte digest of frame and predicate plus one byte for the decision. On a hit the planner reads the **new** image, compares its value, selects the quantity and invokes the known pricing pathway. This experiment learns an input to the router. It provides no evidence about recovering transformer activations, fitting router weights online, or interpreting an arbitrary new domain.

| Additional work | Teacher trials | Background time | Additional Inkling positions |
|---|---:|---:|---:|
| Qualifying “falls below” | 2 | 9.482 s | 774 |
| Qualifying “exceeds” | 2 | 9.283 s | 755 |

The durable handoff for the first phrase took 13.3 ms, including the answer check. A repeat that arrives before publication can still require Inkling. Qualification uses the same one-slot GPU and can compete with later teacher requests. These serving timings were measured after waiting for qualification. The packed phrase payload grew from 0 to 66 bytes. This excludes allocator, index header, OCR and interpreter memory. The SSD receipts occupied 8,273 bytes for the two qualified meanings. The original 15 pathway and seven certificate identities matched before and after. [Original protocol](protocol.md) · [First panel](panel.json) · [Extra transfer](transfer.json)

## What failed in the first round

The first verifier understood the three fields in the “falls below” answer. Inkling gave a correct “exceeds” answer with an extra OCR gate line and a sentence explaining its selected count. The learner could not verify that layout and retained only one phrase. The first round met 8/10 expectations, with two intended local answers going back to Inkling. The revision checks the gate against the observed caption and unit and separately checks the explicit numerical comparison, count and subtotal. The first ten final cases are a post-repair regression panel. The eleventh is a prospectively written transfer question within the same domain. Two learned predicates and two deferrals cannot establish broad language coverage. [Preserved first run](pilot.json) · [Protocol changes](protocol.md)

## Reproduce or inspect

Run from the Ubuntu-20.04 checkout with the pinned Inkling observer running. The first command creates a disposable seeded study store. The second checks the results offline. The third restores the archived runtime and one learned binding, sets the Inkling address to an unavailable endpoint, and replays a changed-input request.

```bash
bash scripts/dev.sh run python docs/experiments/2026-12-12-fallback-phrases/study.py --out /tmp/phrase-results.json
bash scripts/dev.sh run python docs/experiments/2026-12-12-fallback-phrases/verify.py /tmp/phrase-results.json
bash scripts/dev.sh run python docs/experiments/2026-12-12-fallback-phrases/snapshot.py
```

In the desktop open **Experiments → Learning unfamiliar comparisons from fallback → Serving trace**. Select a request to see the answering engine, phrase decision, graph steps, native positions and result. The background lessons show the actual probes. **Pipeline → Fallback learning** follows the acquisition and restart path. [Serving trace](desktop-serving.png) · [Qualification](desktop-qualification.png) · [Diagram](../2026-12-12-prompt-flow/phrase-learning.svg)

## The personal store and recovery

The same public first-encounter sequence was then run against the existing personal store. Inkling answered in 9.017 s and its qualified “falls below” meaning became durable. A separate client applied it to the changed photo and returned 401 °F, eight bags and $11.60 in 208.4 ms, with zero Inkling positions. All 15 pathway and seven certificate identities matched. The personal index gained one 33-byte packed decision. Its complete file occupies 73 bytes, including a version marker and checksum. The teaching receipt used 4,054 bytes on SSD. The “exceeds” experiment used the isolated study store. [Personal first encounter and restart](personal.json)

Restoring the prior source archive, this experiment’s serving changes and the published 73-byte sample index reproduced the changed answer with an unreachable teacher address and no teaching receipts installed. Queue recovery and duplicate suppression are tested separately. In a controlled test a drop to the 10% RAM floor disconnected a qualification HTTP client while it was waiting for its first token. The qualification remained pending. GPU-slot release latency inside the model server was not measured. [Restored replay](restored-replay.log) · [Source hashes](source-manifest.json)

All 306 Python tests passed. Release and ASan/UBSan each passed all six CTest cases. The previous frozen baseline also reproduced its original local answers. [Python](unittest.log) · [Release](ctest-release.log) · [ASan/UBSan](ctest-sanitize.log) · [Baseline replay](frozen-replay.log)
