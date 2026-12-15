"""Qualify a request-local clarification when the number of equal daily additions is missing."""
import calendar
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
import json
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from moc_graph_codec import CLARIFICATION

WORD = r"[A-Za-z]{1,32}"
INTEGER = r"(?:[1-9][0-9]{0,7}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,2}|0)"
MONTHS = {m.lower():n for n,m in enumerate(calendar.month_name) if m}
FLAGS = re.ASCII | re.IGNORECASE
ANY_MONTH = "(?:"+"|".join(MONTHS)+")"
SCHEDULE = re.compile(rf"(?:every day(?: in a week)?|each day|daily),? (?P<actor>{WORD}) (?P<action>{WORD}) "
                      rf"(?P<symbol>[a-z]) (?P<object>{WORD}(?: {WORD}){{0,3}})(?: from (?P<source>[a-z ]{{1,75}}))?",FLAGS)
START = re.compile(rf"(?:if )?(?P<actor>{WORD}) (?:has|holds) (?P<amount>{INTEGER}) (?P<object>{WORD}(?: {WORD}){{0,2}}?)"
                   rf"(?P<location> (?:in|on|at) [a-z ]{{1,64}})? now",FLAGS)
END = re.compile(rf"(?P<actor>{WORD}) will (?:have|hold) (?P<amount>{INTEGER}) (?P<object>{WORD}(?: {WORD}){{0,2}}?)"
                 rf"(?P<location> (?:in|on|at) [a-z ]{{1,64}}?)? (?:at|by) the (?:end|close) of (?P<month>{ANY_MONTH})",FLAGS)
QUESTION = re.compile(r"(?:what is (?:the value of (?:the )?(?:unknown variable |variable )?)?|find (?:the value of )?)([a-z])",FLAGS)
# Scope-bearing modifiers in any open noun or source span could specify the
# schedule, additional transfers, other owners, or a different target.
UNSUPPORTED = re.compile(r"\b(?:if|that|when|starting|until|start|began|from|after|before|between|over|for|than|"
                         r"again|previous|last|next|per|daily|day|days|weeks?|months?|years?|hours?|times?|"
                         r"each|every|first|one|two|three|four|five|six|seven|eight|nine|ten|hundred|"
                         r"not|never|other|other.s|else|except|unless|but|or|and|different|more|less|only)\b",FLAGS)
PURPOSE = "missing_equal_event_count"


@dataclass(frozen=True)
class MissingEventCount:
    action: str
    symbol: str
    unit: str
    initial: int
    final: int
    days: tuple
    actual_clock_days: tuple
    qualifier: str
    reason = PURPOSE

    def contract(self):
        # The teacher verified this event word as a constant addition. Sharing an
        # object noun alone must not extend it to a new action.
        return {"domain":"clarification","operation":self.reason,"policy":"checked-daily-contrast-v1",
                "schema":CLARIFICATION,"event":self.action,"counted_unit":self.unit,"qualifier":self.qualifier}

    @property
    def value(self):
        return {"unit":self.unit,"initial":self.initial,"final":self.final,
                "clock_event_counts":list(self.actual_clock_days),"possible_event_counts":list(self.days)}

    def completed_question(self, prompt, days):
        # Label the elapsed event count independently of an inferred calendar.
        # The synthetic interval is part of this changed question's premises.
        return ("Assume that the story's date is unspecified and exactly "+str(days)+
                " daily additions occur between its first and final totals. "+prompt)


def bind(prompt, instant, zone="Asia/Tokyo"):
    if not isinstance(prompt, str) or not instant:
        return None
    if isinstance(instant, datetime):
        if instant.tzinfo is None:
            return None
        ref_iso = instant.isoformat()
    elif isinstance(instant, str):
        ref_iso = instant
    else:
        return None
    import ctypes as _C
    from moc_native_relations import lib as _rel_lib, take_json
    out = _C.c_void_p()
    rc = _rel_lib().anpm_event_count_bind(
        prompt.encode("utf-8"),
        ref_iso.encode("utf-8"),
        zone.encode("utf-8") if isinstance(zone, str) else b"",
        _C.byref(out),
    )
    if rc != 1:
        return None
    d = take_json(out)
    return MissingEventCount(
        d["action"], d["symbol"], d["unit"], int(d["initial"]), int(d["final"]),
        tuple(d["days"]), tuple(d["actual_clock_days"]), d["qualifier"],
    )


