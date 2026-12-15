# Local Qwen HTTP teacher

Historical, superseded acquisition attempt. The owner discontinued this model on December 13. It contributed zero admitted lessons, and its service was stopped. The mixed-teacher study uses Microsoft Phi-4-mini. [Active experimental teacher](../phi/README.md)


A separate Ubuntu WSL process serves **Qwen2.5-1.5B-Instruct Q4_K_M** on `127.0.0.1:18870`. The preinstalled 1,117,320,736-byte GGUF matched the publisher's SHA-256, `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`. We linked the verified file into the ANPM model directory without copying another gigabyte. The server reads this file. Its advertised model ID is `Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M`. The pinned model repository declares Apache-2.0. [Qwen release](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9) · [Resolved publisher metadata](provenance.json)

The CPU build of llama.cpp b12622 has CUDA disabled. The service uses six decode threads, eight batch threads, one request slot, a 4,096-position context and zero GPU layers. A separate supervisor samples WSL, Windows and applicable cgroup physical headroom and stops its own process on a reserve breach. The reserve is 10% in each measured scope. The unit name is `anpm-portability-qwen-18870`. [Actual command, executable hash and memory readings](server-lifecycle.json)

The native HTTP server reported the expected model ID from `GET /v1/models`. A greedy uncached `POST /v1/chat/completions` for seven times nine returned **63**, with **41 prompt tokens and 3 completion tokens in 264.61 ms** end to end. This is a transport smoke test. [Model list](models.json) · [Request and response](smoke.json)

This teacher was withdrawn from the active experiment. The recorded service exited with code 0 and the loopback listener closed. The archived observations are historical. [Stop receipt](stopped.json) · [Replacement model](../phi/provenance.json)
