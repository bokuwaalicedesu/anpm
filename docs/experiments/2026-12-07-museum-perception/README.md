# Museum sketch perception

Hold the exhibit pathway fixed and test which reader can safely bind each tab to its panel.

Eight fresh sketches tested whether the reader would serve all four valid pages and abstain on all four invalid bindings. The spatial reader did both. The original reader handled all valid pages but also accepted a plain dash. The gold-text control accepted that same dash. The parser can therefore accept a bad instruction even when its transcription is exact.

| Reader | Valid pages | Correct abstentions | False accepts | Median wall time |
| --- | ---: | ---: | ---: | ---: |
| ANPM · Original OCR | 4/4 | 3/4 | 1 | 189.581 ms |
| ANPM · Spatial arrow check | 4/4 | 4/4 | 0 | 206.554 ms |
| ANPM · Gold transcription | 4/4 | 3/4 | 1 | 0.159 ms |

## Earlier Coastal Archive sketch

The original reader declined the earlier sketch. The spatial reader inspected both small gaps after the tab labels. OCR had transcribed their arrows as a tilde and a dash. The corresponding crops contained 50 and 59 dark pixels and both passed the right-arrow geometry check. Both tabs then opened the correct panels. Gold transcription also passed. This known case is separate from the eight fresh decisions.

## Case-by-case results

| Sketch | Original OCR | Spatial reader | Gold lines |
| --- | --- | --- | --- |
| [earlier-Coastal-Archive](assets/inputs/earlier-Coastal-Archive.png) | missed page · 211.293 ms | correct page · 241.879 ms | correct page · 0.175 ms |
| [archaeology](assets/inputs/archaeology.png) | correct page · 185.625 ms | correct page · 207.766 ms | correct page · 0.161 ms |
| [observatory](assets/inputs/observatory.png) | correct page · 179.399 ms | correct page · 194.798 ms | correct page · 0.158 ms |
| [garden](assets/inputs/garden.png) | correct page · 193.536 ms | correct page · 189.749 ms | correct page · 0.158 ms |
| [reordered](assets/inputs/reordered.png) | correct page · 234.472 ms | correct page · 226.244 ms | correct page · 0.165 ms |
| [wavy](assets/inputs/wavy.png) | correct abstention · 250.845 ms | correct abstention · 359.731 ms | correct abstention · 0.218 ms |
| [backward](assets/inputs/backward.png) | correct abstention · 184.666 ms | correct abstention · 201.831 ms | correct abstention · 0.153 ms |
| [blank](assets/inputs/blank.png) | correct abstention · 182.066 ms | correct abstention · 205.342 ms | correct abstention · 0.151 ms |
| [plain-dash](assets/inputs/plain-dash.png) | false acceptance · 197.388 ms | correct abstention · 220.369 ms | false acceptance · 0.176 ms |

## Method

**Question.** Hold the exhibit pathway fixed and test which reader can safely bind each tab to its panel.

**Baseline.** ANPM executes the previously learned exhibit pathway with the original Tesseract reader and instruction parser.

**Candidate.** ANPM crops the gap after each tab label, checks pixel geometry for a right-pointing arrow, then uses the same stored pathway.

**Diagnostic control.** Gold supplies exact evaluator lines to the original parser. It bypasses OCR; the same parser and graph can still accept an invalid delimiter.

**Frozen cases.** Four new pairs share artwork within each pair. One sketch contains valid arrows, its partner replaces one arrow with a tilde, left arrow, blank or plain dash. One known earlier miss is shown separately.

**Checking the page.** A valid sketch must produce the expected title and each tab must reveal its assigned panel when clicked. A sketch missing a valid binding must abstain even if the emitted HTML works.

**Timing.** One CPU observation per arm and sketch from graph lookup through perception and execution. Browser checks and output-file writes happen afterwards.

**Limits.** Small synthetic English panel, one observation per arm and case; general vision accuracy and production fallback latency remain open.

The archived graph checkpoints kept their recorded digests. Every measured arm used zero Inkling positions. An abstention ends this isolated trial. Its latency does not include a production model fallback.

## Compare the assets

Open **Experiments → 5 · Grounded computational pathways**, select this study, then **Assets**. Choose **Compare image readers** for the two ANPM readers. Choose **Gold transcription control** for the text-only reference. Every case includes a derived decision summary. Accepted cases also include their actual HTML and a browser screenshot. A pane without HTML indicates that reader emitted no page. The [input PNGs](assets/inputs) remain distinct from the [outputs by reader](assets/cases).

## Reproduce

Run in the WSL checkout. The benchmark requires the browser-test Python environment, Chromium, Tesseract and WSLg for Tk’s image access. Use a new or empty output directory.

```bash
out="$(mktemp -d /tmp/anpm-museum-perception.XXXXXXXX)"
"$HOME/.cache/anpm/viewer-browser-test/bin/python" scripts/bench-museum-perception.py --output "$out"
bash scripts/dev.sh run python scripts/report-museum-perception.py "$out"
```

[Frozen sketch specifications](../../../benchmarks/grounded/museum-glyphs-v1.json) · [Outcomes, per-tab checks, timings and hashes](results.json)
