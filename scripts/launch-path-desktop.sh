#!/usr/bin/env bash
# Linux / WSLg launch. The application and CLI use the same native teacher.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
cd "$root"
url=http://127.0.0.1:18769
if [[ $# -gt 1 || ( $# -eq 1 && "$1" != "--server-only" ) ]]; then
    echo "Usage: bash scripts/launch-path-desktop.sh [--server-only]" >&2
    exit 2
fi
checkout=$(printf '%s' "$root" | sha256sum | cut -c1-12)
state=${ANPM_STATE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/anpm/$checkout}
observer=${ANPM_BUILD_DIR:-$state/build-Release}/anpm-observer
if [[ ! -x $observer ]]; then
    echo "Build the native runtime first with bash scripts/dev.sh check" >&2
    exit 1
fi
healthy() { curl --noproxy '*' --silent --fail --max-time 2 "$url/health" >/dev/null; }
if ! healthy; then
    mkdir -p "$state"
    exec 9>"$state/observer-start.lock"
    flock -w 150 9
    if ! healthy; then
        pid=
        if systemctl --user show-environment >/dev/null 2>&1; then
            if ! systemctl --user is-active --quiet anpm-native; then
                systemd-run --user --collect --unit=anpm-native --working-directory="$root" "$observer"
            fi
        else
            # WSL may have no user service manager. Release the start lock on exec.
            nohup "$observer" 9>&- >"$state/observer.log" 2>&1 </dev/null &
            pid=$!
            printf '%s\n' "$pid" > "$state/observer.pid"
        fi
        for attempt in {1..120}; do
            if healthy; then break; fi
            if [[ -n "$pid" ]]; then
                kill -0 "$pid" 2>/dev/null || { tail -n 8 "$state/observer.log"; exit 1; }
            else
                systemctl --user is-active --quiet anpm-native || { journalctl --user -u anpm-native -n 8 --no-pager; exit 1; }
            fi
            sleep 1
        done
        healthy
    fi
    exec 9>&-
fi
if ! curl --noproxy '*' --silent --fail --max-time 5 "$url/props" | "$observer" --check-props; then
    echo "Port 18769 is occupied by a different engine. Stop the previous backend before launching the inference-only desktop." >&2
    exit 1
fi
if [[ ${1:-} != "--server-only" ]]; then
    exec /bin/bash "$root/scripts/dev.sh" run python scripts/path_desktop.py
fi