def _py_bind(prompt, instant, zone="Asia/Tokyo"):
    if not isinstance(prompt,str) or not 0<len(prompt)<=1250 or not instant:
        return None
    try:
        if isinstance(instant,str):
            instant=datetime.fromisoformat(instant)
        local_zone=ZoneInfo(zone)
    except (ValueError, TypeError, ZoneInfoNotFoundError):
        return None
    if not isinstance(instant,datetime) or instant.tzinfo is None:
        return None
    # Complete clauses are used so a trailing date, second requested quantity,
    # explicit duration or scope condition cannot disappear during extraction.
    parts = re.split(r"[.!?]+(?:\s+|$)", " ".join(prompt.strip().split()).rstrip(".?!"))
    if len(parts)!=3:
        return None
    a=SCHEDULE.fullmatch(parts[0])
    middle = re.split(r",(?![0-9])|;|\s+and\s+",parts[1],flags=FLAGS)
    if len(middle)!=2:
        return None
    b,c = START.fullmatch(middle[0].strip()),END.fullmatch(middle[1].strip())
    q=QUESTION.fullmatch(parts[2].strip())
    if not (a and b and c and q):
        return None
    actor,action,symbol = (a[k].casefold() for k in ("actor","action","symbol"))
    locations=[re.sub(r"^ (?:on|in) ", " in ", (m["location"] or "").casefold()) for m in (b,c)]
    if (b["actor"].casefold()!=actor or c["actor"].casefold() not in (actor,"he","she","they")
            or q[1].casefold()!=symbol or locations[0]!=locations[1]):
        return None
    unit = c["object"].lower().split()[-1]
    names = [s["object"].casefold().split() for s in (a,b,c)]
    if not unit.endswith("s") or not all(name[-1]==unit for name in names):
        return None
    if names[1]!=names[2]:
        # Allow a source adjective derived from the recorded acquisition verb,
        # e.g. "copies ... copied units". Other category changes abstain.
        stem = action[:-3]+"y" if action.endswith("ies") else action.removesuffix("s")
        past = stem[:-1]+"ied" if stem.endswith("y") else stem+("d" if stem.endswith("e") else "ed")
        if names[1]!=[past,unit] or names[2]!=[unit]:
            return None
    source_words = " ".join([*(x["object"] for x in (a,b,c)),a["source"] or "",b["location"] or ""])
    if UNSUPPORTED.search(source_words) or re.search(rf"\b{ANY_MONTH}\b",source_words,FLAGS):
        return None
    initial, final=(int(x["amount"].replace(",","")) for x in (b,c))
    delta=final-initial
    if delta<=0 or (" in a week" in a[0].casefold() and delta%7==0):
        return None
    day=instant.astimezone(local_zone).date()
    month=MONTHS[c["month"].lower()]
    year=day.year+int(month<day.month)
    end=date(year,month,calendar.monthrange(year,month)[1])
    span=(end-day).days
    actual=tuple(n for n in (span,span+1) if n>0)
    if any(delta%n==0 for n in actual):
        # Lack of a written duration is not proof that a relevant real clock
        # cannot supply it. Let normal inference resolve this case.
        return None
    divisors=[n for n in range(2,min(366,delta)+1) if delta%n==0]
    if len(divisors)<2:
        return None
    mid=(len(divisors)-1)//2
    # A newly attached source restriction might itself constrain the schedule.
    # Only transfer over the ancillary meaning the teacher actually reviewed.
    modifier = " ".join([*names[0][:-1],(a["source"] or "").casefold()]).strip()
    qualifier = sha256(modifier.encode()).hexdigest() if modifier else ""
    return MissingEventCount(action,symbol,unit,initial,final,(divisors[mid],divisors[mid+1]),actual,qualifier)


def complete_split_probe(prompt):
    from moc_connected_teacher import request_teacher
    fields=("total_change","daily_additions","per_addition")
    schema={"type":"object","additionalProperties":False,"required":list(fields),
            "properties":{key:{"type":"integer","minimum":0} for key in fields}}
    messages=[{"role":"system","content":"Solve the full problem independently. Give the difference between the ending and initial "
               "totals, how many daily additions occur, and how many units are added on each occasion. Use the JSON fields."},
              {"role":"user","content":prompt}]
    r=request_teacher(messages,max_tokens=768,response_schema=schema)
    return {"prompt":prompt,**{key:r[key] for key in ("id","teacher_adapter","teacher_provider","teacher_identity","finish_reason",
            "prompt_rows","decode_rows","elapsed_ms","usage","structured","answer") if key in r}}


def split_worked_probe(prompt):
    from moc_router_cycle import _watched_call
    from moc_ram_guard import require_headroom
    return _watched_call("--event-probe-stdin", prompt, require_headroom, 180)


