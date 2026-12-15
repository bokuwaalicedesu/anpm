# Can the same question pick the right person when the wording changes?

ANPM learned to select and copy the name of one participant from a single event. We tested who *won* or *lost* and who *received* or *handed over* a file. A correct price, date or other fact played no part. The first version answered **32 of 56** changes to those descriptions and refused **all 644** controls. That result is bounded by two-person English constructions and an explicit question about a role.

## The first measurements

These are development tests with related and sometimes overlapping constructions. They measure different things and should be reported separately. All answers use the full chat path with the teacher disconnected. The raw reader and chat agreed.

| Operation | Previous chat | First trained version |
|---|---:|---:|
| Change both people's names and reverse their positions | 0/4 | 4/4 |
| Ask about the opposite role with the changed names | 0/4 | 4/4 |
| Also change the description of the event | 0/48 | 24/48 |
| Withhold a single name when the scope, identities or requested output change | 644/644 | 644/644 |

Four of the 56 questions ask who received a file that was *sent*. Sending establishes an intended recipient. It cannot by itself confirm receipt. ANPM withheld all four answers. Under the stricter assumption the result is **32/52**. Every one of the 24 missed questions used an instruction that the learner answered elsewhere, but the corresponding description of the event never produced a supported interpretation in these tests.

We also paired the initial teacher-proposed questions and statements after changing the two names. ANPM returned the proper name, span and argument position on 326/598 questions, protected 376/376 scope controls and deferred the other 272 questions. No missed combination comprised two forms that were each answered elsewhere in the same study.

### Were all admitted combinations executable?

To check this, we then formed all pairs from the narrower candidate banks screened by the teaching loop. With both orders of two fresh names, the first reader returned all 952 combinations of 34 admitted file questions and 14 events. It returned all 126 combinations of nine contest questions and seven events. The original candidate sets were larger. The totals were 1,078/1,224 across the unambiguous pilot candidates and zero incorrect answers. We excluded 136 borderline wordings such as “Who defeated?” from the positive denominator. All of these deferred. This supports compositional selection across the *admitted* expressions. Its denominator contains related variations of the same two lessons.

[Protocol and assumptions](protocol.md) · [Before](before-strict.json) · [First trained scores and attribution of misses](first-report.json) · [Question and event combinations](composition-first/summary.json) · [Initial teacher discrepancies](pilot-label-audit.json)

## New questions and events built from smaller parts

In a separate diagnostic, we changed the question prefix, the verb in the event, both, or neither. For example, ANPM read “Which person was the sender of the file?” together with “Leona handed Rafi the file.” It associated the question with “Who was the sender of the file?” and the event with “[first name] gave [second name] the file.” It then selected the first person and copied **Leona**. The corresponding receiver question returned **Rafi**. The passive event “The file was given to Leona by Rafi” reversed the roles.

The two new descriptions of the event and two new questions were absent from the first candidate bank, the signed complete forms, and the 101 journaled prompts and visible Inkling answers of the two original lessons. The checks treated a position occupied by a name as a slot. A first search allowed any word in a slot and incorrectly matched “handed over the file.” The corrected search uses capitalized names as in the reader. These checks concern this teaching record only.

| Substitutions allowed | No change | New question | New event | Both new |
|---|---:|---:|---:|---:|
| None | 8/8 | 0/8 | 0/8 | 0/8 |
| Question prefix alone | 8/8 | 8/8 | 0/8 | 0/8 |
| Event verb alone | 8/8 | 0/8 | 8/8 | 0/8 |
| Both | 8/8 | 8/8 | 8/8 | 8/8 |

The first version passed all 64 neighboring scope checks. It **wrongly accepted all eight additional grammatical controls** when both mechanisms were active. It could use “given” as a finite verb and “gave” as a passive participle. A single witnessed substitution in one grammatical voice did not establish that it applied in the other voice. We preserved that failure.

The interpreter now requires the incoming word and its immediate predecessor to occur together in an admitted event. For example, *was given* occurs in an approved description. The same description cannot authorize *was gave*. Repeating the test with the exact same saved model and this change to the reader retained 32/32 answers and refused all 72 controls. No further teaching was needed for this correction. [Check using the same store](grammar-fix/summary.json)

This diagnostic was designed from the learned building blocks after inspecting the first version. Its corpus and expected outcomes were frozen before any test. It is a controlled test of what the two mechanisms contribute, separate from an independent language exam. The ablations changed only the in-memory list of available transformations for that run. The checkpoints and accumulated learning stayed unchanged.

