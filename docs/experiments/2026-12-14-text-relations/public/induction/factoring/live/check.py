"""Probe the full ordinary app offline on the frozen combinations and safeguards."""

import os,sys,gzip,json,tempfile,subprocess
from statistics import median
from pathlib import Path
from release import SHADOW,HERE,files,c,sha,save_report

def main():
    freeze=c.read(HERE/"nomination.json")
    assert files(SHADOW)==freeze["pre"]|freeze["diff"]
    assert sha(Path(c.__file__))==freeze["code_sha256"]
    doc=c.read(HERE.parent/"cases.json")
    inputs=[dict(prompt=k) for k in (*doc["positive"],*doc["negative"],*doc["other_held"])]
    panel=HERE/"panel.json"
    if not panel.exists():save_report(panel,inputs)
    assert inputs==c.read(panel)
    results=HERE/"offline.json.gz"
    if not results.exists():
        env=dict(os.environ,PARENT_NET=os.readlink('/proc/self/ns/net'),ANPM_SLEEP_GENERATIONS="off")
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'reports.json'
            subprocess.run(["unshare","-Urn","--",sys.executable,"scripts/probe-phase3-batch.py",
                            panel,SHADOW,path],env=env,check=True)
            results.write_bytes(gzip.compress(path.read_bytes()))
    out=json.loads(gzip.decompress(results.read_bytes()))
    assert not out["socket_attempts"] and out["panel_sha256"]==sha(panel) and out["store"]==str(SHADOW)
    assert [r["case"] for r in out["rows"]]==inputs
    correct=0
    declined=0
    times=[]
    for r in out["rows"]:
        q=r["case"]["prompt"]
        assert not (r["prompt_rows"] or r["decode_rows"])
        if q in doc["positive"]:
            assert r["status"]=="local" and r["answer"]==doc["positive"][q]["expected"]
            stage, = [s['details'] for s in r["stages"] if s["name"]=="three_port_expression"]
            for name,v in zip("abc",(13,8,7)):
                role=stage["roles"][name]
                assert int(q[role["start"]:role["end"]])==role["value"]==v
            if not doc["positive"][q]["prior"]:
                assert stage.get("grounds")
                times.append(r["ms"])
            correct+=1
        else:
            assert r["status"]=="deferred" and not r["answer"],q
            declined+=1
    assert correct==72 and declined==393 and len(times)==67
    native=[c.read(p)['native'] for p in (HERE/"evidence").glob('*/*.json')]
    seen={row['id'] for row in native}
    assert len(seen)==len(native)==8
    assert seen=={uid for v in freeze["approval"]["checks"].values() for uid in v}
    counts={tag:sum(x[tag] for x in native) for tag in ["prompt_rows","decode_rows"]}
    for p in (HERE.parents[1]/"acquisition.json",HERE.parents[1]/"coaching/acquisition.json"):
        assert not seen&c.read(p)["native"].keys()
    payload=dict(correct=correct,controls_deferred=declined,composed=len(times),median_composed_ms=median(times),
        evidence=dict(native_calls=len(native),positions=sum(counts.values()),ids=sorted(seen),**counts),
        teacher_attempts=0,offline_positions=0,sha256=sha(results),panel=sha(panel))
    path=HERE/"checks.json"
    if path.exists():assert c.read(path)==payload
    else:save_report(path,payload)
    print(payload)

if __name__=="__main__":main()
