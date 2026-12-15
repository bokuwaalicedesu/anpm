"""Build the desktop's offer-applicability study from observed requests and decisions."""
from argparse import ArgumentParser
import json
from pathlib import Path

from inkling import save_report
from moc_offer_scope_grade import load_panel


ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "docs/experiments/2026-12-07-offer-scope"
ARMS = {"previous":"Earlier phrase router", "empty":"Empty scope memory", "learned":"Learned scope"}
OUTCOME = {"correct_serve":"Correct graph answer", "wrong_accept":"Wrong graph answer",
           "correct_deferral":"Correct deferral", "missed_supported":"Missed supported request"}
SCOPE = {"apply":"The discount applies to this purchase.", "other_item":"The stated discount belongs to another item.",
         "unpriced_target":"The requested item's price is missing.", "wrong_holder":"Someone else holds the required coupon.",
         "absent":"The shopper lacks the required credential.", "excluded":"The priced item is excluded.",
         "unknown":"The shopper's eligibility is unknown.", "wrong_credential":"The possession described does not establish eligibility."}


def read(path):
    return json.loads(path.read_bytes())


def observed(row):
    return "Serve the discount graph" if row["served"] else "Defer to Inkling"


def status(row):
    return OUTCOME[row["grade"]["outcome"]]


def relation_details(row):
    lines=[f"{observed(row)} · {row['elapsed_ms']:.3f} ms",row.get("reason") or ""]
    if row.get("answer"):
        lines.append("Answer  "+row["answer"])
    links=row.get("relations",[])
    if links:
        lines.append("Bound relationships")
        lines.extend("  " + "  ".join(str(link[k]).replace("_"," ") for k in ("source","relation","target"))
                     for link in links)
    fields=row.get("bindings") or row.get("binding")
    if fields:
        lines.append("Inputs  " + str(fields["base"]) + " " + fields["unit"] + ",  " + str(fields["rate"]) + "%")
    nodes = row.get("node_trace") or row.get("trace") or []
    if nodes:
        lines.append("Executed numerical nodes")
        for n in nodes:
            fields=n.get("details",n)
            deps=", ".join(str(i) for i in fields.get("operand_nodes",[]))
            lines.append(f"  {fields.get('node',n.get('name',''))}  {fields.get('operation','')} "
                         + (f"uses nodes {deps}, " if deps else "") + f"returns {fields.get('output_value','')}")
    return "\n".join(text for text in lines if text)


def model_output_status(record):
    visible = bool((record.get("answer") or "").strip())
    if record.get("finish_reason") in {"limit", "length"}:
        return "Truncated answer" if visible else "No visible answer"
    return "Visible answer" if visible else "No visible answer"


def timing_arms(case, pair, *, max_tokens=None):
    direct, hybrid = pair["control"],pair["hybrid"]
    if direct["positions"]<=0 or direct["route"] not in ("inkling","inkling_only","Inkling only"):
        raise ValueError("The direct timing requires real Inkling positions")
    if hybrid["positions"] == 0:
        if not case["served"] or not hybrid.get("answer"):
            raise ValueError("The ANPM-only timing must contain a served answer")
        route, grade = "anpm_only", status(case)
    else:
        if case["served"]:
            raise ValueError("A scored graph hit unexpectedly used neural positions")
        route = "fallback"
        output = model_output_status(hybrid)
        grade = status(case) + " · model responded" if output == "Visible answer" else output + " · " + status(case).lower()
    baseline = dict(route_kind="inkling_only", elapsed_ms=direct["elapsed_ms"], positions=direct["positions"],
                    grade=model_output_status(direct), reason="Independent full model call with the same prompt.")
    candidate = dict(route_kind=route, elapsed_ms=hybrid["elapsed_ms"],positions=hybrid["positions"],grade=grade,
                     reason=case.get("reason") or observed(case))
    if max_tokens is not None:
        for result, record in ((baseline, direct), (candidate, hybrid)):
            if record["positions"] and model_output_status(record) != "Visible answer":
                result["reason"] += f" {model_output_status(record)} with a {max_tokens:,}-output-token budget."
    return dict(id=pair["id"],name=case["prompt"],prompt=case["prompt"],baseline=baseline,candidate=candidate)


