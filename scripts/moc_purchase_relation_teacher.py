"""Learn a small purchase vocabulary from the configured teacher, outside inference."""

from collections import defaultdict
from hashlib import sha256
import json
import re
import random

from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import call, obj, STRING
from moc_router_cycle import _lock, _save

VERSION = "purchase-relation-meaning.v1"

# Meanings supplied by the graph. English realizations must come from the teacher.
CATEGORIES = {
    "ACTOR": "a buyer, seller or organization that can make a purchase",
    "ACQUIRE": "a verb or expression for actually buying, paying or spending",
    "PRICE": "the monetary price of merchandise or the verb for what it costs",
    "TOTAL": "the combined amount of all purchased goods or an explicit marker of this sum",
    "UNIT": "a single member of a line of goods or its per-individual pricing basis",
    "GOAL": "the beginning or verb of a customer request or price question",
    "DOCUMENT": "a record, list or transaction covering the purchase",
    "JOIN": "connective or verb for combining or including purchased items",
    "IDENTITY": "goods completely alike or explicitly priced the same",
    "CHANGE": "a price change, qualifier, extra charge, deduction, exclusion or unknown term",
}
CONSEQUENCES = {
    "UNIT": "Allocate per individual",
    "ACTOR": "Name the purchaser or merchant",
    "ACQUIRE": "Describe purchase or payment",
    "DOCUMENT": "Refer to the transaction or its record",
    "GOAL": "Request an answer",
    "PRICE": "Identify price or cost",
    "CHANGE": "Needs another amount or condition",
    "TOTAL": "Combine all goods in the amount",
    "JOIN": "Link together goods or facts",
    "IDENTITY": "Establish identical goods",
    "OTHER": "Something else or uncertain",
}


def directory(store):
    return store.path / "purchase-role-evidence" / VERSION / contract_id(teacher_configuration())


def _sources(folder):
    """Propose surface forms without passing evaluation questions to the teacher."""
    origin = defaultdict(list)
    for category, gloss in CATEGORIES.items():
        for register in (
            "single common English words",
            "short phrases, generally two or three words",
        ):
            columns = [f"a{i}" for i in range(12)]
            instruction = (
                "Teach a small English reader how shoppers phrase arithmetic word problems. "
                "Give twelve varied short expressions used verbatim in ordinary speech. "
                "Exclude numerals, contextual examples, placeholders, and explanations."
            )
            prompt = f"Meaning: {gloss}. Format: {register}. Do not name any specific product."
            uid, values = call(
                folder,
                category + str(len(register)),
                instruction,
                prompt,
                obj(dict.fromkeys(columns, STRING)),
            )
            for term in values.values():
                term = " ".join(term.lower().strip().split())
                if re.fullmatch(r"[a-z]+(?:[ -][a-z]+){0,3}", term):
                    origin[term].append((category, uid))
    return dict(origin)


def _annotate(folder, terms, view):
    # Hide each candidate's proposed category. Reassign an independently
    # shuffled list under a consequence test with a different label order.
    items = sorted(terms)
    random.Random(2501 + view).shuffle(items)
    if view == 0:
        labels = {**CATEGORIES, "OTHER": "other, ambiguous or has no informative meaning"}
        instruction = "Classify each term in ordinary retail arithmetic. Judge each independently. Select the central meaning, or OTHER."
    else:
        labels = CONSEQUENCES
        instruction = (
            "You check an accountant's reading of a purchase. For each fragment select the action it supports. "
            "If it might modify the price, include fees or change scope, choose CHANGE. "
            "If it is merely a grammatical word, or none fit, use OTHER."
        )
    instruction += "\n" + "\n".join(f"{k}: {v}" for k, v in labels.items())
    out = {}
    for i in range(0, len(items), 8):
        pairs = {f"p{j}": w for j, w in enumerate(items[i : i + 8])}
        task = json.dumps(pairs, sort_keys=True)
        tag = sha256(task.encode()).hexdigest()[:16]
        uid, classifications = call(
            folder,
            f"judge{view}-{tag}",
            instruction,
            task,
            obj({p: dict(type="string", enum=list(labels)) for p in pairs}),
        )
        for k, w in pairs.items():
            out[w] = (classifications[k], uid)
    return out


def acquire(store):
    root = directory(store)
    with _lock(root / "build.lock"):
        archive = root / "lexical-evidence.json"
        if archive.exists():
            records = json.loads(archive.read_bytes())
        else:
            candidates = _sources(root)
            first = _annotate(root, candidates, 0)
            second = _annotate(root, candidates, 1)
            records = []
            for term, authors in sorted(candidates.items()):
                role, r1 = first[term]
                role2, r2 = second[term]
                good = role == role2 and role in {label for label, _ in authors}
                records.append(
                    dict(
                        word=term,
                        accepted=good,
                        authors=authors,
                        category=role,
                        second=role2,
                        receipts=[r1, r2],
                    )
                )
            _save(archive, records)
        digest = sha256(archive.read_bytes()).hexdigest()
        compact = {
            "version": VERSION,
            "evidence": digest,
            "lexicon": [[r["word"], r["category"]] for r in records if r["accepted"]],
        }
        context = scene_words(root, store)
        seen = dict(compact["lexicon"])
        for word, evidence in context.items():
            if evidence["accepted"] and word not in seen:
                compact["lexicon"].append([word, evidence["role"]])
        compact["context_evidence"] = sha256((root / "context-words.json").read_bytes()).hexdigest()
        terms = predicate_words(root)
        compact["slots"] = sorted(
            [text, r["label"]] for text, r in terms.items() if r["label"] != "OTHER"
        )
        compact["slot_evidence"] = sha256((root / "predicates.json").read_bytes()).hexdigest()
        _save(root / "compiled.json", compact)
        return compact


