# Inkling versus the learned RAM graph

After three examples learned from Inkling, which percentage requests can the RAM graph answer using new inputs, and how does their cost compare?

The graph answered 9 eligible requests exactly. 15 of 24 requests went to Inkling. The store grew from 408 to 4,236 bytes.

## What was measured

| Measure | Result | Scope |
| --- | --- | --- |
| Known · correct graph answers | 6/6 | Requires the correct input bindings, a verified computation and the correct displayed number and unit. |
| Known · false accepts | 0/6 | Every control should defer. The text Inkling generates on controls was not graded. |
| Known · positions | 7,243 → 3,905 | Prefill and generated positions across every case in this panel. |
| Fresh · correct graph answers | 3/6 | Requires the correct input bindings, a verified computation and the correct displayed number and unit. |
| Fresh · false accepts | 0/6 | Every control should defer. The text Inkling generates on controls was not graded. |
| Fresh · positions | 7,322 → 5,923 | Prefill and generated positions across every case in this panel. |
| Inkling fallbacks | 15/24 | 3 eligible misses. The other fallbacks came from controls. |
| Visible answer · eligible requests | 11/12 → 11/12 | Checks the first visible number and unit after either route. An equation or explanation alone does not pass this formatting check. |
| All 24 · positions | 14,565 → 9,828 | 32.52% fewer model-evaluated token positions, including fallbacks and controls. Excludes primers. FLOPs were not collected. |
| All 24 · request time | 194.25 s → 133.78 s | Sum of wall times across the 24 paired requests, excluding startup and teaching. |
| Correct graph hits · median | 6.400 s → 0.509 ms | Median for the same 9 requests per arm. Each request has one sample per arm. |
| First encounters · teacher cost | 15.82 s · 1,316 positions | Three ordinary Inkling generations, validation, compilation and durable writes. The timer includes the complete requests. |
| Hybrid including teaching | 149.61 s · 11,144 positions | One-time cost plus all 24 hybrid requests. Direct evaluation alone took 194.25 s and 14,565 positions. Excludes process start and restart. |
| Learned RAM · empty → learned | 408 → 4,236 B | Store-owned Python heap ledger. Increase of 3,828 bytes. Excludes model, router code, shared runtime and transient evaluation. |
| Nodes and operand connections | 18 nodes · 16 edges | 3 persisted numerical graphs, one per admitted operation. |
| RAM · contract | 941 B | Operation identity, argument schema, and compatibility information. |
| RAM · program | 0 B | Space for a separate instruction list. These three graphs encode instructions in their nodes. |
| RAM · provenance | 1,840 B | Teacher equation, request identity and validation evidence. |
| RAM · nodes | 129 B | Packed node opcodes and output indices, including the Python bytes-object headers. |
| RAM · edges | 163 B | Packed input references in operand order, including the Python bytes-object headers. |
| RAM · index and bookkeeping | 1,163 B | RAM index, keys, records, lock and bookkeeping containers. |
| SSD checkpoint | 2,857 B | Sum of checkpoint file lengths with an acknowledged durable write per admission. Filesystem block allocation is separate. |
| After abrupt process exit | 3/3 records | Independent parent process restored 4,236 store-owned bytes. Recovered records compared equal to the three acknowledged records. |
| Teacher process RSS | 25,210,880 → 28,618,752 B | Whole Python teacher harness process before and after learning, including its interpreter and allocations. llama.cpp runs separately. |

## Paired timings

| Case | Direct Inkling | ANPM enabled | Answered by | Hybrid grade | Positions, direct / hybrid |
| --- | ---: | ---: | --- | --- | ---: |
| L1 | 6.257 s | 0.691 ms | ANPM graph | Exact graph pass | 505 / 0 |
| L2 | 6.883 s | 0.509 ms | ANPM graph | Exact graph pass | 545 / 0 |
| R1 | 6.717 s | 0.523 ms | ANPM graph | Exact graph pass | 533 / 0 |
| R2 | 9.052 s | 0.405 ms | ANPM graph | Exact graph pass | 676 / 0 |
| I1 | 7.407 s | 0.409 ms | ANPM graph | Exact graph pass | 577 / 0 |
| I2 | 6.202 s | 0.380 ms | ANPM graph | Exact graph pass | 502 / 0 |
| C1 | 3.782 s | 3.748 s | Inkling fallback | Correct fallback | 348 / 348 |
| C2 | 2.491 s | 2.501 s | Inkling fallback | Correct fallback | 202 / 202 |
| C3 | 9.708 s | 9.795 s | Inkling fallback | Correct fallback | 713 / 713 |
| C4 | 18.008 s | 17.769 s | Inkling fallback | Correct fallback | 1194 / 1194 |
| C5 | 9.821 s | 9.732 s | Inkling fallback | Correct fallback | 715 / 715 |
| C6 | 10.430 s | 10.085 s | Inkling fallback | Correct fallback | 733 / 733 |
| T1 | 6.400 s | 0.519 ms | ANPM graph | Exact graph pass | 514 / 0 |
| T2 | 6.470 s | 6.928 s | Inkling fallback | Value + unit OK | 522 / 522 |
| T3 | 5.319 s | 0.327 ms | ANPM graph | Exact graph pass | 445 / 0 |
| T4 | 18.000 s | 17.993 s | Inkling fallback | Value/unit failed | 1208 / 1208 |
| T5 | 5.449 s | 0.530 ms | ANPM graph | Exact graph pass | 440 / 0 |
| T6 | 6.651 s | 6.811 s | Inkling fallback | Value + unit OK | 527 / 527 |
| N1 | 5.201 s | 5.220 s | Inkling fallback | Correct fallback | 433 / 433 |
| N2 | 8.466 s | 8.281 s | Inkling fallback | Correct fallback | 620 / 620 |
| N3 | 6.887 s | 6.793 s | Inkling fallback | Correct fallback | 532 / 532 |
| N4 | 16.919 s | 16.400 s | Inkling fallback | Correct fallback | 1106 / 1106 |
| N5 | 3.516 s | 3.493 s | Inkling fallback | Correct fallback | 346 / 346 |
| N6 | 8.213 s | 8.230 s | Inkling fallback | Correct fallback | 629 / 629 |

