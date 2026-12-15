from argparse import ArgumentParser
import json
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_conversation import InventoryConversation

root=Path(__file__).parent
ap=ArgumentParser()
ap.add_argument('phase',choices=('teach','fresh','guard','conversation','transfer','reserve','personal','auto','scoped','refined','refine_guards','compose','personal_where'))
ap.add_argument('out',type=Path)
ap.add_argument('--personal-store',action='store_true')
args=ap.parse_args()
d=args.out
d.mkdir(parents=True,exist_ok=True)
store=ram_admission_store() if args.personal_store else ram_admission_store(d/'store')
p=json.loads((root/'panel.json').read_text())
session=InventoryConversation()
phase=args.phase
wanted={'fresh':[x[0] for x in p['fresh']],'auto':p['teach'][:1],'personal':p['teach'][:3]}
refinements=json.loads((root/'refinement-panel.json').read_text())
wanted.update(scoped=[c['prompt'] for c in json.loads((root/'reserve.json').read_text())['cases'][:3]],refined=[row[0] for row in refinements['fresh_after_remediation']],refine_guards=refinements['controls'],compose=[refinements['composition']],personal_where=['Where is RAM used?'])
if phase=='reserve':
    wanted['reserve']=json.loads((root/'reserve.json').read_text())['cases']
prompts=wanted[phase] if phase in wanted else p[phase]
rows=[]
for q in prompts:
    if phase=='guard':
        session=InventoryConversation()
    if phase=='reserve' and isinstance(q,dict):
        q=q['prompt']
    with patch('moc_client.native_control',side_effect=AssertionError('A learned positive contacted the teacher')) if phase in ('fresh','conversation','compose','refined') else __import__('contextlib').nullcontext():
        start=perf_counter()
        run=ask_moc(q,conversation=session,admissions_path=store,grounded=True,general_max_tokens=1400,save=False)
        ms=(perf_counter()-start)*1000
    rows.append(dict(wall_ms=ms,**{k:run.get(k) for k in ('prompt','route','elapsed_ms','answer','reason','admission','qualification','native','stages','foreground_teacher_calls','prompt_rows','decode_rows','conversation','concept_explanation')}))
    (d/(phase+'.json')).write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
    print(q,run['route'],run['admission']['decision'],round(ms,2),str(run['answer'])[:100],flush=True)
