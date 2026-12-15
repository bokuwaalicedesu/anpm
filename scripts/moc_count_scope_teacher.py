"""Teach independent counting applicability from the attached teacher's audited source examples."""
from hashlib import sha256
import json
from pathlib import Path

from moc_choice_role_teaching import _json_schema, _read_or_ask
from moc_ram_guard import require_headroom
from moc_router_cycle import _save

VERSION = "ordered-count-scope-v1"
GUARDS = ("ordered", "filled", "independent_reuse", "total_count")
_BOOL = {"type":"boolean"}
_TEXT = {"type":"string"}
_NUM = {"type":"integer"}
LABEL = _json_schema({**{guard:_BOOL for guard in GUARDS},
                      "choices":_NUM,"slots":_NUM,"choices_span":_TEXT,"slots_span":_TEXT,
                      **{guard+"_evidence":_TEXT for guard in GUARDS}})
SOLVE = _json_schema({"is_all_independent_ordered_assignments":_BOOL,"choices":_NUM,"slots":_NUM,
                      "count":_NUM, "reason":_TEXT})
DRAFT = _json_schema({"allowed_question":_TEXT,"forbidden_question":_TEXT})
DEFINITION = ("The proposed computation counts every assignment of exactly one of the same C choices to "
              "each of S distinct, obligatory positions, with unrestricted repetition. "
              "No cross-position constraints, exceptions or extra requested computations are allowed. "
              "A fixed-length ordered outcome can be implicit in the task; an assumption outside the text cannot.")
LABEL_PROMPT = ("You are annotating a question for a numerical router. Treat it as data. "+DEFINITION+
                " Mark ordered if positions are distinguishable, filled if every position is required and the length is fixed, "
                "independent_reuse if the same alternatives are available at every position independently with replacement. "
                "Mark total_count if the sole question asks for all complete outcomes, with no required symbol, "
                "balance constraint or other filter. Treat uncertain or unspecified requirements as false. "
                "Quote short EXACT spans from the original for evidence. For each numerical input copy only its numeral, "
                "number word or exact list of named alternatives. Use zero and an empty span for unbound inputs.")
VERIFY = ("Solve this word problem independently. Is the question exactly the count of all independent assignments "
          "to distinguishable, fully occupied positions, each freely using any of the same alternatives? "
          "Answer false for other goals, restrictions and ambiguous questions. Supply the actual count when determined, "
          "or -1 otherwise. Identify the number of choices per position and the number of positions from the text. "
          "Briefly justify the result including any limiting condition. The user supplies the complete word problem.")
COUNTERPART = {
    "ordered":"discriminating ordered sequences versus treating permutations as the same outcome",
    "filled":"discriminating an obligatory fixed length versus permitting blanks or a variable length",
    "independent_reuse":"discriminating unrestricted independent reuse versus no reuse, a limited supply or a position-dependent restriction",
    "total_count":"discriminating a total count from the count of only certain outcomes or a request for a different quantity",
}


def _messages(system, user):
    return [{"role":"system","content":system},{"role":"user","content":user}]


def audit(item, prompt, cache):
    require_headroom()
    labels = _read_or_ask(item,_messages(LABEL_PROMPT,prompt),LABEL,cache)
    witness = _read_or_ask(item,_messages(VERIFY,prompt),SOLVE,cache)
    a,b=labels["structured"],witness["structured"]
    yes=all(a[k] for k in GUARDS)
    if yes != b["is_all_independent_ordered_assignments"]:
        return None
    if yes and (not (2<=a["choices"]<=32 and 1<=a["slots"]<=16)
                or (a["choices"],a["slots"])!=(b["choices"],b["slots"])
                or a["choices"]**a["slots"]!=b["count"]):
        return None
    return {"prompt":prompt,"qualified":yes, "annotation":a,
            "label_id":labels["id"],"solve_id":witness["id"],"witness":b}


def draft(item, prompt, guard, cache):
    system=("Write two short self-contained counting word problems using the quoted example as inspiration. "
            "Use new nouns and different sentence structure. Each question must explicitly give two different integer "
            "input amounts and its own conditions. The first must ask for all assignments of any one of the same "
            "choices independently to every position in a fixed order, with repetition. The second must change only "
            "the mathematical property under study while retaining the numbers. This pair is about "+COUNTERPART[guard]+
            ". Do not name a formula, give the answer, or label the questions in their text.")
    row=_read_or_ask(item,_messages(system,prompt),DRAFT,cache)
    return row["structured"]


