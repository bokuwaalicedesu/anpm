# What carries over from sequential Phase 3 examples?

We continued training after the container-reference experiment on the same personal ANPM. This study covers ordinals 57–80. The preceding [49–56 study](../2026-12-13-phase3-after-scope/protocol.md) also revisited an earlier vector problem. Each arm keeps the original training receipt, the decision about whether a procedure can be safely served, and a separate test with Inkling offline.

## Prompts 57–64 before verifier recovery

Eight public prompts covered limits of functions, rewriting, summarizing, passage-grounded questions, algebra, benign Python formatting, marketing, and social effects of misinformation. Inkling completed all eight original requests in 86.58 seconds of summed foreground time. The summed waits from an answer to its primary review were 56.36 seconds. All eight reviews initially withheld: seven had no independently qualified operation and one review judged the request unclear. The eight follow-up proposals did not produce an executable pathway. The eight changed prompts all deferred with the teacher unreachable. [Original requests, answers and review receipts](batch/results.json) · [Timing/RAM summary](batch-summary.json) · [Offline probes before recovery](offline-after.json)

Prompt 61 supplies a verifiable failure. Inkling factored `45x + 30` as `15(3x + 2)`, but the ordinary worker initially lacked a qualification procedure for factoring a linear expression. We kept that primary receipt so a revised worker could learn from the actual earlier answer. The proposed pathway can be checked independently by expanding the result back into the input and checking that the extracted scalar leaves coprime inner coefficients. [Original source and decision](batch/row-61.json) · [Independent factorization panel](factor/confirmation.json)

## Reproduction

From the WSL checkout, use the project's native teacher environment and a fresh output folder for replication. The batch filename selects the frozen train split. Running acquisition updates the configured ANPM. The offline command opens a disposable copy of the given store and creates a new result file.

```bash
D=docs/experiments/2026-12-13-phase3-next-eight
export ANPM_TEACHER_ADAPTER=native ANPM_NATIVE_URL=http://127.0.0.1:18769
bash scripts/dev.sh run python scripts/with-training-ram.py --report /tmp/replication-ram.json -- python scripts/run-phase3-batch.py "$D/training.json" /tmp/replication-batch
PARENT_NET="$(readlink /proc/self/ns/net)" bash scripts/dev.sh run unshare -Urn -- python scripts/probe-phase3-batch.py "$D/fresh.json" "$HOME/.local/state/anpm/pathways" /tmp/replication-offline.json
```

[Protocol](protocol.md) · [Frozen public inputs and test data](freeze.sha256)

## What can be checked about the writing prompts?

We audited the native answers to ordinals 49, 56, 63 and 70 against their stated surface requirements. All four passed the measured keyword, sentence, bullet, or postscript constraints. For example, prompt 56 required the word “because” at least twice and a P.S.; the visible answer contained both. Prompt 70 returned exactly three Markdown bullets and a final P.S. These checks establish compliance with the tested output form. They do not validate the meaning of a new summary or establish that ANPM has an executable method for composing one. The archived states continue to classify these four reviews as withheld. [Checks and counts](format-audit.json) · [Audit code](format_audit.py)

## Prompts 65–72 before verifier recovery

All eight original inputs in this interval went through Inkling. The total foreground time was 142.52 s, with 78.09 s of summed post-answer waits for their primary reviewers. All eight fresh prompts still deferred offline. The original daily-page problem is an important counterexample for teaching from a seemingly confident answer. Inkling assumed 31 days and concluded 30 pages per day, after first printing 100. The source tells us that the collection grew by 930 pages. It does not establish that 31 equal daily additions produced that increase. Fifteen additions of 62 and thirty additions of 31 both total 930. The supplied execution clock does not establish that the story begins on March 1. [Original answer](continued/batch/row-68.json) · [Clock interpretations and independent tests](continued/ambiguity/README.md) · [Batch decisions](continued/batch-summary.json) · [Fresh probes](continued/offline-after.json)

The revised teaching loop checked the same assumptions with changed inputs. Inkling verified that 30 daily additions would mean 31 pages per day, 31 additions would mean 30 pages per day, and 15 additions would mean 62 pages per day. Asked to reconsider its original conclusion, Inkling still marked it unconditionally supported. ANPM withheld the proposed clarification pathway. The eight changed prompts in this batch continued to defer offline. This distinguishes an independently demonstrated ambiguity from a successfully learned clarification. [Teacher judgment and counterfactual receipts](continued/ambiguity/review.json) · [Post-review offline routes](continued/offline-after-repair.json)

## Factoring after automatic re-review of the original answer

Inkling's initial symbolic instruction chose a greatest common divisor but multiplied instead of dividing the two inner coefficients. The worker then evaluated sixteen candidate programs against the source and two changed, signed polynomials; one survived. A third teacher example confirmed it after selection. Scope-aware validation distinguished an equality about the requested linear polynomial from a conditional remark about a quadratic. Comparing coefficients in a common order also recognized that `7(3−2j)` is a valid factorization of `−14j+21`. All unsuccessful attempts remain archived. The packed graph uses 17 bytes. This is induction within a finite verifier and candidate vocabulary. [Original qualification through final admission](../2026-12-13-phase3-after-scope/factor/README.md)

On the broad changed-wording panel for 57–64 the after-repair score rose from 0/8 to 1/8. With Inkling disconnected ANPM returned `12(3y + 2)` for `36y + 24`. On a separate independently frozen panel, two of four supported factor prompts ran locally with correct answers; the other two and all four boundary controls deferred. The development panel scored 5/5 supported and 6/6 boundaries. The separate vector confirmation is documented in the [49–56 study](../2026-12-13-phase3-after-scope/confirmation/README.md). [Broad post-repair results](offline-after-repair.json) · [Independent factor grades](factor/grades.json) · [Numerical worked answers](factor/offline-after.json)

