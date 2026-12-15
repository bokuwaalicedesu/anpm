# Transfer of ordered-counting conditions

The existing power graph already calculated choices raised to the number of filled positions. The failure was deciding when those were the correct operands and whether the power answered the entire question.

## What changed in serving

The first candidate required two readings of the numerical roles, then looked for a source-grounded statement supporting each of four conditions. The slots must be distinguishable, every slot must be filled, all choices must be available at each slot, and the caller must want a count of complete outcomes. A lexical classifier can still suggest a case to the teacher. A suggestion alone does not supply any of these conditions.

The second candidate compiled short Inkling judgments into reusable relations. For example, the action and the thing being acted upon are linked. A separately validated quantity modifier permits multiple occurrences, and a referential test distinguishes using the same object again from using a different one. These proofs are combined only when the prompt also specifies a valid output goal. Existing outright vetoes, pinned numerals and declined source statements apply before either reader can execute. The numerical graph itself stayed the same throughout.

Both releases were admitted to the growing personal store. The ordinary scope teaching worker can acquire the same evidence from the configured teacher, compare generations under source-group validation, and checkpoint admitted results. Native receipts are cached per teacher. This work runs in the background. A served request reads the admitted generation without calling an external classifier or teacher.

## Results and limitations

| Test | Result | Interpretation |
| --- | --- | --- |
| First predicate generation | 1 correct grouped holdout, 0 group-validation errors, 12,091 compressed bytes | Five disjoint folds over the source questions and their variants |
| First combined candidate on new primary | 0/12 eligible, 12/12 matched controls deferred | 9 eligible lacked agreement on numerical roles and 3 lacked a second role witness |
| Supplying the correct numerical spans to that candidate | 0/12 eligible | The remaining gates rejected 5 unknown modifiers, 4 unlicensed modifiers and 3 complete statements |
| Second predicate generation | 5 correct grouped holdouts, 0 group-validation errors, 30,216 compressed bytes | 57 source groups. Frequency of correct local answers over *all* held-out sources was small |
| Source-excluded replay through the normal harness | 125, zero teacher calls, median 5.388 ms over 15 warmed requests | The game had five buttons and three positions. On a clone of the H-era store, all J and V source records were excluded from fitting the operand and scope model |
| Combined route on the next independent final | 0/12 eligible, 12/12 protective cases deferred | The J04 finding is narrow. Its wording was visible during development |
| Separate engineered recombinations on that generation | 2/8 eligible, 16/16 protective cases deferred | More than one case can be served without establishing open-ended generalization |

The J04 replay combined the input action, the selected button, permission to repeat, the number of positions, and the request for all possible sequences. The normal harness evaluated the original power graph. An altered action, an alternative goal, a different referent or uncertainty about permission should not authorize the same operation. Six new mutation controls and sixty prior mutations were release vetoes. These are visible development controls. They are separate from fresh questions and do not enter the positive training pool. The first request in the replay took 31.396 ms. The study used one prompt-level repetition sequence, so it does not estimate a general application latency distribution.

The second reader's deep Python object size was approximately 1,164,905 bytes. Its shared grammatical noun and action tables occupied approximately 4,096,626 bytes. The 30,216 bytes above measure the zlib-compressed program image. The Python numbers measure a recursive object graph with sys.getsizeof and exclude allocator fragmentation, transient work and interpreter cost. On a separate warm sample of 80 direct reader calls the median was 5.58 ms and the 95th percentile was 9.28 ms. Both are local CPU measurements and depend on concurrent work.

## Semantic encoder diagnostic

An isolated CPU-only ONNX experiment used the quantized DeBERTa-v3-xsmall natural-language-inference model. Inkling supplied all ANPM teaching evidence. The external classifier was evaluated as a possible way to align unfamiliar language. Generic hypotheses about an entire prompt missed clear relations such as permission to use a color again. Sentence-local comparisons sometimes found them but often missed comparable expressions in another context. They also matched the same positive clauses in a valid question and in a question with an extra disqualifying condition. The encoder did not enter serving. The 91-prompt diagnostic took 13.27 seconds in total with a process peak of 422,688 KiB. The largest downloaded artifact was the 87.2 MB quantized ONNX model.

