#!/usr/bin/env bash
# Score the eligible price and integer panels exactly once on the nominated copy.
set -euo pipefail
folder=$(cd "$(dirname "$0")" && pwd)
cd "$folder/../../../.."
source=${1:?immutable nomination}
export PARENT_NET
PARENT_NET=$(readlink /proc/self/ns/net)
probe() {
    [[ ! -e "$folder/$2" ]]
    unshare -Urn bash scripts/dev.sh run python scripts/probe-phase3-batch.py \
        "$folder/$1" "$source" "$folder/$2"
}
case "${2:-both}" in
    integer|both)
      probe panel.json coached.json
      probe integers-targets.json integers-targets.coached.json
      bash scripts/dev.sh run python "$folder/grade.py" coached
      ;;
esac
case "${2:-both}" in
    money|both)
      probe ../relative-price/panel.json ../relative-price/after.json
      probe relative-targets.json relative-targets.after.json
      bash scripts/dev.sh run python "$folder/../relative-price/grade_relative.py" after
      ;;
esac
