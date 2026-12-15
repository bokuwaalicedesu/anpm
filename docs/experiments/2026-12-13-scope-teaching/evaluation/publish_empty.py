"""Show the ordinary first request and the automatically learned scope on an empty profile."""
import json
from publish import STUDY, write


def main():
    directory=STUDY/"acquisition/from-empty"
    def load(name): return json.loads((directory/name).read_bytes())
    before,after=(load(x+".json")["state"] for x in ("start","end"))
    lesson=load("Q08.json")
    offline=load("../from-empty-offline.json")
    if before["checkpoints"] or offline["socket_attempts"]:
        raise ValueError("Expected an empty starting store and disconnected verification")
    checkpoints=len(after["checkpoints"])
    cases=[]
    for row in offline["rows"]:
        c=row["case"]
        good=row["answer"]==c["expected"]+"." if c["expected"] else row["status"]=="deferred"
        cases.append(dict(name=c["id"],group="Disconnected after learning",expected=c["expected"] or "Defer",predicted=row["answer"] or "Deferred",correct=good,
            details=dict(prompt=c["prompt"],after_answer=row["answer"],reason=row["reason"],route=row["status"],elapsed_ms=row["ms"],teacher_decode=row["decode_rows"],stages=row["stages"])))
    timed,wait=lesson["elapsed_ms"],lesson["ms_from_answer_to_review"]
    overview=dict(purpose="Does a truly empty ANPM learn the relationship without manual admission?",
        baseline="One ordinary request starts with zero stored checkpoints and zero router rules.",
        candidate="The normal background worker qualifies the arithmetic graph and the reference to the box. A separate reopened profile then handles two requests with Inkling disconnected.",
        method="The ordinary teacher response, automatic job receipt and elapsed foreground and background times are recorded separately. The offline check changes the numbers and changes the referenced box.",
        result=f"{checkpoints} checkpoints after one original request. {sum(c['correct'] for c in cases)}/{len(cases)} after-teaching checks passed.",limits="One empty training run. The two follow-up questions are demonstration cases. The independently sealed scope panel is a separate study.")
    write(directory/"desktop-study.json",dict(schema="anpm.desktop-study.v1",iteration="scope-teaching",title="Starting with empty memory",description=overview["purpose"],
        overview=overview,arm_names=["Before learning","After automatic learning"],cases=cases,pairs=[],metrics=[
            dict(label="Foreground answering time",value=f"{timed/1000:.3f} s",scope="Caller time through the first ordinary Inkling fallback"),
            dict(label="Additional wait for learning",value=f"{wait/1000:.3f} s",scope="From the end of the foreground answer to the background worker's completed review"),
            dict(label="Persistent records",value=f"0 → {checkpoints}",scope="Arithmetic graph and qualified scope relation")],
        method=[dict(label="Original prompt",value=lesson["case"]["prompt"]),dict(label="Original answer",value=lesson["response"]["answer"]),
                dict(label="Admission decision",value=lesson["review"]["reason"])],
        sources=["Q08.json","start.json","end.json","../from-empty-offline.json"]))
    print(overview["result"])


if __name__=="__main__":
    main()
