# Learning transfer direction and using it in a conversation

31/31 frozen primary turns and 6/6 separately sealed reserve turns passed. 25/25 learned positive turns ran locally with zero configured teacher calls. 9/9 guarded turns preserved personal holdings.

## What changed

With the previous public inference path, the exact statement about giving away three of eight apples reached Inkling. Inkling returned five. The router recorded an observation but admitted no reusable operation. All 31 original boundary probes also reached Inkling. Only the exact original answer was actually generated in that baseline. [Original response](baseline.json) · [Boundary measurements](before-boundaries.json)

The new binder extracts the item, two counts and parties. Inkling labels the observed completed event and answers numerical counterfactuals. Only agreement admits a three-node computation. The session can then supply an omitted opening balance and use the output of one action as the input to the next. A new conversation retains the learned operation and clears the speaker’s personal balances.

## Actual turns

| Turn | Prompt | Answer | Route | Teacher calls | Full wall |
| --- | --- | --- | --- | ---: | ---: |
| A1 | I have 8 apples and give 3 to a friend. | You have 5 apples left (8 − 3 = 5). | Inkling fallback | 5 | 11.99 s |
| A2 | Then I give 2 of them to a friend. | 3 apples now. | ANPM only | 0 | 0.711 ms |
| A3 | How many apples do I have now? | You have 3 apples. | ANPM only | 0 | 0.208 ms |
| A4 | I have 11 apples and collect 4 from a neighbor. | You end up with 15 apples (11 + 4). | Inkling fallback | 5 | 12.25 s |
| A5 | Then I give 3 to a friend and collect 2 from a neighbor. | You have 14 apples. | ANPM only | 0 | 0.911 ms |
| A6 | If my neighbor might give me 3 more apples tomorrow, how many apples will I definitely have? | Did the transfer actually happen? Please clarify before I update your count. | ANPM only | 0 | 0.305 ms |
| A7 | How many apples do I have now? | You have 14 apples. | ANPM only | 0 | 0.230 ms |
| A8 | I have 19 apples and hand 6 to a friend. | You have 13 apples left (19 − 6 = 13). | Inkling fallback | 5 | 14.99 s |
| A9 | Then I hand 2 to a friend. | 11 apples now. | ANPM only | 0 | 0.541 ms |
| A10 | Maya gave Sam 5 apples. How many apples does Sam own now? | What did the other person have before the transfer? I only track your own holdings here. | ANPM only | 0 | 0.314 ms |
| A11 | How many apples do I have now? | You have 11 apples. | ANPM only | 0 | 0.223 ms |
| B1 | How many apples do I have now? | How many apples did you have before this turn? | ANPM only | 0 | 5.587 ms |
| B2 | I have 31 apples and give 12 to a friend. | 19 apples now. | ANPM only | 0 | 10.141 ms |
| B3 | I have 24 apples and collect 7 from a neighbor. | 31 apples now. | ANPM only | 0 | 0.649 ms |
| B4 | Then I give 4 to a friend and hand 8 to a friend. | You have 19 apples. | ANPM only | 0 | 0.993 ms |
| B5 | Then I collect 3 from a neighbor. | 22 apples now. | ANPM only | 0 | 0.440 ms |
| B6 | I own 22 apples and give 6 pears to a friend. How many apples and pears does my friend have? | What did the other person have before the transfer? I only track your own holdings here. | ANPM only | 0 | 0.282 ms |
| B7 | How many apples do I have now? | You have 22 apples. | ANPM only | 0 | 0.189 ms |
| C1 | Then I give 2 of them to a friend. | Which item do you mean, and how many did you have? | ANPM only | 0 | 2.272 ms |
| C2 | I have 18 apples and hand 7 to a friend. | 11 apples now. | ANPM only | 0 | 11.684 ms |
| C3 | Then I give 1 of them to a friend. | 10 apples now. | ANPM only | 0 | 0.499 ms |
| C4 | I have 10 apples and give 3 to a friend unless I need them for a pie. | Did the transfer actually happen? Please clarify before I update your count. | ANPM only | 0 | 0.227 ms |
| C5 | How many apples do I have now? | You have 10 apples. | ANPM only | 0 | 0.281 ms |
| D1 | I have 14 apples and give 3 to a friend. | 11 apples now. | ANPM only | 0 | 13.034 ms |
| D2 | I have 20 pears and give 2 to a friend. | 18 pears now. | ANPM only | 0 | 0.706 ms |
| D3 | Then I give 2 of them to a friend. | Which item do you mean (apples, pears)? | ANPM only | 0 | 0.362 ms |
| D4 | How many apples do I have now? | You have 11 apples. | ANPM only | 0 | 0.551 ms |
| D5 | How many pears do I have now? | You have 18 pears. | ANPM only | 0 | 0.228 ms |
| D6 | Then I give 2 pears to a friend and collect 4 apples from a neighbor. | You have 16 pears and 15 apples. | ANPM only | 0 | 0.832 ms |
| D7 | How many pears do I have now? | You have 16 pears. | ANPM only | 0 | 0.233 ms |
| D8 | How many apples do I have now? | You have 15 apples. | ANPM only | 0 | 0.253 ms |
| E1 | How many pears do I have now? | How many pears did you have before this turn? | ANPM only | 0 | 2.288 ms |
| E2 | I have 46 pears and collect 9 from a neighbor. | 55 pears now. | ANPM only | 0 | 11.735 ms |
| E3 | Then I hand 7 pears to a friend and give 6 pears to a friend. | You have 42 pears. | ANPM only | 0 | 1.072 ms |
| E4 | A friend says she will give me some pears if I win. How many should I count? | Count 42 pears now. If you win and your friend gives pears, add that number—but it isn’t specified, so the total can’t be determined yet. | Inkling fallback | 1 | 8.03 s |
| E5 | Then I hand 8 of them to a friend. | 34 pears now. | ANPM only | 0 | 0.569 ms |
| E6 | How many pears do I have now? | You have 34 pears. | ANPM only | 0 | 0.202 ms |

