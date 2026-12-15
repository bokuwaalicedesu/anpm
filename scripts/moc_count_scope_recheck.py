"""Recheck an objection that quotes text absent from the user's counting question."""
from moc_choice_role_teaching import _json_schema, _read_or_ask
from itertools import product
import re
from moc_count_scope import _list, enforce_asserted_scope
from moc_count_scope_teacher import GUARDS, ROLES_FOR_REVIEW, _TEXT, _messages, formula_matches

def option(*labels):
    return {"type":"string","enum":list(labels)}


def small_assignments(item,row,cache):
    """Test the denoted set of outcomes at a directly substituted, enumerable size."""
    a=row["annotation"]; text=row["prompt"]; edits=[]; sizes={}
    for role in ROLES_FOR_REVIEW:
        value=a[role]
        span=row.get("spans",{}).get(role)
        if span and not row.get("fixed",{}).get(role,True):
            value=2
            edits.append((span["start"],span["end"],str(value)))
        sizes[role]=value
    for start,end,small in sorted(edits,reverse=True):
        text=text[:start]+small+text[end:]
    c,s=sizes["choices"],sizes["slots"]
    if not (2<=c<=4 and 2<=s<=4 and c**s<=16) or text==row["prompt"]:
        return {"verified":False,"reason":"No independently variable small instance."}
    symbols="ABCD"[:c]
    expected={"".join(chars) for chars in product(symbols,repeat=s)}
    task=("Here is a small problem:\n"+text+"\nInstead of just the number, list the actual distinct complete outcomes "
          "as words, using the letters "+", ".join(symbols)+" as short names for the different choices. Separate "
          "distinct answers by commas. If the question is asking something different, or its rules leave more than "
          "one set of answers possible, say UNKNOWN. Include only outcomes the rules really distinguish.")
    packet=_read_or_ask(item,_messages("Read the user's small problem carefully; answer the enumeration request at the end.",
                     task),_json_schema({"outcomes":_TEXT}),cache)
    output=[w.strip().upper() for w in packet["structured"]["outcomes"].split(",")]
    evidence=dict(teacher_id=packet["id"],question=text,alphabet=symbols,count=len(expected),
                  outputs=output,verified=len(output)==len(expected) and set(output)==expected)
    named=_list(row["prompt"],a)
    if evidence["verified"] or not named:
        return evidence
    # The first reply can name the paint options instead of completed rows.
    # Specify the encoding of one outcome; no example outcome or total is given.
    choices=row["prompt"][slice(*named)]
    prompt=(text+f"\nEncode COMPLETE results. The names in '{choices}' correspond, in their order, "
            f"to the characters {symbols}. Write one encoded result per comma-separated entry. "
            "A character denotes a selected option at a place, so concatenate the characters to encode a "
            "whole result. Respect the user's rules on which results are possible and which are distinct. "
            "Write _ for any permitted empty place. Write UNKNOWN if the source does not determine one set.")
    second=_read_or_ask(item,_messages("Enumerate the requested objects in the encoding explained in the user message.",
                        prompt),_json_schema({"complete_results":_TEXT}),cache)
    listed=[w.strip().upper() for w in second["structured"]["complete_results"].split(",")]
    evidence["encoding_check"]={"id":second["id"],"outputs":listed}
    evidence["verified"]=len(listed)==len(expected) and set(listed)==expected
    if not evidence["verified"] and c==s==2:
        # When the teacher answers with the two *values*, ask membership of
        # individual position assignments using the real names from the source.
        names=[re.sub(r"^(?:a|an)\s+","",word.strip(),flags=re.I)
               for word in re.split(r"\s+or\s+",choices,flags=re.I)]
        if len(names)==2:
            left,right=names
            assignments=[(left,right),(None,right),(right,right),(right,left),(left,None),(left,left)]
            task=text+"\nFor each candidate below, does it describe a complete allowed result under the story? " \
                 "A dash means the position is unfilled. UNKNOWN if the text does not decide.\n"
            fields={}
            for i,tuple_ in enumerate(assignments):
                k=f"row{i}";fields[k]=option("ALLOWED","INVALID","UNKNOWN")
                task+=k+" = ["+"; ".join(v or "-" for v in tuple_)+"]\n"
            fields["reversal"]=option("DISTINCT","SAME","UNKNOWN")
            task+="Finally: are the two candidates with one of each value in opposite order counted as distinct?"
            packet=_read_or_ask(item,_messages("Check these concrete examples against this specific problem.",task),
                                _json_schema(fields),cache)
            labels=packet["structured"]
            truth={f"row{i}":"ALLOWED" if all(v is not None for v in t) else "INVALID" for i,t in enumerate(assignments)}
            truth["reversal"]="DISTINCT"
            evidence["membership"]={"teacher_id":packet["id"],"expected":truth,"observed":labels}
            evidence["verified"]=labels==truth
    return evidence


