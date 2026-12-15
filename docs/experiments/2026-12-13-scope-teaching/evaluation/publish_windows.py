"""Summarize source-order batches and subsequent repairs without combining their outcomes."""
from pathlib import Path
import os
from publish import STUDY,write
from publish_batches import BATCHES,read


def main():
    rows=[];metrics=[];sources=[];dialogs=[];total_ms=0;review_ms=0
    folder=STUDY/"continued"
    for first, directory, _, _, _ in BATCHES:
        summary_path=directory/"batch-summary.json"
        if not summary_path.is_file():return
        summary=read(summary_path); assert not summary["socket_attempts"]
        finished=summary["finished"].get("eos",0)
        now=summary["offline_routes"].get("local",0)
        repaired = directory/"offline-after-repair.json"
        follow=sum(r["status"]=="local" for r in read(repaired)["rows"]) if repaired.is_file() else None
        total_ms+=summary["answer_seconds"]*1000;review_ms+=summary["primary_review_wait_seconds"]*1000
        dialogs.append(now)
        timing=f"{summary['answer_seconds']:.2f} s foreground, {summary['primary_review_wait_seconds']:.2f} s waiting for review"
        label=f"Public prompts {first}–{first+7}"
        score=f"{now}/8 fresh immediately after the batch"
        if follow is not None:score+=f"; {follow}/8 after a separate repair"
        metrics.append(dict(label=label,value=score.replace(";"," ·"),scope=timing))
        rows.append(dict(name=label,group="Source-order training",expected="Validated local answers to fresh wording",predicted=score,correct=None,
            details=dict(model_finishes=finished,foreground_seconds=summary["answer_seconds"],positions=summary["foreground_positions"],
                         asynchronous_review_wait_seconds=summary["primary_review_wait_seconds"],original_learning_decisions=summary["reviews"],
                         why_lessons_were_withheld=summary["review_reasons"],immediate_fresh_coverage=now,coverage_after_further_repair=follow,
                         timings=timing)))
        sources.append(os.path.relpath(summary_path,folder))
        if repaired.is_file():sources.append(os.path.relpath(repaired,folder))
    overview=dict(purpose="How much reusable knowledge did four consecutive eight-prompt training windows produce?",
        baseline="The same growing personal ANPM before each evaluation. Each fresh prompt is distinct from its public training source.",
        candidate="The ordinary post-batch store. Later repairs of particular mathematical families are displayed separately in each row.",
        method="All four windows have eight source-ordered prompts. Serving is tested offline and teaching uses the configured Inkling model. Training response and subsequent review wait are timed separately.",
        result=f"Across the four windows, ANPM served {sum(dialogs)}/32 fresh prompts immediately after their own window. Foreground teacher requests totaled {total_ms/1000:.1f} s and waits for review totaled {review_ms/1000:.1f} s.",
        limits="The four windows cover different topics. They share a batch size and cannot establish which batch size is optimal. The independent scope, vector, factorization and missing-information studies measure narrower tasks.")
    joint=STUDY.parent/"2026-12-13-phase3-next-eight/offline-49-80-post-counting.json"
    if joint.is_file():
        recheck=read(joint)
        assert not recheck["socket_attempts"] and len(recheck["rows"])==32
        served=[r for r in recheck["rows"] if r["status"]=="local"]
        overview["result"] += f" On a later joint rerun on the final store, {len(served)}/32 were served."
        metrics.append(dict(label="Fresh prompts served after all repairs",value=f"{len(served)}/32",scope="One common final snapshot. The served ordinal(s) were "+", ".join(str(r["case"]["ordinal"]) for r in served)+"."))
        sources.append(os.path.relpath(joint,folder))
    write(folder/"desktop-study.json",dict(schema="anpm.desktop-study.v1",iteration="scope-teaching",title="Four source-order training windows",
        description=overview["purpose"],overview=overview,arm_names=["Before a batch","After a batch"],cases=rows,pairs=[],metrics=metrics,
        method=[dict(label="Coverage after a repair",value="A case retains its immediate post-batch result when a later targeted lesson makes it executable. The repair has its own study and independent transfer questions.")],sources=sources))
    print(overview["result"])

if __name__=="__main__":main()
