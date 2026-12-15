"""Obtain a real fallback, warm-up bypass, and scored bypass for each training prompt."""
import importlib.util
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
from inkling import save_report

def main():
    if str(os.getppid()) != os.getenv("ANPM_RAM_SUPERVISOR_PID"):
        raise RuntimeError("Run with the physical RAM supervisor.")
    os.environ.update(ANPM_ROUTER_TEACHING="manual", ANPM_TOPIC_TEACHING="off",
                      ANPM_AUTO_SLEEP="off", ANPM_TEACHER_ADAPTER="native",
                      ANPM_NATIVE_URL="http://127.0.0.1:18769")
    source = HERE.parents[1] / "2026-12-13-quantity-teaching/time_routes.py"
    spec = importlib.util.spec_from_file_location("matched_routes", source)
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    snapshot = Path(json.loads((HERE / "initial.json").read_bytes())["snapshot"])
    for case in json.loads((HERE / "sources.json").read_bytes()):
        path = HERE / ("baseline-" + case["id"] + ".json")
        if path.exists():
            continue
        case.setdefault("title", case["id"])
        result = harness.connected(case, snapshot)
        save_report(path, result)
        print(case["id"], result["answer"], result["foreground_wall_ms"], flush=True)

if __name__ == "__main__":
    main()