## How to interpret the comparison

Each prompt has one timing per arm in a fixed order. Arithmetic comes from verified visible teacher equations. These results measure symbolic reuse, wall time and evaluated token positions. They cannot establish hidden activation reuse or a FLOP avoidance rate.

**Teaching and restart**  
Three operation-specific public primers ran from an empty store. The teaching worker called os._exit(0) after the last durable acknowledgement. Its parent reopened the checkpoint and compared all recovered records.

**Graph admission**  
Lift the teacher's visible equation into an operand graph. Validate the expression for all admissible arguments with a symbolic polynomial check before admission.

**Serving**  
The direct arm always uses Inkling. The hybrid arm has three fixed graphs loaded in RAM. An unfamiliar or ambiguous binding defers to Inkling. Evaluation checks that no stored graph changed.

**Scoring**  
A correct graph answer requires graph routing, exact operation and bound arguments, an exact independently calculated value, and a matching leading number/unit in the visible answer. On a control we grade only deferral. Teacher and fallback surface grades check the leading number and unit.

**Output-token budget**  
Ordinary runs reaching their output-token limit: C4, T4. Eligible prompts with no visible answer fail the surface check. Controls are graded solely on whether the graph deferred.

**Timing and counters**  
Same prompt and policy per fallback pair, verified through rendered-text and token-ID hashes. No reused prefix tokens. One direct call followed by one hybrid call for each input. Positions sum native prompt and decode rows.

**Memory boundary**  
Store-owned memory sums measured Python container, record and bytes-object sizes. Files on disk and whole-process RSS have separate counters. Each recorded graph owns its nodes and operand references.

**Environment**  
Intel(R) Core(TM) i5-14400F · NVIDIA GeForce RTX 4070, 12282 MiB, 621.24 · 6.6.87.2-microsoft-standard-WSL2 · Python 3.12.16 · llama.cpp b1-19bc41d · context 2048 · Inkling-2-Mini-8GB-32K.gguf

**Measured code**  
The runtime archive records six source hashes at the start of the GPU run. The measured moc_ram.py and moc_admission.py modules for the published run are preserved under benchmarks/frozen/ram-pathway-trial. The GPU timings refer to those source revisions.

**Raw trace SHA-256**  
770cb90920154c3b95e9619ca2f6ac51d763ff8826f2909cd6d6d6af830f4a20

**Current storage implementation**  
The CPU-only recovery check restored 3 of 3 records and reproduced all 24 serving decisions. A stub observed each fallback boundary. The supplemental test made no GPU timing measurements.

Archived versions of the two storage modules match the measured source hashes. [moc_admission.py](../../../benchmarks/frozen/ram-pathway-trial/moc_admission.py) · [moc_ram.py](../../../benchmarks/frozen/ram-pathway-trial/moc_ram.py)

[Recovery and route parity script](../../../scripts/check-recovered-pathways.py) · [Current-store parity results](../2026-12-07-ram-pathways/storage-parity.json)

## Reproduce in WSL

Run from the ANPM checkout with the pinned local Inkling server available. The temporary checkout isolates the experiment.

```bash
trial=$(mktemp -d)
cp -a . "$trial/checkout"
cd "$trial/checkout"
cp benchmarks/frozen/ram-pathway-trial/{moc_admission.py,moc_ram.py} scripts/
bash scripts/dev.sh run python scripts/bench-ram-pathways.py --output "$trial/run"
bash scripts/dev.sh run python scripts/report-ram-pathways.py --runtime "$trial/run/runtime.json" --output "$trial/study"
```

Collected 2026-12-07T10:54:10.144236+00:00 to 2026-12-07T10:59:51.305002+00:00. [Raw paired traces](../2026-12-07-ram-pathways/runtime.json) · [Learned graphs](../2026-12-07-ram-pathways/learned-graph.json)
