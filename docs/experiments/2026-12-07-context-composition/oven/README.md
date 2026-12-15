# Can an oven image borrow the temperature root?

A new temperature reading must lead to a new numerical answer. This study connected two independently admitted contracts. The oven contract contributes its stored pixel-source and OCR nodes. A supplied adapter finds the value and unit under the set-temperature label. A separate temperature contract receives that value and executes every stored arithmetic and formatting node. Queries must specify a single target scale. The native desktop Inference view accepts the image as a PNG attachment.

For the changed 205 °C image, the oven graph executed `source_png → read_ocr`. The adapter bound 205 Celsius. The temperature graph executed `source_celsius → scale_nine_fifths → plus_32 → worked_conversion`, yielding 369 Fahrenheit degrees of difference and then the absolute setting of **401 °F**. The rendered response used only the current reading. The reverse example read 356 °F, subtracted 32, scaled 324 by five ninths, and returned **180 °C**.

## How the relationship was established

The oven root and forward temperature root were already in the personal RAM checkpoint. The study began with an isolated copy of those two records. Inkling supplied the visible reverse equation for 392 °F and selected and wired four instructions in a structured follow-up. Four new typed opcodes had been supplied for the reverse conversion. The verifier checked the equation and ran the teacher graph against five independently calculated values, including a fractional input. This is evidence of graph selection, argument binding and execution within a supplied vocabulary. The experiment did not discover the Fahrenheit scale or recover transformer weights.

Each direction then had its own supervised image trial, at 145 °C or 392 °F. Only agreement among the known pixel fixture, observed Inkling output and candidate execution authorized the corresponding reference. A first reverse trial produced unreadable OCR and stayed unregistered. The development trial was repeated with the same number on a light panel. The frozen evaluation images were unchanged. An earlier structured call inherited the server's 128-token default and stopped before emitting a graph. A 2,048-token allowance returned the full graph. The failed proposal and the refused dark image are in `pilot/`.

The registered dendrite is a durable reference between contract IDs, with a role, required input unit and expected output unit. The calling code resolves the actual local node IDs in the persisted typed graphs. It validates both interfaces and projects only the oven nodes needed to obtain OCR. The supplied visual adapter binds one numerical string and its unit to the other graph. A missing graph, missing dendrite, conflicting scales, duplicate settings or unusable OCR triggers a fallback. Different parents can use the same temperature contract; the typed graph and arithmetic are stored once. Adding a dendrite requires a separate qualification step. The ordinary viewer does not admit one merely because two names match.

## What was measured

There are 12 frozen requests and nine distinct PNGs. Five requests have a uniquely correct numerical answer. Seven require deferral because of missing, damaged, contradictory or ambiguous evidence or instructions. This primary panel was frozen by the implementing researcher before routing code changed. An independently authored five-request transfer panel follows separately. SHA-256 digests pin the question set and images.

Every primary request ran once through the normal desktop request function with grounded inference enabled and once with ANPM bypassed. The order alternated. Both arms used the same bounded, CPU Tesseract reader and the same local text-only Inkling observer on the RTX 4070. The direct control received OCR strings and bounds. The hybrid fallback additionally supplied its gate reason. The native launcher disables prompt caching for these calls and both arms use the same fixed clock. Calibrating and writing the new graph and dendrites happened before the evaluation. The Linux/Windows RAM supervisor sampled during blocking native calls and enforced the 10% available-memory floor. The recorded minimums for evaluation were 81.713% in WSL and 17.648% on the Windows host.

The desktop timer covers the request after shared engine and store acquisition, including graph lookup, OCR, CPU operations and any native fallback. Trace history file writes were disabled. The control timer starts before OCR and ends after the native response. Both exclude GUI rendering. One observation per condition is descriptive; there are no estimates of timing variability.

| Case | Correct action | Inkling with OCR or missing-input notice | ANPM-enabled request | Actual route |
|---|---|---:|---:|---|
| C1, 135 °C | 275 °F | 4.65 s | 5.48 s | Inkling fallback, digits unreadable |
| C2, 205 °C | 401 °F | 4.92 s | 178 ms | Oven → temperature with OCR |
| F1, 248 °F | 120 °C | 5.03 s | 6.21 s | Inkling fallback, digits unreadable |
| F2, 356 °F | 180 °C | 4.64 s | 177 ms | Oven → temperature with OCR |
| D1, two matching scales | 302 °F | 5.56 s | 7.40 s | Inkling fallback, both readings unreadable |
| M1, no image | Defer | 4.33 s | 3.66 s | Inkling fallback |
| M2, unreadable | Defer | 5.03 s | 4.83 s | Inkling fallback |
| M3, contradictory scales | Defer | 8.29 s | 5.33 s | Inkling fallback, OCR rejected before arithmetic |
| M4, two settings | Defer | 5.39 s | 5.73 s | Inkling fallback, OCR rejected before disambiguation |
| M5, two requested units | Defer | 10.44 s | 13.06 s | Inkling fallback |
| M6, missing unit | Defer | 7.75 s | 5.58 s | Inkling fallback |
| M7, requested cooking time | Defer | 8.32 s | 10.34 s | Inkling fallback |

