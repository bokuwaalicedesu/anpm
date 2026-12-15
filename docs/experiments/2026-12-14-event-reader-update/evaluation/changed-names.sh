#!/usr/bin/env bash
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
cd "$d/../../../.."
arm=${1:?need evaluation arm}
snapshot="$HOME/.cache/anpm/study/2026-12-14-event-reader-update/eval-$arm"
(cd "$snapshot" && sha256sum --quiet -c "$d/$arm/checkpoints.sha256")
export PARENT_NET=$(readlink /proc/self/ns/net)
unshare -Urn bash scripts/dev.sh run python scripts/probe-phase3-batch.py "$d/changed-names.json" "$snapshot" "$d/$arm/changed-names.json"
bash scripts/dev.sh run python - "$d" "$arm" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys
D=Path(sys.argv[1]);arm=sys.argv[2]
sys.path.insert(0,str(D))
from grade import load,save,fresh_grade,summarize
raw=load(D/arm/"changed-names.json")
assert raw["network_namespace"] and not raw["socket_attempts"]
assert raw["panel_sha256"]==sha256((D/"changed-names.json").read_bytes()).hexdigest()==load(D/"changed-names.freeze.json")["sha256"]
rows=[]
for case,res in zip(load(D/"changed-names.json"),raw["rows"],strict=True):
    assert case==res["case"] and not res["decode_rows"] and not res["prompt_rows"]
    rows.append(fresh_grade(case,res))
save(D/arm/"changed-names.grades.json", dict(summary=summarize(rows),rows=rows))
print(summarize(rows))
PY
