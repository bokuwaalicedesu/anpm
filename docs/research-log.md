# ANPM research log

## 2026-12-05 · Research question and local baseline

**Owner's hypothesis.** Repeated neural inference may expose computations that a local system can validate once, represent numerically, connect to other procedures, and execute again on new bindings. The quantity of interest is the neural work avoided over a workload at a specified correctness level, including the cost of learning, routing, and fallback. The owner's original wording and open questions are preserved in the [handover](HANDOVER.md).

**Today's decision.** Establish the model and its unmodified inference engine before implementing a pathway. Use the same weights, vocabulary, chat template and engine revision for the neural control and hybrid experiment. The local artifact is drofn's 32K-target GGUF for Inkling 2 Mini. Use upstream llama.cpp b12622 as the control and put experimental changes on a separate local branch. [Engine selection and sources](engine-research.md)

**Inventory.** The host reports an Intel Core i5-14400F, 10 physical cores, 16 logical processors and 34,138,931,200 bytes of RAM. Ubuntu 20.04.6 under WSL2 reports 16,267,456 KiB of RAM and kernel 6.6.87.2-microsoft-standard-WSL2. The GeForce RTX 4070 reports 12,282 MiB total and NVIDIA driver 621.24. Device-wide VRAM usage can include Windows display processes. All active sources, inference runs, build outputs and research notes now live on Linux ext4.

**Checkpoint provenance.** Verified SHA-256 of the entire 7,324,162,368-byte local file against the quantizer's artifact record. It is available under `~/.local/share/anpm/models/Inkling-2-Mini-8GB-32K.gguf` via a hard link to the pre-existing weights. Treat the shared inode as immutable. Verify the digest before publishing measurements. [Artifact identity](engine-research.md)

**Development baseline.** ANPM code uses C++20 with GCC 13.1.0. The engine retains its upstream C++ settings. Python 3.12.16, CMake 3.31.10, Ninja 1.13.0 and NumPy 2.2.6 form the locked experiment environment. Both release and ASan/UBSan debug configurations passed an end-to-end binary fixture check: C++ emitted five explicitly little-endian uint32 values and NumPy recovered all five. The check exercises process invocation, tool discovery, serialization and decoding.

**A toolchain issue worth preserving.** In 20 starts of a position-independent GCC sanitizer test executable on this WSL host, four exceeded a 0.75 s timeout. The same source and sanitizer settings with a fixed-address executable completed 20/20. The debug sanitizer build now requests those linker settings for Linux/GNU executables. The optimized measurement build keeps the toolchain defaults. The observations identify a reproducible workaround; the underlying sanitizer startup cause remains open.

**Measurement hygiene.** An early probe sent one 12-token request using another local application's configured authentication. It returned no visible answer. The operator subsequently stopped that workload. Exclude the probe from ANPM measurements. Run model checks through an ANPM-owned loopback process and preserve the exact runtime identity with each result.

**Next experiment.** Use a date-to-weather procedure with a fixed reference clock, held-out dates and locations, and explicit negative requests. A changed date must produce a fresh value after a process restart. Count actual teacher calls and prompt/decode tokens at the fallback boundary. Report incorrect fast hits and correct fallback abstentions separately. Investigate tensor reuse only after an unmodified control and a procedural baseline exist. [Research context and proposed comparisons](research-context.md)

For each new experiment, append the date, testable claim, control, versions, workload, measured outcome, known confounders and decision. Keep raw evidence in `docs/experiments/`. Label observations from a publisher separately from results measured here.

## 2026-12-05 · Bringing up the local engine

Built a dedicated CPU server from the pinned source in WSL. It loaded the verified GGUF and returned the independently expected answer `15`. The request used 26 prompt tokens and generated 81 tokens for the two-character visible answer. This is an immediate reason to measure actual backend token counters alongside response length. A CUDA source build was in progress on the host during the CPU run, so its wall time is a smoke observation. [CPU smoke evidence](experiments/2026-12-05-inkling-source-cpu.json)

An isolated packaged CUDA build at the same upstream revision also decoded the GGUF. Its 2,048-context run reported 49/49 eligible layers offloaded, 6,738.82 MiB of model buffers on CUDA and 234.65 MiB of CPU-mapped model buffers. Runtime layer-placement counts and physical transformer-layer counts have different meanings in the looped architecture. The earlier partial-offload trial produced a correct answer but did not capture the runtime's layer count; its thread and context settings also differed. [Full-placement record](experiments/2026-12-05-inkling-packaged-cuda-full.json) · [Earlier trial](experiments/2026-12-05-inkling-packaged-cuda.json)

### Source-built GPU control

The CPU and CUDA builds used the same clean upstream source checkout. Both builds passed the upstream GGUF test. The source-built CUDA server then passed a single arithmetic check and three tokenizer byte round trips. Its logs confirm `inkling2_loop`, full offload of 49/49 eligible layers and enabled FlashAttention. [Source-build record](engine-build.md) · [CUDA inference, token IDs and memory evidence](experiments/2026-12-05-inkling-source-cuda.json)

| Locally measured quantity | Result |
| --- | ---: |
| Fresh process start to healthy HTTP endpoint | 2.965 s |
| First HTTP request, 26 prompt and 81 generated tokens, no cached prompt tokens | 1.806 s |
| Peak host resident memory of the CUDA server process, reported by Linux | 7,550,112 KiB |
| Whole-device GPU memory used before loading / after the request / after shutdown | 1,618 / 8,914 / 1,618 MiB |
| Native 128-token prompt-processing rate, five repetitions, mean ± sample SD | 256.76 ± 6.16 tokens/s |
| Native 32-token generation rate, five repetitions, mean ± sample SD | 42.48 ± 1.20 tokens/s |

The chat timings include HTTP and use F16 KV at a configured 2,048-token context. The native benchmark runs separate synthetic prefill and decode cases with Q8_0 KV, warmup enabled, and four host threads. Its process peaked at 7,547,404 KiB RSS. Raw repetitions, arguments, source revision, and binary and library hashes are preserved. The OS file cache was allowed to persist between runs. The GPU numbers are device-wide samples at stated points. They do not quantify a per-process VRAM peak. [Native benchmark evidence](experiments/2026-12-05-inkling-native-bench.json)

**Stopping point.** The operator requested a step-by-step research discussion after setup. The local checkpoint is verified, the upstream engine source is clean, and the GPU was released after the tests. The pathway engine, its admission policy and any claim of avoided neural computation remain future work.
