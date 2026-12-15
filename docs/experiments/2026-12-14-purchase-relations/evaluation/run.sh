#!/usr/bin/env bash
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
cd "$d/../../../.."
arm=${1:?arm name}
source=${2:?held release directory}
case "$arm" in (*[!a-zA-Z0-9_-]*|'') exit 2 ;; esac
archive="$HOME/.cache/anpm/study/2026-12-14-purchase-relations/$arm"
if [[ ! -d "$archive" ]]; then
    cp -a "$source" "$archive"
fi
python3 "$d/fingerprint.py" "$arm" "$archive"
if [[ ! -f "$d/$arm-source-hashes.txt" ]]; then
    sha256sum scripts/moc_purchase*.py scripts/moc_receipt*.py scripts/moc_client.py > "$d/$arm-source-hashes.txt"
fi
shift 2
if [[ $# -eq 0 ]]; then set -- historical fresh reserve unseen; fi
export PARENT_NET
PARENT_NET=$(readlink /proc/self/ns/net)
for group in "$@"; do
    case "$group" in (historical|reserve|fresh|unseen) ;; (*) exit 3 ;; esac
    unshare -Urn bash scripts/dev.sh run python scripts/probe-phase3-batch.py \
        "$d/$group/panel.json" "$archive" "$d/$group/$arm.json"
done
bash scripts/dev.sh run python "$d/grade.py" "$arm"
