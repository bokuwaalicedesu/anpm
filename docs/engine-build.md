# Editable Inkling inference engine

The ANPM WSL workspace builds upstream llama.cpp from C++ and CUDA source. The quantizer tested the 32K GGUF with llama.cpp b12622. The original model developer also lists llama.cpp for GGUF inference. ANPM pins commit `19bc41dbb41e858eebc269b49ccdec1f0d28880c` from that release. [Thinking Machines model card](https://huggingface.co/thinkingmachines/Inkling-2-Mini) · [32K GGUF publisher's instructions](https://huggingface.co/drofn/Inkling-2-Mini-8GB-GGUF#llamacpp-version) · [pinned upstream source](https://github.com/ggml-org/llama.cpp/tree/19bc41dbb41e858eebc269b49ccdec1f0d28880c)

## Build in Ubuntu WSL

From the project root run either command. Each builds `llama-server` and `llama-bench`, runs the server version and device probes, and executes the upstream GGUF format test. The initial checkout and CUDA component downloads require network access. Subsequent builds reuse the source, toolkit and Ninja objects.

```bash
bash scripts/dev.sh run bash scripts/setup-inkling-engine.sh cpu
bash scripts/dev.sh run bash scripts/setup-inkling-engine.sh cuda
```

Both builds use GCC/G++ 13, the locked CMake and Ninja, Release mode and AVX2/FMA/F16C. The GPU build targets the RTX 4070's SM 8.9 and uses CUDA 12.8 Update 1. The script checks NVIDIA's published SHA-256 for each component before extracting it in the Linux user directory. Download size is approximately 1.02 GB in decimal units. The WSL NVIDIA driver comes from Windows. The runtime compiles without the embedded web UI or server-side HTTPS downloads. The model evaluation uses a local GGUF and the loopback HTTP API. [NVIDIA component manifest](https://developer.download.nvidia.com/compute/cuda/redist/redistrib_12.8.1.json) · [upstream build guide at b12622](https://github.com/ggml-org/llama.cpp/blob/19bc41dbb41e858eebc269b49ccdec1f0d28880c/docs/build.md)

| Location under `~/.local/share/anpm` | Contents |
| --- | --- |
| `src/llama.cpp` | Writable shallow Git checkout of the pinned source |
| `build/llama.cpp-b12622-cpu/bin` | Native CPU executable and libraries |
| `build/llama.cpp-b12622-cuda/bin` | CUDA executable and libraries |
| `toolchains/cuda-12.8.1` | Private CUDA compiler, headers and libraries |
| `downloads` | Verified compiler component archives |

Use `ANPM_BUILD_JOBS` to bound parallelism, `ANPM_ENGINE_DIR` to select a separate source/build root, and `ANPM_CUDA_ROOT` to use an existing compatible toolkit. The setup script accepts local source edits on the pinned commit. For longer experiments with a new Git commit, use the existing build directly with `bash scripts/dev.sh run cmake --build ~/.local/share/anpm/build/llama.cpp-b12622-cuda --target llama-server --parallel 4`. Record the new commit and any unstaged diff alongside measurements. The shallow checkout makes the upstream version string report build 1. The printed commit and the pinned tag identify the source.

## Instrumentation entry points

- The text server submits batches through `llama_process(..., LLAMA_PROCESS_TYPE_DECODE, ...)`. Count requests at the server boundary and count processed batches separately at this call. One request can require many decode batches. [Server batch call](https://github.com/ggml-org/llama.cpp/blob/19bc41dbb41e858eebc269b49ccdec1f0d28880c/tools/server/server-context.cpp#L4649) · [Context dispatch](https://github.com/ggml-org/llama.cpp/blob/19bc41dbb41e858eebc269b49ccdec1f0d28880c/src/llama-context.cpp#L5137)
- `src/models/inkling2-loop.cpp` constructs the physical and repeated core visits. It carries forward block banks between passes and distinguishes logical KV slots from physical weights. A reused intermediate must account for those dependencies. The constructor describes a graph. Timing that constructor alone measures graph construction. [Loop construction](https://github.com/ggml-org/llama.cpp/blob/19bc41dbb41e858eebc269b49ccdec1f0d28880c/src/models/inkling2-loop.cpp#L76)
- `src/models/inkling2.cpp` defines the per-layer operations. GPU kernels live in `ggml/src/ggml-cuda`. For kernel timing use synchronized events or an external profiler and record the backend, batch and token count. [Per-layer graph](https://github.com/ggml-org/llama.cpp/blob/19bc41dbb41e858eebc269b49ccdec1f0d28880c/src/models/inkling2.cpp#L274)

## Local verification on 2026-12-05

The initial CPU build using `-march=native` failed when Ubuntu 20.04's GNU assembler 2.34 encountered `vpdpbusd`. The explicit AVX2 feature set compiled and linked the CPU server and benchmark. The upstream `test-gguf` test passed. The native source-built server also returned `15` for the arithmetic smoke prompt with this GGUF. [CPU inference record](experiments/2026-12-05-inkling-source-cpu.json)

WSL initially exposed the NVIDIA driver with `nvidia-smi` and had no `nvcc` on its PATH. The project-local CUDA compiler reports 12.8.93 and targets SM 8.9. A one-thread CUDA kernel compiled from source computed 19 + 23 = 42 and returned the result to the host. The CUDA assembler/linker needs the `lib64` alias in the standalone component tree. The llama.cpp backend also includes `nvml.h`, supplied by the private `cuda_nvml_dev` archive.

Both source builds produced `llama-server` and `llama-bench`. The CUDA build passed upstream `test-gguf` (1/1, 1.19 s), printed commit `19bc41d` and listed `CUDA0: NVIDIA GeForce RTX 4070`. Its final link initially failed to locate the private cuBLAS and CUDA runtime libraries. The build now embeds the toolkit library directory in its runtime search path and passes it to the executable linker for transitive dependencies. The executable resolves the project-local CUDA libraries and the WSL driver with the standard Linux loader. The source checkout was clean after verification.
