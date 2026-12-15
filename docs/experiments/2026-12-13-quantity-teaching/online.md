# What did each route cost?

Two prompts exercised the production request handler in a new conversation. The first was original corpus question T03. The second was the previously failed F03, which changes both the wording and the quantities. F03 was available when we repaired unit inheritance and is a regression example. Transfer to independent wording is measured on the separately frozen panels.

| Request | Verified answer | Local first request | Local warm median | ANPM falling back to Inkling | Inkling alone |
| --- | --- | ---: | ---: | ---: | ---: |
| T03 | 2 slices | 38.623 ms | 0.327 ms | 12.152 s | 12.277 s |
| F03 | 6 slices | 34.204 ms | 0.346 ms | 3.711 s | 3.784 s |

Each local case ran in its own process and network namespace on a disposable copy of the post-admission personal snapshot. The wall timer covers the entire first inference request and excludes process startup, copying and opening the store, and drawing the GUI. Seven additional requests on the same open process supply the warm median. Every turn started a new conversation. All local calls used the qualified graph, zero teacher positions and zero network connections.

The fallback arm ran on a disposable copy of the same growing ANPM from before admission. It includes lookup, live generation and ordinary queue capture. Background teaching was disabled for the comparison. The direct Inkling control then submitted the identical native request twice and scored only the second call. The rendered text digests and actual model input token-ID digests agree across the paired calls. All six teacher calls finished at EOS with the correct count. The native model used seed 42, temperature zero and disabled prompt caching. Timings are descriptive and each connected route has one scored observation per prompt.

[Measured timings, warm samples, model positions and visible answers](online.json) · [Measurement runner](time_routes.py) · [RAM supervision](online-ram.json)
