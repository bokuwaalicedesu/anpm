"""Compare the December 12 public request harness before and after calendar clause composition."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_ram import RamAdmissions
from moc_client import load_moc_runs
from unittest.mock import patch

SEED={"today":"a863395f9e76fe5e1dfaeee85d8ccc69a5973107f5994b33762350846760a57f",
      "tomorrow":"c82f85826067d8a4039a992eb583071157911cef3e9099364205d55428574e06"}
PERSONAL=Path.home()/".local/state/anpm/pathways"


def summary(run):
    native=run.get("native") or {}
    return {k:run.get(k) for k in ("id","prompt","instant","clock_source","variant","route","execution_route","answer","elapsed_ms","admission","subtasks","prompt_rows","decode_rows","ordinary_wall_ms","reason")} | {"teacher_id":native.get("id"),"finish_reason":native.get("finish_reason"),
        "teacher_calls":len(run.get("foreground_teacher_calls",[]))}


def grade(case,row,observed):
    vals=case["answers"]
    answered=row["answer"] or ""
    results=([line.partition(". ")[2] for line in answered.splitlines()] if row.get("subtasks") else [answered])
    return {"route_matches":observed==case["route"],"answer_matches":results==vals if vals else None}


def write(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")


def collect(module,arm):
    panel=json.loads((HERE/"panel.json").read_text())
    assert sha256((HERE/"panel.json").read_bytes()).hexdigest()==(HERE/"panel.sha256").read_text().split()[0]
    rows=[]
    for case in panel["cases"]:
        with TemporaryDirectory() as td:
            d=Path(td)
            for k in case["seed"]:
                f=SEED[k]+".apm"
                shutil.copyfile(PERSONAL/f,d/f)
            store=RamAdmissions(d)
            native=module.native_control
            prompts=[]
            def observed(*args,**kw):
                prompts.append(args[0])
                return native(*args,**kw)
            with patch.object(module,"native_control",side_effect=observed):
                r=summary(module.ask_moc(case["prompt"],instant=panel["instant"],default_zone=panel["timezone"],
                                   admissions_path=store,grounded=True,save=False))
            result=("local" if r["route"]=="moc" and not prompts else "mixed" if r.get("subtasks") and any(s["answered_by"]=="anpm" for s in r["subtasks"]) and prompts else "whole_teacher" if prompts==[case["prompt"]] else "other")
            item={"case":case["id"],"observed":result,"forwarded_prompts":prompts,"checkpoints_before":len(case["seed"]),
                "checkpoints_after":len(list(d.glob("*.apm"))),**r,**grade(case,r,result)}
            if case["id"]=="partial" and arm=="after":
                with patch.object(module,"native_control",side_effect=AssertionError("unexpected fallback on restart")):
                    again=module.ask_moc(case["prompt"],instant=panel["instant"],admissions_path=RamAdmissions(d),
                                         grounded=True,save=False)
                item["after_reopen"]=summary(again)
            rows.append(item)
            write(HERE/(arm+".json"),rows)
            print(arm,case["id"],result,r["elapsed_ms"],item["route_matches"],item["answer_matches"],flush=True)


def historical(module):
    ids={"c2db191587364bb3b830df55511eacd2","69d0efdd12b74dfcaf415705f7d31fee"}
    a=[r for r in load_moc_runs() if r["id"] in ids]
    if len(a)!=2:
        raise RuntimeError("Expected two original live calls")
    rows=[]
    for old in a:
        with patch.object(module,"native_control",side_effect=AssertionError("unexpected personal fallback")):
            new=module.ask_moc(old["prompt"],instant=old["instant"],default_zone=old["default_zone"],
                             admissions_path=RamAdmissions(PERSONAL),grounded=True,save=False)
        rows.append({"before":summary(old),"after":summary(new)})
    write(HERE/"personal.json",rows)

if __name__=="__main__":
    arg=ArgumentParser(description=__doc__);arg.add_argument("arm",choices=("before","after","personal"));a=arg.parse_args()
    if a.arm=="before":
        import moc_client_before as module
        assert sha256((HERE/"moc_client_before.py").read_bytes()).hexdigest()==(HERE/"harness-before.sha256").read_text().split()[0]
    else:
        import moc_client as module
    if a.arm=="personal":
        historical(module)
    else:
        collect(module,a.arm)
