# Retrying both six-question percentage panels with the available context

These twelve requests ran on **Inkling only**. Both arms used the ordinary model. The earlier observations came from the matched study with a 1,024 output-token cap. The follow-up gave the server and each request a generation limit of −1, allowing generation up to EOS or remaining context. The one-slot WSL CUDA launcher automatically fitted **63,232 context tokens** for the GGUF and multimodal projector on the RTX 4070. Input and output share this window.

| Panel | Earlier Inkling only | Full-context Inkling only | Time, earlier / full context |
| --- | ---: | ---: | ---: |
| Six known percentage requests | 6/6 | 6/6 | 42.52 s / 55.44 s |
| Six fresh percentage requests | 5/6 | 6/6 | 48.29 s / 98.60 s |

Each score checks the leading numerical result and unit with a completed generation. On T4 the earlier response reached the cap without visible text. The full-context response used 3,530 output tokens and 66.89 s. It gave the intended **136 litres** and also discussed **104 litres** under an alternative assumption. All twelve model-visible prompt-text hashes matched the earlier trial. Both arms used the same checkpoint. The server build, KV-cache precision, context and batch settings also differed, so the two arms cannot isolate the latency effect of increasing the cap.

A second check applied the existing strict two-line teacher equation validator. It accepted all six known answers and four fresh answers. T4 contained explanatory prose and an alternative. T5 gave the right result but included a unit inside the left-hand arithmetic expression. A passing numerical answer has a different admission requirement from an equation the prototype can compile.

To reproduce the full-context arm, run the following command from the WSL checkout with a fresh output directory. The wrapper borrows the GPU for the study, checks the server identity, and restores the previously running native inference service afterwards.

```bash
ANPM_VISION_AUTO_FIT=1 bash scripts/with-article-vision.sh bash scripts/dev.sh run python scripts/bench-percentage-budget.py --output /tmp/anpm-percentage-budget-new
```

[Per-case answers, timings, stopping conditions and checks](percentage-budget.json)
