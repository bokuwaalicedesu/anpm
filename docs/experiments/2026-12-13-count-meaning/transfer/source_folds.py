"""Group by source question so every generated variant of it is absent from its training fold."""
from develop import data
from moc_count_meaning import build, Predicates
from moc_count_operand_context import build as operands,predict
from pathlib import Path
from collections import defaultdict
from hashlib import sha256
import json
D=Path(__file__).resolve().parent
def run():
    rows,hints,lex,cases=data()
    groups=defaultdict(list)
    for r in rows:
        g=r.get('source_group') or sha256(r['prompt'].encode()).hexdigest()
        groups[g].append(r)
    ans=[]
    for group,held in groups.items():
        pos=[r for r in held if r['qualified']]
        if not pos:continue
        ss=[r for other,v in groups.items() if other!=group for r in v]
        subject=Predicates(build(ss,hints,lex)); op=operands(ss)
        for r in pos:
            text=r['prompt']; proposal=predict(op,text)
            dims,why=subject.inspect(text,proposal)
            correct=dims and (dims.choices,dims.slots)==tuple(r['annotation'][k] for k in ('choices','slots'))
            ans.append(dict(group=group,prompt=text,hit=bool(dims),correct=bool(correct),stop=why.get('stop')))
    print('fold groups',len(groups),'positives',len(ans),'hits',sum(a['hit'] for a in ans),'correct',sum(a['correct'] for a in ans))
    (D/'folds.json').write_text(json.dumps(ans,indent=2)+'\n')
if __name__=='__main__':run()
