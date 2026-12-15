#!/usr/bin/env bash
# Launch the modern ANPM Web Research Console (local C++20-backed server + native Windows app window).
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd -P)
port="${ANPM_WEB_PORT:-18770}"
mode="full"
with_observer=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --server-only) mode="server" ;;
        --browser-only) mode="browser" ;;
        --with-observer) with_observer=1 ;;
        --port) port="$2"; shift ;;
        --legacy-tk) exec /bin/bash "$root/scripts/launch-path-desktop.sh" ;;
        -h|--help)
            echo "Usage: bash scripts/launch-web-desktop.sh [--server-only|--browser-only|--with-observer|--legacy-tk] [--port PORT]"
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            exit 2
            ;;
    esac
    shift
done

if [[ "$with_observer" -eq 1 ]]; then
    /bin/bash "$root/scripts/launch-path-desktop.sh" --server-only
fi

url="http://127.0.0.1:${port}"
log_dir="${XDG_CACHE_HOME:-$HOME/.cache}/anpm"
mkdir -p "$log_dir"
log_file="$log_dir/web-desktop.log"

healthy() {
    curl --noproxy '*' --silent --fail --max-time 1 "$url/api/health" >/dev/null 2>&1
}

if [[ "$mode" != "browser" ]]; then
    if ! healthy; then
        setsid -f /bin/bash "$root/scripts/dev.sh" run python "$root/scripts/anpm_web_desktop.py" --port "$port" \
            >"$log_file" 2>&1 </dev/null
        for _ in $(seq 1 40); do
            if healthy; then break; fi
            sleep 0.25
        done
    fi
    if ! healthy; then
        echo "ANPM Web Research Console failed to start on $url. Recent log:" >&2
        tail -n 20 "$log_file" >&2 || true
        exit 1
    fi
fi

if [[ "$mode" == "server" ]]; then
    echo "ANPM Research Console server running at $url"
    exit 0
fi

# Launch native frameless Windows app window via Edge or Chrome when running under WSL.
edge="/mnt/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
chrome="/mnt/c/Program Files/Google/Chrome/Application/chrome.exe"
win_local_app=$(cmd.exe /C "echo %LOCALAPPDATA%" </dev/null 2>/dev/null | tr -d '\r\n' || true)
profile_arg=""
if [[ -n "$win_local_app" ]]; then
    profile_arg="--user-data-dir=${win_local_app}\\ANPM\\WebConsoleProfile"
fi

if [[ -x "$edge" ]]; then
    nohup "$edge" --app="$url" --window-size=1420,900 ${profile_arg:+"$profile_arg"} >/dev/null 2>&1 </dev/null &
elif [[ -x "$chrome" ]]; then
    nohup "$chrome" --app="$url" --window-size=1420,900 ${profile_arg:+"$profile_arg"} >/dev/null 2>&1 </dev/null &
elif command -v xdg-open >/dev/null 2>&1; then
    nohup xdg-open "$url" >/dev/null 2>&1 </dev/null &
else
    echo "Open ANPM Research Console in your browser: $url"
fi
