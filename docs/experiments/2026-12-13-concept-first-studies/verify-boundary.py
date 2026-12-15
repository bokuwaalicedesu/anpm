"""Begin with a definition. Wait for the normal worker before opening the scoring panel."""
import argparse
import hashlib
import json
import os
import time
from pathlib import Path
from unittest.mock import patch

from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_ram_guard import require_headroom
from moc_router_cycle import _journal, _save


def run():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("subject")
    p.add_argument("out",type=Path)
    p.add_argument("--panel",default="frozen-boundary")
    args=p.parse_args()
    base=Path(__file__).resolve().parent
    raw=(base/(args.panel+".json")).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==(base/(args.panel+".sha256")).read_text().split()[0]
    config=json.loads(raw)[args.subject]
    args.out.mkdir(parents=True,exist_ok=False)
    os.environ.update(ANPM_ROUTER_TEACHING="on",ANPM_ROUTER_MAX_WAIT_S="1",ANPM_AUTO_SLEEP="off")
    store=ram_admission_store(args.out/"store")
    require_headroom()
    first=ask_moc(config["start"],admissions_path=store,grounded=True,save=False,general_max_tokens=1400)
    _save(args.out/"first.json",first)
    root=_journal(store)
    deadline=time.monotonic()+650
    while time.monotonic()<deadline:
        rows=[json.loads(f.read_bytes()) for f in (root/"done").glob("*.json")]
        moves=[r for r in rows if r["kind"]=="boundary"]
        if moves or (not any((root/"pending").glob("*.json")) and rows):
            break
        time.sleep(1)
    else:
        raise TimeoutError("Background teaching has not finished. Inspect the durable queue before scoring.")
    evidence=[{k:r.get(k) for k in ("kind","prompt","decision","reason","source_id","contract_id","facet_positions")}
              for r in rows]
    _save(args.out/"training.json",evidence)
    results=[]
    with patch.dict(os.environ,ANPM_ROUTER_TEACHING="off"), patch("moc_client.native_control",side_effect=AssertionError("teacher needed")):
        for question in [config["why_capacity"], *config["novel"]]:
            try:
                response=ask_moc(question,admissions_path=store,grounded=True,save=False)
                results.append({k:response.get(k) for k in ("route","prompt","answer","capacity_curriculum",
                                      "capacity_comparison","prompt_rows","decode_rows","elapsed_ms")})
            except AssertionError as exc:
                results.append(dict(prompt=question,route="defer",reason=str(exc)))
    _save(args.out/"score.json",results)
    print(json.dumps(dict(training=evidence,results=results)),flush=True)


if __name__=="__main__":
    run()
