# Recolor the ring in the same conversation

The user rendered a large orange ring with a smaller red sphere, then restated the scene and changed the ring to blue. The previous image already carried an override to keep the sphere red. The scene router originally resolved full descriptions against the entire admitted store, with no previous revision. Several layouts satisfied this description. Inkling consequently produced a different scene and admitted another graph. The stored prompt, camera, geometry and 14 original scene IDs account for the result. No random seed participates in this lookup.

## Preserving the earlier composition

The new serving rule first checks the previous revision's conversation, canvas, PNG digest, program identity, and emitted module digest. Its admitted material template must consume the full prompt. Geometry, positions, camera, floor, shadows, and background all have to match. ANPM compares the bound colors with the actual previous values. A single changed port must belong exclusively to its qualified mesh. An identical repeat can use the same revision. Other full descriptions continue through normal scene resolution. Short “make it blue” commands use their existing teaching and admission route.

The earlier teacher lesson supplied the scene operations, observed colors and connected materials. The compiler verified the ports and reproduced the original teacher pixels. Selecting an eligible previous composition from these records is a deterministic serving rule introduced in this repair. The contrastive teacher experiment handles learning from the failure separately.

## Results

Using a disposable copy restored to the 14 scene IDs recorded at the original miss, the earlier implementation deferred with “Several admitted scenes match this request.” On the same corpus, the ordinary ANPM-enabled renderer now used the prior orange layout. Mesh 17 read its new blue from material 16 and mesh 25 retained its red material. The graph and teacher-position count remained the same on a repeated edit.

| Observation | Original teacher fallback | ANPM on the pre-admission corpus |
| --- | ---: | ---: |
| Generation or graph time | 19,282.17 ms | 5.10 ms |
| Teacher prompt / decode positions | 303 / 1,030 | 0 / 0 |
| New render | Different model-generated layout | Previous layout with blue paint |

These are single observations from separate runs. The ANPM PNG took a further 958.46 ms to render at 1024 × 768 using local WebGL2 and SwiftShader.

We rendered a separate flat mesh-ID pass with the original camera and occlusion. Of 139,578 visible ring pixels including antialiased edges, 139,569 changed. All 646,854 pixels outside the ring stayed bit-identical, including all 45,228 sphere pixels with no ring contribution. Nine controls covered another chat, an explicit new scene, placement, shape, viewpoint, negation, a condition, a different canvas, and two simultaneous color changes. None selected the parent. A new teal variant and an exact repeat both selected it. [Pixel checks](pixels.json) · [Controls](controls.json) · [Pre-fix result](before/replay.json) · [Post-fix result](after/replay.json) · [Native rendering receipt](after/blue/renderer.json)

The original button-click assets and the sealed revisions are under the WSL user's scene experiment directory, named in [the replay script](check.py). The study archives a copy of each displayed PNG. [Previous orange image](assets/orange/scene.png) · [ANPM blue image](assets/anpm/scene.png) · [Original Inkling blue image](assets/inkling/scene.png)

From the checkout use `PYTHONPATH=scripts:research/scene-renderer bash scripts/dev.sh run python docs/experiments/2026-12-13-ring-color-followup/verify.py` to rerun the mask and controls. The replay script intentionally requires a new output directory for each full renderer invocation.

## What Inkling taught after the fallback

The persistent router journal now has a separate teacher decision for this specific orange-to-blue pair. The personal teacher identified the diffuse-color property on ring mesh 17, material 16, and independently identified ring mesh 31, material 30, in its newly generated scene. The initial nomination was withheld. The qualified decision includes the changed-target control and the extra-instruction control. On the previously separate gold-ring example, ANPM followed the learned material relationship with zero Inkling positions. All 92,590 ring pixels changed and all 693,842 protected pixels remained identical. [Independent third-scene results](teaching/transfer.json)

In **Training → Router teaching**, the latest scene edit review shows the source and changed endpoints, the teacher votes, admission decision and any independently linked third-scene result. In **Render image**, the run detail reads the durable review after an ordinary fallback and updates when the background worker completes. Reopening the last render in the same chat can also display its decision. The holdout result is matched by the exact work ID. [Training screenshot](training-review.png) · [Reopened original result](image-review.png) · [Native desktop check](native-review.json)

The default worker now also receives the parent revision when a qualified child comes back from Inkling. On two held-out scenes the learned ring role served six of eight recolors. Removing that specific rule returned the score to zero. A separately generated sphere fallback qualified a second role and answered a new navy-sphere edit using ANPM. The original result's native teaching tab shows the ring evidence. [Independent before and after](independent/README.md) · [Fresh sphere fallback](teaching/prospective-rerun/outcome.json) · [Native teacher review](image-review.png)
