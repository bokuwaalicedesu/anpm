"""Teach a new numerical root in the growing personal ANPM and verify automatic recovery."""
import json
from pathlib import Path
from runpy import run_path

from moc_admission import ram_admission_store
from moc_context_links import inventory
from moc_curriculum import CurriculumTrainer,write_durable
from moc_curriculum_numeric import compile_job,teacher
from moc_dendrite_training import discover
from moc_ram import RamAdmissions

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"benchmarks/dendrite-discovery/lesson-v1.json"
OUT=ROOT/"docs/experiments/2026-12-07-dendrite-discovery"


def snapshot(store):
    return dict(memory=store.measure(),links=[l.__dict__ for l in inventory(store.path)[0]])


def main():
    if (OUT/"training.json").exists():
        raise ValueError("First training result already exists")
    s=ram_admission_store()
    case=run_path(str(ROOT/"scripts/train-anpm.py"))["curriculum"](DATA)["examples"][0]
    if not (OUT/"before-training.json").exists():
        write_durable(OUT/"before-training.json",snapshot(s))
    with CurriculumTrainer(s.path/"curriculum",s,teacher,compile_job) as trainer:
        receipt=trainer.teach(case)
        job=trainer.wait(receipt["job_id"])
        if job["status"] not in {"admitted","known"}:
            raise ValueError(job.get("error") or job.get("result",{}).get("reason"))
        repeat=trainer.teach(case)
        if not repeat["reused_job"]:
            raise ValueError("Retry should reuse the committed teacher observation")
    raw=receipt["answer"]
    write_durable(OUT/"numeric-teacher.json",raw)
    restarted=RamAdmissions(s.path)
    check=discover(restarted)
    if check["numerical"]["registered"]:
        raise ValueError("Repeated scan registered duplicate numerical dendrites")
    report=dict(before=json.loads((OUT/"before-training.json").read_bytes()),after=snapshot(s),
                lesson=dict(job_id=receipt["job_id"],example=case,teacher_id=raw["id"],answer=raw["answer"],
                    positions=raw["positions"],teacher_wall_ms=receipt["teacher_wall_ms"],enqueue_ms=receipt["enqueue_ms"],
                    foreground_ms=receipt["foreground_ms"],training_ms=job["training_ms"],status=job["status"]),
                discovery=job["result"]["dendrite_discovery"],
                recovery=dict(reused_job=repeat["reused_job"],additional_teacher_calls=0,checks=check))
    write_durable(OUT/"training.json",report)


if __name__=="__main__":
    main()
