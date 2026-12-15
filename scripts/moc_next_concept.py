"""Score teacher-qualified threshold cues for the next comparison operation."""
import base64
from collections import Counter
from functools import lru_cache
from hashlib import blake2s, sha256
import json
from math import isfinite, sqrt
from pathlib import Path
import re

LABELS = ("GT", "LT", "GE", "LE", "X")
COMPARISON = dict(GT="above", LT="below", GE="at least", LE="at most")
DIMENSIONS = 512
SCHEMA = "anpm-comparison-cues-v1"
MIN_SCORE = 0.40
MIN_MARGIN = 0.20


def normalize(cue):
    """Remove present-tense measurement framing. Preserve every logical operator and its order."""
    tokens = cue.casefold().split()
    if tokens and tokens[0] in ("is", "reads", "measures", "registers"):
        tokens.pop(0)
    if tokens[:1] == ["currently"]:
        tokens.pop(0)
    strict = tokens[:1] == ["strictly"]
    if strict:
        tokens.pop(0)
    return " ".join(tokens), strict


def features(cue):
    tokens = cue.split()
    grams = ["p:"+cue, *("w:"+t for t in tokens),
             *("b:"+a+" "+b for a,b in zip(tokens,tokens[1:]))]
    vector = Counter()
    for gram in grams:
        digest = blake2s(gram.encode("utf-8"), digest_size=4).digest()
        index = int.from_bytes(digest[:2], "little") % DIMENSIONS
        weight = 2 if gram.startswith("p:") else 1
        vector[index] += weight if digest[2]&1 else -weight
    norm = sqrt(sum(v*v for v in vector.values()))
    return {i:v/norm for i,v in vector.items() if v}


def modifier_rules(labels):
    """Induce a two-sided comparison transformation from paired strict and qualified phrases.

    Require separate teacher witnesses for each input direction and an unambiguous
    result for each. A prefix and suffix operate on one entire relational phrase.
    """
    observed = {}
    for outer, target in labels.items():
        if target not in ("LE","GE"):
            continue
        words=outer.split()
        for inner, source in labels.items():
            if source not in ("LT","GT"):
                continue
            atom=inner.split()
            for start in range(len(words)-len(atom)+1):
                if words[start:start+len(atom)] != atom:
                    continue
                key=(" ".join(words[:start]), " ".join(words[start+len(atom):]))
                if key != ("",""):
                    observed.setdefault(key,{}).setdefault(source,set()).add(target)
    return [dict(prefix=pre,suffix=post,outputs={label:next(iter(group)) for label,group in mapping.items()})
            for (pre,post),mapping in sorted(observed.items())
            if set(mapping)=={"GT","LT"} and all(len(x)==1 for x in mapping.values())
            and set.union(*mapping.values())=={"GE","LE"}]


def guarded_components(signature, witness, rules):
    """A new combination can use one teacher-qualified modifier around one strict atom."""
    words=signature.split()
    for rule in rules:
        pre,post=rule['prefix'].split(),rule['suffix'].split()
        end=len(words)-len(post)
        if (end<=len(pre) or words[:len(pre)]!=pre or words[end:]!=post):
            continue
        inner=" ".join(words[len(pre):end])
        # Comparative adjectives take a bound numeric threshold as their complement.
        # Restrict substitution to copular comparatives; finite verbs are not interchangeable.
        if inner in witness and (inner.endswith(" than") or inner in ("above","below","over","under","beneath")):
            if pre==["no"] and not inner.endswith(" than"):
                continue
            yield inner,rule


