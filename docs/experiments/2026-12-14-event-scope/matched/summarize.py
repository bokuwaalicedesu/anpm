from pathlib import Path
import json
D=Path(__file__).resolve().parent
def load(path):return json.loads(path.read_bytes())
def measured(mode,key):
    path=D/mode/(key+".json")
    if not path.exists():return None
    raw=load(path); obs=raw["samples"][1:]; elt=obs[-1]
    assert obs and all(x["answer"]==elt["answer"] for x in obs)
    return dict(route=elt["route"],kind=(elt.get("binding") or {}).get("outcome"),median_ms=raw["median_ms"],sample_count=len(obs),answer=elt["answer"],prompt_positions=elt["prompt"],decode_positions=elt["decode"],cached=elt["cache"])
out={k:dict(prompt=p,inkling=measured("bypass",k),anpm=measured("offline",k),fallback=measured("fallback",k))
     for k,p in load(D/"cases.json").items()}
for k,row in out.items():
    assert row["inkling"] and row["anpm"] and (row['anpm']['route']=='moc' or row['fallback'])
    print(k,row['anpm']['kind'],row['anpm']['answer'],round(row['anpm']['median_ms'],3),row['inkling']['answer'])
(D/"timing.json").write_text(json.dumps(out,indent=2)+"\n")
