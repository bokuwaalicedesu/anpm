"""Identify individual vs collective selectors through frozen-teacher price interventions."""
from hashlib import sha256
import json
import re

from moc_context_links import contract_id
from moc_connected_teacher import teacher_configuration
from moc_count_guard_language import call,obj,STRING
from moc_router_cycle import _lock,_save

VERSION="purchase-selector-meaning.v1"

def folder(store):return store.path/"purchase-role-evidence"/VERSION/contract_id(teacher_configuration())

def acquire(store):
    directory=folder(store);directory.mkdir(parents=True,exist_ok=True)
    with _lock(directory/"train.lock"):
        target=directory/"verified.json"
        if target.exists():return json.loads(target.read_bytes())
        accepted=[];paid=[]
        for family in ("unstressed articles and numerals","distribution and per-unit selection","explicit single-item nouns or adjectives"):
            tag=sha256(family.encode()).hexdigest()[:8]
            author,res=call(directory,tag+"-author","Produce four pairs of English determiner phrases. The first must explicitly refer to ONE of several kites; the second to ALL the kites together. Each entry is the words that go before the noun 'kite' or 'kites', without that noun. Keep it short and grammatical in 'What is the price of ...?'. The two categories must have different numerical consequences.",
                            family,obj({k:obj({"single":STRING,"group":STRING}) for k in ("a","b","c","d")}))
            for pair in res.values():
                a,b=[str(pair[x]).lower().strip() for x in ("single","group")]
                if a==b or not all(re.fullmatch(r"[a-z]+(?: [a-z]+){0,3}",s) for s in (a,b)):continue
                name="pair-"+sha256((a+"|"+b).encode()).hexdigest()[:12]
                witness=[author]
                for i,(expr,noun,n,total,wanted) in enumerate(((a,"kite",3,21,7),(a,"kite",5,65,13),(b,"kites",3,21,21),(b,"kites",5,65,65))):
                    rid,ans=call(directory,name+"-"+str(i),"Solve the exact requested price in dollars. If the request is grammatically incoherent or its quantity is unspecified, return -1. Do not guess the intended number.",
                                f"All the kites cost the same. I bought {n} kites for a total of {total} dollars. What is the price of {expr} {noun}?",obj(dict(dollars={"type":"integer"})))
                    witness.append(rid)
                    if ans['dollars']!=wanted:break
                else:
                    if not any(r['individual']==a and r['collective']==b for r in accepted):
                        accepted.append(dict(individual=a,collective=b,evidence=witness))
        ref,labels=call(directory,"properties","List four simple common English nouns or verbs that refer to the monetary amount a shopper pays for a single item, excluding its weight, quantity or a unit of measurement. Give a single word per field.",
                     "Varied terminology used in ordinary price questions.",obj({k:STRING for k in ("a","b","c","d")}))
        for word in sorted({str(v).lower().strip() for v in labels.values()}):
            if not re.fullmatch('[a-z]{2,15}',word):continue
            evidence=[ref]
            for i,(n,v,w) in enumerate(((5,9,3),(8,4,6))):
                rid,a=call(directory,"property-"+word+str(i),"Select the measurement named by the supplied English term in its ordinary shopping sense. Return the measurement's NUMBER as printed, or -1 if none matches the term.",
                    f"{n} identical widgets weigh {w} ounces apiece and retail for {v} dollars apiece. The requested property of one widget is '{word}'.",obj(dict(value={"type":"integer"})))
                evidence.append(rid)
                if a['value']!=v:break
            else:paid.append(dict(term=word,evidence=evidence))
        result=dict(selectors=accepted,properties=paid);_save(target,result);return result