[32 paired examples and 72 controls](substitutions.json) · [Four-arm results and violations](ablate-first/summary.json) · [Full traces](ablate-first/traces.jsonl.gz) · [Search of the original teaching record](copy-check.json)

## Running the supplemental checks

Choose new run labels. These commands use disposable copies of the checkpoint directory in a network namespace with only loopback and the teacher disabled.

```sh
cd /home/david/projects/anpm
export PYTHONPATH=scripts
D=docs/experiments/2026-12-14-text-relations/stress
STORE=$HOME/.local/state/anpm/pathways
bash scripts/dev.sh run python "$D/audit_pilots.py"
bash scripts/dev.sh run python "$D/compose.py" --store "$STORE" --tag composition-retest
bash scripts/dev.sh run python "$D/substitute_panel.py"
bash scripts/dev.sh run python "$D/ablate.py" --store "$STORE" --tag ablate-retest
```

## Second candidate and scope

After further teaching on the same concepts, both interfaces agreed on every mutation and scope decision. The grammar correction remained in force.

| Test | First version | Second version | Second version correct refusals |
|---|---:|---:|---:|
| Changed names, roles or events | 32/56 | 36/56 | 644/644 |
| Same test excluding unconfirmed receipt | 32/52 | 36/52 | All four disputed cases withheld |
| Combinations of initial teacher proposals | 326/598 | 328/598 | 376/376 |
| Sport and competition scope | 2/12 | 4/12 | 12/12 |
| Controlled substitutions with both mechanisms | 32/32 | 32/32 | 72/72 |

The four additional mutation answers followed “won against,” with both name orders and both requested roles. No previously correct case was lost. “Who won the game?” now works with “lost to.” The same question still missed six combinations with “defeated,” “was defeated by,” or “lost the match to.” The reader knew those descriptions in other settings. It retained a narrower set of supported statements for this particular question. The 1,078 answers and 136 questionable forms in the first-pilot Cartesian product remained unchanged. The four-arm substitution test retained the same intervention effects and zero grammatical errors.

The new sport-specific panel pairs each question with a request about a different or more specific event. The questions were frozen before testing the second candidate. The new successes identify a race victor and a tennis-match winner where the event matches the question. It still missed several fronted descriptions, more specific events and less familiar word orders. For the tournament example the human interpretation assumes the tournament final determines the winner. The panel tests controlled event specificity in short sentences. It is separate from the first language-transfer exam.

[Second candidate scores](second-report.json) · [All original pilot combinations](composition-second/summary.json) · [Substitution ablation](ablate-second/summary.json) · [Sport inputs](sport-panel.json) · [Sport first](sport-first/summary.json) · [Sport second](sport-second/summary.json)

## Timing four changed-name requests

The two direct cases were selected at the outset. We added one that uses both substitutions and one that checks the tennis context. None of their four names appeared in any rendered prompt or visible answer of the 190 distinct teacher calls in the second candidate’s actor-projection ledger. The four full forms used in the substitution diagnostic also remained absent. This check makes no claim about other teacher conversations or the model's original training data.

| Prompt | Person selected | Inkling only | ANPM only | Inkling positions, bypass / local |
|---|---|---:|---:|---:|
| Recipient of a file handed over | Tomas | 2.208 s | 0.406 ms | 198 / 0 |
| Winner identified from “lost to” | Anika | 1.702 s | 0.359 ms | 163 / 0 |
| Receiver with both wordings changed | Clara | 2.669 s | 0.414 ms | 228 / 0 |
| Winner of the tennis match | Lloyd | 1.798 s | 0.413 ms | 174 / 0 |

The same selector appeared in the four local traces. ANPM copied the requested name from the source span. The teacher supplied that name with a period on one question and a short sentence on the others. Both routes returned the correct person. Each bypass time is a single warmed observation. No native prompt positions were reused in any of the eight teacher calls. The local time is the median of five requests on a disposable copy of the second nomination, with a new conversation and no teacher or network. For each prompt one additional warm-up call per route is archived and excluded. The first local request of the study took 39.744 ms.

These timers exclude checkpoint loading, teaching and desktop redraw. We measured application wall time, including the native control call for Inkling and receipt inspection for the local route. They are observations for small answers with different output lengths. They do not provide general inference speed ratios or measured FLOPs.

