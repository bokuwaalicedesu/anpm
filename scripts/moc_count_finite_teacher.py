"""Run elementary relation interventions on the configured teacher and qualify a numerical subgraph."""
from hashlib import sha256
from pathlib import Path
import json

def grade_interventions(spec,folder):
    from moc_count_guard_language import call
    answers={}
    for digest,(system,prompt,schema) in spec["requests"].items():
        answers[digest]=call(folder,digest,system,prompt,schema)
    certified={}
    for role,terms in spec["alternatives"].items():
        certified[role]={}
        for word,choices in terms.items():
            for tests in choices:
                if all(answers[k][1][field]==value for k,field,value in tests):
                    certified[role][word]=list(dict.fromkeys(answers[k][0] for k,_,_ in tests))
                    break
    return certified


def teach(store,rows,calibration):
    from moc_count_finite_relations import build,admit,key
    from moc_count_meaning_words import acquire,VERSION as LEX_VERSION
    from moc_count_meaning import stem
    from moc_connected_teacher import teacher_configuration
    from moc_repeated_choices import CONTRACT,graph
    present=store.lookup_execution(key())
    if present:return {"decision":"verified","reason":"A previously qualified finite-assignment reader is present."}
    g=store.lookup_execution(CONTRACT) or {}
    if not g.get("numeric_qualified") or g.get("graph")!=graph():
        return {"decision":"withheld","reason":"No verified execution target."}
    lexrows=[r for r in rows if r.get("qualified")]
    if len(lexrows)<4 or not any(not (r.get("spans",{}).get("choices")) for r in lexrows):
        return {"decision":"withheld","reason":"Requires independent ordered counting and enumeration experience."}
    spec=json.loads((Path(__file__).parent/'data/count-finite-semantics-v1.json').read_bytes())
    identity=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
    folder=store.path/'count-scope-evidence/count-finite-language.v1'/identity
    folder.mkdir(exist_ok=True,parents=True)
    certified=grade_interventions(spec,folder)
    directory=store.path/'count-scope-evidence'/LEX_VERSION/identity
    prior=directory/'verified.json'
    lex=json.loads(prior.read_bytes()) if prior.is_file() else acquire(directory)
    select={stem(w):identifier for w,identifier in lex.get("selection",())}
    model=build(rows,{"cause":certified["produced"]},
                {"different":certified["effect"],"permit":certified["permit"],"repeat":certified["repeat"]},select)
    result=admit(store,model,rows,calibration)
    return {**result,"probes":len(spec["requests"]),"certified_words":{k:sorted(v) for k,v in certified.items()}}
