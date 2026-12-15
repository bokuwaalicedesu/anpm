# Six grounded requests: first encounter and reuse

What can an empty ANPM learn from six supported Inkling answers, and which repeats can it execute?

First passed 6/6 in 201.446 s with 12 Inkling calls. Second passed 6/6 in 570.953 ms with 0 Inkling calls.

| Request | First, teaching | Second, reuse | Second route | What happened |
| --- | ---: | ---: | --- | --- |
| Price eight bags of oats | 32.814 s | 0.179 ms | ANPM + retail quote | The stored contract matched. ANPM used the current input to bind the bag quantity and multiply it by the unit quote. |
| Read and explain an oven dial | 27.480 s | 166.222 ms | ANPM + OCR | The stored contract matched. ANPM used the current input to read the two labelled temperature scales. The local OCR engine read the PNG again. |
| Convert 175 °C and explain the calculation | 17.303 s | 0.112 ms | ANPM only | The stored contract matched. ANPM used the current input to apply the Celsius-to-Fahrenheit equation. |
| Build a page from a museum sketch | 57.332 s | 202.318 ms | ANPM + OCR | The stored contract matched. ANPM used the current input to read exhibit labels, then build interactive tabs and their panels. The local OCR engine read the PNG again. |
| Create a ticket with tomorrow’s weekday in Seoul | 28.212 s | 0.291 ms | ANPM + clock | The stored contract matched. ANPM used the current input to resolve the next local weekday and render it on a ticket. |
| Read a radio panel and log the difference | 38.305 s | 201.831 ms | ANPM + OCR | The stored contract matched. ANPM used the current input to read both tuner values, compute their signed difference and generate a logger. The local OCR engine read the PNG again. |

## Cost of learning and reusing

The first six requests measured 94.524 s in ordinary answer generation and 105.379 s in additional model calls proposing reusable graphs. Ordinary answers used 6,502 Inkling positions and compilation used 10,533. Repeat requests used 0 Inkling positions. Routing, evidence preparation, grading for admission, executing proposed programs and writing the checkpoints also contribute to the first-pass total. Second-pass OCR reads the image pixels again.

## Direct Inkling control

Each matched case uses the same model, request payload and evidence. The bypass makes one answering call.

| Request | Direct Inkling | Measured first or persistent pass | Measured repeat |
| --- | ---: | ---: | ---: |
| Price eight bags of oats | 7.489 s | 32.814 s | 0.179 ms |
| Read and explain an oven dial | 8.818 s | 27.480 s | 166.222 ms |
| Convert 175 °C and explain the calculation | 6.621 s | 17.303 s | 0.112 ms |
| Build a page from a museum sketch | 41.469 s | 57.332 s | 202.318 ms |
| Create a ticket with tomorrow’s weekday in Seoul | 13.549 s | 28.212 s | 0.291 ms |
| Read a radio panel and log the difference | 16.270 s | 38.305 s | 201.831 ms |

[Matched bypass receipts](../2026-12-07-grounded-control/run.json)

## What was admitted

| Request | Paths after request | RAM after | Checkpoint bytes after | Answering Inkling time | Graph proposal time | Accepted instructions |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Price eight bags of oats | 1 | 1,237 B | 356 B | 7.310 s | 25.491 s | bag_count, retail_quote, unit_price, multiply_price, quote_receipt |
| Read and explain an oven dial | 2 | 1,841 B | 711 B | 9.137 s | 18.149 s | source_png, read_ocr, oven_readout, equivalent_scales |
| Convert 175 °C and explain the calculation | 3 | 2,458 B | 1,079 B | 6.722 s | 10.567 s | source_celsius, scale_nine_fifths, plus_32, worked_conversion |
| Build a page from a museum sketch | 4 | 3,065 B | 1,437 B | 41.972 s | 14.659 s | source_png, read_ocr, sketch_tabs, render_tabs |
| Create a ticket with tomorrow’s weekday in Seoul | 5 | 3,680 B | 1,803 B | 14.007 s | 13.932 s | reference_instant, request_zone, local_date, add_one_day, weekday, svg_ticket |
| Read a radio panel and log the difference | 6 | 4,488 B | 2,170 B | 15.377 s | 22.582 s | source_png, read_ocr, tuner_readouts, first_operand, second_operand, subtract_mhz, render_logger |

