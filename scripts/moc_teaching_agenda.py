"""Five-W questions share the existing durable, RAM-monitored router worker."""
from contextvars import ContextVar
import os

from moc_connected_teacher import adapter_id
from moc_teaching_loop import _id

W_FACETS = ("what", "why", "who", "when", "where")
BACKGROUND = ContextVar("anpm_teaching_agenda", default=False)


def enqueue(store, subject, facet, *, root_id, teacher_id):
    from moc_router_cycle import _enqueue, _policy
    if BACKGROUND.get() or _policy(store)["mode"] == "off":
        return {"decision":"skipped", "queued":0}
    if os.environ.get("ANPM_FIVE_W", "on") == "off":
        return {"decision":"disabled", "queued":0}
    if not all(isinstance(x, str) and x.strip() for x in (subject, root_id, teacher_id)):
        raise ValueError("A five-W lesson needs a verified subject, root and teacher receipt")
    from moc_concept_explanation import question_for
    tasks = []
    for kind in W_FACETS:
        if kind == facet:
            continue
        item = dict(kind="facet", subject=subject, facet=kind, root_id=root_id,
                    teacher_id=teacher_id, teacher_adapter=adapter_id(),
                    prompt=question_for(subject, kind),
                    agenda_key=_id([adapter_id(), root_id, kind]))
        tasks.append(_enqueue(store, item, kick=True))
    return {"decision":"scheduled", "queued":sum(r["decision"]=="queued" for r in tasks),
            "question_ids":[r["id"] for r in tasks if "id" in r]}


def study_facet(store, item):
    """The ordinary serving and admission paths must verify each new answer."""
    from moc_client import ask_moc
    from moc_admission import ram_admission_store
    if item.get("teacher_adapter", "native") != adapter_id():
        return dict(decision="withheld", reason="The connected teacher changed.", rules=[])
    flag = BACKGROUND.set(True)
    try:
        budget = max(160, min(4096, int(os.environ.get("ANPM_FIVE_W_MAX_TOKENS", "1400"))))
        run = ask_moc(item["prompt"], admissions_path=ram_admission_store(store), grounded=True, save=False,
                      general_max_tokens=budget)
    finally:
        BACKGROUND.reset(flag)
    if run.get("route") == "error":
        raise RuntimeError(run.get("reason") or "Teacher unavailable for this facet")
    concept = run.get("concept_explanation") or {}
    qualified = (concept.get("facet") == item["facet"] and concept.get("root_id") == item["root_id"]
                 and concept.get("scope") in ("local","promoted")
                 and bool(concept.get("claim_id")))
    calls = run.get("foreground_teacher_calls") or []
    q = run.get("qualification") or {}
    return dict(decision="verified" if qualified else "withheld", rules=[], facet=item["facet"],
                root_id=item["root_id"], claim_id=concept.get("claim_id"), scope=concept.get("scope"),
                answer_request_id=run.get("id"), teacher_request_ids=[c.get("request_id") for c in calls],
                reason=("The ordinary concept verifier admitted this facet." if qualified else
                        (run.get("admission") or {}).get("reason") or run.get("reason") or
                        "The requested facet has no verified concept pathway."),
                facet_positions=sum(int(n or 0) for n in (run.get("prompt_rows"),run.get("decode_rows"),
                                    q.get("prompt_positions"),q.get("decode_positions"))))


def review_issue(item, result):
    if item["kind"] == "facet":
        return "verified facet" if result.get("decision") == "verified" else "unverified facet"
    if result.get("decision") in ("verified", "admitted"):
        return "verified binding"
    if item.get("execution_status") == "error":
        return "execution failed"
    if item["kind"] == "scene" and not item.get("qualified"):
        return "scene qualification withheld"
    if result.get("proposed_domain") in ("UNCLEAR", "MULTIPLE"):
        return "ambiguous or compound request"
    if result.get("proposed_domain") == "NEW":
        return "unrepresented capability"
    return "missing verified binding"


def enqueue_inquiry(store, item, result):
    """One advisory review per distinct question, verified relationship and evidence context."""
    from moc_router_cycle import _enqueue
    if os.environ.get("ANPM_FIVE_W", "on") == "off":
        return
    origin = item["kind"]
    question = item["prompt"]
    adapter = item.get("teacher_adapter", "native")
    context = item.get("teacher_graph_id") or (item.get("concept") or {}).get("graph_id") or result.get("proposed_domain")
    key = _id([origin, " ".join(question.casefold().split()), result.get("teaching_issue"), context, adapter])
    return _enqueue(store, dict(kind="inquiry", agenda_key=key, prompt=question, origin=origin,
                    teacher_id=item["teacher_id"], teacher_adapter=adapter,
                    teacher_provider=item.get("teacher_provider", "Inkling 2 Mini"),
                    answer=(item.get("teacher_answer") or "")[:4000],
                    graph_id=context, renderer_verified=bool(item.get("qualified")) if origin=="scene" else None,
                    reason=result.get("reason") or item.get("reason") or "",
                    teaching_issue=result.get("teaching_issue")), kick=False)


