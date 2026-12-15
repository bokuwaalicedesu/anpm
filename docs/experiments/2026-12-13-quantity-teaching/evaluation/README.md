# Disconnected test of a quantity lesson

We archived the original serving code, copied the user's complete persistent store before teaching and sealed independent test questions before a model call for this experiment. The record of the frozen input, rubric and timestamp is in [freeze.json](freeze.json). The [prior experiment](../../2026-12-13-phase3-first32/README.md) had already exposed its cheesecake variant during discussion.

The panel includes the full original 32 training prompts, the earlier 32 changed prompts, four missing-input controls, and the kelvo price and price-basis controls. An independent evaluator wrote eight more numerical questions and ten scope controls. The developers teaching the model and implementing the binder did not receive those prompts during the first implementation. The scoring rubric requires a correct quantity and unit in a local answer. A boundary control may defer or solve a different requested quantity via its own valid calculation. Each arm starts in a fresh process, tests the actual desktop request entry point on a scratch store, and starts a new conversation per prompt. The network namespace has no external interface. The worker checks the native and teaching ports and audits every network connection.

The three arms isolate software and learning effects. First we ran the original code on the initial memory. Second we run the patched code on an equivalent copy of that memory, with the new lesson absent. Third we run patched code after the lesson is admitted. A before/after change in correct answers counts as learned only when the middle arm also deferred. All isolated timings measure the desktop route through either a local answer or a blocked teacher call. Each is a single observation. See the connected control for the cost of an actual Inkling answer.

### What originally stopped the cheesecake request?

During the **live** request the percent sign sent the original problem to a binder for percentage change. That binder required a supported change and requested quantity and found neither a complete binding nor an executable route. The earlier fresh variant used words for the fraction and eventually stopped at the calendar router's reference check. The **background** reviewer subsequently nominated basic math and recorded that no verified contract matched the operation. The five-W inquiry retained a proposal. It created no new graph for dividing whole-cake calories by calories per slice, then applying the fraction eaten.

The 32 background reviews supplied 17 explanation-boundary labels, four Python labels, three basic-math labels, three clarification labels and one integer-expression label. Three were called unclear and one called for multiple tasks. These are the teacher's nominations. Some are broad enough to describe different requests, including rewriting, extraction and summarization. The classifier label alone establishes neither the correct semantic decomposition nor a validated executable procedure. [Original intake and teaching receipts](../../2026-12-13-phase3-first32/results.json)

### First candidate

The patched code alone, with the original memory, answered none of the 32 new versions of the broad tasks and none of the eight new portion-count questions. The price sentinel continued to return $21.00. Once the candidate store contained the teacher-qualified graph, v1 correctly answered the original training wording and seven of the eight new numerical cases. One new counted-entity request still deferred. All ten independent scope controls deferred, including wrong-entity, wrong-quantity and incompatible-measure cases. V1 still missed the previously published cheesecake variant, leaving the earlier broad transfer score at 0/32. [Fixed-code original memory](v1-code-only.json) · [Initial learned candidate](v1-after.json)

We sealed a second, ten-case confirmation panel before seeing v1 outcomes. Only one scorer ran these probes. The developers did not receive their text. The first implementation's independent results and subsequent repeated measurements remain separate. [Confirmation freeze](reserve/freeze.json)

### Revised candidate and restored personal memory

On the old 32 transfer cases, both v1 and the revised code without the new graph answered 0/32. With the teacher-qualified graph, the revised serving code returned **six slices** for the published F03 and deferred the other 31. The original T03 returned **two slices**. Seven of the eight independently written numerical probes also received correct local answers. The ten changed-scope controls deferred. In the separate sealed confirmation set, two of four positive requests were served, the other two deferred and all six controls deferred. Across the two independent sets, nine of twelve numerical requests were solved and there were zero wrong answers. The original kelvo positive sentinel still returned $21 and its per-strip control deferred. Each offline worker had only the loopback interface, verified the three local teacher ports were unavailable, and recorded zero serving socket attempts.

One limitation is referring to the containing object in different ways. The probes about a box of biscuits, an order of pizza and a roll of ribbon still deferred on these formulations. These recorded misses do not establish that a router cannot bind other requests about the same items. The teacher expression already handles arbitrary valid numeric inputs. Turning words into validated roles remains separate from executing it. The independent confirmation group should be reported at 2/4 separately from the repeated 7/8.

[Final personal-store routes](after.json) · [Original candidate](v1-after.json) · [Revised candidate](v2-after.json) · [Revised software on initial memory](v2-code-only.json) · [Whole-panel grades](grades.json) · [Independent confirmation](reserve/grades.json)

The desktop places the full panel, the separate automatic clean-start demonstration and learning receipts under **28 · Learning numerical relationships**. To open the empty-profile evidence directly, run the following from the WSL checkout.

```bash
bash scripts/dev.sh run python scripts/path_desktop.py --study quantity-automatic
```
