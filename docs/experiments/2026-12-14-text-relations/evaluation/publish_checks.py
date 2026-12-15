"""Display the separate development checks and matched teacher comparisons."""
from collections import Counter
import gzip
import json
import sys

from publish import D,read,write,report,metric

HERE=D/"stress"


def block_scores(study,name,cases_file,prior,new):
    source=HERE/cases_file
    cases=read(source)
    start=read(HERE/prior/"summary.json")
    after=read(HERE/new/"summary.json")
    assert not start["contacts"] and not after["contacts"] and not start["positions"] and not after["positions"]
    initial=Counter(start["results"]["chat"])
    current=Counter(after["results"]["chat"])
    n=sum(1 for row in cases if row["expected"])
    controls=len(cases)-n
    study["metrics"].append(metric(name+" · correct names",f"{initial['correct']}/{n} → {current['correct']}/{n}",
                                   "The answer and the reported source positions match."))
    study["metrics"].append(metric(name+" · protected controls",f"{current['protected']}/{controls}",
                                   "No name supplied for a changed condition or goal."))
    dispatch = set(read(HERE/"first-report.json")["recipients_after_sending"]) if cases_file=="panel.json" else set()
    for block,statistics in sorted(after["blocks"]["chat"].items()):
        result=", ".join(f"{n} {str(k).replace('_',' ')}" for k,n in statistics.items())
        study["metrics"].append(metric(name+" · "+block,result,"All requests in this block counted."))
    study["sources"] += [cases_file,prior+"/summary.json",new+"/summary.json",new+"/traces.jsonl.gz"]
    disputed_accepted=0
    displayed=set()
    with gzip.open(HERE/new/"traces.jsonl.gz","rt") as lines:
        for case,line in zip(cases,lines,strict=True):
            row=json.loads(line)
            assert case["id"]==row["id"]
            status=row["chat"]["score"]
            if case["id"] in dispatch:
                disputed_accepted += int(status=="correct")
            key=(case["block"],status)
            if key in displayed and status not in ("false_accept","wrong_answer_or_span"):
                continue
            displayed.add(key)
            expected=(case["expected"] or {}).get("answer","Decline to select a name.")
            actual=row["chat"].get("answer") or "Needed Inkling"
            study["cases"].append(dict(name=case["block"]+" · "+case["id"],
                group=name,expected=expected,predicted=actual,outcome=status.replace("_"," ").capitalize(),
                correct=status in ("correct","protected"),details=dict(case_id=case["id"],prompt=case["prompt"],
                          reference=case.get("expected"),observed=row["chat"].get("projection"))))
    if dispatch:
        study["metrics"].append(metric("Exclude four unconfirmed deliveries", f"{current['correct']-disputed_accepted}/{n-len(dispatch)}",
            "The development panel expects four recipients of sent files. Dispatch alone does not confirm delivery. "
            f"This additional denominator excludes them. {disputed_accepted} were answered."))
    return f"{name} returned {current['correct']}/{n} verified names and protected {current['protected']}/{controls} controls."


def stress(mutations,drafts):
    study=report("Text questions · Stress tests and recombinations",
                 "Development checks of event changes, mixed teacher proposals, name swaps and unsupported questions.",
                 ["Before teaching","Current reader"])
    a=block_scores(study,"Seed changes","panel.json","personal-before",mutations)
    b=block_scores(study,"Teacher forms","authored.json","drafts-before",drafts)
    study["overview"]=dict(
        purpose="Does the reader follow role direction and decline when an event or output requirement changes?",
        architecture="The same two-person selector runs on changes derived from the initial questions and teacher proposals.",
        baseline="The earlier ANPM before text training.",
        candidate="The first nominated topic readers exercised through ordinary offline chat.",
        method="One set changes the seed request. The other combines teacher-proposed questions and events. Both include separate controls.",
        result=a+" "+b,
        limits="These questions were derived from the study’s own examples. Use the independent exams to assess unfamiliar wording.")
    study["method"]=[
        dict(label="Scope",value="Every input contributes to the Measurements tab. Cases show the first example of each outcome in each block and every wrong local acceptance."),
        dict(label="Evidence",value="The source panel and compressed traces contain the complete records. Every accepted answer must identify the right name and its original character range.")
    ]
    for stage in ("first", "second", "final"):
        data_path=HERE/("composition-"+stage)/"summary.json"
        if data_path.exists():
            matrix=read(data_path)
            for topic,conditions in matrix["results"].items():
                result=conditions["general"]["counts"]
                ambiguous=conditions["ambiguous"]["counts"]
                title="File transfer" if topic=="file" else "Sporting result"
                study["metrics"] += [
                    metric(title+" · combinations · "+stage, f"{result.get('correct',0):,}/{sum(result.values()):,}",
                           "A separate grid combines the original teacher’s question and event wording."),
                    metric(title+" · ambiguous · "+stage, f"{ambiguous.get('miss',0)}/{sum(ambiguous.values())} deferred",
                           "The event or requested role does not certify a unique answer."),
                ]
            study["sources"].append(str(data_path.relative_to(HERE)))
    for suffix in ("first", "second", "final"):
        for head,title in (("mutations","Seed changes"),("drafts","Proposals"),("sport","Sport scope")):
            if suffix=="first" and head!="sport":
                continue
            src=HERE/(head+"-"+suffix)/"summary.json"
            if not src.is_file():
                continue
            tally=Counter(read(src)["results"]["chat"])
            if not set(tally)<=set(("missed","correct","protected")):
                value=", ".join(str(v)+" "+k for k,v in tally.items())
            else:
                num=tally["correct"]
                den=tally["correct"]+tally["missed"]
                value=f"{num}/{den} correct, {tally['protected']} protected"
            study["metrics"].append(metric(title+" · "+suffix+" nomination",value,
                "Development test on the same questions. All adverse cases and outcomes are shown in the source summary."))
            study["sources"].append(str(src.relative_to(HERE)))
    write(HERE/"desktop-study.json",study)


