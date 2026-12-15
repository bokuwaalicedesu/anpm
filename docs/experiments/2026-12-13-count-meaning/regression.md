# Reproducing the counting experiment in WSL

Run project commands in the Ubuntu-20.04 checkout with the locked project interpreter supplied by `scripts/dev.sh`. Memorized source language and every native teacher receipt are stored outside the test panel. The initial historical baseline, raw blind failure and successive evaluation arms are separate files. The experiment scripts use the root of this checkout as the working directory.

The twelve earlier misses are attached to the native Inkling service for source teaching. Disconnected grading requires a separate loopback network namespace and blocks inference in the client. The primary panel was frozen before training and scored before its examples entered subsequent coaching. Reserve panel and final-panel receipts identify the serving source version and snapshot.

```bash
D=docs/experiments/2026-12-13-count-meaning
export PYTHONPATH="$PWD/scripts:$PWD/tests"
export PARENT_NET="$(readlink /proc/self/ns/net)"
unshare -Urn bash scripts/dev.sh run python "$D/verification/clarify_class.py"
unshare -Urn bash scripts/dev.sh run python "$D/verification/readback.py" \
    "$D/evaluation/panel.json" "$D/evaluation/after.json"
bash scripts/dev.sh run python -m unittest test_count_equivalence
```

The first candidate returned the same 37 eligible numerical outputs through the resident reader, the packed C++ index, and all five consolidation layouts. This checks numerical execution on served questions. It does not establish a scope decision on a question that deferred. [Native reader comparisons](verification/readback.json) · [Baseline-to-candidate storage measurements](memory-first.json)

The two CTest configurations each passed seven tests. The first expanded Python suite passed 721 tests before the final reader changes. [C++ release](verification/release.log) · [ASan/UBSan](verification/sanitize.log) · [First full Python run](verification/python-initial.log)

A disconnected deferral cannot be claimed as avoided neural work on a correct answer: the caller still needs an answer. The paired offline grades count correct local answers, local clarifications and deferred requests separately. Training positions include rejected proposals. The standalone NLI experiment used a separate CPU-only research environment and played no part in serving these answers.

The three mathematical-language reader records can be reconstructed from their recorded teacher evidence in an isolated namespace. The script removes only those three records from a disposable store, retains the numerical graph, and asserts that the reconstructed programs match the growing store byte for byte.

```bash
export PYTHONPATH="$PWD/scripts:$PWD/tests"
export PARENT_NET="$(readlink /proc/self/ns/net)"
D=docs/experiments/2026-12-13-count-meaning
unshare -Urn bash scripts/dev.sh run python "$D/textbook/rebuild.py"
bash scripts/dev.sh run python -m unittest test_count_set_language
unshare -Urn bash scripts/dev.sh run python "$D/verification/readback.py" \
    "$D/evaluation/last-mixed/panel.json" "$D/evaluation/last-mixed/release.json" \
    "$D/verification/unseen-readback.json"
```

The release freeze retains the source and store fingerprints at each opening. The final public stream is a later experiment with its own raw teacher calls, timed reviews, grading criteria and independent before/after runs. [Counting cost and comparison](README.md) · [Public stream](phase3/README.md)

Final verification on the WSL checkout passed all 742 Python tests in 149 modules and all seven CTest checks in both Release and the sanitizer build. The four new price-equation tests were run separately from the initial 738-test discovery, which started while that module was being added. [Verification record](verification/final.json) · [Release](verification/release-final.log) · [Sanitizers](verification/sanitize-final.log)