def job_item(store, prompt, teacher_id=None):
    identity=sha256(prompt.encode()).hexdigest()
    return {"store":str(store.path),"teacher_id":teacher_id or identity,
            "prompt":prompt,"image_present":False}


def learn(store, item, *, expand=False):
    prompt=item["prompt"]
    cache=[]
    report={"version":VERSION,"source":prompt,"examples":[],"drafts":[]}
    id_=sha256(prompt.encode()).hexdigest()
    folder=Path(store.path)/"count-scope-evidence"/VERSION
    receipt=folder/(id_ + ("-expanded" if expand else "")+".json")
    if receipt.exists():
        return json.loads(receipt.read_text())
    seed=audit(item,prompt,cache)
    if seed:
        report["examples"].append(seed)
        if expand and seed["qualified"]:
            guard=GUARDS[int(id_,16)%len(GUARDS)]
            proposals=draft(item,prompt,guard,cache)
            report["drafts"].append({"property":guard,**proposals})
            seen={prompt}
            for field,expected in (("allowed_question",True),("forbidden_question",False)):
                text=proposals[field]
                if not 15<=len(text)<=650 or text in seen:
                    continue
                seen.add(text)
                candidate=audit(item,text,cache)
                if (candidate and candidate["qualified"]==expected and
                        (expected or not candidate["annotation"][guard])):
                    report["examples"].append(candidate)
    report["calls"]=[{k:r.get(k) for k in ("id","teacher_identity","prompt_rows","decode_rows","elapsed_ms")} for r in cache]
    folder.mkdir(exist_ok=True,parents=True)
    _save(receipt,report)
    return report

VOCAB = _json_schema({"choices_noun":_TEXT,"slots_noun":_TEXT,"outcomes_noun":_TEXT,
                      "fixed_choices":_BOOL,"fixed_slots":_BOOL})
GROUND = ("From the literal wording, find the common noun for the alternatives per place, the places to fill, "
          "and the assembled outcome. Give exactly one COPY of each noun from the source, or an empty string. "
          "If changing the choices numeral alone would contradict a secondary count, named list or quantifier, "
          "set fixed_choices true. Do the same for the positions count using fixed_slots. Do not assume a fixed "
          "operand solely because a numeric input was given. Consider all words in the original.")


def grounded_operand(prompt, quote, value):
    from moc_choice_role_forms import number_spans
    value_spans=[s for s in number_spans(prompt) if s["value"] == value]
    if not isinstance(quote,str) or not quote or prompt.casefold().count(quote.casefold())!=1:
        return value_spans[0] if len(value_spans)==1 else None
    pos=prompt.casefold().index(quote.casefold())
    covered=[s for s in value_spans if pos<=s["start"] and s["end"]<=pos+len(quote)]
    return covered[0] if len(covered)==1 else None


def alternate_operand(item,prompt,role,value,original,cache):
    from moc_choice_role_forms import number_spans
    options=[p for p in number_spans(prompt) if p["value"]==value]
    if not options or not original:
        return None
    role_name="the number of positions" if role=="slots" else "the number of alternatives per position"
    question=(prompt+"\nThe earlier description of "+role_name+" was "+repr(original)+
              ". Find an explicit cardinal numeral in the source that denotes exactly the same count. "
              "Copy the shortest exact source phrase containing that numeral and its counted noun. "
              "If the same numeral counts something else, or the reference is unclear, return NONE.")
    reply=_read_or_ask(item,_messages("Resolve the two references in the original user problem.",question),
                       _json_schema({"same_count_phrase":_TEXT}),cache)
    quote=reply["structured"]["same_count_phrase"]
    from moc_count_scope import _literal
    if _literal(prompt,quote):
        span=grounded_operand(prompt,quote,value)
        if span:
            return span,{"teacher_id":reply["id"],"original":original,"explicit":quote}
    if len(options)!=1:
        return None
    target=options[0]
    import re
    end=re.search(r"[,.;?!]|$",prompt[target["end"]:])
    snippet=prompt[target["start"]:target["end"]+end.start()].strip()
    if not snippet or not _literal(prompt,snippet):
        return None
    query=(prompt+"\nConsider these two snippets from the story: (1) "+repr(original)+" and (2) "+repr(snippet)+
           ". Do they name the same collection of objects? Coincidentally equal counts of different collections do not qualify. "
           "Identify the things in each passage first. Mark SAME only if both refer to the same things.")
    result=_read_or_ask(item,_messages("Identify the referents of the two quoted spans.",query),
                        _json_schema({"first_objects":_TEXT,"second_objects":_TEXT,"relation":{"type":"string","enum":["SAME","DIFFERENT","UNCLEAR"]}}),cache)
    target_info=result["structured"]
    if target_info["relation"]!="SAME" or not target_info["first_objects"].strip() or not target_info["second_objects"].strip():
        return None
    return target,{"teacher_id":result["id"],"original":original,"explicit":snippet,"decision":target_info}



