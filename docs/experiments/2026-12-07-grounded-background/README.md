# What does background learning cost the requester?

We asked whether the second Inkling call used to learn a grounded graph has to delay the answer to the original question. We ran the six previous grounded cases on the RTX 4070. The two foreground arms sent byte-identical model payloads for each case, including the evidence, with prompt caching off. The control bypassed ANPM. The treatment used an empty **isolated experiment store**, generated an ordinary Inkling answer, durably handed it off and returned. Across the separate money curriculum, training used the existing personal ANPM.

## One paired observation per case

| Request | Direct Inkling | Answer plus durable handoff | Handoff alone | Background Inkling compiler | Trained ANPM repeat | Repeat route |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Price eight bags | 6.700 s | 6.621 s | 5.68 ms | 24.137 s | 0.2 ms | ANPM + quote |
| Read oven dial | 8.064 s | 8.267 s | 8.77 ms | 16.779 s | 145.6 ms | ANPM + OCR |
| Convert temperature | 6.095 s | 6.345 s | 12.96 ms | 10.186 s | 0.1 ms | ANPM only |
| Build museum page | 39.144 s | 38.568 s | 6.43 ms | 14.223 s | 182.6 ms | ANPM + OCR |
| Create ticket | 13.082 s | 12.897 s | 5.58 ms | 12.791 s | 0.3 ms | ANPM + clock |
| Read and log radio difference | 14.808 s | 14.664 s | 8.54 ms | 21.029 s | 194.9 ms | ANPM + OCR |
| **All six** | **87.894 s** | **87.362 s** | **47.96 ms** | **99.146 s** | **523.75 ms** | **6 passed, 0 Inkling positions** |

**Returning the answer.** The teacher answer was fully generated before handoff. The caller waited for an atomic journal entry before returning. The mean durable handoff was 7.99 ms. Independent output checks, any required compiler calls, graph validation and the graph checkpoint ran on the worker. Each matched arm achieved 6/6 on the task checks. Timing noise in the underlying six model calls was larger than the handoff. This small trial cannot resolve a sub-percent latency effect.

**A request arriving during learning.** The device scheduler gives already waiting foreground requests priority when the GPU becomes available. It cannot interrupt an Inkling call already running. We injected one new temperature question while the first background compiler call owned the device. It took 30.414 s overall, including 6.276 s for the actual question. The estimated wait was 24.138 s. The estimate subtracts measured service time from overall latency. Future runs additionally timestamp the device grant. This scheduler arbitrates callers using the same trainer instance.

**Neural work.** Each six-question foreground arm used 6,502 Inkling positions. The background compiler used another 10,533. Each of the six trained repeats used zero. Over the observed first and repeat passes, training plus reuse accounted for 17,035 model positions; running two comparable ordinary passes at the measured token counts would use 13,004. Savings on the repeat alone exclude the up-front acquisition cost. These counts measure positions, not per-layer arithmetic operations. The contention probe is a separate workload. Retained memory in the isolated store went from 408 to 4,488 B. Its six final checkpoints occupied 2,170 B.

## Method and artifacts

The standalone teacher and training-request order alternated by case. The six pairs formed a predeclared burst with foreground GPU priority. CPU qualification could proceed while another prompt generated. When the burst finished, queued GPU work began. Each repeat ran after all six admissions completed and was independently graded. Browser checks exercised the generated page and artifacts. Evidence collection, OCR where applicable and extracting delivered artifact files are inside repeat serving time. Independent grading is outside it. The captured values cover this server, workload and arrival pattern.

[Raw foreground answers, worker jobs, repeats and contention probe](run.json) · [Totals](totals.json) · [WSL and model environment](environment.json) · [Inkling assets](assets/inkling) · [ANPM assets](assets/anpm)

The original runner collected some source hashes at completion. Its reporting and error-handling code was revised during the run, so those hashes describe the end-of-run files. The raw timing record has been retained. The current runner fingerprints code at startup and directly timestamps future contention probes.

## Reproduce

Open **Experiments → 6 · Continual pathway training → Background learning on the six grounded tasks → Paired timings**. Select **Background learning and bypass** and run the six cases. The runner uses a dedicated store, temporarily assigns the GPU to the published multimodal server and restores the regular desktop Inkling server afterwards. The command-line equivalent starts from the Linux checkout and requires a new output directory.

```bash
ANPM_VISION_AUTO_FIT=1 bash scripts/with-article-vision.sh \
  "$HOME/.cache/anpm/viewer-browser-test/bin/python" scripts/bench-grounded-background.py \
  --output "$(mktemp -d /tmp/anpm-background.XXXXXXXX)" \
  --replay-quote docs/experiments/2026-12-07-six-supported/quote.json
```
