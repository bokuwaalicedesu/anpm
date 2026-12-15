"""Time one preselected successful fresh request on each route; separate warm-up from measured requests."""
import argparse,json,os,shutil,socket,sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[3]/'scripts'))
from grade import money,score
from inkling import save_report
def main():
 p=argparse.ArgumentParser();p.add_argument('arm');p.add_argument('mode',choices=['offline','inkling']);p.add_argument('--cohort',choices=['fresh','reserve','historical','exposed','uncoached'],default='fresh');a=p.parse_args()
 actual='fresh' if a.cohort in ('uncoached','exposed') else a.cohort
 good=[x for x in score(actual,a.arm) if x['eligible'] and x['correct'] and x['role_grade']!='Wrong role or value']
 if a.cohort in ('uncoached','exposed'):
  exposed={r['id'] for r in json.loads((here.parent/'second-round/observed.json').read_bytes())}
  good=[x for x in good if (x['id'] in exposed)==(a.cohort=='exposed')]
 if not good:raise SystemExit('No independent fresh success to benchmark.')
 first=good[0];table=json.loads((here/actual/'panel.json').read_bytes())
 case=next(c for c in table if c.get('id','H'+str(c['ordinal']).zfill(2))==first['id'])
 case={**case,'id':first['id']}
 dest=here/('timing-'+a.arm+'-'+a.cohort+'-'+a.mode+'.json')
 rows=json.loads(dest.read_bytes())['rows'] if dest.is_file() else []
 if a.mode=='offline':
  assert socket.if_nameindex()==[(1,'lo')] and os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET']
  os.environ.update(ANPM_TEACHER_ADAPTER='disconnected',ANPM_ROUTER_TEACHING='manual',ANPM_AUTO_SLEEP='off')
  from moc_client import ask_moc,TEACHER_BLOCKED
  from moc_ram import RamAdmissions
  from moc_conversation import InventoryConversation
  TEACHER_BLOCKED.set(True);contacts=[]
  def guard(e,x):
   if e=='socket.connect' and x[0].family in (socket.AF_INET,socket.AF_INET6):
    contacts.append(str(x[1]));raise RuntimeError('Unexpected connection')
  sys.addaudithook(guard)
  snapshot=Path(json.loads((here/actual/(a.arm+'.json')).read_bytes())['store'])
  with TemporaryDirectory() as tmp:
   store=Path(tmp)/'pathways';shutil.copytree(snapshot,store);os.environ['ANPM_CHECKPOINT_DIR']=str(store);opened=RamAdmissions(store)
   for n in range(len(rows),6):
    start=perf_counter();t=ask_moc(case['prompt'],grounded=True,admissions_path=opened,conversation=InventoryConversation(),save=False)
    measured=(perf_counter()-start)*1000
    assert t['route']=='moc' and not (t['prompt_rows'] or t['decode_rows']) and money(t['answer'])==first['target_cents']
    rows.append(dict(label='warm-up' if n==0 else f'repeat {n}',wall_ms=measured,answer=t['answer'],route='ANPM only',prompt_rows=0,decode_rows=0))
  assert not contacts
  save_report(dest,dict(case=case,selection=('First previously observed historical case with confirmed local result.' if a.cohort=='historical' else 'First input in the frozen cohort with a correct local monetary result and no observed role error.'),rows=rows,median_ms=median(r['wall_ms'] for r in rows[1:]),contacts=contacts))
 else:
  assert os.environ.get('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
  from moc_client import native_control,clock_value
  for n in range(len(rows),2):
   start=perf_counter();t=native_control(case['prompt'],clock_value(None),general_text=True)
   measured=(perf_counter()-start)*1000
   rows.append(dict(label='warm-up' if n==0 else 'measured bypass',wall_ms=measured,run=t))
   save_report(dest,dict(case=case,selection='Same prompt, two sequential Inkling-only requests. Count the second.',rows=rows))
 print(dest,[(r['label'],round(r['wall_ms'],3)) for r in rows])
if __name__=='__main__':main()
