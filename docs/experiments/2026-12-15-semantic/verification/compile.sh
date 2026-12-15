#!/bin/bash
set -eu
B="${ANPM_BUILD_DIR:-$HOME/.cache/anpm/20a8e6a8079f/build-Release}"
S="${ANPM_STUDY_DIR:-$HOME/.cache/anpm/semantic/study}"
D=docs/experiments/2026-12-15-semantic
g++-13 -std=c++20 -O1 -Iinclude -Isrc -I"$HOME/.local/share/anpm/src/llama.cpp/vendor" "$D/verification/$1.cpp" -L"$B" -Wl,-rpath,"$B" -lanpm_engine -lanpm_purchase -lanpm_store -lanpm_transport -lanpm_index -o "$S/$1.bin"
