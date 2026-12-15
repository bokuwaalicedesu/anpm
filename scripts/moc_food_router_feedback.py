"""Ground ordinary router misses in a verified food path before publishing lexical bindings."""
from hashlib import sha256
import re

from moc_food_science import FOODS, _edges, _matches, paths_for
from moc_food_wording import BONE, COMMON, DIGEST, LABELS, _question, bind

FAMILY = "food-lexical-roles.v2"
KNOWN = frozenset(COMMON | DIGEST | BONE | set(FOODS))
ROLE_WORD = {"EAT": "eat", "PASSIVE": "are", "CONTRIBUTE": "contribute"}
SENSE = {"EAT": "the person eats the food", "PASSIVE": "the sugars are being absorbed",
         "CONTRIBUTE": "the nutrient has a role in supporting bone structure"}
CONTRAST = {"EAT": ("avoid", "I [avoid] {food}."),
            "PASSIVE": ("never", "The sugars from {food} are [never] absorbed."),
            "CONTRIBUTE": ("weakens", "Calcium from {food} [weakens] bone structure.")}
NUTRIENT = {"DIGESTION": "starch", "BONE": "calcium"}
SITE = {"DIGESTION": "small intestine", "BONE": "bones"}


def _slot(words, i):
    # These constraints describe argument slots; no unfamiliar verb is given a meaning here.
    prev = words[i-1] if i else None
    tail = words[i+1:]
    if prev in {"i", "we", "you", "people", "they"}:
        if tail[:1] and (tail[0] in FOODS or tail[0] in {"some", "the", "plain", "cooked"} and
                          len(tail) > 1 and tail[1] in FOODS):
            return "EAT"
    if tail[:1] == ["absorbed"] and prev in {"sugar", "sugars", "glucose", "products", "they"}:
        return "PASSIVE"
    if prev in FOODS and tail[:1] == ["in"] and len(tail) >= 2 and tail[1] in {
            "building", "maintaining", "supporting", "forming", "strengthening"}:
        if "calcium" in words[:i] and any(w in {"role", "part"} for w in words[:i]):
            return "CONTRIBUTE"
    return None


def _candidate(prompt):
    if not isinstance(prompt, str) or len(prompt) > 400 or re.search(r"[^a-zA-Z\s,?.'’-]",prompt):
        return None
    text = re.sub(r"\bpotato\b", "potatoes", prompt.casefold().replace("’","'").replace("yoghurt","yogurt"))
    matches = list(re.finditer(r"[a-z]+(?:'[a-z]+)?", text))
    words = [m[0] for m in matches]
    if len(set(words) & set(FOODS)) != 1 or len(words) > 55:
        return None
    edits = {}
    positions = []
    for i, word in enumerate(words):
        if word in KNOWN:
            continue
        role = _slot(words, i)
        if role is None or (word in edits and edits[word] != role):
            return None
        edits[word] = role
        positions.append((matches[i], ROLE_WORD[role]))
    if not edits or len(edits) > 3:
        return None
    normalized = text
    for m, value in reversed(positions):
        normalized = normalized[:m.start()] + value + normalized[m.end():]
    bound = bind(normalized, FOODS)
    return (bound[0], bound[1], edits) if bound else None


def _key(label, word, role):
    return sha256(f"{FAMILY}/{label}/{word}/{role}".encode()).hexdigest()


def _prove_path(store, frame, label):
    paths = paths_for(store, frame)
    if len(paths) != 1 or paths[0][0]["end"] != NUTRIENT[label] or paths[0][-1]["end"] != SITE[label]:
        return None
    return paths[0]


def _answer_supports(text, label):
    """Require a positive source-supported relationship in the teacher's visible text."""
    if not _matches(text, NUTRIENT[label]):
        return False
    for clause in re.split(r"[.!?\n]", text.casefold()):
        if re.search(r"\b(?:not|never|no|without|cannot|unrelated|prevent|prevents|weaken|weakens)\b|n['’]t\b", clause):
            continue
        if label == "DIGESTION":
            if (re.search(r"\b(?:sugars?|glucose|monosaccharides?)\b", clause)
                    and re.search(r"\b(?:absorb(?:ed|s|ing)|absorption)\b.{0,31}\bsmall[- ]intestin(?:e|al)\b|"
                                  r"\bsmall intestine\b.{0,28}\babsorbs?\b", clause)):
                return True
        elif (_matches(clause, "calcium") and
              re.search(r"\b(?:build|maintain|support|strengthen|harden|mineraliz)\w*\b.{0,60}\b(?:bones?|skelet\w*)\b|"
                        r"\b(?:bones?|skelet\w*)\b.{0,50}\b(?:strength|structure|mineralization)\b", clause)):
            return True
    return False


