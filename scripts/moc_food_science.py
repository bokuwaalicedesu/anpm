"""Compile and traverse independently confirmed, sourced food-science relationships."""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import zlib

from moc_ram import encode
from moc_router_cycle import _check_ram, _lock
from moc_router_unanswered import completion_issue
from moc_teaching_loop import _publish, claim_status, record_trial

ROOTS = ("nutrition", "chemistry", "human anatomy")
NAMES = ("bread", "rice", "potatoes", "pasta", "milk", "yogurt", "cheese",
         "starch", "calcium", "simple sugars", "hydroxyapatite", "small intestine", "bones")
FOODS = NAMES[:7]
RELATIONS = ("supplies", "digests to", "constituent of", "absorbed in", "structural mineral in")
ENDPOINTS = {0: NAMES[7:9], 1: NAMES[9:11], 2: NAMES[9:11], 3: NAMES[11:], 4: NAMES[11:]}
RELATION_ROOT = (0, 1, 1, 2, 2)
SOURCES = Path(__file__).resolve().parents[1] / "research/food-science/sources.json"
MAGIC = b"AFS1"
ENTRY = struct.Struct("<BBB32s")
DOMAIN = "food_science"
COURSE = re.compile(r"(?:please )?(?:teach|train) anpm (?:basic )?(human anatomy|chemistry|nutrition) for food science[.!]?", re.I)
# A closed educational question frame declines extra conditions or relationships.
# These are complete question frames. A familiar food in a different question must defer.
# Reverse traversal has its own intent; an anatomical site cannot silently become the subject.
FOOD = "(?:" + "|".join(FOODS) + ")"
DIGESTIVE_FRAMES = (
    rf"(?:explain|describe|trace) (?:how|what happens to) (?:the |dietary )?(?:starch|carbohydrate) in {FOOD} "
    r"(?:is (?:digested|broken down) )?and (?:where|how) (?:its |the )?(?:products|sugars) are absorbed",
    rf"after (?:eating|digesting) {FOOD},? what happens to its (?:starch|carbohydrate) and "
    r"(?:which organ absorbs|where are) (?:the |its )?products(?: absorbed)?",
    rf"where are (?:the )?products of (?:starch|carbohydrate) digestion absorbed after eating {FOOD}(?:[?.] trace the steps)?",
    rf"(?:connect|link|trace) {FOOD} to the organ (?:absorbing|that absorbs) its digested (?:carbohydrate|starch)",
    rf"(?:explain|describe) (?:the )?digestion and absorption of (?:the )?(?:starch|carbohydrate) (?:in|from) {FOOD}",
)
BONE_FRAMES = (
    rf"how does (?:the )?(?:dietary )?calcium (?:in|from) {FOOD} (?:contribute to|support) (?:the )?(?:structure of bones|bone structure|bones)",
    rf"(?:link|connect) {FOOD} to (?:bone structure|bones) through (?:its|the) mineral and (?:the )?compound it forms",
    rf"(?:which|what) mineral in {FOOD} supports bones,? and in what (?:chemical )?form",
    rf"(?:explain|describe) (?:the )?chemical link between (?:the )?calcium (?:in|from) {FOOD} and bones",
)
REVERSE = re.compile(r"(?:which|what) foods (?:supply|provide) (?:a|the) mineral (?:used|found) in bones(?:[?.] explain the chemical link)?")
FRAME_PATTERNS = [(re.compile(expr), site) for site, patterns in
                  (("small intestine", DIGESTIVE_FRAMES), ("bones", BONE_FRAMES)) for expr in patterns]


@lru_cache(maxsize=1)
def _curriculum():
    return json.loads(SOURCES.read_bytes())


def _identity(card):
    return sha256(encode([DOMAIN, 1, card])).digest()


@lru_cache(maxsize=1)
def _citations():
    catalog = json.loads(SOURCES.with_name("citations.json").read_bytes())
    return {bytes.fromhex(key):ref for key,ref in catalog["card_sources"].items()}, catalog["sources"]


def _relation(left, op, right):
    return f"food-v1/{left}/{op}/{right}"


def _pack_path(store, root):
    return Path(store.path) / "food-science-v1" / (str(root) + ".bin")


