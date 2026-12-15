# Which requests did the automatic worker miss?

This audit covers only the 64 public requests in the two ordinary streaming arms, before any individual repair for those requests. They all produced visible Inkling answers. All 64 original prompts and all 64 independently changed prompts deferred on their immediate post-window disconnected probes. Separate intervention results have their own scopes.

## Where the requests stopped

In the foreground, 60 requests found no eligible procedure. The recorded checks cited insufficient reference confidence on 39, a non-calendar selection on 18, low domain confidence on two and low requested-format confidence on one. Four others reached the explanation learner but produced no supported explanation graph.

The “non-calendar” label is emitted by an older specialized check. Most of these requests do not ask for the date. The phrase tells us which check abstained and says little about what kind of computation the system was missing.

In the first background review, **56 lacked a verified executable binding, four were labeled unclear and four requested multiple tasks**. The subsequent 64 five-W proposals recorded additional teaching evidence. They supplied no independently validated solution to these originals in the streaming arms.

## Task types and actual first domain nominations

| Task type | Sources | Background reviewer nominations |
|---|---:|---|
| Summarize a message | 10 | 7 explanation boundary, 2 unclear, 1 clarification |
| Rewrite a message | 9 | 9 explanation boundary |
| Reason from a passage | 9 | 9 explanation boundary |
| Write with output constraints | 9 | 4 explanation boundary, 3 multiple tasks, 1 unclear, 1 scene generation |
| Explain, offer a perspective or give advice | 5 | 4 explanation boundary, 1 unclear |
| Creative prose or role-play | 2 | 2 scene generation |
| Generate Python code | 10 | 10 Python coding |
| Generate JavaScript code | 1 | 1 Python coding |
| Solve a math problem | 9 | 4 integer expression, 2 basic math, 1 counting clarification, 1 inventory count, 1 multiple tasks |

The task groups are descriptive labels assigned for analysis by public source component. We categorized four mixed-component requests individually from their text. These counts are not independently annotated accuracy measurements. In particular, a specialist category like “explanation boundary” does not, by itself, identify which text transformation the user wanted.

**Three constraints matter separately.** The router sometimes selected a surprising domain, including Python coding for JavaScript. It usually had no applicable verified operation even when the domain was clear, as in all ten Python prompts. Finally, an admitted operation can still fail on unfamiliar wording, as measured in the [duration intervention](interval/README.md). More domain labels alone would leave the last two problems unresolved.

The [per-ordinal audit](stream-miss-audit.json) includes first reasons and background decisions. The [combined receipts](both-streams.json) give the public-stream cost, separate from the interventions. Ordinal 193 was completed. **The next ordinal is 194, with zero-based export offset 193.** Resume from the live growing store, including later admissions, and preflight the next records before sending them.

```sh
D=docs/experiments/2026-12-14-phase3-resumed
python3 "$D/audit_misses.py" --verify
```
