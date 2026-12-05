# Working on ANPM

Develop, run experiments and maintain research notes in this Ubuntu WSL2 repository. The owner chose Inkling 2 Mini's 8GB-32K GGUF on the RTX 4070. The control engine is the pinned upstream llama.cpp revision in docs/engine-research.md. Keep its identity distinguishable from experimental engine revisions.

Append substantive hypotheses, decisions, source references, measurements and failed experiments to docs/research-log.md as work progresses. Preserve raw experiment results and reproducible commands for later dissertation use. Identify which results were measured locally, which were published elsewhere, and which claims remain hypotheses.

Use the README commands for the Python and C++ environment. Keep weights, compiler components and build outputs in the documented Linux data and cache directories. The user wants actual correctness, latency, memory and avoided neural computation measured on the same workload as the control.
