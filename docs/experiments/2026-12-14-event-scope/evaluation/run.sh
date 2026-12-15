#!/usr/bin/env bash
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
cd "$d/../../../.."
label=${1:?result label}
source_store=${2:?path to nominated store}
[[ "$label" =~ ^[a-zA-Z0-9_-]+$ && ! -e "$d/$label.json" ]]
snapshot="$HOME/.cache/anpm/study/2026-12-14-event-scope/offline-$label"
[[ ! -d "$snapshot" ]]
mkdir -p "$(dirname "$snapshot")"
cp -a -- "$source_store" "$snapshot"
(cd "$snapshot" && sha256sum *.apm) > "$d/$label-checkpoints.sha256"
shopt -s nullglob
code=(scripts/moc_event*py scripts/moc_race*py scripts/moc_role*py
      scripts/moc_client.py scripts/moc_router_text.py scripts/probe-phase3-batch.py)
sha256sum "${code[@]}" > "$d/$label-harness.sha256"
export PARENT_NET=$(readlink /proc/self/ns/net)
unshare -Urn bash scripts/dev.sh run python scripts/probe-phase3-batch.py "$d/panel.json" "$snapshot" "$d/$label.json"
bash scripts/dev.sh run python "$d/grade.py" "$label"
