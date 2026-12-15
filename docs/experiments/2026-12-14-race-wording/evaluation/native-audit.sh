#!/usr/bin/env bash
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
cd "$d/../../../.."
arm=${1:?arm}
binary_dir="$HOME/.cache/anpm/study/2026-12-14-race-wording/audit"
mkdir -p "$binary_dir"
build_dir=${ANPM_STATE_DIR:-"$HOME/.cache/anpm/$(echo -n "$PWD" | sha256sum | cut -c1-12)"}/build-Release
test -e "$build_dir/libanpm_race.so"
g++-13 -std=c++20 -O2 -Wall -Wextra -Werror -Iinclude "$d/native_probe.cpp" -L"$build_dir" -Wl,-rpath,"$build_dir" -lanpm_race -o "$binary_dir/native-probe-$arm"
PYTHONPATH="$PWD/scripts:$PWD/tests" unshare -Urn bash scripts/dev.sh run python "$d/native_audit.py" "$arm" "$HOME/.cache/anpm/study/2026-12-14-race-wording/eval-$arm" "$binary_dir/native-probe-$arm"