[Classifier and revision](https://huggingface.co/Xenova/nli-deberta-v3-xsmall/tree/2a4f614a701367a02d51389039afc998faeda637) · [Setup and file hashes](nli/setup.log) · [Diagnostic scores](nli/pilot.json)

## What the constructor test added

In elementary formal-language questions, a finite string consists of an ordered series of alphabet symbols. A length specification can therefore supply two pieces of evidence together, order and occupancy. If the request specifies the entire collection over a finite alphabet, its members include strings with repeated symbols. A separate acceptance condition or a prohibition on repeated symbols changes the set. [Duke CS 230 formal-language notes](https://sites.duke.edu/compsci230sp2024/files/2024/06/Formal-Languages.pdf)

Inkling proposed twelve candidate names. The first numerical verifier asked it to list a complete two-symbol language, check membership in a new three-symbol language, count a larger collection, then change the repetition rule and add an unspecified condition. Six names passed. Three of them, *letter*, *bit* and *byte*, exposed an important false positive. The phrase “of length three over an alphabet” induced Inkling to answer about a collection even when the noun itself denoted an atomic or fixed-width unit.

A separate verification removed the length-bearing phrase and probed whether the noun can denote individual ordered objects of different sizes in formal-language usage. The teacher also had to distinguish the two orders of the same three entries. Together with the original numerical checks, three head nouns passed: **word, string, sequence**. A tuple was withheld after inconsistent teacher judgments; the result is a limitation of this acquisition. Each stored type carries teacher and verifier receipt IDs. An acquired type still needs a bound length, a bound alphabet, a whole-collection goal, and checks for extra conditions. Type acquisition by itself does not authorize any end-to-end answer.

[Raw constructors and counterexamples](constructor-proof.json) · [Formal sense qualification](formal-types.json) · [Memory and native-call accounting](reader-metrics.json)

## Reproduction

Run commands from the WSL checkout. The publication command intentionally changes the personal store only with its explicit flag.

```sh
D=docs/experiments/2026-12-13-count-meaning/transfer
PYTHONPATH=scripts bash scripts/dev.sh run python "$D/freeze_relations.py"
PYTHONPATH=scripts bash scripts/dev.sh run python "$D/redo_without_j.py"
PYTHONPATH=scripts bash scripts/dev.sh run python "$D/audit.py"
PYTHONPATH=scripts:tests bash scripts/dev.sh run python -m unittest test_count_predicates test_count_scope test_count_meaning_curriculum test_count_equivalence
```

The source-excluded script reads the archived H-era checkpoint from the WSL study cache and constructs a temporary research copy. Native inference raises on any attempted teacher call during replay. The twelve-question independent final was evaluated separately in a network-isolated process. The source-excluded run does not share the status of an untouched test. Candidate training and qualification changed as new sources arrived, so the saved protocol, raw outputs and checkpoint hashes identify the reported runs.

[Initial promotion](promotion.json) · [Second promotion](relation-promotion.json) · [Source-excluded native trace](source-excluded-native.json) · [Action and intent counterexamples](counteractions.json)

### Fixed-length credential and alphabet evidence

A count of complete PINs, codes or passwords requires a length, an alphabet and a rule for repeated symbols. If zero is available, policies can disagree about the first position. The serving reader requires evidence that an initial zero is valid before evaluating that power. It defers when any part of the request remains unexplained. It can derive an alphabet's size from a literal set, a verified inclusive interval, or Inkling's enumerated list of decimal or binary digits.

The released reader combines a designed finite grammar with Inkling-qualified vocabulary, class membership and signed policy distinctions. No general credential meaning follows from recognizing a noun. In the first training method Inkling returned three possible codes for one two-position example whose alphabet was 0, 2, 7 with free repetition and initial zeros. The correct total is nine. This method produced no qualified noun. Checking membership of specific credentials under paired restrictions qualified *code* and *password*. For *PIN*, Inkling initially marked 207 valid in a two-digit field. Requiring Inkling to align the supplied and required character counts separately on four fresh cases resolved that contradiction. The signed ambiguity probe still had to be correct. Across these methods Inkling processed 10,475 prompt positions and 694 decode positions in 57 completed calls. The lifelong teaching worker stores the signed results and admits the reader only with a qualified counting graph and clean release checks.

The developer panel was frozen before implementing the reader. Its eight eligible requests used changing sets, widths and syntax. The normal harness returned 27, 1,296, 100, 32, 1,296, 64, 16 and 125 with the teacher disconnected. All 14 boundary questions deferred. Each prompt ran five times. Pooled median wall time was 0.846 ms for the 40 local answers and 2.304 ms for the 70 attempts to reach the disconnected fallback. These measurements exclude actual online fallback inference. Qualification comprised 267 checks. The compressed reader payload was 1,682 bytes, excluding common serving code and indexes. The developer panel is separate from the independently authored broad counting examinations.

[Developer panel](code-exercises.json) · [Initial numeral probes](code-types.json) · [Teacher membership receipts](credential-membership.json) · [Release qualification](credential-qualification.json) · [Offline routes and timings](credential-offline.json)

```sh
D=docs/experiments/2026-12-13-count-meaning/transfer
PYTHONPATH=scripts bash scripts/dev.sh run python "$D/check_codes.py"
PYTHONPATH=scripts bash scripts/dev.sh run python "$D/offline_codes.py"
PYTHONPATH=scripts:tests bash scripts/dev.sh run python -m unittest test_count_credentials
```
