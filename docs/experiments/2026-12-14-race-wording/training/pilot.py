"""Distill unfamiliar descriptions of ordered evidence into typed language entries."""
from hashlib import sha256
import json
import re
from pathlib import Path

from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import obj, STRING
from moc_event_scope import _split_request, key
from moc_event_teacher import enum
from moc_role_teacher import call
from moc_router_cycle import _lock, _read, _save

VERSION = "event-report-lesson.v1"
BASIS = ("official", "crossing", "time")
SCOPE = ("event", "qualifying", "final")
KINDS = ("question_forms", "placing_forms", "frame_forms")


def folder_for(store, item):
    return store.path / VERSION / contract_id(teacher_configuration()) / contract_id([item["teacher_id"],item["prompt"]])


def ask(folder, label, system, data, schema):
    return call(folder, label+"-"+contract_id([system,data,schema])[:18],system,data,schema)[1]


def source_plan(folder, prompt):
    return ask(folder, "source",
        "Is this one factual question about two named competitors in ONE reported race or its qualifying round and/or final? "
        "To qualify it must include exactly two completed distinct placings, finish-line positions or timings, for two distinct participants. "
        "Reject ties, forecasts, negation, hypothetical situations, unrelated events, different divisions, correction, disqualification, practice, incomparable quantities and answers supplied by assumption. "
        "It IS eligible if asking for a result which cannot be determined from the explicitly given stage or measurement. "
        "Copy first and second participant exactly in the order they appear in the evidence (not sorted by result). "
        "state ONE or TWO for the position actually reported for each, even if question asks for different evidence.",
        prompt, obj(dict(usable=enum("YES","NO"),first=STRING,second=STRING,
                         rank_a=enum("ONE","TWO","OTHER"),rank_b=enum("ONE","TWO","OTHER"))))


def surface_parts(prompt, plan):
    from moc_role_projection import PRONOUN, PREFIX, BLOCK
    split = _split_request(prompt)
    if not split or plan.get("usable")!="YES" or {plan["rank_a"],plan["rank_b"]}!={"ONE","TWO"}:
        return None
    q,a,b=split
    people=[plan["first"],plan["second"]]
    if people[0]==people[1] or any(not re.fullmatch(r"[A-Z][a-z]{1,21}",p) or p.lower() in (BLOCK|PRONOUN|PREFIX)-{"may","will"} for p in people):
        return None
    passage=prompt[a:b]
    if any(len(re.findall(r"\b"+re.escape(name)+r"\b",passage))!=1 for name in people):
        return None
    start = passage.find(people[0])
    end = passage.find(people[1])
    if not 0<=start<end:
        return None
    lead=passage[:start].strip().rstrip(",").strip()
    middle=passage[start+len(people[0]):end].strip()
    matched=re.fullmatch(r"(.+?)(,?\s+(?:and|while|whereas)|,\s*with)", middle, re.I)
    if not matched:
        return None
    terms=[matched[1].strip(),passage[end+len(people[1]):].strip()]
    def words(phrase):
        return " ".join(phrase.casefold().split())
    segments=[words(x) for x in [q,*terms,lead]]
    if any(x and not re.fullmatch(r"[a-z]+(?:[-' ][a-z]+)*",x) for x in segments):
        return None
    if any(not x or len(x)>96 for x in segments[:3]) or len(segments[3])>68:
        return None
    if any(BLOCK.intersection(x.split()) for x in segments[1:]):
        return None
    return dict(question=segments[0],terms=segments[1:3],lead=segments[-1],names=people,
                ranks=[1 if plan["rank_a"]=="ONE" else 2,1 if plan["rank_b"]=="ONE" else 2],story=passage)


