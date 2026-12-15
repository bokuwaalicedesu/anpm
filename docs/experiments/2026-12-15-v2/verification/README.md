# Reproducing the teaching cycle

The [native build guide](../../../../README.md) applies. The working directory is the repository root in Ubuntu-20.04. The research artifacts refer to local, isolated stores. Model weights, the complete corpus and the personal store are not included.

## Offline regression

[14 prompt observations](replay/pending) and [85 teacher probe receipts](replay/proofs) preserve Inkling's answers. The test uses the same native reviewer as the application. It never starts the observer. Each read verifies the proof digest and native teacher binding. The C++ store and trainer write to temporary directories.

```bash
cd /home/david/projects/anpm
export B="$HOME/.cache/anpm/20a8e6a8079f/build-Release"
export W="$HOME/.cache/anpm/v2"
export V=docs/experiments/2026-12-15-v2
export ANPM_TEACHER_ADAPTER=native ANPM_TEST_LESSON_REPLAY=1
export ANPM_TEST_LESSON_BASE="$W/store"
bash scripts/dev.sh run unshare -Urn python tests/test_semantic_learning_loop.py -v
```

Set the base only to the **pre-study** directory with 170 root APM records and 69 ACL link files. The test copies the required files. It does not open the source for writing. Omit that variable where the snapshot is unavailable. Four tests use empty stores and the fifth, covering all 14 jobs, will skip. [Observed result](loop.log). Matching baseline model, corpus, teacher identity and native runtime are required. Each group is staged in original acquisition order by its recorded time, independent of file extraction times. The ordinary enabled queue can be exercised with [observe.cpp](observe.cpp) on another copy with a clean pending directory and the local teacher available. The source sends the foreground requests first to make ordering measurable.

## Comparing trained stores

```bash
vendor="$HOME/.local/share/anpm/src/llama.cpp/vendor"
g++-13 -std=c++20 -Iinclude -Isrc -I"$vendor" "$V/verification/paired.cpp" \
  -L"$B" -Wl,-rpath,"$B" -lanpm_engine -o "$W/paired"
g++-13 -std=c++20 -Iinclude -I"$vendor" "$V/verification/memory.cpp" \
  -L"$B" -Wl,-rpath,"$B" -lanpm_store -lanpm_index -o "$W/memory"
unshare -Urn "$W/paired" "$V/panels/motion.json" "$W/preserve" - default 4
unshare -Urn "$W/memory" "$W/store" "$W/preserve"
```

The [full initial comparison](compare.sh) requires the earlier study path in D. It writes experiment outputs, so use a disposable copy of the evidence directory when rerunning. The two final experiments are sibling stores. The first paired intervention was taught last. The final chronological replay taught it in acquisition order.

| File | Incremental | Chronological | Equal answer and grade |
|---|---|---|---:|
| Source | [Original](../round2/paired/questions.json) | [Replay](preserve/questions.json) | 6/6 |
| Language | [Original](../round2/paired/language.json) | [Replay](preserve/language.json) | 12/12 |
| Motion | [Original](../round2/paired/motion.json) | [Replay](preserve/motion.json) | 10/10 |
| Interventions | [Original](../round2/paired/interventions.json) | [Replay](preserve/interventions.json) | 12/12 |
| Transfer | [Original](../round2/paired/transfer-motion.json) | [Replay](preserve/transfer-motion.json) | 6/6 |
| Transfer controls | [Original](../round2/paired/transfer-controls.json) | [Replay](preserve/transfer-controls.json) | 4/4 |

**Interpreting intermediate files.** The all14 folder contains a paused partial model, its partial panel runs, a real supervised resume and a complete review before the repeated-modifier fix. The replica folder records the unsafe crossing-order answer. Protected shows a veto. Cautious is the unsuccessful reduced-margin variant. Preserve contains the [successful retry](preserve/retry-fit.json), [final status](preserve/status.json) and [native bytes](preserve/memory.json). The local LSM is 3,706,348 bytes versus 3,703,731 on the diagnostic copy. Both have 175 active records and 73 link files. Different order affects the fitted model and its size.

The final C++ serving check replays previously successful source prompts and earlier withheld language gaps. It can reject a change that would have been a legitimate improvement. Admitting the newly supported question directly supplies the evidence to reconsider it. The extra protection is limited to the observed language-gap cases. A production deployment with much longer history should also measure gate cost, bounded replay coverage and background memory usage.
