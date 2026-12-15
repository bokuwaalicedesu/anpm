"""Teacher-grounded question facets on a shared subject root in explanation memory."""
from dataclasses import dataclass
from hashlib import sha256
import re
from time import perf_counter

import moc_explanation_memory as memory
from moc_explanation_lesson import DEFER_CLAIM
from moc_router_unanswered import completion_issue

FACETS = {
    "how": "How does {subject} work?",
    "what": "What is {subject}?",
    "why": "Why does {subject} work this way?",
    "who": "Who benefits most from {subject}?",
    "when": "When is {subject} used?",
    "where": "Where is {subject} used?",
}
DESCRIPTIONS = {
    "how": "the sequence of events or mechanism by which the subject works",
    "what": "the definition or identity of the subject",
    "why": "the reasons for the subject's characteristic behavior or design",
    "who": "the people or groups who benefit and the conditions for that benefit",
    "when": "the circumstances or times when the subject is used",
    "where": "the places or settings in which the subject is used",
}
# Surface constructions bind an interrogative relation. They contain no topic vocabulary.
NAME = r"(?P<subject>[a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*){0,4}?)"
PATTERNS = {
    "how": (rf"how (?:does|do) {NAME} (?:works?|functions?|operates?)",),
    "what": (rf"what (?:is|are) {NAME}", rf"(?:explain|define) {NAME}", rf"(?:give me (?:a |the )?definition of|what is meant by|what do (?:we|you) mean by) {NAME}", rf"what does {NAME} mean"),
    "why": (rf"why (?:is|are) {NAME} (?:like that|that way|like this|this way)", rf"why (?:does|do) {NAME} (?:work|behave|function) (?:like (?:that|this)|(?:the way (?:it|they) (?:does?|works?)|that way|this way|as (?:it|they) (?:does?|do)))",rf"what explains (?:how|why) {NAME} (?:works|behaves|works this way)"),
    "who": (rf"(?:who|which (?:people|users|groups)) (?:benefits?|gains?|profits?)(?: (?:the )?(?:most|more))? from {NAME}", rf"who (?:gets?|sees?) (?:the )?(?:most|greatest) benefit from {NAME}", rf"who (?:is helped|stands to benefit)(?: (?:the )?(?:most|more))? (?:by|from) {NAME}"),
    "when": (rf"(?:when|at what times|under (?:what|which) (?:conditions|circumstances)|in (?:what|which) situations) (?:is|are) {NAME} (?:typically |normally |usually )?(?:used|useful|needed)", rf"when (?:do|would) (?:people|systems|we|you) (?:typically |normally |usually )?(?:use|need) {NAME}"),
    "where": (rf"(?:where|in (?:which|what) (?:settings|places|systems|environments)) (?:is|are) {NAME} (?:typically |normally |usually )?used", rf"where (?:do|would|can) (?:people|systems|we|you) (?:typically |normally |usually )?use {NAME}"),
}
PATTERNS = {f:[re.compile(p, re.I | re.ASCII) for p in patterns] for f,patterns in PATTERNS.items()}
UNSAFE_SUBJECT = set("""actual all and are as at best better by can current currently date day define did do does explain for from have how if in into is it latest like me mine month most much my now of on or our price rate really right setting should still temperature than that the their them then there these they this those time to today tomorrow very extra additional more having was we were what when where which who why will with working yesterday you your""".split())
SETTING = r"(?P<setting>(?:a |an |the )?[a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*){0,2})"
REFINEMENTS = (
    ("who", "increased quantity", (
        rf"(?:who|which users) (?:benefits?|gains?)(?: (?:the )?(?:most|more))? from (?:having )?(?:more|extra|additional) {NAME}",
        rf"who (?:gets?|sees?) (?:the )?(?:most|greatest) benefit from (?:having )?(?:more|extra|additional) {NAME}")),
    ("what", "purpose", (rf"what role (?:does|do) {NAME} play in {SETTING}", rf"what (?:is|are) {NAME} used for in {SETTING}")),
    ("where", "physical location", (
        rf"where in {SETTING} (?:is|are) {NAME} (?:typically |usually )?(?:found|located|installed)",
        rf"where (?:is|are) {NAME} (?:typically |usually )?(?:found|located|installed) in {SETTING}")),
)
REFINEMENTS = [(facet, scope, [re.compile(p, re.I | re.ASCII) for p in patterns])
               for facet,scope,patterns in REFINEMENTS]
