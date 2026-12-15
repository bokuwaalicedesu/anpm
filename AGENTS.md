# Working on ANPM

Develop, run experiments and maintain research notes in this Ubuntu WSL2 repository. The owner chose Inkling 2 Mini's 8GB-32K GGUF on the RTX 4070. The control engine is the pinned upstream llama.cpp revision in docs/engine-research.md. Keep its identity distinguishable from experimental engine revisions.

Append substantive hypotheses, decisions, source references, measurements and failed experiments to docs/research-log.md as work progresses. Preserve raw experiment results and reproducible commands for later dissertation use. Identify which results were measured locally, which were published elsewhere, and which claims remain hypotheses.

Use the README commands for the Python and C++ environment. Keep weights, compiler components and build outputs in the documented Linux data and cache directories. The user wants actual correctness, latency, memory and avoided neural computation measured on the same workload as the control.

## Production implementation language

Implement all production ANPM logic in C++. This includes the growing in-memory store and its durable checkpoint/restore path, learned records and dendrites, request routing and clause binding, execution and answer selection, fallback and teacher orchestration, validation and admission, automatic training, and sleep/consolidation. The frozen base model may run in its own inference engine or be called through the configured teacher transport. The ANPM side of the production transport and teaching lifecycle belongs in C++.

Use Python for desktop presentation and for explicitly identified research tooling such as experiment drivers, fixtures, graders, parity comparators and performance measurement. A UI or test may call a native interface and render its results. Keep route decisions, storage interpretation, semantic validation, numerical or textual execution and generation selection on the C++ side of a production interface. A missing native implementation or unavailable library must be surfaced honestly. Claims of native execution require evidence for the selected path, including a test that disables the prior Python implementation. Keep remaining Python runtime dependencies visible in the implementation-language inventory until their C++ replacements serve the normal application entry points.

When migrating an existing subsystem, preserve compatibility with older checkpoints, support concurrent learning and serving, test restart and interrupted writes where applicable, rerun negative controls and compare outputs with the prior implementation. Measure memory lifetime and serving latency through actual entry points. [Implementation inventory](docs/implementation-language.md)