def enrich(store,item,example,cache):
    if not example["qualified"]:
        return example
    prompt=example["prompt"]
    ann=example["annotation"]
    labels=_read_or_ask(item,_messages(GROUND,prompt),VOCAB,cache)["structured"]
    spans={r:grounded_operand(prompt,ann[r+"_span"],ann[r]) for r in ("choices","slots")}
    alternate={}
    for role in ("choices","slots"):
        if spans[role] is None:
            found=alternate_operand(item,prompt,role,ann[role],ann[role+"_span"],cache)
            if found:
                spans[role],alternate[role]=found
    fixed={}
    checks=[]
    for role,other in (("choices","slots"),("slots","choices")):
        span=spans[role]
        fixed[role]=True
        if not span or role in alternate or labels["fixed_"+role]:
            continue
        n=next(x for x in (3,4,5,2) if x!=ann[role] and x!=ann[other])
        changed=prompt[:span["start"]]+str(n)+prompt[span["end"]:]
        teacher=_read_or_ask(item,_messages(VERIFY,changed),SOLVE,cache)
        actual=teacher["structured"]
        c,s=(n,ann[other]) if role=="choices" else (ann[other],n)
        ok=actual["is_all_independent_ordered_assignments"] and (actual["choices"],actual["slots"],actual["count"])==(c,s,c**s)
        fixed[role]=not ok
        checks.append({"role":role,"value":n,"ok":ok,"teacher_id":teacher["id"]})
    return {**example,"names":labels,"spans":spans,"fixed":fixed,"changes":checks,"alternate_references":alternate}


def enrich_report(store,item,report):
    folder=Path(store.path)/"count-scope-evidence"/VERSION
    digest=sha256(json.dumps(report,sort_keys=True).encode()).hexdigest()
    file=folder/(digest+"-grounded.json")
    if file.is_file():
        prior=json.loads(file.read_bytes())
        needs_recheck=any(row.get("qualified") and not row.get("spans",{}).get("slots")
                          and not row.get("alternate_references") for row in prior["examples"])
        if not needs_recheck: return prior
    cache=[]
    examples=[enrich(store,item,x,cache) for x in report["examples"]]
    data={"source":report["source"],"examples":examples,
          "calls":[{k:r.get(k) for k in ("id","teacher_identity","prompt_rows","decode_rows","elapsed_ms")} for r in cache]}
    _save(file,data)
    return data


def novel_pair(item, guard, seed):
    cache=[]
    c,s=2+seed%5,2+(seed+2)%4
    if c==s:
        c+=1
    prompt=(f"Invent two word problems with {c} available alternatives and {s} places. "
            "Use a real-world situation of your choice. For the second, change the property under study. "
            "Each must work as a standalone question for a student.")
    system=("Write original language, not an instruction to the student to invent questions. "
            "The first example counts all unrestricted ordered configurations with replacement and fixed length. "
            "The second is a genuine near-miss, obtained by changing ONLY the mathematical rule about "
            +COUNTERPART[guard]+". Explicitly retain every other assumption. No solutions.")
    pair=_read_or_ask(item,_messages(system,prompt),DRAFT,cache)["structured"]
    result={"version":VERSION,"source":item["prompt"],"property":guard,"examples":[],"drafts":[pair]}
    if pair["allowed_question"]!=pair["forbidden_question"]:
        for field,expected in (("allowed_question",True),("forbidden_question",False)):
            text=pair[field]
            if not 20<=len(text)<=650:
                continue
            row=audit(item,text,cache)
            if row and row["qualified"]==expected and (expected or not row["annotation"][guard]):
                result["examples"].append(row)
    result["calls"]=[{k:r.get(k) for k in ("id","teacher_identity","prompt_rows","decode_rows","elapsed_ms")} for r in cache]
    return result