PRONOUNS = {"it", "this", "that", "they"}
MARKER = "concept-facet-v1"
SENTENCE = re.compile(r"[^.!?\n]+(?:[.!?]+|(?=\n|$))")

@dataclass(frozen=True)
class Request:
    subject: str
    facet: str
    refinement: str = ""
    setting: str = ""

    @property
    def key(self):
        name=self.subject.casefold()
        if self.subject.isalpha() and len(self.subject)<=4 and not self.subject.isupper():
            return "lexical:"+name
        return name

    @property
    def root_id(self):
        return sha256(("explanation-subject-v1\0"+self.key).encode()).hexdigest()

    @property
    def relation(self):
        base = self.root_id + "/" + self.facet
        return base + "/" + self.refinement + "/" + self.setting.casefold() if self.refinement else base

    @property
    def graph_id(self):
        return sha256((MARKER+"\0"+self.relation).encode()).hexdigest()


def question_for(subject,facet):
    return FACETS[facet].format(subject=subject)


def parse(prompt, context=None):
    if not isinstance(prompt,str) or len(prompt)>250:
        return None
    text = prompt.strip().rstrip("?.!").strip()
    text = re.sub(r"^(?:please |(?:could|would|can) you (?:please )?)", "", text, flags=re.I)
    for facet,scope,patterns in REFINEMENTS:
        for pattern in patterns:
            match = pattern.fullmatch(text)
            if not match:
                continue
            name = re.sub(r"^(?:a|an|the) ", "", match["subject"], flags=re.I)
            setting = re.sub(r"^(?:a|an|the) ", "", match.groupdict().get("setting",""), flags=re.I)
            if not (set((name+" "+setting).casefold().split()) & UNSAFE_SUBJECT):
                return Request(name,facet,scope,setting)
            return None
    for facet,patterns in PATTERNS.items():
        for pattern in patterns:
            match = pattern.fullmatch(text)
            if not match:
                continue
            name = re.sub(r"^(?:a|an|the) ", "", match["subject"], flags=re.I)
            if name.casefold() in PRONOUNS:
                return Request(context or "", facet)
            if set(name.casefold().split()) & UNSAFE_SUBJECT:
                continue
            # An unqualified lower-case noun with an indefinite article can denote a
            # different sense from a short uppercase acronym (e.g. an animal vs memory).
            if len(name)<=4 and name.islower() and match["subject"].lower().startswith(("a ", "an ")):
                name = match["subject"]
            return Request(name, facet)
    return None


def lesson_rows(answer):
    # Spans refer to the original, unedited answer, including lists and qualifications.
    rows = []
    if not isinstance(answer,str) or len(answer)>16000 or DEFER_CLAIM.search(answer) or "```" in answer:
        return rows
    for match in re.finditer(r"[^.!?\n]+(?:[.!?]+|(?=\n|$))|[.!?]+",answer):
        a,b = match.span()
        while a<b and answer[a].isspace():
            a+=1
        if a==b:
            continue
        if rows and (b-a<4 or not re.search(r"[A-Za-z]",answer[a:b])
                     or rows[-1][1]-rows[-1][0]<4):
            rows[-1] = (rows[-1][0],b)
        else:
            rows.append((a,b))
    return rows if (0<len(rows)<=64 and any(re.search(r"[A-Za-z]",answer[a:b]) for a,b in rows)
                    and all(len(answer[a:b].encode())<=4000 for a,b in rows)) else []


def _definition_support(store, frame, question, primary):
    if issue:=completion_issue(primary):
        raise ValueError(issue)
    answer=primary["answer"]
    subject=r"(?<!\w)"+r"\s+".join(map(re.escape,frame.subject.split()))+r"(?!\w)"
    if re.search(subject,answer,re.I):
        return {}
    if frame.facet=="what" or primary.get("prompt")!=question or not re.search(subject,question,re.I):
        raise ValueError("The primary answer does not explicitly ground the subject.")
    definition=Request(frame.subject,"what")
    observed=_stored(store,definition)
    if not observed:
        raise ValueError("This implicit subject has no admitted definition to ground it.")
    # The current question supplies the referent. Require a meaningful word shared
    # with its verified definition as evidence for asking the teacher to check the link.
    common=set("across along among based because being could includes including often other people refers results sometimes something these those through typically users using where which would".split())
    def terms(text):
        return set(re.findall(r"[a-z]{5,}",text.casefold()))-common
    anchor,_,source=observed
    shared=sorted(terms(anchor["answer"]) & terms(answer))
    if not shared:
        raise ValueError("The reply supplies no vocabulary grounding it in this subject's verified definition.")
    return dict(source_id=source,graph_id=definition.graph_id,terms=shared,definition=anchor["answer"])


