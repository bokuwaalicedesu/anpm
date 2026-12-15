"""Check attribution across program-only, trained and prior controls for every frozen request."""
from pathlib import Path
import json
from grade import D,load,save,rows,signature
def main():
    results={}
    for label in ('target','controls','basis-controls','fresh','name-swaps','regression','prior','adverse','swaps','historical'):
        arms={a:rows(a,label) for a in ('before','no-lesson','after')}
        changed=[]; learned=[]; altered=[]; impl=[]
        for a,b,c in zip(*arms.values(),strict=True):
            id=a['case']['id']
            if signature(a)!=signature(b):changed.append(dict(id=id,old=signature(a),new=signature(b)))
            if b['status']=='deferred' and c['status']=='local':learned.append(id)
            if b['status']=='local' and signature(b)!=signature(c):altered.append(id)
            t=next((x['details'] for x in c['stages'] if x['name']=='event_scope'),{})
            if t:
                info={k:v for k,v in t.items() if any(w in k for w in ('backend','native','library','engine','execution_language'))}
                if info:impl.append(dict(id=id,fields=info))
        results[label]=dict(total=len(arms['before']),code_only_changes=changed,new_local=learned,altered_local=altered,backend_evidence=impl)
    save(D/'attribution.json',results)
    print({p:(len(r['code_only_changes']),len(r['new_local']),len(r['altered_local'])) for p,r in results.items()})
if __name__=='__main__':main()