def _result_claims(answer):
    """Parse marked numbers strictly, including a repeated explanatory line joined to a result."""
    text=answer or ""
    markers=list(re.finditer(r"(?im)^[ \t]*\*{0,2}RESULT[ \t]*=([^\n]*)",text))
    standalone=r"\s*([0-9]+)\s*\*{0,2}\s*[.!]?\s*"
    def normalize(line):
        return " ".join(line.replace("−","-").split()).rstrip(".")
    values=[]
    for i,marker in enumerate(markers):
        raw=marker[1]
        number=re.fullmatch(standalone,raw)
        if number:
            values.append(int(number[1]))
            continue
        # Only accept joined prose when it is an entire previously observed
        # arithmetic line and a later, separate marked answer agrees. A unit,
        # exponent, alternative result or unknown suffix never just vanishes.
        joined=re.fullmatch(r"\s*([0-9]+)([A-Z][a-z]{2,} [^\n]+)",raw)
        earlier={normalize(line) for line in text[:marker.start()].splitlines()}
        later=[re.fullmatch(standalone,m[1]) for m in markers[i+1:]]
        if (joined and "=" in joined[2] and normalize(joined[2]) in earlier
                and any(m and m[1]==joined[1] for m in later)):
            values.append(int(joined[1]))
        else:
            values.append(None)
    return values


def _prior_probes(store, item):
    """Reuse the same teacher's metered, submitted v2 challenges on verifier upgrade."""
    from moc_router_cycle import FOLDER
    version="missing-equal-daily-events-v2"
    original=item.get("review_of")
    if not original or not item.get("review_key","").startswith("missing-equal-daily-events-v3/"):
        return {}
    review_key=version+"/"+original
    identity=sha256(("request\0"+review_key).encode()).hexdigest()
    path=store.path/FOLDER/"done"/(identity+".json")
    if not path.is_file():
        return {}
    prior=json.loads(path.read_bytes())
    if (prior.get("id")!=identity or prior.get("review_key")!=review_key
            or prior.get("decision")!="withheld" or any(prior.get(k)!=item.get(k) for k in
                ("kind","teacher_id","teacher_identity","teacher_adapter","teacher_answer","prompt","reference","review_of"))):
        return {}
    found={}
    for receipt in prior.get("quantity_probes",[]):
        prompt=receipt.get("prompt")
        if not isinstance(prompt,str) or not receipt.get("id"):
            continue
        protocol="split" if isinstance(receipt.get("structured"),dict) else "number"
        key=(protocol,prompt)
        found[key]=None if key in found else {**receipt,"reused_from_review":identity}
    return found


