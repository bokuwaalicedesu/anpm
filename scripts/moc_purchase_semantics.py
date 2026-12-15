"""Join named unit rates to baskets and goals across different phrasings.

The algebra and safety constraints are supplied. The lexical witnesses come
from signed sentences and independently relabelled teacher proposals.
"""

from collections import defaultdict
from itertools import combinations, product
import json
import re

from moc_purchase_fact_chart import ARTICLES, BOUNDARY, COORD, COPULA, facts
from moc_purchase_local_facts import FUNCTION, LOGIC, lemma
from moc_purchase_roles import _chunks, _fragment, stem, tokens


def snapshot(store):
    from moc_purchase_relation_teacher import directory

    file = directory(store) / "compiled.json"
    return json.loads(file.read_bytes()) if file.is_file() else None


class Vocabulary:
    def __init__(self, model):
        from moc_purchase_relation_teacher import VERSION, CATEGORIES

        signed = model["semantics"]
        self.proofs = [signed["evidence"], signed["context_evidence"]]
        if "slot_evidence" in signed:
            self.proofs.append(signed["slot_evidence"])
        if (
            signed["version"] != VERSION
            or len(signed["lexicon"]) > 512
            or any(not re.fullmatch("[a-f0-9]{64}", p) for p in self.proofs)
        ):
            raise ValueError("Invalid purchase semantics")
        self.terms = defaultdict(set)
        self.openers = set()
        self.amount_questions = set()
        self.witnesses = defaultdict(set)
        self.same = set()
        self.actors = set(model.get("actors_nouns", []))
        for text, tag in signed["lexicon"]:
            if tag not in CATEGORIES or not re.fullmatch(r"[a-z]+(?:[ -][a-z]+){0,3}", text):
                raise ValueError("Invalid teacher term")
            seq = tuple(lemma(w) for w in text.split())
            if tag == "ACTOR":
                self.actors.add(text)
            if tag == "GOAL":
                self.openers.add(seq[0])
            self.terms[seq].add(tag)
        self.places = set()
        self.slots = {}
        self.nominal_totals = set()
        self.unit_prefixes = set()
        self.unit_suffixes = set()
        self.unit_properties = set()
        self.payment = set()
        if len(signed.get("slots", [])) > 128:
            raise ValueError("Invalid purchase predicates")
        for term, tag in signed.get("slots", []):
            if tag not in ("ACTOR", "PLACE", "PRICE", "COMMAND", "TOTAL", "UNIT"):
                raise ValueError("Invalid purchase predicate type")
            if not re.fullmatch(r"[a-z]+(?: [a-z]+){0,3}", term):
                raise ValueError("Invalid purchase predicate")
            words = tuple(lemma(t) for t in term.split())
            if tag == "ACTOR":
                self.actors.add(term)
            elif tag == "PLACE":
                self.places.add(term)
            elif tag == "UNIT":
                self.unit_suffixes.add(words)
            elif not all(t in FUNCTION for t in term.split()):
                self.slots[words] = tag
                # A teacher-certified total prepositional phrase can be
                # the subject of a copula. Keep the modifier and noun.
                if (model.get("nominal_total_scope") and tag=="TOTAL"
                        and len(words)>=4 and words[0]=="for" and words[1] in ARTICLES):
                    self.nominal_totals.add(tuple(term.split()[1:]))
                if tag == "COMMAND":
                    self.openers.add(words[0])
        # Source-only anchors disambiguate individual vs collective rates,
        # interrogatives without price nouns, and predicates for joint bills.
        for uid, question, seq in model["sentences"]:
            frame = facts(seq)
            if not frame:
                continue
            mode = (
                "goal"
                if frame == {"goal"}
                else "unit"
                if "unit" in frame and "total" not in frame
                else "total"
                if "total" in frame and "unit" not in frame
                else "basket"
                if all(t.startswith("inventory") for t in frame)
                else None
            )
            if mode is None:
                continue
            for i, word in enumerate(seq):
                if word.isalpha():
                    self.witnesses[mode].add(lemma(word))
                if word.startswith("@Q") and i + 2 < len(seq) and seq[i + 2].startswith("@I"):
                    self.same.add(seq[i + 1])
            if mode == "goal":
                self.openers.add(lemma(seq[0]))
                start = tuple(lemma(t) for t in seq[:2])
                if "GOAL" in self.terms.get(start, ()):
                    self.amount_questions.add(start)
            if mode == "total" and len(seq) > 3 and seq[2:4] == ["$", "@T"]:
                if seq[0].startswith("@S"):
                    self.payment.add(lemma(seq[1]))
                    self.terms[(lemma(seq[1]),)].add("ACQUIRE")
            if mode == "total":
                # E.g. a verb and its particle introducing the full amount.
                for i in range(2, len(seq) - 1):
                    if seq[i : i + 2] == ["$", "@T"] and seq[i - 1] == "to" and seq[i - 2].isalpha():
                        self.terms[(lemma(seq[i - 2]), "to")].add("TOTAL")
        evidence = model.get("verified_price_terms", {})
        self.collective = set()
        for entry in evidence.get("selectors", []):
            self.terms[tuple(lemma(x) for x in entry["individual"].split())].add("UNIT")
            self.collective.add(entry["collective"])
        # Project a variable slot only for an attested preposition across
        # distinct units. The noun after it still has to match a counted item.
        for word in BOUNDARY - LOGIC:
            examples = [k for k, v in self.terms.items() if k[0] == word and "UNIT" in v]
            if len(examples) >= 2 and lemma(word) in self.witnesses["goal"]:
                self.terms[(word,)].add("UNIT")
        self.units = {k[0] for k, tags in self.terms.items() if len(k) == 1 and "UNIT" in tags}
        for _, _, seq in model["sentences"]:
            keys = tuple(lemma(w) for w in seq)
            for i, key in enumerate(keys):
                if key not in self.units:
                    continue
                if i and seq[i - 1] == "@P" and key not in BOUNDARY:
                    self.unit_suffixes.add((key,))
                if i + 1 < len(seq):
                    if seq[i + 1] in ("@D", "@C"):
                        self.unit_prefixes.add(key)
                    if "PRICE" in self.terms.get((keys[i + 1],), ()):
                        self.unit_properties.add(key)
        self.joins = COORD | {
            word for word in self.witnesses["total"] if "JOIN" in self.terms.get((word,), ())
        }
        self.closed = FUNCTION
        self.banned = LOGIC | (BOUNDARY - self.units)
        self.banned |= {"may", "might", "must", "should", "roughly", "nearly", "perhaps", "different"}

    def individual(self, seq, ref, singleton=False):
        """Every expression of multiplicity must have the right operand."""
        idx = seq.index(ref)
        words = tuple(lemma(w) for w in seq)
        linked = set()
        if idx and words[idx - 1] in self.unit_prefixes:
            linked.add(idx - 1)
        for i, key in enumerate(words[:-1]):
            if key in self.unit_properties and "PRICE" in self.terms.get((words[i + 1],), ()):
                linked.add(i)
        anchors = {idx}
        if "@P" in seq:
            anchors.add(seq.index("@P"))
        if idx + 1 < len(seq) and (
            words[idx + 1] == "@be" or "PRICE" in self.terms.get((words[idx + 1],), ())
        ):
            anchors.add(idx + 1)
        for place in anchors:
            begin = place + 1
            for suffix in self.unit_suffixes:
                stop = begin + len(suffix)
                if words[begin:stop] != suffix:
                    continue
                if (
                    stop == len(seq)
                    or seq[stop] == "@P"
                    or seq[stop] in self.closed
                    or "PRICE" in self.terms.get((words[stop],), ())
                ):
                    linked.update(range(begin, stop))
        if any(key in self.units and i not in linked for i, key in enumerate(words)):
            return False
        return bool(linked or singleton or (idx and seq[idx - 1] in ("a", "an")))

    def parse(self, seq, mode):
        """Demand a witness for every residual word. Never score by similarity."""
        permitted = {
            "unit": {"UNIT", "PRICE", "ACQUIRE"},
            "goal": {"UNIT", "PRICE", "GOAL", "ACQUIRE"},
            "total": {"PRICE", "ACQUIRE", "DOCUMENT", "TOTAL", "JOIN"},
            "basket": {"ACQUIRE", "DOCUMENT", "JOIN"},
        }[mode]
        observed = set()
        keys = tuple(lemma(w) for w in seq)
        licensed = set()
        for i in range(len(seq)):
            for j in range(i + 1, min(len(seq), i + 4) + 1):
                phrase = keys[i:j]
                tag = self.slots.get(phrase)
                if tag == "COMMAND" and i == 0:
                    tag = "GOAL"
                if phrase in self.unit_suffixes:
                    tag = "UNIT"
                if tag in permitted:
                    observed.add(tag)
                    licensed.update(range(i, j))
        for i, word in enumerate(seq):
            if word.startswith("@"):
                continue
            if word in self.banned or (mode != "goal" and word in ("can", "could", "would")):
                return None
            singleton = self.terms.get((keys[i],), set())
            if (
                mode in ("unit", "goal")
                and ("TOTAL" in singleton or word in self.collective)
                or mode in ("total", "basket")
                and "UNIT" in singleton
            ):
                return None
            if "ACQUIRE" in singleton:
                if (
                    mode == "unit"
                    and keys[i] not in self.witnesses["unit"]
                    or mode == "total"
                    and keys[i] not in self.witnesses["total"]
                ):
                    return None
            hits = set(singleton)
            for begin in range(max(0, i - 3), i + 1):
                for end in range(i + 1, min(len(seq), begin + 4) + 1):
                    term = keys[begin:end]
                    tags = self.terms.get(term, ())
                    # Never license a new substantive word merely because it
                    # occurs in a multiword expression labelled as a price.
                    if tags and (
                        "CHANGE" in tags
                        or all(k in self.witnesses[mode] or (k,) in self.terms for k in term)
                    ):
                        hits.update(tags)
            if "CHANGE" in hits:
                return None
            if mode in ("unit", "goal") and "JOIN" in singleton:
                return None
            if mode == "total" and "JOIN" in singleton and keys[i] not in self.witnesses["total"]:
                return None
            if not (
                i in licensed
                or word in self.closed
                or hits & permitted
                or keys[i] in self.witnesses[mode]
            ):
                return None
            observed.update(hits & permitted)
        return observed


