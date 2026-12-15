"""Teach the growing ANPM from a versioned numerical curriculum and resume by lesson."""
import argparse
from functools import partial
import json
from pathlib import Path

from moc_admission import admission_store
from moc_curriculum import CurriculumTrainer, fingerprint, write_durable
from moc_curriculum_numeric import teacher, compile_job
from moc_ram import RamAdmissions


def curriculum(path):
    manifest = json.loads(path.read_bytes())
    if (manifest.get("schema") != "anpm.curriculum.v1" or not manifest.get("id") or not manifest.get("source")
            or not isinstance(manifest.get("examples"),list) or not manifest["examples"]):
        raise ValueError("Expected an anpm.curriculum.v1 manifest with id, source and examples")
    ids = set()
    for example in manifest["examples"]:
        percentage = example.get("domain") == "percentage_change"
        for key in (("id","prompt") if percentage else ("id","prompt","base","parameter","operation")):
            if not isinstance(example.get(key),str) or not example[key].strip():
                raise ValueError(f"A curriculum example needs a nonempty {key}")
        if not percentage and example["operation"] not in {"flat_fee","discount"}:
            raise ValueError(f"No installed money compiler for {example['operation']!r}")
        if example["id"] in ids:
            raise ValueError(f"Duplicate lesson id {example['id']!r}")
        if example.get("split", "train") != "train":
            raise ValueError(f"Lesson {example['id']!r} is in the evaluation split")
        ids.add(example["id"])
    return manifest


def report(**event):
    print(json.dumps(event, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--journal", type=Path, help="Resume this journal in the configured growing store")
    parser.add_argument("--endpoint", help="Local ordinary Inkling service URL")
    parser.add_argument("--retry-failed", action="store_true", help="Retry failed compilation using its saved answer")
    args = parser.parse_args()
    lessons = curriculum(args.manifest)
    store = admission_store()
    if not isinstance(store,RamAdmissions):
        raise RuntimeError("Training requires the persistent RAM-backed ANPM")
    folder = args.journal or store.path / "curriculum" / args.manifest.stem
    with CurriculumTrainer(folder, store, partial(teacher, endpoint=args.endpoint), compile_job) as trainer:
        # The captured manifest identifies the provenance of the prompts and their expected roles.
        snapshot = folder / ("manifest-" + fingerprint(lessons) + ".json")
        if not snapshot.exists():
            write_durable(snapshot, lessons)
        report(event="curriculum", curriculum=lessons["id"], manifest_sha256=fingerprint(lessons),
               checkpoint_directory=str(store.path), journal=str(folder), examples=len(lessons["examples"]))
        jobs = []
        with trainer.foreground():
            for example in lessons["examples"]:
                receipt = trainer.teach(example)
                jobs.append((example["id"],receipt["job_id"]))
                report(event="answer", id=example["id"], job_id=receipt["job_id"],
                       answer=receipt["answer"].get("answer"), resumed=receipt["reused_job"],
                       teacher_ms=receipt["teacher_wall_ms"], response_ready_ms=receipt["response_ready_ms"],
                       durable_handoff_ms=receipt["enqueue_ms"], foreground_ms=receipt["foreground_ms"])
        successful = True
        for example_id, job_id in jobs:
            result = trainer.wait(job_id)
            if result["status"] == "failed" and args.retry_failed:
                trainer.retry(job_id)
                result = trainer.wait(job_id)
            report(event="qualification", id=example_id, job_id=job_id, status=result["status"],
                   attempts=result["attempts"], training_ms=result["training_ms"],
                   reason=result.get("error") or result["result"].get("reason"))
            successful = successful and result["status"] in {"known", "admitted"}
    return 0 if successful else 1


if __name__ == "__main__":
    from moc_training_supervisor import training_cli
    raise SystemExit(training_cli(main, Path(__file__).resolve()))
