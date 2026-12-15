# Can ANPM save memory by calling shared numerical nodes directly?

**Decision: retain the growing ANPM.** The direct C++ executor preserved the tested behavior. The complete serving path retained **162,527 additional bytes** of measured serving allocations on this machine. Its median worker p95 was 889 µs, compared with 537 µs for ordinary serving. That met the calibrated 900 µs ceiling, although users would experience a slower tail on this workload. The memory gates rejected the candidate. The personal store has no published consolidation generation. [Decision and worker samples](decision.json)

## What the sleep pass built

The worker captured all 126 files in the growing store privately and saved 35 serving records in a portable seed. These include 15 pathways, seven certified dendrites, scope and router metadata, and the “falls below” phrase index. The seed contains the provenance embedded in those records. Request histories and the phrase-teaching journal stay in the private snapshot. The scan prioritized recent roots, previously executed certified connections, and older roots. Thirteen available request traces included six oven-to-temperature transfers. A frequently visited connection by itself did not qualify an arithmetic merge. [Snapshot manifest](input.json) · [Ranked scan and proposals](scan.json)

The structural search found a common rate fraction and a percentage amount. Three roots can call the amount helper: amount lost, increased final quantity and purchase discount. The amount-remaining pathway can use the rate fraction. Each caller supplies its own operands. Retail’s item and voucher rules and the distinction between amount lost and amount remaining stay in their original contexts. On admitted numerical pairs the new C++ executor traverses compact references directly in the immutable image, performs checked rational arithmetic and preserves logical operand and transfer IDs. The normal single-request, grounded and fallback paths continue to use their existing executors. [Physical calls decoded from every layout](topology.json) · [Native implementation](../../../src/direct.cpp)

## Three comparisons

The first experiment materialized five arrangements and ran 11 executor/layout combinations. Each configuration served 128 public arithmetic requests. The direct candidate with two independent helpers used 756 requested image bytes and 760 allocated bytes, against 766 and 776 for direct execution with local definitions. Across these tiny images the allocator rounded all helper arrangements to the same 760-byte capacity. The larger changes in serving heap include per-caller execution plans, router metadata and other serving allocations. Only the **10 requested / 16 allocated bytes** between these two direct images can be attributed to packing this layout. The numerically smallest image was the nested alternative at 752 requested bytes. [Primary study](measured-comparison.md) · [Individual trials](results.json)

| Isolated ready-to-serve executor | Accounted serving allocations | Public median | Public p95 | Median native kernel |
|---|---:|---:|---:|---:|
| Growing ANPM | 649,811 B | 426.7 µs | 543.1 µs | 0.058 µs |
| Expand the two shared definitions at lookup | 650,909 B | 431.8 µs | 536.0 µs | 0.058 µs |
| Call the same two definitions directly | 625,761 B | 412.3 µs | 608.2 µs | 0.140 µs |

The second experiment charged what the normal request entry point actually loaded to use a published generation. The frozen control stayed on the normal route and the candidate acquired a real reader lease in a disposable store. Each arm had three untraced fresh workers for latency and RSS/PSS, plus a separate traced worker for heap. “Accounted” is the change in live traced Python allocation plus measured native capacities. It excludes baseline process memory and transient native stack. The primary and deployment measurements have different preload boundaries; compare rows within each table. Both arms ran the same four numeric prompts, with zero teacher positions. The active candidate includes the cost of loading its Python modules and guarding generation access. Peak and warm-switch observations are in the receipt. [Deployment protocol](deployment-protocol.md) · [Full results](decision.json)

| Public serving mode | Accounted serving allocations | Median | p95 | PSS growth range |
|---|---:|---:|---:|---:|
| Existing ANPM | 892,401 B | 365.5 µs | 536.7 µs | 1,402,880–1,411,072 B |
| Direct C++ generation with reader lease | 1,054,928 B | 603.3 µs | 889.1 µs | 1,627,136–1,633,280 B |

