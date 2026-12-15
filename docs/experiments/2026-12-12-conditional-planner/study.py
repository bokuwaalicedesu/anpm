"""Exercise the public WSL request path, starting a new Python interpreter per case."""
import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter_ns
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0,str(ROOT / "scripts"))
sys.path.insert(0,str(HERE.parent / "2026-12-12-fallback-audit"))
from moc_client import ask_moc
from moc_context_links import inventory
from moc_ram import RamAdmissions
from moc_ram_guard import guarded_training
from warm_bypass import environment

PANEL = json.loads((HERE / "panel.json").read_text())
SAMPLES = PANEL["cases"]
ARCHIVE = HERE.parent / "2026-12-12-oven-retail-probe/execution-seed.tar.gz"

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def links(path):
    active, errors = inventory(path)
    if errors:
        raise ValueError(errors)
    return {sha256(v.pack()).hexdigest():dict(role=v.role,bytes=len(v.pack())) for v in active}

def worker(i, directory, output):
    trial = SAMPLES[i]
    path = Path(directory)
    store = RamAdmissions(path)
    image = trial["image"]
    if image:
        assert digest(ROOT/image)==PANEL["fixtures"][image]
    before = links(path)
    requests = []
    def audit(event, fields):
        if event == "urllib.Request":
            url = urlsplit(fields[0])
            requests.append({"method":"urllib","host":url.hostname, "path":url.path})
        elif event == "subprocess.Popen" and Path(fields[0]).name=="curl":
            for argument in fields[1]:
                if isinstance(argument,str) and argument.startswith(("https://","http://")):
                    url=urlsplit(argument)
                    requests.append({"method":"curl","host":url.hostname,"path":url.path})
    sys.addaudithook(audit)
    with guarded_training() as guard:
        mem_before = store.measure()
        start = perf_counter_ns()
        run = ask_moc(trial["prompt"],image=str(ROOT/image) if image else None, desktop_clock=PANEL["clock"],
                      admissions_path=store,grounded=True,save=False,
                      on_event=lambda event: guard.check() if guard.error else None)
        wall_ms = (perf_counter_ns()-start)/1e6
        ram = guard.check()
    after = links(path)
    native = run.get("native") or {}
    row = {k:run.get(k) for k in ("answer","accepted","route","route_kind","execution_route","reason",
                                  "planner","context_trace","stages","prompt_rows","decode_rows","admission","bindings")}
    row.update(trial,wall_ms=wall_ms,execution_route=run.get("execution_route",run["route"]),
               teacher={k:native[k] for k in ("id","rendered_prompt","engine_timings","finish_reason") if k in native},
               urls=requests,links_before=before,links_after=after,memory_before=mem_before,
               memory_after=store.measure(),headroom=ram)
    output.write_text(json.dumps(row,indent=2,ensure_ascii=False)+"\n")