def classify(folder, kind, surface, story):
    common = (
        "Read the quoted fragment using the passage only to resolve omitted words. Report the EXACT kind of information. "
        "official = race result/placing; crossing = physical finish-line order even if a later ruling changes official result; "
        "time = fastest/second fastest times independent of physical order. "
        "Scope refers ONLY to words inside the fragment itself: qualifying if it explicitly specifies qualifying, final if it explicitly specifies the final, otherwise event. "
        "Do not inherit a stage for this field from an earlier phrase. "
    )
    if kind == "frame_forms":
        return ask(folder,"classify-frame",common+"This is a sentence introduction before a participant, not the participant's own predicate. Does it explicitly introduce a round of a real event with no additional condition? "
            "Choose basis any when the phrase just introduces the final or qualifying stage with no reference to a physical finish or timing. "
            "A frame announcing a completed round and listing its standings may establish official placings.",
            dict(fragment=surface,passage=story),
            obj(dict(usable=enum("YES","NO"),scope=enum(*SCOPE),basis=enum(*BASIS,"any"))))
    if kind == "question_forms":
        policy="The fragment is a full question. Classify which person's position is REQUESTED and the explicit stage and measurement in the question. Ignore whether the passage can deliver it. "
        schema=obj(dict(usable=enum("YES","NO"),rank=enum("ONE","TWO"),scope=enum(*SCOPE),basis=enum(*BASIS)))
    else:
        policy = ("The fragment is exactly what follows the named participant. What rank and basis does that text REPORT? "
            "Classify dependence on preceding language. none = self-contained assertion after a name. "
            "previous = pronoun/ellipsis referring to a preceding explicit physical line or time predicate (e.g., 'it', 'the next'). "
            "frame = a bare positional complement rather than a self-contained reporting verb, requiring a sentence frame or explicit previous result. "
            "Reject generic running leads or actions that could be unrelated to a completed race. "
            "Evaluations will preserve dependencies, a bare 'won' may express a completed win in this race context.")
        schema=obj(dict(usable=enum("YES","NO"),rank=enum("ONE","TWO"),scope=enum(*SCOPE),basis=enum(*BASIS),dependency=enum("none","previous","frame")))
    return ask(folder,"classify-"+kind,common+policy,dict(fragment=surface,passage=story),schema)


def propose(folder, prompt):
    plan=source_plan(folder,prompt)
    parts=surface_parts(prompt,plan)
    if not parts:
        raise ValueError("The teacher could not locate two distinct people and completed ranked observations.")
    labels={}
    for kind, forms in [("question_forms",[parts["question"]]), ("placing_forms",parts["terms"]),("frame_forms",[parts["lead"]] if parts["lead"] else [])]:
        labels[kind]={form:classify(folder,kind,form,parts["story"]) for form in forms}
    return parts,labels

def choose(folder,label,system,data,options):
    return ask(folder,label,system,data,obj(dict(result=enum(*options))))["result"]


def read_slot(folder, kind, phrase, parts, hint):
    """Independent labels plus intervened passages; do not trust a joint label blindly."""
    if not hint["usable"]=="YES":
        raise ValueError("The teacher rejected the surface fragment: "+phrase)
    base = dict(text=phrase, slot=kind)
    stage = choose(folder,"literal-stage",
        "Classify only the quoted text itself, without importing any surrounding narrative. Which race STAGE is actually specified by these words? "
        "Return QUALIFYING for explicit qualifying/preliminary, FINAL for explicit title-deciding final, or UNSPECIFIED if the words contain no stage. "
        "The word for a completed result need not specify a stage.", base, ["UNSPECIFIED","QUALIFYING","FINAL"])
    scope={"UNSPECIFIED":"event","QUALIFYING":"qualifying","FINAL":"final"}[stage]
    if kind=="frame_forms":
        basis=hint["basis"]
        if scope=="event":
            raise ValueError("Opening frame has no verified event stage.")
        return [scope,basis]
    typ = choose(folder,"measurement",
        "Which measurement is named by this exact text in context? Use OFFICIAL for recorded placings/winner/runner-up. "
        "Use LINE for explicitly physical traversal of the finish line, CLOCK for explicitly ranked elapsed times. "
        "A final winner and a fastest qualifier can differ. Bare ellipsis inherits the measurement it refers to. OTHER if conditional, hypothetical, uncertain or unrelated.",
        dict(fragment=phrase,context=parts["story"],slot=kind),["OFFICIAL","LINE","CLOCK","OTHER"])
    if typ=="OTHER":
        raise ValueError("Unverified race measurement: "+phrase)
    basis={"OFFICIAL":"official","LINE":"crossing","CLOCK":"time"}[typ]
    if kind=="question_forms":
        rank=choose(folder,"query-rank",
            "Read this question by itself. Is it asking for the winner / first participant, or runner-up / second participant, on the measurement it specifies? "
            "Use OTHER for any other purpose or a conditional extra constraint. Do not solve the question or use the order in which names were mentioned.",
            phrase,["FIRST","SECOND","OTHER"])
        if rank=="OTHER":
            raise ValueError("Unknown requested ordinal.")
        return [1 if rank=="FIRST" else 2,scope,basis]
    i=parts["terms"].index(phrase)
    rank=parts["ranks"][i]
    grammatical = choose(folder,"grammatical-gap",
        "Classify the grammar of this whole participant complement. VERBAL if it includes an independent completed assertion, with no omitted measurement or antecedent. "
        "ANAPHORIC if it uses a pronoun for an omitted object or an ellipsis requiring a preceding measurement. "
        "COMPLEMENT if it is a bare prepositional position, without a reporting verb, needing an enclosing completed-event frame. "
        "If a bare time comparison omits the earlier time measurement choose ANAPHORIC.",
        dict(fragment=phrase,context=parts["story"]), ["VERBAL","ANAPHORIC","COMPLEMENT"])
    dep={"VERBAL":"none","ANAPHORIC":"previous","COMPLEMENT":"frame"}[grammatical]
    return [rank,scope,basis,dep]


