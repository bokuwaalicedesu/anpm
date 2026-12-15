"""Project qualified purchasing subjects onto narrow, witnessed noun types.

Only training reads the optional WordNet files. Serving consumes exact
delimited member tables embedded in a verified purchase-role generation.
"""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re


VERSION = "purchase-actor-types.v1"
# WordNet lexicographer file identifiers. Place and artifact senses cannot
# authorize an agent merely because the place was mentioned on a receipt.
GROUP = 14
PERSON = 18
DETERMINERS = frozenset("a an the my our your their his her its".split())


def _anchors(rows, semantics):
    from moc_purchase_roles import stem

    heads = defaultdict(set)
    for tag, records in (("evidence", semantics.get("lexicon", ())),
                         ("slot_evidence", semantics.get("slots", ()))):
        for phrase, role in records:
            if role == "ACTOR" and phrase.isalpha():
                heads[stem(phrase)].add(semantics[tag])
    for row in rows:
        if row.get("qualified") is not True:
            continue
        for buyer in row.get("actors", ()):
            words = buyer["text"].lower().split()
            if (buyer.get("kind") == "buyer" and 2 <= len(words) <= 3
                    and words[0] in DETERMINERS and words[-1].isalpha()
                    and len(set(buyer.get("witnesses", ()))) >= 2):
                heads[stem(words[-1])].add(row["source_id"])
    return {head: sorted(sources) for head, sources in sorted(heads.items())}


def _load(root):
    words = {}
    with (root / "index.noun").open(encoding="ascii") as fp:
        for line in fp:
            if line.startswith(" "):
                continue
            fields = line.split()
            offset = 6 + int(fields[3])
            if fields[0].isalpha() and len(fields[0]) <= 28 and int(fields[offset-1]) > 0:
                words[fields[0]] = int(fields[offset])
    # Seek only to first senses of tagged words and their ancestors. Keep
    # neither the full lexicon nor its glosses in the serving application.
    nodes = {}
    with (root / "data.noun").open("rb") as data:
        pending = list(set(words.values()))
        while pending:
            position = pending.pop()
            if position in nodes:
                continue
            data.seek(position)
            fields = data.readline().decode("ascii").split()
            if int(fields[0]) != position:
                raise ValueError("WordNet data and index disagree")
            n = 4 + 2 * int(fields[3], 16)
            parents = []
            for i in range(int(fields[n])):
                j = n + 1 + 4*i
                if fields[j] == "@" and fields[j+2] == "n":
                    parents.append(int(fields[j+1]))
            nodes[position] = (int(fields[1]), fields[4], parents)
            pending.extend(parents)
    return words, nodes


def learn(words, nodes, anchors):
    """Find the unique closest common ancestor of distinct, typed seeds."""
    @lru_cache(maxsize=None)
    def ancestors(sense):
        result = {sense}
        for parent in nodes[sense][2]:
            result.update(ancestors(parent))
        return result

    records = []
    groups = defaultdict(set)
    for term in anchors:
        if term in words:
            sense = words[term]
            groups[nodes[sense][0]].add(sense)
    for kind in (PERSON, GROUP):
        seeds = groups[kind]
        if len(seeds) < 2:
            continue
        mutual = set.intersection(*(ancestors(s) for s in seeds))
        closest = {s for s in mutual if not any(
            other != s and s in ancestors(other) for other in mutual
        )}
        if len(closest) != 1:
            continue
        root = closest.pop()
        family, name, _ = nodes[root]
        # E.g., a category crossing needs an actual teacher nomination of
        # that ancestor. The universal top of the taxonomy has no authority.
        if family != kind and not any(words.get(word)==root for word in anchors):
            continue
        members = {}
        for word, first in words.items():
            if nodes[first][0] != kind or root not in ancestors(first):
                continue
            path = [first]
            while path[-1] != root:
                following = next(p for p in nodes[path[-1]][2] if root in ancestors(p))
                path.append(following)
            members[word] = path
        if 0 < len(members) <= 2500:
            records.append(dict(root=root,name=name,kind=kind,members=members,
                                seeds=[w for w in anchors if words.get(w) in seeds]))
    return records


