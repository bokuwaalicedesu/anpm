"""Constrain teacher-authored forms by anchored content and lexical evidence.

All affirmative topic words come from observations. Optional WordNet
morphology and direct verb entailment apply only at teaching time.
"""

from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import os
import re

from moc_role_projection import parse, normalized, emit

# Neutral glue in short, completed statements. It does not assign roles.
GRAMMAR = set(
    "a an the was who whom which person by to from of for in at against over on with @0 @1".split()
)


@lru_cache(maxsize=1)
def morphology():
    root = Path(
        os.environ.get(
            "ANPM_WORDNET_DIR",
            Path.home() / ".local/share/anpm/explanation-wordnet/usr/share/wordnet",
        )
    )
    if not all((root / n).exists() for n in ("verb.exc", "index.verb", "data.verb")):
        return {}, {}, None
    irr = {
        w: lemma
        for line in (root / "verb.exc").read_text().splitlines()
        if len(line.split()) == 2
        for w, lemma in [line.split()]
    }
    verbs = {}
    for line in (root / "index.verb").read_text().splitlines():
        if line.startswith(" "):
            continue
        bits = line.split()
        verbs[bits[0]] = bits[-int(bits[2]) :]
    return irr, verbs, root / "data.verb"


def root(verb):
    irr, verbs, _ = morphology()
    if verb in irr:
        return irr[verb]
    if verb.endswith("ed"):
        for k in (verb[:-2], verb[:-1], verb[:-3] + "y"):
            if k in verbs:
                return k
    return verb


def entails(verb, anchors):
    _, verbs, path = morphology()
    if verb not in verbs:
        return None
    # Direct, first-sense verb entailment only. Following arbitrary parent
    # links lets stronger claims attach to weaker evidence.
    senses = {s: a for a in anchors for s in verbs.get(a, ())}
    with path.open("rb") as f:
        sense = verbs[verb][0]
        f.seek(int(sense))
        line = f.readline().decode().split("|")[0]
    for offset in re.findall(r"\* (\d+) v ", line):
        if offset in senses:
            return [sense, senses[offset], offset]
    return None


def collect(seed, qs, events, anchors, lex, decisive):
    f = parse(seed)
    event = f["event"]
    qa, qb = anchors
    # Find a role-bearing difference between the two questions and content
    # shared with the explicit source assertion. No domain or verb list.
    base = set((qa + " " + qb + " " + event).split()) - GRAMMAR
    topic = set(qa.split()) & set(event.split()) - GRAMMAR
    opposing = (set(qa.split()) ^ set(qb.split())) - GRAMMAR
    topics = topic - opposing
    accepted = {root(x) for x in base - topics}
    bank = {
        normalized(x.rstrip("?"))
        for x in qs
        if parse(x.rstrip("?") + "? " + emit(event, f["actors"]))
    }
    forms = {v["event"] for x in events if (v := parse(qa + "? " + x))}
    forms.add(event)
    evidence = {}
    focal = set(accepted)
    verbs = set(v for r in lex for v in r["verbs"].values())
    # Short verb paraphrases emitted independently as questions and as
    # verbs/decisive actions. No licensing of words solely from long drafts.
    heads = {
        root(w)
        for x in verbs | decisive
        for w in normalized(x).split()
        if w not in GRAMMAR
    }
    for q in sorted(bank):
        terms = set(q.split()) - GRAMMAR - topics
        if len(terms) != 1:
            continue
        h = root(next(iter(terms)))
        if h in heads:
            accepted.add(h)
            evidence[h] = dict(term_question=q)
    firstround = set(accepted)
    for w in sorted({root(x) for e in forms for x in e.split() if x not in GRAMMAR}):
        if w not in accepted and (proof := entails(w, focal)):
            accepted.add(w)
            evidence[w] = dict(wordnet=proof)

    actor_nouns = set()
    for q in bank | set(anchors):
        m = re.search(r"\bwas the ([a-z]+)(?: of the [a-z]+)?$", q)
        if m and m[1] not in GRAMMAR | topics:
            actor_nouns.add(m[1])
    for x in set(e for row in lex for e in row["nouns"].values()) | set(
        w for q in bank for w in q.split()
    ):
        if re.fullmatch(r"[a-z]+(?:er|or)", x) and (
            {x[:-1], x[:-2], x[:-3]} & accepted
        ):
            actor_nouns.add(x)

    # A new event-specific noun in a question must also occur in a complete
    # paraphrase of the evidence, in that noun position.
    def descriptors(texts):
        return {w for t in texts for w in re.findall(r"\bthe ([a-z]+)", t)}

    extra = (
        (descriptors(forms) & descriptors(bank)) - actor_nouns - topics
        if not topics
        else set()
    )
    known = GRAMMAR | topics | extra | actor_nouns

    def allowed(text):
        return all(w in known or root(w) in accepted for w in text.split())

    authored = sorted(bank)
    for q in anchors:
        tokens = q.split()
        varying = [i for i, t in enumerate(tokens) if t in opposing]
        if len(varying) == 1:
            idx = varying[0]
            for word in verbs:
                if allowed(normalized(word)):
                    bank.add(
                        " ".join(tokens[:idx] + [normalized(word)] + tokens[idx + 1 :])
                    )
    # Interpolate the head of a teacher-authored role-noun question. Every
    # such form will still have to pass the swapped-evidence exercises.
    for t in sorted(actor_nouns):
        bank.add("who was the " + t)
        if len(topics) == 1:
            bank.add("who was the " + t + " of the " + next(iter(topics)))
    proven = [
        q
        for q in sorted(bank)
        if allowed(q) and parse(q + "? " + emit(event, f["actors"]))
    ]
    expressions = [e for e in sorted(forms) if allowed(e) and topics <= set(e.split())]
    return (
        list(dict.fromkeys([*anchors, *proven]))[:48],
        list(dict.fromkeys([event, *expressions]))[:32],
        dict(
            instruction_heads=sorted(firstround),
            extra=sorted(extra),
            scoped_terms=sorted(topics),
            actor_nouns=sorted(actor_nouns),
            witnesses=evidence,
            authored=authored,
        ),
    )


