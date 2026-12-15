"""Check actual reuse for the same independent calculations in two legal execution orders."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from moc_curriculum import write_durable
from moc_dendrite_numeric import NumericalRequest, discover_numeric


EVAL=run_path(str(Path(__file__).with_name("audit-discovered-dendrites.py")))
N=101
PRODUCER="increased_final"
USD=("87","12.5","dollars")
SAME_WORK=[(name,*USD) for name in (PRODUCER,"discount","amount_lost")]
SCENARIOS={
    "producer_first":SAME_WORK,
    "producer_last":SAME_WORK[1:]+SAME_WORK[:1],
    "changed_base":[SAME_WORK[0],("discount","88","12.5","dollars")],
    "changed_rate":[SAME_WORK[0],("discount","87","25","dollars")],
    "changed_unit":[(PRODUCER,"87","12.5","litres"),("discount",*USD)],
    "coincident_amount":[(PRODUCER,"120","25","dollars"),("discount","60","50","dollars")],
}


def trial(store, records, workload):
    start=perf_counter_ns()
    request=NumericalRequest(store)
    after_open=perf_counter_ns()
    calls=[]
    for name,base,rate,unit in workload:
        result=request.evaluate(records[name]["contract"],dict(base=base,parameter=rate,rate=rate,unit=unit))
        calls.append(result)
    finish=perf_counter_ns()
    observed=[]
    for (name,base,rate,unit),call in zip(workload,calls,strict=True):
        g=records[name]["graph"]
        expected=EVAL["val"](g["nodes"],g["output"],base=base,rate=rate)
        if expected!=call["value"]:
            raise ValueError("Executed workload changes result")
        observed.append(dict(operation=name,base=base,rate=rate,unit=unit,result=str(call["value"]),
                             checked=str(expected),arithmetic_nodes=call["operations"],reused=call["reused"]))
    return dict(total_us=(finish-start)/1000, execution_us=(finish-after_open)/1000,calls=observed)


def benchmark(repeats):
    fixture,records=EVAL["load_sources"]()
    source={name:records[name] for name in ("amount_lost",PRODUCER,"discount")}
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        stores={key:EVAL["seed"](root/key,source) for key in ("independent","connected")}
        links=discover_numeric(stores["connected"])["registered"]
        results=[]
        for title,workload in SCENARIOS.items():
            snapshots={}
            times={k:[] for k in stores}
            for i in range(repeats):
                for arm in (list(stores) if i%2==0 else list(reversed(stores))):
                    r=trial(stores[arm],source,workload)
                    if arm not in snapshots:
                        snapshots[arm]=r["calls"]
                    if r["calls"]!=snapshots[arm]:
                        raise ValueError("Nondeterministic reuse or result")
                    times[arm].append((r["total_us"],r["execution_us"]))
            arms={}
            for arm, calls in snapshots.items():
                total,execution=zip(*times[arm])
                arms[arm]=dict(calls=calls,arithmetic_operations=sum(c["arithmetic_nodes"] for c in calls),
                        reused_values=sum(len(c["reused"]) for c in calls),
                        wall_median_us=median(total),execute_only_median_us=median(execution),
                        wall_samples_us=total,execution_samples_us=execution)
            results.append(dict(scenario=title,arms=arms))
        return dict(schema="anpm.dendrite-order-contrasts.v1",panel_sha256=EVAL["SEAL"],trials_per_arm=repeats,
                    runtime_sha256=sha256(Path(__file__).with_name("moc_dendrite_numeric.py").read_bytes()).hexdigest(),
                    method="Post-hoc order contrasts after first blind sequence saw its canonical donor last. "
                    "Source records and results are identical between arms. Each sample starts a fresh NumericalRequest. "
                    "Wall time includes construction, link inventory, lookup, expression validation and all arithmetic. "
                    "Separate execution timings exclude request construction. Correctness and logging are outside both timers. "
                    "Alternate arm order. No model or new training in either arm.", links=links,scenarios=results)


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=EVAL["STUDY"] / "execution-order.json")
    parser.add_argument("--repeats",type=int,default=N)
    args=parser.parse_args()
    if args.repeats<1 or args.out.exists():
        parser.error("Specify a positive sample count and a fresh output path")
    data=benchmark(args.repeats)
    write_durable(args.out,data)
    for s in data["scenarios"]:
        print(s["scenario"],[(a,v["arithmetic_operations"],v["reused_values"],round(v["wall_median_us"],2)) for a,v in s["arms"].items()])
