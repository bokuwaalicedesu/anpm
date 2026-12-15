"""Time paired retail requests and repeated CPU-only decisions after acquisition finishes."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import statistics
from time import perf_counter_ns

from moc_curriculum import write_durable
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
from moc_retail_context import RetailContextModel
from moc_retail_subcall import parent_for, reviewed_trial
from moc_training_supervisor import training_cli


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT/"docs/experiments/2026-12-07-context-composition/retail"
control = run_path(str(ROOT/"scripts/bench-offer-scope.py"))["control"]


def main():
    evaluation = STUDY/"evaluation.json"
    result = json.loads(evaluation.read_bytes())
    fresh = result["panels"]["fresh"]["arms"]
    old = {r["id"]:r for r in fresh["scope"]["rows"]}
    rows = fresh["context"]["rows"]
    pool = (lambda r:r["served"] and not old[r["id"]]["served"],
            lambda r:r["grade"]["outcome"]=="correct_deferral" and bool(r.get("signature")),
            lambda r:r["grade"]["outcome"]=="missed_supported")
    chosen = []
    for matches in pool:
        match = next((r for r in rows if matches(r) and r not in chosen),None)
        if match:
            chosen.append(match)
    if not chosen:
        chosen = rows[:1]
    model_path = STUDY/"retail.bin"
    model = RetailContextModel.load(model_path)
    parent = parent_for(model_path)
    store = RamAdmissions(STUDY/"graph-store")
    report_path = STUDY/"controls.json"
    digest = sha256(evaluation.read_bytes()).hexdigest()
    report = json.loads(report_path.read_bytes()) if report_path.exists() else {"evaluation_sha256":digest,"rows":[]}
    if report["evaluation_sha256"] != digest:
        raise ValueError("Control run belongs to another evaluation")
    for r in chosen:
        if any(pair["id"] == r["id"] for pair in report["rows"]):
            continue
        require_headroom()
        prompt = r["prompt"]
        direct = control(prompt)
        start = perf_counter_ns()
        decision = reviewed_trial(prompt,model,store,parent)
        if decision["served"]:
            hybrid = {"route":"ANPM only","answer":decision["answer"],"positions":0}
        else:
            hybrid = {**control(prompt),"route":"ANPM → Inkling fallback"}
        hybrid.update(elapsed_ms=(perf_counter_ns()-start)/1e6,scope_ms=decision["elapsed_ms"],reason=decision["reason"])
        times = [reviewed_trial(prompt,model,store,parent)["elapsed_ms"] for _ in range(101)]
        ordered = sorted(times)
        report["rows"].append(dict(id=r["id"],prompt=prompt,control=direct,hybrid=hybrid,
            gate_repeats=101,gate_median_ms=statistics.median(times),gate_p95_ms=ordered[95],gate_samples_ms=times))
        write_durable(report_path,report)
    return 0


if __name__ == "__main__":
    raise SystemExit(training_cli(main,__file__))
