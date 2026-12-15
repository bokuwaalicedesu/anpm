"""Six ordinary subject questions, followed by a separate teacher-blocked test process."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_ram_guard import require_headroom
from moc_router_cycle import _journal, _save, resume

HERE=Path(__file__).resolve().parent
PANEL=HERE/"panel.json"
assert sha256(PANEL.read_bytes()).hexdigest()==(HERE/"panel.sha256").read_text().split()[0]
panel=json.loads(PANEL.read_bytes())
args=argparse.ArgumentParser()
args.add_argument("phase",choices=["prime","wait","test","ablate","recover"])
args.add_argument("folder",type=Path)
opts=args.parse_args()
out=opts.folder.resolve()
out.mkdir(parents=True,exist_ok=True)
# Disable unrelated W explorations for this isolated measurement. Automatic
# component lessons and the ordinary foreground route remain enabled.
os.environ.update(ANPM_ROUTER_TEACHING="on",ANPM_FIVE_W="off",ANPM_AUTO_SLEEP="off",ANPM_ROUTER_MAX_WAIT_S="1",
                  ANPM_ROUTER_BATCH_SIZE="1",ANPM_ROUTER_RETRY_S="2")
store=ram_admission_store(out/'pathways')
if opts.phase=="prime":
    for idx,question in enumerate(panel["primers"]):
        require_headroom()
        f=out/f"intro-{idx}.json"
        if f.is_file():
            prior=json.loads(f.read_bytes())
            if (prior.get("component_curriculum") or {}).get("decision") in ("queued","duplicate"):
                continue
        run=ask_moc(question,admissions_path=store,grounded=True,save=False,general_max_tokens=1400)
        _save(f,run)
        print(question,run["route"],run["admission"],run.get("component_curriculum"),flush=True)
        assert (run.get("component_curriculum") or {}).get("decision") in ("queued","duplicate")
elif opts.phase=="wait":
    resume(store)
    root=_journal(store)
    end=time.monotonic()+1400
    while time.monotonic()<end:
        rows=[json.loads(f.read_bytes()) for f in (root/"done").glob("*.json")]
        done=[r for r in rows if r.get("kind")=="component"]
        if len(done)>=6:
            _save(out/"applied.json",done)
            print([(x["component"],x["decision"],len(x.get("targets",[]))) for x in done],flush=True)
            assert all(r["decision"]=="verified" for r in done)
            break
        time.sleep(2)
    else:
        raise AssertionError("Worker timeout")
elif opts.phase=="recover":
    # Model a crash after committing a component but before the job is acknowledged.
    # Discard completed job receipts in the COPY. Revisiting its original six
    # definitions must reconstruct work without repeating any teacher call.
    from moc_component_curriculum import study
    class TeacherCall(BaseException): pass
    recovered=[]
    with TemporaryDirectory() as arena, patch.dict(os.environ,ANPM_ROUTER_TEACHING="manual"):
        copy=Path(arena)/"pathways"
        shutil.copytree(store.path,copy)
        copied=ram_admission_store(copy)
        mailbox=_journal(copied)
        for receipt in (mailbox/"done").glob("*.json"):
            if json.loads(receipt.read_bytes()).get("kind")=="component":
                receipt.unlink()
        with patch("moc_client.native_control",side_effect=TeacherCall()):
            for question in panel["primers"]:
                revisit=ask_moc(question,admissions_path=copied,grounded=True,save=False)
                item=revisit["component_curriculum"]
                assert revisit["route"]=="moc" and item["decision"]=="queued"
                pending=json.loads((mailbox/"pending"/(item["work_id"]+".json")).read_bytes())
                result=study(str(copy),pending)
                assert result["decision"]=="verified" and result["applied_route"]=="moc"
                assert result["teacher_request_ids"]==[] and result["facet_positions"]==0
                recovered.append(dict(component=pending["component"], verified_targets=len(result["targets"]),
                                      applied_route=result["applied_route"],positions=result["facet_positions"]))
    _save(out/"recovery.json",recovered)
    print(recovered)
elif opts.phase=="ablate":
    from moc_goods_apps import identifier
    from moc_food_science import ROOTS
    class TeacherCall(BaseException): pass
    results=[]
    # Each disposable copy loses exactly one applied component. Keep all six
    # definitions and other components available during the public request.
    with TemporaryDirectory() as arena, patch.dict(os.environ,ANPM_ROUTER_TEACHING="off"):
        for kind in ("math","economics","python",*ROOTS):
            copy=Path(arena)/kind
            shutil.copytree(store.path,copy)
            goods=kind not in ROOTS
            checkpoint=copy/(identifier(kind)+".apm") if goods else copy/"food-science-v1"/(str(ROOTS.index(kind))+".bin")
            checkpoint.unlink()
            target=panel["applications"][0 if goods else 1][1]
            with patch("moc_client.native_control",side_effect=TeacherCall()):
                try:
                    result=ask_moc(target,admissions_path=ram_admission_store(copy),grounded=True,save=False)
                except TeacherCall:
                    results.append(dict(removed=kind,prompt=target,decision="deferred before teacher execution"))
                else:
                    raise AssertionError(("Unexpectedly accepted after removing applied component",kind,result.get("answer")))
    _save(out/"ablation.json",results)
    print(results)
else:
    class TeacherCall(BaseException): pass
    checks=[]
    with patch("moc_client.native_control",side_effect=TeacherCall()):
        for id,row in enumerate(panel["applications"]):
            kind,prompt,*expected=row
            reply=ask_moc(prompt,admissions_path=store,grounded=True,save=False)
            _save(out/f"application-{id}.json",reply)
            assert reply["route"]=="moc" and not reply["foreground_teacher_calls"]
            if kind=="app":
                artifact=out/"linen-receipt.py"
                artifact.write_text(reply["goods_app"]["source"])
                executed=subprocess.run(["/usr/bin/python3",str(artifact),*expected[0]],text=True,capture_output=True,timeout=4)
                assert executed.returncode==0 and executed.stdout.splitlines()==expected[1]
                observed=executed.stdout.splitlines()
            else:
                edges=reply["food_science"]["paths"][0]
                observed=[edges[0]["start"]]+[e["end"] for e in edges]
                assert observed==expected[0] and len({e["root"] for e in edges})==3
            checks.append(dict(prompt=prompt,result=observed,elapsed_ms=reply["elapsed_ms"],positions=0))
        for q in panel["controls"]:
            try:
                reply=ask_moc(q,admissions_path=store,grounded=True,save=False)
            except TeacherCall:
                checks.append(dict(prompt=q,result="deferred before teacher execution"))
            else:
                raise AssertionError(("Unexpectedly accepted",q,reply.get("answer")))
    _save(out/"evaluation.json",checks)
    print(checks)
