# Why the same violet-ring request kept reaching Inkling

The image dialog had two separate decisions. Six scene graphs were already in the personal store. Several could bind a studio ring-and-sphere prompt, so choosing one would have selected a layout without evidence. Inkling drew a new scene. The teacher's torus used `#7a4fd0` (about 260° HSV hue). The old generic color test compared it with CSS violet at 300° and allowed only 24°. Consequently the scene was visible, yet its verified graph was missing on the next request.

The screenshot is the red-sphere variant. The two saved requests that actually repeat verbatim are the preceding yellow-sphere pair. Those requests produced identical JavaScript and identical PNG hashes under two distinct native request IDs. All three pre-fix receipts reproduced the same route ambiguity and failed material grounding. The route decision occurs before teacher sampling. [Three saved observations and baseline checks](before.json)

## How we tested the fix

1. Rechecked the three unedited teacher programs against the old binder before changing it. Added a bounded category for blue-violet and lighter red-violet while retaining explicit hex equality and material ownership. Tests reject blue, vivid magenta, red, gray, near-black and a violet sphere bound to a red request. [Color controls](bind-tests.log)
2. Verified the persisted teacher token streams, original request and source digests. For each distinct image we ran the original source, independently reconstructed its compiled graph, and required the PNG bytes, scene statistics, renderer backend and revision to agree before admitting it to the personal store. It grew from six scene graphs to eight. Each new graph has 49 nodes and 80 edges. [Recovered lessons](recovered/summary.json)
3. Opened the personal store from two fresh processes. Both colors in both runs used ANPM with zero teacher positions. All four newly rendered PNG files matched their respective teacher images byte for byte. The store held eight scenes after each pass. [Pass one](repeat-1/summary.json) · [Pass two](repeat-2/summary.json)
4. Seeded a separate experiment store with just the six original admitted scenes. Sent the exact red-sphere prompt twice via ordinary ANPM-enabled inference, including a fresh local Inkling generation. First-run validation admitted the seventh graph during the request. The repeat kept seven, executed that graph, and independently rendered the same PNG. [Live pair and routes](live-pair/summary.json) · [First-run qualification](live-pair/first/learning.json)

| Red sphere, live paired run | Route | Prompt / decode positions | Generation or graph execution | Primary PNG render |
| --- | --- | ---: | ---: | ---: |
| First | ANPM → Inkling fallback | 241 / 809 | 17,992.45 ms | 1,201.11 ms |
| Second | ANPM only | 0 / 0 | 1.44 ms | 1,186.41 ms |

The first run also spent 1,296.31 ms qualifying and admitting the graph, including a second render. The render column measures the primary isolated 1024 × 768 software WebGL render; request, render and qualification have separate clocks. These are individual observations from the RTX 4070 WSL machine. The earlier red-sphere screenshot recorded 14,990.55 ms for its Inkling fallback. [Teacher PNG](live-pair/first/scene.png) · [Fresh ANPM PNG](live-pair/second/scene.png)

For reproduction inside WSL, `verify.py` documents the three original personal receipt folders and checks the personal store without removing anything. The `baseline` action describes the pre-fix version. The recovery and repeat actions require new output directories. With the six original scenes and the two recovered records available in the personal store, run `ANPM_ROUTER_TEACHING=on bash scripts/dev.sh run python docs/experiments/2026-12-12-repeated-violet-scene/live.py /tmp/anpm-violet-new-run` from the checkout. Supply a fresh destination on each run. Both routes use the same local renderer.

A previously unseen phrasing that still matches multiple layouts can legitimately defer. This study establishes repeatability for the two actual violet-ring images. It does not establish layout equivalence across all studio graphs.

The actual native **Render PNG** button also passed against the personal store in its default **ANPM enabled** mode. Its inspector showed the scene graph ID and 0 / 0 prompt and decode positions, and its preview matched the original red-sphere PNG. The same WSLg session opened **Training → Router teaching** and displayed the measured integer lesson. Both studies appear under **Experiments → 21 · Scene context routing** with paired PNG assets. [Native desktop verification](desktop.json)
