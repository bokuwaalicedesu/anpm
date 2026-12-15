"""Observe which original release guard returned, without supplying any held-out words to training."""
from collections import Counter
from hashlib import sha256
import json,linecache,sys
from pathlib import Path
from moc_count_math_language import decode,key,FiniteLanguage
from moc_count_relational_store import latest,_unpack
from moc_ram import RamAdmissions
h=Path(__file__).resolve().parent;arm='constructor'
digest_map=dict(x.split('  ',1)[::-1] for x in (h/(arm+'-installed.tsv')).read_text().splitlines())
assert sha256(Path('scripts/moc_count_math_language.py').read_bytes()).hexdigest()==digest_map['scripts/moc_count_math_language.py']
for sub in ['textbook','everyday','short-stories']:
 data=json.loads((h/sub/(arm+'.json')).read_bytes());s=RamAdmissions(Path(data['snapshot']));model=decode(s.lookup_execution(key())['program'][1])
 rel=_unpack(latest(s)[1][2]);out=[]
 for c in json.loads((h/sub/'panel.json').read_bytes())['rows']:
  captured={}
  def monitor(frame,event,val):
   if frame.f_code is FiniteLanguage.read.__code__ and event=='return':
    lc=frame.f_locals
    captured.update(line=frame.f_lineno,condition=linecache.getline(frame.f_code.co_filename,frame.f_lineno).strip(),
      explicit_number_candidates=len(lc.get('ns',[])),head_match_count=len(lc.get('heads',[])) if 'heads' in lc else None,
      found_width=lc.get('width') is not None,found_alphabet_size=lc.get('size') is not None,recognized_result=lc.get('goals'),
      certified=val is not None)
   return monitor
  sys.settrace(monitor)
  try:model.read(c['prompt'])
  finally:sys.settrace(None)
  _,why=rel.read(c['prompt'])
  out.append(dict(id=c['id'],policy=c['policy'],constructor=captured,semantic_stop=why.get('stop')))
 (h/sub/'constructor-stops.json').write_text(json.dumps(out,indent=2)+'\n')
 print(sub,Counter((r['constructor']['condition'],r['constructor']['found_width'],r['constructor']['found_alphabet_size']) for r in out if r['policy']=='count'))
