"""Paired native and deployed desktop fallback controls for the originally silent coupon response."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from moc_client import ask_moc, native_control, _engine
from moc_admission import ram_admission_store
from moc_retail_live import FALLBACK_TOKENS, fallback_prompt
from moc_curriculum import write_durable
from moc_ram_guard import require_headroom

STUDY = Path(__file__).resolve().parents[1]/"docs/experiments/2026-12-07-context-composition/phrasing"


def controls(prompt, path, protocol, append_instruction):
    archive = STUDY/"controls.json"
    row = next(r for r in json.loads(archive.read_text())["rows"] if r["id"]=="J06")
    if path.exists():
        report = json.loads(path.read_text())
    else:
        report = {"id":"J06","original_control_sha256":sha256(archive.read_bytes()).hexdigest(),
                  "original":row,"pairs":[]}
    if not prompt:
        prompt = row["prompt"]
    if append_instruction:
        prompt += " "+append_instruction
    if any(p["protocol"]==protocol for p in report["pairs"]):
        raise ValueError("This protocol is already recorded")
    # Warm the process-level desktop objects just as in the original comparison.
    _engine()
    ram_admission_store()
    start = perf_counter()
    teacher = fallback_prompt(prompt) if protocol=="teacher-boundary" else prompt
    native = native_control(teacher,None,general_text=True,max_tokens=FALLBACK_TOKENS)
    ms=(perf_counter()-start)*1000
    if native["route"]!="inkling" or native["engine_timings"]["cache_n"]:
        raise ValueError("Invalid control")
    rawdir = path.parent/"fallback-retry-calls"
    rawdir.mkdir(exist_ok=True)
    write_durable(rawdir/(protocol+"-inkling.json"),native)
    pair={"protocol":protocol,"prompt":prompt,"teacher_prompt":teacher,"max_tokens":FALLBACK_TOKENS,"control":{
        "route":"Inkling only","answer":native["answer"],"request_id":native["id"],"elapsed_ms":ms,
        "prompt_rows":native["prompt_rows"],"decode_rows":native["decode_rows"],"finish_reason":native["finish_reason"],
        "cache_n":native["engine_timings"]["cache_n"]}}
    require_headroom()
    start=perf_counter()
    desktop=ask_moc(prompt,save=False,grounded=True)
    ms=(perf_counter()-start)*1000
    write_durable(rawdir/(protocol+"-hybrid.json"),desktop)
    if (desktop.get("variant")!="retail_context" or desktop["route_kind"]!="fallback"
        or desktop["fallback_engine_timings"]["cache_n"]):
        raise ValueError("The ordinary desktop route did not use a cache-off fallback")
    if protocol=="teacher-boundary":
        if desktop["fallback_teacher_prompt_sha256"] != sha256(teacher.encode()).hexdigest():
            raise ValueError("Direct and fallback teacher input differed")
        if desktop["reason"] != row["hybrid"]["reason"]:
            raise ValueError("The desktop scope did not route the original prompt identically")
    pair["hybrid"]={"route":desktop["execution_route"],"answer":desktop["answer"],"elapsed_ms":ms,
        "scope_reason":desktop["reason"],"calls":desktop["context_trace"]["calls"],
        "request_id":desktop["ordinary_request_id"],"prompt_rows":desktop["prompt_rows"],
        "decode_rows":desktop["decode_rows"],"cache_n":desktop["fallback_engine_timings"]["cache_n"],
        "response_status":desktop["fallback_status"],"finish_reason":desktop["fallback_finish_reason"]}
    report["pairs"].append(pair)
    calls=[v for p in report["pairs"] for v in (p["control"],p["hybrid"])]
    report["totals_including_original"]={
        "native_requests":2+len(calls),
        "evaluated_positions":sum(v["positions"] for v in (row["control"],row["hybrid"]))+
            sum(v["prompt_rows"]+v["decode_rows"] for v in calls),
        "elapsed_request_ms":sum(v["elapsed_ms"] for v in (row["control"],row["hybrid"]))+
            sum(v["elapsed_ms"] for v in calls)}
    write_durable(path,report)


if __name__=="__main__":
    ap=ArgumentParser(description=__doc__)
    ap.add_argument("--protocol",default="original-wording")
    ap.add_argument("--instruction",default="")
    args=ap.parse_args()
    require_headroom()
    controls(None,STUDY/"fallback-retry.json",args.protocol,args.instruction)
