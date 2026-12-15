# Learning when to ask a counting question

ANPM learned to ask which rule applies when the order of selections is unspecified or a request both allows and prohibits reusing a selection. We froze two coaching prompts, two changed-number versions and six controls before editing the code. The disconnected baseline recognized none of the four clarifications. After Inkling teaching, all four selected the intended question. All six controls avoided the clarification. Each timing below is one wall-clock observation. [Frozen cases](frozen.json) · [Protocol hash and date](freeze.json) · [Before](before-offline.json) · [After](after-witness-offline.json)

| Request | What Inkling observed | What ANPM did with Inkling disconnected |
| --- | --- | --- |
| Select two counters from four labels, with no rule about reversing their order | 16 ordered possibilities or 10 unordered possibilities | Asked whether order matters, 23.02 ms on the first call in the process |
| Fill three slots from five symbols under conflicting rules about reuse | 125 with reuse or 60 without it | Asked whether reuse is allowed, 0.31 ms |
| Change the first request to three counters and six labels | Held out from foreground acquisition | Asked about order, 0.17 ms |
| Change the second request to two slots and seven symbols | Held out from foreground acquisition | Asked about reuse, 0.21 ms |
| Supply a definite rule, prohibit reuse, change the requested result, add another constraint or ask an unrelated question | Six controls | All six deferred to ordinary routing in this profile |

## What the teacher supplied

The ordinary foreground answers took 71.84 s and 23.96 s with concurrent local work. An initial structured nomination conflated identifying the rule with assigning the numbers. Inkling's first extraction assigned two alternatives where the source gave four. Its second selected order where the visible answer discussed reuse. Neither was admitted. A later attempt showed that the teacher could give a wrong number after its original answer was correct. For example, it reported 6 for an ordered, repeat-permitted problem with 4 labels and 2 positions. Explicitly spelling out both rules and independently solving additional changed quantities recovered both cases. [Initial order lesson](order-source-review.json) · [Initial reuse lesson](repeat-source-review.json) · [Order arithmetic checks](order-source-explicit.json) · [Reuse arithmetic checks](repeat-source-explicit.json)

In the deployed verifier, Inkling selects the exact source clause and a line of its visible answer. ANPM enumerates which assignments of the two source numbers could produce both explicitly stated conditional totals. The source's arithmetic may mention an incidental integer, so a separate teacher call identifies the reported totals. The verifier then changes the numbers and tests one concrete consequence of each resolution. For order it compares `[0,1]` and `[1,0]`. For reuse it tests whether `[0,0]` is permitted. The local verifier and the teacher must agree on both decisions. Only the ability to ask this clarification is admitted. Its four-byte operand record identifies the numerical orientation, rule, state and source-clause index. The total retained footprint also includes the record envelope, format tag, index and provenance. [Order proof](order-source-witness.json) · [Reuse proof](repeat-source-witness.json)

The profile used to develop the verifier already had the earlier, stronger full-count checks. We also submitted the original questions to the personal profile through normal foreground inference. The current worker independently admitted both rule questions there using the concrete witnesses. With teacher calls disabled, the default personal profile asked the correct questions on changed quantities. Full-frame matching supports new numbers and identical wording. Fresh phrasings can still require another teaching observation. [Personal-profile results](personal/status.json)

## The next turn

A known clarification retains its source and offers two explicit options. A bare yes, an option number, an exact offered option, or the full verified option text can identify a positive resolution. Current typed quantities then go through the pre-existing, independently admitted arithmetic pathway. Other short yes/no replies preserve every word in a repaired copy of the original question. The normal router and teacher handle that complete request.

| Actual reply in the isolated conversation | Connected | Disconnected |
| --- | --- | --- |
| `1` to the order question, six labels and three positions | ANPM 216 | ANPM 216 in 0.75 ms |
| `Yes` to the reuse question, seven symbols and two slots | ANPM 49 | ANPM 49 in 0.35 ms |
| `Yes, allow reuse.`, repeating the offered option | ANPM 49 | ANPM 49 in 0.60 ms |
| `Yes, repeats are allowed` | Inkling 49 in 7.08 s | Deferred with the original quantities retained |
| `2`, prohibiting reuse | Inkling 42 in 7.59 s | Deferred |
| `Yes, allow reuse except in the last position.` | Inkling 42 in 15.35 s | Deferred |

The numeric comparisons used a disposable copy with the independent teacher-admitted ordered-count graph from the earlier installation experiment. Without that graph, the clarification still worked, and a subsequent numeric request went to ordinary inference. A final check on the actual personal store returned 49 for the exact offered reply. The natural paraphrase, an exception-bearing reply without a yes/no prefix, and a no-reuse answer all retained their original questions and deferred in that network-disabled check. [Default store dialogue](personal/dialogue-default-offline.json)

The disconnected runner blocked teacher sockets in an isolated network namespace. [Original follow-up without arithmetic](followup-offline.json) · [Connected conversation](dialogue-graph-connected.json) · [Disconnected conversation](dialogue-graph-offline.json) · [Exact offered option and exception](dialogue-quoted-offline.json)

## Interactive inventory and mechanism traces

The desktop log records two turns asking about apples after describing a peach transfer. Both began with six verified apples. The previous planner detached the peach transfer as a statement, gave the teacher no output question, and then hid the existing apple balance when the peach update failed verification. The planner now passes an explicit item-specific question for a detached transfer. If that update cannot be verified, it preserves the prior state and reports independent known balances. An anonymized four-turn native experiment learned 6 peaches, retained 6 apples and then read the peach balance. All four turns ran locally with the teacher disconnected on repeat. In a separate fresh session without any apple balance, ANPM asked how many apples the speaker had. [Interactive trace IDs](desktop-incidents.json) · [Connected experiment](inventory-connected.json) · [Disconnected repeat](inventory-offline.json)

An older personal background worker also had a request retrying under the key `how`. Verification recognized a mechanism facet but its nomination dictionary omitted the label. The updated nomination distinguishes mechanisms from causes. The durable worker consumed the retained request under its original ID. Inkling withheld the optional wording nomination after its contrast check. The already admitted Internet explanation still answered the exact recorded wording with zero teacher calls. [Recovery and live readback](personal/worker-upgrade.json)

## Reproduction

From the WSL checkout, run the native acquisition under the locked environment with a fresh output directory. The runner uses the active local Inkling teacher and the normal background worker. The supervisor samples Windows, WSL and applicable cgroup RAM limits with a 10% floor. The test script reopens the study store in a network namespace for the offline panel.

```bash
study=docs/experiments/2026-12-13-count-scope/clarification
out=$(mktemp -d)
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$out/ram.json" -- \
  python "$study/run_native.py" --output "$out"
```

