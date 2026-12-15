"""Ask for a natural story, a changed-rule counterpart and counterfactual calculations."""
from pathlib import Path
import json,os,sys,re
from math import perm
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[5]/'scripts'))
from moc_choice_role_forms import number_spans
from moc_count_guard_language import call,obj
from moc_connected_teacher import request_teacher
from moc_ram_guard import require_headroom
from moc_router_cycle import _save
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
settings=("a toy that records the child's button taps","making a PIN for a locker using a limited keypad","a light that can flash several different colors","a box that needs a short password to open","a little musical instrument playing notes in sequence","a printer writing symbols on a ticket","a raffle machine that returns each drawn label","a board game with a panel of keys")
for j in map(int,sys.argv[1:]):
 folder=d/'authored'/str(j);folder.mkdir(parents=True,exist_ok=True);c,s=((4,3),(5,2),(3,4),(6,3),(4,2),(3,2),(5,3),(6,2))[j]
 def free(label,user):
    f=folder/(label+'.json')
    if f.is_file():
        old=json.loads(f.read_bytes())['native'];return old['answer'] if old.get('finish_reason')=='eos' else ''
    require_headroom();system="You write English elementary math word problems. Return just one short stand-alone story problem ending in a question mark. Use ordinary language. Do not include its solution, labels, formatting, hints or commentary. Use digit numerals for the two given quantities."
    native=request_teacher([{'role':'system','content':system},{'role':'user','content':user}],max_tokens=1024)
    _save(f,dict(instruction=system,prompt=user,native=native))
    if native.get('finish_reason')!='eos':return ''
    return native['answer']
 text=free('write',f'Write an original question about {settings[j]}. There are {c} possible values. The record has length {s}. The same choice can recur freely, and order counts. Ask how many distinct complete records are possible. Express the conditions through the story.')
 if not text:continue
 text=text.strip()
 anti='Change the rules of this setup. For this question, repeated values are forbidden and all other conditions apply. '+text
 checks=[];spans=number_spans(text)
 def test(label,prompt,total):
    rid,out=call(folder,label,'Solve for the total number of possible complete records. Return -1 if no unique answer follows.',prompt,obj({'count':{'type':'integer'}}))
    checks.append(dict(id=rid,expected=total,actual=out['count'],prompt=prompt))
 test('solve',text,c**s);test('restricted',anti,perm(c,s))
 unique=True
 for k,n in [('choices',c),('slots',s)]:
    a=[p for p in spans if p['value']==n]
    if len(a)!=1:unique=False;continue
    val=next(v for v in (2,3,4,5,6,7) if v not in (c,s));p=a[0]
    test(k,text[:p['start']]+str(val)+text[p['end']:],val**s if k=='choices' else c**val)
 qualified=unique and len(checks)==4 and all(p['expected']==p['actual'] for p in checks)
 _save(folder/'report.json',dict(free=text,restricted=anti,checks=checks,qualified=qualified,choices=c,slots=s))
 print(j,qualified,text.replace('\n',' '),flush=True)
