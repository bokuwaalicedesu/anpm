# Does a learned pathway work with new evidence?

Both panels loaded the six binary pathways admitted in the first measured pass from disk. Each run supplied fresh values, rendered replacement images into PNGs, and called the normal grounded graph executor once per case. The oven, museum and radio paths used local Tesseract 4.1.1 with the English LSTM on the PNG pixels. Producing the synthetic images and checking the generated answers happened outside the recorded serving times. No Inkling service participated in the transfer checks. All six checkpoint hashes remained unchanged.

## Frozen independent panel

Another investigator specified a six-case panel after the runtime implementation. The manifest hash was recorded before any replacement was applied. Each question used an accepted phrasing to isolate the effect of changing the bound data. The independent checks inspected a generated ticket's visible text and executed the generated radio logger with fresh arguments. The museum check was prepared to click both tabs and inspect the visible panels. The runtime declined that request before it produced a page. The six trials used the recovered programs unchanged.

| Operation | Changed input | Observed |
| --- | --- | --- |
| Retail subtotal | Seven bags at a synthetic unit quote of 3.71 | 25.97, with the supplied merchant and source |
| Oven display | New image showing 95 °C and 203 °F | Read both scales and explained the units |
| Temperature conversion | −11.5 °C | 11.3 °F, with the worked calculation |
| Exhibit sketch | Coastal Archive, Boats and Maps | Abstained. OCR transcribed the Boats tab arrow as a tilde |
| Weekday ticket | London at 23:45 UTC on December 31, 2026 | Friday visible on the generated SVG |
| Radio logger | 94.6 MHz minus 108.2 MHz | −13.6 MHz and a working logger for other inputs |

Five requests passed, one abstained, and zero incorrect outputs were served. In a production request the declined museum question would take the configured fallback route. This isolated transfer panel stopped at the graph's decision. [Frozen inputs](heldout/frozen.json) · [Per-request results, timing and node traces](heldout/results.json) · [Declined drawing](heldout/museum.png) · [Post-run OCR diagnostic](heldout/museum-ocr.json)

## Development panel and rejection controls

All six development cases passed on the genuine recovered graphs. They changed the quote and bag count, temperature, city and reference date, visible oven readout, museum labels and panel content, and radio values and subtraction order. A browser exercised each produced artifact. Six deliberately unsuitable cases also deferred. These included an unrelated retail product, contradictory oven scales, an unsupported extra instruction, duplicate sketch tab labels, a clock reference with no timezone offset, and a picture specifying addition in a subtraction request.

During harness development, separate test-only graphs exposed OCR spacing and punctuation variants on this panel. The parser was updated before freezing the independent panel. The development score measures regression coverage. [Inputs, independent checks, outputs, rejection reasons and checkpoint hashes](transfer.json)

## Reproduction

From the WSL checkout, use a fresh output directory to keep the published record intact. The verifier for the independent panel places its once-only results under a new `heldout` directory.

```bash
study=docs/experiments/2026-12-07-grounded-pairs
out=$(mktemp -d /tmp/anpm-grounded-transfer.XXXXXXXX)
cp -a "$study/pathways" "$study/run.json" "$out/"
py="$HOME/.cache/anpm/viewer-browser-test/bin/python"
"$py" scripts/check-grounded-heldout.py "$out"
"$py" scripts/check-grounded-transfer.py "$out"
```

The user-owned reader is provisioned from Ubuntu's package index with `bash scripts/setup-grounded-ocr.sh` when a system Tesseract binary is unavailable. The raw records identify each output and its operand links. The tests exercise the installed diagram and formatting primitives on several layouts and values. Broader language and image generalization remains an empirical question.
