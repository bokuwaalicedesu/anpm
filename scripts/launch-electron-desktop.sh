#!/usr/bin/env bash
# Launch the native Electron desktop app (Windows Electron shell backed by the WSL C++20 runtime).
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd -P)
win_script=$(wslpath -w "$root/scripts/launch-electron-desktop.ps1")
exec powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$win_script" "$@" </dev/null
