"""Join a sequence layout, a universal assignment, a reuse condition and a total-count request."""
from functools import lru_cache
import json,re,zlib
from pathlib import Path
from moc_count_meaning import stem,concrete_words
from moc_choice_role_forms import number_spans
from moc_count_scope import lemma
from moc_repeated_choices import Dimensions

VERSION="count-observed-sequence.v1"

@lru_cache(maxsize=1)
def parents():
    return json.loads(zlib.decompress((Path(__file__).parent/"data/count-transparent-noun-parents.zlib").read_bytes()))

@lru_cache(maxsize=1)
def colors():
    from importlib.util import module_from_spec,spec_from_file_location
    from moc_scene_bridge import MODULE
    spec=spec_from_file_location("anpm_shared_scene_values",MODULE/"scene_binding.py")
    scene=module_from_spec(spec);spec.loader.exec_module(scene)
    return scene.COLORS

def value(text):
    ns=number_spans(text)
    return ns[0]["value"] if len(ns)==1 and ns[0]["start"]==0 and ns[0]["end"]==len(text) else None

def emitter(text,model):
    root=stem(text)
    if root in model["emit"]:return root
    if text.endswith("n") and text[:-1] in model["emit"]:return text[:-1]
    return None

def read(model,prompt):
    if not isinstance(prompt,str) or len(prompt)>515 or not prompt.endswith('?'):return None
    body=[s.strip().rstrip('?').lower() for s in re.split(r'[.;]',prompt) if s.strip()]
    if len(body)!=4:return None
    first,clause,rule,query=body
    goal=re.fullmatch(r'how many (\w+) (?:can be (\w+)|are there)',query)
    if not goal:return None
    output=stem(goal[1])
    if output not in model["sequence"] or (goal[2] and not emitter(goal[2],model)):return None
    layout=re.search(r'\b(\w+) of ([a-z0-9]+) ([a-z]+)\b',first)
    if not layout or stem(layout[1])!=output:return None
    s=value(layout[2]);slot=lemma(layout[3])
    if not s or not 1<=s<=16:return None
    left,right=first[:layout.start()].strip(),first[layout.end():].strip()
    actor=re.fullmatch(r'(?:a|an|the) ([a-z]+) ([a-z]+) (?:a|an|the)',left)
    command=re.fullmatch(r'(?:for (?:a|an) ([a-z]+), )?([a-z]+) (?:a|an|the)',left)
    if actor:
        if stem(actor[1]) not in concrete_words()["concrete"] or not emitter(actor[2],model):return None
    elif command:
        if command[2] not in model["verb"] or command[1] and command[1] not in model["background"]:return None
    else:return None
    proof={"order":model["sequence"][output],"typed_position":slot}
    if right:
        count=re.fullmatch(r'on (?:a|an|the) ([a-z]+) with ([a-z0-9]+) ([a-z]+)',right)
        if not count or stem(count[1]) not in concrete_words()['concrete']:return None
        c=value(count[2]);option=lemma(count[3])
        if not c or not 2<=c<=32:return None
        assignment=re.fullmatch(r'any ([a-z]+) can be ([a-z]+) (?:on|at|in) (?:each|every) ([a-z]+)',clause)
        if not assignment or lemma(assignment[1])!=option or assignment[2] not in model["use"]:return None
        destination=lemma(assignment[3])
        if slot!=destination and destination not in parents().get(slot,()):return None
        claim=re.fullmatch(r'([a-z]+) (?:is|are) ([a-z]+)',rule)
        if not claim or claim[1] not in model["event"] or claim[2] not in model["permit"]:return None
        proof.update(assignment=model["use"][assignment[2]],reuse=model["permit"][claim[2]],
                     event=model["event"][claim[1]],typed_value=option,recipient=destination)
    else:
        assignment=re.fullmatch(r'(?:each|every) ([a-z]+) (?:is|was) ([a-z]+) to (.+)',clause)
        if not assignment or lemma(assignment[1])!=slot or assignment[2] not in model["set"]:return None
        names=[w.strip() for w in re.split(r'\s*,\s*|\s+or\s+',assignment[3])]
        if ' or ' not in assignment[3] or not 2<=len(names)<=32:return None
        palette=colors()
        if not all(w.isalpha() and w in palette for w in names):return None
        ids=[palette[w] for w in names]
        if len(set(ids))!=len(ids):return None
        c=len(ids)
        claim=re.fullmatch(r'(?:a |an |the )?(?:given |single )?([a-z]+) (?:can|may) ([a-z]+) (.+)',rule)
        if not claim or claim[1] not in ('color','colour') or stem(claim[2]) not in model["appear"] or claim[3] not in model["frequency"]:return None
        proof.update(assignment=model["set"][assignment[2]],reuse=model["frequency"][claim[3]],
                     color_values=ids,typed_value=claim[1],color_source="anpm.scene-color-binding.v1")
    return Dimensions(c,s),dict(kind="teacher_certified_sequence_assignment",scope="four complete sequence statements",clauses=proof)


def key():
    return {"domain":"basic_math","operation":"count_typed_sequence_assignments","policy":VERSION}

def lookup(store,prompt):
    if not isinstance(prompt,str) or len(prompt)>515 or not prompt.endswith("?") or len(re.findall(r'[.;]',prompt))!=3:return None
    p=(store.lookup_execution(key()) or {}).get("program",())
    if len(p)!=2 or p[0]!=VERSION:return None
    from moc_count_finite_relations import stored
    result=read(stored(p[1]),prompt)
    if result:
        from moc_context_links import contract_id
        from moc_repeated_choices import CONTRACT
        result[1].update(rule_id=contract_id(key()),target_contract_id=contract_id(CONTRACT))
    return result