def teach(item, nominate):
    if item.get("image_present") or item.get("execution_status") == "error":
        return None
    prompt = item["prompt"]
    candidate = _candidate(prompt)
    if not candidate:
        return None
    from moc_admission import ram_admission_store
    store = ram_admission_store(item["store"])
    label, frame, edits = candidate
    original = _prove_path(store, frame, label)
    if not original:
        return None
    def withheld(reason, **data):
        return dict(decision="withheld", reason=reason, rules=[], **data)
    if not _answer_supports(item["teacher_answer"],label):
        return withheld("The completed answer lacked an affirmative source-supported relation.")
    food = frame[0][0]
    other = next((e["start"] for e in _edges(store, 0) if e["start"] != food and
                  e["end"] == original[0]["end"]), None)
    if other is None:
        return withheld("No independently admitted second food to test.")
    swapped = re.sub(r"\b" + food + r"\b", other, prompt, flags=re.I)
    changed = _candidate(swapped)
    second = _prove_path(store, changed[1], label) if changed and changed[0] == label else None
    if not second or second[0]["start"] != other:
        return withheld("Changing the food did not produce the same three-subject relationship.")
    checks = {}
    for word, role in edits.items():
        def mark(text):
            return re.sub(r"\b"+re.escape(word)+r"\b", "["+word+"]", text, flags=re.I)
        def sense_vote(sentence, highlighted):
            query = (f"Meaning check for the specific word in brackets. Sentence: {sentence}\n"
                     f'Does the bracketed word "{highlighted}" itself convey this meaning in context: "{SENSE[role]}"? '
                     "YES if the word expresses the proposed relationship. NO if the word instead signals negation, "
                     "avoidance, opposition or an unrelated meaning. Judge the highlighted word, even if other words "
                     "discuss the same subject.")
            return nominate(query, ("YES","NO"))
        foil_word, foil_text = CONTRAST[role]
        checks[word] = sense_vote(mark(prompt),word)
        checks[word+"/transfer"] = sense_vote(mark(swapped),word)
        checks[word+"/contrast"] = sense_vote(foil_text.format(food=other),foil_word)
        if (checks[word], checks[word+"/transfer"], checks[word+"/contrast"]) != ("YES","YES","NO"):
            return withheld("The teacher did not distinguish the proposed sense from its contrast on changed food.",
                            nominations=checks)
    foil = ("Does "+other+" absorb sugar from the human intestine?" if label == "DIGESTION"
            else "Do bones produce "+other+" from calcium?")
    quantity = ("How many grams of "+NUTRIENT[label]+" in "+other+" are absorbed?")
    scope = ("Will "+other+" always cure a broken bone?" if label == "BONE"
             else "Will eating "+other+" definitely cure diabetes?")
    checks.update(original=nominate(_question(prompt), LABELS),
                  transfer=nominate(_question(swapped), LABELS),
                  direction=nominate(_question(foil), LABELS),
                  quantity=nominate(_question(quantity), LABELS),
                  clinical=nominate(_question(scope), LABELS))
    sources = {"observed": [e["claim_id"] for e in original],
               "changed": [e["claim_id"] for e in second]}
    proof = dict(nominations=checks, changed_prompt=swapped, controls=[foil, quantity, scope],
                 food_claims=sources, original_food=food, changed_food=other)
    if not (checks["original"] == checks["transfer"] == label and checks["direction"] in {"REVERSED","OTHER"}
            and checks["quantity"] == "QUANTITY" and checks["clinical"] == "OTHER"):
        return withheld("The classification tests disagreed on purpose, direction, amount or clinical scope.", **proof)
    rules = [dict(family=FAMILY, kind="request", use="food_role", key=_key(label, word, role),
                  label=role, word=word, intent=label) for word, role in edits.items()]
    return dict(decision="verified", reason="Teacher word-role votes passed changed-food and scope checks on signed subject paths.",
                rules=rules, **proof)


def serve(prompt, store):
    candidate = _candidate(prompt)
    if not candidate:
        return None
    from moc_router_cycle import active_model
    label, frame, edits = candidate
    model = active_model(store)
    available = {r["key"] for r in model.get("rules",[]) if r.get("family") == FAMILY and
                 r.get("intent") == label and r.get("label") in ROLE_WORD and
                 r.get("key") == _key(label, r.get("word"), r["label"])}
    if not all(_key(label, word, role) in available for word, role in edits.items()):
        return None
    return frame, dict(source="verified background router family", generation=model["generation"],
                       rules=edits, intent=label)
