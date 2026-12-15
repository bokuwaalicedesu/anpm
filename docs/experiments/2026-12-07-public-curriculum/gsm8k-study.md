# Can a published word problem add a numerical pathway?

Inkling solved a public training question about a newspaper subscription. ANPM compiled Inkling's visible equation into seven nodes with six operand edges. The persistent store acquired its first percentage-change **remaining amount** contract. It already contained a purchase-discount graph capable of related arithmetic. This observation measures growth of a typed execution contract with supervised argument binding. The current percentage router could not bind the original wording on its own. [Frozen panel](../../../benchmarks/public-gsm8k-percentage-v1.json) · [Initial acquisition](gsm8k-lesson.json)

## Sources and selection

We sought one naturally written example that could exercise a missing percentage contract in the owner's existing store. A preliminary search through SmolTalk MetaMathQA found an after-tax question at index 676, corresponding to the already-admitted increased-final contract. A subsequent search for an unambiguous forward discount examined rows 2 through 4,899 of that revision, outside the two math rows in the broad study. Requests to the viewer reached its rate limit. For example, row 940 asked for an original price and row 3,105 left the price before discount ambiguous. We switched to the smaller original GSM8K train JSONL. No SmolTalk question from this targeted search was sent to Inkling. [Broad sample source pin](source-method.md)

In the first 1,000 GSM8K **train** rows, the targeting screen required an explicit dollar amount, percent, two numeric literals in total and sale/discount/savings wording. We reviewed the three candidates in file order. Rows 152 and 937 described forward discounts. Row 375 asked for an original wholesale price. The frozen lesson uses row 152, the first qualifying row. A separate audit ran the unchanged percentage-language binder on *every* question in this prefix. Of 1,000 rows, 145 mentioned percentages and zero bound. Thus scalar agreement conditional on binding has no observations. Other than the three reviewed rows, eligibility for this particular skill was unlabelled. The bounded reader consumed 554,266 bytes. [Audit results](gsm8k-binder-audit.json) · [Audit script](../../../scripts/audit-public-percentage.py) · [Pinned GSM8K corpus and MIT notice](https://github.com/openai/grade-school-math/tree/3101c7d5072418e28b9008a6636bde82a006892c)

We froze the source line and question digests, supplied the compiler with the base of 80 dollars, a rate of 45% and the requested final amount, and prepared two changed-input requests and one ambiguous guard. Inkling received only the publisher's original question with general percentage formatting instructions. The donor's worked solution was excluded from the teacher input and graph. We extracted the donor's final scalar for an offline check against an independent oracle. Neither the example nor the two authored probes tests whether Inkling encountered the data during its own pretraining. [Study harness](../../../scripts/study-public-percentage.py)

## What ANPM learned

The source answer from the local model was 44 dollars. Inkling expressed the calculation as the original base times one minus 0.45. The existing compiler matched the decimal to the supplied percent and normalized it as rate divided by 100. It checked an exact polynomial identity for the base and rate before admission. The saved graph reads the two bound inputs, creates constants one and 100, divides, subtracts and multiplies. This is a compilation of a displayed equation. Hidden transformer activations were not used. [Teacher answer, graph, proof and node traces](gsm8k-lesson.json)

| Acquisition measure | Before | After |
|---|---:|---:|
| Resident numerical records | 9 | 10 |
| Numerical nodes / operand edges | 45 / 44 | 52 / 50 |
| Retained pathway heap | 6,932 B | 8,168 B |
| SSD checkpoint bytes | 3,867 B | 4,854 B |
| Pending records | 0 | 0 |

The sole teaching request took 7.893 s and evaluated 562 positions. Background qualification took 20.530 ms, including checkpoint flush. The minimum observed free memory was 21.064% on Windows and 83.059% in WSL. A fresh process reopened the growing store with the teacher endpoint set to an unreachable port. It reused the receipt, recovered all ten records, and repeated the transfer checks with zero new teacher calls. [RAM guard](gsm8k-ram.json) · [Restart evidence](gsm8k-restart.json)

## Transfer on frozen prompts

| New request | Inkling only | ANPM with admitted graph | Inkling positions, direct / ANPM |
|---|---:|---:|---:|
| Remaining after a 360-litre tank loses 15% | 8.511 s, 306 litres | 2.417 ms, 306 litres | 576 / 0 |
| Remaining after a shipment of 240 boxes loses 5% | 5.362 s, 228 boxes | 0.337 ms, 228 boxes | 424 / 0 |
| Amount requested is unspecified | — | Binding abstained | Decision only |

Each timing is one wall-clock observation around the desktop's ordinary native control call or its full ANPM request. ANPM timing includes normal router initialization when needed, binding, lookup and execution. The study checked graph availability before dispatch and graded the output afterward, both outside the timer. Direct controls used the same unmodified prompt and system policy that the regular client would use on a text-only percentage fallback, seed 42, temperature zero, prompt caching disabled and a maximum of 1,024 output tokens. Both controls completed at EOS with correct numbers and zero cached prompt tokens. The 1,000 direct positions on these two specified requests fell to zero with the graph. The ambiguous guard measured the bind decision only. These different subjects and units test numerical reuse within the existing grammar. Neither timing estimates broad-corpus latency or exact floating-point work saved. [Direct control inputs, answers and engine timings](gsm8k-controls.json) · [ANPM wall times and node traces](gsm8k-lesson.json) · [Control memory supervision](gsm8k-controls-ram.json)

## Reproduce in WSL

Start the documented ANPM native llama.cpp service. These commands fetch a bounded prefix from the original commit. An optional local JSONL prefix can be supplied with `--source FILE`. The script rejects a mismatching digest. Use a new output path for each acquisition or control report. Re-running against the owner's existing store resumes the durable receipt.

```bash
bash scripts/dev.sh run python scripts/audit-public-percentage.py --report /tmp/anpm-gsm-audit.json
bash scripts/dev.sh run python scripts/study-public-percentage.py --endpoint http://127.0.0.1:18769 --report /tmp/anpm-gsm-resume.json
bash scripts/dev.sh run python scripts/study-public-percentage.py --endpoint http://127.0.0.1:18769 --controls-only --report /tmp/anpm-gsm-controls.json
```