def recheck(store,item,event):
    rows=[]
    cache=[]
    for original in event["examples"]:
        row=enforce_asserted_scope(dict(original))
        if row.get("unasserted_scope"):
            rows.append(row)
            continue
        source=row["prompt"]
        objection=row.get("adversarial_review",{})
        disagreement=row.get("neutral_check",{}).get("final_answer")=="UNDETERMINED"
        if (source!=event["source"] or not all(row["annotation"][g] for g in GUARDS)
                or not (disagreement or (not row["qualified"] and objection and row.get("changes")))):
            rows.append(row)
            continue
        # An objection citing the teacher's instructions cannot be treated as a
        # sentence of the user's problem. Check the original without that text.
        a=row["annotation"]
        fields={"order":option("SEPARATE","COLLAPSED","UNRESOLVED"),
                "vacant":option("ACCEPTED","REJECTED","UNRESOLVED"),
                "reuse":option("FREE_FOR_EVERY_CHOICE","LIMITED","UNRESOLVED"),
                "other_filters":option("NONE","PRESENT","UNRESOLVED"),
                "goal":option("NUMBER_OF_ALL_COMPLETED_OUTCOMES","SOMETHING_ELSE","UNRESOLVED"),
                "same_places":option("ONE_TO_ONE","DIFFERENT_GROUPS","UNRESOLVED")}
        system=("Judge only the supplied user text, without repairing a missing rule. Distinguish unknown from prohibited. "
                "Do complete outcomes exchanged in order remain separate? Is an outcome missing one obligatory value accepted? "
                "May any allowed value be used independently at every position? Is there any extra filter, dependency, "
                "non-product option or required member? What exactly is the output? Do the things counted as the positions "
                "and the things that receive the values correspond one-to-one in this story? Counts coinciding is insufficient. "
                "Use UNRESOLVED where the source permits more than one interpretation.")
        judge=_read_or_ask(item,_messages(system,source),_json_schema(fields),cache)
        proof={"scope_id":judge["id"],"scope":judge["structured"],"draws":[]}
        passed=tuple(proof["scope"][k] for k in fields)==("SEPARATE","REJECTED","FREE_FOR_EVERY_CHOICE","NONE","NUMBER_OF_ALL_COMPLETED_OUTCOMES","ONE_TO_ONE")
        if not passed:
            # This independent construction asks for actual outcomes, without
            # suggesting their number, their order, or a formula.
            members=small_assignments(item,row,cache)
            proof["enumeration"]=members
            passed=members["verified"]
        spans=row.get("spans",{})
        draws=[(source,a["choices"],a["slots"])]
        for role in ROLES_FOR_REVIEW:
            span=spans.get(role)
            if not span or row.get("fixed",{}).get(role,True):continue
            n=next(k for k in (5,3,4,2) if k not in (a["choices"],a["slots"]))
            modified=source[:span["start"]]+str(n)+source[span["end"]:]
            c,s=(n,a["slots"]) if role=="choices" else (a["choices"],n)
            draws.append((modified,c,s))
        if passed:
            for problem,c,s in draws:
                answer=_read_or_ask(item,_messages("Solve the supplied problem and give only an arithmetic expression using literal integers and operations. Keep the expression unevaluated. If the described result is not uniquely determined, return UNKNOWN. Do not assume omitted rules.",problem),
                                    _json_schema({"expression":_TEXT}),cache)
                expr=answer["structured"]["expression"]
                okay=formula_matches(expr,c,s)
                proof["draws"].append(dict(id=answer["id"],expression=expr,correct=okay))
                if not okay:
                    passed=False
                    break
        # Contradictory older assessments require a fresh mathematical check on
        # both the source and a distinct numerical intervention.
        # Fully enumerated position assignments also verify the prompt's
        # scope. A separate source and one altered numeric algebra receipt are
        # still required. Reuse the earlier unprimed pair when available.
        prior=row.get("independent_algebra",[])
        independent=(proof.get("enumeration",{}).get("verified") and len(prior)>=2 and
                     len({(draw["choices"],draw["slots"]) for draw in prior})>=2 and
                     all(formula_matches(draw["formula"],draw["choices"],draw["slots"]) for draw in prior))
        if independent:
            proof["independent_algebra_ids"]=[draw["teacher_id"] for draw in prior]
        row["qualified"]=bool((passed and len(proof["draws"])>=2) or independent)
        row["source_recheck"]=proof
        rows.append(row)
    return {**event,"examples":rows,"recheck_calls":[r["id"] for r in cache]}


