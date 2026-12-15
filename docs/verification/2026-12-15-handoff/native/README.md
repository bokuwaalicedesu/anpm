# Native and desktop runtime verification

This audit used commit `bd2b70b9c51d7d480cfa717cdb937aeba58a477d` on Ubuntu-20.04 WSL. The probes used disposable copies of the personal checkpoint store, a separate temporary state directory and a new network namespace with only loopback. They disabled the teacher, router training and sleep. A fixed clock of 2026-12-31 15:30 UTC puts Tokyo on January 1 before the question about tomorrow. No new pathways were taught. Both copies and the original retained the same 169 checkpoint and 68 context-link file digests throughout the comparison. [Comparison data and per-request Python calls](native-desktop-comparison.json)

## What ran

The Tk desktop dispatches through `moc_client.ask_moc`. Its Python conversation object, foreground orchestration, domain dispatch and feedback enqueue run in the desktop process. The Python `RamAdmissions` class now owns a handle to the native canonical store. A C++ race reader and a separate C++ service that accepts raw prompts both executed the admitted race lessons. The automatic router launcher still starts a Python worker and Python `drain` chooses a verifier. The automatic sleep launcher still starts a separate Python scheduler. The standalone C++ binaries provide additional entry points. A native domain implementation alone does not establish that all of a desktop request takes the native entry point. [Desktop request](../../../../scripts/path_desktop.py) · [Router and dispatch](../../../../scripts/moc_client.py) · [Learning worker](../../../../scripts/moc_router_cycle.py) · [Sleep worker](../../../../scripts/moc_auto_sleep.py)

The native dependency check covered all 18 `libanpm_*.so` files and five executables from the release build. All dynamic dependencies resolved, and none of the binaries linked libpython. The project can invoke other executables. Examples include GNU date for the calendar oracle, Tesseract for OCR, PowerShell for Windows RAM measurements, and the native supervisor's configurable child command. Dynamic linkage alone cannot identify what runs across process boundaries. The architecture diagram also labels Inkling's default port as 18767. The native transport and Python observer client both default to 18769. [Hashes and linkage checks](runtime.json) · [Transport default](../../../../src/transport_internal.hpp) · [Python observer](../../../../scripts/path_native_client.py)

## Offline parity

| Question group | Cases | Local answers on both | Deferrals on both |
| --- | ---: | ---: | ---: |
| Race target F07–F12 | 6 | 6 | 0 |
| Tokyo calendar and algebra factoring | 2 | 2 | 0 |
| Temperature | 5 | 2 | 3 |
| Inventory | 1 | 1 | 0 |
| Simple arithmetic, percentage and unrelated question | 3 | 0 | 3 |
| **Total** | **17** | **11** | **6** |

All 17 visible answers and route classifications matched. Route internals can differ. For `7 + 8`, the CLI's single-turn router abstained and the desktop's conversation path bound the request then missed its contract. Both deferred with the teacher offline. In a separate stateful C ABI trial, both systems answered three consecutive turns correctly. The requests declared eight apples, gave away three, and asked the remaining count. Each reported zero teacher positions. The comparison is a sample of serving behavior. It does not test all domains, live teacher transport, durable training or promotion by sleep. [Answers and detailed traces](native-desktop-comparison.json) · [Stateful turns](runtime.json)

**Temperature diagnosis.** “Convert 100 C to F.” bound Celsius, Fahrenheit and value-only output on both systems. The requested value-only contract was absent. The store had two separately admitted worked conversion graphs in the grounded domain. “Convert -12.5 °C to °F and show your work.” executed that graph on both routes and produced 9.5 °F. The published 175 °C example produced 347 °F. Neither route obtained those outputs from a teacher. [Requested contract digests, admitted contracts and routes](native-desktop-comparison.json)

## Two measurement findings

- **Live pathway memory is mislabeled.** On a fresh reopen, the canonical C++ store's accounting returned **429,448 B (419.38 KiB)** across 169 resident records. The live Memory tab still labels this counter “Pathway RAM (Python)” and describes Python bytes objects. The figure comes from `anpm_store_measure`, which combines recorded buffer lengths, digest bytes and native structure sizes. It is an accounting estimate and excludes allocator and whole-process overhead. The packed index has a separate lifetime and allocation. Older published studies measured the Python store that existed when they ran. [Current counter](../../../../src/store.cpp) · [Wrapper](../../../../scripts/moc_ram.py) · [Live and historical labels](../../../../scripts/moc_memory_desktop.py) · [Reopened measurement](runtime.json)
- **Native conversation elapsed time is incorrect.** On a repeated race hit, the C ABI conversation path reported a warm median of **0.0000355 ms** while elapsed wall time around that same call was **27.792 ms**. Without conversation state, it reported **28.350 ms** against **28.496 ms** of wall time. This used one warm-up and eight measured calls per mode, on the same checkpoint with the teacher disabled. `request_engine.cpp` passes a new start time to the timing function after conversation resolution has completed. The generic engine also constructs a canonical store handle per request, while the native race subsystem caches its own reader by checkpoint path. The timing samples establish the reporting error. They do not attribute the full wall time to opening the store. [All timings](runtime.json) · [Request timers and store construction](../../../../src/request_engine.cpp) · [Race reader lifetime](../../../../src/event_relations.cpp)

## Reproduce in WSL

Run these commands from the project root with the native Release targets already built.

```bash
D=docs/verification/2026-12-15-handoff/native
PYTHONPATH="$PWD/scripts" unshare -Urn bash scripts/dev.sh run python "$D/compare.py"
PYTHONPATH="$PWD/scripts" unshare -Urn bash scripts/dev.sh run python "$D/runtime.py"
```
