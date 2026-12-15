# Can Inkling teach two clauses that ANPM can later combine?

The original Mindmaster answer supplied a verified graph with two numerical inputs. We separated the source into a statement naming quantities, a statement giving the independence and occupancy conditions, and the request for a count. In one learning request at a time, Inkling rewrote only the quantity statement or only the applicability statement. No combined rewrite entered the training requests.

The first authoring attempt reproduced the source sentences verbatim. Both candidates withheld even though the teacher could solve the changed numerical questions. The retry asked Inkling to change the opening or syntactic structure and provided one sentence at a time. It produced two new sentences. A separate pass judged each against its source for facts, referenced entities and constraints. ANPM then changed the choices and positions twice in each single-rewrite question. Inkling had to give both operands in the right roles and match the result of independent Cartesian enumeration. [Protocol](protocol.md) · [Original two withheld rewrites](learning.json) · [Retry evidence](retry/learning.json)

The default background worker can now open this lesson after the initial arithmetic graph qualifies. A versioned recovery also revisits that graph's own recorded teacher answer when an existing store gains the feature. The normal worker ran on the growing personal store. Its eight native requests used 2,112 prompt and decode positions in total, and the elapsed wait for its completed receipt was 27.55 s in this run. It persisted one 173-byte clause program in a 1,324-byte checkpoint with its evidence. Each clause alternative has its own digest and operand slots. The guard clause and request must be present in the correct positions. A typed link connects the resulting input values to the existing graph. References and all required operands must agree before it runs. [Worker receipt](worker.json) · [Available system RAM during teaching](worker-ram.json) · [Packed readback](packed.json)

| Complete request submitted in a fresh, disconnected process | Result | Wall time |
| --- | --- | ---: |
| Changed quantity statement, new counts | 64 | 21.781 ms |
| Changed applicability statement, new counts | 27 | 0.574 ms |
| Both taught statements combined for the first time, five colors and three positions | 125 | 0.395 ms |
| Both statements combined, three colors and five positions | 243 | 0.371 ms |
| Five changes removing a clause or changing a restriction or the goal | All deferred | 5.921–28.861 ms |

These are individual observations. The first timed request includes initialization performed by the request in a fresh process. The timer starts after Python has launched. The numerical answers used the ordinary desktop inference function and the existing graph. The isolated process made zero teacher connections. All nine requests also received the correct outcomes using the native packed index and each of five candidate consolidation layouts. The clause experiment is a separate transfer test from the six coached questions and the independently frozen language panels. [Exact submitted prompts](worker-panel.json) · [Complete desktop route timings](worker-offline.json)

The reusable unit in this experiment is a verified whole clause. A family currently requires a strictly grounded source with two distinct numerical roles in its first sentence, a separate conditions sentence, and a fixed request. Both sentences must have been separately rewritten, and each replacement must preserve its role ports. The method can combine those learned pieces on new numbers. Arbitrary clauses from a different target or unknown condition retain the ordinary fallback.

## Reproduction in WSL

Use the project environment in the Linux checkout. Historical acquisition scripts preserve each native receipt, including unsuccessful teaching attempts. The current default worker picks up an eligible seed through the normal learning policy. Run the offline paths on a snapshot containing the admitted family, using an unused output file. The packed reader command checks the native index and candidate layouts without publishing a memory generation.

```bash
D=docs/experiments/2026-12-13-choice-role-teaching/clause-composition
PARENT_NET="$(readlink /proc/self/ns/net)" bash scripts/dev.sh run unshare -Urn -- python scripts/probe-phase3-batch.py "$D/worker-panel.json" "$HOME/.local/state/anpm/pathways" /tmp/clause-replication.json
bash scripts/dev.sh run python "$D/packed_check.py" "$HOME/.local/state/anpm/pathways"
```