def resolve_referents(store,item,event):
    """Ground a pinned explicit count when other expressions name the result's parts."""
    from moc_count_scope_teacher import _BOOL
    fields={"assigned_things":_TEXT,"requested_fields":_TEXT,"relationship":_TEXT,
            "complete_without_another_choice":_BOOL}
    cue=("First solve the story as worded. Identify what receives each chosen symbol, what parts "
         "form a completed output, and whether the assignments fully specify those parts. Explain "
         "their relationship. If the text leaves extra parts with no assignments, mark false.")
    system="Interpret referring expressions in the user’s actual word problem. Ground the answer in the text."
    fields2={"count_depends_on_missing_identity":_BOOL,"two_possible_counts":_TEXT,
             "missing_distinction":_TEXT}
    cache=[];rows=[]
    for original in event["examples"]:
        row=dict(original)
        if row.get("qualified") and row.get("spans",{}).get("slots") and row.get("fixed",{}).get("slots"):
            packet=_read_or_ask(item,_messages(system,row["prompt"]+"\n\n"+cue),_json_schema(fields),cache)
            labels=packet["structured"]
            audit=dict(assignment_id=packet["id"],assignment=labels)
            allowed=labels["complete_without_another_choice"]
            if allowed:
                task=("Compare two alternatives at the SAME ONE position, keeping every other position fixed. "
                      "Can two separately counted input objects have the very same recorded attribute at that position, "
                      "leaving the finished result indistinguishable? Only consider object identity versus its visible or "
                      "recorded attribute. Do not vary position, order, occupancy, permitted reuse or any other rule. "
                      "If the source counts the possible recorded values themselves as the alternatives, answer false. "
                      "If unspecified colors or attributes of distinct physical objects may coincide, show concrete counts "
                      "for the all-distinct vs one-duplicate case, and identify the object's recorded attribute.")
                reply=_read_or_ask(item,_messages(task,row["prompt"]),_json_schema(fields2),cache)
                audit.update(identity_id=reply["id"],identity=reply["structured"])
                allowed=not reply["structured"]["count_depends_on_missing_identity"]
                if not allowed:
                    # A purported counterexample such as "12 vs 12" cannot
                    # distinguish the hypotheses. Check what one output records
                    # directly, without asking about swapping two positions.
                    challenge=("Look at ONE position in the final result. Identify what the source counts "
                               "when it gives the number of alternatives per position. Are these the values "
                               "themselves that are recorded per position, or a number of physical carriers "
                               "whose attributes are recorded? Quote the phrase for the counted options "
                               "and quote what the result at one position contains.")
                    fs={"counted_phrase":_TEXT,"recorded_phrase":_TEXT,
                        "count_kind":option("RECORDED_VALUES","CARRIERS","UNRESOLVED")}
                    rr=_read_or_ask(item,_messages(challenge,row["prompt"]),_json_schema(fs),cache)
                    audit["kind_check"]={"id":rr["id"],**rr["structured"]}
                    l=rr["structured"]
                    from moc_count_scope import _literal
                    vals=re.findall(r"(?<![\w^])\d+(?![\w^])",reply["structured"]["two_possible_counts"])
                    same=len(vals)==2 and vals[0]==vals[1]
                    allowed=bool(same and l["count_kind"]=="RECORDED_VALUES" and
                                 _literal(row["prompt"],l["counted_phrase"]) and
                                 _literal(row["prompt"],l["recorded_phrase"]))
            row.update(qualified=allowed,referent_audit=audit)
        rows.append(row)
    return {**event,"examples":rows,"referent_calls":[r["id"] for r in cache]}