def fit(examples):
    """Ridge least squares in the dual on qualified examples; inference uses signed int8 weights."""
    import numpy as np
    labels = {}
    for example in examples:
        if not example["qualified"]:
            continue
        cue, strict = normalize(example["cue"])
        if strict and example["label"] not in ("GT", "LT"):
            raise ValueError("Strictness disagrees with qualified label")
        if cue in labels and labels[cue] != example["label"]:
            raise ValueError("Conflicting qualified evidence for comparison")
        labels[cue] = example["label"]
    if set(labels.values()) != set(LABELS):
        raise ValueError("Examples for each comparison and for abstention are required")
    cues = sorted(labels)
    x = np.zeros((len(cues), DIMENSIONS), dtype=np.float64)
    y = np.zeros((len(cues),len(LABELS)), dtype=np.float64)
    for index, cue in enumerate(cues):
        for j, v in features(cue).items():
            x[index,j] = v
        y[index,LABELS.index(labels[cue])] = 1.
    weights = x.T @ np.linalg.solve(x @ x.T + .06*np.eye(len(cues)), y)
    scale = float(abs(weights).max()/127)
    quantized = np.rint(weights.T/scale).astype(np.int8).tobytes()
    return dict(schema=SCHEMA,labels=list(LABELS),dimensions=DIMENSIONS,scale=scale,
                weights=base64.b64encode(quantized).decode(), witnessed=cues, modifiers=modifier_rules(labels),
                qualified_examples=sum(row["qualified"] for row in examples))


