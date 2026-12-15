# Can the learned oven and retail pathways answer one new request?

On 12 December 2026 the personal ANPM had 15 admitted records, including oven readout, temperature conversion and pricing bagged oats from a current merchant quote. We tested two new combined requests through the same dispatch function the desktop uses. Neither executed an ANPM graph. Both individual tasks succeeded on ANPM. [Frozen questions and grading criteria](panel.json) · [Actual answers, stages, teacher payloads and environment](results.json)

## Questions and outcomes

The first prompt attached a 205 °C oven display and asked, “What is the oven setting in Fahrenheit? Find the current price for oats and work out the subtotal for seven bags.” The two sentences were also submitted separately as positive controls. The second prompt attached the same display, supplied a price and made the retail quantity depend on the oven result.

> I am baking granola. Read the oven temperature in Fahrenheit from the attached display. If it is above 400 °F, I need seven bags of oats; otherwise I need three. Janie's Mill quotes USD 6.55 per bag. Give me the temperature, the number of bags to buy and the subtotal before tax.

| Request | Observed route | Answer | Executed ANPM nodes | Inkling positions, prompt + decode | Request wall time |
|---|---|---|---:|---:|---:|
| Both questions, current price requested | ANPM deferred, Inkling received OCR | 401 °F. Identified missing price. No subtotal. | 0 | 222 + 441 | 9.223 s |
| Quantity conditioned on photo, price supplied | ANPM deferred, Inkling received OCR | 401 °F, seven bags, USD 45.85. All three correct. | 0 | 268 + 470 | 9.964 s |
| Oven question alone, photo attached | ANPM with OCR | 401 °F | 6 | 0 + 0 | 141.18 ms |
| Oats question alone, photo omitted | ANPM with live merchant quote | USD 6.55 per bag, seven bags, USD 45.85 | 5 | 0 + 0 | 251.67 ms |

The second answer is a successful end-to-end answer with teacher assistance. The first leaves the shopping task unfinished. The teacher's missing-price statement accurately describes its inputs. A separate reference fetch and the shopping control each received a valid quote from the same available [merchant feed](https://www.janiesmill.com/products/organic-oat-flakes-rolled-oats.js). The live price may change. The prior fixed quote in the conditional prompt remains USD 6.55.

The local oven control executed `source_png → read_ocr` and passed the reading into the temperature pathway (`source_celsius → scale_nine_fifths → plus_32 → worked_conversion`). The separate retail control ran `bag_count`, `retail_quote`, `unit_price`, `multiply_price` and `quote_receipt`. Both mixed traces recorded an abstention at binding followed by full-question fallback. The harness ran OCR and sent its text and coordinates to Inkling, with no merchant feed observation. [Node traces and bindings](results.json)

## Why they fell back

The current multi-question splitter looks for explicit percentage clauses and runs on text-only requests. The grounded handler tries to bind the whole input to one operation. Its oven and retail patterns require a full match. With both sentences together and a picture attached, it never began execution of either learned graph. The recorded generic oven-gate message mentions a setting and target unit. Here the target *was* explicit. The extra shopping task caused the full-string mismatch. [Public dispatch](../../../scripts/moc_client.py) · [Percentage splitter](../../../scripts/moc_numeric_desktop.py) · [Grounded binder](../../../scripts/moc_grounded.py) · [Oven binder](../../../scripts/moc_oven_composition.py) · [Fallback evidence](../../../scripts/moc_grounded_desktop.py)

The independent prompt needs task decomposition, attachment ownership and separate quote retrieval. The conditional also needs a typed comparison from the converted temperature to the threshold, selection of a bag count and a source for the quoted price. Duplicating or deduplicating an existing arithmetic node cannot supply these decisions. New control-flow capabilities would need separate qualification.

## Method and reproduction

The prompt pair, component controls, image and scoring criteria were fixed before the mixed calls. A case-insensitive exact-text search of existing benchmark files, prior experiment files and the personal store's saved request receipts found neither combined prompt. This establishes local novelty within the searched records. The design deliberately reuses the known 205 °C image. The two cases are diagnostic probes with one wall-clock sample each. They cannot estimate general accuracy or typical latency.

Every dispatch used its own full filesystem copy of the same store, loaded into RAM before timing. Each copy started and ended with 15 pathways, 4,915 accounted resident bytes and 7,324 checkpoint bytes. The personal source tree's content hash was identical before and after. Timing covers the public request call, including the OCR or HTTP retrieval it actually used. Deserializing the snapshot, reference-quote retrieval and report generation were outside the timer. The two local controls share an interpreter with the earlier requests, so their times should not be added or treated as a measured joint run. The project 10% available-memory guard monitored WSL and Windows. The request clock was fixed, the external price feed remained live and the experiment used the actual single-slot Inkling 2 Mini service on the RTX 4070.

Run in this checkout with the existing native service available. The compact reproduction archive contains the 15 recorded pathways, six typed links, their active expression index and the retained money-order router. The actual study used complete isolated copies of the growing store. A fresh run from this archive reproduced all four route decisions and teacher position counts. Historical benchmark outputs stay separate from reproduction output.

```bash
study=docs/experiments/2026-12-12-oven-retail-probe
work=$(mktemp -d)
mkdir "$work/store"
tar xzf "$study/execution-seed.tar.gz" -C "$work/store"
bash scripts/dev.sh run python "$study/probe.py" --source "$work/store" --output "$work/results.json"
```

[Reproduction script](probe.py) · [Execution seed](execution-seed.tar.gz) · [Oven image](../../../benchmarks/context-roots/oven-images/c205.png)
