"""Independently verify a specific, previously inconsistent event form.

No retries and no majority vote. Isolated readings are considered only
when a *different field* already establishes the lexical correspondence.
"""

import hashlib
from moc_role_projection import emit, choose
from moc_role_language import GRAMMAR
from moc_role_teacher import call, obj

# Two minimal pairs with four actors independent of the batched readings.
PAIRS = (("Molly", "Pavel"), ("Pavel", "Molly"), ("Dario", "Lena"), ("Lena", "Dario"))


def equivalents(data, disputed):
    """A full frame differs only by one word. Two corresponding complete
    role queries differ by exactly the same substitution and agree."""
    orig = disputed.split()
    for old in sorted(data["e"]):
        cmp = old.split()
        if len(orig) != len(cmp):
            continue
        changes = [i for i, t in enumerate(orig) if t != cmp[i]]
        if len(changes) != 1:
            continue
        i = changes[0]
        u, v = orig[i], cmp[i]
        if (
            u in GRAMMAR
            or v in GRAMMAR
            or not i
            or orig.count(u) != 1
            or cmp.count(v) != 1
        ):
            continue
        for x in sorted(data["q"]):
            q = x.split()
            if q.count(u) != 1:
                continue
            j = q.index(u)
            if not j or not (
                q[j - 1] == orig[i - 1] or (orig[i - 1] == "@0" and q[j - 1] == "who")
            ):
                continue
            q[j] = v
            y = " ".join(q)
            if data["q"][x] == data["q"].get(y):
                yield old, x, y
                break


def solo(folder, q, e, actors):
    prompt = q.capitalize() + "?\n" + emit(e, actors)
    key = hashlib.sha256(prompt.encode()).hexdigest()
    uid, reply = call(
        folder,
        "solo-" + key,
        "Read this single question and sentence of evidence. Answer with the correct name from that sentence. "
        "If the question cannot be answered clearly, reply UNCLEAR.",
        prompt,
        obj(dict(answer=dict(type="string", enum=sorted([*actors, "UNCLEAR"])))),
    )
    named = reply["answer"]
    return dict(
        uid=uid,
        actors=list(actors),
        q=q,
        e=e,
        index=actors.index(named) if named in actors else None,
    )


def examine(folder, data):
    proofs = {}
    restore = {}
    tried = 0
    for disputed in sorted(data["veto_e"]):
        pairs = list(equivalents(data, disputed))
        if not pairs or len({data["e"][x[0]] for x in pairs}) != 1:
            continue
        if tried >= 4:
            break
        tried += 1
        alternate = pairs[0][0]
        evidence = {}
        proofs[disputed] = dict(analogies=pairs, observations=evidence)
        bit = data["e"][alternate]

        def verified(q, b):
            records = [solo(folder, q, disputed, actors) for actors in PAIRS]
            evidence[q] = records
            return all(r["index"] == choose(data["table"], b, bit) for r in records)

        agrees = [verified(q, b) for b, q in enumerate(data["anchors"])]
        if not all(agrees):
            continue
        # Some roots attest the qualified question for one of a pair
        # of roles. Exercise its opposite too, *on this exact event*.
        sibling = {}
        for q, b in sorted(data["q"].items()):
            a, other = data["anchors"][b], data["anchors"][1 - b]
            if (
                len(a.split()) != 2
                or len(other.split()) != 2
                or not q.startswith(a + " the ")
                or len(q.split()) != 4
            ):
                continue
            peer = other + q[len(a) :]
            if peer in data["q"] or peer in data["veto_q"]:
                continue
            if verified(peer, 1 - b):
                sibling[peer] = 1 - b
            if len(evidence) >= 4:
                break
        restore[disputed] = dict(equivalent=alternate, extra=sibling)
    return proofs, restore
