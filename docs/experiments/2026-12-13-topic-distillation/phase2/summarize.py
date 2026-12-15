"""Compute Phase 2 totals from raw teacher receipts and independently scored public runs."""
import json
from pathlib import Path

from pilot import HERE, PROTOCOL, save
from moc_induced_program import evaluate
from moc_induced_teaching import active_records
from moc_admission import ram_admission_store


def read(path):
    return json.loads((HERE/path).read_bytes())


def calls_from(root, job):
    files = HERE/root/"example-induction-v1"/"jobs"/job
    return [(job+"/"+part, json.loads((files/(part+".json")).read_bytes())) for part in ("demonstrations","challenges","source-audit") if (files/(part+".json")).is_file()]


def main():
    calls=[(n,read(n+".json")["native"]) for n in ("proposals","contrast","repair-proposal")]
    calls+=calls_from("pilot-store","inkling-topic-kelvo-initial")
    calls+=calls_from("repair-store","inkling-topic-kelvo-source-repair")
    assert len({c["id"] for _,c in calls})==len(calls) and all(c.get("teacher_identity",c.get("identity",{})).get("model")=="anpm-inkling-2-mini" for _,c in calls)
    total=lambda fld:sum(c["usage"][fld] for _,c in calls)
    suggest=read("proposals.json")["native"]["structured"]
    repeat=read("repair-proposal.json")["native"]["structured"]
    new=read("repair-acquisition.json")["result"]
    old=read("acquisition.json")["result"]
    chk=read("contrast-grade.json")
    old_store=read("baseline-offline.json")
    first=read("after-offline.json")
    last=read("repair-offline.json")
    assert not any(x["network_attempts"] for x in (old_store,first,last))
    cases=[]
    for spec, b, early, after in zip(PROTOCOL["evaluation"],old_store["rows"],first["rows"],last["rows"],strict=True):
        assert spec["id"]==b["id"]==early["id"]==after["id"]
        local=(after["trace"].get("discovery") or {}).get("outputs") or {}
        cases.append(dict(id=spec["id"],prompt=spec["prompt"],expected=f'{spec["items"]} delivered washers, {spec["cents"]} cents' if "cents" in spec else "Defer",
            before=b["outcome"], before_ms=b["ms"], initial=early["outcome"],initial_ms=early["ms"],after=after["outcome"],ms=after["ms"],
            teacher_positions=0,quantity=local.get("quantity"),subtotal_cents=local.get("subtotal_cents"),
            route=after["trace"]["route"],pathways=(after["trace"].get("discovery") or {}).get("pathways",[])))
    cpositives=sum(r["after"]=="correct answer" for r in cases)
    controls=[r for r in cases if r["expected"]=="Defer"]
    estore=ram_admission_store(HERE/"repair-store")
    learned=[row for row in active_records(estore) if "kelvo" in row["aliases"]]
    sweep=sum(evaluate(learned[0]["program"],n)==5*n+2 for n in range(1,65)) if len(learned)==1 else 0
    ok=sum(v==chk["actual"][k] for k,v in chk["expected"].items())
    counts=dict(calls=len(calls),positions=total("total"),prompt_positions=total("input"),decode_positions=total("output"),
               candidate_claims=4,first_draft_unique_family_labels=len({v["family"].casefold() for k,v in suggest.items() if k.startswith("family_")}),
               directed_followup_families=2,verified_contrast_values=ok,contrast_values_total=6,admitted_programs=len(learned),first_pass_admissions=int(old["status"]=="admitted"),
               offline_correct=cpositives,offline_total=3,controls=len(controls),correct_deferrals=sum(r["after"]=="correct deferral" for r in controls),
               false_accepts=sum(r["after"]!="correct deferral" for r in controls),direct_correct=sweep if learned else None,direct_total=64 if learned else 0,wrong_prices=sum(r["after"]=="wrong answer" for r in cases),
               cumulative_correct_purchases_per_1000_teacher_positions=round(1000*cpositives/total("total"),3))
    assert counts["admitted_programs"]==int(new["status"]=="admitted")
    diag_path=HERE/"candidate-diagnostic.json"
    if diag_path.exists():
        diag=read("candidate-diagnostic.json")["fits"][-1]
        counts.update(candidate_numeric_correct=diag["checks"],candidate_numeric_total=diag["count"])
    summary=dict(title="Unit pricing curriculum: charges per washer or package", counts=counts,
        method="Inkling proposed curriculum examples around a supplied fictional unit. A contrast probe checked both price bases. The initial source was submitted unchanged. A single preregistered language-only repair returned its failure reason to Inkling. The ordinary anonymous, model-blocked public harness was scored in a private network namespace before, after initial qualification, and after repair.",
        outcome=f'{counts["first_draft_unique_family_labels"]} distinct first-draft family label across four proposals; {ok}/6 contrast values correct. The first admission was withheld. Repair {new["status"]}. Fresh pricing {cpositives}/3; {counts["correct_deferrals"]}/3 controls deferred. Trial uses an isolated copy of two real previously learned goods pathways.',
        proposals=[v for k,v in suggest.items() if k.startswith("family_")], followup_candidates=[dict(family=repeat["novel_family_"+c],contrast=repeat["contrast_"+c]) for c in ("a","b")],
        first_decision=old,repair_decision=new,results=cases, calls=[dict(stage=n,request=c["id"],usage=c["usage"]) for n,c in calls],
        sources=["protocol.json","proposals.json","contrast-grade.json","acquisition.json","repair-protocol.json","repair-proposal.json","repair-acquisition.json","baseline-offline.json","after-offline.json","repair-offline.json","candidate-diagnostic.json"])
    save(HERE/"summary.json",summary)
    print(counts)
if __name__=="__main__":
    main()
