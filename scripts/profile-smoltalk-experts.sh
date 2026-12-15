#!/usr/bin/env bash
# Collect on the shared GPU when the named local observer is idle.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
cd "$root"
result=${1:?usage: profile-smoltalk-experts.sh DIRECTORY-CONTAINING-inputs.json}
[[ -s "$result/inputs.json" && ! -e "$result/raw.json" ]]
bash scripts/run-moc-probe.sh --build-only
url=http://127.0.0.1:18769
curl --noproxy '*' --fail --silent "$url/props" | python3 -c 'import json,sys; sys.exit(json.load(sys.stdin).get("anpm_runtime") != "inkling-observer-v1")'
systemctl --user is-active --quiet anpm-native.service
# The native observer disables /slots. Both an idle scheduler and no active HTTP connection are required.
last=$(journalctl --user --unit anpm-native.service --output=cat -n 100 --no-pager | awk '/all slots are idle|I slot.*(processing task|launch_slot|init_sampler|print_timing|release)/{s=$0}END{print s}')
[[ $last == *"all slots are idle"* && -z "$(ss -tnH state established '( sport = :18769 )')" ]] || { echo 'An observer slot or connection may be active.' >&2; exit 1; }
bash scripts/dev.sh run python scripts/moc_ram_guard.py > "$result/headroom-before.json"
restore() {
    local code=$?
    trap - EXIT
    # Recheck the reserve before allocating the server again.
    bash scripts/dev.sh run python scripts/moc_ram_guard.py > "$result/headroom-after.json" || exit 75
    # The serving launcher's own bind check can see TIME_WAIT from the previous instance.
    # Wait for that same socket probe to succeed without stopping any other process.
    python3 - <<'PORT' || exit 1
import socket, time
deadline = time.monotonic() + 70
while True:
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", 18769))
            break
        except OSError as err:
            if time.monotonic() >= deadline:
                raise SystemExit(f"Native observer port still unavailable: {err}") from err
    time.sleep(1)
PORT
    bash scripts/launch-path-desktop.sh --server-only || exit 1
    curl --fail --silent --noproxy '*' "$url/health" > "$result/restored-health.json" || exit 1
    exit "$code"
}
trap restore EXIT
systemctl --user stop anpm-native.service
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$result/acquisition-ram.json" -- \
    bash scripts/run-moc-probe.sh "$result/inputs.json" "$result/raw.json" --expert-corpus
bash scripts/dev.sh run python scripts/corpus_expert_audit.py summarize "$result/raw.json" "$result/inputs.json" "$result/summary.json"