def _confirm(prompt, frame, primary, call, reference, budget, support):
    spans = lesson_rows(primary["answer"])
    issue=completion_issue(primary)
    if issue:
        raise ValueError(issue)
    if not spans:
        raise ValueError("The teacher answer lacked usable source sentences or requested clarification.")
    raw = primary["answer"]
    # Two source options with randomized deterministic order. The foil contains the same
    # subject but explicitly has no evidence about the facet. The teacher may reject both.
    foil = f"The term {frame.subject} occurs on this page; its meaning and uses are unspecified."
    if len(raw.strip())<25 or '?' in raw:
        raise ValueError("The teacher supplied an incomplete claim or sought clarification.")
    expected = ("A","B")[int(sha256(raw.encode()).hexdigest()[-1],16)%2]
    options = (raw,foil) if expected=="A" else (foil,raw)
    target=DESCRIPTIONS[frame.facet]
    if frame.refinement:
        target += f", specifically {frame.refinement}" + (f" in {frame.setting}" if frame.setting else "")
    context=("Previously verified definition: "+support["definition"]+
             "\nRead the reply in the context of its original question. A related word alone is insufficient.\n") if support else ""
    question = (f"Question: {prompt}\n{context}Read passages A and B as evidence. Which passage actually explains "
                f"{target} for {frame.subject}? A mention of a subject alone does not count. "
                f"If neither passage explains that question, answer NEITHER.\nA: {options[0]}\nB: {options[1]}\n"
                "Reply only A or B or NEITHER.")
    boundary = (f"Question: {prompt}\nEvidence: {foil}\n"
                f"Does this evidence alone supply {target} for {frame.subject}? "
                "Judge only the evidence provided here. Reply SUPPORTED if it contains the requested "
                "information, or INSUFFICIENT if it only names the subject or omits the information.")
    from path_native_client import continue_visible_answer
    receipts=[]
    for query,labels in ((question,("A","B","NEITHER")),(boundary,("SUPPORTED","INSUFFICIENT"))):
        with continue_visible_answer(query,"\n"):
            check = call(query, reference, general_text=True, max_tokens=min(budget or 160,160), answer_choices=labels)
        if (completion_issue(check) or check["id"] in [primary["id"], *(r["id"] for r in receipts)]
                or any(check.get(k)!=primary.get(k) for k in ("teacher_provider","teacher_adapter"))):
            raise ValueError("Independent, complete observations from the same connected teacher are required.")
        receipts.append(check)
    choices=[r["answer"].strip(" .!\n\t*\"'").upper() for r in receipts]
    return spans, receipts, {"target":choices[0]==expected,"control":choices[1]=="INSUFFICIENT"}, expected, choices


def _candidate(frame, primary, spans, source_id, prompt, support):
    answer = primary["answer"]
    clauses = {i:answer[a:b] for i,(a,b) in enumerate(spans,1)}
    # Edge 3 references the preceding source sentence for discourse order. This
    # link does not assert that adjacency implies causation.
    edges = [(n-1,n,3) for n in clauses if n>1]
    groups=[]
    for n,(a,b) in enumerate(spans,1):
        if not groups or "\n" in answer[spans[n-2][1]:a]:
            groups.append(dict(role="explanation",paragraph=len(groups)+1,nodes=[]))
        groups[-1]["nodes"].append(n)
    routing=dict(prompt=prompt if frame.refinement else question_for(frame.subject,frame.facet),groups=groups,
                 terms={n:[MARKER, "source="+source_id] if n==1 else [MARKER] for n in clauses},
                 labels={n:f"{frame.subject} · {frame.facet} · {n}" for n in clauses})
    if support:
        routing["terms"][1].append("requires="+support["source_id"])
    evidence=dict(topic=frame.graph_id, teacher_answer=answer, teacher_request_id=primary["id"],
                  teacher_provider=primary.get("teacher_provider"), root_id=frame.root_id,facet=frame.facet,
                  source_spans=spans,routing=routing,source_id=source_id)
    return dict(clauses=clauses,edges=edges,evidence=evidence)