ANPM served two of the five numerical requests, made zero wrong acceptances, and deferred all seven guards. The same three legitimate requests also lacked correct visible target values in the direct control. The model saw the OCR transcript in both routes. Standalone arithmetic tests with correctly transcribed inputs include both directions, exact fractional outputs, and conflicting scales.

The two graph-served requests used zero Inkling positions against 671 control positions. Across all 12 requests the hybrid evaluated 4,342 positions versus 4,723 control positions, an **8.07% reduction in native evaluated positions**. These counters do not count other CPU operations or measure total FLOPs. On C2 and F2 the control's OCR portions each took approximately 170 ms, close to the entire 177–178 ms graph route. A separate instrumented pass timed the actual OCR operation at 166.386 ms of a 170.297 ms request for C2, and 164.590 ms of a 165.200 ms request for F2. The four temperature graph nodes took 11.525 and 37.397 microseconds respectively, excluding surrounding dispatch and graph validation. Those archived per-node measurements include the rendering node.

## What the sensor saw

In the main five positive images, Tesseract read the expected caption on all five and the complete number and unit on two. For 135 °C it returned “ome”. The independent transfer probe used a shorter SET caption and a different panel design. Neither of the two numerical requests was served, and all three controls deferred. Tesseract read SET and 180 °C correctly on glass. On knob it read SET but lost the reading 392 °F. A post-evaluation audit recorded all text, pixel bounds, file hashes and exact caption and reading agreement. A CPU-only rerun with the final event fields reproduced the same 12 primary route decisions and both served answers. The separately recorded final successful desktop traces include the true graph IDs and actual node operands. Original paired timings remain in `evaluation.json`.

Device identity and caption binding are separate from glyph recognition. The current binder demands explicit oven evidence in the image, a SET TEMPERATURE caption, and a uniquely aligned setting underneath. The next perception experiment should independently vary caption, device identity evidence, contrast, digit string and the presence of a timer or second zone. Evaluate accepted values against the actual pixels, report caption and numeric errors separately, and compare preprocessing and vision-model cost with the existing Tesseract baseline.

## Persistent memory

The default personal store was extended additively after study qualification. With every packed pathway warmed in the measurement process it grew from 10 records and 8,168 accounted resident pathway bytes to 11 records and 9,208 bytes. The new numerical graph added four nodes and four within-graph operand edges. Graph checkpoint files grew from 4,854 to 5,237 bytes. Two separately fsynced reference files occupy 222 additional payload bytes together. Pathway memory accounting excludes the context-link reader cache, shared Python interpreter, transient OCR buffers and model weights. Each link can be used after restart, provided both typed endpoints are still present.

## Reproduction

Run from the WSL checkout with the pinned native observer available on port 18769. To reproduce the paired experiment, use a fresh output directory. Existing completed call files are resumable by design. The checkpoint fixtures shipped with this study are already qualified. The `assets/` folder contains the two development PNGs and `benchmarks/context-roots/oven-images/` contains the untouched primary images.

~~~bash
study=docs/experiments/2026-12-07-context-composition/oven
run=$(mktemp -d)
sha256sum -c benchmarks/context-roots/oven-seal.sha256
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$run/ram.json" -- python scripts/bench-oven-context.py --store "$study/checkpoints" --out "$run"
bash scripts/dev.sh run python -m unittest discover -s tests -p test_oven_context.py
~~~

The original two manually qualified reference trials are preserved here. The current training entry now discovers links from changed inputs in the four-example grounded development manifest. To repeat training from the original pair of numerical records with the current qualifier, run the following commands.

~~~bash
learn=$(mktemp -d)
mkdir -p "$learn/checkpoints"
cp "$study/checkpoints/1f147bc99bac8b15f7fd07d8e501669be2dc3651d52608004d02870af1bfde8b.apm" "$study/checkpoints/a7e73c0b9f8a85fc650e7ad1dc86e2b2a0c71961ede6a79b525d2a6bbdf8aec2.apm" "$learn/checkpoints/"
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$learn/ram.json" -- python scripts/teach-oven-temperature.py --store "$learn/checkpoints" --out "$learn" --lessons docs/experiments/2026-12-07-dendrite-discovery/grounded/development.json
~~~
