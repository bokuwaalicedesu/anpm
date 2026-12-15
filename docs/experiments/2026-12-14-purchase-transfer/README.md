# Teaching a shared purchase calculation across different wording

**Experiment 35 · 14 December 2026 JST · Ubuntu WSL2.** Could the same growing ANPM resolve two longer purchase questions, exchange the known and requested items and combine their clauses under new numbers? We kept the closed-book test, post-test coaching and new challenges separate. The [Phase 3 continuation](../2026-12-14-phase3-resumed/README.md) is on the same personal store.

## Result on the two questions that started the study

| Unresolved at the start | New local answer | Inkling alone | ANPM only | Inkling positions, bypass / local |
|---|---:|---:|---:|---:|
| Association buys shirts and pins | $16.00 per shirt | 5.751 s | 3.151 ms | 308 / 0 |
| Shopper buys hats and scarves | $10.00 per hat | 5.322 s | 3.504 ms | 293 / 0 |

Identical inputs, fresh conversations. The first call in each arm warmed the system. Inkling times are the second control call. ANPM values are medians of five further calls in a network-isolated process, with the teacher disconnected and saving disabled. The native engine reported zero reused prompt positions. Inkling generated a worked answer and ANPM returned the requested price. These timings apply to a successfully bound purchase, exclude offline learning and do not establish equal-output speed. [Method and traces](timing/README.md) · [Desktop comparison](evaluation/native/timing-pairs.png)

## What failed and what changed

The seven-byte numerical program already knew how to subtract the known line cost from the total and divide the remainder by the other item's quantity. With evaluator-supplied inputs it got every price in the new exams. The failing step preceded execution. The language reader could not verify the buyer, the basis of a price, or which item the question referred to.

1. The teacher resolved both misses and two older cases. Compiling each lesson on its own lost a previously verified container relationship in “bowls of soup.” The qualifier now retries an independently grounded lesson with the existing verified reader when its standalone form cannot bind. A conflicting interpretation still fails. Promotion requires prior answers and scope controls to remain intact. [Standalone compilation](teaching/isolated.json) · [With prior relationships](teaching/linked.json)
2. A new examination found three misses. The reader derives a total stated as a sentence subject from a witnessed complete-price phrase. It can also derive buyer categories from sets of teacher-confirmed subjects using local WordNet ancestry. This is a dictionary-assisted induction with grammatical restrictions. No new buyer list is hand-authored for a particular test. An early candidate accepted a nonhuman bill as the buyer. A subject check eliminated that failure. [Category derivation and ablations](types/README.md)
3. Later independent questions introduced new buying organizations and ways to express individual prices. Background teaching learned three further misses. The price must belong to the named product at the stated quantity and basis. These requirements also govern when to ask for clarification. [New ownership checks](recovery/README.md)
4. One subsequent prompt joined a price condition and a question. Inkling agreed on the item but paraphrased the goal when asked to quote it. The verifier can now review the final clause separately when the votes agree about the literal target. Independent price and adverse scope exercises are still mandatory. [Failure, correction and final teacher costs](final-coaching/README.md)

## What transferred?

| First examination of unfamiliar wording | Correct unit prices then | Correct after further work |
|---|---:|---:|
| Initial independent purchase panel | 5/8 | 8/8 |
| New buyer and price phrasings | 1/4 | 4/4 |
| Additional new combinations | 2/4 | 4/4 |

These panels were opened in sequence against different readers. The final ordinary disconnected rerun of all 102 exposed cases returned **49 correct prices, one correct local clarification and 52 protected deferrals**. This is regression and retention evidence. The earlier first-attempt scores measure transfer to unfamiliar language. [All first scores and setup correction](evaluation/README.md)

The final reader also passed a separate [recombination test](timing/transfer.md) without additional teaching. All four same-structure tests and all four exchanged-clause tests gave the correct price, including swaps of the quoted product. All eight conditional or group-price controls deferred. The wording was intentionally assembled from the two original questions. We have no estimate of unrestricted new-language coverage for the final reader.

## Cost and memory

The three acquisition rounds used 147 native teacher calls for 46,133 evaluated positions, including unsuccessful attempts. Category induction reused existing evidence offline. Timing controls add four teacher calls outside those teaching costs. [First round](teaching/incremental-cost.json) · [Second](recovery/incremental-cost.json) · [Third](final-coaching/incremental-cost.json)

| Whole growing ANPM across both studies | Initial | Final |
|---|---:|---:|
| Committed records, including older generations | 104 | 132 |
| Packed execution snapshot, C++ | 213.29 KiB | 336.67 KiB |
| Reopened Python pathway store in RAM | 237.75 KiB | 365.59 KiB |
| Top-level checkpoint files on SSD | 275.62 KiB | 410.69 KiB |

A KiB is 1,024 bytes. The two RAM numbers describe representations of the same pathways. The native snapshot is temporary in the Memory viewer. **Do not add the two numbers as a model footprint.** Neither value includes Inkling or the entire process. The top-level files exclude teacher journals, archived studies and separate link files.

All 104 originals have unchanged content hashes. Each added record contributes its packed execution payload and a 40-byte directory entry. Index growth was **123.38 KiB**. Four additional purchase reader versions account for **66.38 KiB**, two counting reader versions for **55.11 KiB**, and the other 22 records for **1.89 KiB**. The snapshot includes all retained versions and no teacher evidence. We did not purge or replace old checkpoints. [Comparison by content hash](memory-final.json) · [Per-record accounting](display/growth.json) · [How to read the display](display/README.md)

## Inspect and reproduce

The native desktop's Experiments page groups both studies under **35 · Transfer and public lessons**. Purchases · Final coaching vs Inkling alone shows the matched comparisons. Memory → Memory use shows binary sizes plus exact byte counts. Selecting an executed numerical connection shows the inputs and child operation in both graph views. [Example graph](../2026-12-14-phase3-resumed/independent/graphs/call-F187-3D.png)

Each acquisition preserved earlier reader and evidence fingerprints. Production deployment used the same proof on the personal store and compared the rebuilt records with the isolated candidate. Review the earlier invalid zero-checkpoint evaluation separately from the valid scored trials. To reproduce fresh results, use copies of each exact archived generation and new output files. From the checkout in WSL the following commands verify the present record accounting and run the regression tests.

```sh
D=docs/experiments/2026-12-14-purchase-transfer
export PYTHONPATH=scripts:tests
bash scripts/dev.sh run python "$D/display/growth.py" "$HOME/.local/state/anpm/pathways"
bash scripts/dev.sh run python docs/experiments/2026-12-13-choice-role-teaching/verification/run_python.py
bash scripts/dev.sh check
bash scripts/dev.sh sanitize
```

[Python report](verification/python.log) · [Optimized CTest](verification/check.log) · [Sanitizer CTest](verification/sanitize.log)