def timing(*summaries):
    data={}
    for item in summaries:
        data.update(read(HERE/item))
    folder=D/"timing"
    folder.mkdir(exist_ok=True)
    write(folder/"source-summary.json",data)
    study=report("Text questions · Inkling versus ANPM",
        "Matched requests with different names. Every timing excludes the first call on that route.",
        ["Inkling alone","ANPM only"])
    results=[]
    for domain,row in data.items():
        name=dict(file="File recipient",contest="Contest winner",combined="Two new phrases",scoped="Tennis winner",
                  source="Sender from a receipt",passive="Tennis loser")[domain]
        stage = "After rechecking" if domain in ("source","passive") else "After coaching"
        status="Right name" if row["correct"] else "Inspect answer"
        left=dict(route="Inkling only",elapsed_ms=row["inkling_ms"],answer=row["inkling_answer"],
                  positions=row["prompt_positions"]+row["decode_positions"],
                  grade=status,timing_scope="Second ordinary bypass",reason="ANPM was switched off.")
        a,b=row["source_span"]
        right=dict(route="ANPM only",elapsed_ms=row["anpm_median_ms"],answer=row["anpm_answer"],
                  positions=0,grade="Name + span",timing_scope="Median of five warm offline requests",
                  reason=f"{stage}. {row['anpm_answer']} appears at characters [{a}, {b}) of the original prompt.")
        study["pairs"].append(dict(id=domain,name=name,prompt=row["prompt"],baseline=left,candidate=right))
        study["cases"].append(dict(name=name, group=stage,expected=row["target"],predicted=row["anpm_answer"],
             outcome=status,correct=row["correct"],details=dict(case_id=domain,**row)))
        result=f"{row['inkling_ms']/1000:.3f} s → {row['anpm_median_ms']:.3f} ms"
        study["metrics"].append(metric(name,result,f"{stage}. Inkling reused {row['cached_positions']} cached prompt positions."))
        results.append(name+" "+result)
    study["overview"]=dict(
        purpose="Compare time to return a person’s name with or without the trained text reader.",
        architecture="Inkling runs the whole model on bypass. ANPM selects a text span from the live request.",
        baseline="The second of two identical requests to Inkling with ANPM disabled.",
        candidate="Use the median of five local requests after one warm-up. Inkling is disconnected.",
        method="Start each call with empty conversation history. Check both visible answers against the requested name.",
        result=("All six local readings and teacher answers matched. "+results[0]+"." if len(data)==6 and all(r["correct"] for r in data.values()) else ". ".join(results)+"."),
        limits="Inkling can return more words. These timings describe requests that ANPM already knows how to answer.")
    study["method"]=[dict(label="Evidence",value="Each timer covers the entire application request, excluding teaching."),
        dict(label="Which version?",value="The tennis loser and file sender use the rechecked readings. The other four use the previous readers after coaching."),
        dict(label="Number of trials",value="Inkling time is a single second run. Local time is a median from five runs. Neither is a population-wide performance guarantee.")]
    study["sources"]=["source-summary.json"]
    write(folder/"desktop-study.json",study)


if __name__=="__main__":
    {"timing":timing,"stress":stress}[sys.argv[1]](*sys.argv[2:])
