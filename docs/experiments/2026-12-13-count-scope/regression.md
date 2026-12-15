# Reproduction and regression

All project work used the Linux checkout in Ubuntu-20.04 WSL2. The training calls used the running native Inkling 2 Mini service on the 12 GB RTX 4070. Each frozen arm created its own conversation and operated on a disposable store in a private network namespace. The candidate model, later scope-policy change and live profile are identified individually. [Toolchain and GPU](verification/environment.txt) · [Frozen main panel](evaluation/freeze.json) · [Independent release results](evaluation/first-release-scores.json) · [Post-gate trace](evaluation/post-gate.json)

The locked Python 3.12.16 suite completed 712 tests across isolated unittest modules. Release and sanitizer builds each passed all seven CTests. During verification the queue upgrade test caught an outdated fixture that enumerated migration markers by hand. The fixture now uses the same archive version inventory as the worker and still verifies reopening a legacy store and deduplicating its pending work. [Python regression](verification/python.log) · [Earlier regression showing the failed fixture](verification/pre-archive-marker.log) · [Release](verification/release.log) · [Sanitizer](verification/sanitizer.log)

From the WSL checkout, reproduce the disconnected 68-case arm against the post-gate snapshot with a new output file. The script verifies the frozen panel digest and requires disconnected loopback as the only interface.

```bash
D=docs/experiments/2026-12-13-count-scope
export PARENT_NET="$(readlink /proc/self/ns/net)"
export PYTHONPATH="$PWD/scripts:$PWD/tests"
unshare -Urn bash scripts/dev.sh run python "$D/evaluation/evaluate.py" \
  "$HOME/.cache/anpm/study/2026-12-13-count-scope/post-gate" /tmp/anpm-count-scope-check.json
bash scripts/dev.sh run python docs/experiments/2026-12-13-choice-role-teaching/verification/run_python.py
```

The two public windows have their own training and evaluation hashes. The final count audit runs the real admitted numerical graph on operands supplied by the evaluator. The desktop study exposes the initial failed candidate as well as the corrected configuration and independently frozen follow-up. [Arithmetic diagnostic](evaluation/transfer-diagnostic.json) · [Native window and study inventory](evaluation/native/live-window.json)