## Prospective check on ordinals 73–80

After the factorization pathway qualified, the next eight unused prompts ran through the growing ANPM. All eight original answers reached their natural stop in Inkling. Foreground calls took 95.91 s in total. The separate waits for primary review summed to 60.95 s. Eight primary reviews withheld and eight follow-ups saved proposals. With the network disconnected all eight fresh variants deferred. The minimum available memory was 80.39% in WSL and 44.51% on the Windows host. [Frozen probes and expected behavior](prospective/fresh.json) · [Foreground and background receipts](prospective/batch/results.json) · [Time and RAM measurements](prospective/batch-summary.json) · [Offline responses](prospective/offline-after.json)

Ordinal 75 separates recognizing a topic from learning a procedure. Inkling explicitly multiplied seven choices across four positions to get 2,401. Its background review nominated basic math. At this point ANPM had no verified relationship linking the number of available choices, the number of ordered slots and permission to repeat. On the fresh five-color, three-slot problem it deferred. This triggered a separate qualification experiment. The other seven questions included summarization, passage-grounded writing and a Python utility. A successful teacher completion alone does not establish how a stored pathway would answer a different passage or implement a changed specification. [Source answer and review](prospective/batch/row-75.json)

All four eight-prompt windows scored 0/8 on their changed prompts immediately after ordinary acquisition and before their own focused repairs. We also reopened the same 51-pathway memory once and ran all 32 frozen variants together after factoring recovery. One was answered locally, with the correct factorization of `36y + 24`. The remaining 31 deferred. [Joint disconnected run](offline-49-80-pre-counting.json) · [Thirty-two original-route totals and current joint results](final-summary.json)

## Counting repair and the joint 32-prompt result

The worker reused ordinal 75’s completed Inkling answer. Six candidate calculations competed on the original and changed inputs. Independent enumeration of small, fully occupied ordered sets checked the teacher’s answers. A reserved case was solved after choosing the program. The admitted graph uses three nodes, two operand edges and seven packed bytes. Its complete checkpoint uses 1,187 bytes. The native C++ index and each of five candidate consolidation images returned equivalent graph records for all 52 checkpoints. No sleep promotion was needed. [Teacher evidence, bounded domain and available rules](prospective/counting/README.md) · [Packed readback](prospective/counting/packed-final.json)

The four changed development prompts ran on ANPM and all eight development controls deferred. Review on two additional prompts found that “must hold four symbols” could be mistaken for selecting one of four, and that the required occupant could have a different type from the palette. The corrected binder deferred both. On the separately sealed panel **zero of six eligible prompts** ran locally. All eight scope controls deferred. Supplying the six correct operand pairs directly to the very same admitted graph produced all six correct numerical answers. This establishes a failure in grounding the language before graph execution. [Two false acceptances before correction](prospective/counting/guard-audit-before.json) · [Corrected decisions](prospective/counting/guard-audit-after.json) · [Isolated confirmation and timings](prospective/counting-confirmation/README.md)

Finally we reopened one 52-pathway snapshot and submitted all 32 frozen changed prompts from 49–80 in their original order. The factorization at 61 was the sole correct local answer. The other 31 deferred. No teacher connection was attempted. The fresh counting variant at 75 was among the deferrals. The earlier vector lesson at ordinal 47 and the developer-written counting cases are separate from this denominator. Eight was the acquisition reporting interval. This study did not establish an optimal batch size. [All 32 final route traces](offline-49-80-post-counting.json) · [Counting cohort after repair](prospective/offline-after-repair.json) · [Summary of all runs](final-summary.json)

### Reproducing the joint check

All 32 cases are the unchanged concatenation of the four original eight-case freezes. The aggregator checks the case identity and source order across the windows. Point `snapshot` at the exact retained checkpoint to reproduce that version of memory. Use a new output filename for each offline invocation.

```bash
D=docs/experiments/2026-12-13-phase3-next-eight
snapshot="$HOME/.cache/anpm/study/2026-12-13-container-teaching/final-phase3"
PARENT_NET="$(readlink /proc/self/ns/net)" bash scripts/dev.sh run unshare -Urn -- python scripts/probe-phase3-batch.py "$D/fresh-49-80.json" "$snapshot" /tmp/phase3-fresh-49-80.json
bash scripts/dev.sh run python "$D/summarize_windows.py"
```

The desktop opens the scope comparison with `bash scripts/dev.sh run python scripts/path_desktop.py --study scope-teaching`. Architecture 29 includes the scope panels and Phase 3 teaching comparisons with route details and per-request timings. [Desktop comparison](../2026-12-13-scope-teaching/evaluation/native/connected-pair.png) · [Release, sanitizer and Python regressions](regression.md)

## Can the teacher supply the missing language?

Using the original counting problem as the source, Inkling wrote three new questions about signals, tunes and bracelets, then solved them in separate requests. ANPM deferred on all three with Inkling disconnected. The first two had consistent answers of 36 and 243. For the bracelet, Inkling explicitly stated both 1,024 and 625. The expected ordered-position calculation is 625; an unguarded terminal-answer check accepted it. The revised verifier catches the contradictory result even when a line break and explanation separate the two claims. Offline regrading preserved the original 2,401 and the changed 9, 16 and 64 used for admission. The language pilot generated no new serving permission. It demonstrates why teaching needs evidence for which input is which and which conditions are in force, even when a final number happens to match. [Pilot design and full prompts](prospective/wording-pilot/README.md) · [Archived before/after verifier check](prospective/wording-pilot/verifier-regrade.json)