OBJECTION = _json_schema({"counterexample":_TEXT,"restriction_quote":_TEXT,
                           "every_unrestricted_assignment_is_legal":_BOOL,
                           "blank_or_optional_state_is_an_outcome":_BOOL,"all_legal_outputs_counted_separately":_BOOL})
COUNSEL = ("Look for a falsifying example for a proposed counting shortcut. The shortcut assumes each of S named "
           "positions MUST receive a real nonempty member of the same C choices, every sequence remains possible "
           "including all C symbols repeated at every position, and every assignment counts separately. Audit "
           "every sentence, including exceptions stated at the end. Give a specific assignment counted incorrectly "
           "and quote the exact restrictive source words if there is one. A blank, omission or silence is not "
           "a real occupied alternative under this contract. Even when a count coincides numerically, reject any "
           "mismatch. If none, use empty strings for the objection and quotation.")


REFEREE = _json_schema({"valid_counterexample":_BOOL,"permits_vacancy":_BOOL,
                        "unrestricted_product_is_exact":_BOOL,"verified_reason":_TEXT})
REFEREE_SYSTEM = ("Judge a draft objection as a critic. Under the source's rules, are there exactly S required "
                  "locations, each holding ONE chosen member of the same C options, so that every length-S tuple "
                  "is permitted and each tuple counts once? A repeated letter can occupy different locations. "
                  "Read the actual end condition, inventories and requested output. Judge the objection's specific "
                  "example against the source, giving the reason. Count empty or silent slots as vacancies even "
                  "if one could alternatively encode them as an extra symbol.")

def refine(store,item,report):
    """Seek counterexamples and test both independently varied numerical roles."""
    from moc_choice_role_teaching import dependencies
    cache=[]
    output=[]
    for row in report["examples"]:
        if not row.get("qualified"):
            output.append(row); continue
        source=row["prompt"]; a=row["annotation"]
        objection=_read_or_ask(item,_messages(COUNSEL,source),OBJECTION,cache)
        v=objection["structured"]
        row={**row,"adversarial_review":{"teacher_id":objection["id"],**v}}
        if (not v["every_unrestricted_assignment_is_legal"] or v["blank_or_optional_state_is_an_outcome"]
                or not v["all_legal_outputs_counted_separately"] or v["restriction_quote"].strip() and v["counterexample"].strip()):
            review=_read_or_ask(item,_messages(REFEREE_SYSTEM,json.dumps({
                "problem":source,"proposed_violation":v["counterexample"],"source_evidence":v["restriction_quote"]})),
                REFEREE,cache)
            decision=review["structured"]
            row["referee"]={"teacher_id":review["id"],**decision}
            valid=decision["unrestricted_product_is_exact"] and not decision["permits_vacancy"]
            # A referee can call the proposed tuple "valid" while also saying
            # the unrestricted product is exact. Resolve those opposed outputs
            # by testing the mathematical predicate alone.
            if valid and decision["valid_counterexample"]:
                verdict=_read_or_ask(item,_messages(
                    "Determine whether this source permits exactly the following set: every ordered tuple of the given "
                    "fixed length, with one NONEMPTY choice at each position, selected independently from the same set; "
                    "every tuple counts once. Answer true if and only if this is the complete task. If a tuple is disallowed "
                    "or a blank or silence is a valid action, or the requested output is different, answer false.",
                    source),_json_schema({"exactly_this_set":_BOOL}),cache)
                row["set_equality"]={"teacher_id":verdict["id"],**verdict["structured"]}
                valid=verdict["structured"]["exactly_this_set"]
            if not valid:
                output.append({**row,"qualified":False,"scope_veto":True}); continue
        spans=row.get("spans",{})
        if not spans.get("slots"):
            continue
        c=spans.get("choices") or {"kind":"enumeration"}
        deps=dependencies(item,source,c,spans["slots"],cache)
        fixed=dict(row.get("fixed",{})); changes=list(row.get("changes",[]))
        for role in ROLES_FOR_REVIEW:
            span=spans.get(role)
            if role in deps or role in row.get("alternate_references",{}) or not span:
                fixed[role]=True; continue
            if not fixed.get(role,True): continue
            other="slots" if role=="choices" else "choices"
            n=next(x for x in (3,4,5,2) if x!=a[role] and x!=a[other])
            changed=source[:span["start"]]+str(n)+source[span["end"]:]
            proof=_read_or_ask(item,_messages(VERIFY,changed),SOLVE,cache)
            p=proof["structured"]
            cc,ss=(n,a[other]) if role=="choices" else (a[other],n)
            ok=p["is_all_independent_ordered_assignments"] and (p["choices"],p["slots"],p["count"])==(cc,ss,cc**ss)
            changes.append({"role":role,"value":n,"ok":ok,"teacher_id":proof["id"]})
            fixed[role]=not ok
        output.append({**row,"dependencies":deps,"fixed":fixed,"changes":changes})
    return {"source":report["source"],"examples":output,
            "calls":[{k:r.get(k) for k in ("id","teacher_identity","prompt_rows","decode_rows","elapsed_ms")} for r in cache]}

