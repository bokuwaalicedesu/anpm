#!/usr/bin/env bash
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
cd "$d/../../../.."
arm=${1:?arm}
source_store=${2:?source}
[[ "$arm" =~ ^[a-zA-Z][a-zA-Z0-9-]*$ ]]
export PARENT_NET=$(readlink /proc/self/ns/net)
target="$HOME/.cache/anpm/study/2026-12-14-race-wording/eval-$arm"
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
if [ "$arm" != before ]; then
    build_dir=${ANPM_STATE_DIR:-"$HOME/.cache/anpm/$(echo -n "$PWD" | sha256sum | cut -c1-12)"}/build-Release
    sha256sum "$build_dir/libanpm_race.so" "$build_dir/libanpm_index.so" src/race*.cpp include/anpm/race*.h scripts/moc_race_native_store.py > "$d/$arm/native-build.sha256"
fi
for panel in target controls basis-controls fresh name-swaps regression prior adverse swaps historical; do
 if [ ! -f "$d/$arm/$panel.json" ]; then
   unshare -Urn bash scripts/dev.sh run python scripts/probe-phase3-batch.py "$d/$panel.json" "$target" "$d/$arm/$panel.json"
 fi
done
if [ -f "$d/grade.py" ]; then bash scripts/dev.sh run python "$d/grade.py" "$arm"; fi
