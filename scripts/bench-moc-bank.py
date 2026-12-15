"""Vary real teaching records with fixed recognition weights; time the same known path."""
import argparse
import datetime as dt
import hashlib
import json
import math
import statistics
from pathlib import Path
from time import perf_counter_ns

from moc_core import CalendarMoC

ROOT = Path(__file__).resolve().parents[1]


def quantiles(values):
    ordered = sorted(values)
    return {"median":statistics.median(ordered), "p95":ordered[math.ceil(.95*len(ordered))-1]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output",type=Path,required=True)
    args = ap.parse_args()
    bank_file = ROOT/"benchmarks/moc-calendar-bank-v1.json"
    blob = bank_file.read_bytes()
    bank = CalendarMoC.from_artifact(json.loads(blob))
    training = bank.rows
    prompt = training[0]["text"]
    instant = dt.datetime.fromisoformat("2026-12-31T15:30:00+00:00")
    records=[]
    for count in (1,16,32,64,80,96):
        start=perf_counter_ns()
        instance=CalendarMoC(predictor=bank.predictor, training_data=training[:count])
        setup_us=(perf_counter_ns()-start)/1000
        instance.run(prompt, instant)
        planner, total=[],[]
        for _ in range(150):
            before=perf_counter_ns()
            r=instance.run(prompt,instant)
            total.append((perf_counter_ns()-before)/1000)
            if not r["accepted"]:
                raise AssertionError(r["reason"])
            planner.append(next(s["elapsed_us"] for s in r["stages"] if s["name"]=="plan"))
        records.append({"training_rows":count,"primitives":len(instance.primitives),
                        "programs":len(instance.programs),"junctions":len(instance.junctions),
                        "graph_json_bytes":instance.graph_bytes,
                        "artifact_with_examples_json_bytes":instance.manifest()["artifact_bytes"],
                        "compile_us_excluding_router":setup_us,"plan_us":quantiles(planner),
                        "whole_route_us":quantiles(total),"answer":r["answer"]})
    report = {"source_bank_sha256":hashlib.sha256(blob).hexdigest(),
              "method":"Post-primary diagnostic. Prefixes of the real supervised corpus in original order; same fixed fitted router for all subsets. 150 timed queries per subset after one warmup on the same first teaching prompt. Includes Python trace construction. No held-out claim and at most five different primitive types.",
              "probe":prompt,"instant":instant.isoformat(),"results":records}
    with args.output.open("x",encoding="utf-8") as out:
        json.dump(report,out,indent=2)
        out.write("\n")
    print(json.dumps(records[-1]))


if __name__=="__main__":
    main()
