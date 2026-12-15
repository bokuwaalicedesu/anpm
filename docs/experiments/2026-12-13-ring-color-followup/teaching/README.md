# What the teacher learned from the orange and blue ring

The original Inkling worker accepted the reconstructed blue scene, classified the request as **NEW_SCENE**, and published zero edit rules. It saw fourteen candidate graphs but had no record of which one the user was looking at. The parent was the orange ring with a red sphere. The child was a newly generated blue ring with a red sphere. Both had qualified material ports. Their ring mesh and material IDs differed, and Inkling added bases to the child. Neither the changed pixels nor the positions in those two instruction lists can establish a portable edit instruction. [Original worker receipt](personal/historical-worker.json) · [Chronology of the same conversation](personal/conversation-order.json)

## What now happens automatically

When an ordinary image request falls back to Inkling and the generated scene qualifies, the image harness submits its current conversation parent alongside the independently reconstructed child. The earlier history had no parent reference attached to its queue entry. For this experiment we recovered the immediately previous sealed revision in that conversation and submitted both existing artifacts through the same default teaching entry point. No fresh whole-scene teacher generation was needed to review the historical case. [Replay](replay.py) · [Enriched receipt](revised-personal/inference.json)

1. The worker verifies the conversation and canvas, parent module and applied color overrides, teacher receipt, compiled child, reconstruction evidence and active source records. Both shape inventories must differ beyond colors, names, order and lighting. The complete descriptions must specify one changed paint argument. Additional requested changes withhold this inference.
2. Inkling compares the two requests and nominates a property and object. It must nominate the correct alternative when another object is requested and distinguish a single recolor from a recolor plus camera motion. It then chooses the mesh separately in each scene. The compiler identifies the actual diffuse material owned by that mesh and checks exclusive ownership. Mesh IDs and material IDs come from the graphs. They are never guessed or transferred from one graph to another.
3. A passing rule binds the named object and its verified primitive family to the existing named-color edit operation. The router persists it using its normal binary publication path. On a third scene it checks that the training sources remain admitted, that the new descriptor grounds the requested noun and that its mesh owns a single private paint material. It resolves the actual material on this scene.
4. The framework supplies the supported property, color vocabulary, named-edit grammar, counterfactual checks and graph executor. Inkling supplied **RING_COLOR**, selected the alternate object on a changed question, and chose **mesh 17 on the parent** and **mesh 31 on the child**. The compiled material ports were 16 and 30 respectively. The six background votes used 744 teacher positions; queue-to-receipt elapsed time was 29.50 seconds, including batching. [Verified rule and votes](revised-personal/worker.json) · [Recomputed qualification](final-replay.json)

A previous five-vote version missed the multiple-edit control and abstained on one mesh. It published zero rules. The verifier now asks a separate question about the number of requested changes and gives numbered object-and-geometry rows for identification. Both failed votes and the earlier result remain available. [Withheld lesson](personal/worker.json) · [Question diagnostics](diagnostic-questions.json)

## What required the new rule

| Public request | Before the rule | After the rule | ANPM graph time | Software rendering |
|---|---|---|---:|---:|
| Paint the ring teal, on the orange source | Deferred | ANPM only | 2.82 ms | 937.60 ms |
| Make the ring gold, on a separate green-ring composition | Deferred | ANPM only | 1.59 ms | 890.03 ms |
| Named sphere edit, ambiguous pronoun, compound edit, plural target, wrong conversation | 5/5 deferred | 5/5 deferred | — | — |

Each elapsed time is one observation; these are edit executions and renders on existing images. The original full sentence from the screenshot already works through the conversation template after the earlier repair. Removing the learned router bank still lets that full restatement run. With the bank present, the trace also identifies the independently verified role and explicitly records that this role was optional for the template execution. The two short named edits in the table needed the new rule. [Before](personal/before.json) · [After](revised-personal/after.json) · [Full-restatement ablation](restatement-ablation.json)

For transfer we froze a third graph from an independent Inkling generation before collecting the learning judgments. With the teacher blocked, its ring changed to gold while the blue sphere, floor, camera and other details stayed in place. An independent mesh mask found **92,590 changed pixels inside the ring and zero changes among 693,842 protected pixels**, including the 26,768 visible sphere pixels. The graph execution consumed zero Inkling positions. [Frozen test](panel.json) · [Third-scene measurements](transfer.json) · [Original image](revised-personal/transfer-source/scene.png) · [Edited image](revised-personal/after/changed-scene/scene.png)

An independent evaluator froze eight other named requests and twelve controls on two additional scene lineages before the rule became available. Six of eight fresh edits rendered correctly with the rule. Removing that rule reduced successful edits to zero of eight. All twelve controls deferred. Both misses included a second clause that explicitly preserved an object. No tuning followed that reserve. [Independent assessment](../independent/README.md)

## A new fallback taught a different target

A separate scratch store contained the source scenes and no learned named-paint rules. We used a new user request with “Make the same studio still life” and a green sphere. An initial run exposed a dispatch bug: the image dialog interpreted the whole scene description as a short edit and deferred before reaching Inkling. The corrected dispatch preserves short edit commands while sending full scene descriptions with an explicit same-composition introduction through normal generation. [Prospective test plan](prospective.json) · [Original deferral](prospective-run/outcome.json)

On the repeat, the ordinary request fell back, produced a new qualified teacher graph, and automatically queued the exact parent and child. The new teacher generation used 308 prompt and 844 decode positions in 14.52 seconds. Rendering took 1.10 seconds. Inkling then nominated **SPHERE_COLOR** and selected the corresponding meshes on the original and independently generated composition. All six background votes passed, consuming 729 teacher positions. The public follow-up “Paint the sphere navy” went from deferral to ANPM only, with 1.36 ms graph execution, 1.09 s software rendering and zero teacher positions. The scratch store kept this sphere lesson separate from the original personal-store sphere control. [Fresh teacher fallback](prospective-rerun/fallback/inference.json) · [Automatically acquired rule](prospective-rerun/worker.json) · [Follow-up comparison](prospective-rerun/outcome.json)

The scope is explicit named changes to a qualified private diffuse material. Unresolved pronouns, multiple properties, unsupported visual effects, object relocation and shared paints require different evidence. The automatic worker consumes qualified scene fallbacks. A short edit without a compatible admitted relationship can still ask for clarification or defer without generating a teacher scene. [Tests](tests.log)

## Reproduce in WSL

The historic replay uses the original persistent source assets identified in the frozen panel. Choose empty output directories. The first block reacquires the historical evidence through the normal worker and rechecks the public edit path. The second block starts an independent scratch store and generates a fresh child with Inkling.

```bash
export PYTHONPATH=scripts:research/scene-renderer
p=docs/experiments/2026-12-13-ring-color-followup/teaching
out=$(mktemp -d)
ANPM_ROUTER_TEACHING=off bash scripts/dev.sh run python "$p/replay.py" before "$out/historical"
bash scripts/dev.sh run python "$p/replay.py" ask "$out/historical"
bash scripts/dev.sh run python "$p/replay.py" wait "$out/historical"
bash scripts/dev.sh run python "$p/replay.py" after "$out/historical"
ANPM_ROUTER_TEACHING=on ANPM_ROUTER_MAX_WAIT_S=0 bash scripts/dev.sh run python "$p/live-pair.py" "$out/new-scene"
```
