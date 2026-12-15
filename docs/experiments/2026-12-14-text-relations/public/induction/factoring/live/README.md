# Guarded rate composition in ordinary inference

The deployed reader now combines an already learned statement with a separately learned question and rate spelling. One new record covers six statements, four questions and three unit spellings. Two directed links lead to the existing numerical programs. Earlier complete bindings still have priority.

## What proves the connection

In the first two examples, changing one stated premise exchanges the addition program for the absolute-difference program. Their question, subjects and unit agree. The compiler can consider other questions with the same measured denominator and a witnessed relationship to that pair. For each additional binding, it tests **both original statements** with the proposed question and unit spelling. This requires two successful Inkling answers with different numerical outcomes. The record builder cross-checks the additional binding and source evidence against the existing stored program. No study or evaluator files are read by the production modules.

At inference, the statement is matched in full. Its origin, timing, condition, actors and rate order must all remain in place. Only the quantities and spellings that have their own checked interpretation can vary. The question must also be a learned clause with a plural reference. The compiler excludes named actor references, pronouns for single actors and requests for specific conflicting units. Each accepted result identifies three supporting source records in the trace. If a required source or either arithmetic endpoint is absent or inconsistent, or more than one group matches, the reader declines.

The ordinary teaching worker checks eligibility for a composition record after admitting a three-input or unit-binding lesson. A failure to qualify the group preserves the separately accepted lesson. The code supports up to eight compatible groups per generation and 24 bindings per group. Serving reads a compressed, length-checked binary record. It does not consult the teacher or browse the training journal.

## Results

| Panel | Outcome |
|---|---:|
| Four independent crossed examples, before composition | 0/4 |
| Same four through ordinary inference after composition | 4/4 correct |
| Four coached D examples | 4/4 correct |
| Four freely written L examples | 0/4 |
| All 12 independent changed-condition controls | 12/12 deferred |
| Statement × question × unit product | 72/72 correct |
| Additional conditions and direct controls | 393/393 deferred |

The independent crossed panel first passed the earlier standalone pilot. Its second success through ordinary inference checks integration. The 72- and 393-case collections reuse known clauses and families of controls. They do not estimate broad language recognition. We inspected every numeric result and three ordered operand spans. Five product examples were already covered by the whole-input handlers. The other 67 used the composition record, taking a median 3.011 ms per complete local request. The arithmetic program did not change. There were no teacher calls or network attempts in this test.

The narrow question grammar and finite cross-checks do not provide a proof for arbitrary future concepts. The previous pilot also tried replacing a signed condition inside another statement. The deployed version requires the exact complete statement to have been observed. It leaves the original 0/4 freely worded result intact.

## Cost, memory and recovery

Eight additional teaching calls used 1,640 prefill and 136 decode positions, including two calls to verify the new physical unit on the common question. The group occupies **713 compressed bytes**. Personal pathway RAM grew by **1,125 bytes**, from 432,429 to 433,554. The checkpoint set grew from 483,756 to 485,010 bytes. This is one additional record and two separate 96-byte directed links. The previous entries survived byte-for-byte. No analysis software or user interface memory enters the pathway totals.

On a separate cold reconstruction, the ordinary teaching function started with an empty store. It received the existing foreground replies, domain votes and archived teacher calls. Every previously approved calculation was rebuilt, the energy case remained withheld and the four later lessons each added a certificate generation automatically. The final bytecode and packed certificate were identical to the combined personal release. The rebuild made zero new calls. This verifies recovery and incremental automatic publication using saved evidence.

[Released record](activation.json) · [Independent integration test](../../../../evaluation/distance-combine/linked.grades.json) · [Product and control results](checks.json) · [Archived traces](offline.json.gz) · [Cold rebuild](rebuild.json) · [14 unit tests](tests.log)

```sh
D=docs/experiments/2026-12-14-text-relations/public/induction/factoring/live
PYTHONPATH=scripts bash scripts/dev.sh run python "$D/check.py"
export PARENT_NET="$(readlink /proc/self/ns/net)"
PYTHONPATH=scripts ANPM_AUTO_SLEEP=off bash scripts/dev.sh run unshare -Urn -- python "$D/rebuild.py"
PYTHONPATH=scripts:tests bash scripts/dev.sh run python -m unittest test_three_port_induction test_rate_alias test_rate_composition
```
