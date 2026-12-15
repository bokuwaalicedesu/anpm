# Teach the subjects first, then test composition

Can a growing ANPM answer a new question from previously acquired parts? Two case studies transfer knowledge across subject roots. A third studies the boundary of a learned explanation about RAM. The same persistent desktop ANPM received six introductory lessons before any of the new project briefs. The teacher was the local Inkling 2 Mini on a 12 GB RTX 4070 in Ubuntu-20.04 WSL2, using the normal inference harness.

## Order of the evidence

1. Freeze the curricula, prompts and scoring criteria. The separate studies test their declared contracts. The coordinating experiment authored a further panel while the component authors worked independently. Its first results retain misses.
2. Ask six separate questions about basic arithmetic, economics, Python programming, human anatomy, chemistry and nutrition. In the personal store all six ordinary Inkling answers led to different verified explanation graphs. Save their IDs and an on-disk checkpoint before procedural lessons. [Questions](foundations.json) · [Lesson trace files](first-lessons) · [Checkpoint hashes](foundations-checkpoint.json)
3. Teach transferable components through the public inference entry point. For goods, acquire arithmetic, an indirect tax rule at a supplied fictional rate and handling arguments/output in Python. For food science, build separate factual relationships from source cards and the teacher's responses. Archive the teacher output and controls for each. No finished app or complete food-to-organ response is included in the lessons. [Math, economics and code lessons](../2026-12-13-goods-apps/panel.json) · [Anatomy, chemistry and nutrition course](../2026-12-13-food-science/curriculum-prompts.json)
4. In a new process, restore the store. Ask the unseen application questions through the same conversation dispatch as the desktop. Disable the connected teacher at its call site, count attempted calls, evaluate generated programs on independent inputs, and check factual answers against the rubric. A deferred positive receives zero credit. For a negative control, requesting a teacher counts as an abstention. No teacher was actually called on this panel.
5. Score the earlier checkpoint with the same panel to isolate what the specialist lessons added. The separate lab studies also removed each individual subject's executable contribution. Whole request wall time includes the harness. Teacher requests contended for a single inference slot during parallel studies; avoid using the wall-time ratio as an isolated engine benchmark. [Independent panel](independent.json) · [Foundation-only control](foundation-control/scores.json)


```mermaid
flowchart TD
  T[Separate Inkling lessons] --> M[Math: scale and round]
  T --> E[Economics: tax on a pre-tax amount]
  T --> P[Python: accept inputs and report outputs]
  M --> L[Link required inputs to outputs]
  E --> L
  P --> L
  L --> A[Generate a fresh app and test it with actual arguments]
  T --> N[Nutrition: food supplies nutrient]
  T --> C[Chemistry: transformation or mineral constituent]
  T --> H[Anatomy: site or structure]
  N --> J[Match each verified output to the next input]
  C --> J
  H --> J
  J --> B[Explain the food-to-body relationship]
```

## What the system supplies

The programmer supplied a typed numerical comparison, candidate outcomes, build/link rules, English question forms, a restricted Python output backend and the science relation schema. The food curriculum includes human-curated and independently sourced statements. Inkling's observations qualify concrete choices within these capabilities. Removing a taught dependency tests whether those observations actually matter. An introductory definition and an executable component represent different kinds of learning; the checkpoint control measures that distinction. This study does not estimate general competence across all of chemistry, economics or coding.