def prepare(model):
    return Vocabulary(model)


def _names(reader, span, ts, prompt, vocabulary):
    i = next((i for i, t in enumerate(ts) if t[1] >= span["end"]), len(ts))
    if i < len(ts) and ts[i][0] in vocabulary.same:
        i += 1
    for j in range(i + 1, min(i + 5, len(ts)) + 1):
        if reader.accept_item(ts[i:j]):
            yield _fragment(ts[i:j], prompt)


def _reduced(ts, fields):
    """Counted goods become single atoms. Overlapping roles are explicit."""
    markers = {fields[k]["start"]: (fields[k]["end"], "@" + k) for k in ("T", "P", "C", "D")}
    for n in ("0", "1"):
        quantity, name = fields["Q" + n], fields["I" + n]
        markers[quantity["start"]] = (name["end"], "@K" if name == fields["C"] else "@L")
    result = []
    stop = -1
    for w, a, b in ts:
        if a < stop:
            continue
        if a in markers:
            stop, w = markers[a]
            b = stop
        result.append((w, a, b))
    return result


def _proposition(v, seq, owner_count, goal):
    lines = seq.count("@L") + seq.count("@K")
    if "@P" in seq and "@K" in seq and "@L" in seq:
        # An item can carry its own inline rate inside a larger purchase.
        # Replace precisely that clause with a counted line and recheck the
        # *rest* of the sentence as an independent basket or full amount.
        start = seq.index("@K")
        price = seq.index("@P")
        if start >= price or "@L" in seq[start:price] or "@T" in seq[start:price]:
            return False
        for stop in range(price + 1, len(seq) + 1):
            if stop < len(seq) and seq[stop] not in v.joins | {"for", "with", "at"}:
                continue
            head, tail = seq[start:stop], seq[:start] + ["@L"] + seq[stop:]
            if "@L" in head or "@T" in head:
                break
            if _proposition(v, head, owner_count, goal) and _proposition(v, tail, owner_count, goal):
                return True
        return False
    if "@P" in seq:
        if "@T" in seq or "@D" in seq or not ({"@C", "@K"} & set(seq)):
            return False
        # A rate must modify its own mention. A conjunction separating
        # another count from the rate must be parsed as a separate fact.
        if "@L" in seq:
            return False
        tags = v.parse(seq, "unit")
        reference = "@K" if "@K" in seq else "@C"
        return tags is not None and v.individual(seq, reference, owner_count == 1)
    if "@C" in seq or "@K" in seq:
        return False
    if "@D" in seq:
        nominal = seq[-1] == "@query" and "PRICE" in v.terms.get((lemma(seq[0]),), ())
        if "@T" in seq or lines or not (nominal or lemma(seq[0]) in v.openers):
            return False
        if seq[-1] == "@query":
            seq = seq[:-1]
        tags = v.parse(seq, "goal")
        if tags is None or set(seq) & {"and", "or"}:
            return False
        monetary = (
            "PRICE" in tags
            or bool({lemma(w) for w in seq} & v.payment)
            or any(
                tuple(lemma(w) for w in seq[i : i + 2]) in v.amount_questions
                for i in range(len(seq) - 1)
            )
        )
        index = seq.index("@D")
        singular = index and seq[index - 1] in ("a", "an", "the") and stem(goal) == goal
        return monetary and v.individual(seq, "@D", singular)
    if "@T" in seq:
        if (len(seq)>=5 and seq[-1]=="@T" and seq[-2] in COPULA
                and tuple(seq[:-2]) in v.nominal_totals):
            return True
        tags = v.parse(seq, "total")
        if tags is None or lines == 1:
            return False
        if lines == 2:
            return bool(tags & {"ACQUIRE", "PRICE", "TOTAL", "DOCUMENT"} or "for" in seq)
        paid = {lemma(w) for w in seq} & v.payment
        return bool(
            tags & {"TOTAL", "DOCUMENT"}
            or ("PRICE" in tags or paid)
            and ("JOIN" in tags or v.collective.intersection(seq))
        )
    return lines and v.parse(seq, "basket") is not None