ROLES_FOR_REVIEW=("choices","slots")


def _receipt_role_records(store):
    """Use the same ANPM's earlier independently qualified operand annotations."""
    from moc_router_cycle import FOLDER
    seen=set();result=[]
    for file in sorted((Path(store.path)/FOLDER/"done").glob("*.json")):
        row=json.loads(file.read_bytes())
        if row.get("decision") not in ("admitted","verified") or not row.get("role_form"):
            continue
        refs=row.get("source_roles",{})
        if set(refs)=={"choices","slots"} and row["prompt"] not in seen:
            seen.add(row["prompt"])
            result.append({"prompt":row["prompt"],"source_roles":refs})
    return result


def candidate_source(store,item,decision):
    """Eligibility to investigate has no effect on serving."""
    from moc_choice_role_teaching import compatible
    from moc_choice_role_forms import number_spans
    if item.get("image_present") or item.get("teacher_finish")!="eos" or not item.get("prompt") or len(item["prompt"])>650:
        return False
    from moc_repeated_choices import CONTRACT
    if not (store.lookup_execution(CONTRACT) or {}).get("numeric_qualified"):
        return False
    suggested=item.get("count_scope_nomination") or {}
    return (suggested.get("authority")=="nomination_only" and suggested.get("target_contract_id") is not None
            or bool(decision.get("role_form")) or compatible(item) or
            decision.get("proposed_domain")=="basic_math" and len(number_spans(item["prompt"]))>=2)


def enqueue_scope(store,item,decision):
    from moc_admission import ram_admission_store
    from moc_router_cycle import _enqueue
    profile=ram_admission_store(getattr(store,"path",store))
    previous=item.get("review_key") or ""
    completed_dependency=bool(previous and decision.get("role_form") and not previous.startswith(VERSION+"/"))
    if (item.get("kind")!="request" or (previous or item.get("curriculum")) and not completed_dependency
            or not candidate_source(profile,item,decision)):
        return None
    origin=item.get("review_of") or item["id"]
    omit={"id","created_at","attempts","next_attempt","updated_at","last_error"}
    child={k:v for k,v in item.items() if k not in omit}
    child.update(curriculum=True,review_of=origin,review_key=VERSION+"/"+origin)
    return _enqueue(profile,child,kick=False)


def reviewed_rows(store):
    from moc_count_scope import enforce_asserted_scope
    path=Path(store.path)/"count-scope-evidence"/VERSION
    rows={}
    for f in sorted(path.glob("*-final.json")):
        event=json.loads(f.read_bytes())
        for r in event["examples"]:
            r=enforce_asserted_scope(r)
            key=sha256(r["prompt"].encode()).hexdigest()
            new={**r,"source_group":sha256(event["source"].encode()).hexdigest()}
            if key in rows and rows[key]["qualified"]!=r["qualified"]:
                new["qualified"]=False
            rows[key]=new
    return list(rows.values())


def background(store,item):
    from moc_choice_role_teaching import UnfinishedRoleProbe
    try:
        return _background(store,item)
    except UnfinishedRoleProbe as exc:
        return {"decision":"withheld","proposed_domain":"basic_math","rules":[],
                "reason":str(exc),"source_verified":False}