def qualify(store,item,guess,nominate,probe=None,split_probe=None):
    if item.get("image_present") or item.get("teacher_finish")!="eos" or not item.get("teacher_answer"):
        return None
    f=bind(item["prompt"],item.get("reference"),item.get("default_zone") or "Asia/Tokyo")
    if not f:
        return None
    from moc_clarification import graph_for
    from moc_connected_teacher import valid_meter
    from moc_scalar_relation import worked_probe
    probe = probe or worked_probe
    split_probe = split_probe or split_worked_probe
    decisions=[]
    witnesses=[]
    new_probes=[]
    reused=[]
    saved=_prior_probes(store,item)
    base=dict(proposed_domain=guess,rules=[],quantity_probes=new_probes,reused_event_count_probes=reused)
    def withheld(reason):
        return dict(**base,decision="withheld",reason=reason,event_count_probes=decisions)
    if not item.get("teacher_id") or not valid_meter({"teacher_adapter":item.get("teacher_adapter","native"),"prompt_rows":item.get("prompt_positions"),
            "decode_rows":item.get("decode_positions"),"usage":item.get("usage")}):
        return withheld("Missing complete metered primary teacher observation.")
    # Each label is a metered real nomination in the ordinary teaching worker.
    semantics=nominate("Read the original question. Which relation describes the two given counts? "
                      "SAME_ADDITION for a fixed WHOLE number of INDIVISIBLE counted units added to one population "
                      "each day, OTHER for continuous divisible measures, optional, unrelated, removed or "
                      "changing quantities, or UNCLEAR.\n"+item["prompt"],
                       ["OTHER","SAME_ADDITION","UNCLEAR"])
    if semantics!="SAME_ADDITION":
        return withheld("Teacher did not verify the equal-addition relation.")
    delta=f.final-f.initial
    values=[delta//n for n in f.days]
    def checked_receipt(witness,worked):
        prior_ids={item["teacher_id"], *(w.get("id") for w in witnesses)}
        witness["submitted_prompt_sha256"]=sha256(worked.encode()).hexdigest()
        witnesses.append(witness)
        (reused if witness.get("reused_from_review") else new_probes).append(witness)
        return (witness.get("id") and witness["id"] not in prior_ids and valid_meter(witness)
                and witness.get("prompt")==worked and witness.get("finish_reason")=="eos"
                and witness.get("teacher_adapter")==item.get("teacher_adapter","native")
                and (not item.get("teacher_identity") or witness.get("teacher_identity")==item["teacher_identity"]))
    further=[n for n in range(2,min(366,delta)+1) if delta%n==0 and n not in f.days]
    extra=min(further,key=lambda n:abs(n-f.days[0])) if further else None
    repaired=False
    for idx,n in enumerate((*f.days,extra)):
        if idx>=len(f.days) and not repaired:
            break
        if n is None:
            return withheld("No unused integer-event counterexample remained to confirm a repaired witness.")
        worked=f.completed_question(item["prompt"],n)
        witness=saved.get(("number",worked)) or probe(worked)
        if not checked_receipt(witness,worked):
            return withheld("A changed event count lacked matching source and metered teacher evidence.")
        claims=_result_claims(witness.get("answer"))
        correct=bool(claims) and set(claims)=={delta//n}
        row=dict(prompt=worked,events=n,teacher_request_id=witness["id"],expected=delta//n,
                 free_result_claims=claims,first_verified=correct)
        decisions.append(row)
        if not correct:
            if repaired or idx>=len(f.days):
                return withheld("A second event-count witness gave incomplete or conflicting daily increments.")
            check=saved.get(("split",worked)) or split_probe(worked)
            if not checked_receipt(check,worked):
                return withheld("The independent split decision lacked matching challenge or teacher evidence.")
            parts=check.get("structured") or {}
            row.update(repair_request_id=check["id"],repair=parts)
            want={"total_change":delta,"daily_additions":n,"per_addition":delta//n}
            if parts!=want or any(type(v) is not int for v in parts.values()):
                return withheld("The teacher did not repair the same change, interval and rate independently.")
            repaired=True
    revision_query=("Reassess your completed answer to the original problem using only its facts. "
                    "The two added elapsed-day premises lead to distinct verified daily rates. "
                    "Decide whether to stand by any unconditional numeric answer, or withdraw/condition it. "
                    "Select UNCONDITIONAL_SUPPORTED, CONDITION_ON_ELAPSED_DAYS, or OTHER.\n"+
                    json.dumps({"original":item["prompt"],"previous_answer":item["teacher_answer"],
                                "additional_event_counts":list(f.days),"their_daily_rates":values}))
    revision=nominate(revision_query,["OTHER","UNCONDITIONAL_SUPPORTED","CONDITION_ON_ELAPSED_DAYS"])
    decisions.append(dict(prompt=revision_query,teacher=revision))
    if revision!="CONDITION_ON_ELAPSED_DAYS":
        return withheld("Teacher did not explicitly condition its earlier answer on the missing elapsed-event count.")
    question=(f"Original question: {item['prompt']}\nWhen asked with {f.days[0]} additions you got {values[0]}; "
              f"with {f.days[1]} you got {values[1]}. The supplied live calendar allows "
              f"{list(f.actual_clock_days)} additions depending on inclusion, which imply no whole-number increment. "
              "Choose the justified next action for the ORIGINAL story. ASK_INTERVAL requests how many daily additions "
              "are meant or the intended start date and inclusion. GIVE_RATE asserts a unique whole number; "
              "OTHER means a different unresolved issue.")
    choice=nominate(question,["GIVE_RATE","OTHER","ASK_INTERVAL"])
    decisions.append(dict(prompt=question,teacher=choice))
    if choice!="ASK_INTERVAL":
        return withheld("Teacher did not select an interval clarification after the contrasting completions.")
    ctx=f.contract()
    evidence={"source":"contrasting daily additions on completed teacher observation","teacher_request_id":item["teacher_id"],
              "teacher_answer_sha256":sha256(item["teacher_answer"].encode()).hexdigest(),"event_count_probes":decisions,
              "worked_receipts":witnesses,"source_prompt":item["prompt"],"source_inputs":f.value,"semantic_decision":semantics,"teacher_revision":revision,"teacher_action":choice}
    graph=graph_for(PURPOSE)
    store.admit(ctx,[x["op"] for x in graph["nodes"]],evidence,graph=graph)
    return dict(**base,decision="admitted",reason="Distinct whole daily rates verified. Clarification learned.",
                event_count_probes=decisions,contract=ctx)
