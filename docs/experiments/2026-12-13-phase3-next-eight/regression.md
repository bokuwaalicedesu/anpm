# Verification on the final serving build

The WSL checkout passed 669 Python unit tests, 7 Release CTests and 7 sanitizer CTests. Python test modules were each run in their own interpreter so process-wide state from an earlier suite could not affect the next one. Both CTest builds used the checkout's pinned Linux environment.

```bash
export PYTHONPATH="$PWD/scripts:$PWD/tests"
for module in tests/test_*.py; do
    bash scripts/dev.sh run python -m unittest discover -s tests -p "${module##*/}" || exit 1
done
bash scripts/dev.sh check
bash scripts/dev.sh sanitize
```

The growing checkpoint also passed a separate disconnected 60-request scope regression after the counting guard repairs. [Scope grades](../2026-12-13-scope-teaching/evaluation/final-smoke-grades.json) · [All 32 fresh Phase 3 requests](offline-49-80-post-counting.json) · [All 52 graph records in the C++ index and candidate layouts](prospective/counting/packed-final.json)

The final run includes the regression from the counting pilot in which a multiline answer contains two contradictory labelled values. [Native receipts and verifier replay](prospective/wording-pilot/verifier-regrade.json)
