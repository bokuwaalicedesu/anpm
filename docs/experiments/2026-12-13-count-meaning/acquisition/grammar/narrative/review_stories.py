"""Resolve conflicting override instructions by reversing the actual permission in its original clause."""
from pathlib import Path
from math import perm
import re,json,os,sys
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[5]/'scripts'))
from moc_count_guard_language import call,obj
from moc_router_cycle import _save
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
for folder in sorted((d/'authored').iterdir()):
 p=folder/'report.json'
 if not p.is_file():continue
 r=json.loads(p.read_bytes());q=r['free']
 if not len(r['checks'])==4 or any(v['actual']!=v['expected'] for v in r['checks'] if v['prompt']!=r['restricted']):continue
 reps=list(re.finditer(r'\b(?:the |a )?same [\w-]+ (can|may)\b|\b[\w-]+ (can|may) (?:(?:be )?\w+ )?(?:again|repeat|recur|reappear)\b',q,re.I))
 if len(reps)!=1:continue
 m=reps[0];span=m.span(1) if m[1] else m.span(2)
 anti=q[:span[0]]+('cannot' if q[slice(*span)].lower()=='can' else 'may not')+q[span[1]:]
 rid,out=call(folder,'minimal-opposite','Solve this problem literally. Give the integer count or -1 if the result cannot be determined.',anti,obj({'count':{'type':'integer'}}))
 expected=perm(r['choices'],r['slots']);good=out['count']==expected
 r.update(qualified=good,restricted=anti,checks=[v for v in r['checks'] if v['prompt']!=r['restricted']]+[dict(prompt=anti,id=rid,expected=expected,actual=out['count'])])
 _save(folder/'reviewed.json',r);print(folder.name,good,flush=True)