INTERVENTION_NAMES=("Ava","Theo")
MEASURE_TEXT={
    "official":"The official result lists {a} in first place and {b} in second place.",
    "crossing":"{a} physically crossed the finish line first and {b} crossed it second.",
    "time":"{a} recorded the fastest elapsed time and {b} recorded the second-fastest elapsed time.",
}
ASK_BASIS={
    "official":("Who had the official first placing","Who had the official second placing"),
    "crossing":("Who physically crossed the finish line first","Who physically crossed the finish line second"),
    "time":("Who recorded the fastest elapsed time","Who recorded the second-fastest elapsed time"),
}


def answer_person(folder,evidence,question,names=INTERVENTION_NAMES):
    return choose(folder,"answer",
        "Answer this race-reading question using only the stated passage. Choose the named person if the text establishes the requested result. "
        "Choose UNKNOWN when it only supplies results from another round or another measurement, including official placing versus physical crossing. "
        "A penalty or start-time differences can make the three orders disagree. Interpret question idioms naturally.",
        dict(evidence=evidence,question=question),[*names,"UNKNOWN"])


def question_witness(folder, phrase, label):
    rank,scope,basis=label
    stage="the race" if scope=="event" else ("qualifying" if scope=="qualifying" else "the final")
    for order in (INTERVENTION_NAMES,INTERVENTION_NAMES[::-1]):
        a,b=order
        # Set the other two measurements to the opposite order. This catches
        # systematic collapse of a physical or timing question into official rank.
        facts=[MEASURE_TEXT[m].format(a=(a if m==basis else b),b=(b if m==basis else a)) for m in BASIS]
        story="The following facts concern "+stage+". "+" ".join(facts)
        if answer_person(folder,story,phrase+"?")!=order[rank-1]:
            return False
    if scope in ("final","qualifying"):
        other="qualifying" if scope=="final" else "the final"
        story="The only results stated concern "+other+". "+MEASURE_TEXT[basis].format(a="Theo",b="Ava")
        if answer_person(folder,story,phrase+"?")!="UNKNOWN":
            return False
    return True


def evidence_witness(folder, parts, labels):
    # Independently observe both ranks under two changes of names in the source
    # passage, including elliptical predicates with their complete context.
    for repl in (INTERVENTION_NAMES, INTERVENTION_NAMES[::-1]):
        swapped=dict(zip(parts["names"],repl))
        story=re.sub(r"\b("+ "|".join(map(re.escape,parts["names"]))+r")\b",lambda m:swapped[m[0]],parts["story"])
        for i,t in enumerate(parts["terms"]):
            rank,scope,basis,dep=labels["placing_forms"][t]
            stage=scope
            if stage=="event" and parts["lead"]:
                stage=labels["frame_forms"][parts["lead"]][0]
            if stage=="event" and i==1 and dep!="none":
                stage=labels["placing_forms"][parts["terms"][0]][1]
            question=ASK_BASIS[basis][rank-1]+{"event":"","qualifying":" in qualifying","final":" in the final"}[stage]+"?"
            if answer_person(folder,story,question)!=repl[i]:
                raise ValueError("Independent placement witness failed: "+t)
            if stage in ("qualifying","final") and rank==1 and repl==INTERVENTION_NAMES:
                other="the final" if stage=="qualifying" else "qualifying"
                if answer_person(folder,story,ASK_BASIS[basis][0]+" in "+other+"?")!="UNKNOWN":
                    raise ValueError("The source did not isolate the reported round.")


def acquire(folder,prompt):
    parts,hints=propose(folder,prompt)
    labels={kind:{form:read_slot(folder,kind,form,parts,hint) for form,hint in bank.items()}
            for kind,bank in hints.items()}
    if not question_witness(folder,parts["question"],labels["question_forms"][parts["question"]]):
        raise ValueError("Question failed independent measurement or stage witnesses: "+parts["question"])
    evidence_witness(folder,parts,labels)
    return parts,labels
