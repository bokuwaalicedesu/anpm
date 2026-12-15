# Teaching ANPM to count ordered choices with replacement

## What the first lesson missed

Public Phase 3 question 75 asked how many four-position codes could be formed from seven colors. Every position was occupied and colors could repeat. Inkling answered 2,401 in 10.263 seconds through the ordinary teacher-first request. The router nominated basic math. The worker had no verified executable contract for forming ordered products and withheld the lesson. Before this repair, ANPM deferred the source and every changed-count question with Inkling disconnected. [Original dated response and review](../batch/row-75.json) · [Frozen development panel](panel.json) · [Initial offline test](before.json)

## What the worker learned

We supplied a bounded verifier for independent choices in occupied ordered positions. Its six scalar hypotheses represent exponentiation in both directions, multiplication, permutations without replacement, combinations with replacement and combinations without replacement. Inkling's original visible answer selected one of those hypotheses. The worker then requested examples with changed values from the configured Inkling adapter. The teacher gave 9 for three symbols in two positions and 16 for two symbols in four positions. The worker independently enumerated every tuple for those two tasks. After freezing the selected program, a third separately solved question yielded 64 for four symbols in three positions. The worker verified this against both the enumerated tuples and the graph. The stored graph binds choices and positions to different input nodes and connects them to exponentiation in operand order. [Native IDs, evidence, candidate counts and graph](recovery.json)

The normal worker recovered the original native answer, request ID `4fb967089e0b4597aafa830351d472f0`, from the durable teaching journal. It used 231 prompt and three decode positions for a domain nomination, and 279 prompt and 188 decode positions across the three worked solutions. This totals 701 background positions. The review took 18.325 seconds from creation to a recorded decision, including queueing and verification. Linux headroom stayed at or above 81.427% and Windows host headroom at or above 45.472% against a 10% floor. The full on-disk checkpoint including evidence occupies 1,187 bytes. [RAM measurements](recovery-ram.json)

We implemented the typed inputs, finite program family, language binder and independent verifier. Inkling supplied the source answer and worked numerical evidence selecting the computation. The three fixed change-of-input questions provided evidence separate from the original public prompt. This experiment does not measure how often a teacher can invent the vocabulary or bind arbitrary prose without verifier changes.

## Offline transfer and scope

| Test | Before teaching | After teaching and guard review |
| --- | --- | --- |
| Source, seven colors and four slots | Deferred | 2,401 in 20.087 ms |
| Four developer-authored changed-wording/number prompts | 0/4 | 4/4 in 0.145–0.230 ms each |
| Eight controls, including missing replacement, order-insensitive groups, optional empty positions, first-letter constraints, probability and exact repetition counts | 8/8 deferred | 8/8 deferred |

Each before/after evaluation ran in its own network namespace on a disposable copy of persistent memory and timed each prompt once. The source was first in its process and includes cold initialization. The four changed requests followed in the same process. Both evaluations recorded zero attempted teacher connections. The four development examples were prewritten and available during implementation. [Final scored inputs, times, routes and nodes](after-guard-review.json) · [Original evaluation before guard review](after.json)

The accepted language must specify ordered positions, the number of alternatives, permission to reuse choices and required occupancy. A request can bind at most 32 alternatives and 16 positions, each at least one. Input text is limited to 600 characters. The graph uses integer exponentiation. Only three fixed small teaching probes enumerate concrete tuples, with at most 64 tuples each. Source numbers cannot enlarge this enumeration. Limits and ambiguous cases are covered by the regression tests. [Binder and worker](../../../../../scripts/moc_repeated_choices.py) · [Tests](../../../../../tests/test_repeated_choices.py)

An additional review found two incorrect bindings. “Each position must hold four symbols” specified four simultaneous occupants, while “each position contains one letter” referred to a different kind of occupant from the four available colors. The initial binder interpreted both as four choices per position. The corrected binder requires explicit alternatives for contents and reconciles the repeated and required occupant with the palette. Both prompts now defer, and all development cases retained their original grades. [Recorded incorrect bindings](guard-audit-before.json) · [Corrected offline routes](guard-audit-after.json)

To rerun the frozen panel against a current store, use a new output path and the isolated evaluator.

```sh
D=docs/experiments/2026-12-13-phase3-next-eight/prospective/counting
sha256sum --check "$D/freeze.sha256"
PARENT_NET=$(readlink /proc/self/ns/net) bash scripts/dev.sh run unshare -Urn python scripts/probe-phase3-batch.py "$D/panel.json" "$HOME/.local/state/anpm/pathways" /tmp/anpm-choice-recheck.json
```
