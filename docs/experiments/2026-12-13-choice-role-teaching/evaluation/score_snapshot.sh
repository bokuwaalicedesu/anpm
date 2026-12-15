#!/usr/bin/env bash
# Score a specified immutable personal-store snapshot without teacher access.
set -euo pipefail
repo=$(git rev-parse --show-toplevel)
cd "$repo"
study=docs/experiments/2026-12-13-choice-role-teaching/evaluation
snapshot=$(realpath -e "$1")
arm="$2"
case "$arm" in before|code-only|after) ;; *) exit 2 ;; esac
mode="${3:-all}"
case "$mode" in main|reserve|all) ;; *) exit 2 ;; esac
export PARENT_NET="$(readlink /proc/self/ns/net)"
for suite in main presentation reserve; do
    if [[ "$mode" == "main" && "$suite" == "reserve" || "$mode" == "reserve" && "$suite" != "reserve" ]]; then
        continue
    fi
    dest="$study/$arm.json"
    extra=()
    if [[ "$suite" != main ]]; then
        dest="$study/$suite/$arm.json"
        extra+=("--$suite")
    fi
    bash scripts/dev.sh run unshare -Urn -- python "$study/evaluate.py" "$snapshot" "$dest" "${extra[@]}"
done
