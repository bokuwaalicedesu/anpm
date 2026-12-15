"""Learn a complete sequence interpretation from role annotations and signed teacher interventions."""
from base64 import b85encode
from hashlib import sha256
from pathlib import Path
import json
import re
import zlib

from moc_choice_role_forms import number_spans
from moc_count_finite_relations import key as finite_key, stored
from moc_count_finite_teacher import grade_interventions
from moc_count_meaning import concrete_words,stem
from moc_count_sequence import VERSION,key,read


def teach(store,rows,calibration):
    from moc_count_meaning_words import acquire,VERSION as LEX_VERSION
    from moc_connected_teacher import teacher_configuration
    from moc_repeated_choices import CONTRACT,graph

    if store.lookup_execution(key()):
        return {"decision":"verified","reason":"Verified sequence reader already present."}
    target=store.lookup_execution(CONTRACT) or {}
    finite=(store.lookup_execution(finite_key()) or {}).get("program",[])
    if not target.get("numeric_qualified") or target.get("graph")!=graph() or len(finite)!=2:
        return {"decision":"withheld","reason":"The arithmetic graph and elementary finite semantics are prerequisites."}
    seq,appear={},{}
    for row in rows:
        if not row.get("qualified"):continue
        a=row["annotation"];order=a.get("ordered_evidence","")
        for span in number_spans(order):
            head=re.search(r"(\w+)\s+of\s*$",order[:span["start"]])
            if head and span["value"]==a.get("slots"):
                seq.setdefault(stem(head[1]),row["label_id"])
        for verb in re.findall(r"\bcan (\w+) again\b",a.get("independent_reuse_evidence",""),re.I):
            appear.setdefault(stem(verb),row["label_id"])
    if not seq or not appear:return {"decision":"withheld","reason":"No signed sequence or occurrence example."}
    identity=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
    directory=store.path/'count-scope-evidence'
    lex_folder=directory/LEX_VERSION/identity
    lex_path=lex_folder/'verified.json'
    lex=json.loads(lex_path.read_bytes()) if lex_path.exists() else acquire(lex_folder)
    use={m[1]:label for phrase,label in lex["repeat"] if (m:=re.fullmatch(r"(?:can|may) be (\w+) again",phrase))}
    folder=directory/'count-sequence-language.v1'/identity
    folder.mkdir(exist_ok=True,parents=True)
    spec=json.loads((Path(__file__).parent/'data/count-sequence-semantics-v1.json').read_bytes())
    operators=grade_interventions(spec,folder)
    formation=stored(finite[1])["question"]
    model=dict(sequence=seq,appear=appear,use=use,emit={w:v for w,v in formation.items() if w in concrete_words()["action"]},**operators)
    if not all(model.values()):return {"decision":"withheld","reason":"A required semantic relation has no native proof."}
    for ex in [*rows,*calibration]:
        route=read(model,ex["prompt"])
        if route:
            a=ex.get("annotation",{})
            if not ex.get("qualified") or (route[0].choices,route[0].slots)!=(a.get("choices"),a.get("slots")):
                return {"decision":"withheld","reason":"An existing source or calibration case regressed."}
    packed=zlib.compress(json.dumps(model,sort_keys=True,separators=(",",":")).encode(),9)
    ids=sorted({item for group in operators.values() for evidence in group.values() for item in evidence})
    store.admit(key(),[VERSION,b85encode(packed).decode()],dict(teacher_request_id=ids[0],native_checks=ids,
       proof="Full sequence, universal assignment and permission checked with distinct numeric and violating examples."))
    return {"decision":"admitted","native_probes":len(spec["requests"]),"packed_bytes":len(packed)}
