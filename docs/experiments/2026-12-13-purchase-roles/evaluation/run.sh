#!/usr/bin/env bash
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$d/../../../.." && pwd)
cd "$root"
name=${1:?candidate label}
profile=${2:?persistent or frozen store}
case "$name" in (*[!a-zA-Z0-9_-]*|'') exit 2;; esac
archive="$HOME/.cache/anpm/study/2026-12-13-purchase-roles/$name"
if [[ ! -d "$archive" ]]; then cp -a "$profile" "$archive"; fi
python3 "$d/fingerprint.py" "$name" "$archive"
if [[ ! -f "$d/$name-source-hashes.txt" ]]; then
    sha256sum scripts/moc_purchase*.py scripts/moc_receipt*.py scripts/moc_client.py > "$d/$name-source-hashes.txt"
fi
export PARENT_NET
PARENT_NET=$(readlink /proc/self/ns/net)
shift 2
if [[ $# -eq 0 ]]; then set -- historical fresh; fi
for group in "$@"; do
    case "$group" in (historical|fresh|reserve) ;; (*) exit 3 ;; esac
    unshare -Urn bash scripts/dev.sh run python scripts/probe-phase3-batch.py "$d/$group/panel.json" "$archive" "$d/$group/$name.json"
done
bash scripts/dev.sh run python "$d/grade.py" "$name"