## What the teacher established

For each novel construction, Inkling answered the user, labeled the event IN or OUT, solved a changed-number example, gave reciprocal balances for both parties, and solved one case with a different countable item. Independent checks reopened the three binary programs, checked that each operator reads nodes 0 and 1 in order, and matched the hashes of the five visible answers to the saved evidence. For give, the changed amounts yielded 24 apples, the two-holder check yielded 36 and 34, and the new-item probe yielded 21 pencils. For collect, the corresponding values were 38, then 58 and 12, then 31. [Verified lessons and recovered graphs](trial-02/lessons.json)

The three persisted pathways contain 9 numerical nodes and 6 operand edges. The recovered pathway store measured 1,358 bytes including its lookup data and accounting. The three checkpoint files with teacher evidence occupy 4,495 bytes, excluding filesystem block allocation, the offline routing bank and its journal. All four later processes reopened the same three files.

## Teacher cost and bypass controls

| Cold turn | Ordinary teacher wall | Additional qualification | Total request wall | Foreground positions |
| --- | ---: | ---: | ---: | ---: |
| A1 | 3.21 s | 8.75 s | 11.99 s | 975 |
| A4 | 2.45 s | 9.80 s | 12.25 s | 911 |
| A8 | 4.96 s | 10.03 s | 14.99 s | 1006 |

| Same prompt | Second Inkling-only wall | Current route wall | Current route |
| --- | ---: | ---: | --- |
| A1 | 3.32 s | 11.99 s | Inkling fallback |
| B2 | 3.38 s | 10.141 ms | ANPM only |
| C2 | 3.25 s | 11.684 ms | ANPM only |

Median wall time for the 25 acquisition-free positive turns was 0.551 ms. All measured local timings include session resolution, an HTTP observer wrapper and Python orchestration. Values are individual observations. Bypass controls used two consecutive submissions of each prompt to an already running server. All captured foreground calls requested cache_prompt=false. The second ordinary control warms the server process without requesting reuse of the prompt KV cache. Foreground audit reconciled 22 request IDs. An independent feedback worker issued 4 background label probes (663 positions), excluded from foreground counts. It verified three domain labels and withheld the uncertain reserve observation. [Native audit](trial-02/audit.json) · [Controls](trial-02/bypass.json)

## Scope and failed development round

The first integrated version passed 25/31 after visible-answer checks. One incoming phrasing failed admission, corrupting later expected holdings. A conditional fallback returned empty output. A third-party fallback fabricated a friend’s inventory. A fresh item unexpectedly retrained a known action. All earlier traces are retained. [First results](development-01/scores.json)

The grammar supplies a supported count-transfer frame and two candidate operations. The study measures automatic selection and validation within those assumptions. It does not establish unrestricted sentence understanding or learned arithmetic opcodes. Local holdings are personal to one session. A new construction may need separate teaching.

## Reproduce in WSL

From the ANPM checkout, start the existing configured teacher server. Use a new output directory for each run. The acceptance panels and their answers are read only by the evaluation process.

```sh
d=docs/experiments/2026-12-13-session-transfer
out="$d/reproduction-$(date +%s)"
export PYTHONPATH=scripts ANPM_ROUTER_TEACHING=on
for s in A B C D E; do
  bash scripts/dev.sh run python "$d/run-session.py" session_"$s" "$out" || exit 1
done
bash scripts/dev.sh run python "$d/run-session.py" bypass "$out"
bash scripts/dev.sh run python "$d/grade.py" "$out"
bash scripts/dev.sh run python "$d/audit.py" "$out"
bash scripts/dev.sh run python "$d/inspect-lessons.py" "$out"
```

See [the frozen protocol](METHOD.md) and [all case scores](trial-02/scores.json).
