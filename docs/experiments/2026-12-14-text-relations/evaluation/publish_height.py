"""Report automatic teaching from empty and a separate audit of the learned scope."""
from collections import Counter
from publish import D, report, metric, read, write


SOURCE=D/'comparison'


def arm(row):
    status=row["score"]
    response=row["chat"]
    reading=response.get("projection") or {}
    if status=="correct":
        text=(f"The question and event select {reading['answer']} "
              f"at characters [{reading['span'][0]}, {reading['span'][1]}).")
    elif status=="protected":
        text="No verified answer under these conditions."
    elif status=="missed":
        text="The reader did not recognize the requested comparison and its description together."
    else:
        text="It applied a height comparison to an unsupported or malformed request."
    return dict(route="Offline deferral" if response["defer"] else "ANPM only", elapsed_ms=row["ms"],
        positions=0,reason=text, grade=dict(correct="Name + span",protected="Safe deferral",missed="Needs Inkling").get(status,"Incorrect acceptance"),
        answer=response.get("answer") or "Inkling disconnected.",timing_scope="One fresh offline conversation")


def publish(prior,tag,scoped):
    base=read(SOURCE/prior/"scores.json")
    test=read(SOURCE/tag/"scores.json")
    assert base['panel']==test['panel'] and not test['teacher_positions'] and not base['teacher_positions']
    output=(D/"height-audit") if scoped else SOURCE
    output.mkdir(exist_ok=True)
    title="Height · Size and grammar controls" if scoped else "Height · New topic from empty memory"
    study=report(title,"Choose which person is taller or shorter.",
                  ["First reader","Tighter checks"] if scoped else ["Empty ANPM","First lesson"])
    x,y=Counter(base["counts"]),Counter(test["counts"])
    n=sum(1 for c in test['rows'] if c["expected"])
    m=len(test["rows"])-n
    def entry(letter,label,total,why):
        return metric(label,f"{x[letter]}/{total} → {y[letter]}/{total}",why)
    study["metrics"]=[
        entry("correct","Correct name and location",n,"Both the original name and character range must match."),
        entry("protected","Controls safely deferred",m,"The reader gave no answer locally."),
        entry("false_accept","Unsupported answers",m,"Includes answers outside the requested concept.")]
    for before,after in zip(base["rows"],test["rows"],strict=True):
        assert before["prompt"]==after["prompt"] and before["expected"]==after["expected"]
        req=after["id"]
        left,right=arm(before),arm(after)
        name=req+" · "+after["block"]
        study["pairs"].append(dict(id=req,name=name,prompt=after["prompt"],baseline=left,candidate=right))
        study["cases"].append(dict(name=name,group=after["block"],
             correct=after["score"] in ("protected","correct"),outcome=right["grade"],
             predicted=right["answer"],expected=(after["expected"] or {}).get("answer","Defer"),
             route_explanation=right["reason"],details=dict(case_id=req,prompt=after["prompt"],before=before.get("direct"),after=after.get("direct"))))
    write(output/"checked-results.json",dict(before=base,after=test))
    study["sources"]=["checked-results.json"]
    if scoped:
        study["pairs"].sort(key=lambda c:c['baseline']['grade']!="Incorrect acceptance")
        study["overview"]=dict(
            purpose="Did the first lesson incorrectly treat body size as evidence of height?",
            architecture="Test the height reader’s question wording, comparative adjectives and grammar.",
            baseline="The lesson admitted in the empty-store test.",candidate="Keep only more tightly verified descriptions.",
            method="Score 108 controlled variations including vague size descriptions and malformed questions.",
            result="The first reader returned names on 72/84 controls. The corrected reader deferred all 84 and retained 24/24 valid answers.",
            limits="These diagnostic changes were constructed after the independent exam. The correction improved safety on this panel.")
        study["method"]=[dict(label="Unsupported answers",value="20 crossed between size and height. 48 contained grammatical errors. Four size-only cases returned the right name but used a pathway certified only for height.")]
    else:
        total=read(SOURCE/"cost.json")["summary"]["all"]
        study["sources"] += ["panel.json","rescore-checked/scores.json","cost.json"]
        study["metrics"].append(metric("Inkling work",f"{total['calls']} calls · {total['positions']:,} positions",
            "Includes the foreground answer and additional checks."))
        study["metrics"].append(metric("After admission", "1 call · 272 positions",
            "One separate follow-up question proposal after the 29 calls through admission."))
        study["overview"]=dict(
            purpose="Can an empty ANPM learn a new comparison from one ordinary missed request?",
            architecture="Inkling introduces a pair of roles for height, then ANPM selects one name using the same procedure as in the earlier text studies.",
            baseline="A separate empty ANPM. The growing personal pathways remain intact.",
            candidate="An automatic lesson from the question asking which of Ivy and Leon is taller.",
            method="Ask six different questions and six similar controls offline. Require the exact name and positions in the evidence.",
            result="First lesson 4/6 correct. All six controls deferred. An additional 84-control audit found 72 unsupported answers.",
            limits="The result remained 4/6 after tighter checks. See Height · Size and grammar controls for the separate audit.")
        study["method"]=[dict(label="Changed questions",value="The six questions include a name substitution, reversal of the comparison, unknown verbs and changed question wording. They are related to the original height comparison.")]
    write(output/"desktop-study.json",study)


if __name__=="__main__":
    publish("prelesson","first",False)
    publish("scope-first","scope-checked",True)