def scene_words(root, store):
    """Classify the reader's in-context vocabulary and possible new participants."""
    from moc_purchase_roles import _latest, decode
    from moc_purchase_local_facts import FUNCTION

    path = root / "context-words.json"
    if path.exists():
        return json.loads(path.read_bytes())
    origin = defaultdict(set)
    active = _latest(store)
    if active:
        for uid, question, seq in decode(active[1]).model["sentences"]:
            for term in seq:
                if term.isalpha() and term not in FUNCTION:
                    origin[term].add(uid)
    for n, notion in enumerate(
        (
            "Places or businesses in which someone may buy things",
            "Organizations that might buy things for their members",
            "Natural short imperatives to request the result of a money calculation",
            "Normal everyday verbs and verb phrases that an item or basket price can be the subject of",
            "Simple past tense or verb phrase for reporting a settled payment or full bill amount",
            "Quantity selectors in retail English denoting a single unit or the cost of one piece",
            "Simple expressions for the combined amount of money or combined goods",
            "Dangerous extra price components, partial payments, adjustments or uncertainty",
        )
    ):
        uid, data = call(
            root,
            "context" + str(n),
            "Supply twelve distinct familiar English words or phrases, one per field. "
            "Use short realistic wordings for a shopper doing arithmetic. No explanations or prices.",
            notion,
            obj({f"c{i}": STRING for i in range(12)}),
        )
        for v in data.values():
            s = " ".join(v.lower().split())
            if re.fullmatch(r"[a-z]+(?:[ -][a-z]+){0,3}", s):
                origin[s].add(uid)
    answers = {}
    first = _annotate(root, origin, 0)
    second = _annotate(root, origin, 1)
    for term, ids in sorted(origin.items()):
        (a, x), (b, y) = first[term], second[term]
        accepted = a == b and a in CATEGORIES
        answers[term] = dict(role=a, other=b, source=min(ids), evidence=[x, y], accepted=accepted)
    _save(path, answers)
    return answers


def predicate_words(root):
    """Elicit language in a slot, then have the teacher relabel mixed slots.

    Isolated vocabulary votes confuse instruction verbs with adjustments.
    Replacing a slot must preserve the kind of statement being made.
    """
    path = root / "predicates.json"
    if path.is_file():
        return json.loads(path.read_bytes())
    contexts = {
        "ACTOR": "Realistic people, small groups and establishments making purchases. 'The __ bought some goods.'",
        "PLACE": "Everyday events, places or checkouts where purchases take place. 'At the __ I bought some goods.'",
        "COMMAND": "Short instructions. '__ the price of one item.' No approximation and no changed price.",
        "PRICE": "Idiomatic predicates for the monetary cost. 'The goods __ $40.' Include colloquial past tenses.",
        "TOTAL": "Modifiers that unambiguously mean the price for ALL the goods. 'I spent $40 __.'",
        "UNIT": "Modifiers of an amount specifying the price of ONE item, as in 'These cost $5 __.'",
        "OTHER": "Words implying partial or additional costs, qualifying discounts, groups, ambiguity, approximation or unrelated meanings.",
    }
    candidates = defaultdict(list)
    for tag, meaning in contexts.items():
        uid, data = call(
            root,
            "slot-author-" + tag,
            "Give twelve different short expressions in English. For the example replace the blank with the expression. "
            "Write just the words that fit in the blank, without punctuation. Choose varied, simple wording.",
            meaning,
            obj({f"p{j}": STRING for j in range(12)}),
        )
        for phrase in data.values():
            phrase = " ".join(phrase.lower().split())
            if re.fullmatch(r"[a-z]+(?: [a-z]+){0,3}", phrase):
                candidates[phrase].append((tag, uid))
    result = {p: dict(authors=sources, readings=[]) for p, sources in candidates.items()}
    for view in range(2):
        choices = list(contexts) if view == 0 else list(reversed(contexts))
        instruction = (
            "Assign ONE grammatical meaning to each fragment in a purchase problem."
            if view == 0
            else "Decide which role each expression safely fills in a purchase. Do not change the problem being solved."
        )
        instruction += " If ambiguous, modified, uncertain or with extra costs choose OTHER.\n"
        instruction += "\n".join(t + ": " + contexts[t] for t in choices)
        items = sorted(candidates)
        random.Random(view).shuffle(items)
        for i in range(0, len(items), 8):
            block = {f"p{j}": w for j, w in enumerate(items[i : i + 8])}
            uid, tags = call(
                root,
                f"slot-verifier-{view}-{i}",
                instruction,
                json.dumps(block),
                obj({k: dict(type="string", enum=choices) for k in block}),
            )
            for k, word in block.items():
                result[word]["readings"].append((tags[k], uid))
    for record in result.values():
        agreed = {label for label, _ in record["authors"] + record["readings"]}
        record["label"] = agreed.pop() if len(agreed) == 1 else "OTHER"
    _save(path, result)
    return result