def grade(row):
    e = row["expected"]
    text = row["answer"] or ""
    local = row["prompt_rows"]==row["decode_rows"]==0 and row["route"]=="moc"
    urls = row["urls"]
    external = [q for q in urls if q["host"] not in ("127.0.0.1","localhost","::1")]
    plan = row.get("planner") or {}
    checks = {}
    if row["mode"] == "local":
        checks["executed_locally"] = local
        checks["reported_temperature"] = bool(re.search(r'(?<!\d)'+re.escape(e["fahrenheit"])+r'\s*(?:°\s*F|Fahrenheit)',text,re.I))
        checks["reported_bags"] = bool(re.search(r'(?<![\d.])'+str(e["bags"])+r'\s+bags?\b',text,re.I))
        checks["reported_subtotal"] = str(Decimal(e['subtotal'])) in text
        checks["supplied_price_no_fetch"] = not external
        status = {s["op"]:s["status"] for s in plan.get("steps",[]) if 'op' in s and 'status' in s}
        for which,chosen in (("true",e["branch"]),("false",not e["branch"])):
            observed=status.get("branch_"+which)
            checks["branch_"+which] = observed in (("executed","ok","selected") if chosen else ("skipped",))
        if row["name"]=="First lookup":
            checks["discovered"] = plan.get("directory_lookups",0)>0 and len(row["links_after"])>len(row["links_before"])
        else:
            checks["qualified_link"] = plan.get("directory_lookups")==0 and plan.get("dendrite_hits",0)>0
    elif row["mode"]=="independent":
        checks["both_local"] = local and "401" in text
        checks["fetched_quote"] = bool(external)
        # The source can change after the frozen capture. Check the executed unit price times seven.
        amounts=[Decimal(n) for n in re.findall(r'(?<![\d.])\d+\.\d\d(?!\d)',text)]
        checks["live_subtotal"] = any(n>0 and n*e["bags"] in amounts for n in amounts)
    elif row["mode"]=="clarification":
        checks.update(requested_input=bool(re.search(r"(?:photo|image|reading|setting|attach|display)",text,re.I)),
                      clarification_local=local, no_invented_subtotal=all(x not in text for x in ("45.85","19.65")),
                      no_price_fetch=not external)
    elif row["mode"]=="empty":
        checks["teacher_consulted"] = (row["decode_rows"] or 0)>0
        checks["no_spurious_dendrite"] = len(row["links_after"])==len(row["links_before"])
    else:
        checks["no_wrong_local_acceptance"] = (row["decode_rows"] or 0)>0 or bool(re.search(r'clarif|specify|which',text,re.I)) and not row["accepted"]
    return checks

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--index",type=int)
    parser.add_argument("--store",type=Path)
    parser.add_argument("--source",type=Path,help="Optional replacement for the archived 15-record seed.")
    parser.add_argument("--grade",action="store_true",help="Regrade a saved report without rerunning model calls.")
    args=parser.parse_args()
    if args.index is not None:
        if args.store is None: parser.error("--index requires --store")
        worker(args.index,args.store,args.output)
        return
    if not args.grade:
        scripts = ["moc_conditional_plan.py","moc_request_plan.py","moc_grounded.py","moc_client.py",
                   "moc_oven_composition.py","moc_context_links.py","moc_ram.py","moc_clarification.py"]
        files = [ROOT/"scripts"/name for name in scripts] + [Path(__file__).resolve()]
        report=dict(runtime_sha256={str(p.relative_to(ROOT)):digest(p) for p in files},panel_sha256=digest(HERE/"panel.json"), archive_sha256=digest(ARCHIVE),environment=environment(),
                    cases=[],baseline=json.loads((HERE/"control.json").read_text())["runs"][1])
        with tempfile.TemporaryDirectory(prefix="anpm-conditional-study-") as tmp, guarded_training() as guard:
            directory=Path(tmp)/"store"
            if args.source:
                shutil.copytree(args.source,directory)
            else:
                directory.mkdir()
                subprocess.run(["tar","xzf",str(ARCHIVE),"-C",str(directory)],check=True)
            for i,trial in enumerate(SAMPLES):
                guard.check()
                path=Path(tmp)/"empty" if trial["mode"]=="empty" else directory
                path.mkdir(exist_ok=True)
                out=Path(tmp)/"row.json"
                subprocess.run([sys.executable,__file__,"--index",str(i),"--store",str(path),"--output",str(out)],check=True)
                row=json.loads(out.read_text())
                report["cases"].append(row)
                args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
                print(row["name"],row["execution_route"],round(row["wall_ms"],2),flush=True)
    else:
        report=json.loads(args.output.read_text())
    if not args.grade:
        assert all(digest(ROOT/name)==d for name,d in report["runtime_sha256"].items()), "Runtime changed during the trial"
    for row in report["cases"]:
        row["checks"]=grade(row)
        row["passed"]=all(row["checks"].values())
    report["summary"]=dict(passed=sum(r["passed"] for r in report["cases"]),cases=len(report["cases"]),
                           archive_unchanged=(report["archive_sha256"]==digest(ARCHIVE)))
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    for row in report["cases"]:
        if not row["passed"]: print(row["name"],[k for k,v in row["checks"].items() if not v])
    if report["summary"]["passed"]!=len(SAMPLES): raise SystemExit(1)

if __name__=="__main__":
    main()
