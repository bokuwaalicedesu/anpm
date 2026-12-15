# Phi-4-mini-instruct as the HTTP teacher

This experiment runs Microsoft's **Phi-4-mini-instruct** using Unsloth's pinned Q4_K_M conversion on CPU in WSL. The local inference service advertises `unsloth/Phi-4-mini-instruct-GGUF:Q4_K_M` as its only model. Both the base model and the quantization repositories declare the MIT license. [Microsoft model card](https://huggingface.co/microsoft/Phi-4-mini-instruct/blob/cfbefacb99257ffa30c83adab238a50856ac3083/README.md) · [Quantization release](https://huggingface.co/unsloth/Phi-4-mini-instruct-GGUF/tree/78eb92a46fc37e6b524df991ed9aca9bc6aa7b80)

The GGUF is **2,491,874,272 bytes**, SHA-256 `88c00229914083cd112853aab84ed51b87bdf6b9ce42f532d8c85c7c63b1730a`. The transfer took **119.42 s**. The supervisor rehashes the model before launch and uses the project's CPU-only llama.cpp b12622 build, zero GPU layers, 4,096 positions, one request slot and six decode threads. A 10% reserve applies to each measured WSL, Windows and applicable cgroup physical memory limit. [Pinned provenance](provenance.json) · [Lifecycle, exact binary and memory readings](server-lifecycle.json)

A schema-constrained HTTP completion for seven times nine returned `{"product":63}` with **17 prompt tokens, 14 completion tokens and 1,185.99 ms** wall time. The request used deterministic sampling. [Model identity](models.json) · [HTTP request, token counts and response](smoke.json)

From the Ubuntu checkout:

```bash
control=docs/experiments/2026-12-13-portable-teachers/phi/manage.sh
"$control" prepare
"$control" start
export ANPM_TEACHER_ADAPTER=http
export ANPM_TEACHER_URL=http://127.0.0.1:18870/v1
export ANPM_TEACHER_MODEL=unsloth/Phi-4-mini-instruct-GGUF:Q4_K_M
"$control" status
```

After training, `"$control" stop` checks the matching study unit and shuts it down. The GGUF resides in the Linux ANPM model cache for later runs.

On December 13 the independently verified Phi multiplication lesson joined Inkling’s exclusive-tax lesson in generation 2. Before the offline comparison, the study unit exited with code 0 and its loopback port refused a TCP connection. During the run the minimum reported available memory was 66.741% in WSL and 24.717% on Windows. [Shutdown and connection check](stopped.json)
