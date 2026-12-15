"""Post-exam audit of what the nominated reader could identify. Never writes admissions."""
from collections import Counter
from pathlib import Path
import sys

from grade import HERE,read,write,score
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from moc_ram import RamAdmissions
from moc_role_projection import readers, parse, read_field

LABELS={
    "format": "The strict form check did not extract two eligible names and a single supported sentence.",
    "both": "Neither the whole question nor the event wording matched a learned form.",
    "event": "The question matched, but the event wording did not.",
    "question": "The event matched, but the question wording did not.",
    "different": "The question and event had no common reader.",
    "conflict": "Several readers claimed this question and event.",
    "matched": "The same reader matched both forms and supplied two role codes.",
    "rejected": "A reader matched both components but the complete request was declined.",
    "broader": "The deployed reader bound this request through an additional rule.",
}


def diagnose(group,arm):
    folder=HERE/group
    facts=read(folder/f"{arm}.json")
    db=RamAdmissions(Path(facts["store"]))
    models=list(readers(db))
    counts=Counter()
    reasons={}
    details=[]
    for row,event in zip(score(folder,arm),facts["rows"],strict=True):
        if not row["eligible"]:
            continue
        terms=parse(event["case"]["prompt"])
        qids=sorted(i for i,r in models if terms and read_field(r,"q",terms["question"]))
        eids=sorted(i for i,r in models if terms and read_field(r,"e",terms["event"]))
        overlap=set(qids)&set(eids)
        condition=("format" if not terms else "both" if not qids and not eids else
                   "event" if not eids else "question" if not qids else "different" if not overlap else
                   "conflict" if len(overlap)>1 else "matched" if row["local"] else "rejected")
        if row["local"] and condition!="matched":
            condition="broader"
        obs=row["evidence"]
        transformations=[key for key in ("question","event") if obs.get("matched_"+key) != obs.get(key)]
        details.append(dict(id=row["id"],question_slots=qids,evidence_slots=eids,step=condition,
                            transformed=transformations))
        reasons[row["id"]]=LABELS[condition]
        counts[condition]+=1
    model_sizes=[dict(topic=r["topic"],slot=i,n_questions=len(r["q"]),n_events=len(r["e"]),table=r["table"]) for i,r in models]
    write(folder/f"{arm}.reasons.json",reasons)
    write(folder/f"{arm}.measurements.json",dict(by_stage=counts,details=details,readers=model_sizes))
    print(group,arm,dict(counts))


if __name__=="__main__":
    diagnose(*sys.argv[1:])
