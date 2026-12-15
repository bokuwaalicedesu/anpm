# Learning one scene and changing its colors

Inkling generated a studio scene with an orange ring and a blue sphere. ANPM compiled its scene construction into **51 nodes and 83 typed edges**. After reopening the store, ANPM could reproduce the image and render all three requested material changes, including a violet ring and a yellow sphere together. The independently worded request still reached the teacher when fallback was available. The frozen experiment passed **7 of 8 cases**, including both required deferrals. [Frozen prompts and pixel criteria](panel.json) · [Independent results](evaluation.json)

| Prompt or change | Component that answered | Generation / lookup | Render in isolation | Result |
| --- | --- | ---: | ---: | --- |
| Original studio, direct control | Inkling only | 16,890.8 ms | 988.9 ms | Original studio image |
| Original studio, empty store | Inkling fallback | 19,557.7 ms | 1,042.2 ms | Learned a validated graph after rendering |
| Exact repeat | ANPM only | 5.54 ms | 1,053.5 ms | Identical RGB and PNG digest |
| Green ring | ANPM only | 5.75 ms | 1,061.5 ms | Correct ring color, sphere preserved |
| Red sphere | ANPM only | 6.10 ms | 1,033.3 ms | Correct sphere color, ring preserved |
| Violet ring and yellow sphere | ANPM only | 5.81 ms | 1,066.2 ms | Both requested regions changed |
| Fresh wording for the green ring | ANPM deferred | 3.96 ms | — | Expected a local answer; no image produced in this arm |
| “Green or violet” for one ring | ANPM deferred | 4.24 ms | — | Correctly withheld an arbitrary choice |
| Move the sphere from right to left | ANPM deferred | 5.32 ms | — | Correctly withheld an unsupported layout |

The direct baseline and cold teacher each evaluated 248 prompt and 856 decode positions. The four successful local requests each evaluated zero model positions. Both baseline and repeat used the same renderer, so the approximately one-second software render cost remains on either route. The cold lesson additionally took **1,155.4 ms**, including **1,022.6 ms** to render and check the reconstructed graph. The graph uses 788 packed bytes and the descriptor and header another 449 bytes, for 1,237 packed bytes. These are serialized record sizes. Each reported latency is a single wall-time observation. The rows time the request and the isolated render separately and exclude interpreter startup. [Teacher-only receipt](runs/bypass/inference.json) · [Admission and round-trip check](runs/cold/learning.json) · [Recovered graph](runs/cold/scene-graph.json)

## What changed in the images

The thresholds and prompts were frozen before generating the panel. A separate reader decoded each final PNG with pinned pngjs and verified its checksum, frame dimensions and opaque alpha. The grader located colored pixels in the original only. The ring covered 138,186 measured pixels and the sphere 44,844. The sphere centroid lay 205 pixels to the right of the ring centroid. The same fixed masks were applied to all variants. [Panel fingerprint](panel.sha256) · [Grading code](evaluate.py)

| Local edit | Pixels changed by more than 12 levels | Original ring pixels of the requested hue | Original sphere pixels of the requested hue | Stable untouched pixels |
| --- | ---: | ---: | ---: | --- |
| Green ring | 139,550 | 99.94% green | — | 99.95% of sphere |
| Red sphere | 45,260 | — | 99.96% red | 99.97% of ring |
| Violet ring and yellow sphere | 184,632 | 99.99% violet | 99.98% yellow | 100% of tested background |

All three edits changed every pixel in each target mask beyond the frozen threshold. All three preserved 100% of the tested background within two channel levels. Background excludes the original foreground masks and a four-pixel margin. Within the original color masks these checks measure localized appearance and stable placement. They do not grade realism, taste or arbitrary viewpoint changes. The exact repeat's renderer receipt records a new isolated Chromium render, even though its PNG hash matches the original. [Original studio image](runs/bypass/scene.png) · [Both colors changed](runs/both-violet-yellow/scene.png) · [Repeat renderer receipt](runs/repeat/renderer.json)

## What the wording test exposed

