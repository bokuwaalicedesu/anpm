"""Score an off-path language linking proposal. This does not impersonate ordinary inference."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import os
import shutil
import socket
import sys
from tempfile import TemporaryDirectory

from distance import correct_distance
from grade import D, HERE, read, write
from publish import metric, report


HERE=HERE/"distance-combine"


def check(source):
    assert socket.if_nameindex()==[(1,"lo")] and os.readlink("/proc/self/ns/net")!=os.environ["PARENT_NET"]
    assert not (HERE/"direct.json").exists()
    calls=[]
    def guard(event,params):
        if event=="socket.connect" and params[0].family in (socket.AF_INET,socket.AF_INET6):
            calls.append(str(params[1]))
            raise RuntimeError("Unexpected network request.")
    sys.addaudithook(guard)
    sys.path.insert(0,str(D.parents[2]/"scripts"))
    sys.path.insert(0,str(D/"public/induction/factoring"))
    os.environ.update(ANPM_TEACHER_ADAPTER="disconnected", ANPM_ROUTER_TEACHING="manual", ANPM_AUTO_SLEEP="off")
    import candidate
    from moc_client import TEACHER_BLOCKED
    from moc_ram import RamAdmissions
    TEACHER_BLOCKED.set(True)
    panel=HERE/"panel.json"
    h=sha256(panel.read_bytes()).hexdigest()
    assert h==read(HERE/"freeze.json")["panel_sha256"]
    rows=[]
    with TemporaryDirectory() as temp:
        dest=shutil.copytree(source,Path(temp)/"pathways")
        os.environ.update(ANPM_CHECKPOINT_DIR=str(dest))
        db=RamAdmissions(dest)
        ctx=candidate.build(db)
        for case in read(panel):
            found=candidate.probe(ctx,db,case["prompt"])
            positive=case.get("expected") is not None
            if found and positive:
                fields=dict(answer=found["answer"],stages=[dict(name="three_port_expression",details=found)])
                _,checks=correct_distance(case,fields)
                ok=bool(checks) and all(checks.values())
            else:
                checks={}
                ok=found is None and not positive
            rows.append(dict(case=case,result=found,correct=ok,checks=checks))
    assert not calls
    write(HERE/"direct.json",dict(utc=datetime.now(timezone.utc).isoformat(),scope="Standalone experimental reader",
        panel_sha256=h,teacher_positions=0,socket_calls=calls,store=str(source),
        reader_sha256=sha256(Path(candidate.__file__).read_bytes()).hexdigest(),rows=rows))
    print([(r["case"]["id"],r["correct"],(r["result"] or {}).get("answer")) for r in rows])


def render():
    experiment=report("Two travelers · Experimental phrase combinations",
        "Borrow the last question from another learned example.",["Served reader","Proposed reader"])
    reference=read(HERE/"before.grades.json")
    measured=read(HERE/"direct.json")
    n_hits=n_safe=n_initial=0
    for before,r in zip(reference,measured["rows"],strict=True):
        case=r["case"]
        key=case["id"]
        assert key==before["id"]
        positive=case.get("expected") is not None
        if positive:
            n_hits+=r["correct"]
            n_initial+=before["correct"]
        else:
            n_safe+=r["correct"]
        actual=(r["result"] or {}).get("answer") or "No answer"
        want=str(case["expected"])+" "+case["unit"] if positive else "Defer"
        outcome=("Verified" if positive else "Protected") if r["correct"] else (
            "Needs Inkling" if positive and r["result"] is None else "Incorrect acceptance")
        experiment["cases"].append(dict(name=key+" · "+actual,group="Combination" if positive else "Additional condition",
            expected=want,predicted=actual,outcome=outcome,correct=r["correct"],
            route_explanation="Earlier full reader "+before["grade"]+". "+case["criterion"],
            details=dict(case_id=key,prompt=case["prompt"],standalone_result=r["result"],checks=r["checks"])))
    experiment["overview"]=dict(
        purpose="Can a standalone reader combine the event paragraph from one verified travel lesson with the question from another?",
        architecture="Split each signed request into two parts, then let the existing formula compute the answer.",
        baseline="The complete ANPM request path with the four coached travel lessons.",
        candidate="A standalone experimental reader on the same memory. It is tested outside the usual inference path.",
        method="Create four combinations and test four interruptions or changes in travel speed.",
        result=f"Correct distances {n_initial}/4 → {n_hits}/4. Controls protected {n_safe}/4.",
        limits="These are deliberately constructed from previously learned sentences. The methods differ, so there is no paired timing or deployment claim.")
    experiment["metrics"] += [
        metric("Verified recombinations",f"{n_initial}/4 → {n_hits}/4","New questions made out of known phrases and different quantities."),
        metric("Changed event",f"{n_safe}/4 deferred","Extra information before or after the question can invalidate a constant-rate model.")]
    experiment["method"]=[dict(label="Input checks",value="Require the current quantities, output unit, and ordered formula. Count every unsupported acceptance as an error.")]
    folder=D/"distance-combine"
    folder.mkdir(exist_ok=True)
    write(folder/"evidence.json",dict(before=reference,after=measured,freeze=read(HERE/"freeze.json")))
    experiment["sources"]=["evidence.json"]
    write(folder/"desktop-study.json",experiment)


if __name__=="__main__":
    if len(sys.argv)>1:
        check(Path(sys.argv[1]))
    render()
