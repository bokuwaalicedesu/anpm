"""Expose the batch-level timing, lesson decisions and independent checks in the native desktop."""
from importlib.util import spec_from_file_location, module_from_spec
from grade import D, read, write

spec=spec_from_file_location("public_publisher", D.parent/"2026-12-14-phase3-resumed"/"publish.py")
publisher=module_from_spec(spec)
spec.loader.exec_module(publisher)
publisher.ROOT=folder=D/"public"
metric=publisher.metric


def build():
    aggregate=read(folder/"measured.json")
    summary=aggregate["summary"]
    assert summary["sources"]==16
    total=summary["charges"]["all"]
    study=dict(schema="anpm.desktop-study.v1",iteration="text-relations",
        title="Phase 3 · Public lessons 194–209",
        description="Two groups of eight examples went to Inkling. Each requested skill was tested again with different wording or inputs.",
        arm_names=["Before public batch","After public batch"],
        metrics=[
            metric("Original source questions","0/16 → 0/16","Completed local responses. Every original prompt needed the teacher."),
            metric("Independent variants","0/16 → 0/16","Completed local responses on the paired changes."),
            metric("Changed conditions","8/8 deferred","All eight examples with changed requirements or missing information required assistance."),
            metric("Teacher work",f"{total['calls']} calls",f"{total['prompt']:,} prompt and {total['decode']:,} decode positions including retries and extra reviews."),
            metric("Median answer time",f"{summary['median_foreground_ms']/1000:.3f} s","Original foreground teacher responses."),
            metric("Minimum available RAM",", ".join(f"{k.replace('_',' ')} {p:.1f}%" for k,p in summary["minimum_available_percent"].items()),"Training stops at the 10% reserve."),
        ],pairs=[],cases=[],sources=["before-checks.json","after-checks.json","measured.json"])
    study["overview"]=dict(
        purpose="How much can ANPM learn from the next 16 public prompts during the ordinary teaching loop?",
        architecture="Inkling answers each question. ANPM then checks whether the lesson can safely produce that kind of answer on other inputs.",
        baseline="The growing ANPM before each public batch.",
        candidate="After that batch and its automatic reviews. This comparison is separate from the two-person text lessons.",
        method="Disable Inkling. Repeat each source, ask a different version and try eight related controls. The Cases tab includes the original teacher responses.",
        result="All 16 teacher answers finished. None of the originals or variants had a local answer. All eight controls deferred.",
        limits="A completed teacher answer alone is insufficient to certify an executable procedure. The topical extraction study tests different questions.")
    study["method"]=[
        dict(label="Review decisions",value="Thirteen lessons lacked a verified binding. Three were ambiguous or compound. No local answer passed on the original prompts."),
        dict(label="Timing",value="Both columns measure offline request time. When ANPM needs Inkling, the timer stops at that decision."),
        dict(label="Symbols",value="R identifies a repeated source. F identifies its changed partner. C identifies an independent boundary check."),
        dict(label="Cost",value="Model work includes the initial context-limit retry for source 209 and three incidental count-model probes.")
    ]
    for name in sorted(aggregate["batches"]):
        publisher.add_batch(study,name)
        base=folder/name
        controls=[]
        for tag in ("before","after"):
            source=f"controls-{tag}.json"
            evidence=read(base/source)
            assert not evidence["socket_attempts"]
            controls.append(evidence["rows"])
            study["sources"].append(name+"/"+source)
        for i,(a,b) in enumerate(zip(*controls,strict=True)):
            c=a["case"]
            assert c==b["case"] and a["status"]==b["status"]=="deferred"
            key="C"+str(c["ordinal"])+"."+str(i+1)
            title=key+" · Changed scope"
            left,right=publisher.arm(a),publisher.arm(b)
            for side in (left,right):
                side.update(grade="Safe deferral",reason=c["criterion"])
            study["pairs"].append(dict(id=key,name=title,prompt=c["prompt"],baseline=left,candidate=right))
            study["cases"].append(dict(name=title,group="Scope control",outcome="Safe deferral",
                predicted="Offline deferral",expected=c["criterion"],correct=True,route_explanation=c["criterion"],
                details=dict(prompt=c["prompt"],case_id=key)))
    baseline=read(folder/"renewal/summary.json")
    n=baseline["attempts"]
    study["metrics"].append(metric("Old counting questions · changes",f"{len(baseline['differences'])}/{n}",
        "All questions were retested after the incidental counting reviews. The number counts changes in the result."))
    study["sources"].append("renewal/summary.json")
    if (folder/"activated-checks.json").exists():
        result=read(folder/"activated-checks.json")["summary"]
        for key,label in [("repeat","Originals"),("fresh","Variants"),("controls","Controls")]:
            row=result[key]
            n=row["status"].get("local",0)
            study["metrics"].append(metric("After further lessons · "+label,f"{n}/{row['observations']} local",
                                            "Further retest on a copy of the activated store. Local count is coverage."))
        study["sources"].append("activated-checks.json")
        study["metrics"].append(metric("Including travel and related lessons","201 calls · 75,280 positions",
                  "Includes ordinary public reviews, three-input training, language coaching and the clause comparisons."))
        study["overview"]["limits"]="After focused training, source 194 returned 9 miles. Only 1/16 original and 0/16 changed public questions received local answers on that retest."
    assert len(study["cases"])==40
    write(folder/"desktop-study.json",study)


if __name__=="__main__":
    build()
