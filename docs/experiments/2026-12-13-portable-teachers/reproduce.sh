#!/usr/bin/env bash
# Reproduce the final reversed-assignment experiment in a new store, retaining all raw evidence.
set -euo pipefail
root=$(pwd)
published="$root/docs/experiments/2026-12-13-portable-teachers"
dest=$(realpath -m "${1:?Supply a fresh results directory}")
mkdir -- "$dest"
mkdir -- "$dest/reverse"
cp -- "$published"/{grade.py,study.py,curriculum.py,inkling_control.py,warm_anpm.py,panel.json,panel.sha256} "$dest/"
cp -- "$published"/reverse/{precommit.json,precommit.sha256,format-followup.json,format-followup.sha256} "$dest/reverse/"
(cd "$dest" && sha256sum --check panel.sha256)
(cd "$dest/reverse" && sha256sum --check precommit.sha256 && sha256sum --check format-followup.sha256)
export PYTHONPATH="$root/scripts" ANPM_ROUTER_TEACHING=off ANPM_AUTO_SLEEP=off ANPM_EXPERIMENT_STORE="$dest/reverse/growing-store"
run() { bash scripts/dev.sh run python "$dest/$1.py" "${@:2}"; }
run study empty
run curriculum inkling
run study only-Inkling
cp "$dest/runs/empty.json" "$dest/runs/only-Inkling.json" "$dest/reverse/"
bash "$published/phi/manage.sh" start
trap 'bash "$published/phi/manage.sh" stop' EXIT
phi() {
    ANPM_TEACHER_ADAPTER=http ANPM_TEACHER_URL=http://127.0.0.1:18870/v1/chat/completions \
      ANPM_TEACHER_MODEL=unsloth/Phi-4-mini-instruct-GGUF:Q4_K_M run curriculum "$1"
}
phi phi
if python3 - "$dest/reverse/phi.json" <<'PY'
from pathlib import Path
import json,sys
sys.exit(json.loads(Path(sys.argv[1]).read_bytes())["api_return"]["status"]!="withheld")
PY
then
    phi phi-format
fi
bash "$published/phi/manage.sh" stop
trap - EXIT
run study both
run study transfer
run warm_anpm "$dest"
run inkling_control
