# Can Inkling teach an edit that must leave another object alone?

The earlier pipeline could recolor a named ring. It deferred “Make the ring navy. Leave the sphere just as it is.” on two different parent images. The two misses have identical wording. This study uses them as lessons, then scores whether a new object can occupy the paint slot and another object the protected slot.

## What the teacher supplied

The new candidate builder finds an existing paint operation and a separate clause naming one object grounded in the sealed scene. It turns that noun into a slot. Inkling classifies the two roles, interprets the second clause, and proposes other wording. ANPM independently checks that the target has a previously verified paint capability, that the two materials have distinct owners, and that the resulting scene module changes only the intended override. The worker challenges the teacher on reversed roles, conditions and extra modifications before admitting its wording. Serving rebinds object names to the current graph's own mesh and material IDs. The typed operation and verifier are supplied in code. Inkling teaches which wording expresses it. [Teaching protocol](teaching/protocol.md) · [First verified lesson](teaching/attempt-3/decision-0.json) · [Second verified lesson](teaching/attempt-3/decision-1.json)

An early version included the positive phrase directly in the candidate grammar. It also exposed a teacher mistake on a two-color negative example, which withheld the attempted lessons. The deployed version finds a single grounded noun in a bounded, otherwise unfamiliar clause and checks the teacher's interpretation and generated paraphrases. It retains explicit exclusions for conditions, ambiguous references and combinations outside the verifier's scope. [Withheld observation](teaching/attempt-2/decision-0.json)

## Behavior with the teacher disconnected

| Test | Before | After | After removing only preservation |
| --- | ---: | ---: | ---: |
| Original ring recolors | 6/8 | 8/8 | 6/8 |
| Original controls correctly deferred | 12/12 | 12/12 | 12/12 |
| Independently worded ring edits | 0/2 | 1/2 | 0/2 |
| Additional ring controls correctly deferred | 9/9 | 9/9 | 9/9 |

The two repaired ring edits took 1.93 and 1.56 ms for local processing before rendering. Chromium reported 634.76 and 538.89 ms separately. They changed 106,012 and 118,475 visible ring pixels respectively. Both preserved every pixel outside the ring. The six earlier successful outputs remained byte-identical. [Per-case graphs, images and timings](panel/README.md)

On a newly rendered silver-ring and orange-sphere scene, two separately written prompts recolored the **sphere** and preserved the **ring**. All 728,096 pixels outside the sphere remained identical. The sphere paint rule had already been learned in an isolated store. Removing either the sphere rule or the preservation rule caused the compound requests to defer. A third, separately frozen prompt exchanged the objects while keeping the exact lesson wording. It also passed. [Frozen transfer panel](transfer/frozen.json) · [Pixel grades](transfer/pixel-grades.json)

The personal ANPM grew from 43 to 44 router rules. The compressed bank grew from 6,457 to 6,796 bytes. All 42 pathway checkpoints and 15 compiled scene files retained their prior digests. The native Conversation window also served the original edit with ANPM enabled, zero Inkling positions, and the protected mesh/material displayed. An initial native retry encountered the renderer's single-worker lock while another experiment rendered; the serialized retry succeeded. [Before inventory](personal-before.json) · [After inventory](personal-after.json) · [Native result](native-verified/result.json)

The independent ring panel exposed a language limit. “Keep the sphere unchanged” worked, but “The sphere should stay the same” deferred. A second reviewer separately froze “The sphere should stay exactly as pictured” before seeing the final grammar. This missed the candidate gate, generated no teacher call and still deferred in a new process. The `should` guard makes affirmative instructions containing that modal a known coverage gap. We did not train on either independent result. [Second audit and controls](novel-clause/score.json)

The current study runs in WSL with 1024 × 768 software rendering and the native Inkling teacher. The growing store keeps its existing checkpoint and scheduling policy. The proposed general teaching protocol is documented separately. [Environment](environment.log) · [Portable harness proposal](../../portable-teacher-harness.md)

In the native desktop, open **Experiments → Teach concepts before application → Recolor one object and preserve another**. The study includes 41 cases, five paired timings and switchable images of the parent and result. [Native comparison](transfer/desktop-transfer.png) · [Window verification](transfer/desktop-verification.json)

Final checks passed 538 project Python tests, 72 renderer tests including isolated PNG comparison, and 7/7 CTest targets in each of the release and sanitizer builds. [Project tests](project-tests.log) · [Renderer tests](renderer-tests-final.log) · [Release](ctest-release.log) · [Sanitizer](ctest-sanitize.log)
