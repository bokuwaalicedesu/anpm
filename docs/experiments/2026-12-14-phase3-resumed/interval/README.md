# Teaching two disjoint durations from a visible equation

Public prompt 138 describes a 90-minute soccer game. Mark plays 20 minutes, rests and plays another 35 minutes. Inkling answered **35 minutes** on the sideline and wrote the equation `90 − 20 − 35 = 35`. ANPM initially withheld the procedure. The router nominated a counting clarification. The same number occupying an input and the answer makes an untested conclusion unsafe to learn.

## What changed after the first 40 prompts

We supplied an independently checkable family of relations. A duration contains two disjoint intervals, and the requested result is the duration outside those intervals. A completed teacher answer must provide the three-operand subtraction or equivalent grouped expression and an agreeing result with a unit. The compiler lifts the observed equation to ordered input positions, accepts duplicate operand values only if the implied roles agree, and checks the signs of all three coefficients. The existing postfix interpreter evaluates the program. This is **bounded program induction from visible answers**. We supplied the admissible family, validation logic and literal grammar. The teacher supplied the equation, same-unit relationship, goal and source wording. No transformer activation or model weight was copied.

The subsequent lesson had to pass a neutral question about the goal and whether the intervals were disjoint. Separate teacher calls measured the effect of changing all the numbers, each operand individually, then equal intervals whose sum exhausts the duration. The test varied the requested output to the combined duration of the intervals. An independent reference counted the uncovered indices of the original interval. All required checks passed.

The structured author copied the source three times. One unconstrained authoring pass produced two new participant names and changed the pronouns. Each variant passed an independent subject/goal, arithmetic and opposite-goal check. These audited variants share essentially one sentence structure. During development a stricter response reader rejected the source opposite because it matched an inline discussion of the required format. The corrected reader compares integer-valued result lines and rejects conflicting final values. This change rechecked the saved receipt with no new source call. [First attempt](first-candidate.json) · [Intermediate format rejection](format-screen.json) · [Approved evidence](evidence/proof.json)

## First offline evaluation

| What we asked | Outcome |
|---|---:|
| Original public question | 35 minutes, zero model positions |
| New quantities in the three approved frames | 15/15 answered correctly |
| Changed goal, unit, overlap, impossible durations and additional constraints | 36/36 deferred |
| Independently rewritten public challenge F138 | Deferred |
| Additional independent wordings, first attempt | 0/2 answered |
| Additional independent boundaries | 4/4 deferred |

The system learned the calculation and bound it to three complete language patterns. Fresh wording remained the important limitation. The single cold offline original and changed request took 56.949 ms and 56.059 ms respectively. The latter was a deferral. Neither is a representative warm latency estimate.

## Representation and cost

The original teacher participated through the configured Inkling API. Induction consumed **17 additional calls and 7,526 evaluated positions** beyond the original streaming run. The sum of metered elapsed durations was 130.242 s, including time spent awaiting the single teacher slot. No further teacher call was made while activating the candidate. The learner used the same RAM stop as the streaming run.

The program `00 01 21 02 21` reads the first and second operands, subtracts, reads the third and subtracts again. Three separate input-order records each need three raw operand bytes. The arithmetic and slot indices total 14 bytes before encoding, identifiers and storage overhead. The full measurement increased from 107 to 111 records, 311,926 to 312,874 retained bytes, and 351,243 to 352,923 checkpoint bytes. The latter metric excludes three separate durable links and the archived teacher evidence. These duration operations live in program fields, so comparing only the older node and edge counters would miss them.

The activation copied immutable receipts to the source evidence journal, blocked the teacher and network and reran ordinary qualification with a RAM supervisor. SHA-256 verification showed that exactly four checkpoints and three typed links were added, all matching the isolated candidate.

[Source](../138-144/batch/row-138.json) · [Initial version of the learner](initial_module.py) · [Controlled tests and native call IDs](nominate.json) · [Independent grades](independent.after.grades.json) · [Personal-store verification](activated.json) · [Unit tests](tests.log)

The folder [coaching](coaching/) records a separate follow-up on the two scored independent examples. Its results are post-evaluation learning. The original fresh score remains 0/2.
