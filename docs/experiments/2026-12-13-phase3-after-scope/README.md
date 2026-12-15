# Phase 3 training at positions 49–56 and the earlier vector miss

The eight consecutive corpus inputs all used Inkling. The automatic worker retained a domain nomination for each. None of the eight reviews produced an executable graph. All eight independently reworded cases deferred with Inkling disconnected both before and after acquisition. Summed foreground time was 79.631 s. An additional 62.691 s elapsed between answer delivery and completion of the respective primary reviews. This interval includes scheduling. The RAM supervisor observed at least 80.80% available in WSL and 44.06% on the Windows host. [Protocol and case selection](protocol.md) · [Training and primary reviews](batch/results.json) · [RAM samples](batch-ram.json) · [Fresh offline requests before](offline-before.json) and [after](offline-after.json)

The retained labels were six explanation-boundary nominations, one integer-expression nomination and one Python-coding nomination. For example, task 54 asked for the missing size of a group of club members subject to an ordered-pair condition. The integer-expression label supplied neither that constraint nor an executable calculation of the unknown. The rewrite and summary tasks also require an independently gradable transformation of an input passage. A broad domain label cannot establish that a transformation preserved the requested meaning or constraints.

## T47, the Euclidean vector example

Before the fix, Inkling answered 16 for a self dot product with norm 4. ANPM had no admitted operation for that request. One ordinary second encounter returned 16 from Inkling in 3.199 s. The basic-math reviewer then correctly selected the expression `n*n` but withheld the pathway. In a changed-input probe it returned 99 for 3² under a constrained integer-answer grammar. The experiment retained this wrong teacher observation. [Initial second encounter and failed probe](scalar-acquisition/row-47.json)

We changed the teaching loop to allow independently worked answers without a numeric menu. Inkling produced 9. The first result parser still withheld that answer because the proof also stated that the square root of the self product equals the original norm 3. The revised verifier accepts this intermediate only when its symbol and numeric value agree with the original input. A conflicting final product, changed vector or incorrect input norm still fails the checks. [Correct worked answer initially withheld](scalar-worked-v1.json) · [Verifier and boundary tests](../../../tests/test_scalar_relation.py)

The ordinary worker then recovered the original completed teacher answer and verified results 9 and 64 with the adapter on two changed norms. The original foreground request was not repeated for that review. The journal measured 17.886 s between creation of the review and persistence of its outcome. The resulting two-node graph contains an input and a multiplication node, both of whose operands point to the same input. Its encoding uses 6 bytes. The full persisted checkpoint occupies 818 bytes on disk. [Original teacher ID, worked responses, and graph](scalar-recovery.json)

We disconnected the native teacher. The original T47 returned 16 in 21.5 ms on the first request in the new process. All four developer-authored language and changed-number probes succeeded, including 49 for norm 7, 2.25 for norm 1.5, and zero for norm zero. All six changed-metric, symbol, direction, or extra-scope cases deferred. There were zero network contacts. Developers had access to this panel during implementation. A separate researcher sealed four additional numerical questions and four controls. ANPM answered 1/4 numerical questions and deferred the other three. All four controls deferred. [Independent confirmation](confirmation/README.md) [Before](scalar-before.json) · [After](scalar-after.json)

The teacher selected among four supplied scalar expressions plus “unknown.” The request grammar and Euclidean norm identity are implemented constraints. This result demonstrates validated selection and reuse for one mathematical family. It does not demonstrate discovery of an unrestricted dot-product algorithm.

## Reproduction

From the checkout, use the same Inkling observer, corpus and store snapshot as the study. The acquisition command saves resumable receipts and can modify the selected learning store. For a reproduction isolated from the personal store, set `ANPM_CHECKPOINT_DIR` to a disposable copy before acquisition. Run the following commands after exporting the native adapter and observer URL.

```bash
D=docs/experiments/2026-12-13-phase3-after-scope
bash scripts/dev.sh run python scripts/with-training-ram.py --report /tmp/phase3-reproduction-ram.json -- python scripts/run-phase3-batch.py "$D/training-49-56.json" /tmp/phase3-reproduction
PARENT_NET=$(readlink /proc/self/ns/net) bash scripts/dev.sh run unshare -Urn python "$D/scalar_offline.py" --store "$ANPM_CHECKPOINT_DIR" /tmp/phase3-offline.json
```

## T61, learning integer factorization

Inkling correctly factored `45x + 30` but nominated a program that multiplied each inner coefficient by its common divisor. The reviewer tested 16 candidate programs against the teacher's worked answers. Two changed examples supported the program that divides both coefficients, and a third signed example verified it after selection. To use the evidence, the verifier had to associate each equality with its subject polynomial and normalize the order of signed terms. The source evidence and each failed attempt remain available. [Factoring study](factor/README.md)

With Inkling disconnected, ANPM answered the original and five changed examples, and deferred all six scope controls. The six-node graph occupies 17 packed bytes, and its complete checkpoint occupies 1,064 bytes. The C++ index and each of five candidate consolidation images recovered 51 checkpoints and agreed on the numerical results for the vector and factorization pathways. [Offline answers](factor/after.json) · [C++ readback](packed.json)