def induce_aliases(qs, events):
    """Infer substitutions for interrogatives and verbs, without hand supplied aliases."""
    from itertools import combinations

    subs = defaultdict(list)
    for mode, panel in [("q", qs), ("e", events)]:
        for a, b in combinations(sorted(panel), 2):
            left, right = a.split(), b.split()
            while left and right and left[-1] == right[-1]:
                left.pop()
                right.pop()
            at = 0
            while at < min(len(left), len(right)) and left[at] == right[at]:
                at += 1
            x, y = left[at:], right[at:]
            if not x or not y:
                continue
            prefix = (
                mode == "q"
                and not at
                and (set(x) | set(y)) <= GRAMMAR
                and max(len(x), len(y)) <= 2
            )
            content = len(x) == len(y) == 1 and not ({x[0], y[0]} & GRAMMAR)
            if not (prefix or content):
                continue
            both = tuple(sorted([" ".join(x), " ".join(y)]))
            subs["prefix" if prefix else "word", both].append(
                (mode, panel[a] if panel[a] == panel[b] else -1, a, b)
            )
    hints, proof = [], []
    for (tag, both), pairs in sorted(subs.items()):
        readings = {r[1] for r in pairs}
        if -1 in readings:
            continue
        if (tag == "prefix" and readings == {0, 1}) or (
            tag == "word" and {r[0] for r in pairs} == {"q", "e"}
        ):
            hints.append([tag, *both])
            proof.append(dict(hint=hints[-1], pairs=pairs))
    return hints, proof


def sound_question(text, witnesses):
    if text in witnesses["authored"]:
        return True
    if len(text.split()) < 3:
        return False
    # An interpolated nominalization must be an actual noun. Without
    # an optional lexicon, keep only author-confirmed constructions.
    m = re.match("who was the ([a-z]+)(?: of the [a-z]+)?$", text)
    if not m:
        return True
    _, _, path = morphology()
    if path is None:
        return False
    return noun_recorded(path.with_name("index.noun"), m[1])


@lru_cache(maxsize=128)
def noun_recorded(path, word):
    if not path.exists():
        return False
    with path.open() as f:
        return any(line.startswith(word + " n ") for line in f)


def typed_contrasts(anchors, source, questions, events):
    """Teacher agreement alone doesn't establish that a new comparative
    adjective measures the same property. Retain just the opposed pair
    in the original questions. No property names or synonyms provided.
    """
    invalid = r"\b(?:is|was|are|were) (?:is|was|are|were)\b"
    questions = {q: i for q, i in questions.items() if not re.search(invalid, q)}
    events = {e: i for e, i in events.items() if not re.search(invalid, e)}
    pattern = r"@0 (was|is) ([a-z]+) than @1"
    m = re.fullmatch(pattern, source)
    if m:
        cue = m[1]
        poles = []
        for q in anchors:
            k = re.fullmatch(r"(?:who|which person) " + cue + r" ([a-z]+)", q)
            if not k:
                raise ValueError("Two directly opposed comparison words are required.")
            poles.append(k[1])
        if m[2] not in poles or len(set(poles)) != 2:
            raise ValueError("No shared comparison property.")
        terms = "(?:" + "|".join(poles) + ")"
        query = rf"(?:who|which person) {cue} (?:the )?({terms})(?: person)?"
        questions = {
            q: b
            for q, b in questions.items()
            if (c := re.fullmatch(query, q)) and c[1] == poles[b]
        }
        events = {
            e: b
            for e, b in events.items()
            if (c := re.fullmatch(pattern, e))
            and c[1] == cue
            and c[2] in poles
            and (c[2] != m[2]) == b
        }
    if (
        not set(anchors) <= questions.keys()
        or source not in events
        or set(events.values()) != {0, 1}
    ):
        raise ValueError(
            "The original relation and its converse did not survive type checks."
        )
    return questions, events
