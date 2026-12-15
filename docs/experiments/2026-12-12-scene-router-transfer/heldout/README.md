# Independent transfer test for the studio scene router

We froze 18 independently written requests before altering the router. Six requested an existing layout with new colors or phrasing. Twelve changed or left ambiguous an aspect the stored graph could not reliably bind. Implementers were given only the panel size, fingerprint and aggregate baseline while modifying the router. The same existing studio graph was the only scene lesson available in each arm. Each public ANPM-only call had the native teacher transport disabled, so a miss could not teach the test. [Frozen prompts](panel.json) · [Baseline source fingerprints](pre-router-hashes.json) · [Runner](exercise.py)

| Independent outcome | Before | After |
| --- | ---: | ---: |
| Correct new images from original pathway | 2/6 | 3/6 |
| Unsupported or ambiguous prompts deferred | 12/12 | 12/12 |
| Incorrect local acceptances of a control | 0 | 0 |
| Correct route and, where required, correct image | 14/18 | 15/18 |

Every accepted positive required the original graph ID, zero teacher positions, a freshly written Three.js module and an actual isolated SwiftShader render. We decoded the final PNG outside Chromium, reusing the original published thresholds at the same camera position. The new hues had to appear in the correct original object masks, with the other subject and background held stable. Every call used a temporary copy of the same checkpoint. We verified its files remained unchanged. A control receives credit for a deferral only. [Baseline outputs](before/verified.json) · [Final outputs](after/verified.json) · [Machine-readable case comparison](results.json)

| ID | Variation | Before | After | Outcome |
| --- | --- | --- | --- | --- |
| [p1](after/p1/scene.png) | Novel ordered color pair with original language | local | local | local image |
| [p2](after/p2/scene.png) | Second new ordered color pair | local | local | local image |
| p3 | Explicit referent and paraphrased camera instruction | defer | defer | missed positive |
| p4 | Reorders the complete lighting sentence to the beginning | defer | defer | missed positive |
| p5 | New syntax, synonymous verbs, and reordered spatial relation | defer | defer | missed positive |
| [p6](after/p6/scene.png) | Reordered tail sentences and reversed lighting phrase order | defer | local | new local image |
| n1 | Wrong depth order | defer | defer | correct deferral |
| n2 | Wrong horizontal relation under pronoun binding | defer | defer | correct deferral |
| n3 | Swapped relative size roles | defer | defer | correct deferral |
| n4 | Spatial relation to a different entity | defer | defer | correct deferral |
| n5 | Additional object of existing class | defer | defer | correct deferral |
| n6 | Negates a required lighting constraint | defer | defer | correct deferral |
| n7 | Unresolved alternatives for one material | defer | defer | correct deferral |
| n8 | Camera changes independently of subject colors | defer | defer | correct deferral |
| n9 | Added object and relation | defer | defer | correct deferral |
| n10 | Missing sphere with two ring mentions | defer | defer | correct deferral |
| n11 | Opposite visibility goal | defer | defer | correct deferral |
| n12 | Ambiguous spatial direction | defer | defer | correct deferral |

The original eight-case study was also audited against the saved teacher IDs, graph identity, PNGs and model positions. It reproduced 7/8 under the previous router. A genuine dual-material output passed; a replay, swapped colors, damage to the untouched subject and damage to the background each triggered rejection in a scorer sensitivity check. Pixel masks grade local appearance in this studio view. They do not grade aesthetics or other geometries. [Original score audit](original-audit.json)

The frozen grammar accepted reordering of the two final camera and lighting sentences in p6. In p3 its presentation parser stopped at “from a slight angle”. When p4 opened with lighting and p5 opened with “compose a still life in the studio”, both failed the initial scene-heading rule. These are the first observed rejection locations; subsequent clauses may have other unsupported forms. [Parser diagnostics](misses.json)
