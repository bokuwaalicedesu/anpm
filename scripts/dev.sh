#!/usr/bin/env bash
# Run from the WSL checkout with bash scripts/dev.sh check
set -euo pipefail
action=${1:-check}
if (( $# )); then shift; fi
case "$action" in
    check|sanitize|info) ;;
    run) if (( $# == 0 )); then echo "Usage: dev.sh run COMMAND [ARG...]" >&2; exit 2; fi ;;
    *) echo "Usage: dev.sh {check|sanitize|info|run COMMAND [ARG...]}" >&2; exit 2 ;;
esac

root=$(cd "$(dirname "$0")/.." && pwd -P)
cd "$root"
checkout=$(printf '%s' "$root" | sha256sum | cut -c1-12)
state=${ANPM_STATE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/anpm/$checkout}
mkdir -p "$state"
state=$(cd "$state" && pwd -P)
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null; then
    echo "Install uv for your WSL user, then rerun this command." >&2
    exit 1
fi
export UV_PROJECT_ENVIRONMENT="$state/venv"
uv sync --locked --python "$(cat .python-version)"
export VIRTUAL_ENV="$UV_PROJECT_ENVIRONMENT"
export PATH="$VIRTUAL_ENV/bin:$PATH"
export CXX=${CXX:-g++-13}

case "$action" in
    info)
        printf 'Source: %s\nLocal environment and builds: %s\n' "$root" "$state"
        uv --version
        "$CXX" --version | sed -n '1p'
        python -c 'import sys, numpy; print("Python", sys.version.split()[0], "NumPy", numpy.__version__)'
        cmake --version | sed -n '1p'
        ninja --version
        if command -v nvidia-smi >/dev/null; then
            nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
        fi
        ;;
    run) exec "$@" ;;
    check|sanitize)
        mode=Release
        sanitize=OFF
        if [[ "$action" == sanitize ]]; then mode=Debug; sanitize=ON; fi
        compiler=$(command -v "$CXX")
        build="$state/build-$mode"
        cmake -S "$root" -B "$build" -G Ninja "-DCMAKE_CXX_COMPILER=$compiler" "-DCMAKE_BUILD_TYPE=$mode" \
            "-DPython3_EXECUTABLE=$VIRTUAL_ENV/bin/python" "-DANPM_SANITIZE=$sanitize"
        cmake --build "$build"
        ctest --test-dir "$build" --output-on-failure --no-tests=error
        ;;
esac
