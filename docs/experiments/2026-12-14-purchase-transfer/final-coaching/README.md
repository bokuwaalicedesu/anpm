# Learning the two missed buyer descriptions

**First encounter, 2/4. After teaching, 4/4.** The first score comes from four independently written purchase questions with Inkling disconnected. Only after that score was recorded did the two unanswered texts become teaching inputs. The repeat used the same four questions. We ran no further unseen language exam after teaching.

## Why a correct answer did not always become a lesson

Both questions failed at the same point in generation 5. ANPM could locate the known unit price and requested item. It could not attach *a local club* or *a local school* to the bill. Replacing the local buyer with a named person made all four numerical variations pass even before teaching.

The club learned through the existing process. The school revealed a second failure in the teaching process. Its last sentence reads “If each flute was $10, how much was each drum?” Inkling correctly answered $9 and identified an individual purchase price. Asked to quote the goal, it paraphrased it as “Find the price of each drum.” A second review of the whole sentence returned “drum” but labeled the request as something else. The old teaching gate waited for an exact quote and stopped. There was no arithmetic lesson to repair.

We changed only the teaching gate. When the overall task is affirmative, both readings name the same literal item and the last sentence contains one price statement followed by a comma and a question without an additional price, Inkling can review the question on its own. It identified a per-unit price and quoted “each drum.” The first retry still failed because the previous quote was “drum.” The final check requires the longer noun phrase to occur literally in both the question and the original proposed goal, ending in the originally identified item. This decision only permits teaching checks to begin. The full original prompt, including the condition before the comma, remains subject to the usual scope checks.

Both sources exposed a further limitation. One structured teacher review incorrectly labeled the price as a bundle and the requested object as the priced item. We retained that disagreement. The independent worked answers, units and cost of the priced line, changed numbers, exchanged items, and explicitly changed bundle basis all matched the expected arithmetic. The existing qualification policy uses these checks for ownership and price basis. Both reviews also identified exactly two purchases with no extra charges. No purchase wording was added to the serving router by hand.

[Club’s first answer](L01/foreground.json) · [School’s first answer](L03/foreground.json) · [Initial refusal to nominate](L03/attempt1.json) · [First retry](L03/attempt2.json) · [Final teaching decision](L03/summary.json)

## How the experiment worked

We saved the earlier learner as generation 5, built two isolated copies, and asked one missed question in each. The runner invoked the ordinary worker’s qualification function on the completed Inkling answer with automatic scheduling disabled for the study. This separated foreground and teaching measurements and prevented duplicate work. Every native call, including failed nominations, was journaled. Retries reused the saved calls. Each learner answered its own question and still deferred on the other. Merging the two verified source journals into a new copy of generation 5 and invoking the ordinary publisher produced generation 6. The merge and tests used a disconnected teacher.

| Question | Original correct unit price | First teacher call | Teaching across attempts | Warm ANPM lookup |
|---|---:|---:|---:|---:|
| Local club buys whistles and shirts | $12.00 per shirt | 5.034 s | 57.316 s | 0.752 ms |
| Local school buys flutes and drums | $9.00 per drum | 5.524 s | 66.998 s | 0.557 ms |

The first column of timings measures Inkling’s connector call after the miss. Teaching time is the sum of timed calls to the ordinary qualification function. It excludes the time spent investigating and editing the gate. The last column gives the median of ten warm purchase lookups after a first lookup. It omits other application work. The GPU was available to another study during teaching. The different timing boundaries and shared conditions preclude a controlled speed ratio.

## What changed and what stayed the same

The altered numbers and buyer substitutions were frozen before native coaching. We tested each variation with its original buyer and a named person. The total and both counts stayed fixed when we exchanged the priced product and the requested product. ANPM had to recover the quantities for their new roles and calculate the requested amount.

| Current bill | Original priced item | New priced item |
|---|---|---|
| Four whistles and six shirts cost $40.10 | A whistle costs $1.25. One shirt costs **$5.85**. | A shirt costs $1.25. One whistle costs **$8.15**. |
| Five flutes and three drums cost $31.80 | A flute costs $2.40. One drum costs **$6.60**. | A drum costs $2.40. One flute costs **$4.92**. |

ANPM went from 4/8 to 8/8 on these numerical and ownership variations. All 24 adverse variations still deferred, including ambiguous buyers, extra charges, a different product, a bundle rate and a changed goal. All 558 prior developer checks passed. The application rerun across the 102 opened prompts yielded 49 correct prices, one expected local clarification and 52 protective deferrals. These overlapping evaluations should be reported separately.

The arithmetic graph stayed the same. ANPM learned the buyer expressions as units in the purchase description. The broader buyer classes from WordNet were unchanged. The compressed reader grew from 15,012 to 15,140 bytes. The generation 6 checkpoint including its envelope is 19,382 bytes. The prior generations are retained separately. Neither measurement includes Python object or total process memory.

The two foreground calls used 564 Inkling positions. The 31 additional calls used 10,090 positions. All 33 finished normally. Across the three supervised coaching runs, minimum available physical memory was 34.099% on Windows and 73.121% in WSL. The 10% stop was not reached.

[Inputs](inputs.json) · [Changed cases](changes.json) · [Before](changes-baseline.json) · [After](changes-automatic.json) · [Individual learning effects](coaching-matrix-automatic.json) · [Original 401 checks](audit-automatic.json) · [Later 157 checks](prior-automatic.json) · [Call counts and receipts](incremental-cost.json) · [Generation and code identity](automatic.json) · [Application scores](../evaluation/third/g6.grades.json)

## Reproduce from the saved journals

The ordinary publisher verified 469 checks covering 73 signed sources. The script below starts from the stored generation 5 snapshot. It blocks socket and teacher calls during nomination. Choose a new replay name for each rebuild.

```sh
cd /home/david/projects/anpm
export PYTHONPATH=scripts
D=docs/experiments/2026-12-14-purchase-transfer/final-coaching
bash scripts/dev.sh run python "$D/census.py" --verify
bash scripts/dev.sh run python "$D/nominate.py" nominate replay
bash scripts/dev.sh run python "$D/reversals.py" replay
bash scripts/dev.sh run python "$D/validate.py" replay "$D/replay.json"
bash scripts/dev.sh run python "$D/prior.py" replay
bash scripts/dev.sh run python "$D/matrix.py" replay
```

The frozen inputs have SHA-256 7473c755d9e882216c67bfb786c5136c873b2786e2b897e0ef7097a9c8880d26. The developer variations have SHA-256 0c1b98ded5eaff3121af8c375c90536096c5994d2d04b141b90667713c80af08. The published reader payload has SHA-256 7f6e51f0c97246e9f26b2ac9552a521b2c74ef58d79f118267b4335627dbe5c7.
