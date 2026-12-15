"""Numeric stress test within one binding grammar. Independent of the paraphrase panel."""
from decimal import Decimal
from fractions import Fraction
import json
import os
from pathlib import Path
import random
from statistics import median,quantiles
import sys
from unittest.mock import patch
from moc_client import ask_moc
from moc_admission import ram_admission_store


def main():
    directory=Path(sys.argv[1])
    store=ram_admission_store(directory/"store")
    os.environ.update(ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="off")
    rng=random.Random(15749)
    scale={"GB":10**9,"GiB":2**30,"MB":10**6,"MiB":2**20}
    times=[]
    failures=[]
    cases={"EXACT":0,"SPARE":0,"SHORTAGE":0}
    with patch("moc_client.native_control",side_effect=AssertionError("Unexpected teacher")):
        for i in range(300):
            unit=rng.choice(list(scale))
            ref=rng.choice(list(scale)) if i%3==0 else unit
            amount=Decimal(rng.randint(1,100000))/8
            need=rng.choice([amount,amount+Decimal(".125"),amount-Decimal(".125"),amount*2])
            q=(f"I have {amount:f} {unit} of installed RAM. My total peak working set is {need:f} {ref}. "
               "Would more RAM help?")
            reply=ask_moc(q,admissions_path=store,grounded=True,save=False)
            diff=Fraction(amount)-Fraction(need)*scale[ref]/scale[unit]
            state="SPARE" if diff>0 else "SHORTAGE" if diff<0 else "EXACT"
            cases[state]+=1
            detail=reply["capacity_comparison"]
            if not (reply["route"]=="moc" and reply["prompt_rows"]+reply["decode_rows"]==0 and
                    detail["result"]==state and Decimal(detail["gap"].split()[0])==abs(diff)):
                failures.append(q)
            times.append(reply["elapsed_ms"])
    report=dict(seed=15749,total=len(times),passed=len(times)-len(failures),failures=failures,branches=cases,
                median_ms=median(times),p95_ms=quantiles(times,n=20)[-1],teacher_positions=0)
    (directory/"numeric-stress.json").write_text(json.dumps(report,indent=2))
    print(report)
    assert not failures


if __name__=="__main__":
    main()