def _decode(raw):
    if (len(raw) < 8 or not raw.startswith(MAGIC) or (len(raw)-8) % ENTRY.size or
            zlib.crc32(raw[:-4]) != int.from_bytes(raw[-4:], "little")):
        raise ValueError("Invalid food pathway checkpoint")
    rows = list(ENTRY.iter_unpack(raw[4:-4]))
    if any(a >= len(NAMES) or op >= len(RELATIONS) or b >= len(NAMES) for a,op,b,_ in rows):
        raise ValueError("Invalid food pathway operand")
    return rows


def _save_edges(store, root, additions):
    path = _pack_path(store, root)
    with _lock(path.with_suffix(".lock")):
        rows = set(_decode(path.read_bytes()) if path.is_file() else ())
        revised = rows | set(additions)
        if rows != revised:
            _publish(path, MAGIC + b"".join(ENTRY.pack(*row) for row in sorted(revised)))


def _edges(store, root):
    path = _pack_path(store, root)
    try:
        st = path.stat()
    except FileNotFoundError:
        return []
    identity = sha256(encode([str(path), st.st_ino, st.st_mtime_ns, st.st_size])).digest()
    raw = store.read_auxiliary(f"{DOMAIN}/{root}", identity, path.read_bytes, single_version=True)
    cards, _ = _citations()
    edges = []
    for start, op, end, source in _decode(raw):
        if source not in cards or RELATION_ROOT[op] != root:
            continue
        proof = claim_status(store, DOMAIN, _relation(start, op, end), source.hex())
        if proof["active"]:
            edges.append(dict(start=NAMES[start], relation=RELATIONS[op], end=NAMES[end], root=ROOTS[root],
                              claim_id=proof["claim_id"], source_id=source.hex(), citation=cards[source]))
    return edges


def _choice(call, query, labels, reference):
    _check_ram(10)
    from path_native_client import continue_visible_answer
    with continue_visible_answer(query, "\n"):
        return call(query, reference, general_text=True, answer_choices=labels, max_tokens=160)


def _matches(text, term):
    pats = {"bones":r"\bbones?\b", "potatoes":r"\bpotato(?:es)?\b",
            "small intestine":r"\bsmall[- ]intestin(?:e|al)\b", "simple sugars":r"\bsimple sugars?\b",
            "starch":r"\bstarch(?:es|y)?\b", "yogurt":r"\byogh?urt\b"}
    return bool(re.search(pats.get(term, r"\b"+re.escape(term)+r"\b"), text, re.I))


