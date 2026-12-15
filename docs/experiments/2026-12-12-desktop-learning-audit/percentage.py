"""Compare cold admission, changed inputs, and reuse of the actual personal percentage pathway."""
from argparse import ArgumentParser
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/"scripts"))

from moc_client import ask_moc
from moc_ram import RamAdmissions
from moc_percentage import bind,contract
from moc_teacher_graph import POLICY, SCHEMA

EXACT="what is 10%  of 200"
TESTS=[(EXACT,"20"),("Find 12.5 percent of 64","8"),("Compute 125% of 40","50"),
       ("What is 7.5% of 240 litres?","18 litres"),("Calculate 0% of 85","0")]
BAD=["What is 10% of?", "What is 10% of 200 minus 3?", "What is 10% of 20 or 40?", "What is 10% of 30 tomorrow?"]


def describe(r):
    return {k:r.get(k) for k in ("prompt","id","route","elapsed_ms","answer","admission","compiled_graph",
           "bindings","prompt_rows","decode_rows","candidate_program","program","native","observed_route") if k!="native"} | {
           "finish_reason":(r.get("native") or {}).get("finish_reason")}


def run(output,personal):
    output.mkdir(parents=True,exist_ok=True)
    rows=[]
    def persist():
        (output/"percentage-results.json").write_text(json.dumps(rows,indent=2,ensure_ascii=False)+"\n")
    with TemporaryDirectory() as td:
        empty=Path(td)/"learned"
        for i,(text,want) in enumerate([TESTS[0]]+TESTS):
            # A new RamAdmissions object exercises SSD recovery before each request after admission.
            x=describe(ask_moc(text,admissions_path=RamAdmissions(empty),save=False,grounded=True))
            rows.append(dict(mode="empty" if i==0 else "reopened",**x))
            persist()
            if i==0:
                assert x["route"]=="inkling" and x["admission"]["decision"]=="admitted",x
            else:
                assert x["route"]=="moc" and x["prompt_rows"]==x["decode_rows"]==0 and x["answer"].startswith(want+"."),x
        assert all(bind(p) is None for p in BAD)
        if personal:
            store=RamAdmissions(Path.home()/".local/state/anpm/pathways")
            context={**contract(bind(EXACT)),"policy":POLICY,"graph_schema":SCHEMA}
            existing=store.lookup(context)
            for text,want in TESTS[:2]:
                x=describe(ask_moc(text,admissions_path=store,save=False,grounded=True))
                rows.append(dict(mode="personal",previous_teacher=(existing or {}).get("provenance",{}).get("teacher_request_id"),**x))
                persist()
                assert x["route"]=="moc" and x["answer"].startswith(want+"."),x

if __name__=="__main__":
    cli=ArgumentParser(description=__doc__);cli.add_argument("--output",type=Path,required=True);cli.add_argument("--personal",action="store_true")
    a=cli.parse_args();run(a.output,a.personal)
