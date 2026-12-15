# Learning abbreviated and shared units from the four missed questions

All four initial independent motion questions failed. We took only their text after scoring and presented each to Inkling. The first pass and the subsequent teaching pass are separate. The original 0/4 score remains unchanged. On repeat, **all four correctly selected the existing graph** and identified each input in source order.

| Source | First failure | After teaching |
|---|---|---:|
| D01 | “7 and 5 miles per hour” supplied a unit only once. | 24 miles |
| D02 | “km/h” did not match the full unit “hours”. | 75 kilometers |
| D03 | “mph” represented both numerator and denominator. | 6 miles |
| D04 | “km/h” plus an unfamiliar full question did not match a learned frame. | 9 kilometers |

The independent evaluator checked input spans, order, selected arithmetic and units. The four original restrictions still deferred. On the next independently written panel, ANPM returned **0/4** answers and all **4/4** controls deferred. The untouched changed version F194 also deferred. All four new panel members have recognizable inputs. The unresolved parts are their statements and questions. The [separate factoring experiment](../factoring/README.md) tests precisely this distinction.

## How the correction works

The original compact procedures remain unchanged. The new fallback learner handles another structural form, two identically written rate units and a third amount, with the first unit optionally inherited through coordination by “and”. The learner retains the whole source to decide whether the current situation is known. The source snippets, names and unit abbreviations were not entered into the production router.

The teacher must confirm that both quantities apply over the complete common interval, identify a literal decisive clause and expand the physical unit. The dispatcher then requires all the following conditions.

1. The actual foreground answer agrees with a fresh numerical reading in the original spelling.
2. Expanding the units into separate explicit rates preserves the same answer.
3. Stating that application over the complete interval is unknown yields an unknown answer.
4. Separate numerical changes to each input, a tie and a reversal select exactly one existing numerical program. The final check confirms that program on a vector withheld from selection.

Answer and input roles in the new record are measured on receipt, with full teacher evidence on disk. Two repeated descriptive labels receive distinct position letters. Unit and operand offsets remain inspectable. The marker for D01 records that a unit was inherited. A new rate notation or a change to the asserted relationship does not inherit the old permission automatically.

## Teacher reliability

The first exploratory unstructured responses were not all trustworthy. For D03 the result line came first, violating the requested format. For D04 **one response contained both 15 and 9 kilometers**. The 15 km figure is the slower walker's individual travel. The original answer visible to the user, a fresh structured numerical answer, an independently expanded question and every changed-input test supported 9 km as the separation. We excluded *all* initial unstructured exploratory readings from promotion and counted them in the ledger. We required the same subsequent checks for every question.

The teacher also confused numerator and denominator when shown a whole story. We therefore query the isolated rate expression separately, cross-check the denominator against the written third unit and verify the complete expanded question. Consistency of one model across prompts is useful evidence, but does not amount to independent ground truth. The separate graders use arithmetic and source labels that were unavailable to training.

## Budget and verification

There were 76 additional calls to Inkling and 22,861 evaluated positions (18,825 prompt and 4,036 decode). This includes the discarded exploratory responses, replayed public-style foreground requests and ancillary worker reviews. We staged probes under the same 10% guard before running the ordinary worker in an isolated copy. The worker used its real connected teacher answers and learned all four bindings. The personal release replayed only signed evidence and verified every new file hash. It added four input bindings, four connection files, and zero numerical programs. Stored pathway RAM rose by 1,141 bytes, from 424,821 to 425,962 bytes. The store went from 140 to 144 checkpointed records. Checkpoint bytes grew from 472,524 to 474,620. Minimum available RAM was 72.221% in WSL and 36.265% on Windows.

Developer tests changed the same three numbers in six ways for each question. All 24 worked locally, including equal rates and reversed speed rankings. All 16 changes to durations, starts and constraints deferred. Timers for these single local samples had per-question medians of 2.41–2.73 ms. These exact-wording numerical tests measure reusability within each binding. They do not establish language generalization.

[Teacher calls and costs](acquisition.json) · [Personal release](activation.json) · [New numerical checks](checks.json) · [First panel after coaching](../../../evaluation/distance/coached.grades.json) · [Fresh panel](../../../evaluation/distance-last/coached.grades.json) · [Test log](tests.log)

```sh
P=docs/experiments/2026-12-14-text-relations/public/induction/coaching
python3 "$P/census.py"
PYTHONPATH=scripts bash scripts/dev.sh run python "$P/checks.py"
PYTHONPATH=scripts:tests bash scripts/dev.sh run python -m unittest test_three_port_induction test_rate_alias
```
