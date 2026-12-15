#!/usr/bin/env bash
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
cd "$d/../../../.."
arm=${1:?arm}
source_store=${2:?snapshot source to copy}
[[ "$arm" =~ ^[a-zA-Z][a-zA-Z0-9-]*$ ]]
export PARENT_NET=$(readlink /proc/self/ns/net)
target="$HOME/.cache/anpm/study/2026-12-14-event-reader-update/eval-$arm"
mkdir -p "$(dirname "$target")" "$d/$arm"
if [ ! -d "$target" ]; then
    cp -a -- "$source_store" "$target"
    (cd "$target" && sha256sum *.apm) > "$d/$arm/checkpoints.sha256"
else
    (cd "$target" && sha256sum --quiet -c "$d/$arm/checkpoints.sha256")
fi
shopt -s nullglob
code=(scripts/moc_event*py scripts/moc_race*py scripts/moc_role*py scripts/moc_client.py scripts/moc_router_text.py scripts/probe-phase3-batch.py)
sha256sum "${code[@]}" > "$d/$arm/harness.sha256"
for panel in target controls prior adverse swaps historical fresh; do
    if [ ! -f "$d/$arm/$panel.json" ]; then
        unshare -Urn bash scripts/dev.sh run python scripts/probe-phase3-batch.py "$d/$panel.json" "$target" "$d/$arm/$panel.json"
    fi
done
if [ -f "$d/grade.py" ]; then bash scripts/dev.sh run python "$d/grade.py" "$arm"; fi
