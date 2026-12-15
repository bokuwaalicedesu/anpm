from pathlib import Path
import json,re,os,sys
from fractions import Fraction
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[3]/'scripts'))
from moc_count_guard_language import call,obj,STRING
from moc_router_cycle import _save
from worked import money
from lift import rebind
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
folder=d/'goal-native';folder.mkdir(exist_ok=True)
q="A student purchases 12 English textbooks and 8 geography textbooks. The geography book has unknown unit price x and the English book costs $4.25. The amount paid is $113. "
sysmsg='Write three different short natural questions, each asking the price of one lantern. Use the word lantern once in each question; no other merchandise or prices. One question in each string.'
uid,data=call(folder,'author',sysmsg,"Imagine you are buying something but want to know its individual price. Provide three wordings.",obj({'first':STRING,'second':STRING,'third':STRING}))
truths=[]
for name,v in data.items():
 if not 3<len(v)<90 or len(re.findall(r'\blantern\b',v,re.I))!=1 or v.count('?')!=1:continue
 probes=[]
 for node,answer in [('geography book',775),('English book',425)]:
    question=q+re.sub(r'\blantern\b',node,v,flags=re.I)
    id,actual=money(folder,name+'-'+node.split()[0],question)
    probes.append(dict(id=id,actual=actual,expected=answer,prompt=question))
 truths.append(dict(template=v,author=uid,checks=probes,qualified=all(w['actual']==w['expected'] for w in probes)))
 _save(d/'goal-operators.json',truths);print(name,v,truths[-1]['qualified'],flush=True)
