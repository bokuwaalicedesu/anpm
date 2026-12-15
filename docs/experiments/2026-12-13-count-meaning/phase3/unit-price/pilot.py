"""Isolated directed lesson from one visible equation, metered probes and untouched numeric perturbations."""
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from time import perf_counter
import json,os,re,sys,tempfile
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[3]/'scripts'))
from moc_count_guard_language import call,obj,STRING
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
from moc_ram import RamAdmissions
from lift import alternatives,run,encode,evaluate,rebind,quantities

assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
source=json.loads((d.parent/'113-120/batch/row-117.json').read_bytes())
receipt=source['native_request'];question=source['prompt']
stem="Determine the missing individual item's price. Return it in whole cents, or -1 if ambiguous or not exactly expressible in whole cents. For example, $1.23 would be 123 cents."
types=obj({'cents':{'type':'integer'}})
folder=d/'native';folder.mkdir(exist_ok=True)
# These are controlled substitutions on the original training question. The
# independently written corpus stream and its fresh panel are never loaded.
witnesses=[([21,35,'7.50',525],'training'),([35,28,'7.50','612.50'],'training'),
           ([12,8,'4.25',113],'check'),([12,8,'4.50',120],'check'),([2,3,'9.25','45.50'],'check')]
history=[]
for i,(nums,split) in enumerate(witnesses):
    q=rebind(question,nums)
    from worked import money
    uid,observed=money(folder,'changed-'+str(i),q);x={'cents':observed}
    history.append(dict(stage=split,id=uid,prompt=q,inputs=nums,cents=x['cents']))
    _save(d/'interventions.json',history);print(i,split,x,flush=True)

fields={'known_quantity':STRING,'missing_quantity':STRING}
qa='Quote the EXACT quantity and item name for the books whose UNIT PRICE IS GIVEN, and separately the exact quantity and item name for the books whose UNIT PRICE IS UNKNOWN. Copy each as one exact contiguous phrase from the question, including the quantity. Return no explanation.'
uid1,a=call(folder,'source-roles',qa,question,obj(fields))
qb='Read this as two products in a receipt equation. In the term multiplying x, quote the exact quantity and its item from the story. In the term multiplying the known unit price, quote the corresponding exact quantity and its item. Do not infer roles from which item occurs first.'
uid2,b=call(folder,'independent-terms',qb,question,obj({'times_unknown':STRING,'times_known':STRING}))
def quote(phrase):
    if not isinstance(phrase,str) or not phrase or question.count(phrase)!=1:return None
    start=question.index(phrase);end=start+len(phrase)
    candidates=[i for i,p in enumerate(quantities(question)) if start<=p['start']<p['end']<=end]
    return candidates[0] if len(candidates)==1 and re.search(r'\d\s+\w+',phrase) else None
known,missing=quote(a['known_quantity']),quote(a['missing_quantity'])
roles_ok=(known is not None and missing is not None and known!=missing and
          (known,missing)==(quote(b['times_known']),quote(b['times_unknown'])))
roles=dict(probes=[uid1,uid2],first=a,second=b,slots=dict(known=known,missing=missing),agreed=roles_ok)
_save(d/'source-grounding.json',roles);print(roles,flush=True)
match=re.search(r'\$([a-z])\b',question)
if not match:raise ValueError('Missing named currency variable')
cands=alternatives(source['answer'],question,match[1])
meters=[]
for i,(nums,split) in enumerate(witnesses):
    eligible=[g for g in cands if (v:=evaluate(g,nums))*100==history[i]['cents']]
    meters.append(dict(split=split,retained=[encode(t).hex() for t in eligible]));cands=eligible
    if i==1 and len(cands)!=1:break
plan=None;result='withheld'
if len(cands)==1 and roles_ok and len(meters)==len(witnesses):
    graph=cands[0];pack=encode(graph)
    # The external source role quotes agree with the exact dependency
    # signs of the lifted tree. Increasing a known quantity lowers the
    # inferred unit price and increasing an unknown quantity rescales it.
    xs=[Fraction(p['value']) for p in quantities(question)];base=evaluate(graph,xs)
    def shifted(k):
        arr=list(xs);arr[k]+=1;return evaluate(graph,arr)
    if base<=0 or shifted(known)>=base or shifted(missing)*(xs[missing]+1)!=base*xs[missing]:raise ValueError("Typed roles inconsistent with graph")
    schema=['<port '+str(j)+'>' for j in range(len(xs))];mask=rebind(question,schema)
    signature=sha256(mask.encode()).hexdigest()
    contract={'domain':'source_numeric_equation','operation':'evaluate_verified_linear_unknown','source_language':signature}
    # This pilot's personal store is sandboxed from the delivery store.
    store=RamAdmissions(d/'isolated-store')
    store.admit(contract,['one_variable_equation.v1',pack.hex()],dict(teacher_request_id=receipt,checks=[x['id'] for x in history]+[uid1,uid2],proof='Original visible equation, distinct-role binding checks, held-out exact cents.'))
    def serve(q):
        qslots=quantities(q)
        if len(qslots)!=len(schema) or rebind(q,schema)!=mask:return None
        vals=[Fraction(v['value']) for v in qslots]
        if any(v<=0 for v in vals) or any(vals[i].denominator!=1 for i in (known,missing)):return None
        if any((v*100).denominator!=1 for v in vals):return None
        prog=store.lookup_execution(contract)['program']
        out=run(bytes.fromhex(prog[1]),vals);cents=out*100
        return int(cents) if out>=0 and cents.denominator==1 else None
    changed=rebind(question,[12,8,'4.25',113])
    controls=[changed.replace('and 8 geography','and geography'),changed.replace('The amount','Including a handling fee, the amount'),rebind(question,[12,0,'4.25',113]),rebind(question,[48,8,'4.25',113]),rebind(question,[1,3,'2.00',10]),rebind(question,['12.5',8,'4.00',114])]
    tests=[]
    for label,q,want in [('source',question,1050),*[(z['stage'],z['prompt'],z['cents']) for z in history],*[('guard',q,None) for q in controls]]:
        start=perf_counter();observed=serve(q);tests.append(dict(case=label,prompt=q,expected=want,got=observed,ms=(perf_counter()-start)*1000))
    if not all(t['expected']==t['got'] for t in tests):raise ValueError('Offline local validation failure.')
    plan=dict(packed_bytes=len(pack),program=pack.hex(),contract=contract,tests=tests);result='admitted_isolated'
report=dict(outcome=result,eligible_before=len(alternatives(source['answer'],question,match[1])),stages=meters,source_grounding=roles,plan=plan,
            note='Only the checked source wording skeleton can execute this isolated prototype; no crosstalk with Phase 3 serving or fresh tests.')
_save(d/'pilot.json',report);print(result,flush=True)
