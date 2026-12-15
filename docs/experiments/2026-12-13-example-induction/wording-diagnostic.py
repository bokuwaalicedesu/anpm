"""Post-hoc minimal pair for the frozen count-only wording, with teachers disconnected."""
from pathlib import Path
from grade import HERE
from snapshot import dump
from moc_admission import ram_admission_store
from moc_client import TEACHER_BLOCKED,ask_moc
from moc_portable_teaching import offline_answer
import os

if __name__=="__main__":
    assert os.readlink("/proc/self/ns/net")!=os.environ["ANPM_EVALUATION_HOST_NET"]
    paths={name:HERE/"repair/relocation"/name for name in ("reopened","without-price","without-conversion")}
    output=[]
    token=TEACHER_BLOCKED.set(True)
    try:
        for arm,p in paths.items():
            store=ram_admission_store(p)
            for prompt in ("How many loose items are in 8 tessels?","How many items are in 8 tessels?"):
                api=offline_answer(store,prompt)
                req=ask_moc(prompt,admissions_path=store,save=False)
                output.append(dict(arm=arm,prompt=prompt,offline=api,public=dict(route=req.get("route"),answer=req.get("answer"),
                            reason=req.get("reason"),teacher_calls=req.get("foreground_teacher_calls",[]))))
    finally:TEACHER_BLOCKED.reset(token)
    dump(HERE/"repair/runs/wording-diagnostic.json",output)
