"""Check published receipts offline against frozen cases and an independent comparison oracle."""
import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import operator

HERE = Path(__file__).resolve().parent
OPS = {"LT":operator.lt, "LE":operator.le, "GT":operator.gt, "GE":operator.ge}
NAMES = {"below":"LT", "above":"GT", "at least":"GE", "at most":"LE"}

def verify(report, personal=False):
    raw = (HERE / "panel.json").read_bytes()
    assert report["panel_sha256"] == sha256(raw).hexdigest() == (HERE/"panel.sha256").read_text().strip()
    panel = {c["key"]:c for c in json.loads(raw)["cases"]}
    transfer = (HERE / "transfer.json").read_bytes()
    assert report["transfer_sha256"] == sha256(transfer).hexdigest() == (HERE/"transfer.sha256").read_text().strip()
    extra = json.loads(transfer)
    panel[extra["key"]] = extra
    keys = ["first","changed"] if personal else list(panel)
    assert [r["key"] for r in report["cases"]] == keys
    pids = set()
    requests = set()
    records = {}
    for row in report["cases"]:
        key = row["key"]
        frozen = panel[key]
        exp = frozen["expected"]
        assert all(row[k] == v for k,v in frozen.items())
        assert row["graphs_unchanged"] and row["graphs"] > 0 and row["certificates"] > 0
        assert row["process"] not in pids and row["settled"] and row["final"]["pending"]==0 and not row["final"]["errors"]
        pids.add(row["process"])
        assert row["route"]==frozen["expected_route"] and row["correct"], (key,row["grade"])
        if row["route"]=="moc":
            assert row["ordinary_request_id"] is None and row["prompt_rows"]==row["decode_rows"]==0
            steps={s["op"]:s for s in row["planner"]["steps"]}
            out=steps["gather"]["outputs"]
            test=steps["compare_temperature"]
            assert row["lesson"]["status"]=="hit" and row["lesson"]["label"]==exp["operator"].upper()
            assert NAMES[test["comparison"]] == row["lesson"]["label"] and test["value"] is exp["choice"]
            assert out["bag_count"]==exp["bags"] and Decimal(str(out["subtotal"]))==Decimal(exp["subtotal"])
            assert Decimal(str(out["temperature"]))==Decimal(exp["temperature"])
            assert steps["branch_true"]["status"]==("executed" if exp["choice"] else "skipped")
            assert steps["branch_false"]["status"]==("skipped" if exp["choice"] else "executed")
        else:
            assert row["ordinary_request_id"] and row["ordinary_request_id"] not in requests
            requests.add(row["ordinary_request_id"])
            assert row["prompt_rows"]>0 and row["decode_rows"]>0
            if exp["intent"]=="defer":
                assert row["initial"]["admitted"]==row["final"]["admitted"]
            elif key!="baseline":
                assert row["lesson"]["status"]=="queued"
                records[key]=row
    assert len(report["training"])==len(records)
    for t in report["training"]:
        case = records[t["case_key"]]
        assert t["label"]==case["expected"]["operator"].upper() and t["status"]=="admitted"
        q=t["qualification"]
        assert q["ordinary"]["id"]==case["ordinary_request_id"]
        assert q["ordinary"]["answer"]==case["answer"] and q["ordinary"]["finish_reason"]=="eos"
        assert q["ordinary"]["branch_witness"]["branch"] is case["expected"]["choice"]
        assert len(q["probes"])==2
        thresholds=set()
        count=0
        for probe in q["probes"]:
            assert probe["id"] not in requests and probe["finish_reason"]=="eos"
            requests.add(probe["id"])
            values=probe["rows"]
            thresholds.add(values[0]["threshold"])
            assert len(values)==3 and len({v["threshold"] for v in values})==1
            assert {int(v["reading"]>v["threshold"])-int(v["reading"]<v["threshold"]) for v in values}=={-1,0,1}
            bits=json.loads(probe["answer"])
            assert bits==[int(OPS[t["label"]](v["reading"],v["threshold"])) for v in values]
            count+=probe["prompt_rows"]+probe["decode_rows"]
        assert len(thresholds)==2 and count==q["probe_positions"]
        assert q["teacher_positions"]==count+case["prompt_rows"]+case["decode_rows"]
    assert report["summary"]["graph_identities_preserved"]
    assert report["final"]["packed_binding_bytes"]-report["initial"]["packed_binding_bytes"]==33*len(records)
    if not personal:
        assert report["warmup"]["route"]=="inkling" and report["initial"]["admitted"]==0
        assert report["cases"][0]["answer"]==report["warmup"]["answer"]
    print(f'Confirmed {len(keys)} routes, {len(records)} qualified meanings, {len(pids)} client processes.')

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path,nargs="?",default=HERE/"results.json")
    parser.add_argument("--personal",action="store_true")
    args=parser.parse_args()
    verify(json.loads(args.report.read_text()),args.personal)
