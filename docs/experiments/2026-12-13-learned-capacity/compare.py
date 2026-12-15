"""Warm the bypass once and measure the second completion on each identical question."""
import argparse
from datetime import datetime,timezone
import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch
from moc_client import ask_moc,native_control
from moc_admission import ram_admission_store


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("out",type=Path)
    parser.add_argument("store",type=Path)
    parser.add_argument("--case",type=int,choices=[0,1,2])
    parser.add_argument("--budget",type=int,default=1400)
    args=parser.parse_args()
    root=Path(__file__).parent
    cases=json.loads((root/"panel.json").read_bytes())["positive"][:3]
    if args.case is not None:
        cases=cases[args.case:args.case+1]
    os.environ.update(ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="off")
    store=ram_admission_store(args.store)
    rows=[]
    for q,state,gap in cases:
        record=dict(prompt=q,state=state,gap=gap)
        for key in ("bypass_prime","bypass_measured"):
            start=perf_counter()
            res=native_control(q,datetime.now(timezone.utc),general_text=True,max_tokens=args.budget)
            record[key]={k:res[k] for k in ("id","prompt_rows","decode_rows","answer","finish_reason","elapsed_ms","engine_timings")}
            record[key]["wall_ms"]=(perf_counter()-start)*1000
        with patch("moc_client.native_control",side_effect=AssertionError("Teacher was called")):
            hit=ask_moc(q,admissions_path=store,grounded=True,save=False)
            timings=[]
            for _ in range(30):
                run=ask_moc(q,admissions_path=store,grounded=True,save=False)
                timings.append(run["elapsed_ms"])
                assert run['prompt_rows']==run['decode_rows']==0 and run['route']=='moc'
        record.update(anpm=hit,anpm_ms=timings,anpm_median_ms=median(timings))
        rows.append(record)
        args.out.write_text(json.dumps(rows,indent=2,ensure_ascii=False))
        print(q,record['bypass_measured']['wall_ms'],median(timings),flush=True)


if __name__=="__main__":
    main()