The store began at 408 B of bookkeeping and ended at 4,488 B retained, with 2,170 B of durable checkpoint files. Disk totals exclude standalone research receipts, screenshots and grading artifacts. [Snapshot, operation graph and teacher evidence](learned-graph.json)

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
ANPM_VISION_AUTO_FIT=1 bash scripts/with-article-vision.sh  "$HOME/.cache/anpm/viewer-browser-test/bin/python" scripts/bench-grounded-pairs.py --mode paired --output "$out" --replay-quote docs/experiments/2026-12-07-grounded-pairs/first/quote.json
```

[Raw responses, receipts, per-request counters and grades](run.json) · [Hardware, flags and model digests](environment.json)

First artifacts. [museum.html](first/museum.html) · [ticket.svg](first/ticket.svg) · [radio.js](first/radio.js)

Second artifacts. [museum.html](second/museum.html) · [ticket.svg](second/ticket.svg) · [radio.js](second/radio.js)

A one-case preflight was interrupted to strengthen the admission gate before collecting the published trial. The published trial starts again with an empty store and independently judges the graph's rendered answer before each durable admission. [Preflight record](../2026-12-07-grounded-pairs-pilot/run.json)

## Transfer after admission

6/6 changed inputs; 6/6 guard rejections. [Changed-input and guard controls](transfer.json)

5/6 correct graph answers on the independent frozen inputs. Abstentions or failures: museum (Input or graph guard: Unrecognized sketch instruction) [Independent held-out panel and traces](heldout/results.json). [Frozen requests](heldout/frozen.json).

Tesseract read the museum sketch's arrow as a tilde. The parser declined that binding. [OCR lines from the held-out drawing](heldout/museum-ocr.json)

[Transfer methodology, controls and reproduction](transfer-method.md)

The paired process imported its visual grammar before a development revision broadened two OCR patterns. Both measured passes used that original import. Separate transfer and persistent-store processes used the later grammar. The three original attachments were readable under both versions. [Reversible source diff for the original parser](vision-parser-change.diff)

## Inspecting these results in the native app

Open **Experiments → 5 · Grounded computational pathways → Six grounded requests: first encounter and reuse → Paired timings**. Select any row for its admission decision, ordered computation and timing scope. The independent Inkling bypass column uses the same evidence as the original model call. **Mode** selects a fresh paired experiment, a direct Inkling run with ANPM disabled, or the growing personal ANPM. Each run is saved separately. The controls pin the receipt, fixture images and reference clock for comparability. A live retail request in the normal Inference page fetches a new quote.

Both timed passes used one isolated store. After task and transfer validation we retained the six graphs in the everyday store alongside the older percentage pathway. Reopening that seven-record store in another process served all six with zero Inkling calls in 547.090 ms total. The three attachments were explicitly provided when exercising the normal desktop input. Omitting the oven image prompted a genuine Inkling fallback. [Desktop comparison](desktop-pairs.png) · [Promotion and memory before/after](promotion.json) · [Reopened-store trial](../2026-12-07-grounded-persistent/README.md) · [Normal desktop requests](desktop-persistent.json)

The six graphs take 72 bytes for their executable headers, opcodes and operands. Their compact JSON equivalents take 1,373 bytes. All six complete checkpoints, including contracts, provenance, integrity checks and record headers, take 2,170 bytes on disk. The typed vocabulary fixes the only permissible expression in five of six domains. [Representation measurements](encoding.json) · [Wiring count](wiring-count.json) · [How connections are decided](../../pathway-relationships.md)

A second direct-control verification actually selected **Inkling only (bypass ANPM)** in the desktop and invoked **Run six**. It passed 6/6 in 89.532 s. All six calls recorded an absent ANPM store, the UI displayed the resulting single-pass study, and before/after personal checkpoint hashes matched. The independent control alongside the published first and second columns is the earlier 94.216 s run. [Desktop switch receipt](desktop-switch.json)
