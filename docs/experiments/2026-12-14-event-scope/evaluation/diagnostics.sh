#!/usr/bin/env bash
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
cd "$d/../../../.."
arm=${1:?result label}
[[ "$arm" =~ ^[a-zA-Z0-9_-]+$ ]]
snapshot="$HOME/.cache/anpm/study/2026-12-14-event-scope/offline-$arm"
(cd "$snapshot" && sha256sum --quiet -c "$d/$arm-checkpoints.sha256")
export PARENT_NET=$(readlink /proc/self/ns/net)
for suite in swaps prior36 adverse; do
    unshare -Urn bash scripts/dev.sh run python scripts/probe-phase3-batch.py "$d/$suite/panel.json" "$snapshot" "$d/$suite/$arm.json"
done
bash scripts/dev.sh run python "$d/swaps/grade.py" "$arm"
bash scripts/dev.sh run python "$d/regression.py" score "$arm"
bash scripts/dev.sh run python "$d/adverse/grade.py" "$arm"
