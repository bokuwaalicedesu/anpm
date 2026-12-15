"""Time two new prompts through both actual desktop routes with the published scope."""
from pathlib import Path
from hashlib import sha256
import json
from statistics import median
from time import perf_counter_ns

from moc_client import ask_moc, native_control, _engine
from moc_admission import ram_admission_store
from moc_curriculum import write_durable
from moc_ram_guard import require_headroom

STUDY=Path(__file__).resolve().parents[1]/"docs/experiments/2026-12-07-context-composition/phrasing"


def direct(prompt):
    start=perf_counter_ns()
    raw=native_control(prompt,None,general_text=True,max_tokens=1024)
    if raw["route"]!="inkling" or raw["engine_timings"]["cache_n"]:
        raise ValueError("Invalid control route")
    return dict(id=raw["id"],answer=raw["answer"],route="Inkling only",elapsed_ms=(perf_counter_ns()-start)/1e6,
                positions=raw["prompt_rows"]+raw["decode_rows"],timings=raw["engine_timings"])


def hybrid(prompt):
    start=perf_counter_ns()
    raw=ask_moc(prompt,save=False,grounded=True)
    elapsed=(perf_counter_ns()-start)/1e6
    if raw.get("variant")!="retail_context" or raw["route"]=="error":
        raise ValueError("Desktop did not reach the published retail policy")
    return dict(id=raw["id"],answer=raw["answer"],route=raw["execution_route"],elapsed_ms=elapsed,
                positions=raw["prompt_rows"]+raw["decode_rows"],reason=raw["reason"],
                scope_ms=raw["context_trace"]["elapsed_ms"],calls=raw["context_trace"]["calls"],
                node_trace=raw["context_trace"]["node_trace"])


def main():
    if not json.loads((STUDY/"publication.json").read_bytes())["active"]:
        raise ValueError("No published runtime")
    file=STUDY/"evaluation.json"
    ev=json.loads(file.read_bytes())["panels"]["new"]["arms"]
    old={r["id"]:r for r in ev["scope"]["rows"]}
    rows=ev["phrasing"]["rows"]
    positive=next(r for r in rows if r["served"] and not old[r["id"]]["served"])
    negative=next(r for r in rows if r["family"]==positive["family"] and not r["grade"]["supported"])
    _engine()
    store=ram_admission_store()
    store.measure()
    target=STUDY/"controls.json"
    digest=sha256(file.read_bytes()).hexdigest()
    report=json.loads(target.read_bytes()) if target.exists() else dict(evaluation_sha256=digest,rows=[])
    if report["evaluation_sha256"]!=digest:
        raise ValueError("Changed evaluation")
    for number,row in enumerate([positive,negative]):
        if any(pair["id"]==row["id"] for pair in report["rows"]):
            continue
        require_headroom()
        if number==0:
            a,b=direct(row["prompt"]),hybrid(row["prompt"])
        else:
            b,a=hybrid(row["prompt"]),direct(row["prompt"])
        if (b["positions"]==0)!=row["served"] or (row["served"] and b["answer"]!=row["answer"]):
            raise ValueError("Live route disagrees with the sealed run")
        pair=dict(id=row["id"],prompt=row["prompt"],control=a,hybrid=b)
        if row["served"]:
            times=sorted(hybrid(row["prompt"])["elapsed_ms"] for _ in range(51))
            pair.update(desktop_repeats=51,desktop_median_ms=median(times),desktop_p95_ms=times[48],desktop_samples_ms=times)
        report["rows"].append(pair)
        write_durable(target,report)


if __name__=="__main__":
    main()
