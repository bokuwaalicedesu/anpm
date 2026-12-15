# Packing the 12-pathway execution index

The frozen inputs are the same committed pathways as the [contract and receipt study](../2026-12-12-cold-evidence/README.md). We compared the growing Python store, a read-only Python dictionary and an immutable C++ snapshot. Each one maps a full contract ID to its own resident program representation and returns equivalent execution records. The production growing store continues to own admissions, synchronization and eviction. None of these measurements required Inkling inference.

## Where the oven's 171 bytes go

| CPython 3.12.16 object | Payload charged | Object or container overhead | Total charged |
|---|---:|---:|---:|
| Digest bytes | 32 B | 33 B | 65 B |
| Node stream, including graph header | 6 B | 33 B | 39 B |
| Ordered operand stream | 3 B | 33 B | 36 B |
| Four-slot resident tuple | — | 72 B | 72 B |
| **Oven entry** | **41 B** | **171 B** | **212 B** |

The tuple carries references to the legacy program slot, node stream, operand stream and qualification flag. The empty program and boolean refer to interpreter singletons. Their references are already in the tuple. The three bytes objects each cost their payload length plus 33 B in this build's `sys.getsizeof` accounting. The 212 B includes only the key, entry and its nonempty fields. The owning store’s shared index, dirty set and lock enter the 12-pathway total.

In the packed snapshot the oven contributes 40 directory bytes and 9 graph bytes. Its directory entry carries the 32-byte digest, a 4-byte payload offset and a 4-byte field for node-stream length and qualification. The next row's offset or the end of the payload bounds the remaining bytes. All pathways share the snapshot header and Python bridge.

## RAM and decoded lookup latency

| Index | Owned RAM | Contract hit p50 | Contract hit p95 | Digest hit p50 | Digest hit p95 |
|---|---:|---:|---:|---:|---:|
| Growing Python | 4,195 B | 6.2905 µs | 8.702 µs | 3.556 µs | 4.802 µs |
| Read-only Python dictionary | 3,251 B | 5.986 µs | 7.712 µs | 3.282 µs | 4.268 µs |
| Packed C++ with Python bridge | 707 B | 7.9825 µs | 11.506 µs | 5.1535 µs | 7.115 µs |

The native allocation requests **631 B** in one block: 8 B for the snapshot header, 480 B for twelve sorted directory entries, and 143 B for all executable payloads. The owning Python bridge adds 76 B in the measurement process. glibc reports 632 B usable in the native allocation, or 708 B including the bridge on this run. The primary table uses requested capacity as the closest available match to Python's owned-object accounting. Allocator bookkeeping, fragmentation, resident OS pages, shared runtime/library objects, transient construction, teacher receipts and result objects are outside these figures. The six fresh workers' individual native/bridge sizes are archived too.

The Python read-only control retains ordinary digest bytes, tuples and graph bytes in a plain dictionary. It omits LRU, dirty tracking and the writer lock. Freezing the Python container alone reduced the measured index by 944 B. C++ packing saved a further 2,544 B relative to the frozen dictionary. A live writer plus a separate read snapshot can coexist and occupy memory together. The difference between representations is a replacement comparison.

## What a lookup timed here does

Each contract lookup begins with the same already-bound Python contract, canonicalizes its content, computes SHA-256, finds its record and builds fresh Python execution fields including decoded graph, ordered program and qualification. The digest endpoint starts with an existing 64-character hex string, validates it and returns the same result. C++ goes through ctypes and copies out the packed streams to decode them. The native lookup binary-searches all 32 digest bytes. Language routing, GPU generation, executing the delivered graph, receipt I/O and UI drawing are outside these boundaries.

Six fresh WSL processes were pinned to logical CPU 4 of the Intel Core i5-14400F. Each warmed all keys, balanced the order of the three arms and timed 24 shuffled passes through the 12 contracts and IDs. Every individual lookup was checked after the timer. The primary p50 and p95 describe 1,728 public calls per arm per endpoint. All 12 known keys produced equal execution results, each of 12 distinct unknowns missed, and returned records could be mutated without changing the next lookup. The deployed Python store may search disk on a miss, so the timed table uses hits. The native snapshot also served after its source store was released. No .apm opens occurred during the separately instrumented verification of warm hits. All frozen file digests stayed identical.

The C++ snapshot saved 3,488 B (83.1%) relative to the current growing index. Its median decoded contract hit took 1.692 µs longer (26.9%) on this workload. The native public call had a higher median than both Python arms in each of the six processes. The experiment changes directory structure, loop implementation and foreign-function boundary together. It measures their combined cost.

A pilot preceded a final native adapter bounds check. A second integration pass overlapped automated tests. We published the first run against the final build after the test jobs finished, using all its samples. The membership diagnostic ran immediately afterward on the same pinned CPU.

## Membership without graph decoding

| Precomputed keys | Probes per batch | Frozen Python p50 / p95 | Packed C++ p50 / p95 |
|---|---:|---:|---:|
| 12 known IDs | 3,072 | 34.74 / 43.55 ns/key | 11.77 / 14.71 ns/key |
| 12 known and 12 unknown IDs | 6,144 | 28.61 / 38.88 ns/key | 11.64 / 13.74 ns/key |

Here both implementations answer only whether a precomputed 32-byte key exists and count the hits. Each timed call repeats a shuffled input batch 256 times. Python loops over a list of independent bytes objects with their hashes already warm. C++ binary-searches the directory and loops over a contiguous byte buffer in native code, with one ctypes call for the whole batch. Twelve misses were made by flipping the last byte of each known digest. Each arm must count exactly 3,072 hits in either workload. The reported median and p95 are over **96 batch means** per arm per case. Individual native-key tail latency was not sampled. Preparing the arrays, hashing a contract, returning the graph and decoding any fields are outside the timer. Loop implementation, key representation and boundary crossing all differ between the membership and public-call protocols.

## Reproduce in WSL

From the checkout, build the Release native library and choose an available logical CPU. The scripts extract the frozen ZIP into a temporary directory and verify its digests. Use a fresh output directory to preserve these observations.

```bash
bash scripts/dev.sh check
study=docs/experiments/2026-12-12-packed-index
out=$(mktemp -d)
bash scripts/dev.sh run python "$study/measure.py" --cpu 4 --out "$out"
bash scripts/dev.sh run python "$study/probe.py" --cpu 4 --out "$out/probe.json"
```

The raw public timing file is gzipped JSON. Its six outer arrays are fresh processes. Each block records the key permutation, arm order and individual nanosecond measurements in that order. Key indices refer to the sorted contracts in the primary results file. The membership artifact keeps individual batch durations, probe count and expected hit count. The test hardware, software, source and native library hashes are in the results. The production desktop can show each published comparison separately from its live growing-store measurement.

[Protocol](protocol.md) · [Primary results, environment and per-path timings](results.json) · [Individual observations](raw.json.gz) · [Batched membership results](probe.json) · [Public-call harness](measure.py) · [Membership harness](probe.py)

The desktop opens the comparison alongside the selected oven pathway. A separate integration check ran two real programs through both indexes. The oven and temperature graphs converted the photographed 145 °C to 293 °F through their dendrite. The compound percentage request returned 20 litres and 220 litres with matching transfers. [Desktop view](desktop.png) · [Execution results](execution.json) · [Execution verifier](verify-execution.py)