**Biology examples.** Bread contains starch. Digestion breaks digestible starch down to simple sugars, which the small intestine absorbs. Yogurt supplies calcium, a constituent of the mineral that gives bone structure. The class exercise asks about these relationships. The verifier abstains on individual medical outcomes, uptake quantities and guarantees. [NHS on starchy foods](https://www.nhs.uk/live-well/eat-well/food-types/starchy-foods-and-carbohydrates/) · [NIDDK on digestion and absorption](https://www.niddk.nih.gov/health-information/digestive-diseases/digestive-system-how-it-works) · [NIH on calcium](https://ods.od.nih.gov/factsheets/Calcium-Consumer/)

**Automatic follow-up.** A beneficiary explanation can nominate a new question about resource capacity. The worker verifies that the existing source supports investigating one resource, checks an insufficient-evidence control, then asks the ordinary teacher path to qualify the quantitative program. Before linking the source graph to that program, it evaluates changed installed amounts on opposite sides of the same requirement. Stored links bind the explanation source and numerical contract. A later explanation can traverse that link and show its examples. The resource comparison assumes that the stated demand and available capacity are comparable. It cannot predict a percentage speedup from capacity alone.

**Reproduction.** The case-specific reports include teaching, independent grading, and commands. For the combined checkpoint use the following WSL commands with a new trial directory. Give the model time to complete the separate lessons before running the final command.

```bash
d=docs/experiments/2026-12-13-concept-first-studies
trial=$(mktemp -d)
export PYTHONPATH=scripts
ANPM_ROUTER_TEACHING=manual bash scripts/dev.sh run python "$d/teach-foundations.py" "$trial/store" "$trial/definitions"
for group in goods food capacity; do
    bash scripts/dev.sh run python "$d/combined-study.py" teach "$trial/store" "$trial/components" --group "$group"
done
bash scripts/dev.sh run python "$d/combined-study.py" score "$trial/store" "$trial/score"
```

## Results before the additional wording lessons

The definitions-only checkpoint served **0/6 supported independent requests**. It deferred both negative controls. Separate executable and factual lessons then changed the result.

| Independently written requests | Personal ANPM after component teaching | Measured result |
|---|---:|---|
| Install capacity versus working set | 2/2 | With 10 GB installed and a 19 GB peak, ANPM calculated a 9 GB shortage. With 64 GB installed and a 20 GB peak, it calculated 44 GB of spare capacity. The first syntax had required a binder fix following a separate 1/2 audit. |
| Goods and tax | 2/2 | A candle app calculated 38 cents tax and 498 cents total on two 230-cent items. A pin app reported 30 cents subtotal and rounded 1.5 cents of tax to 2, giving 32 cents total. |
| Food questions on ordinary wording | 0/2 | The grammar deferred two questions even though the independently taught relationships existed. Both original misses are retained in the score. |
| Unsupported promises | 2/2 deferred | ANPM declined to promise an exact computer speedup or that yogurt would prevent every fracture. |

The personal scoring pass ran in a new process with Inkling blocked. The candle and pin apps were executed and checked. Under the original domain panel the goods compiler produced three applications, with 27/27 checks, all four unsupported policies deferred, and removal of any one component preventing a build. Food-science composition passed six core questions and two additional questions. Removing nutrition, chemistry or anatomy prevented the answer on all 18 removal trials. The numerical graph passed 6/6 changed RAM scenarios and 300/300 generated numerical cases within a tested construction. A separate pair of independently written RAM phrasings both deferred before the subsequent teaching of wording. Scope and training cost matter when interpreting these totals. [Personal answers and runnable apps](personal-panel/scores.json) · [Original first-pass wording audit](personal-panel-first/scores.json) · [RAM reserve](third-capacity/scores.json) · [Application study and ablations](../2026-12-13-goods-apps/README.md) · [Food science study and ablations](../2026-12-13-food-science/README.md) · [Capacity study](../2026-12-13-learned-capacity/README.md)

## Learning when additional capacity changes the answer

After an ordinary beneficiary explanation, the worker can ask whether the answer refers to an actual use of a measurable resource. It tests a passage containing only the resource name and checks that the passage uses one meaning of the term. It then teaches a separate capacity comparison, tests cases on opposite sides of the threshold, and links the explanation to the verified calculation. The implemented curriculum recognizes the binder's supported byte and count resources. Other kinds of causal relationships need their own validation.

The first trial withheld the link. Inkling initially accepted a mere mention as evidence. A revised check required a reasoned verdict on the same passage when the short verdict disagreed with the evidence check. The expected label is withheld from the model. Both the initial verdict and the reasoned response remain in the evidence. Starting from the prior store, a normal beneficiary question scheduled the revised teaching. The complete worker and local scoring ran separately for RAM and for parking spaces.

| Independent input after teaching | ANPM result | Teacher positions |
|---|---|---:|
| 7 GB RAM installed, 13 GB working set | 6 GB short. Additional RAM could help when paging is the constraint. | 0 |
| 36 GB RAM installed, same working set | 23 GB spare. The stated working set fits. | 0 |
| 42 parking spaces available, 57 needed | 15 spaces short | 0 |
| 93 parking spaces available, 61 needed | 32 spaces spare | 0 |

A final end-to-end run started from an empty store with **one user question, “What is RAM?”**. The normal background worker learned the other four facets, then admitted the capacity connection. The conditional-benefit job recorded 4,349 teacher positions. With Inkling blocked, the beneficiary explanation took 3.02 ms and the two new installed-capacity cases took 0.28 ms and 0.17 ms. [Initial question](ram-one-question-final/first.json) · [Automatic teaching](ram-one-question-final/training.json) · [Teacher-blocked scores](ram-one-question-final/score.json)

A bare question about seats also elicited more than one meaning from Inkling in an earlier trial. That trial withheld its link. The personal desktop store's RAM connection was verified through the standard worker function with priority given to that queued lesson, then served with the teacher blocked. The isolated two-domain trials used the automatic queue. [First RAM trial](auto-ram-first/training.json) · [Initial seats trial](auto-seats-first/training.json) · [RAM verification](auto-ram-reasoned/review.json) · [RAM scores](auto-ram-reasoned/score.json) · [Parking verification](auto-parking-reasoned/review.json) · [Parking scores](auto-parking-reasoned/score.json) · [Personal verified link in use](personal-benefit-local.json)

## Where the router still defers

In the independent food panel, the researcher supplied the two missed questions to Inkling after recording the result. ANPM learned two verified wording families. Both previously missed questions then worked, as did the study's two additional changed-food constructions. Both positive prompts on a third sealed wording panel still deferred. One asks what happens to the starch *after eating rice*, while the other asks about the role of calcium *in building bone tissue*. Existing factual links can be present even when routing misses. The independent medical-guarantee control also deferred. [Original food re-test](wording-retest/scores.json) · [Third food panel](third-food/scores.json)

In a separate RAM trial, Inkling taught which value describes the job's footprint and which describes a computer's installed memory. A new frozen panel changed both values and reversed the comparison outcome. ANPM correctly calculated 26 GB spare and an 18 GB shortfall. A further wording, “The software's memory demand peaks at … My computer came with …”, still deferred. The negated-footprint control also deferred. No scoring examples from this panel were used to admit the wording. [Sealed prompts](novel-roles-panel.json) · [Answers and deferrals](role-transfer/scores.json)

The final personal-store re-test served **6/6 on the original supported prompts**, with no teacher positions. Both negative controls still deferred. The earlier results remain 0/6 for definitions only and 4/6 after the component lessons. The two missed food prompts had now been through the teacher, so this last score measures recovery. [Complete final re-test](personal-final/scores.json)

The native desktop shows four studies under **Experiments → 22 · Teach concepts before application**. In **Inference → Examples**, select **Check a RAM upgrade**, **Build a goods-tax receipt app** or **Trace starch digestion** to see live execution. The app example offers **Full response → Save Python app**. [Conversation examples](desktop-examples.json) · [504 Python tests](project-tests-final.log) · [Release CTest](ctest-release.log) · [Sanitizer CTest](ctest-sanitized.log)

[How the desktop decodes the math, tax and Python nodes](../2026-12-13-semantic-memory-view/README.md)
