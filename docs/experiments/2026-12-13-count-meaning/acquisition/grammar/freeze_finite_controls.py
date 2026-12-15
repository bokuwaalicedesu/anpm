from pathlib import Path
import json
d=Path(__file__).resolve().parent
p=json.loads((d.parents[1]/'evaluation/panel.json').read_bytes())['rows']
q=next(x['prompt'] for x in p if x['id']=='J12')
rows=[]
for a,b,truth in [('four-character','three-character',[2,3]),('A or B','X or Z',[2,4]),('A or B','A or A',None),('A or B','a third choice',None),
 ('every character','some character',None),('every character','every message',None),('repeats are allowed','repeats are disallowed',None),
 ('repeats are allowed','repeats are allowed only once',None),('different message','different character',None),('different message','identical message',None),
 ('changing the order','seeing the order',None),('the display show','at least one display show',None)]:
 assert a in q;rows.append({'id':f'T{len(rows)+1:02}','q':q.replace(a,b),'expected':truth})
(d/'finite-controls.json').write_text(json.dumps(rows,indent=2)+'\n')
