"""Recheck the same prospectively selected challenger with the captured real teacher replies."""
import argparse
import json
from pathlib import Path
import runpy
import shutil
import tempfile

HERE=Path(__file__).resolve().parent
s=runpy.run_path(str(HERE/"study.py"))

def run(source_file,store,out):
    pilot=json.loads(source_file.read_text())
    if sum(not c["passed"] for c in pilot["checks"]["sealed"])!=1 or next(
            c for c in pilot["checks"]["sealed"] if not c["passed"])["name"]!="partial":
        raise ValueError("The diagnostic applies only to the preserved timestamp comparison failure")
    existing=pilot["checks"]["teacher_controls"]
    receipt={k:v["control"]["requests"] for k,v in existing.items()}
    selected=next(r for r in pilot["candidates"] if r["id"]==pilot["summary"]["challenger"])
    from moc_ram_guard import guarded_training
    with guarded_training(),tempfile.TemporaryDirectory() as tmp:
        t=Path(tmp); p=t/"store"
        shutil.copytree(store,p)
        roots,_,layouts=s["build_images"](p,t)
        lib=s["OLD"]["library"](t)
        ref=s["store_for"](p,"growing")
        arm,layout=selected["arm"],selected["layout"]
        candidate=s["store_for"](p,arm,layouts[layout]["path"],lib)
        checks,tests=s["heldout"](p,ref,candidate,arm,layout,lib,roots,receipt)
    passed=all(x["passed"] for x in checks)
    # Keep the actual, once-measured ordinary requests and positions; disclose
    # which verification was replayed with zero additional model work.
    pilot["checks"]["teacher_controls"]=tests
    pilot["checks"]["teacher_control_source"]=dict(file=source_file.name,sha256=s["digest"](source_file),
                                                   live_reference_positions=pilot["summary"]["teacher_positions_for_control"],
                                                   recheck_live_positions=0)
    pilot["checks"]["sealed"]=checks
    pilot["summary"].update(winner=pilot["summary"]["provisional_winner"] if passed else "growing",
                            checks_passed=sum(x["passed"] for x in checks),checks_total=len(checks),
                            reason="Advisory winner of the isolated serving comparison. Generation lease and production publication costs require a separate deployment gate."
                            if passed else "Held-out behavior failed.")
    pilot["validation_revision"]=dict(pilot_failure="Partial request new checkpoint had a different validation clock timestamp.",
                                      validator_sha256=s["digest"](HERE/"study.py"),recheck_sha256=s["digest"](HERE/"verify-pilot.py"))
    s["write"](out,pilot)
    print(json.dumps(pilot["summary"],indent=2))
    if not passed: raise ValueError("Behavioral recheck failed")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store",required=True,type=Path)
    p.add_argument("--source",type=Path,default=HERE/"pilot.json")
    p.add_argument("--output",type=Path,default=HERE/"results.json")
    a=p.parse_args()
    run(a.source,a.store,a.output)
