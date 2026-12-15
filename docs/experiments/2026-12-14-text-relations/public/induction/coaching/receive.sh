#!/usr/bin/env bash
set -euo pipefail
P=docs/experiments/2026-12-14-text-relations/public/induction/coaching
mode=$1
case "$mode" in D01|D02|D03|D04) ;; *) exit 2;; esac
export ANPM_ROUTER_TEACHING=on ANPM_ROUTER_MAX_WAIT_S=0 ANPM_ROUTER_BATCH_SIZE=8
export ANPM_ROUTER_RESERVE_PERCENT=10 ANPM_AUTO_SLEEP=off ANPM_SLEEP_GENERATIONS=off
export ANPM_TEACHER_ADAPTER=native ANPM_NATIVE_URL=http://127.0.0.1:18769
export ANPM_STREAM_METER="$PWD/$P/$mode/native"
export PYTHONPATH="$PWD/docs/experiments/2026-12-14-phase3-resumed/meter:$PWD/scripts"
mkdir -p "$P/$mode/native"
python scripts/with-training-ram.py --report "$P/$mode/ram-$(date -u +%Y%m%dT%H%M%S).json" -- python "$P/receive.py" "$mode"
