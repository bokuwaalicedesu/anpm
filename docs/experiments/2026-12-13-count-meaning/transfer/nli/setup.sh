#!/usr/bin/env bash
set -euo pipefail
root="${XDG_CACHE_HOME:-$HOME/.cache}/anpm/research/count-entailment"
export PATH="$HOME/.local/bin:$PATH"
mkdir -p "$root/model"
uv venv --allow-existing --python 3.12 "$root/venv"
uv pip install --python "$root/venv/bin/python" 'numpy==2.2.6' 'onnxruntime==1.23.2' 'tokenizers==0.21.4'
url=https://huggingface.co/Xenova/nli-deberta-v3-xsmall/resolve/2a4f614a701367a02d51389039afc998faeda637
for name in config.json tokenizer.json onnx/model_quantized.onnx; do
    path="$root/model/${name##*/}"
    if [[ ! -f "$path" ]]; then
        curl -fL --retry 2 "$url/$name" -o "$path.part"
        mv "$path.part" "$path"
    fi
done
sha256sum "$root/model/"*
