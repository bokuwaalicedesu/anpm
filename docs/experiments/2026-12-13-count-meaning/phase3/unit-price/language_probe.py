"""Freeze changed source-role order, user wording and adverse conditions without reading the fresh corpus."""
from pathlib import Path
from fractions import Fraction
import json,os,sys,re
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[3]/'scripts'))
from moc_ram_guard import require_headroom
from moc_connected_teacher import request_teacher
from moc_router_cycle import _save
from moc_count_guard_language import call,obj,STRING
from worked import money
from lift import rebind
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
source=json.loads((d.parent/'113-120/batch/row-117.json').read_bytes())
q=rebind(source['prompt'],[12,8,'4.25',113])
folder=d/'language-native';folder.mkdir(exist_ok=True)
question=q.replace('12 English textbooks and 8 geography textbooks','8 geography textbooks and 12 English textbooks')
swap=q.replace('a geography book costs $x and that an English book costs $4.25','an English book costs $x and that a geography book costs $4.25')
paraphrase=q.replace('What is the value of unknown variable x?', 'How much does each geography book cost?')
roles=q.replace('geography book costs $x','English book costs $x')
questions=[('swap_groups',question),('swap_prices',swap),('new_question',paraphrase)]
for tag,text in questions:
 uid,v=money(folder,tag,text);_save(folder/(tag+'-grade.json'),dict(prompt=text,id=uid,cents=v));print(tag,v,flush=True)
sysmsg="Write one short natural English word problem about the same two products, total and known unit price as the supplied example. Preserve its requested unknown unit price, item names, four quantities and numerical answer. Use substantially different wording. Write only the question, without hints, an equation, or its answer."
f=folder/'new-wording.json'
if f.is_file():prompt=json.loads(f.read_bytes())['native']['answer'].strip()
else:
 require_headroom();reply=request_teacher([{'role':'system','content':sysmsg},{'role':'user','content':q}],max_tokens=1500)
 _save(f,dict(instruction=sysmsg,prompt=q,native=reply));prompt=reply['answer'].strip() if reply['finish_reason']=='eos' else ''
if prompt:
 uid,v=money(folder,'authored-question',prompt);_save(folder/'authored-grade.json',dict(prompt=prompt,id=uid,cents=v));print('authored',v,prompt,flush=True)
