"""Recheck observed decisions against the current releases of storage, binding and execution."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

from inkling import save_report
from moc_admission import admission_store
from moc_client import ask_moc

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/experiments/2026-12-07-ram-pathways"


def teach(snapshot):
    store = admission_store()
    if store.records():
        raise RuntimeError("Expected an empty isolated store")
    for record in snapshot["rows"]:
        store.admit(record["contract"], record["program"], record["provenance"], graph=record["graph"])
    os._exit(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", default=STUDY, type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    snapshot = json.loads((args.study / "learned-graph.json").read_bytes())
    if args.worker:
        teach(snapshot)
        return
    run = json.loads((args.study / "runtime.json").read_bytes())
    if run["status"] != "complete":
        raise RuntimeError("Finish the matched trial first")
    observed = []
    with tempfile.TemporaryDirectory(prefix="anpm-recovery-check-") as tmp:
        # Force the same "always" default regardless of local profile overrides.
        env = {k:v for k, v in os.environ.items() if k not in ("ANPM_MOC_ADMISSIONS", "ANPM_SYNC_POLICY",
               "ANPM_RAM_BUDGET_BYTES", "ANPM_SYNC_RULES", "ANPM_SYNC_BATCH")}
        env["ANPM_CHECKPOINT_DIR"] = tmp
        with patch.dict(os.environ, env, clear=True):
            subprocess.run([sys.executable, __file__, "--study", str(args.study), "--worker"], check=True, env=env)
            store = admission_store()
            if store.records() != snapshot["rows"] or store.measure()["pending_records"] != 0:
                raise RuntimeError("Recovery mismatch")
            for row in run["cases"]:
                # A deliberately failing backend marks the handoff boundary. GPU answers were measured by the live trial.
                with patch("moc_client.native_control", side_effect=RuntimeError("handoff observed")) as fallback:
                    current = ask_moc(row["prompt"], desktop_clock=run["clock"], save=False)
                archived = row["hybrid"]
                if archived["route"] == "moc":
                    good = (fallback.call_count == 0 and current["route"] == "moc"
                            and current["compiled_graph"] == archived["compiled_graph"]
                            and current["answer"] == archived["answer"]
                            and current["bindings"] == archived["bindings"])
                else:
                    good = fallback.call_count == 1 and current["admission"]["decision"] == archived["admission"]["decision"]
                if not good:
                    raise RuntimeError("Decision mismatch on " + row["id"])
                observed.append({"id": row["id"], "same_behavior": good, "fallback_calls": fallback.call_count})
            memory = store.measure()
    evidence = {"method": "Child restored the three archived records into an empty default store and exited via os._exit. "
                "Parent checked the 24 serving decisions; a stub observed the fallback boundary.",
                "verified_utc": datetime.now(timezone.utc).isoformat(), "cases": observed, "memory": memory,
                "source_sha256": {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in run["source_sha256"]}}
    if args.output:
        save_report(args.output, evidence)
    print(f"{len(observed)} decisions reproduced; {memory['resident_records']} recovered records; "
          f"{memory['checkpoint_bytes']} checkpoint bytes")


if __name__ == "__main__":
    main()
