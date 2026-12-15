"""Connect an admitted benefit explanation to a separately learned numerical condition."""
from functools import lru_cache
import json
import os
import re

from moc_capacity_lesson import bind, evaluate
from moc_connected_teacher import adapter_id
from moc_router_cycle import _enqueue, _policy
from moc_router_unanswered import completion_issue
from moc_teaching_loop import _id, claim_status, directory


def _contract(frame, source):
    return dict(domain="explanation_boundary", operation="compare_available_and_required",
                explanation=frame.graph_id, source=source, policy="contrasting-inputs-v1")


def _examples(subject):
    """The normal binder must independently recognize both sides and their units."""
    for unit in ("GB", "count"):
        pair = []
        for available in (13, 27):
            if unit == "count":
                q = (f"I have {available} available {subject}. The event needs 19 {subject} in total. "
                     f"Would more {subject} help?")
            else:
                q = (f"I have {available} GB of available {subject}. The workload needs 19 GB of {subject} in total. "
                     f"Would more {subject} help?")
            parsed = bind(q)
            if parsed is None:
                break
            pair.append((q, parsed))
        if len(pair) == 2 and pair[0][1].contract == pair[1][1].contract:
            return pair
    return ()


@lru_cache(maxsize=256)
def _queue(path, subject, facet, refinement, setting, source, teacher, mode):
    from moc_concept_explanation import Request
    frame = Request(subject, facet, refinement, setting)
    state = claim_status(path, "explanation", frame.relation, source)
    if not state["active"]:
        return dict(decision="withheld", reason="The source explanation is no longer active.")
    proof_path = directory(path) / "claims" / state["claim_id"] / (state["evidence_id"] + ".json")
    proof = json.loads(proof_path.read_bytes())
    item = dict(kind="boundary", subject=subject, facet=facet, refinement=refinement, setting=setting,
                source_id=source, teacher_adapter=teacher, teacher_id=proof["teacher_id"],
                teacher_provider=proof["evidence"].get("teacher_provider"),
                agenda_key=_id([teacher,source,"capacity-benefit-v3"]),
                prompt=f"When would increasing {subject} change the outcome?")
    return _enqueue(path, item, kick=True)


def connect(store, frame, source, run, stage):
    """On a verified subject hit, execute its typed link or offer this facet to the background worker."""
    if frame.facet != "who" or frame.setting or frame.refinement not in ("", "increased quantity"):
        return
    try:
        _connect(store, frame, source, run, stage)
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        # A separately trained numerical link is optional to the original answer.
        stage("boundary_unavailable", "Additional capacity evidence unavailable", "abstain", {"reason":str(exc)})


def _connect(store, frame, source, run, stage):
    examples = _examples(frame.subject)
    if not examples:
        return
    root = _contract(frame, source)
    link = store.lookup_execution(root)
    if link is None:
        mode = _policy(store)["mode"]
        if mode != "off" and os.environ.get("ANPM_FIVE_W","on") != "off":
            outcome = _queue(str(store.path),frame.subject,frame.facet,frame.refinement,frame.setting,
                             source, adapter_id(), mode)
            run["capacity_curriculum"] = outcome
        return
    if run["route"] != "moc":
        return
    capacity = examples[0][1]
    if link.get("program") != ["compare_examples", capacity.contract_id]:
        return
    record = store.lookup_execution(capacity.contract)
    if record is None:
        return
    try:
        answers = [evaluate(sample, record["program"]) for _,sample in examples]
    except ValueError:
        return
    if [row[0] for row in answers] != ["SHORTAGE","SPARE"]:
        return
    run["answer"] += "\n\nTwo examples with the same requirement illustrate when added capacity matters.\n" + "\n".join(
        row[-1] for row in answers)
    detail = dict(source_claim=run["concept_explanation"]["claim_id"], target_contract=capacity.contract_id,
                  source=source, examples=[dict(question=q,result=res[0],answer=res[-1])
                                           for (q,_),res in zip(examples,answers)])
    run["concept_explanation"]["links"].append(dict(relation="when additional capacity helps",
                                                    **{"from":frame.graph_id, "to":capacity.contract_id}))
    run["capacity_curriculum"] = detail
    stage("capacity_examples","Apply the learned limit on two sides of the boundary","ok",detail)


