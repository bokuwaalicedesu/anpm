"""Distil short counting narratives and predicate substitutions in the existing background worker."""
from hashlib import sha256
from math import perm
from pathlib import Path
import json
import re

from moc_choice_role_forms import number_spans
from moc_count_guard_language import call,obj
from moc_count_narratives import key,admit
from moc_ram_guard import require_headroom
from moc_router_cycle import _save

VERSION="count-narrative-learner.v1"
SETTINGS=(
    ("a toy that records the child's button taps",4,3),
    ("making a PIN for a locker using a limited keypad",5,2),
    ("a light that can flash several different colors",3,4),
    ("a box that needs a short password to open",6,3),
    ("a little musical instrument playing notes in sequence",4,2),
    ("a printer writing symbols on a ticket",3,2),
    ("a raffle machine that returns each drawn label",5,3),
    ("a board game with a panel of keys",6,2),
)
AUTHOR=("You write English elementary math word problems. Return just one short stand-alone story problem ending in a question mark. "
        "Use ordinary language. Do not include its solution, labels, formatting, hints or commentary. Use digit numerals for the two given quantities.")
SOLVE="Solve for the total number of possible complete records. Return -1 if no unique answer follows."
OPPOSITE="Solve this problem literally. Give the integer count or -1 if the result cannot be determined."
PROBES={
    "independent_reuse": [
        ("Suppose there are enough places. Under just the quoted rule, can the *same value* be chosen again after it has appeared already? If the sentence does not establish this permission answer false.","permitted",True),
        ('Does the quoted rule establish a finite-use upper bound (for example "at most once" or "at most twice"), require different alternatives or exclude immediate repetitions? Answer true whenever such a limitation is present.',"restricted",False)],
    "ordered":[
        ("In the stated counting convention, must exchanging the first and last unequal entries change the identity of a result? Answer false if unstated.","distinguishes",True),
        ("According to the quoted sentence would the two arrangements A-B-A and A-A-B *always count as a single outcome merely because they contain the same values*? Answer true if so.","same",False)]}


def reverse_permission(question):
    candidates=list(re.finditer(r"\b(?:the |a )?same [\w-]+ (can|may)\b|\b[\w-]+ (can|may) (?:(?:be )?\w+ )?(?:again|repeat|recur|reappear)\b",question,re.I))
    if len(candidates)!=1:return None
    hit=candidates[0];start,end=hit.span(1) if hit[1] else hit.span(2)
    opposite="cannot" if question[start:end].lower()=="can" else "may not"
    return question[:start]+opposite+question[end:]


def signed_story(folder,setting,c,s,teacher):
    from moc_connected_teacher import request_teacher
    folder.mkdir(parents=True,exist_ok=True)
    brief=(f"Write an original question about {setting}. There are {c} possible values. The record has length {s}. "
           "The same choice can recur freely, and order counts. Ask how many distinct complete records are possible. Express the conditions through the story.")
    f=folder/"write.json"
    if f.is_file():
        row=json.loads(f.read_bytes())
        if (row["instruction"],row["prompt"])!=(AUTHOR,brief):
            raise ValueError("Cached arithmetic story belongs to another lesson.")
        v=row["native"]
    else:
        require_headroom()
        v=request_teacher([{"role":"system","content":AUTHOR},{"role":"user","content":brief}],max_tokens=1024)
        _save(f,dict(instruction=AUTHOR,prompt=brief,native=v))
    if any(val is not None and v.get("teacher_identity",{}).get(k)!=val for k,val in teacher.items()):
        raise ValueError("Story author belongs to a different teacher.")
    text=v["answer"].strip()
    anti=reverse_permission(text)
    if v.get("finish_reason")!="eos" or not v.get("id") or not anti:return
    ns=number_spans(text)
    changed=[]
    for tag,n in [("choices",c),("slots",s)]:
        spans=[a for a in ns if a["value"]==n]
        if len(spans)!=1:return
        p=spans[0];val=next(i for i in range(2,8) if i not in (c,s))
        changed.append((tag,SOLVE,text[:p['start']]+str(val)+text[p['end']:],val**s if tag=="choices" else c**val))
    checks=[]
    for name,instruction,q,truth in [("solve",SOLVE,text,c**s),*changed,("minimal-opposite",OPPOSITE,anti,perm(c,s))]:
        uid,out=call(folder,name,instruction,q,obj({"count":{"type":"integer"}}))
        checks.append(dict(prompt=q,id=uid,expected=truth,actual=out['count']))
    return dict(free=text,restricted=anti,choices=c,slots=s,checks=checks,qualified=all(x["actual"]==x["expected"] for x in checks))


def review_atoms(folder,rows,stories):
    proposals={k:{} for k in PROBES}
    for row in rows:
        if not row.get("qualified"):continue
        for kind in proposals:
            phrase=row["annotation"].get(kind+"_evidence","").strip().rstrip(".?!,")
            if 3<=len(phrase.split())<=12 and phrase.casefold() in row["prompt"].casefold():
                proposals[kind][phrase]=row["label_id"]
    for rec in stories:
        if not rec["qualified"]:continue
        for frag in re.split(r"\s*(?:[.,?!]|\band\b|\bbut\b)\s*",rec["free"],flags=re.I):
            if re.search(r"\bsame .+ \b(?:can|may)\b",frag,re.I):
                proposals["independent_reuse"][frag]=rec['checks'][0]['id']
            if re.search(r"\border\b",frag,re.I):
                proposals["ordered"][frag]=rec['checks'][0]['id']
    folder.mkdir(parents=True,exist_ok=True)
    output={}
    for kind,terms in proposals.items():
        for phrase,source in sorted(terms.items()):
            if not phrase or len(phrase)>140:continue
            digest=sha256((kind+phrase).encode()).hexdigest()[:20];checks=[]
            for i,(instruction,field,truth) in enumerate(PROBES[kind]):
                uid,row=call(folder,f"{digest}-{i}",'Decide from the statement itself.',instruction+'\nStatement: '+phrase,obj({field:{'type':'boolean'}}))
                checks.append(dict(teacher=uid,expected=truth,got=row[field]))
            output.setdefault(kind,[]).append(dict(phrase=phrase,source=source,checks=checks,admitted=all(v['expected']==v['got'] for v in checks)))
    return output


def teach(store,rows,calibration):
    from moc_connected_teacher import teacher_configuration
    from moc_count_sequence import key as sequence_key
    if store.lookup_execution(key()):return {"decision":"verified","reason":"Previously admitted narrative reader."}
    if not store.lookup_execution(sequence_key()) or len([r for r in rows if r.get("qualified")])<4:
        return {"decision":"withheld","reason":"Insufficient prior verified counting and sequence evidence."}
    teacher=teacher_configuration();identity=sha256(json.dumps(teacher,sort_keys=True).encode()).hexdigest()
    folder=store.path/'count-scope-evidence'/VERSION/identity
    stories=[]
    for j,(topic,c,s) in enumerate(SETTINGS):
        r=signed_story(folder/'authored'/str(j),topic,c,s,teacher)
        if r:stories.append(r)
    atoms=review_atoms(folder/'atoms',rows,stories)
    controls=[r['prompt'] for r in [*rows,*calibration] if not r.get('qualified')]
    return admit(store,stories,controls,rows=rows,atoms=atoms)
