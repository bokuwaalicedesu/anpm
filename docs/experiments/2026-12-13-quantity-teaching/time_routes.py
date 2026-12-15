"""Measure the newly qualified graph against actual fallback and its matched native control."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter_ns
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "2026-12-13-phase3-first32"
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT/"scripts"))
from inkling import save_report
from moc_admission import ram_admission_store
from moc_client import TEACHER_BLOCKED, ask_moc
from moc_conversation import InventoryConversation

CASES = [
    dict(id="T03", title="Cheesecake · original training request",
         prompt=json.loads((PRIOR/"rows/03.json").read_text())["prompt"], expected="2 slices."),
    dict(id="F03", title="Cheesecake · changed wording and quantities",
         prompt=next(x["prompt"] for x in json.loads((PRIOR/"evaluation/panel.json").read_text()) if x["id"]=="F03"),
         expected="6 slices."),
]
REFERENCE = "2026-12-13T07:10:00+00:00"
WARM = 7


def graph_files(root):
    return {file.name:hashlib.sha256(file.read_bytes()).hexdigest() for file in root.glob("*.apm")}


def local(case, snapshot):
    if socket.if_nameindex() != [(1, "lo")]:
        raise RuntimeError("Local arm requires a private network namespace")
    contacts = []
    def audit(event, args):
        if event == "socket.connect" and args[0].family in (socket.AF_INET, socket.AF_INET6):
            contacts.append(str(args[1]))
            raise RuntimeError("The local arm attempted to reach an external service")
    sys.addaudithook(audit)
    os.environ["ANPM_TEACHER_ADAPTER"]="disconnected"
    with tempfile.TemporaryDirectory(prefix="anpm-quantity-local-") as tmp:
        root=Path(tmp)/"pathways"
        shutil.copytree(snapshot,root)
        before=graph_files(root)
        store=ram_admission_store(root)
        token=TEACHER_BLOCKED.set(True)
        records=[]
        try:
            for _ in range(1+WARM):
                start=perf_counter_ns()
                run=ask_moc(case["prompt"], instant=REFERENCE, admissions_path=store, grounded=True,
                            conversation=InventoryConversation(), save=False)
                ms=(perf_counter_ns()-start)/1e6
                if run["route"]!="moc" or run.get("variant")!="part_quantity" or run["answer"]!=case["expected"]:
                    raise RuntimeError(f"Unqualified local result: {run.get('route')}, {run.get('answer')}")
                if run["foreground_teacher_calls"] or run.get("prompt_rows") or run.get("decode_rows"):
                    raise RuntimeError("Local answer used teacher computation")
                records.append({k:run.get(k) for k in ("id","route","variant","answer","prompt_rows","decode_rows",
                    "elapsed_ms","graph","part_quantity","bindings","admission","program","stages")} | {"wall_ms":ms})
        finally:
            TEACHER_BLOCKED.reset(token)
        if before!=graph_files(root):raise RuntimeError("Local measurements changed checkpoints")
    return {"requests":records,"contacts":contacts,"teacher_positions":0,
            "network":os.readlink("/proc/self/ns/net"),"first_ms":records[0]["wall_ms"],
            "warm_median_ms":median(r["wall_ms"] for r in records[1:])}


def connected(case, snapshot):
    spec=importlib.util.spec_from_file_location("matched_phase3_control",PRIOR/"online_controls.py")
    control=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(control)
    compact=control.compact
    def tokens(run):
        row=compact(run)
        native=run.get("native")
        ids=native.get("prompt_ids") if isinstance(native,dict) else None
        if ids:
            row["prompt_id_count"]=len(ids)
            row["prompt_ids_sha256"]=hashlib.sha256(json.dumps(ids,separators=(",",":")).encode()).hexdigest()
        return row
    with tempfile.TemporaryDirectory(prefix="anpm-quantity-connected-") as tmp:
        root=Path(tmp)/"pathways"
        shutil.copytree(snapshot,root)
        before=graph_files(root)
        with patch.object(control,"compact",tokens):
            result=control.measure(case,ram_admission_store(root))
        if before!=graph_files(root):raise RuntimeError("Connected timing trained an executable pathway")
    calls=[*result["native_calls"],result["bypass_warmup"],result["bypass_scored"]]
    if len(calls)!=3 or len({c["prompt_ids_sha256"] for c in calls})!=1:
        raise RuntimeError("Teacher token sequences differ")
    if not all(c["finish_reason"]=="eos" and c["answer"] for c in calls):
        raise RuntimeError("At least one teacher response did not finish with visible output")
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before",type=Path,required=True)
    parser.add_argument("--after",type=Path,required=True)
    parser.add_argument("--local",choices=[r["id"] for r in CASES])
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    os.environ.update(ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="manual",ANPM_TOPIC_TEACHING="off",
                      ANPM_NATIVE_URL="http://127.0.0.1:18769",ANPM_TEACHER_ADAPTER="native")
    if args.local:
        case=next(c for c in CASES if c["id"]==args.local)
        save_report(args.output,local(case,args.after))
        return
    if os.environ.get("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
        parser.error("Run via with-training-ram.py")
    if args.output.exists():
        parser.error("Existing study result; choose a new output path for replication")
    report={"schema":"anpm.quantity-routes.v1","method":"Fresh local process per case, one first request "
            "and median of seven warm independent first-turns. Disposable stores. Native controls use the "
            "same rendered text and actual prompt-token IDs, cache_prompt=false, seed 42. Score the second bypass. "
            "Review workers disabled. Store copies, opening memory, launching processes and UI rendering are outside "
            "request-wall timers. Fallback includes ordinary queue capture on the disposable copy.",
            "before":str(args.before),"after":str(args.after),"reference":REFERENCE,"rows":[]}
    for case in CASES:
        with tempfile.TemporaryDirectory() as tmp:
            local_path=Path(tmp)/"local.json"
            subprocess.run(["unshare","-Urn","--",sys.executable,__file__,"--before",str(args.before),
                "--after",str(args.after),"--output",str(local_path),"--local",case["id"]],check=True)
            local_run=json.loads(local_path.read_text())
        online=connected(case,args.before)
        scored=online["bypass_scored"]
        row={**case,"anpm_ms":local_run["first_ms"],"anpm_warm_median_ms":local_run["warm_median_ms"],
             "bypass_ms":scored["caller_wall_ms"],"fallback_ms":online["foreground_wall_ms"],
             "answer":local_run["requests"][0]["answer"],"teacher_answer":scored["answer"],
             "fallback_answer":online["answer"],"raw":{"local":local_run,"connected":online}}
        report["rows"].append(row)
        save_report(args.output,report)
        print(case["id"], *(round(row[k],3) for k in ("anpm_ms","anpm_warm_median_ms","fallback_ms","bypass_ms")),flush=True)


if __name__ == "__main__":
    main()
