# Did the smaller ANPM graph actually lose?

**Sharing reduced the packed executable graph by 10 bytes.** The matched native evaluator took about 43 ns longer per two-clause request. The complete public request showed no consistent latency difference across 12 paired runs. The earlier 162,527-byte increase measured the cost of deploying a different serving stack. These outcomes describe different decisions.

## What occupies the bytes

We rebuilt the original two images from the frozen 15-pathway seed. The shared image matched the archived candidate byte for byte. Each image contains an 8-byte header and a 600-byte directory. Each of the 15 directory entries contains a 32-byte contract ID, a 4-byte offset and a 4-byte size/flags field. That directory is identical in size under either arrangement.

| Executable graph component | Local definitions | Shared definitions |
|---|---:|---:|
| Header and directory | 608 B | 608 B |
| Per-root programs, including references to shared definitions | 158 B | 130 B |
| Two shared definitions | 0 B | 18 B |
| **Graph at rest, before starting inference** | **766 B** | **756 B** |
| C++ allocator’s usable capacity for that graph when loaded | 776 B | 760 B |

The amount-lost program fell from 11 to 3 bytes. Increased-final and purchase-discount each fell from 14 to 6, and amount-remaining fell from 15 to 11. The 11 other roots kept the same payload sizes. The four callers together saved 28 bytes after encoding their references. The shared code cost 18 bytes, leaving 10 bytes saved. This graph image holds executable pathways. The portable source archive also contains canonical checkpoints, router data and teacher evidence. Its 35 files total 93,069 uncompressed content bytes. No evidence files were removed from the growing store for this test. [Byte inventory and hashes](storage.json) · [Reproduce the inventory](storage.py)

## Does it take longer to answer?

| Same 15 roots and same four compound requests | Local definitions | Shared definitions |
|---|---:|---:|
| C++ lookup of two contracts plus numerical execution, median | 229.4 ns | 272.8 ns |
| Whole warm public request, median of worker medians | 684.28 µs | 683.29 µs |
| Whole warm public request, median of worker p95s | 948.56 µs | 938.16 µs |

The native test used an independent C++ executable linked to the real Release library. Nine fresh processes verified the results and all traced transfers. The shared form took 17.8–20.3% longer across those processes for native lookup and execution. The current reader parses the helper table at each ABI lookup or run, and some instruction visits follow a reference into that table. For example, the first request computes 20 litres lost and a new volume of 220 litres. Both forms execute three arithmetic operations and perform the same cross-root transfer. The shared form also descends into a helper five times. Sharing code saves storage while the operation still has to run on this request’s inputs. Both layouts have the same 5,080-byte C++ scratch-size estimate. [Native method and code](native-method.md) · [Native samples](native-results.json)

The public test ran 3,072 timed requests per layout, using the same Python router, generation selection, lease, C++ executor, output formatting and trace recording. Every answer and logical transfer matched, with zero teacher positions. Across the paired workers, the shared layout’s median ranged from 6.48 µs faster to 5.82 µs slower, with a median paired difference of +0.67 µs. This workload establishes a native interpreter cost. It does not establish a consistent difference visible to a caller. These are warm numerical requests on one WSL machine. [Public protocol](public-protocol.md) · [Individual timings](public-results.json)

## Where the earlier 162,527 bytes came from

One historical comparison changed the **graph representation** inside the same C++ reader. Another changed **how the running application served requests**. The ordinary growing store used Python routing and a native arithmetic arena. The deployment candidate opened a versioned direct image with a Python adapter, a selector for the active generation, and reader leases. Those components support concurrent learning, replacement and rollback. Python ran on the live path in that prototype, as well as in the experiment harness.

| Historical fresh worker, after warm-up | Growing-store serving path | Direct-generation serving path | Change |
|---|---:|---:|---:|
| Traced Python allocations retained since the measurement began | 890,225 B | 1,054,168 B | +163,943 B |
| Accounted native capacities | 2,176 B | 760 B | −1,416 B |
| **Accounted live allocations** | **892,401 B** | **1,054,928 B** | **+162,527 B** |

This charge applied once to a worker. It includes code objects, classes, native function bindings and supporting data structures that stay in memory across requests. A separate diagnostic attributed about 84 kB of additional traced allocations to Python bytecode loading and about 41 kB to the direct-reader module. That diagnostic used separate processes so its figures do not reconcile line by line to the original trial. During an individual warm request a historical empty selection/lease/check context took 206 µs median. Checking the active revision protects against stale learned state and holding the lease allows an ongoing request to finish if another process switches versions. Neither activity requires a larger representation for a graph node or dendrite. [Original deployment receipt](../2026-12-12-direct-consolidation/decision.json) · [Worker allocation sites and selection timings](../2026-12-12-direct-consolidation/lease-diagnostic.json)

## How to see this in the desktop

- **Inference:** The **Tokens per second** strip sits directly below **Trace**, even with a blank trace or a new request. A dash means a measurement is pending. After an answer, **Visible answer / wall** shows comparable throughput for any route. **Inkling decode** and **Prefill** show the model’s throughput when it runs. [Empty Inference window](inference-idle-1280.png) · [Restored ANPM-only answer](inference-restored-1280.png)
- **Experiments** or **Benchmarks:** Select **17 · Direct C++ consolidation → Graph size and inference time with the same executor**. Both arms, the frozen prompts, the measurements and their scopes are available in the study. [Desktop study](desktop-study.json)
- **Training → Consolidation:** A completed new sleep receipt shows the unshared and candidate packed sizes and their sampled C++ arithmetic times alongside the serving decision. It identifies whether the candidate being shown was independently tested or was the smallest verified graph. The full-request measurements above use a dedicated paired benchmark. [Example sleep receipt on a copy](sleep-report.json)

Reproduce the native measurements with the commands in the native method above. Run the public benchmark and the byte inventory from the WSL checkout:

```bash
p=docs/experiments/2026-12-12-graph-cost-and-meter
PYTHONPATH=scripts bash scripts/dev.sh run python "$p/public-benchmark.py" --output /tmp/anpm-public-repeat.json
bash scripts/dev.sh run python "$p/storage.py"
```
