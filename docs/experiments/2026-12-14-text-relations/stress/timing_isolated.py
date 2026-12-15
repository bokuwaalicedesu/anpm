"""Matched timings at the application boundary. Supply --bypass expressly for native runs."""
import argparse
from statistics import median
from tempfile import TemporaryDirectory
from decimal import Decimal
from pathlib import Path
from time import perf_counter_ns
import re
import os
import shutil
import json
from common import D, SHA, panel, personal, new_path, guard, inventory, save, code, chat, matches_projection

def cases():
    selected = {}
    for k,text,answer,idx in [
        ("passive","Who lost the tennis match?\nVera was beaten by Imani in the tennis match.","Vera",0),
        ("source","Who sent the file?\nVera got the file from Imani.","Imani",1)]:
        start=text.index(answer)
        selected[k]=dict(id=k,domain=k,kind='positive',prompt=text,
                         expected=dict(answer=answer,index=idx,span=[start,start+len(answer)]))
    return selected


def native(path):
    from moc_client import clock_value,native_control
    for domain,case in cases().items():
        rows=[]
        for i in range(2):
            t=perf_counter_ns()
            result=native_control(case["prompt"],clock_value(None),general_text=True)
            took=perf_counter_ns()-t
            assert result["route"]=="inkling" and result['mode']=="control"
            item=dict(label="warm-up" if i==0 else "measured bypass",wall_ms=took/1e6,run=result)
            save(path/(domain+str(i)+".json"),item)
            rows.append(item)
        save(path/(domain+".json"),dict(case=case,rows=rows))
        print(domain,[v["wall_ms"] for v in rows],rows[1]["run"]["answer"])

def offline(path,source):
    from moc_ram import RamAdmissions
    with TemporaryDirectory() as tmp:
        target=Path(tmp)/"snapshot"
        shutil.copytree(source,target)
        os.environ["ANPM_CHECKPOINT_DIR"]=str(target)
        before=inventory(target)
        assert before
        store=RamAdmissions(target)
        save(path/"inventory.json",before)
        for domain,case in cases().items():
            rows=[]
            for i in range(6):
                t=perf_counter_ns()
                result=chat(case["prompt"],store)
                took=perf_counter_ns()-t
                ok=matches_projection(case,result.get('projection')) and result['answer']==case["expected"]["answer"]
                rows.append(dict(label="warm-up" if i==0 else f"repeat {i}",wall_ms=took/1e6,
                                 correct=ok,run=result))
            save(path/(domain+".json"),dict(case=case,rows=rows,median_ms=median(r["wall_ms"] for r in rows[1:])))
            print(domain,[v["wall_ms"] for v in rows],rows[1]["run"].get("answer"))
        assert inventory(target)==before

def summarize(local,teacher,path):
    summary={}
    for domain,case in cases().items():
        row1=json.loads((local/(domain+".json")).read_bytes())
        row2=json.loads((teacher/(domain+".json")).read_bytes())
        assert row1["case"]==row2["case"]==case
        local_runs=row1["rows"]
        native_runs=row2["rows"]
        assert len(local_runs)==6 and len(native_runs)==2
        assert row1["median_ms"]==median(x["wall_ms"] for x in local_runs[1:])
        assert all(x["correct"] for x in local_runs)
        for x in native_runs:
            n=x["run"]
            assert n["route"]=="inkling" and n["prompt"]==case["prompt"] and n["finish_reason"]=="eos"
        result=native_runs[1]["run"]
        answer=result["answer"].replace('*','').strip()
        goal=case["expected"]["answer"]
        # Full visible agreement, or subject plus verified role. Flag any longer
        # constructions for manual review instead of accepting a mentioned name.
        action={"passive":"lost the tennis match","source":"sent the file"}[domain]
        correct=bool(re.fullmatch(re.escape(goal)+r"( "+action+r")?[.!]?",answer))
        summary[domain]=dict(prompt=case["prompt"],target=goal,source_span=case["expected"]["span"],
                             inkling_ms=native_runs[1]["wall_ms"],anpm_median_ms=row1["median_ms"],
                             prompt_positions=result["prompt_rows"],decode_positions=result["decode_rows"],
                             inkling_answer=result["answer"],anpm_answer=local_runs[1]["run"]["answer"],
                             cached_positions=result["engine_timings"]["cache_n"],anpm_positions=0,
                             correct=correct,needs_manual_review=not correct)
    save(path,summary)
    print(json.dumps(summary,indent=2))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--store',type=Path,default=personal)
    parser.add_argument('--tag',required=True)
    route=parser.add_mutually_exclusive_group()
    route.add_argument('--bypass',action='store_true')
    route.add_argument('--combine',nargs=2,metavar=('LOCAL','NATIVE'))
    a=parser.parse_args()
    target=new_path(a.tag)
    if a.combine:
        summarize(*(new_path(p) for p in a.combine),target.with_suffix('.json'))
    else:
        contacts=guard(target,a.bypass)
        if a.bypass:
            native(target)
        else:
            offline(target,a.store)
            assert not contacts
        save(target/"protocol.json",dict(timing_only_panel=True,cases=cases(),route="bypass" if a.bypass else "offline",
            network_attempts=contacts,code=code(),store=None if a.bypass else str(a.store)))