def study_inquiry(item):
    import json
    from moc_connected_teacher import complete
    from moc_router_unanswered import completion_issue
    if item["teacher_adapter"] != adapter_id():
        return dict(decision="withheld", rules=[], reason="The original teacher adapter changed.")
    query = ("Review a completed fallback as a proposed lesson. From the observation identify what is requested, "
             "who or what is affected, where the relationship applies, when it applies, and why evidence "
             "supports it or is missing. Use UNKNOWN for missing evidence and N/A when inapplicable. "
             "Return a JSON object with five short string values in order: what, who, where, when, why.\n"
             + json.dumps({k:item.get(k) for k in ("origin","prompt","answer","reason","graph_id","renderer_verified")}, ensure_ascii=False))
    fields = ["what","who","where","when","why"]
    pairs = []
    for key in fields:
        pairs.extend((json.dumps(json.dumps(key)), 'ws ":" ws value'))
    grammar = ('root ::= "{" ws ' + ' ws "," ws '.join(' '.join(pairs[i:i+2]) for i in range(0,len(pairs),2)) +
               ' ws "}"\nws ::= [ \\t\\n]*\nvalue ::= "\\"" [^"\\\\\\n\\r]{1,160} "\\""')
    if adapter_id() == "native":
        from path_native_client import ask, continue_visible_answer
        with continue_visible_answer(query, "\n"):
            response = ask(query, namespace="anpm-teaching-review", mode="control", save=False,
                           pieces=False, max_tokens=500, output_grammar=grammar)
    else:
        response = complete([{"role":"user","content":query}], max_tokens=500, grammar=grammar)
    issue = completion_issue(response)
    observed = dict(facet_positions=(response.get("prompt_rows") or 0)+(response.get("decode_rows") or 0),
                    teacher_request_ids=[response.get("id")], rules=[])
    if issue or response.get("teacher_provider","Inkling 2 Mini") != item["teacher_provider"]:
        return dict(decision="withheld", reason=issue or "The underlying teacher changed.", **observed)
    try:
        questions = json.loads(response["answer"])
        if (set(questions) != set(fields) or
                not all(isinstance(v,str) and 0 < len(v.strip()) <= 160 for v in questions.values())):
            raise ValueError
    except (ValueError, TypeError):
        return dict(decision="withheld", reason="Incomplete five-W teacher proposal.", **observed)
    return dict(decision="proposed", five_w=questions, reason="Evidence available for a domain verifier.",
                teaching_issue=item["teaching_issue"], **observed)


def coverage(store):
    """Resolve the current records for the inspector, including after a restart."""
    from moc_admission import ram_admission_store
    from moc_concept_explanation import MARKER, parse
    from moc_explanation_memory import catalog
    from moc_teaching_loop import claim_status
    if not hasattr(store, "read_auxiliary"):
        store = ram_admission_store(store)
    topics = {}
    for record in catalog(store):
        terms = record["terms"].get(1, [])
        if MARKER not in terms:
            continue
        frame = parse(record["routing"]["prompt"])
        source = next((term[7:] for term in terms if term.startswith("source=")), None)
        if source and frame and not frame.refinement and frame.graph_id == record["topic"]:
            status = claim_status(store, "explanation", frame.relation, source)
            topics.setdefault(frame.subject, {})[frame.facet] = status["scope"] if status["active"] else "withheld"
    return topics


def teach_concept_wording(item, nominate):
    """A domain nomination can refer to an explanation kept outside the numeric arena."""
    from moc_admission import ram_admission_store
    from moc_concept_explanation import parse, _stored, question_for
    from moc_router_text import make_rule, signatures
    trace = item.get("concept") or {}
    frame = parse(item["prompt"], trace.get("subject"))
    if frame is None:
        return None
    match = _stored(ram_admission_store(item["store"]),frame)
    if not match:
        return None
    # _stored also checks the compact persisted claim. Require this review
    # to match the evidence of the original request even on recovery.
    _, status, source = match
    origin = trace.get("source_id")
    if origin is None:
        from hashlib import sha256
        origin = sha256((item["teacher_id"]+"\0"+item["teacher_answer"]).encode()).hexdigest()
    if (source != origin or trace.get("claim_id",status["claim_id"]) != status["claim_id"]
            or trace.get("graph_id", frame.graph_id) != frame.graph_id):
        return None
    labels = dict(what="DEFINITION", why="CAUSE", how="MECHANISM", who="BENEFICIARY", when="TIME", where="LOCATION")
    choices = [*labels.values(), "OTHER"]
    contrast = {"what":"who","how":"why","why":"how"}.get(frame.facet,"what")
    def classify(prompt):
        question = (f"Classify the following question by what the user wants to know about {frame.subject}. "
                    "Choose DEFINITION for its meaning, CAUSE for the reasons behind its behavior, MECHANISM for "
                    "how it operates or the sequence of events, BENEFICIARY for "
                    "who benefits, TIME for when it is used, LOCATION for where it is used, or OTHER for "
                    "unrelated or mixed questions.\nQuestion: " + prompt + "\nAnswer with the one matching label.")
        return nominate(question, choices)
    if (classify(item["prompt"]) != labels[frame.facet] or
            classify(question_for(frame.subject, contrast)) != labels[contrast]):
        return dict(decision="withheld", rules=[], proposed_domain="explanation", nomination_version=2,
                    reason="The teacher could not distinguish the original wording from a different relationship.")
    feats = signatures(item["prompt"])
    rules = ([make_rule("nomination",feats,"explanation",features=feats,
                        claim_id=status["claim_id"],facet=frame.facet)] if feats else [])
    return dict(decision="verified", proposed_domain="explanation", nomination_version=2, rules=rules, claim_id=status["claim_id"],
                facet=frame.facet, root_id=frame.root_id, scope=status["scope"],
                reason="The teacher matched the wording to a verified explanation relationship.")
