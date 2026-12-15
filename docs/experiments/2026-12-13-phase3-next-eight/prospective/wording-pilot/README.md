# Does teacher-authored wording transfer to ANPM?

Inkling generated three new word problems about ordered selections with unrestricted repetition. In separate contexts it solved each problem from its own wording. Every last printed integer matched the Cartesian-product count. Only two responses had consistent explicit result claims. ANPM's current binder recognized none of the three questions, and the ordinary offline route deferred all three. The experiment changed no router, procedure or personal memory. [Frozen protocol](protocol.json) · [Scores and recorded claims](grade.json) · [Offline traces](offline.json)

## Method

Before any teacher call we fixed the source question, three settings, dimensions, prompt instructions, token limits, grading criteria and a single attempt for each author and solver. Inkling received the original seven-color/four-slot example and explicit substitute dimensions while writing. Each subsequent solver call received only its author's verbatim question and a general instruction to show working and label the answer. All six requests returned distinct native request IDs and completed normally. A separate evaluator computed the counts by enumerating ordered tuples. We used a disposable store copy and isolated network namespace for the unchanged ANPM. [Checksum](freeze.sha256) · [Collection code](run.py) · [Verbatim generated inputs](panel.json)

| Topic | Intended inputs | Inkling's visible result claims | Language and scope | Offline ANPM |
| --- | --- | --- | --- | --- |
| Maritime flags | 6 alternatives, 2 positions | 36, 36 | Explicit reading order, one alternative at each place, independent choices and reuse. It asked the same question twice. | Deferred, 46.908 ms |
| Short tune | 3 alternatives, 5 successive beats | 243, 243 | Explicit ordered beats, full occupancy, independence and reuse. The solution repeated its explanation and joined the first result to the following word. | Deferred, 5.928 ms |
| Bracelet | 5 alternatives, 4 ordered places | 1,024, then 625 | It specified order, one occupant and reuse. “5 different alternatives are placed into 4 ordered places” can be read as placing the inventory itself. The question never explicitly says each place can choose freely among all five. | Deferred, 5.328 ms |

The bracelet solver interpreted the inputs as five options for each position and wrote the correct computation `5^4 = 625` after explicitly labeling 1,024 as a result. Both claims remain in the receipt. At acquisition, the numeric extractor returned 625 and missed the preceding conflicting label when a newline and prose followed the number. For this diagnostic we counted every explicit result label independently. The bracelet response fails that consistency check. [Flag answer](W1-solution.json) · [Tune answer](W2-solution.json) · [Bracelet answer](W3-solution.json) · [Independent claim audit](grade.py)

The six teacher calls used 1,884 native positions, including 816 for question writing and 1,068 for solutions. The RAM supervisor recorded minima of 82.304% in Linux and 44.470% on the host. No offline probes attempted network access. Each timing is a single observation. [RAM supervisor](ram.json) · [Offline evidence](offline.json)

## What the results establish

Inkling produced two internally consistent worked examples in different settings and used some new role words, including “beat” and “alternative.” It also repeated much of the language in the experimenter's writing instructions. The same frozen model wrote and solved each prompt, so the two roles share training and assumptions even though their chat contexts were separate.

The counting graph can already execute all three intended powers. The missing evidence is whether a particular phrase denotes the number of possible occupants per position, whether positions are distinguishable, whether all positions must be filled, and whether every position independently uses the same set. A correct total on these numbers cannot prove any one of those language bindings. The bracelet example also shows that a prompt containing “ordered places” and “repeat” can leave the actual assignment unclear. No generated phrase was promoted on this evidence. [Flag wording](W1-author.json) · [Tune wording](W2-author.json) · [Bracelet wording](W3-author.json)

## Verifier correction and recheck

A labeled integer ends at the line boundary, even if a new paragraph follows. The verifier now inspects each labeled answer, including an earlier answer at the start of a response. A labeled equation may begin with an operand, so the verifier reads the result of the equation before comparing the claims. The bracelet evidence changed from 625 accepted to disagreement withheld. The flag and tune still returned 36 and 243. A second offline pass confirmed that all three teacher-written prompts continued to defer at routing. [Final route receipts](offline-after-verifier.json) No pilot wording entered the store.

We also regraded the actual source and all three archived changed-input responses used to admit T75. Ordered Cartesian enumeration matched every revised conclusion, respectively 2,401, 9, 16, and 64. The previously admitted graph required no change. This recheck contacted no teacher and wrote no personal record. [Native IDs, before/after and independent enumeration](verifier-regrade.json) · [Regrade code](regrade.py) · [Regression tests](../../../../../tests/test_repeated_choices.py)
