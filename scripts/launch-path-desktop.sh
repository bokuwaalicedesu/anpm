#!/usr/bin/env bash
# Run the inference-only Inkling backend and the WSLg composition console.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
url=http://127.0.0.1:18769
if [[ $# -gt 1 || ( $# -eq 1 && "$1" != "--server-only" ) ]]; then
    echo "Usage: bash scripts/launch-path-desktop.sh [--server-only]" >&2
    exit 2
fi
healthy() { curl --noproxy '*' --silent --fail --max-time 2 "$url/health" >/dev/null; }
if ! healthy; then
    if ! systemctl --user is-active --quiet anpm-native; then
        bash "$root/scripts/dev.sh" run python "$root/scripts/build-inkling-observer.py"
        systemd-run --user --collect --unit=anpm-native --working-directory="$root" \
            /bin/bash "$root/scripts/dev.sh" run python scripts/inkling.py serve --native-observer
    fi
    for attempt in {1..120}; do
        systemctl --user is-active --quiet anpm-native || { journalctl --user -u anpm-native -n 8 --no-pager; exit 1; }
        if healthy; then break; fi
        sleep 1
    done
    healthy
fi
if ! curl --noproxy '*' --silent --fail --max-time 5 "$url/props" | \
        python3 -c 'import json,sys; sys.exit(json.load(sys.stdin).get("anpm_runtime") != "inkling-observer-v1")'; then
    echo "Port 18769 is occupied by a different engine. Stop the previous backend before launching the inference-only desktop." >&2
    exit 1
fi
if [[ ${1:-} != "--server-only" ]]; then
    exec /bin/bash "$root/scripts/dev.sh" run python scripts/path_desktop.py
fi
