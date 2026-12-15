#!/usr/bin/env bash
# Capture a store before evaluation; the evaluator fingerprints its serving sources.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../../.." && pwd)
cd "$root"
name=${1:?arm label}
profile=${2:?an existing saved or personal store}
case "$name" in (*[!a-zA-Z0-9_-]*|'') echo "Invalid arm name" >&2; exit 2;; esac
shift 2
store="$HOME/.cache/anpm/study/2026-12-13-count-meaning/$name"
mkdir -p "$(dirname "$store")"
if [[ ! -d "$store" ]]; then
    copy=$(mktemp -d "$(dirname "$store")/.capture-XXXXXX")
    cp -a "$profile/." "$copy/"
    mv -T "$copy" "$store"
fi
export PARENT_NET
PARENT_NET=$(readlink /proc/self/ns/net)
artifact_log="$here/$name-installed.tsv"
shopt -s nullglob
assets=(scripts/data/count-* scripts/data/wordnet-* scripts/moc_count*.py scripts/moc_event_count.py scripts/moc_client.py)
if [[ ! -f "$artifact_log" ]]; then
    sha256sum "${assets[@]}" > "$artifact_log"
else
    sha256sum --check --status "$artifact_log"
fi
runner=docs/experiments/2026-12-13-count-scope/evaluation/evaluate.py
for panel in "$@"; do
    case "$panel" in (main) dir="$here";; (reserve|interventions|final|recombined|textbook|everyday|short-stories|last-mixed) dir="$here/$panel";; (*) exit 3;; esac
    unshare -Urn bash scripts/dev.sh run python "$runner" "$store" "$dir/$name.json" --panel "$dir"
done
