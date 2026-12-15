# The floating island, from an unfinished bridge to a repeatable scene

The original native desktop request asked Inkling to generate a floating island with a wooden cabin, pine forest, waterfall, small lake and wooden bridge. Its 210-position input fit, but the UI's fixed completion ceiling stopped Inkling after exactly 1,728 sampled tokens. Its last line ended inside a bridge-post coordinate. Without a complete module, the renderer never ran. [User's saved request](user-attempt.json)

## Capacity and first render

The personal native service now has one 4,096-position context. Auto measures the actual templated input, leaves eight positions for framing, and uses the remaining capacity for generation. Lower ceilings can be set for an experiment. ANPM hits have no token-budget negotiation or Inkling request. The measured increase across model, KV, recurrent and compute buffers was 73.19 MiB on the 12 GB RTX 4070. The resolved limit, sampled tokens and actual prompt/decode positions are recorded separately. [Environment and measurements](context.md) · [Budget tests](token-budget-tests.log)

| Attempt | Sampled output / available ceiling | Generation | Visual assessment |
| --- | ---: | ---: | --- |
| Original personal request | 1,728 / 1,728 | 33.35 s | Truncated before rendering |
| Same prompt and original teacher instructions with Auto | 2,414 / 3,878 | 42.80 s | 4/6. The image hid the lake and waterfall. |
| Composition and visibility guidance | 3,450 / 3,860 | 63.47 s | 5/6. The camera cropped the rock underneath the island. |
| Wider framing instruction, another independent generation | 3,087 / 3,816 | 65.03 s | 3/6. The complete silhouette was visible, but terrain hid other features. |
| Selected teacher revision of the 5/6 scene | 75 / 768 **additional** | 3.09 s for the accepted edit | 6/6 recognizable in a qualitative inspection. The waterfall remains a stylized blue column above a foam pool. |

These are individual generations with the same natural-language request. They use the same independent 1024 × 768 software renderer. The first three rows with complete images are separately preserved. The final row is a reviewed multi-turn result. Its camera framing, parameters and source chain come from two teacher observations. [First PNG](first/scene.png) · [Second PNG](composed/scene.png) · [Third PNG](framed/scene.png) · [Selected PNG](reviewed/scene.png) · [Element-by-element inspection](visual-inspection.md)

## Review and admission

A reviewer identified the cropped underside and weak water contrast in the second draft. The draft also used random tree rotations. We asked Inkling to revise those parameters while keeping its geometry. One free-form edit did not meet the edit contract, a structured attempt exhausted its budget on whitespace, and another kept the old camera. We preserved the rejected attempts. The accepted numerical answer changed the camera and target, rotated the base, chose a fixed tree rotation and set the stream color. A deterministic transformation bound those values to the specified slots in Inkling's original module. No edited PNG was supplied to ANPM. [Edit contract and transformation](edit-parameters.py) · [Accepted teacher answer](reviewed/answer.txt) · [Source chain](reviewed/source-chain.json)

We authenticated both native teacher observations and their source digests, compiled the resulting scene, and rendered it again from the numerical graph. Pixel bytes, renderer metadata and scene statistics agreed before admission into the personal store. The resulting program holds 452 instructions and 747 edges, with 85 meshes. The packed binary occupies 8,010 bytes including its binding and header. This is a fixed composition. Changing the size of the lake, the bridge material or the presence of the forest deferred. [Admission](qualification/admission.json) · [Scope controls](graph-audit.json) · [Verification script](publish-reviewed.py)

The ordinary native **Render PNG** button in **ANPM enabled / Auto** mode reopened the personal store and produced a byte-identical image. It spent 19.51 ms executing the graph and 1,009.71 ms rendering on the CPU, with zero prompt or decode positions in Inkling. A separate fresh-process repeat took 9.82 ms and 900.77 ms respectively. These times cover execution and rendering separately; they are two observations. **Show graph in Memory** opened the corresponding program in 2D and 3D. [Desktop verification](desktop-fixed-composition.json) · [Independent repeat](repeat/result.json)

The isolated renderer suite passed all 54 tests with the real software rendering check enabled. [Renderer tests](renderer-tests.log)
