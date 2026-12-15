#!/usr/bin/env bash
# Build the opt-in C++ diagnostic separately from both existing llama.cpp servers.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
data=${ANPM_ENGINE_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/anpm}
src="$data/src/llama.cpp"
lib="$data/build/llama.cpp-b12622-cuda/bin"
pin=19bc41dbb41e858eebc269b49ccdec1f0d28880c
[[ $(git -C "$src" rev-parse HEAD) == "$pin" ]] || { echo "Probe requires pinned b12622 source" >&2; exit 1; }
bin=${XDG_CACHE_HOME:-$HOME/.cache}/anpm/moc-diagnostics
mkdir -p "$bin"
if [[ ! -x "$bin/reference-probe" || "$root/native/diagnostics/inkling-reference.cpp" -nt "$bin/reference-probe" || "$root/native/diagnostics/residual-add.h" -nt "$bin/reference-probe" || "$root/native/diagnostics/inkling-expert-corpus.h" -nt "$bin/reference-probe" || "$0" -nt "$bin/reference-probe" ]]; then
    temp=$(mktemp "$bin/reference-probe.XXXXXX")
    trap 'rm -f -- "$temp"' EXIT
    "${CXX:-g++-13}" -std=c++20 -O2 -Wall -Wextra -Werror -I"$src/include" -I"$src/ggml/include" -I"$src/vendor" \
      "$root/native/diagnostics/inkling-reference.cpp" -L"$lib" -Wl,-rpath,"$lib" -Wl,-rpath-link,"$lib" \
      -Wl,-rpath-link,"$data/toolchains/cuda-12.8.1/lib" -lstdc++ -lllama -lggml -lggml-base -o "$temp"
    chmod 755 "$temp"
    mv "$temp" "$bin/reference-probe"
    trap - EXIT
fi
if [[ ${1:-} == --build-only ]]; then printf '%s\n' "$bin/reference-probe"; exit 0; fi
if [[ $# -ne 2 && !( $# -eq 5 && ${3:-} == --residual ) && !( $# -eq 3 && ${3:-} == --expert-corpus ) ]]; then
    echo "Usage: bash scripts/run-moc-probe.sh INPUT.json OUTPUT.json [--residual prefill|decode SLOT | --expert-corpus] | --build-only" >&2
    exit 2
fi
export LD_LIBRARY_PATH="$lib:/usr/lib/wsl/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
model=${ANPM_INKLING_MODEL:-$data/models/Inkling-2-Mini-8GB-32K.gguf}
if [[ $# -eq 5 ]]; then
    sha=$(sha256sum -- "$model")
    "$bin/reference-probe" "$model" "$1" "$2" "$4" "$5" "${sha:0:64}"
    exec python3 "$root/scripts/verify-residual-add.py" "$2"
fi
exec "$bin/reference-probe" "$model" "$@"
