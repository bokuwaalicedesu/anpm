"""Public conditional requests, each in a fresh Python interpreter, sharing one store."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = runpy.run_path(str(HERE.parent / "2026-12-12-next-concept/evaluate-public.py"))
from moc_client import ask_moc
from moc_ram import RamAdmissions
from moc_ram_guard import guarded_training
import moc_phrase_memory as memory

PANEL = HERE / "panel.json"
assert BASE["digest"](PANEL) == (HERE / "panel.sha256").read_text().strip()
panel = json.loads(PANEL.read_text())
TRANSFER = HERE / "transfer.json"
assert BASE["digest"](TRANSFER) == (HERE / "transfer.sha256").read_text().strip()
panel["cases"].append(json.loads(TRANSFER.read_text()))

def graph_identity(path):
    files = sorted((*path.glob("*.apm"), *(path / "context-links").glob("*.acl")))
    return {f.name:BASE["digest"](f) for f in files}

def run_case(store_path, key):
    case = next(row for row in panel["cases"] if row["key"] == key)
    image = ROOT / case["image"]
    assert BASE["digest"](image) == panel["images"][case["image"]]
    os.environ.pop("ANPM_NEXT_CONCEPT_MODEL", None)
    os.environ["ANPM_PHRASE_LEARNING"] = "off" if key == "baseline" else "on"
    store = RamAdmissions(store_path)
    start_store = memory.stats(store_path)
    heads = graph_identity(store_path)
    with guarded_training() as guard:
        start = perf_counter_ns()
        run = ask_moc(case["prompt"], desktop_clock=panel["clock"], admissions_path=store,
                      grounded=True, image=str(image), save=False,
                      on_event=lambda _: guard.check() if guard.error else None)
        wall_ms = (perf_counter_ns() - start) / 1e6
        waited = memory.wait(store_path, timeout=240)
        settled_ms = (perf_counter_ns() - start) / 1e6
        ram = guard.check()
    fg = run.get("native") or {}
    lesson = run.get("phrase_learning") or {}
    record = (memory.receipt(store_path, lesson["context_key"], lesson["cue"])
              if lesson.get("context_key") and lesson.get("cue") else None)
    row = dict(case, **{k:run.get(k) for k in ("route","execution_route","answer","prompt_rows",
              "decode_rows","accepted","planner","reason","stages","ordinary_wall_ms")})
    row.update(wall_ms=wall_ms, settled_ms=settled_ms, settled=waited, lesson=lesson,
               ordinary_request_id=fg.get("id"), stop=fg.get("finish_reason"), engine_timings=fg.get("engine_timings"),
               initial=start_store, final=memory.stats(store_path), process=os.getpid(), headroom=ram,
               graphs_unchanged=heads==graph_identity(store_path), graphs=len([k for k in heads if k.endswith(".apm")]),
               certificates=len([k for k in heads if k.endswith(".acl")]))
    exp = case["expected"]
    if exp["intent"] == "defer":
        row["grade"] = "Correct deferral" if (run["route"] == "inkling" and
                 row["final"]["admitted"] == start_store["admitted"]) else "Unexpected acceptance"
    elif case["expected_route"] == "moc":
        row["grade"] = BASE["grade"](row,exp)
    else:
        answer = run["answer"] or ""
        # Each reported answer field must be present, with the requested result in the subtotal line.
        observed = (re.search(rf"(?i)\b{exp['temperature']}\s*°?\s*F\b", answer) and
                    re.search(rf"(?i)(?:bag count\W*{exp['bags']}\b|\b{exp['bags']}\s+bags?\b)",answer) and
                    re.search(rf"(?im)subtotal[^\n]*\$\s*{re.escape(exp['subtotal'])}\b",answer))
        row["grade"] = "Correct teacher" if observed and fg.get("finish_reason") == "eos" and run["route"]=="inkling" else "Check teacher answer"
    row["correct"] = row["grade"] in ("Correct deferral","Correct teacher","Correct local")
    return {"row":row,"receipt":record}

def evaluate(path,out,keys):
    report = dict(panel_sha256=BASE["digest"](PANEL), transfer_sha256=BASE["digest"](TRANSFER), environment=BASE["environment"](),
                  initial=memory.stats(path), cases=[], training=[], graph_identities=graph_identity(path))
    with tempfile.TemporaryDirectory(prefix="phrase-results-") as temp:
        for key in keys:
            result = Path(temp) / "one.json"
            subprocess.run([sys.executable,__file__,"--worker",key,"--store",str(path),"--out",str(result)],check=True)
            packet = json.loads(result.read_text())
            row = packet["row"]
            if key=="baseline" and not report.get("warmup"):
                report["warmup"]=row
            else:
                report["cases"].append(row)
            if packet["receipt"] and row["final"]["admitted"] + row["final"]["rejected"] > row["initial"]["admitted"] + row["initial"]["rejected"]:
                report["training"].append(dict(case_key=key, **packet["receipt"]))
            print(key,row["grade"],row["route"],round(row["wall_ms"]),row["lesson"].get("status"),row["final"],flush=True)
            BASE["write"](out,report)
    report["final"]=memory.stats(path)
    local = [r for r in report["cases"] if r["grade"]=="Correct local"]
    report["summary"]=dict(cases=len(report["cases"]), passed=sum(r["correct"] for r in report["cases"]),
        local=len(local), deferred=sum(r["grade"]=="Correct deferral" for r in report["cases"]),
        admitted=report["final"]["admitted"]-report["initial"]["admitted"],
        local_teacher_positions=sum(r["prompt_rows"]+r["decode_rows"] for r in local),
        graph_identities_preserved=report["graph_identities"]==graph_identity(path))
    BASE["write"](out,report)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=HERE/"results.json")
    parser.add_argument("--worker")
    parser.add_argument("--store",type=Path)
    parser.add_argument("--personal",action="store_true",help="Acquire the demonstrated phrase in the user's persistent store")
    args=parser.parse_args()
    if args.worker:
        BASE["write"](args.out,run_case(args.store,args.worker))
    elif args.personal:
        if not args.store or args.out.resolve()==(HERE/"results.json").resolve():
            parser.error("Supply --store and a separate output for a personal run")
        evaluate(args.store,args.out,["first","changed"])
    else:
        with tempfile.TemporaryDirectory(prefix="anpm-phrase-acquisition-") as tmp:
            path=Path(tmp)/"pathways"
            BASE["seed"](path)
            evaluate(path,args.out,["baseline"]+[case["key"] for case in panel["cases"]])

if __name__ == "__main__":
    main()
