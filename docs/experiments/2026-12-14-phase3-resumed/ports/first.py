"""Ask the teacher to qualify an uncovered two-input surface form for a typed graph."""
from hashlib import sha256
import re

from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id, remember
from moc_count_guard_language import STRING,call,obj
from moc_discrete_teacher import identify,outcomes
from moc_router_cycle import _save,_lock

VERSION="typed-two-port.v1"

def propose(folder,q,money):
    if not money:return identify(folder,q)
    return call(folder,"identify",
        "Identify the problem. BOTH means there are just two distinct objects. One exact price is given. "
        "The other costs exactly a given multiplier times that price. The question asks "
        "for the sum for one of each. Quantity of identical copies, a comparison asking for the difference, "
        "additional conditions or any uncertainty require OTHER. Give the exact known price in dollars then the "
        "multiplier as bare numerical strings.",
        q,obj({"task":{"type":"string","enum":["BOTH","OTHER"]},"first":STRING,"second":STRING}))

def directory(store,q):
    return store.path/VERSION/contract_id(teacher_configuration())/sha256(q.encode()).hexdigest()

def contrast(family):
    # Include a semantic near miss so a constant 'compatible' classifier cannot pass.
    return {
      'multiple':'Give the largest multiple of 8 less than or equal to 32.',
      'power_digit':'Which digit occupies the tens column of 8 raised to 5?',
      'BOTH':'One item costs $11. A second costs 5 times as much. How much will the second alone cost?',
    }[family]

def exercise(folder,family,q,slots):
    from moc_two_port_frames import parse,replace
    exercises = {
        # Change the two ports independently. Include equality and an odd output.
        'multiple':[(4,20),(7,20),(7,25)],
        'power_digit':[(3,6),(7,6),(7,3)],
        'BOTH':[(23,4),(31,4),(31,2)],
    }[family]
    proofs=[]
    for i,(a,b) in enumerate(exercises):
        changed=replace(q,slots,(a,b))
        assert parse(changed)[0]==parse(q)[0]
        uid,row=call(folder,"calculation-"+str(i),
                 "Solve this new problem. Return only the integer answer in the requested units or -1 if unclear.",
                 changed,obj(dict(answer={"type":"integer"})))
        if family=='BOTH':
            predictions=dict(BOTH=a+a*b,second=a*b,difference=a*b-a,first=a,add=a+b,extra=a*(b+2),reversed=b*(a+1))
        else:
            predictions=outcomes(family,a,b)
        proofs.append(dict(question=changed,predictions=predictions,observed=row["answer"],uid=uid))
    ok=set.intersection(*[{k for k,v in p["predictions"].items() if v==p["observed"]} for p in proofs])
    if ok!={family}:
        raise ValueError("Interventions did not distinguish the requested result.")
    opposite=folder/"contrast"
    opposite.mkdir(exist_ok=True)
    cid,verdict=propose(opposite,contrast(family),family=="BOTH")
    if verdict["task"]!="OTHER":
        raise ValueError("Teacher failed the different-result contrast.")
    return dict(checks=proofs,contrast=cid)