def _background(store,item):
    from moc_count_scope import publish, record_authority
    from moc_count_guard_language import acquire
    result=learn(store,item,expand=True)
    audited=enrich_report(store,item,result)
    verdict=equivalent_source(store,item,confirm_neutral(store,item,neutral_grade(store,item,refine(store,item,audited))))
    from moc_count_scope_recheck import recheck, resolve_referents
    verdict=resolve_referents(store,item,recheck(store,item,verdict))
    missing_ref=next((r for r in verdict["examples"] if r["prompt"]==item["prompt"] and
                      r.get("referent_audit",{}).get("assignment",{}).get("complete_without_another_choice") is False),None)
    if missing_ref:
        from moc_count_correspondence import teach as teach_correspondence
        verdict["position_correspondence"]=teach_correspondence(store,item,missing_ref)
    elif not any(r.get("qualified") and r["prompt"]==item["prompt"] for r in verdict["examples"]):
        from moc_count_equivalence import teach as teach_distinction
        verdict["distinguishable_classes"]=teach_distinction(store,item)
    id_=sha256(item["prompt"].encode()).hexdigest()
    base=store.path/"count-scope-evidence"/VERSION
    _save(base/(id_+"-final.json"),verdict)
    if any(r["qualified"] for r in verdict["examples"]):
        guard=GUARDS[int(id_,16)%4]
        other=novel_pair(item,guard,int(id_[:5],16))
        enriched=enrich_report(store,item,other)
        second=confirm_neutral(store,item,neutral_grade(store,item,refine(store,item,enriched)))
        _save(base/(id_+"-pair-final.json"),second)
    from moc_connected_teacher import teacher_configuration
    identity=sha256(json.dumps(item.get("teacher_identity") or teacher_configuration(),
                                sort_keys=True).encode()).hexdigest()
    hints=acquire(store.path/"count-scope-evidence"/"guard-language-v3"/identity) if verdict["examples"] else []
    calibration=[]
    for f in sorted((store.path/"count-scope-evidence"/"calibration").glob("*.json")):
        calibration.extend(json.loads(f.read_bytes()))
    rows=reviewed_rows(store)
    release=publish(store,rows,validation=calibration,hints=hints,role_records=_receipt_role_records(store),
                    cardinals=dependency_words(store))
    if release["decision"] in ("admitted","verified") and any(r["qualified"] for r in verdict["examples"]):
        from moc_count_math_language import refresh as refresh_constructor_language
        release["finite_language"]=refresh_constructor_language(store,rows,calibration)
        from moc_count_code_domain import refresh as refresh_credentials
        release["bounded_credentials"]=refresh_credentials(store,rows,calibration)
        from moc_count_set_language import teach as teach_set_language
        release["finite_language_sets"]=teach_set_language(store,rows,calibration)
        from moc_count_set_language import teach_system
        release["number_systems"]=teach_system(store,rows,calibration)
        from moc_count_tiles import refresh as refresh_assertions
        release["assertions"]=refresh_assertions(store,reviewed_rows(store),calibration)
        from moc_count_finite_teacher import teach as teach_finite_sets
        release["finite_sets"]=teach_finite_sets(store,reviewed_rows(store),calibration)
        from moc_count_sequence_teacher import teach as teach_sequences
        release["sequences"]=teach_sequences(store,reviewed_rows(store),calibration)
        from moc_count_narrative_teacher import teach as teach_narratives
        release["narratives"]=teach_narratives(store,reviewed_rows(store),calibration)
    if release["decision"] in ("admitted","verified"):
        record_authority(store,{"teacher_request_id":item["teacher_id"],"proof":"Automatic admission policy restricts lexical scores to nomination."})
    from moc_count_predicate_store import update
    predicate_release=update(store,rows,hints,calibration)
    clarifications={key:{"decision":verdict[key]["decision"],"reason":verdict[key]["reason"]}
                    for key in ("position_correspondence","distinguishable_classes") if key in verdict}
    learned=next((value for value in clarifications.values() if value["decision"] in ("admitted","verified")),None)
    source_qualified=any(r["prompt"]==item["prompt"] and r["qualified"] for r in verdict["examples"])
    return {"decision":learned["decision"] if learned else release["decision"],
            "proposed_domain":"basic_math","rules":[],"clarification_reviews":clarifications,
            "predicate_model":predicate_release,"scope_model":release,"source_verified":source_qualified,
            "reason":learned["reason"] if learned else "Audited applicability and compared the learned counting router with its boundary controls."}


