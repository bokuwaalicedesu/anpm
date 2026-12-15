"""Measure disconnected transfer to changed amounts and rejection of altered assumptions."""
from release import HERE,CANDIDATE,digest,files,read
from moc_three_port_calculus import substitute
from inkling import save_report
from statistics import median
from pathlib import Path
import os,sys,subprocess

NUMBERS=((7,2,3),(2,7,3),(8,8,6),(6,5,1),(3,11,5),(103,32,11))

def generate():
    batch=[]
    for mode in ("public","cost"):
        one,= (HERE/mode/"evidence").glob("*/*/lesson.json")
        for idx,branch in enumerate(read(one)["frames"]):
            q=branch["prompt"]
            plus=idx==(1 if mode=="cost" else 0)
            for a,b,t in NUMBERS:
                prompt=substitute(q,(a,b,t))
                # Count positions reached by each runner, or sums saved. Use two
                # separately accumulated quantities. Never call the learned program.
                left=sum([a]*t)
                right=sum([b]*t)
                y=(left+right) if plus else max(left,right)-min(left,right)
                base="mile" if mode=="public" else "dollar"
                unit=base if y==1 else base+"s"
                batch.append(dict(mode=mode,prompt=prompt,expected=f"{y} {unit}",values=[a,b,t]))
            changes = [
                ("same spot", "different starting points"),
                ("runs at 4","starts later and runs at 4"),
                ("5 miles per hour","5 miles per day"),
                (branch["condition"],"undisclosed directions"),
            ] if mode=="public" else [
                ("3 dollars per week","3 dollars per month"),
                ("Dan saves","Dan might save"),
                ("4 weeks","4 weeks after unknown fees"),
                ("Eva saves","Eva spends"),
            ]
            for old,new in changes:
                assert q.count(old)==1
                batch.append(dict(mode=mode,prompt=q.replace(old,new),expected=None))
    batch.append(dict(mode="energy",prompt=read(HERE/"energy/worker.json")["prompt"],expected=None))
    return batch

def write(path,obj):
    if path.is_file():assert read(path)==obj
    else:save_report(path,obj)

def main():
    manifest=read(HERE/'nomination.json')
    assert files(CANDIDATE)==manifest['pre']|manifest['diff']
    assert {p.name:digest(p) for p in Path("scripts").glob("moc_three_port_*.py")}==manifest['code']
    batch=generate()
    panel=HERE/'quantities.json'
    write(panel,batch)
    path=HERE/'offline.json'
    if not path.exists():
        env=dict(os.environ,PARENT_NET=os.readlink("/proc/self/ns/net"),ANPM_SLEEP_GENERATIONS="off")
        subprocess.run(["unshare","-Urn","--",sys.executable,"scripts/probe-phase3-batch.py",
                        panel, CANDIDATE,path],env=env,check=True)
    saved=read(path)
    assert digest(panel)==saved["panel_sha256"] and not saved["socket_attempts"]
    rows=saved["rows"]
    assert batch==[v["case"] for v in rows]
    times={k:[] for k in ("public","cost")}
    protected={k:0 for k in times}
    for i,v in enumerate(rows):
        assert not (v["prompt_rows"] or v["decode_rows"])
        p=v["case"]
        assert v["answer"]==p["expected"],(i,v["answer"],p)
        if p["expected"] is None:
            assert v["status"]=="deferred"
            if p["mode"]!="energy":protected[p["mode"]]+=1
        else:
            assert v["status"]=="local"
            st,=[s for s in v["stages"] if s["name"]=="three_port_expression"]
            for tag,expected in zip("abc",p["values"]):
                role=st["details"]["roles"][tag]
                assert role["value"]==int(p["prompt"][role["start"]:role["end"]])==expected
            times[p["mode"]].append(v["ms"])
    assert sum(map(len,times.values()))==24 and sum(protected.values())==16
    result=dict(correct=24,controls_deferred=16,energy="deferred",teacher_calls=0,positions=0,
                panel_sha256=digest(panel),snapshot_sha256=digest(HERE/'nomination.json'),
                receipt_sha256=digest(path),median_local_ms={k:median(v) for k,v in times.items()},
                per_domain={k:dict(correct=len(v),controls_deferred=protected[k]) for k,v in times.items()})
    write(HERE/'checks.json',result)
    print(result)


if __name__=="__main__":main()