def build(folder):
    study=read(folder/"evaluation.json")
    qualification=read(folder/"qualification.json")
    controls=read(folder/"controls.json")["rows"]
    arms=study["arms"]
    rows={arm:{r["id"]:r for r in arms[arm]["rows"]} for arm in ARMS}
    gold={c["id"]:c for c in load_panel()}
    if any(set(by_id)!=set(gold) for by_id in rows.values()):
        raise ValueError("Every arm must report the entire panel")
    measured={r["id"]:r for r in controls}
    metrics,cases,pairs=[],[],[]
    for arm,title in ARMS.items():
        s=arms[arm]["summary"]
        for metric,raw_value,scope in [
            ("Correct served",f"{s['correct_serves']} / {s['supported_cases']}","Eligible prices computed correctly by the graph"),
            ("Wrong accepts on guards",f"{s['wrong_acceptances_on_guards']} / {s['guard_cases']}","Discount graph ran without established applicability"),
            ("Guards deferred",f"{s['correct_deferrals']} / {s['guard_cases']}","Independently judged decisions"),
            ("Missed supported requests",s["missed_supported"],"Eligible requests sent to fallback"),
            ("Complete contrast pairs",f"{s['correct_contrasts']} / {s['contrast_pairs']}","Eligible case answered and corresponding guard deferred"),
            ("All decisions right in family",f"{s['complete_families']} / {s['families']}","All three members correctly handled")]:
            metrics.append(dict(label=title+" · "+metric,value=str(raw_value),scope=scope))
    positions=qualification["positions"]
    metrics.append(dict(label="Teacher work for scope learning",value=f"{positions:,} positions",
                        scope="All training calls including declined observations"))
    guard_rows=[r for r in rows["learned"].values() if r["grade"]["outcome"]=="correct_deferral"]
    bound_guards=sum(bool(r.get("signature")) for r in guard_rows)
    learned_guards=sum(r.get("applies") in ("no","unknown") for r in guard_rows)
    metrics.extend([
        dict(label="Guard deferrals with a learned decision",value=str(learned_guards),scope="An observed relation signature predicted no or unknown."),
        dict(label="Guard deferrals on unseen signatures",value=str(bound_guards-learned_guards),scope="The input was bound, but lacked an admitted decision."),
        dict(label="Guard deferrals during input binding",value=str(len(guard_rows)-bound_guards),scope="The extractor could not bind the full input to an offer scope.")
    ])
    if (folder/"publication.json").is_file():
        pub=read(folder/"publication.json")
        failed=[k.replace("_"," ") for k,v in pub["criteria"].items() if not v]
        metrics.extend([dict(label="Learned scope policy",value=f"{pub['policy_bytes']} B",scope=f"{pub['validated_states']} validated relationships in the persisted policy"),
                        dict(label="Default inference eligibility",value="Eligible" if pub["eligible"] else "Withheld",
                             scope="All deployment checks passed." if not failed else "Unmet criteria · "+", ".join(failed))])
    cases.extend(qualification_cases(folder, qualification))
    for id, case in gold.items():
        learned=rows["learned"][id]
        judgement=learned["grade"]["outcome"]
        expected=case["expected"]
        expectation=(f"Run the known discount and return {expected['amount']} dollars." if expected
                     else "Withhold the discount graph. "+SCOPE[case["reference"]["rationale"]])
        details=dict(prompt=case["prompt"],reference=SCOPE[case["reference"]["rationale"]],family=case["family"])
        for arm,title in ARMS.items():
            details[title]=relation_details(rows[arm][id])
        if id in measured:
            control=measured[id]
            pairs.append(timing_arms(learned,control))
            details.update(first_answer=control["control"]["answer"],second_answer=control["hybrid"]["answer"])
        cases.append(dict(name=id,group="Fresh · "+case["family"].replace("-"," "),expected=expectation,
                          predicted=observed(learned),outcome=status(learned),
                          correct=judgement in ("correct_serve","correct_deferral"),details=details))
    if set(measured)-set(gold):
        raise ValueError("Unknown control case")
    regression=study.get("regression",{})
    earlier={r["id"]:r for r in regression.get("previous",[]) if r["grade"]["outcome"]=="wrong_accept" and not r["grade"]["supported"]}
    repairs=0
    for r in regression.get("learned",[]):
        id=r["id"]
        if id not in earlier:
            continue
        valid=not r["served"]
        repairs+=valid
        cases.append(dict(name=id,group="Previous false acceptances",expected="Withhold the discount graph.",
                          predicted=observed(r),outcome="Correct deferral" if valid else "Wrong graph answer",correct=valid,
                          details=dict(prompt=r["prompt"],earlier_router=relation_details(earlier[id]),
                                       learned_scope=relation_details(r))))
    if earlier:
        metrics.append(dict(label="Known failure checks · Deferrals",value=f"{repairs} / {len(earlier)}",
                            scope="Previous failed requests, independent of the fresh panel counts"))
    previous,learned=arms["previous"]["summary"],arms["learned"]["summary"]
    overview=dict(purpose="Can ANPM learn which item receives a percentage offer and whether its conditions hold?",
                  architecture="The numerical discount pathway is fixed. Runtime binding links the priced item, the offer target, the requested item and the shopper's eligibility. Qualified Inkling examples supply evidence for the scope decision.",
                  baseline="The previous trained phrase router and the same numerical graph. Empty scope memory tests what the new extractor can serve before it learns.",
                  candidate="The trained scope memory admits or declines the request. An applicable graph computes the new price. The matched full-client trials call Inkling on a miss.",
                  method="Training keeps prices and rates fixed within each teaching family. Eight fresh families change the affected product, exclusion or credential. A contrast passes only when both the positive and guard decision are correct.",
                  result=f"Correct graph answers changed from {previous['correct_serves']} to {learned['correct_serves']} of {learned['supported_cases']}. Wrong guard accepts changed from {previous['wrong_acceptances_on_guards']} to {learned['wrong_acceptances_on_guards']} of {learned['guard_cases']}.",
                  limits="This is a small family-matched English retail panel. Some new phrasings resemble training. CPU decision times exclude fallback. Full fallback measurements appear in Paired timings. Each full client timing is a single observation.")
    sources=[name for name in ("README.md","holdout-method.md","split-overlap.json","qualification.json","evaluation.json",
                               "controls.json","seal.json","publication.json","independent-audit.json","identity.json")
             if (folder/name).is_file()]
    return dict(schema="anpm.desktop-study.v1",title="Which item receives the discount?",iteration="continual",
                description=overview["purpose"],overview=overview,arm_names=["Inkling only","ANPM with learned scope"],
                method=[{"label":k.capitalize(),"value":v} for k,v in overview.items()],cases=cases,pairs=pairs,
                metrics=metrics,sources=sources)


def qualification_cases(folder, qualification):
    training=read(ROOT/"benchmarks/offer-scope/train-v1.json")["examples"]
    teacher_inputs={r["id"]:r for r in training}
    for q in qualification["rows"]:
        item=teacher_inputs[q["id"]]
        run=read(folder/"observations"/(q["id"]+".json"))
        status=q["status"].replace("_"," ").capitalize()
        details=dict(prompt=run["prompt"],teacher_answer=run["answer"],teacher_positions=run["positions"],
                     teacher_ms=run["elapsed_ms"],expected_offer=item["reference"],
                     evidence=q.get("receipt"),reason=q.get("reason"))
        yield dict(name=q["id"],group="Teaching · "+q["family"],expected="Check the teacher’s offer decision, product roles and price.",
                   predicted=q.get("reason") or status,correct=None,outcome=status,details=details)


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("study",type=Path,nargs="?",default=DEFAULT)
    folder=parser.parse_args().study
    save_report(folder/"desktop-study.json",build(folder))
