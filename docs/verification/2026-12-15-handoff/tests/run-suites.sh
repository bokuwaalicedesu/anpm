#!/usr/bin/env bash
set -u
cd "$(dirname "$0")/../../../.."
D=$PWD/docs/verification/2026-12-15-handoff/tests
export CMAKE_BUILD_PARALLEL_LEVEL=2
case "$1" in
  check|sanitize) bash scripts/dev.sh "$1" >"$D/$1.log" 2>&1
    result=$?
    echo "$result" >"$D/$1.status"
    exit "$result";;
  python) bash scripts/dev.sh run env PYTHONPATH="$PWD/scripts:$PWD/tests" python "$D/sweep.py" "$D/python.log"
    result=$?
    echo "$result" >"$D/python.status"
    exit "$result";;
esac
