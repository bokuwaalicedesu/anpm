"""Independent numerical check across the entire published integer interval, outside either teacher process."""
import argparse
import json
from pathlib import Path
from moc_admission import ram_admission_store
from moc_induced_program import describe,evaluate
from moc_induced_teaching import FOLDER
from snapshot import dump

if __name__=="__main__":
    cli=argparse.ArgumentParser();cli.add_argument("store",type=Path);cli.add_argument("out",type=Path)
    cli.add_argument("--corpus",required=True,choices=("main","independent"));a=cli.parse_args()
    word,factor=("tessel",7) if a.corpus=="main" else ("glintroll",4)
    entries=json.loads((a.store/FOLDER/"catalog.json").read_bytes())["records"]
    graph,source=next((key,row) for key,row in entries.items() if word in row["aliases"])
    raw=ram_admission_store(a.store).lookup_execution_id(graph)["program"]
    assert raw[0]==source["source_id"]
    program=bytes.fromhex(raw[1]);low,high=source["domain"]
    checks=[dict(input=n,oracle=n*factor,actual=evaluate(program,n)) for n in range(low,high+1)]
    bounds=[]
    for point in (-1,0,high+1,0.5,True):
        try:
            value=evaluate(program,point)
            bounds.append(dict(input=point,rejected=False,output=value))
        except ValueError as exc:
            bounds.append(dict(input=point,rejected=True,reason=str(exc)))
    dump(a.out,dict(procedure="Exhaustive comparison with the stipulated per-container quantity. Supplemental to the frozen prompt panel.",
         corpus=a.corpus,graph_id=graph,compiled=describe(program),bytes=program.hex(),
         numerical_success=sum(x["actual"]==x["oracle"] for x in checks),numerical_total=len(checks),
         valid_domain=checks,outside_domain=bounds))