def _teach(root, store, reference, run, stage, admission, call, budget, on_event):
    existing = _edges(store, ROOTS.index(root))
    cards = [c for c in _curriculum()["cards"] if c["root"] == root]
    registered, sources = _citations()
    if any(registered.get(_identity(c)) != c["source"] or
           sources.get(c["source"]) != _curriculum()["sources"].get(c["source"]) for c in cards):
        raise ValueError("The lesson content and its published source digest differ.")
    expected_pairs = {(name,_identity(c).hex()) for c in cards for name in c["inputs"]}
    confirmed = {(e["start"],e["source_id"]) for e in existing}
    if expected_pairs <= confirmed:
        run.update(route="moc", accepted=True, answer=f"The {root} lessons already have verified source records.")
        admission("hit","Subject already taught","ok",root=root)
        return
    notes = "\n".join(c["note"] for c in cards)
    query = (f"Teach the {root} concepts in these two source notes. Restate the two relationships "
             "concisely. Name every listed food, substance and body part. Use no other facts.\n" + notes)
    _check_ram(10)
    native = call(query,reference,general_text=True,max_tokens=min(budget or 1000,1000),on_event=on_event)
    run.update(native=native, answer=native["answer"], route=native["route"])
    all_calls=[native]
    events=[]
    if not completion_issue(native):
        for c in cards:
            source = _identity(c)
            pending_inputs = [name for name in c["inputs"] if (name,source.hex()) not in confirmed]
            if not pending_inputs:
                continue
            rid = RELATIONS.index(c["relation"])
            labels = list(ENDPOINTS[rid]) + ["UNSPECIFIED"]
            head = f'For {", ".join(c["inputs"])}, which object completes the relationship "{c["relation"]}"?'
            def extract(evidence):
                query = (f"Read the passage. Use only the passage.\nPassage: {evidence}\n{head} "
                         "If the passage does not say, select UNSPECIFIED. Answer with one of: " +
                         ", ".join(labels) + ".")
                return _choice(call,query,labels,reference)
            target = extract(native["answer"])
            value = target["answer"].strip()
            def assess(passage):
                question = (f"Source reading check. Does the quoted passage explicitly supply evidence for the "
                            f"claim below? Use only the passage; even a true statement can be unsupported here. "
                            f"Answer SUPPORTED for explicit support, otherwise INSUFFICIENT.\n"
                            f"Claim: {', '.join(c['inputs'])} — {c['relation']} — {value}.\n"
                            f"Quoted passage: {passage}\nDoes the quoted passage support this claim?")
                return _choice(call,question,["SUPPORTED","INSUFFICIENT"],reference)
            corroboration = assess(c["note"])
            control = assess("The course met on a Thursday. The meeting minutes give no information about any substance or organ.")
            probes = (target,corroboration,control)
            all_calls.extend(probes)
            ids = {r.get("id") for r in (native,*probes)}
            valid = (len(ids)==4 and None not in ids and
                     all(not completion_issue(r) and r.get("teacher_provider")==native.get("teacher_provider")
                         and r.get("teacher_adapter")==native.get("teacher_adapter") for r in probes))
            checks = dict(target=valid and value==c["expected"] and corroboration["answer"].strip()=="SUPPORTED" and all(
                _matches(native["answer"],term) for term in [*c["inputs"],value]),
                control=valid and control["answer"].strip()=="INSUFFICIENT")
            evidence=dict(source=c["source"],url=_curriculum()["sources"][c["source"]]["url"],note=c["note"],
                          observation=native["answer"],candidate=value,control=control["answer"].strip(),
                          corroboration=corroboration["answer"].strip(),primary=native["id"],
                          probe_ids=[p["id"] for p in probes])
            new_edges=[]
            for name in pending_inputs:
                a, b = NAMES.index(name), NAMES.index(c["expected"])
                status = record_trial(store, domain=DOMAIN, relation=_relation(a,rid,b), source_id=source.hex(),
                                      teacher_id=native["id"],checks=checks,evidence=evidence)
                if status["active"]:
                    # Serialize the teacher's selected object after checking the reference.
                    new_edges.append((a,rid,NAMES.index(value),source))
            if new_edges:
                _save_edges(store, ROOTS.index(root), new_edges)
                confirmed.update((NAMES[a],source.hex()) for a,_,_,source in new_edges)
            events.append(dict(root=root, **evidence, checks=checks, edges=len(new_edges)))
    run.update(prompt_rows=sum(r["prompt_rows"] for r in all_calls),decode_rows=sum(r["decode_rows"] for r in all_calls),
               food_science=dict(root=root,observations=events))
    complete=expected_pairs <= confirmed
    admission("admitted" if complete else "withheld","Check source and missing-evidence control",
              "ok" if complete else "abstain",root=root,edges=sum(e["edges"] for e in events),evidence=events)


def _bind(prompt):
    if not isinstance(prompt,str) or len(prompt)>400:
        return None
    text = " ".join(prompt.casefold().strip().rstrip("?.! ").split())
    text = re.sub(r"^please ", "", text)
    text = re.sub(r"\byoghurt\b", "yogurt", text)
    text = re.sub(r"\bpotato\b", "potatoes", text)
    words = set(re.findall("[a-z]+", text))
    if REVERSE.fullmatch(text):
        return (), "bones", words
    for query, site in FRAME_PATTERNS:
        if query.fullmatch(text):
            return tuple(words.intersection(FOODS)), site, words
    return None


def paths_for(store, frame):
    foods, endpoint, vocab = frame
    roots = [_edges(store,i) for i in range(len(ROOTS))]
    out=[]
    for n in roots[0]:
        if foods and n["start"] not in foods:
            continue
        for c in roots[1]:
            if n["end"] != c["start"]:
                continue
            for a in roots[2]:
                if c["end"] == a["start"] and a["end"] == endpoint:
                    # All specifically named chemical operands must participate in the path.
                    operands = {n["end"], c["end"]}
                    if any(term in vocab and term not in operands for term in ("starch","calcium","hydroxyapatite")):
                        continue
                    out.append((n,c,a))
    return out


