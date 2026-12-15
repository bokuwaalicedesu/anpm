"""Schedule separately verified specialist lessons from an authenticated introductory definition."""
from functools import lru_cache
import json
import os
from pathlib import Path

from moc_connected_teacher import LESSON_TEACHER, adapter_id
from moc_teaching_loop import _id, claim_status, directory

CATALOG=Path(__file__).resolve().parents[1]/"research/component-curriculum/catalog.json"


@lru_cache(maxsize=1)
def _courses():
    catalog=json.loads(CATALOG.read_bytes())
    return {alias.casefold():course for course in catalog["courses"] for alias in course["subjects"]}


def _origin(store,frame,source):
    status=claim_status(store,"explanation",frame.relation,source)
    if not status["active"]:
        return None
    receipt=directory(store)/"claims"/status["claim_id"]/(status["evidence_id"]+".json")
    proof=json.loads(receipt.read_bytes())
    if (_id(proof)!=status["evidence_id"] or proof.get("domain")!="explanation"
            or proof.get("relation")!=frame.relation):
        return None
    evidence=proof["evidence"]
    provider=evidence.get("teacher_provider")
    # Old native primers carry the original provider. Other backends must have
    # an explicit adapter stamp before they can authorize unattended teaching.
    adapter=evidence.get("teacher_adapter") or ("native" if provider=="Inkling 2 Mini" else None)
    checks=proof.get("checks",{})
    if (adapter!=adapter_id() or not provider or proof.get("source_id")!=source
            or not proof.get("teacher_id") or not {"target","control"}<=checks.keys()
            or not all(result is True for result in checks.values())):
        return None
    return dict(source_id=source,claim_id=status["claim_id"],evidence_id=status["evidence_id"],
                teacher_id=proof["teacher_id"],teacher_provider=provider,teacher_adapter=adapter)


def connect(store,frame,source,run):
    from moc_router_cycle import _policy
    from moc_teaching_agenda import BACKGROUND
    if (frame.facet!="what" or frame.refinement or BACKGROUND.get() or
            os.environ.get("ANPM_COMPONENT_CURRICULUM","on")=="off"):
        return
    course=_courses().get(frame.subject.casefold())
    if not course or _policy(store)["mode"]=="off":
        return
    try:
        run["component_curriculum"]=_queue(store,frame,source,course)
    except (ValueError, OSError, KeyError, RuntimeError) as exc:
        # The foreground answer has already passed its verifier. Scheduling is retryable
        # the next time the user visits the definition, independently of serving it.
        run["component_curriculum"]=dict(decision="unavailable",reason=str(exc))


def _queue(store,frame,source,course):
    from moc_router_cycle import _enqueue
    origin=_origin(store,frame,source)
    if origin is None:
        return dict(decision="withheld",reason="Missing verified definition from the connected teacher.")
    version=_id(course)
    item=dict(kind="component",subject=frame.subject,facet=frame.facet,root_id=frame.root_id,
              component=course["component"],course_version=version,prompt=course["lesson"],
              agenda_key=_id([origin["teacher_adapter"],source,version]),**origin)
    return {**_enqueue(store,item,kick=True), "component":course["component"],"source_id":source}


def study(store_path,item):
    from moc_admission import ram_admission_store
    from moc_client import ask_moc
    from moc_concept_explanation import Request, _stored
    from moc_teaching_agenda import BACKGROUND
    store=ram_admission_store(store_path)
    frame=Request(item["subject"],"what")
    course=_courses().get(frame.subject.casefold())
    base=dict(rules=[],component=item["component"],source_id=item["source_id"],root_id=frame.root_id,
              facet=frame.facet,target_facet="applied component",claim_id=item["claim_id"],source_teacher_id=item["teacher_id"])
    def withheld(reason,**details):
        return dict(**base,decision="withheld",reason=reason,teaching_issue="unverified applied component",**details)
    if os.environ.get("ANPM_COMPONENT_CURRICULUM","on")=="off":
        raise RuntimeError("Applied curriculum paused by configuration")
    if (not course or item["course_version"]!=_id(course) or item["component"]!=course["component"]
            or item["prompt"]!=course["lesson"] or item["root_id"]!=frame.root_id or item["facet"]!="what"):
        return withheld("The registered applied lesson changed.")
    def authentic():
        match=_stored(store,frame)
        proof=_origin(store,frame,item["source_id"])
        return match and match[2]==item["source_id"] and proof and all(item.get(k)==v for k,v in proof.items())
    if not authentic():
        return withheld("The introductory source, confirmation or teacher changed.")
    token=BACKGROUND.set(True)
    teacher_token=LESSON_TEACHER.set((item["teacher_adapter"],item["teacher_provider"]))
    try:
        run=ask_moc(item["prompt"],admissions_path=store,grounded=True,save=False,general_max_tokens=1600)
    finally:
        LESSON_TEACHER.reset(teacher_token)
        BACKGROUND.reset(token)
    if run.get("route")=="error":
        raise RuntimeError(run.get("reason") or "Model temporarily unavailable for applied lesson")
    decision=run.get("admission") or {}
    qualification=run.get("qualification") or {}
    counts=sum(int(v or 0) for v in (run.get("prompt_rows"),run.get("decode_rows"),
                                      qualification.get("prompt_positions"),qualification.get("decode_positions")))
    info=dict(answer_request_id=run["id"], applied_route=run["route"], admission=decision.get("decision"),
              teacher_request_ids=[c["request_id"] for c in run.get("foreground_teacher_calls",[])],
              facet_positions=counts, elapsed_ms=run["elapsed_ms"])
    if decision.get("decision") not in ("admitted","confirmed","hit") or not authentic():
        return withheld(decision.get("reason") or run.get("reason") or "The applied verifier withheld this lesson.",**info)
    if course["family"]=="goods":
        from moc_goods_apps import _load
        loaded=_load(store,course["component"])
        targets=[] if not loaded else [dict(graph_id=loaded[1]["graph_id"],claim_id=loaded[1]["claim_id"],
                                            source_id=loaded[1]["source_id"])]
    else:
        from moc_food_science import ROOTS, _edges
        edges=_edges(store,ROOTS.index(course["component"]))
        targets=[dict(claim_id=e["claim_id"],source_id=e["source_id"],start=e["start"],
                      relation=e["relation"],end=e["end"]) for e in edges]
    if not targets:
        return withheld("No independently verified applied component is available.",**info)
    return dict(**base,**info,decision="verified",targets=targets,teaching_issue="verified applied component",
                reason="The applied verifier confirmed the component after the introductory definition.")
