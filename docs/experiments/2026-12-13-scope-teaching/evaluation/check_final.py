"""Compare the final growing ANPM with the measured scope-only release, without altering prior scores."""
from collections import Counter
from hashlib import sha256
import json
from publish import HERE, STUDY, grade, write

def main():
    groups, changed = {}, []
    for path in (HERE,HERE/"confirmation"):
        def read(name):return json.loads((path/(name+".json")).read_bytes())
        original, final = read("after"),read("final-guard-smoke" if (path/"final-guard-smoke.json").is_file() else "final-smoke")
        assert not final["attempted_connections"] and final["source_sha256"]==original["source_sha256"]==sha256((path/"panel.json").read_bytes()).hexdigest()
        release={row["id"]:row for row in original["results"]}
        live={row["id"]:row for row in final["results"]}
        expected = read("oracle")
        for c in read("panel"):
            key = c["id"]
            old, new = release[key], live[key]
            prev,cur=(grade(key,r,expected[key]) for r in (old,new))
            groups.setdefault(c["group"],Counter())[cur]+=1
            if (old["route"],prev,old["answer"])!=(new["route"],cur,new["answer"]):
                changed.append(dict(id=key,before=dict(route=old["route"],grade=prev,answer=old["answer"]),
                                    final=dict(route=new["route"],grade=cur,answer=new["answer"])))
    summary=dict(scope_cases=60,changes=changed,groups=groups,incorrect=sum(counts.get("Incorrect answer",0)+counts.get("Execution error",0)+counts.get("Unexpected teacher use",0) for counts in groups.values()))
    write(HERE/"final-smoke-grades.json",summary)
    p=STUDY/"desktop-study.json";manifest=json.loads(p.read_bytes())
    label="Regression after continued training"
    manifest["metrics"]=[m for m in manifest["metrics"] if m["label"]!=label]
    manifest["metrics"].append(dict(label=label,value=f"{60-len(changed)}/60 identical",scope="12 earlier positives, 16 earlier controls, 12 new positives, 12 new controls and 8 secondary cases. Compares routes, numerical answers and grades after the next corpus batches."))
    for f in ("evaluation/final-smoke.json","evaluation/confirmation/final-smoke.json","evaluation/final-smoke-grades.json"):
        if f not in manifest["sources"]: manifest["sources"].append(f)
    for path in (HERE/"final-guard-smoke.json", HERE/"confirmation/final-guard-smoke.json"):
        if path.is_file() and str(path.relative_to(STUDY)) not in manifest["sources"]:manifest["sources"].append(str(path.relative_to(STUDY)))
    write(p,manifest)
    print(json.dumps(summary,ensure_ascii=False))
if __name__=="__main__":main()