def _clause(edge):
    subject, obj = edge["start"].capitalize(), edge["end"]
    if edge["relation"] == "supplies":
        verb = "provide" if edge["start"] == "potatoes" or " and " in edge["start"] else "provides"
        return f"{subject} {verb} dietary {obj}."
    formats = {
        "digests to": "Digestive enzymes break down {subject} into {obj}.",
        "constituent of": "{subject} is a constituent of {obj}.",
        "absorbed in": "{subject} can enter the bloodstream through the lining of the {obj}.",
        "structural mineral in": "{subject} helps give {obj} their hard mineral structure.",
    }
    return formats[edge["relation"]].format(subject=edge["start"] if edge["relation"]=="digests to" else subject,obj=obj)


def _render(paths):
    food_names = sorted(p[0]["start"] for p in paths)
    if len(food_names) > 1:
        subject = ", ".join(food_names[:-1]) + " and " + food_names[-1]
    else:
        subject = food_names[0]
    first = dict(paths[0][0], start=subject)
    return " ".join(_clause(edge) for edge in (first,*paths[0][1:]))


def handle(prompt, store, reference, run, stage, admission, call, budget, on_event=None):
    if not hasattr(store,"read_auxiliary"):
        return False
    from moc_native_science import apply_serve, lib as _sci_lib, store_is_native_ready, take_json
    if isinstance(prompt, str) and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        rc = _sci_lib().anpm_food_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
        if rc == 1 and out.value:
            apply_serve(take_json(out), run, stage, admission)
            return True
        if out.value:
            _sci_lib().anpm_science_free(out)
    teach=COURSE.fullmatch(prompt.strip())
    frame=None if teach else _bind(prompt)
    wording = None
    if not teach and frame is None:
        from moc_food_wording import bind
        candidate = bind(prompt,FOODS)
        if candidate is None:
            from moc_food_router_feedback import serve as learned_food_roles
            learned = learned_food_roles(prompt, store)
            if learned is None:
                return False
            frame, trace = learned
            run["food_router_feedback"] = trace
            stage("food_router_feedback", "Bind food wording learned from a fallback", "ok", trace)
        else:
            wording,frame = candidate
    if teach:
        run.update(variant="food_science",skill="food_science")
        try:
            _teach(teach.group(1).casefold(),store,reference,run,stage,admission,call,budget,on_event)
        except (OSError, ValueError, RuntimeError) as exc:
            run.update(route="error", answer=None, reason=str(exc))
            admission("withheld","Food-science lesson could not complete","abstain",reason=str(exc))
        return True
    try:
        paths=paths_for(store,frame)
    except (OSError,ValueError) as exc:
        stage("food_science","Read classroom concept connections","abstain",{"reason":str(exc)})
        return False
    if not paths or frame[0] and len(paths)!=1:
        stage("food_science","Look for a complete food, chemistry and anatomy path","abstain",
              {"food":frame[0],"endpoint":frame[1],"reason":"Missing or ambiguous verified connection"})
        return False
    if len({(p[1]["start"],p[1]["relation"],p[1]["end"],p[2]["relation"]) for p in paths})!=1:
        return False
    if wording:
        from moc_food_wording import status, teach as teach_wording
        proof=status(store,wording)
        if proof["scope"]!="promoted" or not proof["active"]:
            try:
                return teach_wording(prompt,wording,paths,store,reference,run,stage,admission,call,budget,on_event)
            except (OSError,ValueError,RuntimeError) as exc:
                admission("withheld","Wording verification could not complete","abstain",reason=str(exc))
                if run.get("native"):
                    return True
                run.update(route="error",answer=None,reason=str(exc))
                return True
        run["food_wording"]=dict(label=wording,scope=proof["scope"],claim_id=proof["claim_id"])
        stage("food_wording","Bind learned educational question family","ok",run["food_wording"])
    answer=_render(paths)
    edges=[e for p in paths for e in p]
    run.update(route="moc",route_kind="anpm_only",execution_route="ANPM only",accepted=True,
               variant="food_science",skill="food_science",answer=answer,
               program=[e["relation"] for e in edges],food_science=dict(paths=paths,
               citations={e["citation"]:_citations()[1][e["citation"]]["url"] for e in edges}))
    admission("hit","Compose verified food-science relationships","ok",roots=list(ROOTS),edges=len(edges))
    for idx, edge in enumerate(edges):
        stage(f"food_science_{idx}",f"{edge['start']} → {edge['end']}","ok",edge)
    stage("native","Teacher inference","skipped",{"execution":"All three subject relationships were verified."})
    return True
