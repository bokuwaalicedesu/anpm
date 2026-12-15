#!/usr/bin/env bash
# Lend the RTX 4070 to an isolated upstream image study and restore the native teacher afterwards.
set -euo pipefail
(( $# )) || { echo 'Usage: with-article-vision.sh COMMAND [ARGS...]' >&2; exit 2; }
project=$(cd "$(dirname "$0")/.." && pwd -P)
data=${ANPM_ENGINE_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/anpm}
bin="$data/build/llama.cpp-b12622-cuda/bin"
model="$data/models/Inkling-2-Mini-8GB-32K.gguf"
projector="$data/models/mmproj-Inkling-2-Mini-Q8_0.gguf"
port=18773
unit=anpm-article-vision
url="http://127.0.0.1:$port"
[[ -x "$bin/llama-server" && -r "$model" && -r "$projector" ]] || { echo "Missing study server, checkpoint or projector in $data" >&2; exit 1; }
echo "233287272ec5ac39b4168677aba54a4c024f202410f5629fac1830e1059f8abb  $projector" | sha256sum --status --check
if systemctl --user is-active --quiet "$unit" || ss -H -lnt "sport = :$port" | grep -q .; then
    echo "Study port or unit already occupied." >&2; exit 1
fi
was_active=0
started=0
if systemctl --user is-active --quiet anpm-native; then was_active=1; fi
restore() {
    if (( started )); then systemctl --user stop "$unit" || true; fi
    if (( was_active )); then bash "$project/scripts/launch-path-desktop.sh" --server-only; fi
}
trap restore EXIT
if (( was_active )); then systemctl --user stop anpm-native; fi
# The historical article trials use 8K. The six-task study asks llama.cpp to
# find a context from model metadata under its single-GPU fit budget.
memory=(--gpu-layers 99 --fit off --ctx-size 8192)
if [[ ${ANPM_VISION_AUTO_FIT:-0} == 1 ]]; then
    memory=(--fit on --fit-target 1280 --fit-ctx 4096 --cache-type-k q8_0 --cache-type-v q8_0 --n-predict -1)
fi
systemd-run --user --collect --unit="$unit" --working-directory="$project" \
    --setenv=LD_LIBRARY_PATH="$bin:/usr/lib/wsl/lib" "$bin/llama-server" \
    -m "$model" --mmproj "$projector" --alias anpm-inkling-2-mini --host 127.0.0.1 --port "$port" \
    --device CUDA0 "${memory[@]}" --parallel 1 --batch-size 512 --ubatch-size 128 \
    --threads 4 --threads-batch 4 --flash-attn auto --no-warmup --no-context-shift --offline --jinja \
    --reasoning off --chat-template-kwargs '{"reasoning_effort":"none","enable_thinking":false}'
started=1
for i in {1..60}; do
    if curl --silent --fail --noproxy '*' --max-time 2 "$url/health" >/dev/null; then break; fi
    systemctl --user is-active --quiet "$unit" || exit 1
    sleep 1
done
curl --silent --fail --noproxy '*' --max-time 5 "$url/props" | python3 -c 'import json,sys; sys.exit(not json.load(sys.stdin)["modalities"]["vision"])'
"$@"