def acquire(store, rows, semantics):
    """Run once per actor curriculum under the caller's publication lock."""
    if not semantics or not semantics.get("slot_evidence"):
        return None
    from moc_router_cycle import _save
    anchors = _anchors(rows, semantics)
    identity = sha256(json.dumps(anchors,sort_keys=True).encode()).hexdigest()
    path = store.path/"purchase-role-evidence"/VERSION/identity
    sealed = path/"membership.json"
    if sealed.is_file():
        return json.loads(sealed.read_bytes())
    default = Path.home()/".local/share/anpm/explanation-wordnet/usr/share/wordnet"
    root = Path(os.getenv("ANPM_EXPLANATION_WORDNET", str(default)))
    files = [root/"index.noun",root/"data.noun"]
    if not all(f.is_file() for f in files):
        return None
    words,nodes = _load(root)
    records = learn(words,nodes,anchors)
    if not records:
        return None
    sources = {p.name:sha256(p.read_bytes()).hexdigest() for p in files}
    path.mkdir(parents=True,exist_ok=True)
    provenance = path/"ancestry.json"
    _save(provenance,dict(version=VERSION,sources=sources,anchors=anchors,records=records))
    result = dict(version=VERSION,evidence=sha256(provenance.read_bytes()).hexdigest(),classes=[
        dict(name=r["name"],root=r["root"],nouns=" "+" ".join(sorted(r["members"]))+" ")
        for r in records
    ])
    _save(sealed,result)
    return result


class BuyerTypes:
    def __init__(self,model):
        table = model["buyer_types"]
        if (table.get("version")!=VERSION or len(table["classes"])>2
                or not re.fullmatch("[0-9a-f]{64}",table["evidence"])):
            raise ValueError("Unsupported purchase actor types")
        self.evidence = table["evidence"]
        self.classes = table["classes"]
        for category in self.classes:
            if (not re.fullmatch("[a-z_]{1,40}",category["name"])
                or type(category["root"]) is not int or category["root"] < 0
                or not re.fullmatch(r" (?:[a-z]{1,28} ){1,2500}", category["nouns"])):
                raise ValueError("Invalid purchase actor membership")
        self.actions = {}
        for sid,_,seq in model["sentences"]:
            if seq[0]!="@Sbuyer":
                continue
            first = next((i for i in range(1,len(seq)) if seq[i].startswith("@")),None)
            if first is None or seq[first] not in {"@Q0","@T"}:
                continue
            verb = tuple(w for w in seq[1:first] if w!="$")
            if 1<=len(verb)<=3 and all(w.isalpha() for w in verb):
                self.actions.setdefault(verb,sid)

    def subjects_agree(self,reader,sections,text):
        """A chart cannot reinterpret an ungrounded explicit buyer as a bill."""
        from moc_purchase_roles import number_value
        subjects = set()
        for clause,_ in sections:
            words = [w for w,_,_ in clause]
            if len(words)<4 or words[0] not in DETERMINERS:
                continue
            tail=words[2:]
            actions=[verb for verb in self.actions if tuple(tail[:len(verb)])==verb]
            if not actions:
                continue
            remaining=tail[len(max(actions,key=len)):]
            if not remaining or (remaining[0]!="$" and number_value(remaining[0],True) is None):
                continue
            actor = clause[:2]
            named = reader.semantics and words[1] in reader.semantics.actors
            if not (named or reader.accept_actor(actor,text) or self.recognize(actor,tail,text)):
                return False
            subjects.add(tuple(words[:2]))
        return len(subjects)<=1

    def recognize(self,atoms,following,text):
        from moc_purchase_roles import stem
        if len(atoms)!=2 or not following:
            return None
        lead,noun = (text[a:b].lower() for _,a,b in atoms)
        if lead not in DETERMINERS or not noun.isalpha():
            return None
        source = next((sid for verb,sid in self.actions.items()
                       if tuple(following[:len(verb)])==verb),None)
        if not source:
            return None
        for entry in self.classes:
            for token in (noun,stem(noun)):
                if " "+token+" " in entry["nouns"]:
                    return dict(noun=token,category=entry["name"],ancestor=entry["root"],
                                evidence=self.evidence,action_source=source)
        return None
