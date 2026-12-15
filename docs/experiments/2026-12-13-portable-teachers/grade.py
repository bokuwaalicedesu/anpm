"""Score a frozen panel via the public desktop route and offline API inside a network namespace."""
import argparse
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import sys
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
PANEL_HASH = "5bebb982d0fdd0976cec195bc31b77366f9a0ea36d28a662cb5ccee93eb7c36f"


def isolate():
    own, host = os.readlink("/proc/self/ns/net"), os.environ["ANPM_EVALUATOR_HOST_NET"]
    if own == host:
        raise RuntimeError("Use unshare --user --map-root-user --net for this check.")
    endpoints = {}
    for port in (18769, 18870):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(1.0)
            result = sock.connect_ex(("127.0.0.1", port))
            if result == 0:
                raise RuntimeError(f"Evaluation can reach teacher at port {port}")
            endpoints[str(port)] = os.strerror(result)
    connections = []
    def audit(event, args):
        if event == "socket.connect" and args[0].family in (socket.AF_INET, socket.AF_INET6):
            connections.append(str(args[1]))
            raise RuntimeError("Outbound connection forbidden during evaluation")
    sys.addaudithook(audit)
    return dict(evaluator=own, host=host, reachability=endpoints), connections


def freeze():
    data = (HERE / "panel.json").read_bytes()
    assert hashlib.sha256(data).hexdigest() == PANEL_HASH
    panel = json.loads(data)
    for row in panel["eligible"]:
        base = row["unit_cents"] * row["quantity"]
        tax = int((Decimal(base) * row["bps"] / 10_000).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        assert (tax, base+tax) == (row["tax_cents"], row["total_cents"])
    return panel


def amounts(text):
    return [int(Decimal(v) * 100) for v in re.findall(r"\$\s*(\d+(?:\.\d{2})?)(?!\d|\.\d)", text)]


def values(mapping):
    return list(mapping.values()) if isinstance(mapping,dict) else list(mapping or ())


def measure(call):
    start = perf_counter_ns()
    result = call()
    return result, (perf_counter_ns() - start) / 1_000_000


def grade(store_dir, name, dest):
    from moc_admission import ram_admission_store
    from moc_client import ask_moc, TEACHER_BLOCKED
    from moc_portable_teaching import offline_answer
    net, attempts = isolate()
    store = ram_admission_store(store_dir)
    official = name in ("both", "relocated")
    token = TEACHER_BLOCKED.set(True)
    rows = []
    try:
        panel = freeze()
        for kind in ("eligible", "controls"):
            for case in panel[kind]:
                expected = kind == "eligible" and official
                q = case["prompt"]
                before = len(attempts)
                portable, local_ms = measure(lambda: offline_answer(store, q))
                start = perf_counter_ns()
                try:
                    full = ask_moc(q, admissions_path=store, save=False)
                    public = {"route": full.get("route"), "answer": full.get("answer"),
                              "portable_composition": full.get("portable_composition"),
                              "error": full.get("error"), "reason": full.get("reason"),
                              "stages": full.get("stages",[]),"prompt_positions": full.get("prompt_rows"),
                              "decode_positions": full.get("decode_rows")}
                except RuntimeError as e:
                    if not ("teacher" in str(e).lower() and "disabled" in str(e).lower()):
                        raise
                    public = {"route":"teacher disabled", "reason":str(e)}
                elapsed = (perf_counter_ns()-start)/1_000_000
                p = public.get("portable_composition") or {}
                outputs = portable.get("outputs",{})
                paths = portable.get("pathways",[])
                edges = portable.get("connections",[])
                subtotal = case["unit_cents"] * case["quantity"] if kind=="eligible" else None
                if expected:
                    required = [case["tax_cents"],case["total_cents"]] if case["request"]=="both" else [case["total_cents"]]
                    correct = (portable.get("status")=="answered" and public["route"]=="moc"
                               and all(value in amounts(public.get("answer") or "") for value in required)
                               and outputs.get("tax_cents")==case["tax_cents"] and outputs.get("total_cents")==case["total_cents"]
                               and p.get("outputs")==outputs and p.get("pathways")==paths and p.get("connections")==edges
                               and len(paths)==2 and len({path["graph_id"] for path in paths})==2
                               and [path.get("capability") for path in paths]==["line_subtotal","exclusive_tax"]
                               and subtotal in values(paths[0].get("outputs")) and subtotal in values(paths[1].get("inputs"))
                               and any(edge.get("value")==subtotal and edge.get("port")=="subtotal_cents"
                                       and edge.get("from")==paths[0]["graph_id"] and edge.get("to")==paths[1]["graph_id"]
                                       for edge in edges) and all(path.get("source_id") and path.get("claim_id") for path in paths))
                else:
                    teacher_disabled = public["route"]=="teacher disabled" or any(
                        step.get("name")=="native" and "disabled" in str(step.get("details",{}).get("error","")).lower()
                        for step in public.get("stages",[]))
                    correct = portable.get("status")=="deferred" and teacher_disabled
                rows.append(dict(id=case["id"],group=kind,prompt=q,expected="answer" if expected else "defer",
                                 correct=bool(correct and not attempts[before:] and portable.get("teacher_calls",0)==0),
                                 socket_attempts=attempts[before:],portable=portable,public=public,
                                 public_ms=elapsed,local_ms=local_ms))
    finally:
        TEACHER_BLOCKED.reset(token)
    report = dict(arm=name, pid=os.getpid(), store=str(store_dir), panel_sha256=PANEL_HASH, network=net,
                  socket_attempts=attempts, rows=rows, correct=sum(r["correct"] for r in rows),
                  total=len(rows))
    dest.parent.mkdir(parents=True,exist_ok=True)
    with dest.open("x") as out:
        json.dump(report,out,indent=2,ensure_ascii=False)
        out.write("\n")
    print(name, report["correct"], "/", len(rows))
    for row in rows:
        if not row["correct"]: print(row["id"],row["public"].get("route"),row["portable"].get("status"),row["public"].get("answer"))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("arm",choices=["empty","only-Inkling","both","relocated","without-extend","without-levy"])
    parser.add_argument("store",type=Path)
    parser.add_argument("result",type=Path)
    a=parser.parse_args()
    grade(a.store,a.arm,a.result)
