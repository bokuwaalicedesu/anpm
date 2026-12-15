#!/usr/bin/env bash
# Apply the experiment to the pinned server, with the pristine control already built.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
data=${ANPM_ENGINE_DIR:-"${XDG_DATA_HOME:-$HOME/.local/share}/anpm"}
tree="$data/src/llama.cpp"
base="$data/build/llama.cpp-b12622-cuda"
out="$data/build/anpm-native"
patch="$root/native/llama.cpp-b12622-anpm.patch"
pin=19bc41dbb41e858eebc269b49ccdec1f0d28880c
[[ -f "$base/compile_commands.json" && -f "$base/bin/libllama-server-impl.so" ]] || {
    echo "Build the clean b12622 CUDA control before applying the native patch." >&2; exit 1; }
[[ $(git -C "$tree" rev-parse HEAD) == "$pin" ]] || { echo "Unexpected llama.cpp revision." >&2; exit 1; }
if ! git -C "$tree" apply --reverse --check "$patch" 2>/dev/null; then
    git -C "$tree" apply --check "$patch"
    git -C "$tree" apply "$patch"
fi
bash "$root/scripts/dev.sh" run python "$tree/tools/server/build-anpm-overlay.py" "$base" "$out"
