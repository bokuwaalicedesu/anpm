# Store-local language model updates · 15 December 2026

The question was whether a native verifier can teach the small semantic model (LSM) an input role or relation without editing its vocabulary or compromising previously checked examples. This experiment concerns recognition. It cannot establish the truth of a teacher's answer or grant permission to execute a graph.

## What changed

1. A native verifier can pass an array of checked examples through [the C++ API](../../../../include/anpm/lsm_training.hpp). Each row binds a proof digest to a prompt, single-token spans at UTF-8 byte offsets, optional directed span-index relations, and a training or retention split. The verifier is responsible for the substance of that proof. The fitter checks its encoding. There is no command-line intake for untrusted annotations. The worker path rechecks the source job through the native verifier.
2. [The trainer](../../../../src/lsm_online.inc) loads only the selected store's committed evidence and that store's verified worker events. An unmodified, matching base corpus seeds the first generation. When no matching base image is available the fitter can train the base from the frozen training partition. Unseen legal role and relation names extend the output layers while preserving the old class indices. Missing links in established race and purchase examples use the existing alignment convention. An explicit empty edge list means no supervised links.
3. Update the sparse output weights on examples from this store, interleaved with base-corpus rehearsal. Keep the shared bias fixed, favor previously unseen features and rehearse margins the old model already satisfied. Retention examples are scored without gradient updates. Identical rows do not trigger a second fit. Conflicting labels or partitions, overlapping evaluation text, invalid token offsets and missing provenance cannot silently enter a generation.
4. Measure the serialized candidate after reloading it. Require exact, confident recognition of the verified training rows, extra controls and all six prior retention rows. On development data require the existing confident successes to survive, all explicit vetoes to pass and at least half the panel to remain exact and confident. These are selection gates. The separately opened evaluation file is excluded from fitting and selection.
5. A single trainer per store writes a digest-bound CBOR ledger and a versioned binary model. A second lock checks for a newer published generation before atomic replacement. A request can retain its previous generation while a later request opens the new one. Rollback restores an earlier image and prevents the same evidence from immediately republishing the reverted candidate. A later, different training set is eligible for review.

## Measurements and failures

The replay used an isolated copy of an existing verified race-worker record. The original evidence was already recognizable. New-role measurements below are synthetic unit fixtures. Neither run called Inkling or changed the personal store.

| Trial | Observation |
| --- | --- |
| [First update](initial-race.json) | The original aggressive margin fitting lost two development cases, dropping from 10/12 exact to 8/12. The gate withheld it. |
| [New relation stress case](failed-link-guard.log) | A cross-domain coefficient update lost a purchase relation. The development score fell to 9/12 and the gate withheld publication. |
| [Final verified worker run](race-final.json) | One span update and 61 relation updates. Development stayed at 10/12, retention 6/6 and verified evidence 1/1. Publication took 699.18 ms once, with 3,070,750 bytes in the model file. |
| [Previously opened evaluation](race-retention.json) | 13/16 graphs exact. This is a retention check. It supplies no new evidence of language generalization. |
| [Synthetic role extension](novel-roles.log) | Two staged generations retained both original controls, including an all-outside negative. The second added a directed relation while preserving the first example. |
| [Duplicate](repeated-race.json), [rollback](rolled-back.json), [repeat after rollback](repeated-after-rollback.json) | A duplicate ran zero fits. The restored model matched the previous base byte for byte. An automatic attempt to replay the reverted evidence was withheld with zero fits. |

The old evaluation includes more than race questions. “13/16” is graph fidelity across the panel, not a count of successful race answers. These timings are single observations on this workstation. The binary file length excludes the pathway store, the history ledger, serving allocations and temporary fitting memory.

## Repeat in a scratch store

From the checkout with the native targets built, set `B` to the build path and `SOURCE` to an isolated copy of the earlier race-worker study before any v2 updates. The source is local experiment state and is not bundled with this document.

```bash
F=docs/experiments/2026-12-15-semantic/lsm
S=$(mktemp -d)
cp -a "$SOURCE" "$S/copy"
unshare -Urn "$B/anpm-lsm" cycle "$S/copy" "$F"
unshare -Urn "$B/anpm-lsm" cycle "$S/copy" "$F"
unshare -Urn "$B/anpm-lsm" rollback "$S/copy/semantic-model.v2" "$F"
unshare -Urn "$B/anpm-lsm" cycle "$S/copy" "$F"  # expected exit 3, withheld
ctest --test-dir "$B" -R '^lsm\.' --output-on-failure
```

The published fitter has bounded growth. The present limits include 128 role names, 48 relation names, 1,024 ledger examples, and 8 MiB of encoded ledger data. These limits stop unsafe growth and require a future compaction or resampling policy before larger studies. Passing a small retention panel cannot rule out regressions on unsampled inputs.
## Additional gate prompted by the Phase 3 regression

The [first paired deployment](../phase3/pairs.json) exposed a case that all six fixed retention checks missed. A model could label the teacher's numeric arguments correctly but fail to serve its own example when output evidence was insufficient. The C++ training API now accepts an optional, synchronous serving check on a reloaded candidate. An automatic teaching update can run the actual semantic planner against this candidate and an isolated trial graph. If a check returns false, omits a Boolean result, or throws an exception, publication is withheld. A caller that uses the legacy three-argument API runs only the baseline label and retention checks.

The [gate unit run](gate-test.log) covered an explicit veto and a malformed result, verified the old model ID still served, then published the same otherwise eligible candidate with a passing check. The [paired repair](../phase3/checked/pairs.json) returned 9 miles again. The case study reports the independent changed-number run separately. A finite serving panel can show which regressions were prevented, but does not provide a global behavioral guarantee.
