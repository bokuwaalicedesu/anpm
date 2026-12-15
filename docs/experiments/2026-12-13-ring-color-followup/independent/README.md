# Independent conversational paint test

The [panel](panel.json) was sealed on December 13 before the named-color teaching rule was available. The two source images come from prior ANPM-only renders. Their graph IDs start with `ab08004a` and `abd2bddd`. Their torus radii are 1.35 and 1.15 and both use 0.34 tubes. The two teacher qualification images have 1.35 radii and 0.42 tubes. Both reserve sources also differ in program digest and geometric lineage from the teacher's sources.

Each request starts from the same sealed source in its own conversation. All other state and camera parameters are held fixed. The historical source files predate automatic revision seals, so the harness seals disposable copies, checks that the graph emits the exact archived module, and verifies the PNG digest. Every edit enters the ordinary ANPM-enabled scene harness. Any attempted teacher call raises before inference. No lesson is admitted from this reserve.

A positive counts only if ANPM names the learned relation, preserves the source graph and exact parent revision, changes only the torus material to the independent CSS value, changes visible torus pixels, and keeps every other pixel bit-identical. A separate WebGL pass renders only the target mesh mask with the original camera and occlusion. Controls probe an untaught target, both objects, a condition, a second operation or a different conversation. A deferred positive remains a miss.

Before publication, the pre-learning 42-rule bank served **0/8** requested edits and deferred **12/12** controls. Each receipt is archived beside the rendered source and its mask. [Before](before/results.json) · [Panel digest](panel.sha256)

## After the teacher published its rule

| Follow-up | Green source | Violet source |
| --- | --- | --- |
| Make the ring pink. | Correct · 2.51 ms | Correct · 1.45 ms |
| Repaint the ring olive. | Correct · 1.39 ms | Correct · 3.24 ms |
| Change the ring's color to #33ccee. | Correct · 1.33 ms | Correct · 1.34 ms |
| Make the ring navy. Leave the sphere just as it is. | Deferred | Deferred |
| Six protected-object, multi-edit, conditional and session controls | 6/6 deferred | 6/6 deferred |

ANPM passed **6/8 requested edits** and **12/12 controls**. Six accepted requests recorded zero teacher positions. The timings above cover edit resolution and source generation. The software renderer separately reported 527–618 ms per PNG within its Chromium worker. On every successful edit of the green source, all 106,012 visible torus pixels changed. The violet source had 118,475 changed torus pixels. No pixel outside either torus changed. This includes 48,764 and 60,576 visible sphere pixels, respectively. The two-sentence preservation instruction exceeded the current single-edit parsing rule. It remains an explicit missed positive in this study.

The exact original 42-rule bank restored on an otherwise identical copy returned to **0/8 requested edits and 12/12 control deferrals**. The new bank differs by one named ring rule linked to the original parent and teacher-generated blue source. The paired test used the same admitted scene programs, software, deterministic context-serving rule and immutable geometry in both arms. This establishes a dependency on the learned selector within this narrow task. Existing code still interprets supported English edit forms and produces material overrides; the experiment measures learned object binding.

[Published-bank results](after/results.json) · [Ablation](ablate/results.json) · [Rule and bank identities](ablation-input.json) · [Pink on the green source](after/0/pink/scene.png) · [Hex color on the violet source](after/1/hex/scene.png)

To reproduce with a new empty output directory, copy this study folder without its `before`, `after`, and `ablate` output subdirectories to a sibling under the same experiment. Supply the archived published `after/model.bin` using `paired.py --bank`. Run with `PYTHONPATH=scripts:research/scene-renderer` and the Python environment from `bash scripts/dev.sh run`. The published bank expects the original admission and source graph files, so preserve the authentic local scene store.
