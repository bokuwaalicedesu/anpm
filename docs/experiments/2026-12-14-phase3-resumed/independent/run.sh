#!/usr/bin/env bash
set -euo pipefail
folder=$(cd "$(dirname "$0")" && pwd)
cd "$folder/../../../.."
group=${1:?integers or interval}
candidate=${2:?immutable candidate directory}
case "$group" in
    integers) panel="$folder/panel.json"; result="$folder/after.json"; options=() ;;
    interval) panel="$folder/../interval/independent.json"; result="$folder/../interval/independent.after.json"; options=(--interval) ;;
    *) exit 2;;
esac
export PARENT_NET
PARENT_NET=$(readlink /proc/self/ns/net)
unshare -Urn bash scripts/dev.sh run python scripts/probe-phase3-batch.py "$panel" "$candidate" "$result"
unshare -Urn bash scripts/dev.sh run python scripts/probe-phase3-batch.py \
    "$folder/$group-targets.json" "$candidate" "$folder/$group-targets.after.json"
bash scripts/dev.sh run python "$folder/grade.py" after "${options[@]}"
