"""Display independently captured Phase 3 transfer and control results in the same desktop iteration."""
import json
from pathlib import Path
from fractions import Fraction
import re
from publish import STUDY, write

SOURCE = STUDY.parent / "2026-12-13-phase3-after-scope"
STUDIES = [
  ("scalar", "Squaring a vector's length to find its self-dot product", "T47", "scalar-before.json", "scalar-after.json",
   "scalar-panel.json", "revisit-47.json", "Does a lesson on the squared length transfer to different numbers and wording while deferring other vector operations?"),
  ("factor", "Factoring a linear expression", "T61", "factor/before.json", "factor/after.json",
   "factor/panel.json", "factor/revisit-61.json", "Can ANPM reuse a verified factorization procedure across fresh coefficients and signs?"),
]


def load(name):
    return json.loads((SOURCE / name).read_bytes())


def view(row):
    route, status = row["route"], row["status"]
    local = route == "moc"
    grade = "Correct deferral" if row["expected"] is None and status == "deferred" else status.capitalize()
    return dict(route="ANPM only" if local else "Offline deferral" if status=="deferred" else "Execution error",
                grade=grade, elapsed_ms=row["ms"], positions=0, answer=row["answer"] or "Teacher required.",
                reason=row.get("reason") or grade)


def build(tag, title, source_id, prior_file, result_file, panel, source, purpose):
    root = SOURCE.parent/"2026-12-13-phase3-next-eight" if tag=="factor-confirmation" else SOURCE
    if not (root / result_file).is_file():
        return
    old_data,new_data=(json.loads((root / n).read_bytes()) for n in (prior_file,result_file))
    if old_data.get("contacts") or new_data.get("contacts"): raise ValueError("External connection")
    if tag in ("scalar-confirmation","factor-confirmation"):
        import importlib.util
        src = SOURCE.parent/"2026-12-13-phase3-next-eight/score_repairs.py"
        spec = importlib.util.spec_from_file_location("repair_grade", src)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for data in (old_data,new_data):
            assert not data["socket_attempts"]
            for r in data["rows"]:
                c = r["case"]
                expected = c.get("answer") if tag=="scalar-confirmation" else (None if c["id"].startswith("FC") else c["criterion"])
                r.update(id=c["id"], prompt=c["prompt"], expected=expected)
                if r["route"] == "moc":
                    number = re.match(r"^(-?\d+(?:\.\d+)?)(?:\.| |$)", r["answer"])
                    good = tag=="scalar-confirmation" and number and r["expected"] is not None and Fraction(number[1]) == Fraction(r["expected"])
                    if tag=="factor-confirmation":
                        good = expected and module.factor_tuple(r["answer"]) == module.factor_tuple(expected) and module.factor_tuple(expected)
                    r["status"] = "correct" if good else "wrong"
    prior, after = ({r["id"]:r for r in data["rows"]} for data in (old_data,new_data))
    assert set(prior)==set(after)
    attempt_names = {"scalar":["scalar-first-attempt.json", "scalar-acquisition/row-47.json", "scalar-worked-v1.json", "scalar-recovery.json"],
                     "factor":[*[str(p.relative_to(SOURCE)) for p in sorted((SOURCE/"factor").glob("attempt-v[0-9].json"))],"factor/recovery.json"]}.get(tag,[])
    attempt_paths = [SOURCE / n for n in attempt_names if (SOURCE / n).is_file()]
    first_checks = {r["id"]:r for path in attempt_paths for r in json.loads(path.read_bytes()).get("rows",[])}
    cases,pairs,metrics=[],[],[]
    for key, new in after.items():
        old=prior[key]
        assert old["prompt"]==new["prompt"] and old["expected"]==new["expected"]
        group="Training example" if key==source_id else "Fresh numerical" if new["expected"] is not None else "Controls"
        a,b=view(old),view(new)
        ok=new["status"]=="correct" if new["expected"] is not None else new["status"]=="deferred"
        if new["route"]=="moc": assert new["prompt_rows"]==0 and new["decode_rows"]==0
        cases.append(dict(name=key,group=group,expected=new["expected"] or "Defer",predicted=b["grade"],correct=ok,outcome=b["grade"],
            details=dict(prompt=new["prompt"],first_answer=a["answer"],second_answer=b["answer"],contract=new.get("contract"),observed_nodes=new.get("stages"))))
        if key in first_checks:
            cases[-1]["details"]["first_automatic_attempt"] = view(first_checks[key])
        if key == source_id:
            for path in attempt_paths:
                sample = json.loads(path.read_bytes())
                if sample.get("review"):
                    job = sample["review"]
                    cases[-1]["details"][path.stem] = dict(teacher_answer=sample.get("answer") or job.get("teacher_answer"),
                        foreground_ms=sample.get("answer_ms"),review_wait_ms=sample.get("review_wait_ms") or sample.get("wait_to_read_ms"),
                        decision=job.get("decision"),reason=job.get("reason"),source_request=sample.get("primary_request_id") or sample.get("id"))
        pairs.append(dict(id=key,name=key,prompt=new["prompt"],baseline=a,candidate=b))
    score={}
    for group in ("Training example","Fresh numerical","Controls"):
        rows=[c for c in cases if c["group"]==group]
        score[group]=f"{sum(c['correct'] for c in rows)}/{len(rows)}"
        metrics.append(dict(label=group,value=score[group],scope="Local correctness with Inkling disconnected. A control must defer."))
    overview=dict(purpose=purpose,baseline="A reopened copy of the growing personal ANPM before this area of the curriculum.",
        candidate="A separate reopened copy after automatic learning from the named Phase 3 training example.",
        method="One fresh conversation for each question. The scorer disables the teacher and detects socket attempts. Fresh positives and controls are separate from the training question.",
        result=f"The source question scored {score['Training example']}, fresh numerical questions {score['Fresh numerical']}, and the controls {score['Controls']}.",
        limits="These measurements cover one mathematical relationship and its declared boundaries. A disconnected deferral stops before producing a teacher answer.")
    if tag=="factor" and cases[0]["correct"] is False:
        job=load("factor/recovery.json").get("review",{})
        overview["candidate"]="The growing ANPM after the factorization lesson was reviewed. Each review required a teacher-produced answer for changed coefficients to match the independently checked expression."
        overview["result"] += " The worker withheld the lesson. " + (job.get("reason") or "")
    if tag in ("scalar","factor"):
        overview["method"] += " The development team supplied these numerical and boundary probes. A separate sealed study tests independent wording."

    if tag in ("scalar-confirmation","factor-confirmation"):
        overview["result"] = f"Fresh numerical prompts: {score['Fresh numerical']}. Boundary controls: {score['Controls']}."
        metrics = [m for m in metrics if m["label"] != "Training example"]
    folder=STUDY/"continued"/tag;folder.mkdir(parents=True,exist_ok=True)
    import os
    paths=[os.path.relpath(root / n, folder) for n in (prior_file,result_file,panel,source)]
    paths.extend(os.path.relpath(path, folder) for path in attempt_paths)
    packed = SOURCE/"packed.json"
    if tag == "factor" and (SOURCE/"factor/README.md").is_file():
        paths.append(os.path.relpath(SOURCE/"factor/README.md",folder))
    if tag in ("scalar","factor") and packed.is_file():
        name = "euclidean_self_dot" if tag=="scalar" else "factor_integer_linear_binomial"
        record = next((r for r in json.loads(packed.read_bytes())["records"] if r["contract"]["operation"]==name),None)
        if record:
            metrics.append(dict(label="Packed graph",value=f"{record['graph_bytes']} bytes",scope=f"{record['nodes']} numerical nodes and {record['edges']} operand edges"))
            metrics.append(dict(label="Saved checkpoint",value=f"{record['checkpoint_bytes']:,} bytes",scope="Graph plus qualifying record on SSD"))
            paths.append(os.path.relpath(packed,folder))
    write(folder/"desktop-study.json",dict(schema="anpm.desktop-study.v1",iteration="scope-teaching",title=title,description=purpose,
        overview=overview,arm_names=["Before teaching","After teaching"],cases=cases,pairs=pairs,metrics=metrics,
        method=[dict(label="Timing",value="Each duration covers a single ordinary desktop inference dispatch including route selection. Each local answer used zero Inkling positions.")],sources=paths))
    print(tag,overview["result"])


if __name__=="__main__":
    for params in STUDIES: build(*params)
    build("factor-confirmation","Further sealed factorization requests","","factor/offline-before.json",
          "factor/offline-after.json","factor/confirmation.json","factor/freeze.sha256",
          "Does the learned factorization procedure transfer to independently written prompts and defer requests outside its scope?")
    build("scalar-confirmation", "Further sealed vector questions", "", "confirmation/offline-before.json",
          "confirmation/offline-after.json", "confirmation/panel.json", "confirmation/freeze.sha256",
          "Does the qualified vector relationship answer another independently frozen set of positive and boundary examples?")
