# Post-evaluation coaching on duration wording

This study starts after the independent original score of **0/2** for new wording. The teacher received [only the two missed questions](observed.json). The separate challenge for public source 138 and all reference answers were excluded. Sources A and B became teaching examples here. Their repeats measure whether ANPM learned those bindings.

## What changed

Once the original teaching loop has established a numerical duration calculation, a new answer does not need to spell out the same three-operand equation again. The teacher's answer must agree with the candidate derived from the existing graph. That agreement is an initial nomination. Before issuing a binding, the verifier asks the teacher about the goal, checks that the two periods are disjoint, changes each quantity and tests the combined-duration goal. A contradiction, invalid substitution or incomplete answer prevents release.

For an implicit duration, the learner checks an additional relationship. In B, the last quantity is “26 more.” The other two durations explicitly state “minutes.” Inkling assigned the correct unit to the omitted term, but labeled it *explicit*. The first attempt withheld B. We now check the source text directly to decide whether the unit is written at that location. Inkling supplies the unit's meaning, and must switch to a different explicit unit when we change the term. A subsequent intervention explicitly restored the missing unit and changed the total duration. The teacher and independent calculation agreed at 34 minutes. The full literal context must still match when ANPM serves a new set of operands.

For A, a break is mentioned. In the zero-remainder test Inkling exhausted its allowance without a complete answer. Both new bindings now require a **positive** remainder. A replacement intervention keeps the repeated interval lengths but leaves a measurable gap. Serving still defers on the original zero-gap intervention. We retained the failed receipt. One other witness for B concatenated the same result line twice. The reader now recognizes adjacent markers and rejects conflicting results. The saved receipt was rechecked without another model call.

No term from either test was entered as an allowed phrase in the router. Both prompts enter from native foreground answers and pass the same automatic background verifier. The accepted form covers the full wording, including the relation and requested result. Numerical values change, and bindings share one program. This does not yet establish broad semantic transfer.

| Measurement | Result |
|---|---:|
| Public 138 original | 35 minutes |
| Independent A and B after coaching | 25 and 27 minutes |
| Their four existing ambiguity and restriction controls | 4/4 deferred |
| Five numerical checks in each of five frames, including both newly taught originals | 25/25 correctly answered |
| Derived changes to scope, request, quantities and units | 54/54 deferred |
| Untaught public challenge F138 | Deferred |

The new role records use three source indices and a positive-remainder flag each. They form two typed links to the existing five-byte program. The release added two checkpoints and two links. Reopening copies just before and after personal activation measured **332,502 → 332,978 bytes** across **114 → 116** retained records. Checkpoint bytes grew from 373,240 to 374,158, excluding links and the teacher journal. Separate acquisitions between interventions can change the starting memory, so each release has its own paired measurement.

The additional work used **20 Inkling calls and 8,617 evaluated positions**, including two foreground calls and the one unfinished probe. Total recorded request elapsed time was 204.677 s, with other experiments competing for the teacher. This is not a model latency benchmark. Replay onto the personal store disabled network and teacher calls, then checked the hashes of both records and both links against the nomination. The two interval teaching interventions together cost 37 calls and 16,143 positions, independent of the main public-stream cost.

[Original A decision](A/first-result.json) · [Original B decision](B/first-result.json) · [B formatting decision](B/second-result.json) · [Teacher's relation and unit evidence](B/evidence/binding.json) · [Offline six-case check](preactivation-offline.json) · [Nomination](nominate.json) · [Signed record comparison and activation](activation.json) · [Tests](final-tests.log)

The study retains the original and revised modules and all native receipts. To reproduce the judgment in an isolated copy, restore the module versions recorded in the nomination, apply [the source acquisition](acquire.py) under the training RAM supervisor, and run [the checker](nominate2.py) in nomination mode. The two supplied hashes in the activation manifest identify [the duration reader](activated-induction.py) and [the binding verifier](activated-binding.py). The archived proof files are durable and ordinary requalification reuses them.

### Foreground setup correction

While running [the third intervention](../post-exam/README.md), we found that passing a bare directory to the desktop request API selects its legacy study adapter. This applied to both A/B foreground teacher calls above. We used those completed Inkling answers as the starting observations and invoked the ordinary verifier separately against a real RAM-store clone. All source checks, disconnected trials and release checks used RAM. The uninterrupted, automatically queued path was checked separately on F138. Its later successful repeat is post-evaluation coaching.
