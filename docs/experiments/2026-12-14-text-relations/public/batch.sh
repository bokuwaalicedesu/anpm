#!/usr/bin/env bash
# Run from the repository checkout with the pinned WSL Python.
set -euo pipefail
D=docs/experiments/2026-12-14-text-relations/public
b=$1
case "$b" in 194-201|202-209) ;; *) exit 2;; esac
export PYTHONPATH="$PWD/scripts"
export ANPM_CHECKPOINT_DIR="$HOME/.local/state/anpm/pathways"
export ANPM_TEACHER_ADAPTER=native ANPM_NATIVE_URL=http://127.0.0.1:18769
export ANPM_ROUTER_TEACHING=on ANPM_ROUTER_MAX_WAIT_S=0 ANPM_ROUTER_BATCH_SIZE=8
export ANPM_ROUTER_RESERVE_PERCENT=10 ANPM_AUTO_SLEEP=off ANPM_SLEEP_GENERATIONS=off
export PARENT_NET="$(readlink /proc/self/ns/net)"
S="$D/$b"
(cd "$S" && sha256sum -c freeze.sha256)
python "$D/preflight.py"
snap () {
    phase=$1
    path=$(python "$D/freeze.py" "$b" "$phase")
    if [[ ! -f "$S/$phase.json" ]]; then
        unshare -Urn -- python scripts/probe-phase3-batch.py "$S/fresh.json" "$path" "$S/$phase.json"
    fi
    if [[ ! -f "$S/controls-$phase.json" ]]; then
        unshare -Urn -- python scripts/probe-phase3-batch.py "$S/controls.json" "$path" "$S/controls-$phase.json"
    fi
    if [[ ! -f "$S/repeat-$phase.json" ]]; then
        unshare -Urn -- python scripts/probe-phase3-batch.py "$S/repeat.json" "$path" "$S/repeat-$phase.json"
    fi
}
if [[ "${2-}" == "activated" ]]; then snap activated; exit 0; fi
snap before
if [[ ! -f "$S/batch/results.json" ]]; then
    mkdir -p "$S/native"
    report="$S/ram.json"
    if [[ -e "$report" ]]; then
        report="$S/ram-resume-$(date -u +%Y%m%dT%H%M%S).json"
    fi
    ANPM_STREAM_METER="$PWD/$S/native" PYTHONPATH="$PWD/docs/experiments/2026-12-14-phase3-resumed/meter:$PYTHONPATH" \
        python scripts/with-training-ram.py --report "$report" -- \
        python scripts/run-phase3-batch.py "$S/training.json" "$S/batch" --review-timeout 420
fi
snap after
printf '%s baseline, learning and post-batch disconnected checks complete.\n' "$b"
