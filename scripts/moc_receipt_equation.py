"""Admit a two-line receipt equation observed in the configured teacher's visible answer."""
from base64 import b85decode,b85encode
from fractions import Fraction
from hashlib import sha256
import json,re,zlib

from moc_count_guard_language import call,obj,STRING
from moc_receipt_algebra import alternatives,encode,quantities,rebind
from moc_receipt_observations import money
from moc_receipt_ports import compile_frame,interpret

VERSION="two-item-receipt-equation.v1"
NUMS=([21,35,"7.50",525],[35,28,"7.50","612.50"],[12,8,"4.25",113],[12,8,"4.50",120],[2,3,"9.25","45.50"])
ROLE_QUERY="Quote the EXACT quantity and item name for the books whose UNIT PRICE IS GIVEN, and separately the exact quantity and item name for the books whose UNIT PRICE IS UNKNOWN. Copy each as one exact contiguous phrase from the question, including the quantity. Return no explanation."
TERM_QUERY="Read this as two products in a receipt equation. In the term multiplying x, quote the exact quantity and its item from the story. In the term multiplying the known unit price, quote the corresponding exact quantity and its item. Do not infer roles from which item occurs first."


def contract(prompt):
    ports=quantities(prompt)
    if len(ports)!=4:return
    prefix=' '.join(prompt[:ports[0]['start']].casefold().split())
    return dict(domain="basic_economics",operation="solve_two_item_receipt",policy=VERSION,frame_prefix=sha256(prefix.encode()).hexdigest())


def applicable(item):
    q=item.get("prompt","")
    return (not item.get("image_present") and 20<=len(q)<=850 and
            item.get("teacher_finish") in ("eos","stop") and item.get("teacher_id") and
            len(re.findall(r"\$[a-z]\b",q,re.I))==1 and bool(re.search(r"\$\s*\d",q))
            and contract(q) is not None and bool(item.get("teacher_answer")))


def ground(folder,q,symbol):
    p=quantities(q)
    # Retain the actual authored teacher protocol used by the initial study;
    # use a domain-neutral request when the source did not use this language.
    q1=ROLE_QUERY if re.search(r'\btextbooks?\b',q,re.I) else ROLE_QUERY.replace("books","items")
    a1,a=call(folder,"source-roles",q1,q,obj({"known_quantity":STRING,"missing_quantity":STRING}))
    a2,b=call(folder,"independent-terms",TERM_QUERY.replace("multiplying x","multiplying "+symbol),q,obj({"times_unknown":STRING,"times_known":STRING}))
    def locate(phrase):
        if not isinstance(phrase,str) or not phrase or q.count(phrase)!=1:return
        i=q.index(phrase);nums=[j for j,n in enumerate(p) if i<=n["start"]<n["end"]<=i+len(phrase)]
        if len(nums)==1 and re.search(r'\d\s+\w+',phrase):return nums[0]
    k,u=locate(a["known_quantity"]),locate(a["missing_quantity"])
    known_price=[j for j,x in enumerate(p) if q[:x["start"]].rstrip().endswith('$')]
    if (k is None or u is None or k==u or len(known_price)!=1 or known_price[0] in (k,u)
        or (k,u)!=(locate(b['times_known']),locate(b['times_unknown']))):return
    remaining=set(range(4))-{k,u,known_price[0]};t=remaining.pop()
    return dict(first=a,second=b,slots=dict(known=k,missing=u),agreed=True,probes=[a1,a2]),[k,u,known_price[0],t]


def handle(q,store,run,stage,decision):
    if not isinstance(q,str) or len(q)>850 or '$' not in q:return False
    if (hasattr(store, "path")
            and (not hasattr(store, "measure") or store.measure().get("pending_records", 0) == 0)):
        import ctypes as _C
        from moc_native_purchase import lib as _pur_lib, take_json
        out = _C.c_void_p()
        rc = _pur_lib().anpm_receipt_equation_serve(
            str(store.path).encode("utf-8"), q.encode("utf-8"), _C.byref(out)
        )
        if rc == 0:
            return False
        if rc == 1:
            d = take_json(out)
            run.update(
                route="moc",
                accepted=True,
                variant="learned_two_item_receipt",
                answer=d["answer"],
                prompt_rows=0,
                decode_rows=0,
                program=d["program"],
                contract_id=d["contract_id"],
            )
            dec = d["decision"]
            decision(dec["kind"], dec["summary"], dec["status"],
                     contract=dec["contract"], receipt_contract_id=dec["receipt_contract_id"])
            st = d["stage"]
            stage(st["name"], st["summary"], st["status"], st["details"])
            return True
    key=contract(q)
    if not key:return False
    rec=store.lookup_execution(key) or {};program=rec.get('program',[])
    if len(program)!=2 or program[0]!=VERSION:return False
    decoded=zlib.decompressobj()
    raw=decoded.decompress(b85decode(program[1]),8192)
    if not decoded.eof or decoded.unused_data or decoded.unconsumed_tail:return False
    frame=json.loads(raw)
    cents=interpret(frame,q)
    if cents is None:return False
    from moc_context_links import contract_id
    amount=f"${cents//100}.{cents%100:02d}"
    run.update(route='moc',accepted=True,variant='learned_two_item_receipt',answer=amount,
               prompt_rows=0,decode_rows=0,program=[VERSION,frame['program']],contract_id=contract_id(key))
    decision('hit','Bind both item quantities and recover the missing price','ok',contract=key,receipt_contract_id=contract_id(key))
    stage('receipt_equation','Evaluate the learned receipt equation','ok',dict(postfix=frame['program'],cents=cents,requested_result='unknown unit price'))
    return True


