"""Promote only after staging a full customer-route pass inside a network namespace."""
from pathlib import Path
import json,sys,re,os,socket,tempfile,shutil
from time import perf_counter
from collections import Counter
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[5]/'scripts'))
from moc_count_narratives import key,admit,read,variants
from moc_count_finite_relations import stored
from moc_count_scope_teacher import reviewed_rows
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from moc_client import ask_moc,TEACHER_BLOCKED
from moc_conversation import InventoryConversation
from moc_ram_guard import require_headroom
assert socket.if_nameindex()==[(1,'lo')] and os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET']
TEACHER_BLOCKED.set(True);os.environ.update(ANPM_TEACHER_ADAPTER='disconnected',ANPM_AUTO_SLEEP='off',ANPM_ROUTER_TEACHING='manual')
base=d.parents[2];profile=Path.home()/'.local/state/anpm/pathways'
guards=[v["prompt"] for v in json.loads((base/'verification/constraints/veto.json').read_bytes())]
guards.extend(v['prompt'] for fold,letter in [('','V'),('reserve/','Z')] for v in json.loads((base/('evaluation/'+fold+'panel.json')).read_bytes())['rows'] if v['id'].startswith(letter))
stories=[json.loads(f.read_bytes()) for f in sorted((d/'authored').glob('*/reviewed.json'))]
atoms=json.loads((d/'atoms.json').read_bytes())
rows=reviewed_rows(RamAdmissions(profile));cases=[];points=set()
for s in stories:
 if not s['qualified']:continue
 for i,c in enumerate(s['checks']):
    if c['prompt']==s['restricted']:expected=None;label='changed rule'
    else:expected=c['expected'];label='source' if c['prompt']==s['free'] else 'operand intervention'
    cases.append((label,c['prompt'],expected))
for q in guards:cases.append(('frozen restrictions',q,None))
def test(store):
 ans=[]
 for g,q,expect in cases:
    start=perf_counter();run=ask_moc(q,admissions_path=store,grounded=True,save=False,conversation=InventoryConversation())
    elapsed=(perf_counter()-start)*1000;answer=str(run.get('answer','')).strip()
    ok=answer==str(expect) if expect is not None else not answer.isdigit()
    ans.append(dict(group=g,q=q,expected=expect,answer=answer,route=run['route'],elapsed_ms=elapsed,correct=ok))
 return ans
with tempfile.TemporaryDirectory() as temp:
 path=Path(temp)/'check';shutil.copytree(profile,path);store=RamAdmissions(path)
 os.environ['ANPM_CHECKPOINT_DIR']=str(path)
 start=perf_counter();pub=admit(store,stories,guards,rows=rows,atoms=atoms);pub['ms']=(perf_counter()-start)*1000
 assert pub['decision'] in ('admitted','verified'),pub
 model=stored(store.lookup_execution(key())['program'][1])
 for row in rows:
    if not row.get('qualified'):continue
    pair=row['annotation'];expected=pair['choices']**pair['slots']
    variants_out=list(variants(model,row['prompt']))
    if variants_out:
        new=variants_out[-1][0];cases.append(('changed verified wording',new,expected))
 for s in stories:
    if not s['qualified']:continue
    variants_out=list(variants(model,s['free']))
    if variants_out:cases.append(('changed story wording',variants_out[-1][0],s['choices']**s['slots']))
 after=test(store)
 before_file=d/'baseline-native.json'
 # The copy made above and the active store are distinct. Compute both arms
 # from the actual serving chain before any real activation.
 existing=RamAdmissions(profile)
 if not existing.lookup_execution(key()):
    os.environ['ANPM_CHECKPOINT_DIR']=str(profile)
    before=test(existing);_save(before_file,before)
 else:before=json.loads(before_file.read_bytes())
 counts=Counter((x['group'],x['correct']) for x in after)
 improved=[x for x,y in zip(after,before) if x['correct'] and not y['correct']]
 lost=[x for x,y in zip(after,before) if not x['correct'] and y['correct']]
 wrong=[x for x in after if not x['correct'] and (x['expected'] is None or str(x['answer']).isdigit())]
 _save(d/'serving-comparison.json',dict(staging=pub,counts={str(k):v for k,v in counts.items()},improved=improved,lost=lost,wrong=wrong,after=after,before=before))
 print('After:',counts,'newly correct',Counter(x['group'] for x in improved),'lost',len(lost),'wrong',len(wrong),pub,flush=True)
 assert not wrong and not lost and any(x['group'].startswith('changed') and x['expected'] is not None for x in improved)
 if '--promote' in sys.argv:
    # The WSL namespace is isolated only for network egress; this last write
    # opens the actual personal store. The teacher is disconnected throughout.
    dest=RamAdmissions(profile);start=perf_counter();real=admit(dest,stories,guards,rows=rows,atoms=atoms);real['elapsed_ms']=(perf_counter()-start)*1000
    from moc_context_links import contract_id
    import hashlib
    real['contract']=contract_id(key());real['program_sha256']=hashlib.sha256(json.dumps(dest.lookup_execution(key())['program'],separators=(',',':')).encode()).hexdigest()
    _save(d/'publication.json',real);print(real,flush=True)