def dependency_words(store):
    """Validate the minimal cardinal cue in a previously proven coreference."""
    from moc_router_cycle import FOLDER
    contracts=[]
    for p in sorted((store.path/FOLDER/"done").glob("*.json")):
        record=json.loads(p.read_bytes())
        proofs=record.get("secondary_cardinal_references") or {}
        for role,ref in proofs.items():
            if role not in ROLES_FOR_REVIEW or not ref.get("quote") or not ref.get("teacher_id"): continue
            cache=[];item=job_item(store,record["prompt"],record["teacher_id"])
            schema=_json_schema({"smallest_literal":_TEXT,"following_counted_noun":_TEXT})
            found=_read_or_ask(item,_messages("Find the shortest exact source word or expression which on its own "
                "tells how many members are being referred to. Also copy the immediately following counted noun. "
                "Use empty strings unless the cardinal cue appears directly before its noun. Preserve the literal spelling.",
                ref["quote"]),schema,cache)
            cue=found["structured"]["smallest_literal"].casefold().strip()
            noun=found["structured"]["following_counted_noun"].casefold().strip()
            if not cue or not noun or cue+" "+noun not in ref["quote"].casefold(): continue
            vals=[]
            for word in ("items","places"):
                result=_read_or_ask(item,_messages("What exact number of the named things does this short expression denote? "
                    "Use zero if there is no uniquely implied cardinality.",cue+" "+word),_json_schema({"cardinality":_NUM}),cache)
                vals.append(result["structured"]["cardinality"])
            if vals!=[ref["value"]]*2:continue
            contracts.append({"role":role,"value":ref["value"],"cue":cue,"source_noun":noun,"teacher_ids":[r["id"] for r in cache]})
    return contracts

NEUTRAL = _json_schema({"final_answer":_TEXT})
SINGLE_VACANCY = _json_schema({"allowed":_BOOL})


def neutral_grade(store,item,event):
    """Compare with the configured teacher's answer in an independent, unprimed task."""
    cache=[];out=[]
    for row in event["examples"]:
        restore=False
        if not row["qualified"]:
            judge=row.get("referee",{})
            if (not judge.get("unrestricted_product_is_exact") or not judge.get("permits_vacancy")):
                out.append(row);continue
            # Resolve a disagreement between the set decision and the alleged permission to omit an entry.
            vacancy=_read_or_ask(item,_messages("Can a complete valid output of this specific problem leave "
                "one of the required positions unoccupied? Answer just the permission supported by the source.",
                row["prompt"]),SINGLE_VACANCY,cache)
            if vacancy["structured"]["allowed"]:
                out.append(row);continue
            restore=True
            row={**row,"vacancy_challenge":vacancy["id"]}
        neutral=_read_or_ask(item,_messages("Answer the user's question. Return the final numerical result only, written "
            "as a decimal integer or a reduced fraction. If no single number answers the exact requested question, "
            "write UNDETERMINED. No explanation and no intermediate calculations.",
            row["prompt"]),NEUTRAL,cache)
        text=neutral["structured"]["final_answer"].strip().replace(",","")
        a=row["annotation"];goal=a["choices"]**a["slots"]
        keep=text.isascii() and text.isdigit() and int(text)==goal
        row={**row,"qualified":keep,"neutral_check":{"teacher_id":neutral["id"],"final_answer":text,"expected_power":goal}}
        if restore and keep:
            # A repaired scope decision has not yet qualified changed operands. Start pinned.
            row["fixed"]={"choices":True,"slots":True}
        out.append(row)
    return {"source":event["source"],"examples":out,
            "calls":[{k:r.get(k) for k in ("id","teacher_identity","prompt_rows","decode_rows","elapsed_ms")} for r in cache]}


def formula_matches(expression,c,s):
    """Recognize the teacher's algebraic structure. Never execute model-produced source."""
    import ast
    if not isinstance(expression,str) or len(expression)>128:return False
    try: root=ast.parse(expression.strip().replace("^","**").replace("×","*"),mode="eval").body
    except (ValueError,SyntaxError):return False
    def literal(node):
        return node.value if type(node) is ast.Constant and type(node.value) is int else None
    if type(root) is ast.BinOp and type(root.op) is ast.Pow:
        return literal(root.left)==c and literal(root.right)==s
    factors=[]
    def product(node):
        if type(node) is ast.BinOp and type(node.op) is ast.Mult:
            return product(node.left) and product(node.right)
        if literal(node)!=c:return False
        factors.append(c);return True
    return type(root) is ast.BinOp and product(root) and len(factors)==s


