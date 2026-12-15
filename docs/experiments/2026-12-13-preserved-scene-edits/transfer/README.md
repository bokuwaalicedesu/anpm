# Can a ring lesson transfer to a sphere?

A fresh Inkling scene contained an upright ring and a smaller orange sphere in front and to its left. The first unfamiliar scene took 311 prompt and 877 decode positions. ANPM reconstructed its source PNG byte for byte. Inkling had already taught a separate named-paint connection for the sphere using two other scenes. This experiment asked whether ANPM could combine that connection with a new lesson about preserving another object.

## Frozen design

The independent scene description, two edit prompts and six negative controls were frozen at 14:28 Japan time. A matched-construction diagnostic was frozen separately at 14:34, before the preservation rule became available. It retained the teacher's sentence construction and exchanged the object roles. The qualified rule came from a separate worker. Each test request used the public scene entry point in ANPM-only mode with the teacher blocked and a fixed parent revision. The source generation, rule qualification and independent transfer have separate receipts. The two new complete prompts were unseen, though the teacher had qualified the shorter protection phrase “keep the … unchanged.” These tests establish composition across target, color and clause order within that vocabulary.

| ANPM bank | New compound prompts | Swapped object roles in taught wording | Simple sphere edit | Controls deferred |
|---|---:|---:|---:|---:|
| Named paint for ring and sphere | 0/2 | 0/1 | 1/1 | 6/6 |
| Both named paints plus preservation | 2/2 | 1/1 | 1/1 | 6/6 |
| Remove preservation only | 0/2 | 0/1 | 1/1 | 6/6 |
| Remove sphere paint only | 0/2 | 0/1 | 0/1 | 6/6 |

Each arm began from the same acquired scene store in a fresh process. Each test started on the same unedited revision. The wrong-chat test received that parent image with a different conversation ID. The remaining controls tested removing the ring, a conditional edit, resizing the sphere, contradictory colors for one target and an absent cube. All edit and control requests together used zero Inkling positions.

## Pixel and timing results

An independent mesh-ID render preserved camera, geometry and occlusion. Green coverage identified the visible sphere and red identified the ring. RGBA was compared at every pixel. In each successful edit all 58,336 sphere pixels changed and all 728,096 other pixels remained identical to the source, including 109,793 ring pixels without mixed edge coverage. The material override and attached parent revision were verified independently of the color comparison.

| Request | ANPM decision and graph | Software render | Target RGB |
|---|---:|---:|---|
| Paint the sphere teal and keep the ring unchanged. | 2.68 ms | 624.82 ms | #008080 |
| Keep the ring unchanged and paint the sphere purple. | 1.59 ms | 587.89 ms | #800080 |
| Make the sphere salmon. Leave the ring just as it is. | 1.77 ms | 605.89 ms | #FA8072 |

Each time is one observation. ANPM's timer excludes the separate Chromium render. These figures describe this WSL host. All images used the same 1024 × 768 software renderer, including the mask. The baseline deferred on these three compound prompts, so there is no before-training output image for those cases. During diagnostic setup another concurrent study occupied the renderer. That attempt is retained in `renderer-contention-attempt/`. The final arms ran sequentially with fresh stores.

The earlier ring-only study retained its original controls, including requests involving a sphere that the original bank had no authority to recolor. That panel improved from 6/8 to 8/8 while still deferring 12/12 controls. Its independent wording reserve improved from 0/2 to 1/2, with 9/9 controls deferred. “Repaint the ring olive. The sphere should stay the same.” still deferred in that evaluation. [Ring comparison](../panel/comparison.json)

## Evidence and reproduction

- [Frozen prompts](frozen.json) and [checksum](frozen.sha256). [Separately frozen diagnostic](role-swap.json) and [checksum](role-swap.sha256).
- [Teacher acquisition](acquired.json), [source image](acquired/scene.png), [mask](target-mask/scene.png) and [pixel grades](pixel-grades.json).
- [Before](before-with-role-swap/results.json), [qualified](after/results.json), [without preservation](without-preservation/results.json) and [without sphere paint](without-sphere/results.json). Each archived bank records the exact lesson sources. [Qualified worker receipt](../teaching/attempt-3/decision-0.json)
- [Teal](after/sphere-1/scene.png), [purple](after/sphere-2/scene.png) and [salmon](after/role-swap/scene.png) outputs. The native desktop study offers parent-versus-result and baseline-versus-trained views.

Run from the Linux repository root. The retained source checkpoint avoids a new Inkling generation. Give each repetition a new output directory.

```bash
study=docs/experiments/2026-12-13-preserved-scene-edits
out=$(mktemp -d)
export PYTHONPATH=scripts:research/scene-renderer
flock /tmp/anpm-preservation-study.lock bash scripts/dev.sh run python "$study/transfer/arm.py" before-two-authorizations --out "$out/before"
for arm in after without-preservation without-sphere; do
    flock /tmp/anpm-preservation-study.lock bash scripts/dev.sh run python "$study/transfer/arm.py" "$arm" --keep "$study/teaching/attempt-3/decision-0.json" --out "$out/$arm"
done
bash scripts/dev.sh run python "$study/transfer/pixels.py"
bash scripts/dev.sh run python "$study/transfer/desktop.py"
bash scripts/dev.sh run python "$study/transfer/native.py"
```

The pixel and desktop commands read the published study arms. Each repetition also contains full-resolution PNGs, renderer receipts, graph revisions, input colors, decision times and a bank hash for external comparison.
