"""Score a sealed retail clause reader against separate pre-frozen replications."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from shutil import copyfile
from statistics import median

from moc_context_retail_grade import grade
from moc_curriculum import write_durable
from moc_ram import RamAdmissions
from moc_retail_phrasing import PhrasingModel, RetailContextModel
from moc_retail_subcall import parent_for,prepare,reviewed_trial


ROOT=Path(__file__).resolve().parents[1]
STUDY=ROOT/"docs/experiments/2026-12-07-context-composition"
DATA=ROOT/"benchmarks/context-roots"
SEALS={"retail-holdout-v2":"37e69187734f0703b91df8c618b6ae7ee9dcc8f28d5ec7ccc9318b5acc69a771",
       "replication-v1":"c8329818a5373e816ba846bef4462dbd77527ff7dc937e911cc483b2509f2739",
       "transfer-v1":"bd398cd6a8210e993f8f46ba29e8f4851a305288f5451501317afe71597d8991"}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def parent(checkpoint):
    return {**parent_for(checkpoint),"clause_reader":digest(ROOT/"scripts/moc_retail_phrasing.py")}


def rows_for(cases,model,store,caller):
    rows=[]
    for c in cases:
        out=reviewed_trial(c["prompt"],model,store,caller)
        score=grade(c,served=out["served"],binding=out["bindings"],answer=out["answer"])
        rows.append(dict(id=c["id"],family=c["family"],prompt=c["prompt"],expected=c["expected"],grade=score,**out))
    counts=Counter(r["grade"]["outcome"] for r in rows)
    eligible=sum(c["expected"] is not None for c in cases)
    return dict(summary=dict(correct_serves=counts["correct_serve"],eligible=eligible,
                    wrong_acceptances=counts["wrong_accept"],guards=len(cases)-eligible,
                    correct_deferrals=counts["correct_deferral"],missed_supported=counts["missed_supported"],
                    median_gate_ms=median(r["elapsed_ms"] for r in rows)),rows=rows)


def main():
    out=STUDY/"phrasing"
    if (out/"evaluation.json").exists():
        raise ValueError("The first score is already recorded")
    sources=json.loads((out/"seal.json").read_bytes())["files"]
    if any(digest(ROOT/path)!=sha for path,sha in sources.items()):
        raise ValueError("Frozen candidate changed")
    for name,expected in SEALS.items():
        if digest(DATA/(name+".json"))!=expected:
            raise ValueError("Replication fixture changed")
    checkpoint=STUDY/"retail/retail.bin"
    prior_directory=STUDY/"retail/graph-store"
    first=json.loads((STUDY/"retail/evaluation.json").read_bytes())
    graph_dir=out/"graph-store"
    graph_dir.mkdir(exist_ok=True)
    for name,sha in first["numerical_checkpoints"].items():
        source=prior_directory/name
        if digest(source)!=sha:
            raise ValueError("Numerical graph changed")
        local=graph_dir/name
        if not local.exists():
            copyfile(source,local)
        if digest(local)!=sha:
            raise ValueError("Unmatched local numerical graph")
    store=RamAdmissions(graph_dir)
    orig=RetailContextModel.load(checkpoint)
    old_store=RamAdmissions(prior_directory)
    new_parent=parent(checkpoint)
    if not prepare(store,new_parent):
        raise ValueError("Missing numerical graph")
    cases=run_path(str(ROOT/"scripts/evaluate-context-retail.py"))["panels"]()
    cases["first"]=cases.pop("fresh")
    cases["new"]=json.loads((DATA/"retail-holdout-v2.json").read_bytes())["cases"]
    cases["replication"]=json.loads((DATA/"replication-v1.json").read_bytes())["cases"]
    cases["deployment"]=[dict(id=r["id"],family="transfer",prompt=r["prompt"],expected=(
        dict(base="80",rate="25",unit="dollars",operation="remaining",amount=r["expected"]) if r["expected"] else None))
        for r in json.loads((DATA/"transfer-v1.json").read_bytes())["retail"]]
    report={"seal_sha256":digest(out/"seal.json"),"panel_hashes":SEALS,"panels":{}}
    for name, panel in cases.items():
        report["panels"][name]={"arms":{
            "scope":rows_for(panel,orig,old_store,parent_for(checkpoint)),
            "phrasing":rows_for(panel,PhrasingModel(orig),store,new_parent)}}
    write_durable(out/"evaluation.json",report)


if __name__=="__main__":
    main()
