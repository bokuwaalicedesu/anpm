#!/usr/bin/env bash
set -euo pipefail
root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
cd "$root"
folder=docs/experiments/2026-12-13-portable-teachers/phi
supervisor=docs/experiments/2026-12-13-portable-teachers/second-model/serve.py
service=anpm-portability-phi-18870
weights="$HOME/.local/share/anpm/models/Phi-4-mini-instruct-Q4_K_M.gguf"
digest=88c00229914083cd112853aab84ed51b87bdf6b9ce42f532d8c85c7c63b1730a
pinned=https://huggingface.co/unsloth/Phi-4-mini-instruct-GGUF/resolve/78eb92a46fc37e6b524df991ed9aca9bc6aa7b80/Phi-4-mini-instruct-Q4_K_M.gguf
check_weight() { printf '%s  %s\n' "$digest" "$1" | sha256sum --check --status; }
owned() { systemctl --user show "$service" -p ExecStart --value | grep -Fq -- "$root/$folder/provenance.json"; }
case "${1:-status}" in
  prepare)
    if [[ ! -e "$weights" ]]; then
      mkdir -p "$(dirname "$weights")"
      pkg=$(mktemp "${weights}.partial.XXXXXX")
      trap 'rm -f -- "$pkg"' EXIT
      curl -qfsSL --retry 3 --output "$pkg" "$pinned"
      check_weight "$pkg"
      # Install only if another process has not already published its result.
      ln -- "$pkg" "$weights" || check_weight "$weights"
    fi
    check_weight "$weights"
    ;;
  start)
    check_weight "$weights"
    if systemctl --user is-active --quiet "$service"; then
      owned
    else
      systemd-run --user --collect --unit="$service" \
        --property=Nice=5 --property=KillMode=mixed --working-directory="$root" \
        bash "$root/scripts/dev.sh" run env PYTHONPATH=scripts python "$root/$supervisor" --profile "$root/$folder/provenance.json"
    fi
    for attempt in $(seq 1 30); do
      if curl -qfsS --noproxy '*' --max-time 1 http://127.0.0.1:18870/health 2>/dev/null; then exit 0; fi
      sleep 1
    done
    exit 1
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
