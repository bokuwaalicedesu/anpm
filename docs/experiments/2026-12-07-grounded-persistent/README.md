# Six grounded requests: growing persistent ANPM

Which requests can the existing durable ANPM answer using its currently admitted paths?

Persistent passed 6/6 in 547.090 ms with 0 Inkling calls.

| Request | Growing ANPM | Route | Checks |
| --- | ---: | --- | --- |
| Price eight bags of oats | 0.425 ms | ANPM + retail quote | Pass |
| Read and explain an oven dial | 157.671 ms | ANPM + OCR | Pass |
| Convert 175 °C and explain the calculation | 0.173 ms | ANPM only | Pass |
| Build a page from a museum sketch | 188.140 ms | ANPM + OCR | Pass |
| Create a ticket with tomorrow’s weekday in Seoul | 0.565 ms | ANPM + clock | Pass |
| Read a radio panel and log the difference | 200.117 ms | ANPM + OCR | Pass |

## Direct Inkling control

Each matched case uses the same model, request payload and evidence. The bypass makes one answering call.

| Request | Direct Inkling | Measured first or persistent pass | Measured repeat |
| --- | ---: | ---: | ---: |
| Price eight bags of oats | 7.489 s | 0.425 ms | Single pass |
| Read and explain an oven dial | 8.818 s | 157.671 ms | Single pass |
| Convert 175 °C and explain the calculation | 6.621 s | 0.173 ms | Single pass |
| Build a page from a museum sketch | 41.469 s | 188.140 ms | Single pass |
| Create a ticket with tomorrow’s weekday in Seoul | 13.549 s | 0.565 ms | Single pass |
| Read a radio panel and log the difference | 16.270 s | 200.117 ms | Single pass |

[Matched bypass receipts](../2026-12-07-grounded-control/run.json)

## Persistent store observations

| Request | Paths after request | RAM after | Checkpoint bytes after | Answering Inkling time | Graph proposal time | Accepted instructions |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Price eight bags of oats | 7 | 5,478 B | 2,911 B | 0.000 ms | 0.000 ms | No new graph |
| Read and explain an oven dial | 7 | 5,478 B | 2,911 B | 0.000 ms | 0.000 ms | No new graph |
| Convert 175 °C and explain the calculation | 7 | 5,478 B | 2,911 B | 0.000 ms | 0.000 ms | No new graph |
| Build a page from a museum sketch | 7 | 5,478 B | 2,911 B | 0.000 ms | 0.000 ms | No new graph |
| Create a ticket with tomorrow’s weekday in Seoul | 7 | 5,478 B | 2,911 B | 0.000 ms | 0.000 ms | No new graph |
| Read a radio panel and log the difference | 7 | 5,478 B | 2,911 B | 0.000 ms | 0.000 ms | No new graph |

The store began with 7 resident contracts using 5,478 B and ended at 5,478 B retained, with 2,911 B of durable checkpoint files. Disk totals exclude standalone research receipts, screenshots and grading artifacts. [Snapshot, operation graph and teacher evidence](learned-graph.json)

## Method and reproduction

**Questions.** Use the six original prompts verbatim and in their published order. Both passes use the same PNGs, numeric inputs and frozen calendar instant. The quote receipt and timestamp appear in each pass.

**Teacher.** Inkling 2 Mini runs on a single RTX 4070 through pinned upstream llama.cpp with the vision projector, seed 42, temperature zero, prompt caching disabled and all remaining context available.

**Checks.** Check numerical results, source attribution, temperature units, rendered SVG text, working offline museum controls and a working radio logger on original and changed operands. The independent artifact grader runs in offline sandboxed Chromium.

**Timing.** One sample per case and arm. Times use a monotonic clock. They include evidence preparation, routing where enabled, the model or graph and artifact delivery. Misses also include the qualification and checkpointing needed to learn. Independent post-delivery scoring of a hit or bypass is recorded separately.

The installed GPU server fitted 63,232 positions. This run used pinned receipt. The calendar reference was 2026-12-07T12:00:00+00:00. Model startup, fixture drawing, environment hashing and report I/O are outside request timers.

The six task families and their typed operation vocabulary are engineered and known to the evaluator. Each image is a synthetic, legible, labelled fixture. This trial measures constrained transfer on those inputs. OCR is additional CPU inference. Zero Inkling tokens measures avoided Inkling work, not the FLOPs of the whole system.

Run from the Linux checkout using a fresh directory. The output quote file is reusable to pin evidence. Omit the quote option to get a new vendor observation on each pass.

```bash
out=$(mktemp -d /tmp/anpm-grounded-six.XXXXXXXX)
ANPM_VISION_AUTO_FIT=1 bash scripts/with-article-vision.sh  "$HOME/.cache/anpm/viewer-browser-test/bin/python" scripts/bench-grounded-pairs.py --mode persistent --output "$out" --replay-quote docs/experiments/2026-12-07-grounded-persistent/persistent/quote.json
```

[Raw responses, receipts, per-request counters and grades](run.json) · [Hardware, flags and model digests](environment.json)

Persistent artifacts. [museum.html](persistent/museum.html) · [ticket.svg](persistent/ticket.svg) · [radio.js](persistent/radio.js)
