"""Warm the normal Inkling bypass once per prompt then time the independent second call."""
from datetime import datetime,timezone
import json
import os
from time import perf_counter_ns

from grade import amounts,freeze,HERE
from moc_client import native_control
from study import write, admitted_teaching

def main():
    result=[]
    assert os.environ.get("ANPM_TEACHER_ADAPTER","native")=="native"
    assert len(admitted_teaching())==2
    directory=HERE/"bypass"
    directory.mkdir(exist_ok=True)
    now=datetime.now(timezone.utc)
    for case in freeze()["eligible"]:
        for label in ("prime","timed"):
            path=directory/f"{case['id']}-{label}.json"
            if path.exists():
                row=json.loads(path.read_bytes())
            else:
                start=perf_counter_ns()
                receipt=native_control(case["prompt"],now,general_text=True,max_tokens=1024)
                elapsed=(perf_counter_ns()-start)/1e6
                amounts_found=amounts(receipt["answer"])
                expected=[case["total_cents"]] if case["request"]=="total" else [case["tax_cents"],case["total_cents"]]
                row=dict(id=case["id"],condition=label,receipt=receipt,public_ms=elapsed,
                         amounts_found=amounts_found,expected=expected,correct=all(x in amounts_found for x in expected))
                write(path,row)
            if label=="timed": result.append(row)
            print(label,case["id"],round(row["public_ms"],2),row["correct"],flush=True)
    write(directory/"scores.json",result)
if __name__=="__main__": main()
