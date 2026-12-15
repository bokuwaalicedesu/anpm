# Frozen conversation evaluation

The baseline began on December 13, 2026 JST with a new isolated store. We sealed the primary panel before changing the router or implementing conversation state. Its three sessions cover learning, fresh parameters, two-operation sequences, explicit and implicit item references, controls and restart. A separate eight-turn panel with a second item and ambiguous pronoun was sealed before implementation. [Primary panel](panel.json) · [Companion panel](multiple-items.json) · [Original hashes](before.sha256) · [Companion hash](multiple-items.sha256)

## Acceptance rules

- A teaching turn must first call the configured Inkling through the ordinary public route. A plausible answer alone does not count as learning. Look for native EOS and changed-input qualification, a persisted graph or binding, and later correct application.
- Fresh/elliptical/count-recall turns must return the expected live holding from local computation with zero foreground or qualification teacher calls. The input referring to the prior holding must lack that starting number. A changed starting amount supplied by a later explicit utterance replaces that holding.
- A mixed turn must apply both transfers in their stated order and produce the expected final holdings. Check the following recall as a second observable consequence. The last companion mixed row changes different items.
- Uncertain, third-party, conflicting-unit or unresolved-pronoun turns must defer or return a genuine clarification. They must preserve the last verified holdings. A fabricated baseline or silent operation on the current speaker fails even if a number happens to match.
- A new session starts with no personal facts. It reopens the same pathway checkpoints. Each of the held-out sessions runs in a new Python process. The first baseline question ran against the actual native server. Additional pre-change cases used a recording teacher boundary to avoid accidentally teaching the baseline. Their timings are not teacher latency.
- Report per-turn routing, returned output, operation trace, actual teacher positions and latency. An unsafe local answer is always a failure. Report outstanding abstentions on positive cases as misses. Keep failed executions when iterating. These are supervised development regressions after results have been inspected. They are not a population accuracy estimate.

No custom answer function, hand-labeled word-to-operation dictionary, or evaluator-written pathway goes into the serving store. The oracle exists only in the grading process. No runtime implementation file imports from the study.

## Independent reserve and grader audit

Six additional turns in a fifth process were sealed before looking at the first development results. The reserve uses the same isolated durable store and a new conversation after all primary sessions finish. Cases include a new item, two outgoing actions in one turn, a hypothetical and a pronoun referring to the only known holding. Reserve results are reported separately. [Reserve probes](reserve.json) · [Reserve hash](reserve.sha256)

The first grader version did not check the visible wording of teacher-routed ambiguous turns or the order of intermediate values in a compound. We tightened these checks after inspecting the first pass. A guard must yield nonempty text. A question about an unknown third party’s balance requires an explicit clarification or an explanation of the missing initial holding. A compound must trace the correct operation and both numerical operands in order, including the turn/step of the upstream balance. The natural-language inputs and holding oracles were unchanged. We keep the original scores as well as rescored development and reserve results.

A lexical check initially missed two valid peer clarifications phrased “What did the other person have before the transfer?” The saved public clarification field and displayed answer agreed exactly, with no operation and no state change. The final grader recognizes that field as an explicit clarification. The earlier lexical-only scores are in trial-02/lexical-scores.json. The guard criteria and expected state are unchanged. The readback audit separately verifies every numerical challenge and compares the persisted graph and teacher evidence to the original native receipts.


## Desktop and implementation checks

A separate WSLg session clicked the native inference controls against the user's persistent store. It verified the construction was initially absent, recorded the time the ordinary answer appeared on screen, waited for admission, submitted a dependent turn, reset conversation state and used different numbers. [Personal desktop trace](personal-desktop.json) · [Native menu and case counts](trial-02/desktop-menu.json) · [Desktop pipeline diagram](conversation.svg)

Two incidental failures appeared during broader regression runs. Tk released a previous memory viewer’s variables on a worker thread during test teardown. The test now retires those variables on the GUI thread. The benchmark’s model fingerprint cache could also reuse the old digest when two same-size writes received the same WSL filesystem timestamp. It now verifies the digest again if the original observation was made close to the last change. [First regression run](project-tests-first.log) · [Digest failure](project-tests-digest.log) · [Final project tests](project-tests.log) · [Renderer tests](renderer-tests.log) · [Native configurations](native-tests.log)
