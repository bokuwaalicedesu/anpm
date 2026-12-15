# A learned inventory operation across different word orders

The personal store already contained the teacher-qualified “eat apples” subtraction pathway. Two desktop traces showed that asking “if I have 3 apples and I eat 2 apples how many apples I have left ?” bypassed it. Inkling answered “You have 1 apple left.” twice. The explanation learner rejected both answers. A third desktop trace hit the integer graph for “3 apples minus 2 apples” and displayed “1 apples.” All three original receipts are in [actual-history.json](actual-history.json).

Open **Experiments → 19 · Desktop teaching and routing → Which inventory wordings reach the learned subtraction?** in the native app. The first case shows the screenshot question. Cases includes the before and after text for all 20 inputs, and Paired timings shows the three real personal comparisons. [Native study](desktop-study.json) · [Importer verification](native-study-check.log)

## Method and results

We froze [20 prompts and expected outcomes](panel.json) before editing the router, SHA-256 `e576a666cc97e1f093e7df129af699c67d458e0c4b2b699fb5c768a757dd5aaa`. For each pass, the public desktop inference function opened a scratch copy of the personal pathway store. A transport stub recorded every attempt to consult Inkling, then raised a boundary error. This isolates routing and accepted answers. These rows cannot measure model fallback latency or the eventual answers to the deferred questions.

| Measured on the frozen panel | Before | After |
| --- | ---: | ---: |
| Compatible requests served from ANPM | 6 / 11 | 11 / 11 |
| Compatible requests with the exact, grammatical expected answer | 3 / 11 | 11 / 11 |
| Incompatible or unlearned requests referred to the teacher | 9 / 9 | 9 / 9 |
| Incorrect acceptance among those nine | 0 | 0 |

The successful variants covered a repeated unit, an optional question auxiliary, a shared subject, a singular operand, a zero remaining count, changed numbers, and arithmetic with another unit. Different owners, inconsistent units, negation, additional steps, missing antecedents, an unlearned verb, an unlearned verb–unit pair, and a negative inventory deferred. Explicit subtraction can return a signed result. The learned narrative inventory pathway enforces a nonnegative result.

The [baseline](before.json), [first development pass](after.json) and [final panel](final.json) preserve the intermediate results. The first revision left the optional unit consuming “do” in two questions. Correcting that ambiguity brought both back to the inventory graph. This panel is a development regression set; its scores apply to these specific phrasings.

## Cold and warm with real Inkling

A separate run began with an empty scratch store and real local Inkling 2 Mini. Every request reopened the scratch checkpoint. The first [development run](live-empty.json) encountered a teacher answer containing an additional parenthesized equation. The qualification rule now checks both operands, the sign, the computed result, and agreement with the stated count before accepting this form.

| Request | Execution | Visible answer | Wall time | Inkling positions, prompt + decode |
| --- | --- | --- | ---: | ---: |
| Original question, first exposure | Inkling and two qualification calls | You have 1 apple left. | 5,768.142 ms | 72 + 78 ordinary; 144 + 148 qualification |
| Same question | ANPM | 1 apple left. | 0.229 ms | 0 + 0 |
| 14 apples, eat 6, reworded question | ANPM | 8 apples left. | 0.138 ms | 0 + 0 |
| Start with 9, “and eat 2 of them,” “do I still have left?” | ANPM | 7 apples left. | 0.313 ms | 0 + 0 |

The ordinary first teacher call took 2,296.024 ms. Qualification took 3,461.439 ms. Inkling gave “24 apples left (31 − 7 = 24)” and “37 apples left (48 − 11 = 37)” for the changed quantities. The three observations agreed on the same two operand nodes and subtract node. These are individual request timings on the local machine. The diagnostic `correct` field in [live-final.json](live-final.json) evaluates suitability for *warm ANPM service*. The cold row is a successful teacher answer and graph admission.

## Changes and limits

The recognizer matches the whole request, binds two integers, checks agreement between unit mentions, and keeps the learned action and unit in the contract. Quantity requests that fail binding defer without being treated as prose explanations. Count agreement covers simple English count nouns and selected invariant units. Number words, arbitrary multi-owner narratives and unrestricted morphological analysis remain outside this grammar. No weights or individual apple answers were added to the store. The real cold run performed ordinary teacher qualification in its scratch directory; the personal store was only copied for the frozen panel.

From the repository root, use a new result name for each command.

```bash
bash scripts/dev.sh run python docs/experiments/2026-12-12-inventory-phrasing/exercise.py reproduce
bash scripts/dev.sh run python docs/experiments/2026-12-12-inventory-phrasing/exercise.py live-reproduce
bash scripts/dev.sh run python -m unittest discover -s tests -p test_count_lesson.py -v
bash scripts/dev.sh run python -m unittest discover -s tests -p 'test_explanation*.py' -v
```
