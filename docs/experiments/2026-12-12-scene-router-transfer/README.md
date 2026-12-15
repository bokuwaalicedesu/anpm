# Can a reworded request reuse the scene Inkling already taught?

**The original studio panel improved from 7/8 to 8/8.** On a separate set of 18 requests the revised router served 3/6 supported images, up from 2/6, and correctly deferred all 12 incompatible or ambiguous requests. A separate teacher-supervision pilot tested what a learned router could add. [Original panel and pixel grades](evaluation.json) · [Independent evaluation](heldout/README.md) · [Teacher pilot](teacher-pilot/README.md)

## What failed

Inkling's initial scene had already exposed a numerical input for the ring's material. The original “green ring” edit succeeded. A second prompt requested exactly that edit but used “still life with”, “ring on a pale gray floor”, “in front of the ring” and “a slightly angled view”. The old binder compared each word and punctuation mark outside the material inputs against the admitted prompt. The first mismatch was “with” where the recorded prompt used a colon. It gave up before executing the graph. In the old teacher-enabled follow-up, the fallback cost 16.57 s of source generation and produced a separate scene. That run used another study store. [Original route with the teacher disabled](before-routing.json) · [Historical teacher-enabled fallback receipt](../2026-12-12-scene-pathways/runs/reworded-enabled/inference.json)

## What changed

The router still checks the direct material wording first. On a miss it can parse a two-object still life from both the saved descriptor and the new prompt. It binds object names to the graph's mesh and material IDs, then compares the directed relations, sizes, support, camera, lighting and background. Every clause must be accounted for. When the structures agree, the graph can accept new RGB values at the qualified material inputs. Existing v1 checkpoints work without a second lesson or a conversion. The language grammar is supplied in code. Inkling supplied the scene program and material values in the original lesson. The binder compares the requested layout to that lesson's description. Geometric faithfulness to arbitrary prompts would need independent scene evidence. [Binder](../../../research/scene-renderer/scene_constraints.py) · [Matched relationships and changed material](runs/reworded/inference.json)

For the formerly missed request, mesh 17 is the ring, mesh 25 is the sphere, and mesh 10 is the floor. The bound relationships say the ring is on the floor and that the smaller sphere is in front of and to the right of the ring. The view keeps the ring opening visible. The sole override sets material 16 to sRGB `#008000`. The selected graph has 51 nodes and 83 edges. Its executable representation is 788 bytes and the full scene payload is 1,237 bytes. The two green prompts produced byte-identical PNGs. Against the orange teacher image, 139,550 pixels changed by more than the frozen channel threshold. [Green ring with original wording](runs/ring-green/scene.png) · [Green ring with different wording](runs/reworded/scene.png) · [Original teacher image](runs/cold/scene.png)

## Measured in WSL

| Measure | Old router | Revised router |
| --- | ---: | ---: |
| Original frozen panel, expected route and required image | 7/8 | 8/8 |
| Original supported post-admission requests served locally | 4/5 | 5/5 |
| Fresh supported requests served with a correct image | 2/6 | 3/6 |
| Fresh incompatible or ambiguous requests deferred | 12/12 | 12/12 |
| Binding alone, original green edit | 11.48 µs | 11.49 µs |
| Binding alone, reworded green edit | 8.99 µs (miss) | 67.24 µs (hit) |

For the full eight-case rerun we used a fresh empty store, the ordinary local Inkling 2 Mini service in llama.cpp on the RTX 4070, one fresh Python process per case, and the same isolated 1024 × 768 SwiftShader renderer. The first request made one teacher call (248 prompt and 856 decode positions in 20.02 s), then qualified and saved the same graph ID as the historical study. Each subsequent request ran with the teacher disabled. Five reached that one graph. An ambiguous color and a move to the left both deferred. The original prompts, evaluator and image thresholds were unchanged. Independent negative perturbations also verified the scorer rejects the wrong object's color and damage to the background. [Original frozen panel](../2026-12-12-scene-pathways/panel.json) · [Grader audit](heldout/original-audit.json) · [Run log](run.log)

For the reworded green edit, one measured request took **6.64 ms** through JS generation (including graph lookup, validation and emission) plus **982.4 ms** in the software renderer. The binder microbenchmark used 31 interleaved batches of 150 calls per case. Neither timing is a renderer speedup. The recovered original-store trial disabled the teacher transport and used one archived graph. For the fresh panel, each arm verified file hashes against its original checkpoint, emitted fresh modules and rendered every accepted image. The new set was sealed separately before the repair and graded after the production source was frozen. [Binding timings and scope](binding-cost.json) · [Original checkpoint after repair](after-routing.json) · [Independent case-by-case results](heldout/results.json)

