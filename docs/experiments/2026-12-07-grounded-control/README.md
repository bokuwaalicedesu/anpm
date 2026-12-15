# Six grounded requests: Inkling bypass control

How long does ordinary Inkling take on the same six inputs when ANPM is bypassed?

Control passed 6/6 in 94.216 s with 6 Inkling calls.

| Request | Inkling only with supplied inputs | Route | Checks |
| --- | ---: | --- | --- |
| Price eight bags of oats | 7.489 s | Inkling + tools | Pass |
| Read and explain an oven dial | 8.818 s | Inkling + vision | Pass |
| Convert 175 °C and explain the calculation | 6.621 s | Inkling only | Pass |
| Build a page from a museum sketch | 41.469 s | Inkling + vision | Pass |
| Create a ticket with tomorrow’s weekday in Seoul | 13.549 s | Inkling + tools | Pass |
| Read a radio panel and log the difference | 16.270 s | Inkling + vision | Pass |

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
ANPM_VISION_AUTO_FIT=1 bash scripts/with-article-vision.sh  "$HOME/.cache/anpm/viewer-browser-test/bin/python" scripts/bench-grounded-pairs.py --mode inkling-only --output "$out" --replay-quote docs/experiments/2026-12-07-grounded-control/control/quote.json
```

[Raw responses, receipts, per-request counters and grades](run.json) · [Hardware, flags and model digests](environment.json)

Control artifacts. [museum.html](control/museum.html) · [ticket.svg](control/ticket.svg) · [radio.js](control/radio.js)
