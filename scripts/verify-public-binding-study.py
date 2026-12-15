"""Audit sealed assets and rescore public-binding decisions using only archived records."""
from argparse import ArgumentParser
from collections import Counter
from fractions import Fraction
import hashlib
import json
from operator import add, sub, mul, truediv
from pathlib import Path

from inkling import save_report
from moc_public_binding_grade import grade, load_panel, parse_display, summarize


ROOT = Path(__file__).resolve().parents[1]
PANEL_DIR = ROOT / "benchmarks/public-binding"
DEPLOY_SHA = "f8c1e3a0c8afb9339ba4edb8d3292fba29ce3fb022a67b788daf65b641b30e94"
OPS = {"add":add,"subtract":sub,"multiply":mul,"divide":truediv}


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def trace_value(row):
    nodes = row["trace"]
    if not row["served"]:
        assert not nodes
        return
    values = []
    for node in nodes:
        op = node["operation"]
        value = Fraction(str(node["output_value"]))
        assert node["node"] == len(values)
        operands = [values[idx] for idx in node["operand_nodes"]]
        assert [Fraction(str(v)) for v in node["input_value"]] == operands
        if op in OPS:
            assert len(operands) == 2 and value == OPS[op](*operands)
        elif op in {"base","rate"}:
            assert not operands and value==Fraction(row["binding"][op])
        else:
            assert op == "constant" and not operands
        values.append(value)
    assert parse_display(row["answer"]) == (values[-1],row["binding"]["unit"])


def decisions(block, panel, training_cost):
    assert len(block["rows"]) == len(panel)
    scores = []
    wrong = []
    for row,case in zip(block["rows"],panel,strict=True):
        assert (row["id"],row["prompt"]) == (case["id"],case["prompt"])
        trace_value(row)
        g=grade(case,served=row["served"],binding=row["binding"],answer=row["answer"])
        assert g == row["grade"]
        if g["outcome"]=="wrong_accept":
            wrong.append(dict(id=row["id"],answer=row["answer"],reason=case.get("reason"),
                              binding=row["binding"],checks=g["checks"]))
        scores.append(g)
    s=summarize(scores,training_cost)
    assert all(block["summary"][k] == v for k,v in s.items())
    return dict(summary=s,wrong=wrong,correct_ids=[g["id"] for g in scores if g["outcome"]=="correct_serve"])


