"""Publish original teacher acquisition alongside separate before/after measurements on changed wording."""
from collections import Counter
import json
import os
from pathlib import Path
from publish import STUDY, write

EXPERIMENTS = STUDY.parent
FIRST = EXPERIMENTS / "2026-12-13-phase3-after-scope"
NEXT = EXPERIMENTS / "2026-12-13-phase3-next-eight"
BATCHES = [(49,FIRST,"batch","offline-before.json","offline-after.json"),
           (57,NEXT,"batch","offline-before.json","offline-after.json"),
           (65,NEXT/"continued","batch","before.json","after.json"),
           (73,NEXT/"prospective","batch","before.json","after.json")]


def read(path): return json.loads(path.read_bytes())


def observed(row):
    local=row["route"]=="moc"
    if local and (row.get("prompt_rows")!=0 or row.get("decode_rows")!=0):raise ValueError("Unexpected teacher use")
    return dict(route="ANPM only" if local else "Offline deferral" if row["status"]=="deferred" else row["route"],
        grade="Local response" if local else "Needs Inkling", elapsed_ms=row["ms"],positions=0,
        answer=row.get("answer") or "Teacher required.",reason=row.get("reason") or "Locally served")


def publish(first, directory, batch, before_name, after_name):
    training=directory/batch/"results.json"
    remains=directory/after_name
    if first==65 and not training.is_file():
        training=next((f for f in [directory/"65-72/batch/results.json",directory/"65-72/results.json"] if f.is_file()),training)
    if not remains.is_file(): remains=directory/"offline-after.json"
    if not remains.is_file() or not training.is_file():return
    if not (directory/before_name).is_file():before_name="offline-before.json"
    old,new=(read(p) for p in (directory/before_name,remains));lessons=read(training)
    if old["panel_sha256"]!=new["panel_sha256"] or old["socket_attempts"] or new["socket_attempts"]:raise ValueError("Held-out data changed or external connection")
    pre={r["case"]["ordinal"]:r for r in old["rows"]}; post={r["case"]["ordinal"]:r for r in new["rows"]}
    taught={r["ordinal"]:r for r in lessons["rows"]}
    assert set(taught)==set(pre)==set(post)==set(range(first,first+8))
    folder=STUDY/"continued"/f"batch-{first}-{first+7}";folder.mkdir(parents=True,exist_ok=True)
    metrics=[];pairs=[];cases=[]
    decisions=Counter(); answered=0
    for i in taught:
        teacher,baseline,student=taught[i],pre[i],post[i]
        c=student["case"]
        a,b=observed(baseline),observed(student)
        review=teacher.get("review") or {}
        teacher_grade=review.get("decision") or teacher.get("admission") or "No recorded review"
        if isinstance(teacher_grade,dict):teacher_grade=teacher_grade.get("decision")
        decisions[teacher_grade]+=1
        if student["route"]=="moc":answered+=1
        detail=dict(case_id=f"T{i}",prompt=c["prompt"],frozen_criterion=c.get("criterion"),first_answer=a["answer"],second_answer=b["answer"],original_training_prompt=teacher["prompt"],
            original_teacher_answer=teacher["answer"],original_teacher_route=teacher["route"],original_teacher_ms=teacher["answer_ms"],teacher_stop=teacher["finish"],
            original_prefill=teacher["prompt_rows"],original_decode=teacher["decode_rows"],background_review_wait_ms=teacher.get("review_wait_ms"),
            learning_decision=teacher_grade,review_reason=review.get("reason"),review_issue=review.get("teaching_issue"),proposed_domain=review.get("proposed_domain"),final_reason=student["reason"])
        cases.append(dict(name=f"T{i} · {teacher['source']}", group="Fresh wording",expected=c.get("criterion"),predicted=b["grade"],correct=None,outcome=b["grade"],details=detail))
        pairs.append(dict(id=f"T{i}",name=cases[-1]["name"],prompt=c["prompt"],baseline=a,candidate=b))
    repair_path = directory / "offline-after-repair.json"
    if repair_path.is_file():
        recheck = read(repair_path)
        assert recheck["panel_sha256"] == new["panel_sha256"] and not recheck["socket_attempts"]
        repair_rows = {r["case"]["ordinal"]:r for r in recheck["rows"]}
        after_repair = sum(r["route"]=="moc" for r in repair_rows.values())
        for i,case in zip(taught,cases):
            case["details"]["after_separate_repair"] = observed(repair_rows[i])
        metrics.append(dict(label="After the separate repair",value=f"{after_repair}/8 served",scope="Same fresh prompts after the repair. The immediate post-batch score stays visible in the paired comparison."))
    initial=sum(r["route"]=="moc" for r in pre.values())
    count_text=", ".join(f"{n} {k}" for k,n in decisions.items())
    overview=dict(purpose=f"Which of the next eight public training prompts, ordinals {first}–{first+7}, produce reusable knowledge in the growing ANPM?",
        baseline="The eight changed prompts run on a pre-training copy with Inkling disconnected.",
        candidate="After the automatic teacher has reviewed the corresponding public lessons, the same frozen questions run on a separate reopened copy.",
        architecture="A normal Inkling answer can produce a teaching proposal. Local serving requires an admitted pathway and a valid binding for the current request.",
        method="Select a case for its source prompt, Inkling reply, prefill/decode counts, background decision and fresh wording. The timing pairs use the same fresh question in both columns.",
        result=f"On changed wording, ANPM served {initial}/8 before and {answered}/8 after the batch. Original teaching decisions: {count_text}.",
        limits="Local coverage records whether a response was served. Each case includes the frozen correctness criterion. A positive answer on the source prompt alone does not count as transfer.")
    if repair_path.is_file():
        overview["result"] += f" After the separate repair, ANPM served {after_repair}/8 of the same fresh prompts."
    metrics.extend([dict(label="Fresh prompts served by ANPM",value=f"{initial}/8 → {answered}/8",scope="Offline ordinary desktop inference on the same frozen fresh requests"),
            dict(label="Foreground training requests",value=f"{sum(r['answer_ms'] for r in taught.values())/1000:.3f} s",scope="Sum of the eight observed foreground calls"),
            dict(label="Wait for background reviews",value=f"{sum(r.get('review_wait_ms') or 0 for r in taught.values())/1000:.3f} s",scope="Sum of the waits recorded after each foreground request. This includes scheduling.")])
    sources=[os.path.relpath(p,folder) for p in [training,directory/before_name,remains,directory/"fresh.json"]]
    if repair_path.is_file(): sources.append(os.path.relpath(repair_path,folder))
    write(folder/"desktop-study.json",dict(schema="anpm.desktop-study.v1",iteration="scope-teaching",title=f"Phase 3 training · public prompts {first}–{first+7}",
        description=overview["purpose"],overview=overview,arm_names=["Original memory · disconnected","After training · disconnected"],
        metrics=metrics,cases=cases,pairs=pairs,method=[dict(label="Training and evaluation",value="Training uses Inkling and original public requests. Only fresh text enters the two offline comparison arms.")],sources=sources))
    print(overview["result"])


if __name__=="__main__":
    for batch in BATCHES:publish(*batch)
