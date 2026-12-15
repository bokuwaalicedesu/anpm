"""Decompose an already scored arm; record teaching-relevant categories without feeding test wording back."""
from collections import Counter
from pathlib import Path
import argparse,json,sys
h=Path(__file__).resolve().parent;sys.path.insert(0,str(h.parents[3]/'scripts'))
from moc_purchase_roles import _latest,decode,tokens,_chunks
from moc_ram import RamAdmissions
p=argparse.ArgumentParser();p.add_argument('arm');p.add_argument('cohort');a=p.parse_args()
f=h/a.cohort
run=json.loads((f/(a.arm+'.json')).read_bytes());cases=json.loads((f/'panel.json').read_bytes())
store=RamAdmissions(Path(run['store']));reader=decode(_latest(store)[1]);rows=[]
# Abstract functions of clauses assigned before any qualification attempt on this cohort.
categories=[
 ['purchased quantities and known price','complete total','target unit-price question'],
 ['purchased quantities and complete total','known unit price','target unit-price request'],
 ['purchased quantities and complete total','known unit price','target unit-price question'],
 ['purchased quantities and complete total','known unit price','target unit-price question'],
 ['one quantity and its known price','target quantity','complete total','target unit-price question'],
 ['purchased quantities and complete total','known unit price plus target request'],
 ['purchased quantities and complete total','known unit price','target unit-price request'],
 ['purchased quantities and complete total','known unit price','target unit-price question']]
for c,r in zip(cases,run['rows'],strict=True):
 text=c['prompt'];parts=_chunks(tokens(text))
 clauses=[reader.parse_sentence(seg,ask,text) for seg,ask in parts]
 base_widths=[len(c) for c in clauses]
 if not all(clauses) and reader.chart:
  clauses=[c or reader.chart.parse(seg,ask,text) for c,(seg,ask) in zip(clauses,parts,strict=True)]
 widths=[len(c) for c in clauses]
 cats=categories[c['ordinal']-1] if a.cohort=='fresh' and c['policy']=='compute unknown unit price' else []
 if cats:assert len(cats)==len(widths),(c['id'],len(cats),len(widths))
 rows.append(dict(id=c.get('id',str(c['ordinal'])),status=r['status'],variant=r['variant'],clauses=len(parts),
      partial_matches=widths,whole_clause_matches=base_widths,unmatched=[cats[i] if cats else 'clause '+str(i+1) for i,n in enumerate(widths) if n==0],
      result='complete source reading' if reader.read(text) else 'missing clause' if 0 in widths else 'incompatible or ambiguous role assembly'))
(f/(a.arm+'-diagnostic.json')).write_text(json.dumps(rows,indent=2)+'\n')
if a.cohort=='fresh':
 pos=[r for r in rows if r['id'].startswith('P')]
 print('All',Counter(r['result'] for r in pos),'clauses',sum(r['clauses'] for r in pos),'unmatched',Counter(v for r in pos for v in r['unmatched']))
 print('Rows with at least one matching component:',sum(any(r['partial_matches']) for r in pos))