def _clauses(reader, v, atoms, prompt, owner_count, goal, subjects=None):
    actors, places = set(), set()
    for part, question in _chunks(atoms):
        words = [t[0] for t in part]
        if question and "@D" not in words:
            return False
        if (
            reader.chart
            and words[0] in reader.chart.price_conditions
            and "@P" in words
            and "@D" in words
            and "@T" not in words
            and "," in words
        ):
            part = part[1:]
            words = words[1:]
        if words[0] in ("at", "in") and "@D" not in words:
            begin = 2 if len(words) > 1 and words[1] in ARTICLES else 1
            for stop in reversed(range(begin + 1, min(len(words), begin + 5))):
                place = " ".join(words[begin:stop])
                if place in v.places or place in v.actors:
                    places.add(place)
                    if len(places) > 1:
                        return False
                    stop += words[stop] == ","
                    words, part = words[stop:], part[stop:]
                    break
        if not words:
            return False
        # Resolve an explicit purchaser only as the grammatical subject of
        # a payment predicate, and preserve its identity across statements.
        for i in range(1, min(len(words), 5)):
            predicate = v.terms.get((lemma(words[i]),), ())
            if "ACQUIRE" not in predicate and "PRICE" not in predicate:
                continue
            actor = " ".join(words[1:i] if words[0] in ARTICLES else words[:i])
            accepted = actor in v.actors or (
                "ACQUIRE" in predicate and reader.accept_actor(part[:i], prompt)
            )
            typed = None
            if not accepted and reader.buyer_types and "ACQUIRE" in predicate:
                typed = reader.buyer_types.recognize(part[:i], words[i:], prompt)
            if accepted or typed:
                if typed and subjects is not None:
                    subjects["Sbuyer"] = dict(_fragment(part[:i],prompt),buyer_type=typed)
                actors.add(actor)
                words = words[i:]
                break
        if len(actors) > 1:
            return False
        if question:
            words.append("@query")
        # Try full facts first. Split only where BOTH neighbors independently
        # ground a field, so an adjunct cannot disappear as a spare clause.
        if _proposition(v, words, owner_count, goal):
            continue
        visited = {0}
        for i in range(len(words)):
            if i not in visited:
                continue
            for j in range(i + 1, len(words) + 1):
                if j < len(words) and words[j] not in COORD | {"with"}:
                    continue
                if _proposition(v, words[i:j], owner_count, goal):
                    end = j
                    while end < len(words) and words[end] in COORD | {"with"}:
                        end += 1
                    visited.add(end)
        if len(words) not in visited:
            return False
    return True


