# A new request from two learned pathways

## Training on the permanent store

| Lesson | Teacher answer | Inkling before / after | Trainer foreground | Durable handoff | Background qualification | Admission |
| --- | --- | --- | ---: | ---: | ---: | --- |
| flat_fee | USD 71 | 3.047 s / 2.857 s | 2.869 s | 7.726 ms | 11.794 ms | admitted |
| discount | USD 68 | 6.974 s / 7.069 s | 7.065 s | 12.244 ms | 8.934 ms | admitted |

The first and last ordinary calls bracket each trainer timing. The execution order was ordinary fee and discount, training fee and discount without a join between them, then ordinary discount and fee. A two-lesson comparison has insufficient replication to establish a GPU throughput or negligible-latency guarantee.

Persistent store grew from 7 to 9 records, from 5,478 to 6,932 bytes of owned RAM and from 2,911 to 3,867 checkpoint bytes.

## Paired requests

| Request | Inkling direct | ANPM-enabled | Route | Outcome |
| --- | ---: | ---: | --- | --- |
| Add USD 8, then discount by 25% | 7.528 s | 0.250 ms | ANPM only | Passed |
| Discount by 25%, then add USD 8 | 7.351 s | 0.219 ms | ANPM only | Passed |
| New amounts and rate | 9.474 s | 0.245 ms | ANPM only | Passed |
| The order is unspecified | 9.537 s | 9.495 s | ANPM → Inkling fallback | Correct deferral |
| The fee amount is missing | 3.080 s | 3.091 s | ANPM → Inkling fallback | Correct deferral |
| Unbound sales tax | 5.475 s | 5.473 s | ANPM → Inkling fallback | Correct deferral |

Primary prompt. **A purchase starts at USD 120. Add a fixed handling fee of USD 8, then apply a 25% discount. What is the final total?**

[Primary trace with ordered nodes, edges and operand values](composition-trace.json)

INKLING files: [answer.txt](assets/inkling/answer.txt) · [receipt.svg](assets/inkling/receipt.svg) · [receipt.png](assets/inkling/receipt.png)

ANPM files: [answer.txt](assets/anpm/answer.txt) · [receipt.svg](assets/anpm/receipt.svg) · [receipt.png](assets/anpm/receipt.png)

[Compare files from both routes, with sizes and SHA-256 digests](assets/index.json)

## Matching the visible output

The primary Inkling control produced a monetary amount and its worked equation in 7.528 s. In a separate direct control we asked for just the amount, using the same user prompt. Inkling returned **USD 96.00** in **3.337 s** over 238 model positions. ANPM returned **USD 96.00** in **0.250 ms** over 0 model positions.

[Amount-only policy, result and timings](amount-only-control.json)

The three negative controls grade ANPM's decision to defer. The ordinary model chose an ordering for the unordered prompt and returned USD 96. That scalar receives no correctness credit. For the other two controls inspect the actual responses in the case traces.

[Order ablation on the recovered graphs](order-audit.json)

[Which node relationships were learned and which were supplied](composition-method.md)

[Independent restart of the training CLI](trainer-resume.jsonl)

[Hashes of the reporting release](source-audit.json)

## Method

**Inputs.** Two project-authored lessons and a separately frozen evaluation panel. The training and evaluation sources are disjoint. The composite is absent from the training stream.

**Storage.** Use the ordinary persistent RAM store by default. The durable curriculum journal is adjacent to its model data. Checkpoint digests bracket the evaluation. Restarting the journal checks and reuses completed lessons.

**Computation.** Bind price and parameter to a teacher equation. Qualify with exact rational arithmetic, unlike-input tests and comparison against rival arithmetic nodes. For a composite, identify the stated action order and connect the first graph's output to the second graph's amount input.

**Teacher and CPU worker.** Inkling uses the same local checkpoint and native observer on the RTX 4070. The money compiler parses the teacher's visible equation on a worker thread. These two jobs issue zero compiler model calls. Training's teacher answer and fsynced queue receipt are timed separately from background proof and checkpointing.

**Timing.** Direct wall time includes the local model-client request. Hybrid wall time includes binding, lookup, computation, node trace and any actual ordinary fallback call. Study file writes, receipt rendering, screenshots and external grading run outside both clocks.

**Assets.** Raw answers are saved as text. The same presentation renderer turns an answer into receipt.svg and receipt.png when the first line has a monetary result. These images visualize the answers; neither route was required to draw an image.

**Scope.** One local GPU, one native serving slot and one timing observation per evaluation prompt. Price/fee/discount binding and ordering markers are bounded grammars; the study does not establish arbitrary composition or general language understanding.

## Reproduce in WSL

Run from /home/david/projects/anpm with a fresh output directory. The default is your growing persistent ANPM. On an already taught journal the trainer returns existing receipts, so repeat runs measure resume behavior. Specify a fresh --store and --journal for a separate first-acquisition replication.

```bash
bash scripts/launch-path-desktop.sh --server-only
bash scripts/dev.sh run python scripts/bench-continual-composition.py --mode study --output /tmp/anpm-composition-new
```

[Raw timings, teacher records, checks and provenance](run.json) · [Environment and input/source digests](environment.json)

To reproduce the one-line direct control after running a new study, run the following commands.

```bash
bash scripts/dev.sh run python scripts/check-money-answer-format.py /tmp/anpm-composition-new
bash scripts/dev.sh run python scripts/moc_curriculum_report.py /tmp/anpm-composition-new
```