def qualify(item,store,vote):
    if not applicable(item):return None
    from moc_connected_teacher import teacher_configuration
    from moc_context_links import contract_id
    q=item['prompt'];sym=re.search(r'\$([a-z])\b',q,re.I)[1]
    source=item["teacher_answer"];candidates=alternatives(source,q,sym)
    if not candidates:return None
    if re.search(r"\b(?:discount|tax|taxes|fee|fees|shipping|credit|rebate|refund|deposit|except|coupon|approximate|roughly|average)\b",q,re.I):return None
    key=contract(q);previous=store.lookup_execution(key)
    if previous:
        return None  # A previous reader may have declined a differently scoped question.
    withheld=lambda why:dict(decision='withheld',proposed_domain=vote,rules=[],reason=why)
    identity=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
    folder=store.path/'receipt-equation-evidence'/identity/sha256(q.encode()).hexdigest()
    folder.mkdir(parents=True,exist_ok=True)
    rel=ground(folder,q,sym)
    if not rel:return withheld('The two independent item and quantity bindings disagreed.')
    evidence,slots=rel;k,u,p,t=slots
    # The two products must sum to the supplied order total. Numeric fitting
    # alone would leave the equal-quantity roles indistinguishable.
    def authorized(tree):
        return (tree[0]=='divide' and tree[2]==(f'v{u}',) and tree[1][0]=='subtract'
                and tree[1][1]==(f'v{t}',) and tree[1][2][0]=='multiply'
                and set(tree[1][2][1:])=={(f'v{k}',),(f'v{p}',)})
    if len([x for x in candidates if authorized(x)])!=1:return withheld('The visible equation does not prove a two-line total.')
    from moc_receipt_algebra import evaluate
    receipts=list(evidence['probes'])
    for i,ns in enumerate(NUMS):
        vs=[None]*4
        for j,n in zip(slots,ns):vs[j]=n
        altered=rebind(q,vs);uid,num=money(folder,'changed-'+str(i),altered)
        receipts.append(uid);candidates=[tree for tree in candidates if evaluate(tree,vs)*100==num]
        if not candidates or (i==1 and len(candidates)!=1):return withheld('An independently worked price or operand-order check failed.')
    if not authorized(candidates[0]):return withheld('The observed numerical roles violate the source equation.')
    frame=compile_frame(q,evidence,encode(candidates[0]),sym)
    if not frame:return withheld('Item co-references could not bind the complete utterance.')
    xs=[Fraction(n["value"]) for n in quantities(q)];expected=evaluate(candidates[0],xs)*100
    if expected.denominator!=1 or interpret(frame,q)!=int(expected):return withheld('The source is outside the exact-cent contract.')
    claims=re.findall(r"\$\s*(\d+(?:\.\d+)?)",source.rsplit("\n",1)[-1])
    if not claims or any(Fraction(value)*100!=expected for value in claims):
        return withheld('The final visible monetary claim disagrees with the inferred source equation.')
    # Published programs require a separate signed full-request language panel.
    # Staging can acquire evidence without prematurely widening serving.
    from moc_receipt_language import qualify_frame
    language=qualify_frame(folder,q,frame,slots)
    if not language:return withheld('The complete request wording and changed named-item role were not independently verified.')
    frame,more=language;receipts.extend(more)
    payload=zlib.compress(json.dumps(frame,sort_keys=True,separators=(',',':')).encode(),9)
    store.admit(key,[VERSION,b85encode(payload).decode()],dict(teacher_request_id=item['teacher_id'],
        teacher_answer_sha256=sha256(source.encode()).hexdigest(),teacher_equation=candidates[0],
        proof='Grounded complete utterance, two products, opposing roles, signed program and exact-cent checks.',witnesses=receipts))
    return dict(decision='admitted',proposed_domain=vote,rules=[],contract_id=contract_id(key),reason='Two-item price equation and full request binding passed independent tests.',packed_program_bytes=len(encode(candidates[0])),frame_bytes=len(payload))
