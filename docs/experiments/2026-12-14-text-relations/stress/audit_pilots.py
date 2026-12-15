"""Audit teacher votes using independently labeled candidate questions and roles."""
import json
from collections import defaultdict
from common import D, save, digest

# Zero = receiver or winner. Direction = zero if that participant occurs last.
# Label positions in the two immutable source drafts, never serving code.
assets=D.parent/'teaching'
cases=[
    ("file","ff1a68967dbc665d9ea563444f12948d5b8bfa5220fdffb36d442ce0a57cc9e2",
     "c0a7c8fac6d6da8815f95553dd53fac0c52077ebd8e94016069b96db79e42c2d",
     {1,2,4,5,6,11,12,14,15,16,28,29,30,31,32,33,38,39},{4,8,9,10,11,12,13,14},{8,17,30,31}),
    ("contest","789d8b878834a237de9a889e775e4b75c5b7cbf988e62ebfdd34268f4c3047f7",
     "098f30d296ba7cdf8ccb7540cb81d6492136e96e3196d7e2e1e75c9ed4e62436",
     {1,2,5,6,7},{1,2,7},{4})]

def labels():
    results={}
    for domain,shab,shaq,qopp,eopp,ambiguous in cases:
        d=assets/f"{domain}-pilot.json"
        queries=assets/f"{domain}-pilot-queries.json"
        assert digest(d)==shab and digest(queries)==shaq
        data=json.loads(d.read_bytes())
        qbank={q:int(i in qopp) for i,q in enumerate(data["bank"]["qbank"])}
        ebank={e:int(i in eopp) for i,e in enumerate(data["bank"]["ebank"])}
        iffy=[q for i,q in enumerate(qbank) if i in ambiguous]
        trials=data["readings"]+json.loads(queries.read_bytes())
        totals=defaultdict(list)
        wrong=[]
        for r in trials:
            answer=int(qbank[r["q"]]==ebank[r["e"]])
            ok=answer==r["index"]
            if not ok:wrong.append(dict(**r,expected_index=answer))
            if r['q'] in data['bank']['anchors']:
                key='event: '+r['e']
            else:key='question: '+r['q']
            totals[key].append(ok)
        consistently_wrong=[k for k,v in totals.items() if len(v)>=4 and not any(v)]
        results[domain]=dict(questions=qbank,events=ebank,borderline_questions=iffy,attempts=len(trials),
                             disagreements=wrong,systematic_disagreements=consistently_wrong)
    return results

if __name__=="__main__":
    data=labels()
    for domain,item in data.items():
        print(domain,item["attempts"],len(item["disagreements"]),item["systematic_disagreements"])
        for x in item["disagreements"]:print(x['q'],x['e'],x['index'],x['expected_index'])
    p=D/"pilot-label-audit.json"
    if p.is_file():assert json.loads(p.read_bytes())==data
    else:save(p,data)
