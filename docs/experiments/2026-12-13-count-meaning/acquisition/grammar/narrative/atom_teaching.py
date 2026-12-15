"""Isolate confirmed clauses and teach two signed probes before sharing their logical node."""
import os,json,sys,re
from pathlib import Path
from hashlib import sha256
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[5]/'scripts'))
from moc_count_guard_language import call,obj
from moc_count_scope_teacher import reviewed_rows
from moc_admission import ram_admission_store
from moc_router_cycle import _save
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
terms={}
for r in reviewed_rows(ram_admission_store()):
 if not r.get('qualified'):continue
 a=r['annotation']
 for field in ('independent_reuse','ordered'):
    expr=a.get(field+'_evidence','').strip().rstrip('.?!,')
    if not 3<=len(expr.split())<=12 or expr.casefold() not in r["prompt"].casefold():continue
    terms.setdefault(field,{})[expr]=r['label_id']
for p in sorted((d/'authored').glob('*/reviewed.json')):
 r=json.loads(p.read_bytes())
 if not r['qualified']:continue
 uid=r['checks'][0]['id']
 for text in re.split(r'\s*(?:[.,?!]|\band\b|\bbut\b)\s*',r['free'],flags=re.I):
    if re.search(r'\bsame .+ \b(?:can|may)\b',text,re.I):terms['independent_reuse'][text]=uid
    if re.search(r'\border\b',text,re.I):terms['ordered'][text]=uid
probes={
'independent_reuse': [('Suppose there are enough places. Under just the quoted rule, can the *same value* be chosen again after it has appeared already? If the sentence does not establish this permission answer false.','permitted',True),
('Does the quoted rule establish a finite-use upper bound (for example "at most once" or "at most twice"), require different alternatives or exclude immediate repetitions? Answer true whenever such a limitation is present.','restricted',False)],
'ordered':[('In the stated counting convention, must exchanging the first and last unequal entries change the identity of a result? Answer false if unstated.','distinguishes',True),
('According to the quoted sentence would the two arrangements A-B-A and A-A-B *always count as a single outcome merely because they contain the same values*? Answer true if so.','same',False)]}
out={}
base=d/'atoms';base.mkdir(exist_ok=True)
for kind,data in terms.items():
 for q,source in sorted(data.items()):
    if len(q)>140 or not q:continue
    sig=sha256((kind+q).encode()).hexdigest()[:20]; checks=[]
    for idx,(instruction,field,truth) in enumerate(probes[kind]):
        id,outcome=call(base,sig+'-'+str(idx),'Decide from the statement itself.',instruction+'\nStatement: '+q,obj({field:{'type':'boolean'}}))
        checks.append(dict(teacher=id,expected=truth,got=outcome[field]))
    out.setdefault(kind,[]).append(dict(phrase=q,source=source,checks=checks,admitted=all(c['expected']==c['got'] for c in checks)))
    _save(d/'atoms.json',out)
print({k:sum(r['admitted'] for r in a) for k,a in out.items()},flush=True)
