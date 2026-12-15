"""Observe returned guards on scored inputs and export aggregate symbolic categories only."""
import json,sys,linecache
from collections import Counter
from pathlib import Path
from moc_ram import RamAdmissions
from moc_count_set_language import key,lookup,SetReader
h=Path(__file__).resolve().parent
for sub in ['textbook','everyday','final']:
 d=h/sub;run=json.loads((d/'named-standard.json').read_bytes());store=RamAdmissions(Path(run['snapshot']))
 rows=[]
 for c in json.loads((d/'panel.json').read_bytes())['rows']:
  obs={}
  def mon(f,e,v):
   if e=='return' and f.f_code is SetReader.read.__code__:
    a=f.f_locals
    obs.update(stop=linecache.getline(f.f_code.co_filename,f.f_lineno).strip() if v is None else 'count',
               heads=len(a.get('heads',())),widths=len(a.get('widths',())),menus=len(a.get('menus',())),part=a.get('part',''),
               return_line=f.f_lineno)
   return mon
  sys.settrace(mon)
  try:lookup(store,c['prompt'])
  finally:sys.settrace(None)
  rows.append(dict(id=c['id'],policy=c['policy'],result=obs))
 (d/'named-stops.json').write_text(json.dumps(rows,indent=2)+'\n')
 print(sub,Counter((x['result'].get('stop'),x['result'].get('widths'),x['result'].get('menus')) for x in rows if x['policy']=='count'))