def study(store_path, item):
    from moc_admission import ram_admission_store
    from moc_client import ask_moc
    from moc_concept_explanation import Request, _stored
    from moc_router_cycle import _native
    from moc_teaching_agenda import BACKGROUND
    store = ram_admission_store(store_path)
    frame = Request(item["subject"], item["facet"], item.get("refinement",""), item.get("setting",""))
    source = item["source_id"]
    material = _stored(store,frame)
    result = dict(facet="conditional benefit",root_id=frame.root_id,rules=[],teacher_request_ids=[],
                  facet_positions=0, source_id=source)
    def withheld(reason):
        return dict(**result,decision="withheld",reason=reason)
    if item["teacher_adapter"] != adapter_id() or not material or material[2] != source:
        return withheld("The verified explanation or connected teacher changed.")
    examples = _examples(frame.subject)
    if not examples:
        return withheld("The capacity binder could not bind two contrasting examples.")
    capacity=examples[0][1]
    existing=store.lookup_execution(_contract(frame,source))
    if existing and existing.get("program")==["compare_examples",capacity.contract_id]:
        target=store.lookup_execution(capacity.contract)
        if target and [evaluate(x,target["program"])[0] for _,x in examples]==["SHORTAGE","SPARE"]:
            return dict(**result,decision="verified",reason="Recovered the previously verified source-to-capacity link.",
                        contract_id=capacity.contract_id,claim_id=material[1]["claim_id"])
    passage = material[0]["answer"]
    foil = f"The word {frame.subject} appears in this document. Its uses are unspecified."
    requirement = f"a real use of the resource {frame.subject} where available capacity can matter"
    # The author of the passage can suggest where to investigate. This test
    # does not certify a quantitative rule; the separate changed-amount lesson does.
    pos = 0 if int(source[:2],16)%2 else 1
    passages = (passage,foil) if pos==0 else (foil,passage)
    probes = [
        (f"Which passage gives actual evidence of {requirement}? A mere name is insufficient. "
         f"If neither does, answer NEITHER. A: {passages[0]}\nB: {passages[1]}\nReply A, B or NEITHER.",
         ["A","B","NEITHER"], ["A","B"][pos]),
        (f"Evidence: {foil}\nDoes this evidence ALONE describe a real use of {frame.subject}? "
         "Answer SUPPORTED if the passage gives a use and INSUFFICIENT if it only mentions a name.",
         ["SUPPORTED","INSUFFICIENT"], "INSUFFICIENT"),
        (f"Passage: {passage}\nDoes this passage discuss multiple meanings of the same word, for example "
         "using a name for both a physical resource and a political office? Reply MULTIPLE if it changes "
         "what the resource itself is. Reply ONE if different users or applications all use the same resource.",
         ["ONE","MULTIPLE"], "ONE"),
    ]
    result["applicability_checks"]=[]
    for query, choices, expected in probes:
        obs=_native(query, choices)
        result["facet_positions"] += sum(int(obs.get(k) or 0) for k in ("prompt_rows","decode_rows"))
        if (completion_issue(obs) or not obs.get("id") or obs["id"] in result["teacher_request_ids"]
                or (item.get("teacher_provider") and obs.get("teacher_provider","Inkling 2 Mini") != item["teacher_provider"])):
            return withheld("The connected teacher did not complete a distinct applicability check.")
        result["teacher_request_ids"].append(obs["id"])
        observed=obs["answer"].strip()
        result["applicability_checks"].append(dict(question=query,expected=expected,observed=observed))
        if observed!=expected:
            from moc_client import native_control
            from datetime import datetime, timezone
            instruction=(query+"\nExplain your conclusion using only the passage. An unsupported assumption "
                         "is missing evidence. Finish with a new line consisting of FINAL and your one label.")
            reasoned=native_control(instruction,datetime.now(timezone.utc),general_text=True,max_tokens=850)
            result["facet_positions"]+=sum(int(reasoned.get(k) or 0) for k in ("prompt_rows","decode_rows"))
            if (completion_issue(reasoned) or not reasoned.get("id") or reasoned["id"] in result["teacher_request_ids"]
                    or (item.get("teacher_provider") and reasoned.get("teacher_provider","Inkling 2 Mini")!=item["teacher_provider"])):
                return withheld("The independent reasoned check was incomplete or used another teacher.")
            result["teacher_request_ids"].append(reasoned["id"])
            clean=reasoned["answer"].strip().replace("**","").replace("`","")
            verdict=re.search(r"(?:^|\n)\s*FINAL(?: LABEL| VERDICT)?[\s:=-]+("
                              +"|".join(choices)+r")[.!]?\s*$",clean,re.I)
            choice=verdict[1].upper() if verdict else None
            result["applicability_checks"][-1].update(reasoned_answer=reasoned["answer"],reasoned_label=choice)
            if choice!=expected:
                return withheld("The source did not pass the relevance, insufficient-evidence and single-meaning checks.")
    flag=BACKGROUND.set(True)
    try:
        # This is a new ordinary teaching example. Only its domain verifier can publish the numerical program.
        trial=ask_moc(examples[0][0], admissions_path=store, save=False, grounded=True, general_max_tokens=1400)
    finally:
        BACKGROUND.reset(flag)
    result["sample_request"]=trial["id"]
    qual=trial.get("qualification") or {}
    result["facet_positions"]+=sum(int(n or 0) for n in (
        trial.get("prompt_rows"),trial.get("decode_rows"),qual.get("prompt_positions"),qual.get("decode_positions")))
    record=store.lookup_execution(capacity.contract)
    if trial.get("route")=="error":
        raise RuntimeError(trial.get("reason") or "Capacity teacher unavailable")
    if not record or trial.get("variant") != "capacity_comparison":
        return withheld("The numerical lesson did not pass its own domain checks.")
    values=[evaluate(x,record["program"])[0] for _,x in examples]
    if values!=["SHORTAGE","SPARE"]:
        return withheld("The independently acquired program failed the changed-capacity contrast.")
    result["contract_id"]=capacity.contract_id
    result["claim_id"]=material[1]["claim_id"]
    store.admit(_contract(frame,source), ["compare_examples",capacity.contract_id],
                dict(teacher_request_id=result["teacher_request_ids"][0],source_claim=result["claim_id"],
                     sample_request=trial["id"], checks=result["teacher_request_ids"],
                     contrasting_questions=[q for q,_ in examples], conclusions=values))
    return dict(**result,decision="verified",reason="Verified link from the benefit explanation to a capacity condition.")
