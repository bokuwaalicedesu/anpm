"""Build the native inventory experiment from its original, frozen, and live receipts."""
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE/name).read_text())


def label(row):
    if row.get("teacher_attempts"):
        return "Deferred to Inkling (transport intercepted)"
    return "ANPM only" if row["route"]=="moc" else row["route"]


def summary(row):
    return {"Route":label(row), "Answer":row["answer"], "Admission decision":row["admission"]["decision"],
            "Deferral reason":row["admission"].get("reason") or row.get("reason"),
            "Teacher attempts":len(row["teacher_attempts"]), "Request ms":round(row["elapsed_ms"],3)}


def main():
    panel=read("panel.json")
    fingerprint=sha256((HERE/"panel.json").read_bytes()).hexdigest()
    before=read("before.json"); final=read("final.json"); verified=read("verified.json")
    for arm in (before,final,verified):
        assert arm["panel_sha256"]==fingerprint
        assert [row["case"] for row in arm["rows"]]==[p[0] for p in panel]
    live=read("live-final.json")["rows"]
    assert live[0]["admission"]["decision"]=="admitted" and all(r["route"]=="moc" for r in live[1:])
    historical=read("actual-history.json")
    by_id={r["id"]:r for r in historical}
    personal=[r for r in read("personal.json") if r["source_id"] in by_id]
    outcomes=[]
    for arm in (before,final,verified):
        supported=[r for r in arm["rows"] if r["expected"] is not None]
        controls=[r for r in arm["rows"] if r["expected"] is None]
        outcomes.append((sum(r["route"]=="moc" for r in supported),sum(r["answer"]==r["expected"] and r["route"]=="moc" for r in supported),
                         sum(bool(r["teacher_attempts"]) and r["route"]!="moc" for r in controls)))
    assert outcomes==[(6,3,9),(11,11,9),(11,11,9)]
    names={"original":"Screenshot · three apples, eat two","standard":"Repeated unit with a question auxiliary",
           "new-numbers":"Changed quantities","ellipsis":"Shared subject and omitted unit",
           "contextual-pronoun":"A single antecedent","singular-operand":"Singular second operand",
           "zero":"Zero remaining","expression":"Explicit subtraction producing one apple",
           "expression-singular":"Singular second operand in explicit subtraction",
           "new-unit":"Explicit subtraction with pears","no-unit":"Signed subtraction without a unit",
           "different-owner":"Different owners","different-unit":"Inconsistent units","wrong-goal":"Different requested result",
           "negation":"Negated action","unknown-action":"Unlearned action","other-unit-story":"Unlearned action–unit pair",
           "negative-inventory":"Impossible remaining inventory","two-steps":"Second inventory action","unbound-pronoun":"Multiple possible antecedents"}
    cases=[]
    for (key,prompt,expected),b,a in zip(panel,before["rows"],final["rows"]):
        assert prompt==a["prompt"]==b["prompt"]
        positive=expected is not None
        correct=(a["answer"]==expected and a["route"]=="moc") if positive else bool(a["teacher_attempts"]) and a["route"]!="moc"
        details={"User request":prompt,"Before change":summary(b),"After change":summary(a),
                 "Exact grammatical answer":expected if positive else "Outside this pathway",
                 "Evidence scope":"The transport was intercepted. A deferred row measures the route decision only."}
        if key=="original":
            details["Original desktop (real teacher)"]=[{"Answer":v["old_answer"],"ms":v["old_ms"],"old receipt":v["source_id"]} for v in personal if v["request"]==prompt]
            details["Corrected personal repeats"]=[{"Answer":v["answer"],"ms":v["local_ms"],"Inkling positions":v["teacher_positions"]} for v in personal if v["request"]==prompt]
        cases.append(dict(name=names[key],group="Compatible wording" if positive else "Deferral controls (9)",
                          expected=expected if positive else "Defer to Inkling",predicted=a["answer"] if positive else label(a),
                          outcome="Exact answer" if positive and correct else "Correctly deferred" if correct else "Failed",
                          correct=correct,details=details))
    pairs=[]
    for k,v in enumerate(personal,1):
        h=by_id[v["source_id"]];orig_local=h["route"]=="moc"
        pairs.append({"id":"personal-"+str(k),"name":"Screenshot request · repeat "+str(k) if v["request"]==panel[0][1] else "Explicit subtraction",
              "prompt":v["request"],"baseline":{"elapsed_ms":v["old_ms"],"route_kind":"anpm_only" if orig_local else "fallback",
              "positions":h["prompt_rows"]+h["decode_rows"],"grade":h["answer"],"timing_scope":"Original personal desktop request"},
              "candidate":{"elapsed_ms":v["local_ms"],"route_kind":"anpm_only","positions":sum(v["teacher_positions"]),
              "grade":v["answer"],"timing_scope":"Separate corrected personal request"}})
    cold=live[0];qual=cold["qualification"]
    study=dict(schema="anpm.desktop-study.v1",iteration="desktop-learning",title="Which inventory wordings reach the learned subtraction?",
      description="Follow the three-apple screenshot, its grammatical result, and nine requests that must defer.",
      overview=dict(purpose="Can new phrasing find the previously learned subtraction and return a grammatically correct count?",
       architecture="The binder checks the two operands, owner and count unit, then executes the admitted action. Its output formatter agrees with the result.",
       baseline="Frozen public harness and scratch copy of personal pathways, with attempted teacher calls recorded and intercepted.",
       candidate="Same twenty prompts and initial pathways after the inventory binding and number-agreement changes.",
       method="Count supported local answers, exact wording and deferrals separately. Confirm real teaching, qualification and reopened transfer in a second study arm.",
       result="Local service rose from 6/11 to 11/11. Exact grammatical answers rose from 3/11 to 11/11. Both versions deferred all nine controls.",
       limits="A development regression set with one observation per row. Stubbed fallbacks cannot estimate teacher response latency. Timing pairs use actual personal requests from separate sessions."),
      arm_names=["Historical personal desktop","Corrected personal desktop"],cases=cases,pairs=pairs,
      metrics=[dict(label="Compatible requests served locally",value="6 / 11 → 11 / 11",scope="Route-only check on the frozen wording panel."),
       dict(label="Exact grammatical results",value="3 / 11 → 11 / 11",scope="Exact string comparison includes singular/plural agreement and the requested remainder."),
       dict(label="Unsupported controls deferred",value="9 / 9 → 9 / 9",scope="The Cases tab lists each of the nine. These are routing outcomes; the panel intercepted the teacher."),
       dict(label="Real Inkling teaching",value=f"{cold['elapsed_ms']:.1f} ms",scope=f"Includes {cold['ordinary_wall_ms']:.1f} ms for the original teacher and {qual['elapsed_ms']:.1f} ms for two qualification prompts."),
       dict(label="Reopened after teaching",value=f"{len(live)-1} / {len(live)-1} local",scope="Original request and two changed forms, each with zero Inkling positions.")],
      method=[dict(label="Screenshot",value="Both original personal calls returned “You have 1 apple left.” and rejected a prose lesson. A separate explicit subtraction returned “1 apples.”"),
       dict(label="Comparisons",value="The Cases tab shows the before and after route and exact text per question. The Paired timings tab uses the real personal calls."),
       dict(label="Independent qualification",value=f"Two additional Inkling calls evaluated {qual['prompt_positions']} prompt and {qual['decode_positions']} decode positions. An empty-store admission required those checks."),
       dict(label="Frozen inputs",value=f"Panel SHA-256 {fingerprint}")],
      sources=["README.md","panel.json","actual-history.json","personal.json","before.json","after.json","final.json","verified.json","live-empty.json","live-final.json","exercise.py","report.py"])
    (HERE/"desktop-study.json").write_text(json.dumps(study,indent=2,ensure_ascii=False)+"\n")


if __name__=="__main__":
    main()
