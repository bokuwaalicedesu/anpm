# Rendering Inkling’s JavaScript through a shared offline renderer

Two visual prompts were run through ordinary Inkling and through the existing ANPM request handler. The ANPM control used the frozen 15-pathway store on a disposable copy. Each enabled run fell back to Inkling. The teacher wrote all scene code. Within each pair both the module and resulting PNG were byte-identical. These trials demonstrate an image-generation harness. They provide no evidence that the stored ANPM generated either image.

| Scene | Answering route | Inference wall | Isolated render wall | Teacher positions, prompt / decode |
|---|---|---:|---:|---:|
| Studio | Inkling only | 18.11 s | 1.077 s | 248 / 856 |
| Studio | ANPM → Inkling | 17.58 s | 1.080 s | 248 / 856 |
| Lighthouse | Inkling only | 24.81 s | 1.025 s | 241 / 1,205 |
| Lighthouse | ANPM → Inkling | 25.87 s | 1.002 s | 241 / 1,205 |

One request per cell with temperature 0, seed 42 and prompt caching disabled. The first timer covers the inference harness. The second covers a fresh isolated worker launch, browser rendering, capture and return. Among the delivered 1024 × 768 images the ring's opening is visible, the cobalt sphere sits in front and to its right, and the floor shadow has a distinct edge. The second image contains the striped tower and island. The water and beacon are quite dark. A nonuniformity test alone would not identify that weakness. [Studio PNG](studio-inkling-only/scene.png) · [Lighthouse PNG](island-1728-inkling-only/scene.png) · [Full comparison](results.json)

## Method and failed attempts

The original general-text decoding protocol exhausted the 1,024-token output budget on the first three requests without delivering visible JavaScript. An isolated 1,728-token calibration also ended with empty visible content. Forcing a zero reasoning budget produced repeated chat markers. A visible prefix containing `export ` produced malformed JavaScript and failed the module loader. All these attempts are retained. The final protocol opens the model’s visible assistant channel with one newline and asks for concise code. The prompt provides the requested function signature only. The shorter studio result finished under the 1,024-token cap. The lighthouse truncated at that cap and was rerun at 1,728 in both modes. Its incomplete file was never treated as a successful render. [Original attempts](default-budget/) · [Calibration](budget-calibration/receipt.json) · [Zero-budget failure](zero-thinking/studio-inkling-only/inference.json) · [Rejected module](export-prefix/studio-inkling-only/renderer.json) · [Lighthouse truncation](island-inkling-only/inference.json)

Playwright and Chromium were installed locally in WSL2 Ubuntu 20.04.6. The actual default backend was ANGLE/SwiftShader, WebGL2 with antialiasing. The hardware-permitted probe also reported SwiftShader. Final scene services used no GPU devices. Each was limited to 1 GiB system memory, zero swap, two usable CPUs, 192 tasks and 25 seconds wall time. JavaScript never ran in the inference process. The lockfile pins local browser libraries and Vite builds trusted assets ahead of time.

The native desktop exposes both images for each scene under **Experiments → 18 · Automatic consolidation → Rendering model-written Three.js scenes → Assets**. For reproduction, use the exact natural requests from [prompts.json](prompts.json) with the [module commands](../../../research/scene-renderer/README.md). Use `--max-tokens 1728` for the lighthouse. [Verification](all-module-tests.log) · [Isolation checks](sandbox-checks.json) · [Hardware probe](probe-hardware/renderer.json)