def propose(reader, vocabulary, prompt):
    """Enumerate ownership, never choose the hypothesis with nicer arithmetic."""
    ts = tokens(prompt)
    monetary, quantities = [], []
    for kind, span in reader.measures(prompt):
        (monetary if kind == "money" else quantities).append(span)
    if len(monetary) != 2 or not 2 <= len(quantities) <= 4:
        return []
    final_part, _ = _chunks(ts)[-1]
    final = final_part[0][1]
    # A purchase can end with a coordinate question in the same sentence.
    # Its independent goal still has to parse, and the prefix is consumed.
    for i in range(1, len(final_part)):
        if final_part[i - 1][0] in COORD and lemma(final_part[i][0]) in vocabulary.openers:
            final = final_part[i][1]
            break
    mentions = []
    for i in range(len(ts)):
        for j in range(i + 1, min(i + 5, len(ts)) + 1):
            if reader.accept_item(ts[i:j]):
                mentions.append(_fragment(ts[i:j], prompt))
    named = {}
    for q in quantities:
        if q["start"] >= final:
            continue
        for item in _names(reader, q, ts, prompt, vocabulary):
            references = [m for m in mentions if reader.compatible_item(item["text"], m["text"])]
            named.setdefault(q["start"], []).append((item, references))
    candidates = []
    for qa, qb in combinations(quantities, 2):
        if any(q not in (qa, qb) and q["value"] != 1 for q in quantities):
            continue
        for priced, asked in ((qa, qb), (qb, qa)):
            for (known, owners), (unknown, targets) in product(
                named.get(priced["start"], []), named.get(asked["start"], [])
            ):
                if reader.compatible_item(known["text"], unknown["text"]):
                    continue
                for c, d in product(owners, targets):
                    if d["start"] < final or c["end"] > d["start"]:
                        continue
                    for p, t in (monetary, monetary[::-1]):
                        fields = dict(Q0=priced, I0=known, Q1=asked, I1=unknown, C=c, D=d, P=p, T=t)
                        spans = sorted(
                            (s["start"], s["end"])
                            for key, s in fields.items()
                            if key != "C" or c != known
                        )
                        if any(b > a2 for (_, b), (a2, _) in zip(spans, spans[1:])):
                            continue
                        atoms = _reduced(ts, fields)
                        subjects = {}
                        if _clauses(
                            reader, vocabulary, atoms, prompt, priced["value"], d["text"].lower(),
                            subjects,
                        ):
                            candidates.append((fields | subjects, vocabulary.proofs))
    # Ambiguous prices are never disambiguated by whether the graph would
    # return a nonnegative, exact-cent value.
    return candidates if len(candidates) == 1 else []
