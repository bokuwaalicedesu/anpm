# Teaching a conversational house recolor

In one desktop conversation, ask **Generate a red house**, then **make it blue**. On the measured red house, ANPM followed a learned connection from the subject to mesh 14 and material 13. It preserved the original camera, lighting, roof, windows, door and background. A subsequent **make it orange** used the blue revision as its parent. Starting a new conversation and saying **make it blue** requested a source image. [Native desktop inspection](native-desktop.json)

| Source and test | Result | Scene code or graph execution | Software rendering |
| --- | --- | ---: | ---: |
| Red house, second consecutive Inkling-only edit | New program and image. Protected samples changed | 18,561.66 ms | 768.06 ms |
| Red house, ANPM-only edit | Mesh 14 → material 13. Blue walls | 0.960 ms | 758.12 ms |
| Different green house, ANPM-only edit | Mesh 23 → material 17. Blue walls | 1.294 ms | 756.51 ms |

These are individual measurements on the same WSL workstation, at 1024 × 768 with Chromium WebGL2/SwiftShader. The second Inkling call received the original source and the edit instruction, and used 1,177 prompt and 920 decode positions. Both ANPM edits used zero teacher positions. Rendering includes the isolated software-rendering process. Compare generation and rendering separately when investigating latency. [Inkling request](inkling-2/inference.json) · [Red ANPM request](final/red1/inference.json) · [Green ANPM request](final/green1/inference.json)

## What the teacher contributed

1. We recovered two genuine Inkling-generated scenes and checked each original JavaScript module against its local native completion, request ID and source digest. The red house has 48 compiled instructions. The independent green house has 79, including foliage and a different wall geometry, camera and house structure. Both baseline graphs reproduced the original teacher PNG byte for byte.
2. For the first scene Inkling received a mesh inventory and nominated the primary exterior. In a separate call it saw the original program and selected the exterior's color literal. Verification required a unique private material, agreement between both observations and a genuine image change. We edited the single nominated literal in the original source, rendered it, then required its PNG to match the graph's corresponding intervention. The resulting seed connection was scene-local. Qualification took 7.43 s including the two teacher calls and reconstruction renders.
3. From the verified seed, ANPM selected a rule from a small predefined structural vocabulary. Here the rule selected the unique largest box mesh. Before teacher labeling on the second scene, it recorded the rule, its predicted mesh 23 and material 17 in a persistent challenge. Inkling called that mesh from a list and independently nominated literal 0x2f8f3a from the source. The change and preservation checks passed again. Only then was the house primary-paint relation promoted. Green qualification took 8.68 s. The scene-local serving link occupied 96 encoded bytes per graph. That excludes compiled scene bytes, shared indices and SSD evidence. [First lesson](final/teacher-red/learning.json) · [Independent challenge and second lesson](final/teacher-green/learning.json)
4. The rule's scope is the primary paint of the qualified subject. Serving requires the selected scene's verified port, matching session revision, single material owner, one target and one color. Changes of paint or variable names on the original program cannot earn a second-source promotion. A new layout, several owners, a textured facade, a roof edit or multiple coordinated edits need their own evidence.

## External checks

The grader defined two wall regions and six protected regions on each **original** teacher PNG. Its labels were withheld from the teacher and the learner. All 16 region tests passed. Every sampled wall pixel changed and became blue-dominant. Every sampled protected pixel stayed identical. On the red house the local edit changed 83,506 of 786,432 pixels across the full image. The warmed Inkling-only edit changed all 786,432 under the same exact-pixel comparison, including the interiors of all six protected patches. This is a strict preservation test. [Independent panel](panel.json) · [Region measurements](final/graded-regions.json) · [Red original](final/teacher-red/scene.png) · [Red edited by ANPM](final/red1/scene.png) · [Red edited by Inkling](inkling-2/scene.png) · [Green original](final/teacher-green/scene.png) · [Green edited by ANPM](final/green1/scene.png)

Eight guard cases correctly deferred before rendering. We tested a different conversation, an empty conversation, a roof edit and a combined color/camera change on each house. Seven native desktop checks passed, including two ANPM-only renders, the displayed mesh/material connection, parent revision, and safe handling of a new chat. The renderer module suite passed all 60 tests, including the OS sandbox and the conversational regressions. [Guard cases and revision chain](final/rows.json) · [Native UI results](native-desktop.json) · [Renderer test output](renderer-edits-tests.log)

The experiment tests transfer to one structurally different house. It supplies limited evidence about candidate rules that generalize beyond that example. The first teaching stage knows how to ask about the primary paint of a single described subject. Other editable properties need domain-appropriate verification.

## Reproduce in WSL

From the checkout in Ubuntu-20.04 WSL, select two fresh output paths. The replay validates the original logged teacher events, performs two new teacher observations per house through the configured server, and grades independent image regions.

```bash
study=docs/experiments/2026-12-13-conversational-recolor
work=$(mktemp -d)
bash scripts/dev.sh run python "$study/replay.py" --out "$work/observations" --store "$work/pathways"
bash scripts/dev.sh run python "$study/grade.py" "$work/observations"
```

For an offline reproduction with the same archived teacher observations add `--reuse-receipts`. The two original completed generations and their four observation receipts must exist in the local native events journal. [Reproduction code](replay.py) · [Grader](grade.py)
