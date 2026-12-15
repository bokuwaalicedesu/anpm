"""Measure disconnected transfer to changed amounts and rejection of altered assumptions."""
from release_alias import HERE,CANDIDATE,digest,files,read
from moc_rate_alias import change as substitute, shape
from draft import CASES
from inkling import save_report
from statistics import median
from pathlib import Path
import os,sys,subprocess

NUMBERS=((7,2,3),(2,7,3),(8,8,6),(6,5,1),(3,11,5),(103,32,11))

def generate():
    batch=[]
    for name,q in CASES.items():
        for a,b,c in NUMBERS:
            prompt=substitute(q,(a,b,c))
            # Positions on a number line with the second moving in either direction.
            second = -1 if name in ("D01","D02") else 1
            y=abs(sum([a]*c) - second * sum([b]*c))
            unit="mile" if name in ("D01","D03") else "kilometer"
            if y!=1:unit+="s"
            batch.append(dict(mode=name,prompt=prompt,expected=f"{y} {unit}",values=[a,b,c]))
        ports = shape(q)[1]
        controls=[
            q.replace("hours","minutes"),
            "One of them started later. "+q,
            "Their directions changed partway. "+q,
            q[:ports[1]["start"]]+"an unspecified quantity of "+q[ports[1]["end"]:],
        ]
        for prompt in controls:
            assert prompt!=q
            batch.append(dict(mode=name,prompt=prompt,expected=None))
    return batch


def write(path,obj):
    if path.is_file():assert read(path)==obj
    else:save_report(path,obj)

def main():
    manifest=read(HERE/'nomination.json')
    assert files(CANDIDATE)==manifest['pre']|manifest['diff']
    assert {name:digest(Path("scripts")/name) for name in manifest["code"]}==manifest['code']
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
    times={k:[] for k in CASES}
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
    result=dict(correct=24,controls_deferred=16,teacher_calls=0,positions=0,
                panel_sha256=digest(panel),snapshot_sha256=digest(HERE/'nomination.json'),
                receipt_sha256=digest(path),median_local_ms={k:median(v) for k,v in times.items()},
                per_domain={k:dict(correct=len(v),controls_deferred=protected[k]) for k,v in times.items()})
    write(HERE/'checks.json',result)
    print(result)


if __name__=="__main__":main()
