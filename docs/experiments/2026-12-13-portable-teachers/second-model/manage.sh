#!/usr/bin/env bash
set -euo pipefail
root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
cd "$root"
folder=docs/experiments/2026-12-13-portable-teachers/second-model
service=anpm-portability-qwen-18870
weights="$HOME/.local/share/anpm/models/qwen2.5-1.5b-instruct-q4_k_m.gguf"
digest=6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e
pinned=https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf
check_weight() { printf '%s  %s\n' "$digest" "$1" | sha256sum --check --status; }
owned() { systemctl --user show "$service" -p ExecStart --value | grep -Fq -- "$root/$folder/serve.py"; }
case "${1:-status}" in
  prepare|start)
    echo "This teacher was withdrawn from the study. See the active phi/manage.sh." >&2
    exit 2
    ;;
  stop)
    if systemctl --user is-active --quiet "$service"; then
      owned
      systemctl --user stop "$service"
    fi
    ;;
  status)
    systemctl --user show "$service" -p ActiveState -p SubState
    ;;
  *) echo 'Usage: manage.sh {prepare|start|status|stop}' >&2; exit 2 ;;
esac
