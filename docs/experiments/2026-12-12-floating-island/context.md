# Native capacity for the floating-island experiment

The archived request had 210 prompt positions and sampled exactly 1,728 positions before the configured output limit stopped the teacher. The desktop was connected to the 2,048-position observer. Its 128-token server prediction default did not explain the miss because the request explicitly requested 1,728. The decoded-position counter excludes the final sampled position.

A clean restart doubled the personal Inkling observer's one serving slot from 2,048 to 4,096. The model file, build, GPU offload, f16 K/V, recurrent configuration and thread/slot counts were held constant. Comparing the actual llama.cpp allocations:

| GPU buffers (MiB) | 2,048 positions | 4,096 positions |
| --- | ---: | ---: |
| Model | 6,738.82 | 6,738.82 |
| KV caches combined | 264.00 | 328.00 |
| Recurrent state | 3.66 | 3.66 |
| Compute | 8.92 | 18.11 |

The observed increase in these GPU buffers was 73.19 MiB. Device-wide free VRAM measured 3,072 MiB on the old, previously used server, and 3,156 MiB immediately after bringing up the new server. These machine-wide samples include time-varying use by other processes. WSL had over 12 GiB available at both measurement points. [Before configuration and system counters](context-before.json) · [After configuration and system counters](context-after.json) · [Old buffer allocations](context-old-startup.log) · [New buffer allocations](context-startup.log)

`bash scripts/launch-path-desktop.sh --server-only` now starts the 4,096-position personal native observer on port 18769. An already running server keeps its own configuration. The `/props` endpoint reports the effective `default_generation_settings.n_ctx`. Explicit `--ctx-size` overrides the launcher default. A plain, non-observer serving process still defaults to 2,048, and a smoke run to 512. The restart port check opens a temporary loopback listener with address reuse, allowing connections that have just closed to complete their TCP lifetime. Active listeners continue to block startup. [Launcher checks](native-launch-tests.log)

For another measurement, run `python3 docs/experiments/2026-12-12-floating-island/measure-context.py <new-receipt.json>` from the WSL checkout. The measurement reads server metadata, health, WSL memory and NVIDIA device counters without asking the model for an answer.