def _stored(store, frame):
    from moc_teaching_loop import claim_status
    for record in memory.catalog(store):
        if record["topic"]!=frame.graph_id:
            continue
        first=record["terms"].get(1,[])
        source=next((word[7:] for word in first if word.startswith("source=")),None)
        if not source or MARKER not in first:
            return None
        prerequisite=next((word[9:] for word in first if word.startswith("requires=")),None)
        if prerequisite:
            base=Request(frame.subject,"what")
            if frame.graph_id==base.graph_id:
                return None
            current=_stored(store,base)
            if not current or current[2]!=prerequisite:
                return None
        status=claim_status(store,"explanation",frame.relation,source)
        if not status.get("active"):
            return None
        groups=[row["nodes"] for row in record["routing"]["groups"]]
        roots=[n for group in groups for n in group]
        value=memory.explain(store,roots,topic=frame.graph_id,groups=groups)
        if value:
            return value,status,source
    return None


def handle(prompt, store, reference, run, stage, admission, call, budget, on_event=None):
    frame=parse(prompt)
    if frame is None or not frame.subject:
        return False
    from moc_native_science import apply_serve, lib as _sci_lib, store_is_native_ready, take_json
    if isinstance(prompt, str) and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        rc = _sci_lib().anpm_concept_explanation_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
        if rc == 1 and out.value:
            data = take_json(out)
            run.update(graph={"primitives": {}}, training_junctions=[])
            apply_serve(data, run, stage, admission)
            from moc_component_curriculum import connect as schedule_component
            src_id = (data.get("concept_explanation") or {}).get("source_id")
            if src_id:
                schedule_component(store, frame, src_id, run)
            return True
        if out.value:
            _sci_lib().anpm_science_free(out)
    trace=dict(subject=frame.subject,facet=frame.facet,root_id=frame.root_id,graph_id=frame.graph_id,
               refinement=frame.refinement,setting=frame.setting,node_ids=[],links=[],scope="unknown")
    run.update(variant="concept_explanation",skill="explanation",concept_explanation=trace,
               graph={"primitives":{}},training_junctions=[])
    stage("concept_bind","Bind subject and requested relationship","ok",trace.copy())
    from moc_component_curriculum import connect as schedule_component
    material=_stored(store,frame)
    if material:
        result,status,source=material
        schedule_component(store,frame,source,run)
        trace.update(scope=status["scope"],claim_id=status["claim_id"],source_id=source,node_ids=result["node_ids"],
                     links=[{"from":frame.root_id,"relation":frame.facet,"to":frame.graph_id}])
        admission("hit","Follow the verified concept relationship","ok",**trace)
        for step in result["steps"]:
            stage("concept_node_"+str(step["node_id"]),step["label"],"ok",
                  {"node_id":step["node_id"],"clause":step["text"],"facet":frame.facet})
        run.update(route="moc",route_kind="anpm_only",execution_route="ANPM only",accepted=True,
                   program=["decode_clause"]*len(result["node_ids"]),answer=result["answer"])
        from moc_boundary_curriculum import connect
        connect(store, frame, source, run, stage)
        stage("native","Teacher inference","skipped",{"execution":"Verified relationship covered this question."})
        return True
    admission("miss","Teach the missing concept relationship","miss",**trace)
    try:
        start=perf_counter()
        primary=call(prompt,reference,general_text=True,max_tokens=budget,on_event=on_event)
        run.update(native=primary,answer=primary["answer"],route=primary["route"],prompt_rows=primary["prompt_rows"],
                   decode_rows=primary["decode_rows"],ordinary_wall_ms=(perf_counter()-start)*1000)
        trace["teacher_id"]=primary["id"]
        stage("concept_teacher","Teacher answered the question","executed",
              {"request_id":primary["id"],"output":primary["answer"],"facet":frame.facet})
    except (RuntimeError,OSError,ValueError) as exc:
        run.update(route="error",answer=None,reason=str(exc),prompt_rows=None,decode_rows=None)
        return True
    from moc_teaching_loop import record_trial,enqueue_topic
    start=perf_counter()
    source=sha256((primary["id"]+"\0"+primary["answer"]).encode()).hexdigest()
    try:
        support=_definition_support(store,frame,prompt,primary)
        spans,probes,checks,expected,choices=_confirm(prompt,frame,primary,call,reference,budget,support)
        run["qualification"]=dict(teacher_calls=len(probes),prompt_positions=sum(p["prompt_rows"] for p in probes),
                                  decode_positions=sum(p["decode_rows"] for p in probes),elapsed_ms=(perf_counter()-start)*1000)
        evidence=dict(teacher_provider=primary.get("teacher_provider"),teacher_adapter=primary.get("teacher_adapter"),source_spans=spans,
                      definition_grounding={k:v for k,v in support.items() if k!="definition"},
                      counterfactual_ids=[p["id"] for p in probes],verified_choices=choices,expected_choices=[expected,"INSUFFICIENT"])
        result=record_trial(store,domain="explanation",relation=frame.relation,source_id=source,
                            teacher_id=primary["id"],checks=checks,
                            evidence=evidence)
        trace.update(scope=result["scope"],claim_id=result["claim_id"],source_id=source)
        if not result["active"]:
            raise ValueError("The connected teacher did not identify the source-supported relationship.")
        candidate=_candidate(frame,primary,spans,source,prompt,support)
        candidate["evidence"].update(evidence)
        admit=memory.admit(store,**candidate)
        trace.update(node_ids=sorted(candidate["clauses"]),links=[{"from":frame.root_id,"relation":frame.facet,"to":frame.graph_id}])
        stage("concept_verify","Ground the relationship in teacher sentences and a contrast","ok",dict(**evidence,scope=result["scope"]))
        admission("admitted" if admit["changed"] else "confirmed","Acquire the scoped explanation","ok",**trace)
        from moc_boundary_curriculum import connect
        connect(store, frame, source, run, stage)
        schedule_component(store,frame,source,run)
        if not frame.refinement:
            trace["agenda"]=enqueue_topic(store,frame.subject,frame.facet,root_id=frame.root_id,teacher_id=primary["id"])
    except (OSError,RuntimeError,ValueError) as exc:
        admission("rejected","Concept relationship withheld","abstain",reason=str(exc),**trace)
    return True


