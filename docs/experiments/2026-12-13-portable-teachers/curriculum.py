"""Run the separately preregistered reversed teaching assignment using bounded public training."""
import argparse,json,os
from pathlib import Path
from time import perf_counter_ns
from datetime import datetime,timezone

from grade import HERE,freeze
from study import files,write
from moc_admission import ram_admission_store
from moc_portable_teaching import describe,get_result,train,teach

DESIGN=HERE/"reverse";STORE=DESIGN/"growing-store"

def lesson(who):
    freeze()
    if who=="inkling":
        if os.environ.get("ANPM_TEACHER_ADAPTER","native")!="native":raise RuntimeError("Native provider required")
        cap,key="exclusive_tax","from-native-reverse-tax"
        generation=0
    else:
        if os.environ.get("ANPM_TEACHER_ADAPTER")!="http" or os.environ.get("ANPM_TEACHER_MODEL")!="unsloth/Phi-4-mini-instruct-GGUF:Q4_K_M":raise RuntimeError("Actual Phi provider required")
        cap,key="line_subtotal","from-phi-reverse-subtotal"
        generation=1
    store=ram_admission_store(STORE)
    begin=describe(store);old=files(STORE);ram=store.measure()
    assert begin["generation"]==generation
    start=perf_counter_ns()
    if who=="phi-format":
        key += "-format"
        result=teach(store,cap,key,revise="from-phi-reverse-subtotal-r3")
        run=dict(status=result["status"],result=result,attempts=[result])
    else:
        run=train(store,cap,key,attempts=3)
    elapsed=(perf_counter_ns()-start)/1e6
    actual=run["result"]
    fetched=get_result(store,actual["lesson_id"])
    assert actual==fetched
    write(DESIGN/(who+".json"),dict(api_return=actual,get_result=fetched,training=run,teaching_ms=elapsed,
         teaching_store=str(STORE),catalog_before=begin,catalog_after=describe(store),storage_before=old,storage_after=files(STORE),
         memory_before=ram,memory_after=store.measure(),observed_utc=datetime.now(timezone.utc).isoformat()))
    print(who,run["status"],[r.get("reason",r["status"]) for r in run["attempts"]],elapsed,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("teacher",choices=("inkling","phi","phi-format"));a=p.parse_args()
    os.environ.update(ANPM_ROUTER_TEACHING="off",ANPM_AUTO_SLEEP="off")
    lesson(a.teacher)
