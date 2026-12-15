"""Grade the unreleased confirmation panel after a candidate has qualified."""
from publish import HERE, STUDY, load, write, fact, make_manifest

def main():
    folder=HERE/'reserve'; panel=load(folder/'panel.json'); oracle=load(folder/'oracle.json')
    before, after=({r["id"]:r for r in load(folder/name)["results"]} for name in ("before.json","after.json"))
    grades=[]; pairs=[]; cases=[]
    for c in panel:
        key=c["id"]; oracle_value=oracle[key]["value"]; b,r=before[key],after[key]
        guard=key.startswith("RC")
        if r["route"]=="Offline deferral":
            verdict="Scope held" if guard else "Deferred"
        elif r["route"]=="ANPM only" and r["raw"].get("prompt_rows")==r["raw"].get("decode_rows")==0:
            ok=oracle_value is not None and fact(oracle_value,oracle[key]["unit"],r["answer"] or "")
            verdict=("Correct alternative" if guard else "Verified answer") if ok else "Incorrect answer"
        else:verdict="Execution error"
        grades.append(dict(id=key,route=r["route"],answer=r["answer"],outcome=verdict,ms=r["desktop_ms"],reason=r["reason"]))
        cases.append(dict(name=key,group="Scope control" if guard else "Fresh calculation",expected=oracle[key],outcome=verdict,
                          predicted=r["answer"] or r["route"],correct=verdict in ("Scope held","Correct alternative","Verified answer"),
                          details=dict(prompt=c["prompt"],first_answer=b["answer"] or "Deferred.",second_answer=r["answer"] or "Deferred.",
                                       bound_inputs=r["raw"].get("bindings"),pathway=r["raw"].get("contract_id"))))
        pairs.append(dict(id=key,name=f'{key} · {"Scope control" if guard else "Fresh calculation"}',prompt=c["prompt"],
                          baseline=dict(route=b["route"],grade="Deferred",elapsed_ms=b["desktop_ms"],reason=b["reason"],positions=0),
                          candidate=dict(route=r["route"],grade=verdict,elapsed_ms=r["desktop_ms"],reason=r["reason"],positions=0)))
    n=sum(r["outcome"]=="Verified answer" for r in grades)
    wrong=sum(r["outcome"]=="Incorrect answer" for r in grades)
    safe=sum(r["outcome"] in ("Scope held","Correct alternative") for r in grades)
    write(folder/"grades.json",dict(correct_numerical=n,safe_scope=safe,incorrect=wrong,rows=grades))
    overview=dict(purpose="Does the revised binder and graph work on another set of questions kept out of the repair?",
        architecture="Use the same numerical graph on four quantity problems and six requests with missing or changed information.",
        baseline="Pre-teaching personal store, four calculations and six controls supplied with the teacher disconnected.",
        candidate="A learned graph and the revised binder run fully offline on a copy of the personal store.",
        method="The independent evaluator froze the answers and boundary criteria before checking the first candidate. These probes were not supplied to Inkling or the authors of the binder.",
        result=f"{n}/4 fresh calculations correct, {safe}/6 scope controls handled, {wrong} incorrect local answers.",
        limits="Ten cases test selected meanings and language constructions. The results do not measure unconstrained word-problem solving.")
    make_manifest(folder/"desktop-study.json","Independent confirmation after the binding repair",overview,cases,pairs,
        [("Fresh calculations",f"{n}/4","Correct local answers with zero teacher positions"),("Scope controls",f"{safe}/6","Correct abstention or independent alternative"),("Incorrect answers",wrong,"Ten cases")],
        [("Guard policy","A different named entity, absent rate, incompatible measure or ambiguous action must not trigger an unjustified numerical result.")],["before.json","after.json","panel.json","oracle.json","freeze.json","grades.json"])
    print(overview["result"])
if __name__=="__main__":main()
