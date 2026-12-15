import sys,json,os,re
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[2]/'scripts'))
from moc_receipt_role_teacher import call,obj,STRING,money,_save,observation,ground,check_relationships
from moc_connected_teacher import request_teacher
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
for f in (d/'work').glob('*/referent-review.json'):
 root=f.parent/'scope-contrast';root.mkdir(exist_ok=True);o=json.loads((f.parent/'observations.json').read_bytes())
 prior=json.loads((f.parent/'clarification/propose.json').read_bytes())['native']['structured']
 q=o['prompt'];amount=o['ports']['total'];initial,rest=q.split('. ',1)
 # Retain only the teacher's own single factual clause that binds the sum.
 pos=[x.strip(' .') for x in re.split('[;]',prior['merchandise']) if amount in x and not any(re.search(r'\b'+re.escape(v)+r'\b',x,re.I) for k,v in o['ports'].items() if k in ('known_quantity','unknown_quantity'))]
 if len(pos)!=1:raise ValueError('Could not isolate a single teacher-supplied total-price clause.')
 au,n=call(root,'fee-only','Write a single short English sentence, under 12 words. State explicitly that the given sum covers ONLY the shipping fee and does not cover any merchandise. Use the exact dollar amount. Do not include any product names.',amount,obj({'sentence':STRING}))
 minus=n['sentence']
 if amount not in minus or len(minus.split())>22:raise ValueError('Incomplete or overlong contrasting fee wording.')
 texts={'included':pos[0].capitalize()+'. '+rest,'excluded':minus.rstrip('.')+'. '+rest}
 # The named source goal and all numeric item facts must be unchanged.
 refs={}
 for mode,text in texts.items():
    case=root/mode;obs=observation(case,text);refs[mode]=obs;print(mode,obs['cents'],flush=True)
    if mode=='included' and obs['cents'] is not None:
        row=ground(obs);_save(case/'grounded.json',row)
        check_relationships(row,case)
 for k,total in enumerate((58,64)):
    q1=texts['excluded']+' Additional information: the total price of the merchandise alone is $'+str(total)+'. What did one notebook cost?'
    rid,v=money(root,'supplying-missing-'+str(k),q1);_save(root/('missing-'+str(k)+'.json'),dict(id=rid,prompt=q1,cents=v,expected=500+100*k))
 summary=dict(author=au,clarify=prior['clarify'],positive=texts['included'],negative=texts['excluded'],results={k:v['cents'] for k,v in refs.items()})
 _save(root/'summary.json',summary);print(summary,flush=True)
