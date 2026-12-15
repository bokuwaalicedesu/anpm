"""Repeat the first independently correct primary question in the offline desktop serving harness."""
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
import socket
import shutil
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[3]/'scripts'))
from inkling import save_report
from moc_client import TEACHER_BLOCKED,ask_moc
from moc_conversation import InventoryConversation
from moc_ram import RamAdmissions
assert os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET'] and socket.if_nameindex()==[(1,'lo')]
contacts=[]
def audit(name,values):
    if name=='socket.connect' and values[0].family in (socket.AF_INET, socket.AF_INET6):
        contacts.append(str(values[1]));raise RuntimeError('Network contact in disconnected arm')
sys.addaudithook(audit)
TEACHER_BLOCKED.set(True)
os.environ.update(ANPM_TEACHER_ADAPTER='disconnected',ANPM_ROUTER_TEACHING='manual',ANPM_AUTO_SLEEP='off')
import argparse
ap=argparse.ArgumentParser()
ap.add_argument('--candidate',default='after')
ap.add_argument('--historical',action='store_true')
ap.add_argument('--comparison',choices=['matched','reserve','interpolation','textbook','everyday','mixed'],default='matched')
args=ap.parse_args();candidate=args.candidate
cohorts=[(here,'Twelve previous misses')] if args.historical else [(here/'final','Final independent eligible'),(here/'reserve','Reserve · independent eligible'),(here,'Fresh independent wording')]
if args.comparison=='interpolation':cohorts=[(here/'recombined','Recombined clauses · eligible')]
if args.comparison=='textbook':cohorts=[(here/'textbook','Fixed-length finite sequences · eligible')]
if args.comparison=='everyday':cohorts=[(here/'everyday','Everyday independent selections · eligible')]
if args.comparison=='mixed':cohorts=[(here/'last-mixed','Final mixed follow-on · eligible')]
for directory,group in cohorts:
    if not (directory/(candidate+'.json')).is_file():continue
    panel=json.loads((directory/'panel.json').read_bytes())['rows'];measured=json.loads((directory/(candidate+'.json')).read_bytes())
    pairs=[(c,r) for c,r in zip(panel,measured['rows'],strict=True) if c['group']==group and
           r['status']=='local' and r['trace'].get('answer','').strip()==str(c['expected'])]
    if pairs:break
else:raise SystemExit('No qualifying transfer for the matched comparison.')
case,one=pairs[0];rows=[]
with TemporaryDirectory() as tmp:
    copy=Path(tmp)/'pathways';shutil.copytree(measured['snapshot'],copy);os.environ['ANPM_CHECKPOINT_DIR']=str(copy)
    store=RamAdmissions(copy)
    for label in ('warm-up','repeat 1','repeat 2','repeat 3','repeat 4','repeat 5'):
        start=perf_counter()
        t=ask_moc(case['prompt'],grounded=True,admissions_path=store,conversation=InventoryConversation(),save=False)
        wall=(perf_counter()-start)*1000
        assert t['route']=='moc' and t['answer'].strip()==str(case['expected']) and (t['prompt_rows'],t['decode_rows'])==(0,0)
        rows.append(dict(label=label,wall_ms=wall,answer=t['answer'],route=t['route'],prompt_rows=t['prompt_rows'],decode_rows=t['decode_rows'],
            proof=[s for s in t['stages'] if 'choices_per_position'==s.get('details',{}).get('operation') or 'role' in s['name']]))
assert not contacts
prefix='historical' if args.historical else args.comparison
save_report(here/f'{prefix}-local.json',dict(case=case,source='First correct in the specified cohort by frozen order.',panel=group,
    snapshot=measured['serving_image'],contacts=contacts,rows=rows,median_ms=median(r['wall_ms'] for r in rows[1:])))
