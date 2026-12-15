"""Count all native responses once, including declined and exploratory calls."""

from hashlib import sha256
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent


def read(f):
    return json.loads(f.read_bytes())


def summary(items):
    return dict(calls=len(items), positions=sum(row["positions"] for row in items),
                prefill=sum(row["prompt"] for row in items), decode=sum(row["decode"] for row in items),
                cached=sum(row["cache"] for row in items), incomplete=sum(row["finish"]!="eos" for row in items),
                summed_call_ms=round(sum(row["elapsed_ms"] for row in items),3))


def main():
    rows, slots, signatures = {}, {}, {}
    for name in ("D01","D02","D03","D04"):
        p = HERE/name
        paths = sorted((p/"native").glob("*.json")) + sorted((p/"evidence").glob("*/*/*.json"))
        for receipt in paths:
            if receipt.name=="alias-proof.json":continue
            x=read(receipt)
            if "native" in x:x=x["native"]
            assert x["response_model"]=="anpm-inkling-2-mini"
            key=x["id"]
            info=dict(mode=name,prompt=x["prompt_rows"],decode=x["decode_rows"],cache=x["engine_timings"]["cache_n"],
                      positions=x["prompt_rows"]+x["decode_rows"],elapsed_ms=x["elapsed_ms"],
                      finish=x["finish_reason"],date=x["created_at"])
            if key in rows:
                info["elapsed_ms"] = rows[key]["elapsed_ms"]
                assert rows[key] == info
            rows[key]=info
            signatures[str(receipt.relative_to(HERE))]=sha256(receipt.read_bytes()).hexdigest()
        measurements=summary([k for k in rows.values() if k["mode"]==name])
        initial=read(p/"worker.json")
        outcome=read(p/"recheck-2.json") if (p/"recheck-2.json").exists() else initial
        assert read(p/"answer.json")["native"]["id"] in rows
        slots[name]=dict(**measurements, initial=initial["decision"],final=outcome["decision"],
                         reason=outcome["reason"],frames=outcome.get("frames",0))
    assert not(set(rows)&{q.stem for q in HERE.parent.glob("*/native/*.json")})
    assert not (set(rows) & set(read(HERE.parent/"acquisition.json")["native"]))
    checks=read(HERE/"checks.json")
    result=dict(summary=summary(rows.values()),by_arm=slots,checks=checks,native=rows,receipt_hashes=signatures)
    path=HERE/"acquisition.json"
    if "--save" in sys.argv and not path.exists():
        path.write_text(json.dumps(result,indent=2)+"\n")
    assert read(path)==result
    print(json.dumps(dict(summary=result["summary"],arms=slots),indent=2))


if __name__=="__main__":main()
