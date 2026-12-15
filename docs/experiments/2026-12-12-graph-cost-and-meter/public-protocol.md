# Paired public inference for two layouts

We compare the published 766-byte local-definition and 756-byte shared-definition layouts with the same generation-enabled public entry point, direct executor, frozen 15 pathways and four previously published two-clause questions. Both methods acquire a real reader lease on every call. Two disposable restored stores are used because a generation selects one active graph per store. Publication is a test fixture; it grants no production release. Enrollment, checkpoint mode, evidence and native library are the same in both arms. No history is saved. The model endpoint is unreachable.

Pin each worker to WSL logical CPU 8 (SMT sibling 9). Use 12 fresh interpreters, each warming both graphs on the four questions. Per interpreter, measure 64 shuffled rounds of four question pairs. Each pair runs both arms successively, alternates order per question in consecutive rounds from a randomized starting order, and compares the complete returned texts, logical visits, schedule and transfers. Check the expected values and zero teacher positions on every call. Store observations individually. Report median of the 12 process medians, median of the 12 process p95s, and paired per-process differences to show run-to-run variation. One-arm medians across processes and medians of their paired differences can differ.

Time begins immediately before public ask_moc and ends when it returns. Timing includes request setup, context binding, lease and source checks, native graph execution, answer assembly and request-local trace creation. It excludes model loading, warm-up, graph publication, UI, output retokenization, disk transcript writes and post-call correctness checks. Both paths are warm. This protocol addresses variant latency on a small numerical workload. It does not test start-up, unfamiliar prompts, input/output or changing store contents.

## Results

| Public latency | Local definitions | Shared definitions |
|---|---:|---:|
| Median of worker medians | 684.28 µs | 683.29 µs |
| Median of worker p95s | 948.56 µs | 938.16 µs |

Across 12 paired workers the median of their median-latency differences was +0.67 µs for sharing, with individual differences from −6.48 to +5.82 µs. Four workers favored sharing on median latency. Seven favored sharing on p95. The measurements do not resolve a consistent wall-time advantage for either arrangement. Native image allocation capacity was 776 B and 760 B respectively. The visible answers, expected arithmetic results, logical visits, transfers and schedule agreed on all 3,072 timed request pairs. Both arms used the same native direct executor inside the Python serving harness and evaluated zero model positions. [Raw paired observations](public-results.json)

Run in the WSL checkout to repeat the measurement. The benchmark restores its own seed and uses disposable publication receipts referencing the earlier unleased preflight. Those receipts exist only in the temporary directory.

```bash
PYTHONPATH=scripts bash scripts/dev.sh run python docs/experiments/2026-12-12-graph-cost-and-meter/public-benchmark.py --output /tmp/anpm-paired-public.json
```