def compound(prompt, store, reference, run, stage, admission, ask_clause, budget):
    """Resolve independent questions in order, allowing one explicit shared referent."""
    if len(prompt)>480:
        return False
    parts=re.split(r"\s*(?:[,;?]\s*and\s+|[;?]\s+|\s+and\s+)(?=(?:who|what|why|where|when)\b)",prompt,flags=re.I)
    if not 2<=len(parts)<=4:
        return False
    requests=[]
    subject=""
    for original in parts:
        parsed=parse(original)
        if parsed is None or (not parsed.subject and not subject):
            return False
        frame=parsed if parsed.subject else parse(original, subject)
        if subject and frame.key!=Request(subject,frame.facet).key:
            return False
        subject=frame.subject
        requests.append((frame,original if parsed.subject else question_for(frame.subject,frame.facet)))
    children=[]
    for frame,question in requests:
        child=ask_clause(question, admissions_path=store, desktop_clock=reference, default_zone=run["default_zone"],
                         general_max_tokens=budget,grounded=True,save=False)
        children.append(child)
        stage("concept_clause","Resolve "+frame.facet+" about "+frame.subject,child["route"],
              {"question":question,"request_id":child["id"],"concept":child.get("concept_explanation"),
               "teacher_calls":len(child.get("foreground_teacher_calls",[]))})
    complete=all(c.get("answer") and (c["route"]=="moc" or (c.get("native") or {}).get("finish_reason")=="eos")
                 for c in children)
    number_local=sum(c["route"]=="moc" for c in children)
    route="error" if not complete else "moc" if number_local==len(children) else "hybrid" if number_local else children[-1]["route"]
    paths=[c.get("concept_explanation") or {} for c in children]
    run.update(variant="concept_explanation_compound",skill="explanation",accepted=complete and route=="moc",
               route=route,answer="\n\n".join(c["answer"] for c in children) if complete else None,
               route_kind="anpm_only" if route=="moc" else "hybrid_subtasks",
               execution_route={"moc":"ANPM only","hybrid":"ANPM + connected teacher","error":"Incomplete"}.get(route,"Teacher only"),
               subtasks=[{"prompt":c["prompt"],"answer":c["answer"],"answered_by":c["route"],
                          "teacher_calls":len(c.get("foreground_teacher_calls",[])),"elapsed_ms":c["elapsed_ms"],
                          "prompt_rows":c["prompt_rows"],"decode_rows":c["decode_rows"],"concept":p} for c,p in zip(children,paths)],
               concept_explanation={"root_id":requests[0][0].root_id,"subject":subject,"facets":[f.facet for f,q in requests],
                    "scope":"local" if all(p.get("scope") in ("local","promoted") for p in paths) else "partial",
                    "links":[link for p in paths for link in p.get("links",[])]})
    for key in ("prompt_rows","decode_rows"):
        counts=[c.get(key) for c in children]
        run[key]=sum(counts) if None not in counts else None
    admission("subtasks","Assemble the requested concept relationships","ok" if complete else "error",
              decisions=[c["admission"]["decision"] for c in children],execution_route=run["execution_route"])
    return True
