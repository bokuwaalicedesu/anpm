# Preserving the second object during a conversational paint edit

The primary regression has eight edit requests and twelve controls. The exact [panel](panel.json) from the preceding study was retained byte for byte. Two cases had failed when the user asked to paint the ring navy and leave the sphere just as it was. Those are now development cases. Rerunning this panel checks that the repair works and that the other cases retain their behavior. A separate [sealed reserve](reserve.json) contains two additional phrasings and nine difficult controls on a previously admitted source.

## Measurement

Both original scenes were produced by independent, previously admitted programs. For testing we sealed copies of the archived images with the actual program and module digest. Each request begins with that parent in the same conversation, except the explicit wrong-conversation control. The local grader demands exactly one different material, the correct CSS color, a recognized paint relation, the same graph and parent, and a fresh render. For the preservation cases the graded response must also identify the protected object through a verified connection. An independent flat mesh-ID pass identifies visible ring pixels under the original camera and occlusion. Every other output pixel is compared with its original RGBA value.

Generation or traversal time and Chromium worker time are recorded separately in milliseconds. A whole-render duration can also be found in the native request receipts where recorded. Each duration is a single observation. The baseline bank was captured before teaching and its checksum frozen with the panel. The final bank and ablation share the same store snapshot, executable and teacher-disabled public renderer. The ablation removes only the newly learned preservation family, retaining the earlier authorization to paint the ring.

The initial deployed bank, `c4a60df01c17c469bdc3589f0cba22a6e8365174b09f15c05f7437f4df55539c`, served **6/8** primary edits and deferred **12/12** controls. It also deferred both additional requests on the sealed reserve and all nine reserve controls. We independently repeated the baseline with the public ANPM-only switch and obtained the same decisions and output hashes. The initial baseline includes genuine desktop-equivalent calls, while the ANPM-only arm ensures the teacher cannot run during qualification. [Deployment baseline](initial/original/after/results.json) · [ANPM-only baseline](initial-local/original/after/results.json) · [Frozen inputs](initial/hashes.sha256)

## Ownership checks

The two meshes must have distinct, exclusively owned materials. The unmodified source passed that test. In a synthetic program where the sphere consumed the ring's paint, both endpoints failed exclusive ownership. Giving an extra floor mesh the sphere material withheld only the sphere endpoint. We evaluated these fixtures directly against the material verifier and retained the source store intact. [Ownership diagnostic](ownership.json)

## Results for the teacher-qualified bank

| Arm | Original edits | Original controls deferred | Extra phrasings | Extra controls deferred |
| --- | ---: | ---: | ---: | ---: |
| Deployed baseline and independently repeated ANPM-only baseline | 6/8 | 12/12 | 0/2 | 9/9 |
| Inkling-qualified preservation rule | 8/8 | 12/12 | 1/2 | 9/9 |
| Same bank with preservation removed | 6/8 | 12/12 | 0/2 | 9/9 |

The tested bank was generation 33, SHA-256 `a81c07e4153aa42a7d1df04283c4e4074b8570ca7a56b2689233d457c6f40c52`. Every case was teacher-blocked. Nine right answers across the original and supplementary panels produced actual PNGs with zero changed pixels outside the requested torus. All six earlier successful edits remained byte-identical. Restoring the ablated bank recovered all 31 original decisions and, for every generated image, the same PNG digest.

The two repaired requests ran in **1.93 ms** on the green source and **1.56 ms** on the violet source. Their renderers took a further **634.76 ms** and **538.89 ms** internally. The edit traces identify sphere mesh 26, material 25 and the separately verified preservation rule. All 106,012 visible ring pixels changed in the first image and all 118,475 in the second. All protected sphere and other outside pixels stayed bit-identical.

On the supplementary wording, “Make the ring navy; keep the sphere unchanged” served in **2.88 ms**, followed by **523.05 ms** of rendering. The teacher had independently proposed the equivalent slotted phrase while learning. “Repaint the ring olive. The sphere should stay the same.” deferred. The current guard excludes the modal *should* and the authorized slotted forms do not include that declarative phrasing. This panel measures exact regression recovery and limited transfer. Its two historical repair cases were used in development.

[All route, provenance, timing and pixel measurements](comparison.json) · [Selective ablation and model identities](ablation.json) · [Green before](trained/original/after/0/parent/scene.png) · [Green after](trained/original/after/0/protect/scene.png) · [Violet before](trained/original/after/1/parent/scene.png) · [Violet after](trained/original/after/1/protect/scene.png)
