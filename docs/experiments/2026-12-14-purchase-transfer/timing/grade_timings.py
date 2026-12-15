"""Verify and summarize the matched warm timings from saved endpoints."""
from pathlib import Path
from decimal import Decimal
from statistics import median
import re
import json
D=Path(__file__).resolve().parent
report={}
checkpoint=json.loads((D.parent/"final-coaching/automatic-activation.json").read_bytes())["binary_sha256"]
src=json.loads((D.parent/"teaching/inputs.json").read_bytes())
for label,target,cents in [("X5","shirt",1600),("X6","hat",1000)]:
    def arm(name):
        row=json.loads((D/(label+"-"+name+".json")).read_bytes())
        assert row["generation"]==6 and row["checkpoint_sha256"]==checkpoint
        assert row["target_cents"]==cents and row["case"]["prompt"]==src[label]
        assert row["rows"][0]["label"]=="warm-up"
        return row
    native=arm("inkling")["rows"]
    local_record=arm("offline")
    local=local_record["rows"]
    assert len(native)==2 and len(local)==6 and local_record["socket_attempts"]==[]
    answers=[]
    for row in native:
        data=row["run"]
        assert data["mode"]=="control" and data["route"]=="inkling" and data["finish_reason"]=="eos"
        assert data["prompt"]==src[label] and data["engine_timings"]["cache_n"]==0
        answers.append(data["answer"])
    for row in local:
        assert row["prompt_rows"]==row["decode_rows"]==0
        assert row["answer"].strip()=="$"+format(Decimal(cents)/100,".2f")
    prior=json.loads((D.parent/"evaluation/recombine/g6.grades.json").read_bytes())
    audit=next(r for r in prior if r["id"]==label)
    assert audit["role_grade"]=="Verified" and audit["observed_cents"]==cents
    assert audit["observed_ports"]["values"]["target_item"]==target+"s"
    for text in answers:
        # Inkling starts with the sought price and product before any derivation.
        line=text.strip().splitlines()[0].lower()
        amounts=re.findall(r"\$([0-9]+(?:\.[0-9]+)?)",line)
        assert target in line and amounts and Decimal(amounts[0])*100==cents, line
    ran=native[1]["run"]
    report[label]=dict(prompt=src[label],price_cents=cents,inkling_ms=native[1]["wall_ms"],
                       anpm_median_ms=median(r["wall_ms"] for r in local[1:]),
                       prompt_positions=ran["prompt_rows"],decode_positions=ran["decode_rows"],
                       inkling_answer=ran["answer"],anpm_answer=local[1]["answer"],
                       cached_positions=0,anpm_positions=0,correct=True)
    assert report[label]["anpm_median_ms"]==local_record["median_ms"]
(D/"summary.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
print(json.dumps(report,indent=2,ensure_ascii=False))
