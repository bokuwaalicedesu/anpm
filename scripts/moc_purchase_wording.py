"""Teach purchase wording as reusable typed slots and verified clause constructions."""

from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json
import re

from moc_induced_route import CountRequest
from moc_ram import encode

VERSION = "purchase-wording-v1"
FOLDER = "wording-induction-v1"
MONEY = r"\$\d{1,8}(?:\.\d{1,2})?"
LEX = re.compile(MONEY + r"|[0-9]+|[a-z]+(?:'[a-z]+)?|[.,;:?!-]|[^\s]", re.ASCII)
DECIMAL = re.compile(MONEY + r"\Z")
SEPARATORS = frozenset(".,;:?!")
QUOTE = str.maketrans({"’": "'", "‘": "'"})
# Reordering independently complete clauses preserves the two scalar inputs only.
ROLES = ("count", "price", "question")


def _digest(obj):
    return sha256(encode(obj)).hexdigest()


def _tokens(prompt):
    if not isinstance(prompt, str) or not 1 <= len(prompt) <= 512:
        return ()
    text = prompt.translate(QUOTE).lower()
    if not text.isascii():
        return ()
    return tuple(LEX.findall(text))


def _amount(text):
    whole, _, fraction = text[1:].partition(".")
    return 100 * int(whole) + int(fraction.ljust(2, "0"))


def signature(prompt, aliases):
    """Consume the whole utterance. Literal tokens outside the typed slots remain observable."""
    tokens = _tokens(prompt)
    prices = [i for i, t in enumerate(tokens) if DECIMAL.fullmatch(t)]
    counts = [i for i, t in enumerate(tokens) if t.isdigit()]
    if len(prices) != 1 or len(counts) != 1:
        return None
    ci, pi = counts[0], prices[0]
    if len(tokens[ci]) > 9:
        return None
    found = []
    for alias in aliases:
        noun = _tokens(alias)
        if not noun:
            continue
        for pos, token in enumerate(tokens):
            if token == noun[0] and tokens[pos : pos + len(noun)] == noun:
                found.append((pos, len(noun), alias))
    if len(found) != 1 or found[0][0] != ci + 1:
        return None
    _, length, alias = found[0]
    count, cents = int(tokens[ci]), _amount(tokens[pi])
    if count < 1 or count > 64 or cents > 2**31 - 1:
        return None
    segments, words = [], []
    for i, token in enumerate(tokens):
        if ci < i <= ci + length:
            continue
        if token in SEPARATORS:
            if words:
                segments.append(" ".join(words))
                words = []
        else:
            if token == "@" or token.startswith("#"):
                return None
            words.append("@count" if i == ci else "@price" if i == pi else token)
    if words:
        segments.append(" ".join(words))
    return CountRequest(count, alias, cents), tuple(segments)


def _part(segment):
    count, price = "@count" in segment.split(), "@price" in segment.split()
    if count and price:
        return "purchase"
    return "count" if count else "price" if price else "question"


def build_patterns(rows):
    full, parts = set(), {r: set() for r in ROLES}
    for shape in rows:
        full.add(" ".join(shape))
        roles = [_part(segment) for segment in shape]
        # A question span can be combined only when the source expressed its own request,
        # carried both independent operands, and priced the end item in its price clause.
        if len(roles) == 3 and set(roles) == set(ROLES):
            for role, segment in zip(roles, shape, strict=True):
                parts[role].add(segment)
    return dict(full=sorted(full), parts={k: sorted(v) for k, v in parts.items()})


def matches(segments, patterns):
    text = " ".join(segments)
    if text in patterns["full"]:
        return "learned construction"

    # A complete cover can cross punctuation styles, but cannot discard an unknown word.
    # Each candidate phrase came from an independently verified source construction.
    def cover(rest, roles):
        if not roles:
            return not rest
        for role in roles:
            for phrase in patterns["parts"][role]:
                if rest == phrase or rest.startswith(phrase + " "):
                    if cover(rest[len(phrase) :].lstrip(), roles - {role}):
                        return True
        return False

    if cover(text, set(ROLES)):
        return "composed learned clauses"
    return None


@lru_cache(maxsize=16)
def _load(path, inode, mtime, size):
    content = json.loads(path.read_bytes())
    if content["version"] != VERSION or _digest(content["records"]) != content["sha256"]:
        raise ValueError("Invalid wording artifact")
    return content["records"]


def learned_binding(store, prompt):
    if not isinstance(prompt, str) or "$" not in prompt:
        return None
    import sys
    mod = sys.modules.get("moc_induced_teaching")
    if (hasattr(store, "path")
            and (mod is None or (getattr(mod, "__file__", None)
                 and getattr(getattr(mod, "active_records", None), "__module__", "") == "moc_induced_teaching"))
            and (not hasattr(store, "measure") or store.measure().get("pending_records", 0) == 0)):
        import ctypes as _C
        from moc_induced_route import CountRequest
        from moc_native_purchase import lib as _pur_lib, take_json
        out = _C.c_void_p()
        rc = _pur_lib().anpm_purchase_wording_learned_binding(
            str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out)
        )
        if rc == 1:
            d = take_json(out)
            req = d["request"]
            return CountRequest(int(req["count"]), req["alias"], req["cents"]), d["evidence"]
        if rc == 0:
            return None
    path = Path(store.path) / FOLDER / "active.json"
    try:
        info = path.stat()
        if info.st_size > 2_000_000:
            return None
        records = _load(path, info.st_ino, info.st_mtime_ns, info.st_size)
        from moc_induced_teaching import active_records

        active = {r["id"]: r for r in active_records(store)}
        candidates = []
        for graph_id, row in records.items():
            src = active.get(graph_id)
            if not src or src["source_id"] != row["source_id"]:
                continue
            bound = signature(prompt, src["aliases"])
            if bound and (source := matches(bound[1], row["patterns"])):
                candidates.append((bound[0], dict(method=source, teaching_evidence=row["evidence"])))
        if len(candidates) == 1:
            return candidates[0]
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return None