def model_file(data):
    payload = json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=False)
    return json.dumps({"sha256":sha256(payload.encode()).hexdigest(),"model":data},
                      sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n"


@lru_cache(maxsize=4)
def _load(path, inode, size, mtime, ctime):
    if size>128_000:
        raise ValueError("Comparison model exceeds its supported size")
    envelope = json.loads(path.read_text())
    data = envelope['model']
    digest = sha256(json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    if (digest != envelope['sha256'] or data['schema'] != SCHEMA or data['labels'] != list(LABELS)
            or data['dimensions'] != DIMENSIONS):
        raise ValueError("Invalid comparison model identity, schema or label order")
    scale = float(data['scale'])
    witness = data['witnessed']
    if (not isfinite(scale) or scale<=0 or not isinstance(witness,list)
            or any(not isinstance(s,str) or len(s)>120 or not s for s in witness)):
        raise ValueError("Invalid comparison model scale or coverage")
    weights = memoryview(base64.b64decode(data['weights'],validate=True)).cast("b")
    if len(weights) != len(LABELS)*DIMENSIONS:
        raise ValueError("Invalid comparison weight dimensions")
    # Modifier labels are bounded to the comparison vocabulary.
    rules=data["modifiers"]
    if not isinstance(rules,list) or any(not isinstance(rule,dict)
            or not all(isinstance(rule.get(s),str) for s in ("prefix","suffix"))
            or not isinstance(rule.get("outputs"),dict) or set(rule["outputs"])!={"GT","LT"}
            or set(rule["outputs"].values())!={"GE","LE"} for rule in rules):
        raise ValueError("Invalid comparison modifier evidence")
    return weights,scale,frozenset(witness),digest,rules


@lru_cache(maxsize=1)
def frame():
    from moc_conditional_plan import COUNT, SCALE, READ, OUTPUTS
    read = (rf"(?:{READ}|"
            rf"(?:please )?(?:read|check|report|give me) (?:the )?(?:attached )?oven (?:display|reading|dial|setting|temperature)"
            rf"(?: from (?:the )?(?:attached )?(?:photo|image|display))? in (?P<other_unit>{SCALE}))")
    subject = r"(?P<reference>it|the (?:oven )?(?:temperature|reading|setting)|that (?:temperature|reading))"
    action = r"(?:i need|we need|use|select|choose|count|allow|plan for|pick)"
    conditional = (rf"if {subject} (?P<cue>[a-z]+(?: [a-z]+){{0,8}}) "
                   rf"(?P<threshold>[+-]?[0-9]{{1,5}}(?:\.[0-9]{{1,4}})?)\s*(?P<threshold_unit>{SCALE})"
                   rf"\s*,\s*(?:then )?{action} (?P<yes>{COUNT}) bags? of oats"
                   rf"\s*[,.;]\s*(?:otherwise|else)\s*,?\s*{action} (?P<no>{COUNT})(?: bags?(?: of oats)?)?")
    price = (r"(?:usd\s*|\$\s*)(?P<price>[0-9]{1,7}(?:\.[0-9]{1,2})?)")
    return re.compile(
        rf"(?:i am baking granola\. )?{read}[?.!]\s*{conditional}[.!]\s*"
        rf"(?:(?:at|the price is|janie's mill quotes)\s+{price} (?:per|a) bag|"
        rf"each bag (?:costs|is) (?:usd\s*|\$\s*)(?P<each_price>[0-9]{{1,7}}(?:\.[0-9]{{1,2}})?))"
        rf"[.,]\s*(?:give me|report|what (?:is|are)|tell me|return) {OUTPUTS}[.?!]?",re.I|re.ASCII)


def comparison_frame(prompt):
    """Bind one grounded oven reading and the entire remainder of the read-only conditional."""
    from moc_conditional_plan import count,unit
    text=" ".join(prompt.split()).replace("’","'")
    if not 0<len(text)<=4096:
        return None, None, "The complete request did not bind to the guarded conditional frame"
    matched=frame().fullmatch(text)
    if not matched:
        return None, None, "The complete request did not bind to the guarded conditional frame"
    b=matched.groupdict()
    b['unit']=unit(b['unit'] or b['other_unit'])
    b['threshold_unit']=unit(b['threshold_unit'])
    b['price']=b['price'] or b['each_price']
    del b['each_price'], b['other_unit']
    b['yes'],b['no']=count(b['yes']),count(b['no'])
    cue=b.pop('cue').casefold()
    if b['unit'] != b['threshold_unit'] or not (b['yes'] and b['no']):
        return None, cue, "Temperature units or branch quantities failed their binding guard"
    return b, cue, None


def nominate(prompt, path):
    """A prediction can fill only the comparison slot of a fully consumed typed request (C++20 libanpm_engine.so)."""
    if isinstance(prompt, str):
        import ctypes as _C
        from moc_native_engine import lib as _eng_lib, take_json, to_json_bytes
        out = _C.c_void_p()
        rc = _eng_lib().anpm_next_concept_rank(
            to_json_bytes({"action": "nominate", "prompt": prompt, "model_path": str(path)}), _C.byref(out))
        if rc in (0, 1) and out.value:
            return take_json(out)
    return _py_nominate(prompt, path)


def _py_nominate(prompt, path):
    result=dict(decision="abstained",reason="The complete request did not bind to the guarded conditional frame",
                label=None,comparison=None,scores={},margin=None,cue=None,model_sha256=None)
    b, cue, error = comparison_frame(prompt)
    result["cue"] = cue
    if error:
        result["reason"] = error
        return result
    try:
        path=Path(path).resolve()
        stat=path.stat()
        weights,scale,witness,identity,rules=_load(path,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        result['reason']=f"Unavailable comparison model: {exc}"
        return result
    result['model_sha256']=identity
    signature,strict=normalize(cue)
    def classify(atom):
        f=features(atom)
        return {name:scale*sum(v*weights[k*DIMENSIONS+i] for i,v in f.items())
                for k,name in enumerate(LABELS)}
    scores=classify(signature)
    composed=False
    if signature not in witness:
        decompositions=list(guarded_components(signature,witness,rules))
        if len(decompositions)==1:
            inner,rule=decompositions[0]
            base=classify(inner)
            winner=max(base,key=base.get)
            if winner in rule['outputs']:
                # Retain every competing score; map the two supported directions to the outputs.
                # All other input classes oppose executing this composed relation.
                scores={label:0.0 for label in LABELS}
                for source,target in rule['outputs'].items():
                    scores[target]=base[source]
                scores["X"]=max(base[label] for label in ("X","LE","GE"))
                composed=True
                result.update(base_cue=inner,modifier=rule)
    order=sorted(scores,key=scores.get,reverse=True)
    label=order[0]
    margin=scores[label]-scores[order[1]]
    result.update(scores={k:round(v,6) for k,v in scores.items()},margin=round(margin,6),
                  normalized_cue=signature, witnessed=signature in witness, composed=composed)
    if signature not in witness and not composed:
        result['reason']="No qualified teacher coverage for this ordered predicate"
    elif label=="X" or (strict and label not in ("GT","LT")):
        result['reason']="The predicate is ambiguous or conflicts with explicit strictness"
    elif scores[label]<MIN_SCORE or margin<MIN_MARGIN:
        result['reason']="Comparison score or runner-up margin below the frozen threshold"
    else:
        b['comparison']=COMPARISON[label]
        result.update(decision="accepted",label=label,comparison=b['comparison'],binding=b,
                      reason="Qualified ordered cue, classifier margin and input guards passed")
    return result