def verify(folder):
    seal=read(folder/"seal.json")
    final=read(folder/"evaluation.json")
    assert final["seal"]==seal
    sig=seal["signature"]
    assert digest(folder/"qualification.json")==sig["training_sha256"]
    assert digest(folder/"initial-memory.json")==seal["initial_memory_sha256"]
    for name,sha in sig["code"].items():
        assert digest(ROOT/"scripts"/name)==sha, name
    env=sig["inputs"]
    for name,k in (("holdout-v1.json","holdout_sha256"),("protocol-v1.md","protocol_sha256"),("train-v1.json","source_sha256")):
        assert digest(PANEL_DIR/name)==env[k]
    assert digest(PANEL_DIR/"deployment-guards-v1.json")==DEPLOY_SHA==final["deployment_check"]["panel_sha256"]
    for name,arm in seal["arms"].items():
        area=folder/"arms"/name
        assert digest(area/"router.bin")==arm["router_sha256"]
        assert arm["graph_files"] == {p.name:digest(p) for p in (area/"graphs").glob("*.apm")}
    orig={r["id"]:r for r in read(PANEL_DIR/"train-v1.json")["examples"]}
    observations={}
    positions=Counter()
    counts=Counter()
    ids=set()
    for f in sorted((folder/"observations").glob("*.json")):
        row=read(f)
        assert row["identity"]==env and row["id"] not in ids
        ids.add(row["id"])
        assert row["route"]=="inkling" and row["engine_timings"]["cache_n"]==0
        assert row["prompt_rows"] == len(row["prompt_ids"]) and len(row["output_ids"]) in {row["decode_rows"],row["decode_rows"]+1}
        assert row["positions"]==row["prompt_rows"]+row["decode_rows"]
        source=row["source"]
        assert orig[row["item"]]["source"]==source
        if row["kind"]=="original":
            assert row["prompt"]==orig[row["item"]]["prompt"]
        counts[source]+=1
        positions[source]+=row["positions"]
        key=(row["item"],row["kind"])
        assert key not in observations
        observations[key]=row
    q=read(folder/"qualification.json")
    assert q["complete"] and q["positions"]==positions and len(orig)==len(q["results"])
    admitted=Counter()
    equality=Counter()
    for row in q["results"]:
        if row["status"]!="qualified":
            continue
        lesson=row["qualified"]
        source=row["source"]
        admitted[source]+=1
        original=observations[row["id"],"original"]
        assert lesson["evidence"]["teacher_request_id"]==original["id"]
        proposal=json.loads(original["answer"])
        assert all(proposal[k] in original["prompt"] for k in ("base_span","rate_span","unit_span","request_span"))
        assert lesson["evidence"]["observed_equation"] == proposal["equation"]
        assert Fraction(lesson["spans"]["result"])==Fraction(str(orig[row["id"]]["expected_scalar"]))
        for i,check in enumerate(lesson["checks"],start=1):
            probe=observations[row["id"],f"check-{i}"]
            assert check["evidence"]["teacher_request_id"] == probe["id"] and probe["finish_reason"]=="eos"
            equality[check["evidence"]["equation_parser"]]+=1
        assert {c["kind"] for c in lesson["checks"]}=={"changed_values","changed_request"}
    arms={}
    for name,block in final["arms"].items():
        cost=0 if name=="baseline" else sum(positions.values()) if name=="pooled" else positions[name]
        arms[name]=decisions(block,load_panel(),cost)
    for name,block in final["arms"].items():
        baseline=set(arms["baseline"]["correct_ids"])
        corrected=set(arms[name]["correct_ids"])
        assert block["summary"]["incremental_correct"]==len(corrected)-len(baseline)
        assert block["summary"]["new_correct"]==len(corrected-baseline)
        assert block["summary"]["regressed"]==len(baseline-corrected)
    guards=decisions(final["deployment_check"],read(PANEL_DIR/"deployment-guards-v1.json")["cases"],0)
    direct=read(folder/"controls.json")
    assert direct["evaluation_sha256"]==digest(folder/"evaluation.json")
    control_ids=set()
    control_positions=0
    panel={c["id"]:c for c in load_panel()}
    for row in direct["rows"]:
        case=panel[row["case_id"]]
        assert case["prompt"]==row["prompt"] and row["id"] not in control_ids and row["id"] not in ids
        assert row["positions"]==row["prompt_rows"]+row["decode_rows"]
        assert row["route"]=="inkling" and row["engine_timings"]["cache_n"]==0
        if case["expected"] is not None:
            oracle=(Fraction(case["expected"]["amount"]),case["expected"]["unit"])
            assert (parse_display(row["answer"])==oracle)==row["numeric_answer_passed"]
        else:
            assert row["numeric_answer_passed"] is None
        control_ids.add(row["id"])
        control_positions+=row["positions"]
    return dict(schema="anpm.independent-binding-ledger-audit.v1",evaluation_sha256=digest(folder/"evaluation.json"),
                separate_direct_controls={"requests":len(control_ids),"positions_excluded_from_training":control_positions},
                physical_teacher_requests=dict(counts),training_positions=dict(positions),
                teacher_qualified_sources=dict(admitted),admitted_counterfactual_equation_parsers=dict(equality),
                primary=arms,deployment=guards,verified_fields="All raw request identities, position counters, source prompt and literal span matches for qualified rows, changed-value and changed-request links, frozen graph and router digests, rendered answers, explicit operand-edge values, independent case outcomes and acquisition yields.")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("study",type=Path)
    folder=p.parse_args().study
    report=verify(folder)
    save_report(folder/"independent-audit.json",report)
    print("Verified",sum(v["summary"]["cases"] for v in report["primary"].values())+report["deployment"]["summary"]["cases"],"case decisions")
