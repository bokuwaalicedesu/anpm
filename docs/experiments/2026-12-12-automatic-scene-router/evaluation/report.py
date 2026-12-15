"""Summarize frozen public-route observations without prompting the teacher or rendering again."""
from pathlib import Path
from collections import Counter
from hashlib import sha256
import json

from exercise import HERE,STUDY,read,write

root=STUDY/'runs/binary-cycle'
store=root/'store/router-teaching-v1'
scene_cases=read(HERE/'panel.json')['cases']
text_cases=read(HERE/'text-panel.json')['cases']
rows=[]
for side,panel in [('scene',scene_cases),('text',text_cases)]:
    before=read(STUDY/f'runs/{side}-before/verified.json')
    after=read(STUDY/f'runs/{side}-after/verified.json')
    for prompt,b,a in zip(panel,before,after,strict=True):
        entry=dict(domain=side,id=prompt[0],prompt=prompt[1],before_pass=b['pass'],after_pass=a['pass'])
        if side=='scene':
            entry.update(expected=a['expected'],before=b['actual'],after=a['actual'],
                         original_graph=a['route_correct'] if a['actual']=='local' else None,route_ms=a['ms'],
                         render_ms=a.get('render_ms'),png=a.get('png'),graph=a['graph'],positions=a['positions'])
        else:
            entry.update(expected=a['expected'],before=b['run']['route'],after=a['run']['route'],answer=a['run']['answer'],
                         route_ms=a['run']['elapsed_ms'],positions=[a['run']['prompt_rows'],a['run']['decode_rows']],
                         boundary_calls=a['teacher_attempts'],binding=a['run'].get('router_binding'))
        rows.append(entry)
journal=[]
for f in sorted((store/'done').glob('*.json')):
    r=read(f)
    journal.append({k:r.get(k) for k in ('id','request_id','teacher_id','kind','prompt','decision','reason','proposed_domain','classification','generation','prompt_positions','decode_positions','teacher_finish')} |
                   {'nominations':[{k:v.get(k) for k in ('label','request_id','prompt_positions','decode_positions','elapsed_ms')} for v in r.get('probes',[])]})
p=store/'model.bin'
write(HERE/'results.json',{'schema':1,'frozen_inputs':(HERE/'frozen.sha256').read_text().splitlines(),
     'state':{'file':'runs/binary-cycle/store/router-teaching-v1/model.bin','bytes':p.stat().st_size,'sha256':sha256(p.read_bytes()).hexdigest(),
     'final_event':read(root/'cycle.json')['events'][-1]},'rows':rows,'teacher_jobs':journal})
for r in journal:print(r['prompt'][:35],r['decision'],[v['label'] for v in r['nominations']])