Four of the five prompts expected to run locally succeeded. The new wording preserved the intended layout but changed enough language for the binder to decline the stored scene. The rejection is retained as a failure of generalization. With teacher fallback enabled on a copy of the store, Inkling produced a separately admitted 48-node scene in 16,571.9 ms of inference. Its repeat reopened that new lesson and ran locally in 5.55 ms with zero teacher positions. That recovery is an additional observation and does not improve the frozen score. A separate historical lighthouse graph also rendered its violet-water edit locally; its image is available in the desktop alongside the original. [Wording fallback](runs/reworded-enabled/inference.json) · [Reopened wording](runs/reworded-recovered/inference.json) · [Lighthouse edit](runs/lighthouse-violet/scene.png)

The native study **Can a learned scene render new color combinations?** contains the exact same-prompt generation timing pair, a tabulated result per prompt, detailed RGB checks, and physical PNGs for side-by-side inspection. [Desktop study](desktop-study.json) · [Asset views](assets/views.json)

## Reproduction

Run with a new input store and output directory so the first request really encounters an empty scene memory. The study runner starts a new Python process for each request. Generation is teacher-enabled only for the first case. Every local probe uses the explicit teacher-disabled mode. The network-isolated shared renderer used Chromium WebGL2 on SwiftShader, default 1024 × 768, with no GPU device exposed.

```sh
D=docs/experiments/2026-12-12-scene-pathways
bash scripts/dev.sh run python "$D/run-panel.py" --runs /tmp/my-scene-trial/runs --store /tmp/my-scene-trial/store
bash scripts/dev.sh run python "$D/evaluate.py" --runs /tmp/my-scene-trial/runs --output /tmp/my-scene-trial/evaluation.json
```

## Matched second-run latency and memory

Both modes rendered the identical studio PNG at 1024 × 768 on SwiftShader. Each mode ran once to warm up and once for measurement. The timer spans the public research harness through the saved PNG, including scene generation, starting the isolated job, image checks and file writes. Inkling reported zero cached prompt tokens on its measured request. The admission was already present, so these two measured jobs performed no teaching. [All four timings](measurements/verified-pair/timings.json) · [Benchmark driver](bench.py)

| Measured second run | Scene generation | Isolated render | Full request | Inkling prompt / decode positions |
|---|---:|---:|---:|---:|
| Inkling only | 16,704.50 ms | 1,073.69 ms | 17,841.12 ms | 248 / 856 |
| ANPM only | 1.41 ms | 1,028.63 ms | 1,093.08 ms | 0 / 0 |

The studio's 51 instructions and its 83 graph dependencies came from Inkling's scene code. The lighthouse yielded 87 instructions and 125 dependencies. On a personal-store copy, loading both scene payloads added 3,741 bytes of owned RAM above the 6,450-byte cold starting point. Of these, 3,017 were packed scene and binding bytes. Reading the scene directory for a changed prompt added further indexing overhead. With a zero-byte entry budget, the image graph still recovered from SSD with zero retained payload bytes. The separately measured complete record heap also includes Python container overhead. [Full memory breakdown and disk check](measurements/payloads.json)

**To try the combination in the live desktop**, open Inference → Render image…, select the violet-ring/yellow-sphere example and choose ANPM only. For source and output side by side, open Experiments → 20 · Compiled scene pathways. The new Pipeline → Image generation diagram follows acquisition, compilation, qualification and local rendering. [Pipeline diagram](../2026-12-12-prompt-flow/images.svg) · [Native dialog receipt](native-scene-dialog-smoke.json)

The final WSL verification passed **410 project Python tests**, **34 scene-module tests**, and all **seven CTests** in both Release and ASan/UBSan. The opt-in full-resolution comparison of the teacher and compiled studio and lighthouse images was enabled. The desktop service was restarted with the native image dialog and current text routing. [Project tests](measurements/final-project-tests.log) · [Scene tests](measurements/final-module-tests.log) · [Release](measurements/release.log) · [Sanitizers](measurements/sanitize.log) · [Running window and teacher](measurements/restarted-desktop.log)
