#!/usr/bin/env bash
# Each candidate is an immutable store. Run a fresh first-turn session per question.
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
cd "$d/../../../.."
arm=${1:?unique result tag}
source=${2:?candidate location}
group=${3:?panel name}
case "$arm" in (*[!a-zA-Z0-9_-]*|'') exit 2 ;; esac
case "$group" in first|last|verbal) ;; *) exit 2;;esac
archive="$HOME/.cache/anpm/study/2026-12-14-text-relations/$arm"
[[ ! -f "$d/$group/$arm.json" ]]
compgen -G "$source/*.apm" >/dev/null
if [[ ! -d "$archive" ]]; then
    cp -a "$source" "$archive"
elif [[ ! "$archive" -ef "$source" ]]; then
    echo "Pass the existing immutable snapshot to run another panel" >&2
    exit 4
fi
if [[ ! -f "$d/$arm-checkpoints.sha256" ]]; then
    (cd "$archive"; sha256sum *.apm) > "$d/$arm-checkpoints.sha256"
    sha256sum scripts/moc_role_projection*.py scripts/moc_client.py scripts/moc_conversation.py scripts/probe-phase3-batch.py > "$d/$arm-harness.sha256"
fi
(cd "$archive"; sha256sum --quiet -c "$d/$arm-checkpoints.sha256")
export PARENT_NET
PARENT_NET=$(readlink /proc/self/ns/net)
unshare -Urn bash scripts/dev.sh run python scripts/probe-phase3-batch.py \
   "$d/$group/panel.json" "$archive" "$d/$group/$arm.json"
bash scripts/dev.sh run python "$d/grade.py" "$group" "$arm"
