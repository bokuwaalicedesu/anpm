"""Native curriculum with a positive, numerical intervention and one changed condition per domain."""
import os,json,sys,re
from pathlib import Path
d=Path(__file__).resolve().parent
sys.path.insert(0,str(d.parents[5]/'scripts'))
from moc_count_guard_language import call,obj,STRING
from moc_router_cycle import _save
from moc_choice_role_forms import number_spans
from moc_ram_guard import require_headroom
from math import perm
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
topics=("receiving orders from a code panel","weaving an ordered border from spools","typing digits to unlock a tablet",
        "a toy console that records button presses","making a musical signal","producing machine-readable marks",
        "field observers writing a series of readings","arranging lamps for a theatre")
for turn in map(int,sys.argv[1:]):
 target=d/(str(turn)+'.json')
 if target.exists():continue
 require_headroom();folder=d/'native'/str(turn);folder.mkdir(parents=True,exist_ok=True)
 c,s=((5,3),(4,2),(6,3),(3,2),(4,3),(7,2),(6,2),(5,2))[turn]
 ident,tasks=call(folder,'write','Write a short natural question for a math quiz using this setting. The choices and repetitions must be clear. In a second question, keep the same story but require all choices to be different. Use digit numerals, avoid formulas and hints, and ask for the number of complete possibilities. Each problem must stand alone.',
       f"Setting: {topics[turn]}. A complete result is a sequence of {s} successive selections from {c} different options. Reuse is allowed in question one and forbidden in question two.",
       obj({'free':STRING,'restricted':STRING}))
 proof=[]
 def check(q,answer,name):
    id,r=call(folder,name,'Solve the exact question. Return one integer or -1 for an unknown result.',q,obj({'count':{'type':'integer'}}))
    proof.append(dict(q=q,id=id,expected=answer,actual=r['count']));return r['count']==answer
 q,anti=tasks['free'],tasks['restricted'];g=check(q,c**s,'power');h=check(anti,perm(c,s),'noreuse') 
 # Select each unique grounded numeral, then independently grade both argument directions.
 spans=number_spans(q);matched={r:[x for x in spans if x['value']==n] for r,n in (('choices',c),('slots',s))}
 good=g and h and all(len(v)==1 for v in matched.values())
 if good:
    for k in ('choices','slots'):
        a=matched[k][0];new=next(n for n in (2,3,4,5,6,7) if n!=s and n!=c)
        mutant=q[:a['start']]+str(new)+q[a['end']:]
        good=check(mutant,new**s if k=='choices' else c**new,'changed-'+k) and good
 _,annot=call(folder,'role-phrases',"For this specific task, supply the singular noun for one possible selected value; the singular noun for one ordered place or action; and the singular noun for one completed output. Quote the source's short phrases for positional order, compulsory placement, independent repeated selection and total. A missing phrase must be empty.",
              q,obj({k:STRING for k in ('value','place','output','order','occupancy','repeat','total')}))
 rec=dict(topic=topics[turn],proposer=ident,free=q,restricted=anti,qualified=good,checks=proof,spans=matched,roles=annot)
 _save(target,rec);print(turn,good,q,flush=True)