[Comparison and answers](matched.json) · [Bypass setup](native-second/protocol.json) · [Disconnected setup](offline-second/protocol.json) · [Name and phrase audit](visibility-second.json)

To repeat the comparison on the same store using new run labels, run the following from the repository environment defined above. The bypass line requires the local Inkling connector.

```sh
bash scripts/dev.sh run python "$D/run.py" --store "$STORE" --sport --tag sport-retest
bash scripts/dev.sh run python "$D/timing.py" --tag native-retest --bypass
bash scripts/dev.sh run python "$D/timing.py" --tag offline-retest --store "$STORE"
bash scripts/dev.sh run python "$D/timing.py" --tag matched-retest --combine offline-retest native-retest
```

## Final candidate and two disputed event descriptions

The final rebuild repeated questionable teacher readings one at a time with changed names. A candidate based on archived modules first reproduced the old decisions without the intended correction. Its evaluation folders have the suffix *third*. The corrected build, *nominate-fourth*, has the *final* results below. The second and final versions were tested on their own snapshots. The measurements from the second candidate remain separate.

| Test | Second | Final | Final controls protected |
|---|---:|---:|---:|
| Mutation panel | 36/56 | 44/56 | 644/644 |
| Mutation panel excluding unconfirmed recipients | 36/52 | 44/52 | All four disputed cases withheld |
| Initial teacher-draft combinations | 328/598 | 364/598 | 376/376 |
| Initial pilot combinations | 1,078/1,224 | 1,164/1,224 | All 136 borderline cases withheld |
| Broader sport context | 4/12 | 4/12 | 12/12 |
| Both substitutions available | 32/32 | 32/32 | 72/72 |
| Focused diagnostic of the two disputed forms | 0/8 | 8/8 | 32/32 |

The eight extra mutation answers came from *got the file from* and *was beaten by*. The 12 remaining misses come from two forms that say a file was sent and a third that says someone won the game against another person. Four questions ask for a recipient whose receipt cannot be confirmed. Every previous success across these panels was preserved. These results do not expand the domain to every conversation about files or sport.

We measured both disputed forms after identifying the original problem. Each question asks for one role, then its counterpart, with the names in both orders. We changed the object or event, omitted required evidence, made the statement uncertain or reversed its direction in a conflicting second report. The previous memory refused all eight answerable examples under the same serving code. The final memory correctly answered all eight. Both refused all 32 adverse examples. This diagnostic uses familiar wording around the disputed action. We did not train on any of these examples.

[Final mutation and draft scores](final-report.json) · [Combinations of pilot forms](composition-final/summary.json) · [Final ablation](ablate-final/summary.json) · [Sport results](sport-final/summary.json) · [Focused questions](isolated-panel.json) · [Before](dispute-second/summary.json) · [After](dispute-fourth/summary.json)

### Timing the two recovered forms

These two prompts deliberately exercise the disputed event descriptions with new names. One requires a matching sport and a passive description of losing. The other asks for the originator of a transfer described by its recipient. Both role judgments passed, with exact source intervals. Neither name appears in the rendered prompts or visible answers of this candidate's 210 journaled actor-relationship calls. The local traces identify the isolated review and the same selection graph as the preceding timing study.

| Question and evidence | Name | Inkling only | ANPM only | Inkling positions, bypass / local |
|---|---|---:|---:|---:|
| Who lost the tennis match? Vera was beaten by Imani in the tennis match. | Vera | 1.787 s | 0.403 ms | 178 / 0 |
| Who sent the file? Vera got the file from Imani. | Imani | 2.417 s | 0.348 ms | 209 / 0 |

We used the same timing protocol as above. Both measured bypasses and both excluded calls reported no cached prompt positions. The first excluded local call took 38.002 ms. Inkling answered in one short sentence and ANPM returned just the name. Each bypass time is one measurement. The five warmed local calls exclude teaching, checkpoint loading and the desktop.

[Two additional matched comparisons](matched-isolated.json) · [Final audit of timing names and substitution phrases](visibility-final.json) · [Offline timing setup](offline-final/protocol.json) · [Native timing setup](native-final/protocol.json)

To repeat the targeted diagnostic in the same WSL environment, use `run.py --isolated` with the intended store and a new tag. For the matched measurements substitute `timing_isolated.py` for `timing.py` in the preceding commands. Use fresh tag names to avoid overwriting any original results.
