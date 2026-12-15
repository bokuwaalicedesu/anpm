"""Learn major/minor USD name spellings from the configured teacher offline."""
from hashlib import sha256
import json
import re

from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import STRING,call,obj
from moc_router_cycle import _lock,_save

VERSION = "purchase-currency-notation.v1"


def folder(store):
    return store.path/"purchase-role-evidence"/VERSION/contract_id(teacher_configuration())


def acquire(store):
    """Propose spoken USD units. Measure each conversion twice and test ownership."""
    directory=folder(store)
    directory.mkdir(parents=True,exist_ok=True)
    with _lock(directory/"training.lock"):
        path=directory/"verified.json"
        if path.exists():
            return json.loads(path.read_bytes())
        names=obj(dict(singular=STRING,plural=STRING))
        instruction="Give the official American English currency words for one major USD accounting unit and one hundredth of it. Return the singular and plural of each as one ordinary lowercase noun."
        author,forms=call(directory,"candidate",instruction,"USD prices on an ordinary shop receipt.",obj(dict(major=names,minor=names)))
        result={}
        scalar=obj({"value":{"type":"integer"}})
        for group,scale in (("major",1),("minor",100)):
            terms=forms[group]
            if not all(re.fullmatch("[a-z]{2,20}",s) for s in terms.values()):
                continue
            singular=terms["singular"]
            plural=terms["plural"]
            cases=(
                (f"Each of 4 cups costs one {singular}. Find the total price in US cents.",400//scale),
                (f"I paid forty-seven {plural} for a pack of twelve coasters. What is the price of the entire pack in US cents?",4700//scale),
                (f"Two notepads cost 18 {plural} each. What is the cost of the two together in US cents?",3600//scale),
            )
            evidence=[author]
            for prompt,expected in cases:
                rid,answer=call(directory,sha256(prompt.encode()).hexdigest()[:16],
                    "Read the given amounts as printed in US currency and solve this exact question. Return -1 if the units, number of items or question are unclear.",prompt,scalar)
                evidence.append(rid)
                if answer["value"]!=expected:
                    break
            else:
                from moc_purchase_roles import stem
                for w in (singular,plural):
                    term=stem(w)
                    if term in result and result[term]["scale"]!=scale:
                        raise ValueError("Conflicting denomination evidence.")
                    result[term]={"scale":scale,"evidence":evidence}
        _save(path,result)
        return result
