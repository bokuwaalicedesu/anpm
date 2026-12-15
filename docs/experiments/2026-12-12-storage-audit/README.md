# What does the desktop keep in memory for one pair of percentage questions?

The percentage executor holds a C++ plan and caches Python objects for interpreting its traces and validating transfers between pathways. We compared the original wrapper against the revision that keys plans by arena handles, uses packed graph identities, and keeps only the operation mask and output index needed to interpret each trace. Both arms load the same checkpoints and the same C++ shared library.

## Saved oven example

The oven inspector provides a separate illustration of the checkpoint format. The personal store's `explain_dual_scale` checkpoint has SHA-256 verified framing and the following exact byte counts.

| Field | Bytes | Encoding |
|---|---:|---|
| Record header | 28 | Magic and five field lengths |
| Pathway contract | 102 | UTF-8-compatible canonical ASCII JSON |
| Stored operation-name list | 0 | Displayed labels are decoded from opcodes |
| Teacher evidence | 184 | One marker byte followed by zlib-compressed JSON. Decompression yields 231 bytes |
| Graph header and instructions | 6 | `81 03` records grounded schema, one-byte indices and the output index. The opcodes are `05 06 07 08` |
| Ordered operands | 3 | `00 01 02` identify earlier results used by the three consumers |
| Integrity checksum | 32 | SHA-256 |
| **Total checkpoint** | **355** | **9 bytes for the executable graph including its header** |

On Python 3.12.16 the store charged 572 bytes to retain this record, including its key and Python containers. The store adds the size of its shared index separately. All 12 pathway files on this host total 5,968 bytes. The executable node and operand streams account for 143 bytes of that total. These counts exclude dendrite certificates.

## Results on the saved percentage pair

| Measurement | Before | After |
|---|---:|---:|
| Python allocations released by evicting the two measured caches | 18,477 B | 12,627 B |
| Native arena used / reserved | 215 / 1,440 B | 215 / 1,440 B |
| Native plan used / reserved | 240 / 240 B | 240 / 240 B |
| Complete hot calculation, median of block medians | 353.093 µs | 349.361 µs |

Each of eight process pairs released 5,850 fewer Python bytes after the change, a 31.7% reduction on this workload. The after version finished faster in three of eight pairs. The paired changes in block medians ranged from 26.141 µs faster to 25.305 µs slower, with a median of 4.026 µs slower. These observations establish a memory saving. The latency difference varied in sign across pairs.

All 1,024 timed requests in each arm produced identical trace content. The results were 20 litres lost and a new volume of 220 litres, with one 20-litre transfer between the two pathways. All 19 checkpoint and certificate digests, the four imported modules per arm, and the desktop evaluator source remained stable over the measurement. [Raw samples, trace, machine details and hashes](paired.json)

## Measurement protocol

Each fresh Python 3.12 worker executes the same prompt through the hot desktop evaluation function. It requests the amount lost from 200 litres at 10% and the new volume after a 10% increase from 200 litres. This binds two teacher-qualified pathways and crosses one certified dendrite. The measured boundary includes splitting and binding the prompt, qualification and link checks, scheduling, calling the native executor, reconstructing the trace, and formatting the answer. UI drawing, model inference and lesson admission fall outside this boundary.

For memory, each worker first warms the library and common caches. It evicts its resident store plan and clears the numerical verification LRU. It then enables Python's allocation tracer, executes one request, releases the result, collects garbage and takes a snapshot. It evicts those two caches again, collects and takes a second snapshot. The difference counts net live Python allocations released, excluding the measurement script and tracemalloc's own file. This is a bounded measurement for one linked pair. C++ allocation counters are reported separately. The pathway store and other warm caches stay resident in both snapshots. Process RSS, UI memory and the in-memory representations of the whole personal archive are outside this measurement.

Timing uses 20 untimed warmups followed by 128 requests with tracing disabled and normal garbage collection. After every timed call, the worker checks that its whole output equals the reference, including arithmetic traces and the value and identity of the dendrite transfer. Eight fresh process pairs run in alternating before/after and after/before order on one pinned WSL logical CPU. Report the median of the eight within-process medians. The 12 pathway, six certificate and one active-set file digests are checked at the beginning and end of the study. The worker never calls admission, training or the model.

## Reproduction

Run in the Ubuntu checkout and select the existing Release arena library and project Python environment. The reverse patch reconstructs the four baseline module versions from the measured checkout. The result file records source hashes for checking a future reproduction.

```bash
study=docs/experiments/2026-12-12-storage-audit
baseline=$(mktemp -d)
for name in moc_native_arena moc_dendrite_numeric moc_graph_codec moc_ram; do
    cp "scripts/$name.py" "$baseline/"
done
patch -d "$baseline" -p0 -R < "$study/wrapper.patch"
checkout=$(printf %s "$PWD" | sha256sum | cut -c1-12)
state="${ANPM_STATE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/anpm/$checkout}"
"$state/venv/bin/python" "$study/measure.py" --baseline "$baseline" \
    --library "$state/build-Release/libanpm_arena.so" --output /tmp/anpm-storage-run.json
```
