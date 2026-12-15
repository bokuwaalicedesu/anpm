"""Audit already opened observational sources without using any of them as teaching text."""
import sys,json
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_tiles import latest,load_reader,canonical,tokens
from moc_admission import ram_admission_store
from moc_router_cycle import _save
from moc_count_operand_relations import rank,train
from moc_count_scope_teacher import reviewed_rows
s=ram_admission_store();n,p=latest(s);r=load_reader(p[1]);roles=train(reviewed_rows(s))
rows=json.loads((d.parents[1]/'evaluation/panel.json').read_bytes())['rows'];result=[]
for item in rows:
 if not item['id'].startswith(('J','V')):continue
 q=item['prompt'];ws=canonical(tokens(q));known=[];covered=set()
 for pat,props,sid in r.claims:
    for i in range(len(ws)-len(pat)+1):
     if all((b.startswith('#') if a in ('$s','$c') else b in r.head[a] if a in r.head else a==b) for a,b in zip(pat,ws[i:i+len(pat)])):
      known.append((i,i+len(pat),props));covered.update(range(i,i+len(pat)))
 role=rank(roles,q);read=r.read(q)
 result.append(dict(id=item['id'],q=q,full=bool(read),guaranteed_clauses=known,uncovered=[w for i,w in enumerate(ws) if i not in covered],
                    primary_roles=[role[0].choices,role[0].slots] if role else None))
_save(d/'observational-structure.json',result)
print([(r['id'],len(r['guaranteed_clauses']),len(r['uncovered']),r['primary_roles']) for r in result[:12]])