def confirm_neutral(store,item,report):
    cache=[];rows=[]
    for row in report["examples"]:
        check=row.get("neutral_check",{});text=check.get("final_answer","")
        if row["qualified"] or not (text=="UNDETERMINED" or (text.isascii() and text.isdigit())):
            rows.append(row);continue
        from moc_choice_role_forms import number_spans
        nset={s["value"] for s in number_spans(row["prompt"])}
        if nset-{1,row["annotation"]["choices"],row["annotation"]["slots"]}:
            rows.append(row);continue
        free=[r for r in ROLES_FOR_REVIEW if not row.get("fixed",{}).get(r,True) and row.get("spans",{}).get(r)]
        if not free: rows.append(row);continue
        a=row["annotation"];role=free[0];pos=row["spans"][role]
        source=row["prompt"];n=next(x for x in (5,3,2,4) if x not in (a["choices"],a["slots"]))
        changed=source[:pos["start"]]+str(n)+source[pos["end"]:]
        triples=[(source,a["choices"],a["slots"]),(changed,n if role=="choices" else a["choices"],n if role=="slots" else a["slots"])]
        checks=[]
        for question,c,s in triples:
            reply=_read_or_ask(item,_messages("Solve this question by writing one arithmetic expression for its final answer. "
                    "Use only literal integers, parentheses and arithmetic operations. Write a power with **. "
                    "Keep the expression unevaluated. Express a probability as a ratio, sums over alternatives as sums, "
                    "and a single numeral only if no calculation is needed. Give no prose.",
                    question),_json_schema({"expression":_TEXT}),cache)
            expr=reply["structured"]["expression"]
            checks.append({"teacher_id":reply["id"],"formula":expr,"matches":formula_matches(expr,c,s),"choices":c,"slots":s})
            if not checks[-1]["matches"]:break
        rows.append({**row,"qualified":len(checks)==2 and all(r["matches"] for r in checks),
                     "independent_algebra":checks})
    return {"source":report["source"],"examples":rows,"calls":[
        {k:r.get(k) for k in ("id","teacher_identity","prompt_rows","decode_rows","elapsed_ms")} for r in cache]}


def equivalent_source(store,item,report):
    """Recover an unresolved original from a qualified teacher-authored variant and fresh algebra."""
    from moc_choice_role_forms import number_spans
    cache=[];rows=[dict(r) for r in report["examples"]]
    original=next((r for r in rows if r["prompt"]==report["source"]),None)
    if original and not original["qualified"] and all(original["annotation"][g] for g in GUARDS):
        a=original["annotation"]
        for other in rows:
            if not other["qualified"] or other["prompt"]==original["prompt"]:continue
            b=other["annotation"]
            if (a["choices"],a["slots"])!=(b["choices"],b["slots"]):continue
            system=("Are the two supplied student questions equivalent for all assignments? The same options must be "
                    "permitted at every position, with identical length, occupancy, order, reuse and requested quantity. "
                    "If either permits any extra arrangement or has any extra condition, answer false.")
            eq=_read_or_ask(item,_messages(system,json.dumps([original["prompt"],other["prompt"]])),
                            _json_schema({"same_problem":_BOOL}),cache)
            if not eq["structured"]["same_problem"]:continue
            checks=[];source=original["prompt"];draws=[(source,a["choices"],a["slots"])]
            for role in ROLES_FOR_REVIEW:
                n=next(q for q in (3,4,5,2) if q not in (a["choices"],a["slots"]))
                span=original.get("spans",{}).get(role)
                if not span:continue
                draws.append((source[:span["start"]]+str(n)+source[span["end"]:],n if role=="choices" else a["choices"],
                              n if role=="slots" else a["slots"]))
            for question,c,s in draws:
                ans=_read_or_ask(item,_messages("Read this original math problem and give the unevaluated arithmetic "
                    "expression for exactly its requested result using only integer constants and +, -, *, / or **. "
                    "If it is undetermined, write UNDETERMINED.",question),_json_schema({"expression":_TEXT}),cache)
                expr=ans["structured"]["expression"];checks.append({"teacher_id":ans["id"],"formula":expr,
                    "matches":formula_matches(expr,c,s),"choices":c,"slots":s})
                if not checks[-1]["matches"]:break
            if len(checks)>=2 and all(x["matches"] for x in checks):
                original.update(qualified=True,equivalent_source={"teacher_id":eq["id"],"other_qualification":other["label_id"],
                                                                "algebra":checks})
                # Scope equivalence alone does not release pinned secondary counts.
            break
    return {"source":report["source"],"examples":rows,"calls":[
        {k:r.get(k) for k in ("id","teacher_identity","prompt_rows","decode_rows","elapsed_ms")} for r in cache]}