## Where teacher training belongs

Train a small router to propose a graph and bind language to its inputs. Keep the execution decision tied to concrete role, direction, object count and material constraints. Collect an unfamiliar phrase from a real fallback alongside the teacher's proposed roles. Test that proposal by swapping the two objects, changing the material, reversing the relation and adding a negation. Store independently verified examples in both directions. Train periodically off the inference path, and evaluate on wording and scene families left out of training. Track supported coverage, wrong local acceptances, and new correct local requests per 1,000 teacher positions.

A separate pilot used a hand-authored cone/box scene with known geometry. One real Inkling call labelled 16 examples for 417 positions. Two labels disagreed with the independent reference. On 22 held-out prompts, a verified phrase/role matcher served 6/10 supported cases with zero false accepts on 12 controls. A looser learned matcher served 7/10 and wrongly accepted two controls. The pilot verified arguments and emitted JS. Only the studio studies above rendered and graded pixels. A batch of similar teacher prompts by itself would miss the distinction between being left of an object and **touching** its left side. [Training and testing protocol](teacher-pilot/README.md)

## Reproduce

Run the following from the WSL checkout. Each rerun creates its own temporary checkpoint. The grader checks the original frozen dataset hash. Supply separate unused paths to retain additional copies.

```bash
p=docs/experiments/2026-12-12-scene-router-transfer
base=docs/experiments/2026-12-12-scene-pathways
scratch=$(mktemp -d)
bash scripts/dev.sh run python "$base/run-panel.py" --runs "$scratch/runs" --store "$scratch/store"
bash scripts/dev.sh run python "$base/evaluate.py" --runs "$scratch/runs" --output "$scratch/evaluation.json"
bash scripts/dev.sh run python "$p/check-routing.py" --out "$scratch/routing.json"
sha256sum -c "$p/production.sha256"
```

In the desktop app, **Experiments → 21 · Scene context routing** shows the comparison. **Inference → Render image… → Examples → Green ring · different wording** runs the repaired case. Select **ANPM only · original studio** to use the single frozen study graph. Its inspector shows the relationships used to accept it. In ordinary **ANPM only**, the live personal store has four scene records. An earlier lesson for the exact reworded request takes precedence and returns a different 48-node graph's image. For other wordings, multiple eligible personal scenes can cause a deferral. [Personal desktop trace](native-personal-dialog.md) [Execution trace](runs/reworded/inference.json)

## Where the image-generation nodes live

The personal **Scene generation** domain has one admission per scene description. Each admission references an immutable binary with the scene-construction instructions. The previous Memory view displayed the admission marker and its digest as ordinary steps. Opening the referenced binary exposes the operation IDs, literals, directed operands and mutation ordering that generate the scene. Edges inside these scenes encode construction and dependencies. Cross-pathway dendrites have their own semantics.

| Personal scene | Graph ID prefix | Instructions | Internal edges | Executable bytes |
| --- | --- | ---: | ---: | ---: |
| Original studio, tangerine ring and cobalt-blue sphere | 9dea2203 | 51 | 83 | 788 |
| Green ring and cobalt-blue sphere | ab08004a | 48 | 78 | 719 |
| Green ring and red sphere | 0c44726f | 48 | 78 | 712 |
| Lighthouse | 6593b9ec | 87 | 125 | 1,425 |

For the original studio, geometry #15 and material #16 feed ring mesh #17. Sphere geometry #23 and material #24 feed sphere mesh #25. The return instruction #50 receives the scene and perspective camera #5. Selecting the ring material shows the stored orange. The green edit overrides that instance's color for the request, as recorded in the Render image inspector. Selecting a material in personal Memory reads the learned value. [Original decoded nodes and edges](runs/cold/scene-graph.json) · [Green request's material override](runs/reworded/inference.json)

Open **Memory → Image graphs** and choose the tangerine-orange studio in the pathway picker. **Nodes → Materials → #16** selects its ring material. **Neighbors only** and **Follow edge** let you go directly to ring mesh #17. A successful personal render also has **Show graph in Memory**. We verified that clicking it in the running WSLg code opened the corresponding admission and 51-node graph. [Cross-page verification](render-to-memory.json)

![Personal Memory showing ring mesh 17 and adjacent nodes](memory-scene.png)

The 1280 × 825 screenshot is from WSLg with the original scene open and **Neighbors only** selected. The interactive check counted all 51 scene nodes and all 83 internal edges in the full view before filtering. It followed the material connection and selected the material in 2D. All personal checkpoint files retained their original hashes. [Native viewer receipt](native-memory-scene.json)
