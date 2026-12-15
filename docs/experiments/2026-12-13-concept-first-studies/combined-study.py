"""Teach real components to a single growing ANPM, then score independently in a new process."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import patch

from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_conversation import InventoryConversation
from moc_ram_guard import require_headroom
from moc_router_cycle import _save

BASE=Path(__file__).resolve().parent
def read(path):
    return json.loads(path.read_bytes())


def course(store, destination, group):
    studies=BASE.parent
    if group=="goods":
        lessons=read(studies/"2026-12-13-goods-apps"/"panel.json")["lessons"]
    elif group=="food":
        lessons=read(studies/"2026-12-13-food-science"/"curriculum-prompts.json")
    else:
        lessons=[read(studies/"2026-12-13-learned-capacity"/"panel.json")["train"]]
    require_headroom()
    for i, prompt in enumerate(lessons, 1):
        file=destination / f"{group}-{i}.json"
        if file.exists():
            old=read(file)
            if old["prompt"]==prompt and old["admission"]["decision"] in ("admitted","hit","confirmed"):
                continue
            raise RuntimeError("Preserve earlier run and choose another output path for a retry")
        require_headroom()
        run=ask_moc(prompt,admissions_path=store,save=False,grounded=True,general_max_tokens=1800)
        _save(file,run)
        print(group,i,run.get("variant"),run.get("route"),run.get("admission",{}).get("decision"),flush=True)


def score(store, destination, groups=("capacity","goods","food")):
    payload=(BASE/"independent.json").read_bytes()
    assert hashlib.sha256(payload).hexdigest()==(BASE/"independent.sha256").read_text().split()[0]
    panel=json.loads(payload)
    scores=[]
    for category in groups:
        for i,case in enumerate(panel[category],1):
            row=dict(category=category,prompt=case["prompt"],expected=case["expected"])
            teacher=0
            def blocked(*_args,**_kw):
                nonlocal teacher
                teacher+=1
                raise AssertionError("Teacher needed")
            with patch("moc_client.native_control",blocked):
                try:
                    run=ask_moc(case["prompt"],admissions_path=store,grounded=True,save=False,
                                conversation=InventoryConversation())
                    _save(destination/f"{category}-{i}.json",run)
                    row.update(route=run["route"],elapsed_ms=run["elapsed_ms"],
                               positions=run["prompt_rows"]+run["decode_rows"],answer=run["answer"])
                    if category=="goods" and run["route"]=="moc" and run["variant"]=="goods_app":
                        # This source is emitted by the restricted IR compiler. Never execute free-form teacher text.
                        assets=destination/"assets"
                        assets.mkdir(exist_ok=True)
                        source=assets/f"goods-{i}.py"
                        source.write_text(run["goods_app"]["source"])
                        obs=subprocess.run([sys.executable,"-I","-S",str(source),*case["args"]],
                                          capture_output=True,text=True,timeout=3,check=False)
                        vals=[int(n) for n in re.findall(r"\b\d+\b",obs.stdout)]
                        row.update(stdout=obs.stdout,exit=obs.returncode,
                                   grade="pass" if obs.returncode==0 and vals==case["expected"] else "fail")
                    elif category=="capacity" and i<=2:
                        trace=run.get("capacity_comparison") or {}
                        row["grade"]="pass" if (trace.get("result")==("SHORTAGE","SPARE")[i-1]
                                       and str(trace.get("gap","")).split()[:1]==[("9","44")[i-1]]) else "fail"
                    elif category=="food" and i<=2:
                        text=run["answer"].casefold()
                        words=("bread","starch","sugar","small intestine") if i==1 else ("yogurt","calcium","bone")
                        row["grade"]="pass" if all(w in text for w in words) and run["variant"]=="food_science" else "fail"
                    else:
                        row["grade"]="inspect"
                except AssertionError:
                    if not teacher:
                        raise
                    row.update(route="defer",grade="correct deferral" if category in ("capacity","food") and i==3 else "no local answer")
            row["attempted_teacher_calls"]=teacher
            scores.append(row)
            print(category,i,row["grade"],flush=True)
    _save(destination/"scores.json",scores)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("teach","score"))
    p.add_argument("store",type=Path)
    p.add_argument("destination",type=Path)
    p.add_argument("--group",choices=("capacity","goods","food"))
    p.add_argument("--groups",nargs="+",choices=("capacity","goods","food"),default=["capacity","goods","food"])
    a=p.parse_args()
    os.environ["ANPM_ROUTER_TEACHING"]="manual" if a.mode=="teach" else "off"
    a.destination.mkdir(exist_ok=(a.mode=="teach"),parents=True)
    store=ram_admission_store(a.store)
    if a.mode=="score":
        score(store,a.destination,a.groups)
    else:
        if a.group is None: p.error("teaching needs --group")
        course(store,a.destination,a.group)

if __name__=="__main__": main()
