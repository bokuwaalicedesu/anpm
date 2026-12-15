"""Measure the actual two-turn conversation against the initial and current store in disconnected WSL."""
from pathlib import Path
import json,os,socket,sys
from time import perf_counter_ns
from tempfile import TemporaryDirectory
from shutil import copytree
from collections import Counter
from statistics import median
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[3]/'scripts'))
from moc_client import ask_moc,TEACHER_BLOCKED
from moc_conversation import InventoryConversation
from moc_ram import RamAdmissions
from inkling import save_report
assert os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET'] and socket.if_nameindex()==[(1,'lo')]
contacts=[]
def audit(k,args):
    if k=='socket.connect' and args[0].family in (socket.AF_INET,socket.AF_INET6):
        contacts.append(str(args[1]));raise RuntimeError('Network access')
sys.addaudithook(audit)
TEACHER_BLOCKED.set(True);os.environ.update(ANPM_TEACHER_ADAPTER='disconnected',ANPM_ROUTER_TEACHING='manual',ANPM_AUTO_SLEEP='off')
questions={r['id']:r['prompt'] for r in json.loads((here.parent/'evaluation/panel.json').read_bytes())['rows']}
scenarios=[('H05','yes','121'),('H05','no',None),('H08','6','36'),('H08','7','49'),('H08','8',None)]
base=Path.home()/'.cache/anpm/study/2026-12-13-count-meaning';cmp={}
for arm in ['before','symbolic-pilot']:
    rows=[]
    with TemporaryDirectory() as tmp:
        storepath=copytree(base/arm,Path(tmp)/'pathways');os.environ['ANPM_CHECKPOINT_DIR']=str(storepath)
        store=RamAdmissions(storepath)
        for i,(key,reply,expected) in enumerate(scenarios):
            c=InventoryConversation(); turns=[]
            for prompt in (questions[key],reply):
                start=perf_counter_ns()
                t=ask_moc(prompt,admissions_path=store,grounded=True,conversation=c,save=False)
                ms=(perf_counter_ns()-start)/1e6
                error=any('teacher is disabled' in str(stage.get('details',{}).get('error','')).lower() for stage in t['stages'])
                assert t['route']=='moc' or error
                turns.append(dict(prompt=prompt,answer=t.get('answer'),route=t['route'],kind=t.get('variant'),stages=t['stages'],ms=ms,positions=[t.get('prompt_rows',0),t.get('decode_rows',0)]))
            if arm!='before':
                assert turns[0]['kind']=='learned_count_clarification'
                assert turns[1]['answer']==expected if expected is not None else not (turns[1]['answer'] or '').isdigit()
            rows.append(dict(index=i,key=key,reply=reply,expected=expected,turns=turns))
    cmp[arm]=rows
assert not contacts
save_report(here/'conversation.json',dict(arms=cmp,contacts=contacts,network=os.readlink('/proc/self/ns/net')))
def view(t):
    local=t['route']=='moc';clarify=local and ('clar' in t['kind'] or 'unbound' in t['kind'])
    grade=('Targeted question' if clarify else 'Local answer') if local else 'Deferred'
    return dict(route='ANPM clarification' if clarify else ('ANPM only' if local else 'Offline deferral'),grade=grade,
        elapsed_ms=t['ms'],positions=0,answer=t['answer'] or 'Requested Inkling; the experiment was disconnected.',reason=t['kind'])
pairs=[];cases=[]
for a,b in zip(cmp['before'],cmp['symbolic-pilot'],strict=True):
    for i,(old,new) in enumerate(zip(a['turns'],b['turns'],strict=True)):
        if i==0 and any(x['id']==a['key']+'-question' for x in pairs):continue
        key=a['key']+'-'+('question' if i==0 else a['reply'])
        title=('Ask about wheel-to-field binding' if a['key']=='H05' else 'Ask which thread choices are distinguishable') if i==0 else a['key']+' · reply '+a['reply']
        pairs.append(dict(id=key,name=title,prompt=new['prompt'],baseline=view(old),candidate=view(new)))
        cases.append(dict(name=title,group='Wheel and field' if a['key']=='H05' else 'Thread and color',expected=('Clarification' if i==0 else (a['expected'] or 'No unconditional count')),predicted=view(new)['route'],outcome=view(new)['grade'],correct=None,
             details=dict(prompt=new['prompt'],parent=a['turns'][0]['prompt'],answer=new['answer'],elapsed_ms=new['ms'],disconnected=True,trace=new['stages'])))
save_report(here/'desktop-study.json',dict(schema='anpm.desktop-study.v1',iteration='count-meaning',title='How does a clarification unlock a count?',description='Compare asking the original badge and thread questions and answering the follow-up.',
    overview=dict(purpose='See what additional information changes a numerical answer.',architecture='A grounded clarification points to the independently verified power graph after the user supplies the missing interpretation.',baseline='The 81-record personal store before this teaching session.',candidate='The later personal store with both teacher-grounded clarification contracts.',method='Separate two-turn conversations on both stores with the teacher disconnected. Each initial question appears only once in the display.',result='Confirmed wheel mapping gives 121. Six distinct thread choices give 36, seven give 49. Rejecting the mapping or supplying eight choices produces no unconditional count.',limits='Bare yes/no and integer replies exercise the documented options. Source cases are teaching examples.'),
    arm_names=['Before learning · offline','After learning · offline'],cases=cases,pairs=pairs,method=[dict(label='Procedure',value='Restore each frozen store in isolation. Ask the same two-turn conversation and inspect both replies.')],
    metrics=[dict(label='Grounded clarifications',value='2 / 2',scope='The native teacher was disconnected in every measured conversation.'),dict(label='Correct follow-up numbers',value='3 / 3',scope='121 badge outcomes, 36 colors or 49 thread choices.')],sources=['conversation.json','compare.py']))
print([(r['key'],r['reply'],[t['answer'] for t in r['turns']]) for r in cmp['symbolic-pilot']])
