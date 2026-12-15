# Learning an inventory change from ordinary Inkling answers

The personal Inference window recorded six correct Inkling answers across three input forms. The whole-prompt recognizer declined each twice, and the old path had no compiler for signed integer expressions or an inventory change. The repeated answer was never presented to a numerical learner. [Original records and method](../2026-12-12-desktop-learning-audit/README.md)

## The learning decision

The desktop now binds two nonnegative integer inputs. A single-owner change also binds the action, noun and change modifier. It keeps these in the contract, while the numbers remain request inputs. No dictionary says which verbs mean addition or subtraction. One plain teacher result can fit more than one interpretation. The learner changes both quantities twice, retaining the same wording, and keeps an operation only if its inferred results agree with all three finished teacher answers. Thus observing the number 197 cannot authorize serving 197 for a different input.

Explicit arithmetic has a separate binding rule. A symbol or arithmetic word supplies the operation and both operands must have the same unit, or neither may have a unit. The lesson still needs an ordinary Inkling answer and two changed-input checks. The word “minus” with apples and a minus sign with no unit can subsequently reach the same admitted operator. On each hit the existing arithmetic graph executor reads two operands and evaluates its third node. Its packed binary ABI calls the second slot `rate`. In these contracts it holds an integer change or right-hand operand. The trace displays the numerical role and actual value. The original evidence is retained with the checkpoint.

## Measurements

The script submitted each question to the desktop's normal public entry point. It reopened a temporary persistent RAM store on every request with experimental history logging disabled. The GPU teacher was shared with other tests. Wall times below include teacher queueing and (on cold admissions) two synchronous qualification calls. Each time is one observation. [Complete route, node and timing receipts](results.json)

| Request | Answer or decision | Request time | Teacher positions, prompt / decode |
| --- | --- | ---: | --- |
| Original 200 apples, eat 3. Empty store | Inkling answered 197. Admitted a subtraction graph. | 18.923 s | 69 / 78 for the answer, plus 138 / 165 for qualification |
| Same request after reopening | ANPM returned 197 apples | 0.282 ms | 0 / 0 |
| Changed wording and counts, 54 apples, eat 8 | ANPM returned 46 apples | 0.157 ms | 0 / 0 |
| 20 apples, buy 4, “how many do I have left?” | Inkling gave 24 and an alternative of 16. Lesson withheld. | 15.181 s | 69 / 637 |
| 33 apples, buy 9, “how many do I have left?” | Inkling gave two alternatives. Lesson withheld. | 22.729 s | 69 / 639 |
| 200 apples minus 3 apples | Inkling returned 197 apples. Admitted an explicit subtraction graph. | 36.158 s | 58 / 64 for the answer, plus 116 / 110 for qualification |
| 200 − 3, first appearance of symbolic form in this store | ANPM returned 197 | 0.689 ms | 0 / 0 |
| 31 pears minus 8 pears | ANPM returned 23 pears | 0.163 ms | 0 / 0 |
| 6 − 13 | ANPM returned −7 | 0.220 ms | 0 / 0 |

A development trial capped questions at 256 tokens. That hid Inkling's visible answer for the two buy prompts. With the normal configured general-text budget, Inkling completed the answers but offered conflicting operation choices. The learner declined both and preserved the earlier graph. The automated test independently supplies two different teachers for the same unfamiliar verb and verifies that one store learns addition and the other subtraction. That test checks induction, while this live experiment establishes subtraction only. [Development receipts](development-results.json) · [Regression tests](../../../tests/test_count_lesson.py)

## The user's persistent store

Six existing completed, matching native receipts were qualified in their original order. The first story and first explicit expression each needed two fresh changed-number teacher calls. The remaining four observations matched existing graphs. Five independent public requests then reopened the personal checkpoint and succeeded with the teacher connection disabled, including two changed-input questions. No user history or existing checkpoint was cleared. [Personal receipts and local answers](personal.json)

Run the independent private-store study from the WSL checkout with Inkling available.

```bash
bash scripts/dev.sh run python docs/experiments/2026-12-12-count-induction/exercise.py
bash scripts/dev.sh run python -m unittest discover -s tests -p test_count_lesson.py
```

The study covers two-operand integer expressions and a narrow English inventory frame. Mixed units, additional actors, quantities or requested tasks, negation, decimals and ambiguous teacher responses need other bindings or verification. An expression can give a negative integer. A story about remaining items defers when the result would imply negative inventory. The two first-time changed-input checks currently add to foreground time.