A separate timing diagnostic measured the complete generation-selection context with no computation at 206.3 µs median. Pre-pinned public direct requests took 452.4 µs, versus 655.6 µs including selection. Selected metadata reads, file locking and source epoch checks run on the request thread. The bytecode loader and native binding module accounted for most of the extra traced Python allocations by allocation site. No teaching or checkpoint writes ran on those timed hits. [Diagnostic and attribution limits](generation-lifecycle.md#where-time-went-in-a-warm-public-request) · [Raw diagnostic](lease-diagnostic.json)

The third experiment retired clean RAM copies covered by the same validated arena. It compared every resident record against its SSD checkpoint before release and skipped dirty, missing, damaged or conflicting records. On the isolated sample all 15 were eligible, and their canonical RAM index charge fell from 4,915 to 408 bytes. A nested image then used 760 allocator bytes plus 252 bytes of measured image-wrapper objects, with 5,080 bytes of fixed native working arrays during execution. The four numerical requests did not repopulate the retired canonical copies. The original 7,324 checkpoint bytes and all 15 durable records were recoverable. This experiment measures a cache-retirement policy on the isolated store. It is separate from the deployment gate for the selected independent-helper candidate. [Release trial](replacement.json) · [Retirement tests](retirement-tests.log)

## Behavioral and recovery evidence

- All **33** sealed checks passed on the selected direct layout, including changed numbers, arbitrary-precision range behavior, missing contracts, the learned comparison at equality, clarifications, and the precise teacher payload on full and partial fallback. The two real control calls consumed 1,226 Inkling positions. Candidates replayed the same responses after checking the outgoing requests. The deterministic search used zero additional teacher positions. [Scored checks and receipts](results.json)
- The first harness reported 32/33. Both versions produced 70 and 60 litres, learned the missing increase pathway, and sent precisely the same unresolved clause to Inkling. The byte comparison also included the per-event validation UTC. A second check compared every executable and provenance field and separately accounted for the two validation times. [Preserved first run](pilot.json) · [Recheck method](verify-pilot.py)
- Fresh deployment checks returned 30 and 270 litres on a new pair and 399 °F, three bags and USD 7.77 at equality. The numeric trace and zero teacher work matched before and after activation, including after starting a fresh worker. The baseline and C++ image also replayed from the portable seed with Inkling unreachable. [Portable replay](portable-replay.log) · [Frozen architecture replay](frozen-replay.log)
- The generation manager validates a qualifying receipt, restores and checks every logical program, syncs immutable image and evidence files, then switches the head atomically. Reader leases allow old calls to finish. Tests exercised rollback, interrupted publication, concurrent learning, stale source detection, corruption, the 10% RAM reserve and deferred reclamation. Only unreachable generation images are removed. The lifecycle drill used an explicitly synthetic performance qualification on a separate disposable store; the deployment gate used real measurements. [Lifecycle and commands](generation-lifecycle.md) · [Crash, concurrency and guard tests](generation-tests.log)

## Inspect or reproduce

In the WSLg desktop open **Experiments → 17 · Direct C++ consolidation → Compare layouts**. Select a deployment or layout row to inspect which roots call which shared helper, then open **Measurements and decision**. The **Pipeline → Consolidation** diagram shows where selection, publication and reader leases enter the architecture. [Desktop comparison](desktop-layouts.png) · [Decision inspector](desktop-decision.png) · [Pipeline diagram](../2026-12-12-prompt-flow/consolidation.svg)

Run from the Ubuntu-20.04 checkout. The offline replay uses the recorded seed and executes two local routes with the teacher endpoint unavailable. The complete primary rerun uses the local Inkling observer for two real fallback controls. Timing variations can select a different layout in a new run. A failed deployment gate is an expected outcome.

```bash
study=docs/experiments/2026-12-12-direct-consolidation
bash scripts/dev.sh check
bash scripts/dev.sh run python "$study/replay.py"
work=$(mktemp -d)
mkdir "$work/store"
tar -xzf "$study/serving-seed.tar.gz" -C "$work/store"
bash scripts/dev.sh run python "$study/study.py" --cpu 2 --store "$work/store" --output "$work/results.json"
bash scripts/dev.sh run python "$study/deployment.py" --cpu 2 --store "$work/store" --primary "$work/results.json" --output "$work/decision.json"
bash scripts/dev.sh run python "$study/replacement.py" --store "$work/store" --output "$work/replacement.json"
```

The next measurement worth making is the cost of generation selection after moving active-generation validation and pinning into a long-lived native reader. Any improvement would need the same stale-state, concurrent-learning, crash and rollback tests. Today's measurements apply to this store size, request mix, implementation, allocator and WSL machine.

## Verification

The full suite passed 329 Python tests and all seven CTests in both Release and ASan/UBSan. The first full run exposed a snapshot race on a same-size write with restored modification time. Capture now compares each copied file's digest with its source and repeats the inventory check. A new full capture matched the original study generation and all portable record hashes. An inspection after the experiment found the same source identity in the personal store, revision zero and no active generation. [Python suite](unittest.log) · [Release](ctest-release.log) · [ASan/UBSan](ctest-sanitize.log) · [Personal store head](personal-head.json)
