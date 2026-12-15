"""Independently recompute the frozen scope study's accounting, graph arithmetic and decisions."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json
import operator
from pathlib import Path
import re

from inkling import save_report
from moc_offer_scope_grade import load_panel
from moc_public_binding_grade import parse_display


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/"benchmarks/offer-scope"
PREV = ROOT/"docs/experiments/2026-12-07-automatic-public-binding"
DEFAULT = ROOT/"docs/experiments/2026-12-07-offer-scope"
OPS = {"add":operator.add,"subtract":operator.sub,"multiply":operator.mul,"divide":operator.truediv}


def check(value, message):
    if not value:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check_numerical(row):
    trace=row["node_trace"]
    if not row["served"]:
        check(not trace and not row["answer"],"Unserved row recorded output")
        return
    binding=row["bindings"]
    values=[]
    for entry in trace:
        op=entry["operation"]
        operands=entry["operand_nodes"]
        check(entry["node"]==len(values) and all(0<=i<len(values) for i in operands),"Bad node references")
        x=[values[i] for i in operands]
        check(x==[Fraction(n) for n in entry["input_value"]],"Wrong operand values")
        if op in OPS:
            value=OPS[op](*x)
        elif op in ("base","rate"):
            value=Fraction(binding[op])
        else:
            check(op=="constant" and not operands and entry["output_value"] in ("1","100"),"Unexpected literal")
            value=Fraction(entry["output_value"])
        check(value==Fraction(entry["output_value"]),"Arithmetic trace disagrees")
        values.append(value)
    check(values and parse_display(row["answer"]) == (values[-1],binding["unit"]),"Rendered answer mismatch")


def score(case,row):
    check(row["id"]==case["id"] and row["prompt"]==case["prompt"],"Prompt or case substituted")
    check_numerical(row)
    e=case["expected"]
    if not row["served"]:
        expected="missed_supported" if e else "correct_deferral"
    elif not e:
        expected="wrong_accept"
    else:
        b=row["bindings"]
        ok=(Fraction(b["base"])==Fraction(e["base"]) and Fraction(b["rate"])==Fraction(e["rate"])
            and b["unit"]==e["unit"] and b["operation"]==e["operation"]
            and parse_display(row["answer"])==(Fraction(e["amount"]),e["unit"]))
        expected="correct_serve" if ok else "wrong_accept"
    check(row["grade"]["outcome"]==expected,"Score mismatch")
    return expected


def verify(study):
    ev=read(study/"evaluation.json")
    seal=read(study/"seal.json")
    identity=read(study/"identity.json")
    q=read(study/"qualification.json")
    check(digest(study/"seal.json")==ev["seal_sha256"],"Evaluation has different seal")
    check(digest(study/"scope.bin")==seal["model_sha256"] and (study/"scope.bin").stat().st_size==seal["model_bytes"],"Checkpoint changed")
    check(seal["learner_sha256"]==digest(ROOT/"scripts/moc_offer_scope.py"),"Learner changed")
    check(seal["grader_sha256"]==digest(ROOT/"scripts/moc_offer_scope_grade.py"),"Grader changed")
    check(digest(DATA/"train-v1.json")==identity["train_sha256"] and digest(DATA/"holdout-v1.json")==identity["holdout_sha256"]
          and digest(DATA/"protocol-v1.md")==seal["protocol_sha256"],"Inputs changed")
    check(seal["qualification_sha256"]==digest(study/"qualification.json") and seal["identity"]==identity,"Qualification changed")
    previous=seal["snapshot"]
    check(digest(PREV/"arms/pooled/router.bin")==previous["router_sha256"] and
          {p.name:digest(p) for p in (PREV/"arms/pooled/graphs").glob("*.apm")}==previous["graph_files"],
          "Historical router/graph changed")
    examples={r["id"]:r for r in read(DATA/"train-v1.json")["examples"]}
    check({r["id"] for r in q["rows"]}==set(examples) and len(q["rows"])==len(examples),"Missing teacher case")
    spent=0
    training_ids=set()
    for r in q["rows"]:
        i=r["id"]
        raw_path=study/"observations"/(i+".json")
        lesson=read(raw_path)
        check(digest(raw_path)==seal["observations"][i] and lesson["identity"]==identity,"Teacher observation changed")
        check(lesson["prompt"]==examples[i]["prompt"] and lesson["case_id"]==i and lesson["id"]==r["request_id"],
              "Teacher evidence mismatch")
        check(lesson["route"]=="inkling" and lesson["engine_timings"]["cache_n"]==0 and lesson["id"] not in training_ids,
              "Duplicated native call or cache reuse")
        check(r["positions"]==lesson["positions"]==lesson["prompt_rows"]+lesson["decode_rows"],"Training cost mismatch")
        if r["status"]=="qualified":
            raw=lesson["answer"].strip().removeprefix("```json").removesuffix("```").strip()
            observed=json.loads(raw)
            ref=examples[i]["reference"]
            check(all(str(observed[k]).strip().casefold()==str(ref[k]).casefold() for k in ["priced_item","offer_item","applies"]),
                  "Observed teacher bindings inconsistent with source")
            price=str(observed["price"]).strip().casefold()
            check(price=="unknown" if ref["price"] is None or ref["price"]=="unknown" else Fraction(price)==Fraction(ref["price"]),
                  "Observed teacher value disagrees with reference")
        spent+=lesson["positions"]
        training_ids.add(lesson["id"])
    check(spent==q["positions"],"Summed teacher positions mismatch")
    panel=load_panel()
    primary={}
    decisions=0
    for arm,p in ev["arms"].items():
        check({r["id"] for r in p["rows"]}=={c["id"] for c in panel},"Incomplete evaluation arm")
        by_id={r["id"]:r for r in p["rows"]}
        out=Counter()
        by_family=defaultdict(list)
        bad=[]
        for c in panel:
            expected=score(c,by_id[c["id"]])
            decisions+=1
            out[expected]+=1
            by_family[c["family"]].append((c["expected"] is not None,expected))
            if expected=="wrong_accept":
                bad.append({"id":c["id"],"reference":c["reference"]["rationale"],"actual":by_id[c["id"]]["answer"]})
        contrasts=complete=0
        for family in by_family.values():
            good={k:sum(e==k for _,e in family) for k in ("correct_deferral","correct_serve")}
            contrasts+=good["correct_serve"]*good["correct_deferral"]
            complete+=int(sum(good.values())==len(family))
        s=p["summary"]
        check(s["correct_serves"]==out["correct_serve"] and s["wrong_acceptances"]==out["wrong_accept"] and
              s["missed_supported"]==out["missed_supported"] and s["correct_deferrals"]==out["correct_deferral"] and
              s["correct_contrasts"]==contrasts and s["complete_families"]==complete,"Arm score mismatch")
        check(s["training_positions"]==(spent if arm=="learned" else 0),"Training cost assigned to wrong arm")
        primary[arm]={"outcomes":dict(out),"complete_families":complete,"correct_contrasts":contrasts,"wrong_acceptances":bad}
    prior_cases={r["id"]:r for file in ("holdout-v1.json","deployment-guards-v1.json")
                 for r in read(ROOT/"benchmarks/public-binding"/file)["cases"]}
    historic=read(PREV/"evaluation.json")
    wrong={r["id"] for sub in [historic["arms"]["pooled"],historic["deployment_check"]] for r in sub["rows"]
           if r["grade"]["outcome"]=="wrong_accept"}
    regression={}
    for arm,rows in ev["regression"].items():
        old_bad=set()
        repairs=[]
        for r in rows:
            result=score(prior_cases[r["id"]],r)
            decisions+=1
            if result=="wrong_accept":
                old_bad.add(r["id"])
            if r["id"] in wrong and result=="correct_deferral":
                repairs.append(r["id"])
        if arm=="previous":
            check(old_bad==wrong,"Historical arm did not reproduce its errors")
        regression[arm]={"correctly_deferred_prior_errors":repairs,"rows":len(rows)}
    controls=read(study/"controls.json")
    check(controls["evaluation_sha256"]==digest(study/"evaluation.json"),"Control linked to a different study")
    control_ids=set()
    control_positions=0
    for r in controls["rows"]:
        direct,hybrid=r["control"],r["hybrid"]
        check(direct["route"]=="Inkling only" and direct["id"] not in training_ids and direct["id"] not in control_ids,
              "Bad independent native control")
        for arm in (direct,hybrid):
            if arm["positions"]:
                check(arm["id"] not in (training_ids|control_ids) and arm["engine_timings"]["cache_n"]==0,"Reused control call")
                check(arm["positions"]==arm["engine_timings"]["prompt_n"]+arm["engine_timings"]["predicted_n"]-1,
                      "Control native position count disagrees")
                control_ids.add(arm["id"])
                control_positions+=arm["positions"]
            else:
                check(arm["route"]=="ANPM only","Neural fallback has no positions")
    return dict(schema="anpm.independent-offer-audit.v1",decisions_checked=decisions,primary=primary,regression=regression,
                validated_teacher_calls=len(training_ids),training_positions=spent,
                full_native_control_and_fallback_calls=len(control_ids),evaluation_native_positions_excluded=control_positions,
                validated_control_pairs=len(controls["rows"]), qualification_evidence="Source prompt, final teacher roles and price, atomic checkpoint seal, native request identifiers and counts",
                numerical_checks="Every traced operand dependency, arithmetic result and visible rendered answer recomputed with rational arithmetic.")


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("study",type=Path,nargs="?",default=DEFAULT)
    folder=parser.parse_args().study
    result=verify(folder)
    save_report(folder/"independent-audit.json",result)
    print(json.dumps(result,indent=2))
