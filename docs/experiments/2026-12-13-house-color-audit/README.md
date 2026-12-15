# When a house recolor reaches Inkling

The user's archived plain red and green house requests both reached Inkling. Each produced a PNG. At that time, qualification stopped on an unsupported JavaScript call. The archived red source clones a window using `window.clone()`. The separately generated green source uses `win1.clone()`. The renderer could draw these programs, while the ANPM compiler of the time could not retain them. Two subsequent plain red requests with the teacher disabled deferred. [Red run log](assets/red/original-run.log) · [Original green run log](original-green-run.log) · [Archived red source](assets/red/scene.mjs)

The personal runs are under `~/.local/state/anpm/experiments/scene-images`. Plain red is `20261212-233017-nd5fkt2n`, and plain green is `20261212-233044-n7kelnhk`. Two later red descriptions qualified separately. The green house with no windows and the green house with glass windows each reused the corresponding graph with zero Inkling positions. The descriptions produced different graph IDs. A prior change required preserving the floating island and repainting its cabin. The original island graph has zero editable ports. The new teacher program for the red cabin was also withheld. Its first unsupported operation in today's compiler is a comparison used in positioning bridge posts. These are three distinct failure locations.

## Requalifying the original evidence

In WSL we copied the current personal store and the archived red assets into a temporary directory. We verified the original completed teacher request against the native receipt. Before qualification, the copy missed plain red, plain green, “Make it blue” and the edited island. We ran the current `generate.qualify` entry point on the archived red scene, then `generate.run_scene` in ANPM-only mode against the copy for full green and blue prompts. The teacher was disabled during these tests. All renders used the existing 1024 × 768 isolated software renderer. The evidence copies below contain the original red teacher image and the newly rendered variants. [Qualification record](qualification.json) · [Green run](assets/green/inference.json) · [Blue run](assets/blue/inference.json)

| Observation | Result |
| --- | --- |
| Red rebuilt from graph | Exact PNG SHA-256 match with the teacher PNG |
| Recovered graph | 48 nodes, 72 operand edges, 708 graph bytes, 930 bytes including descriptor and header |
| Editable target | Mesh 14, named `house`, owns material 13 |
| Green | 8.66 ms graph execution, 849.15 ms isolated renderer, zero teacher positions |
| Blue | 1.89 ms graph execution, 822.94 ms isolated renderer, zero teacher positions |

A separate check decoded the PNGs with the repository’s pinned PNG decoder and compared the RGBA values at every pixel. Each edit changed the same 83,506 of 786,432 pixels. The green and blue emitted programs differ on the color argument of material 13. These facts establish a controlled edit on this particular source graph. A semantic correctness test on another house still needs independent identification of its walls and protected parts. These individual timings are diagnostic observations. [Pixel measurements](comparison.json) · [Red](assets/red/scene.png) · [Green](assets/green/scene.png) · [Blue](assets/blue/scene.png)

The current compiler can also lower the independently generated green program, yet it names its main wall mesh `body`. The current binder finds no unambiguous `house` role in that program. The render dialog also submits each prompt and store without a parent scene revision. A short follow-up such as “make it blue” therefore has no established source through that interface. The requalified plain house lives only in the experiment copy. [Current color binder](../../../research/scene-renderer/scene_binding.py) · [Current render dialog](../../../scripts/moc_scene_desktop.py) · [Proposed learning criteria](../../teaching-criteria-proposal.md)
