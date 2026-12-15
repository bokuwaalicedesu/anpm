# Graph storage and the cost of executing a shared definition

The 15-root graph with two reusable definitions occupies **756 bytes**, down from **766 bytes** for the same graph with all calculations encoded locally. The serving image is a single C++ allocation. On this host its usable allocation fell from **776 to 760 bytes**. The same C++ interpreter took **229.4 ns** per two-clause request for the local form and **272.8 ns** for the shared form, including two contract lookups and numerical evaluation. [Raw paired samples, executable identities and compiled inputs](native-results.json)

## Static graph accounting

| Bytes in the complete packed image | Local | Shared |
|---|---:|---:|
| Image header | 8 | 8 |
| Directory with 15 contract IDs, offsets and flags | 600 | 600 |
| Root programs, including caller references | 158 | 130 |
| Shared definitions | 0 | 18 |
| **Total** | **766** | **756** |

Moving repeated fragments out of the root programs recovered 28 bytes, after paying for their four compact caller references. The two definitions cost 18 bytes. The net saving is 10 bytes or 1.31% of the image. The directory and its lookup information already count in both totals. The images exclude canonical recovery records, teacher receipts, executable code and request scratch. Those resources serve different purposes. [Historical topology and charge attribution](../2026-12-12-direct-consolidation/topology.json)

Both layouts report the same **5,080 B** for the sizes of C++ interpreter working structures. This is an implementation estimate for temporary work, which is reusable on subsequent requests. It excludes compiler-generated stack overhead and the caller’s event buffers. The source defines these arrays at a fixed maximum capacity. The 5,080 bytes do not accumulate in the graph with each answer or each new shared reference. [Native interpreter and accounting](../../../src/direct.cpp)

## Native inference time

Each row of the benchmark exercises two ready contract IDs and their bound numerical inputs. The inputs are the four compound requests from the earlier WSL experiment, covering eight answers. Two requests carry a certified value transfer between roots. Units, fractions, slot order, wire guards and required output order are identical across the two layouts. The checks compare all emitted node identities, operand transfers, reduced rational values, trace counts and arithmetic counts. All eight outputs matched the independent arithmetic expectations. [Original four prompts](../2026-12-12-direct-consolidation/workload.json) · [Benchmark protocol](native-protocol.md)

| Timed work per two-clause request | Local | Shared | Paired median increase |
|---|---:|---:|---:|
| Two key lookups and native execution with trace | 229.4 ns | 272.8 ns | 18.8% |
| Two key lookups alone | 58.7 ns | 82.5 ns | 40.4% |
| Execution with contract rows already bound | 168.1 ns | 182.6 ns | 8.2% |

Each number in the two timing columns is the median of nine worker medians. Each worker median summarizes 21 block averages. Each block contains 2,048 two-clause requests, and each pair uses the same order of prompt inputs in both arms. The paired percentages use the within-block ratio. The combined-boundary median increases ranged from 17.8% to 20.3% across the nine processes. The rows come from separately timed loops. Each block includes the same small C++ harness loop and result-consumption cost in both arms. Power state and WSL scheduling can affect absolute timings. This measures steady-state numerical service on hot images. Language routing, model inference, rendering, checkpointing and generation selection lie outside this boundary. [Compiled benchmark driver](graph-latency.cpp) · [Actual run](native-run.log)

### Why the native interpreter took more time

Consider the first pair, 10% lost from 200 litres and a 10% increase on 200 litres. Both layouts transfer the already computed percentage amount between their two calls. They emit the same seven visits, execute the same three arithmetic operations, and return **20 and 220 litres** in the user's requested order. In the local encoding the interpreter finds instructions inside the root. In the shared encoding it follows a reference to the helper bank to locate some of the same instructions. It recorded five descents into helpers for this pair. The other three requests registered eight, five and ten descents respectively.

The current ABI also constructs a lightweight view of the packed image each time it looks up a contract or starts an execution. When the image contains a helper bank, that construction parses and checks the helper definitions. The additional work repeats even though the loaded bytes are immutable. The benchmark measures that cost together with lookup or execution. It does not isolate the time attributable to each individual parse, indirection or CPU cache access. The measured increase therefore characterizes this interpreter and these tiny warm graphs. A reader that validates once and retains ready helper views would need its own packed-byte, resident-memory and latency measurements. [Image parsing and helper resolution](../../../src/direct.cpp)

## Reproduce in the WSL checkout

A Python preparation process restores the authenticated seed in a temporary directory, verifies the two packed SHA-256 identities, and invokes the existing bind and schedule functions. Independent C++ worker executables link the Release serving library, validate both layouts, and do all timed work. Each worker pins to WSL CPU 2, warms each arm, and alternates which image goes first. No teacher connection is needed. The executable returns nonzero for an invalid lookup, differing trace or incorrect arithmetic answer. The report records compiler, CPU, kernel, input and library fingerprints.

```bash
cd ~/projects/anpm
bash scripts/dev.sh check
study=docs/experiments/2026-12-12-graph-cost-and-meter
PYTHONPATH=scripts bash scripts/dev.sh run python "$study/measure-native.py" --smoke --output /tmp/anpm-graph-layout-smoke.json
PYTHONPATH=scripts bash scripts/dev.sh run python "$study/measure-native.py" --output /tmp/anpm-graph-layout-repeat.json
```
