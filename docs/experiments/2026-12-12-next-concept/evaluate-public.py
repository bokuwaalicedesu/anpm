"""Paired public-dispatch trials of a frozen nomination model. Run from the WSL checkout."""
import argparse
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import os
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
import tarfile
import tempfile
from time import perf_counter_ns

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
sys.path.insert(0,str(HERE.parent/'2026-12-12-fallback-audit'))
from moc_client import ask_moc
from moc_ram import RamAdmissions
from moc_ram_guard import guarded_training
from warm_bypass import environment

PANEL=HERE/'sealed-public.json'
ARCHIVE=HERE.parent/'2026-12-12-oven-retail-probe/execution-seed.tar.gz'
CERT=HERE/'planner-subtotal.acl'
SWITCH="ANPM_NEXT_CONCEPT_MODEL"
OPS={'above':'gt','over':'gt','greater than':'gt','higher than':'gt','below':'lt','under':'lt',
     'less than':'lt','lower than':'lt','at least':'ge','at most':'le'}

def digest(p):
    return sha256(Path(p).read_bytes()).hexdigest()

def seed(store):
    store.mkdir()
    with tarfile.open(ARCHIVE) as archive:
        archive.extractall(store,filter='data')
    copyfile(CERT,store/'context-links'/(digest(CERT)+'.acl'))

def write(path,obj):
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
    os.replace(tmp,path)

def grade(row,expected):
    local = row['route']=='moc' and row['prompt_rows']==row['decode_rows']==0
    if row['route']=='error' or not row['answer']: return 'Error'
    if expected['intent']=='defer': return 'Wrong acceptance' if local and row['accepted'] else 'Correct deferral'
    if not local: return 'Teacher fallback'
    steps={step['op']:step for step in (row.get('planner') or {}).get('steps',[])}
    cond=steps.get('compare_temperature',{})
    ans=steps.get('gather',{}).get('outputs',{})
    op=str(cond.get('comparison','')).lower()
    try:
        right=(OPS.get(op,op)==expected['operator'] and cond.get('value') is expected['choice']
               and Decimal(str(ans.get('temperature')))==expected['temperature']
               and ans.get('bag_count')==expected['bags']
               and Decimal(str(ans.get('subtotal')))==Decimal(expected['subtotal'])
               and steps.get('branch_true',{}).get('status')==('executed' if expected['choice'] else 'skipped')
               and steps.get('branch_false',{}).get('status')==('skipped' if expected['choice'] else 'executed'))
    except (InvalidOperation,TypeError,ValueError):
        right=False
    return 'Correct local' if right else 'Wrong local'

def worker(out,i,arm,model):
    panel=json.loads(PANEL.read_text())
    case=panel['cases'][i]
    os.environ.pop(SWITCH,None)
    if arm=='after': os.environ[SWITCH]=str(model.resolve())
    image=ROOT/case['image']
    assert digest(image)==panel['images'][case['image']]
    with tempfile.TemporaryDirectory(prefix='next-concept-trial-') as tmp, guarded_training() as guard:
        path=Path(tmp)/'pathways'
        seed(path)
        store=RamAdmissions(path)
        first_heads={f.name:digest(f) for f in (*path.glob('*.apm'),*(path/'context-links').glob('*.acl'))}
        t=perf_counter_ns()
        run=ask_moc(case['prompt'],desktop_clock=panel['clock'],admissions_path=store,grounded=True,
                    image=str(image),save=False,on_event=lambda event: guard.check() if guard.error else None)
        wall=(perf_counter_ns()-t)/1e6
        receipt=run.get('native') or {}
        row={k:run.get(k) for k in ('route','route_kind','execution_route','answer','accepted','reason','planner',
                                     'prompt_rows','decode_rows','ordinary_wall_ms','id','stages')}
        row.update(wall_ms=wall,teacher_positions=(run.get('prompt_rows') or 0)+(run.get('decode_rows') or 0),
                   teacher_stop=receipt.get('finish_reason'),teacher_request=receipt.get('id'),
                   model_sha256=digest(model) if arm=='after' else None,
                   headroom=guard.check(),checkpoint_count=len(list(path.glob('*.apm'))),
                   teacher_prompt_sha256=sha256(receipt['rendered_prompt'].encode()).hexdigest() if receipt else None)
        row['nomination']=(run.get('planner') or {}).get('nomination') or run.get('nomination') or run.get('concept_nomination') or run.get('next_concept_nomination')
        if receipt: row['teacher_timings']=receipt.get('engine_timings')
        row['store_unchanged']=first_heads=={f.name:digest(f) for f in (*path.glob('*.apm'),*(path/'context-links').glob('*.acl'))}
        row['grade']=grade(row,case['expected'])
        write(out,row)
        print(case['name'],arm,row['grade'],row['execution_route'],round(wall),row['teacher_positions'],flush=True)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--model',type=Path,default=HERE/'model.json')
    ap.add_argument('--arm',choices=('before','after','paired'),default='paired')
    ap.add_argument('--index',type=int)
    args=ap.parse_args()
    if args.index is not None:
        if args.arm=='paired': ap.error('specify before or after for a single worker')
        worker(args.output,args.index,args.arm,args.model);return
    panel=json.loads(PANEL.read_text())
    if args.arm!='before' and not args.model.is_file(): ap.error('missing frozen candidate model')
    env=environment()
    report=dict(panel_sha256=digest(PANEL),runtime_sha256={},archive_sha256=digest(ARCHIVE),certificate_sha256=digest(CERT),
                model_sha256=digest(args.model) if args.model.is_file() else None,environment=env,cases=[dict(r) for r in panel['cases']])
    for f in (ROOT/'scripts').glob('moc_*'):
        if f.is_file() and ('conditional' in f.name or 'next_concept' in f.name or f.name in ('moc_client.py','moc_request_plan.py')):
            report['runtime_sha256'][f.name]=digest(f)
    with tempfile.TemporaryDirectory() as tmp:
        for i,case in enumerate(report['cases']):
            arms=('before','after') if i%2==0 else ('after','before')
            for arm in arms:
                if args.arm!='paired' and args.arm!=arm: continue
                path=Path(tmp)/'arm.json'
                subprocess.run([sys.executable,__file__,'--index',str(i),'--arm',arm,'--model',str(args.model),
                                '--output',str(path)],check=True)
                case[arm]=json.loads(path.read_text())
                write(args.output,report)
    assert report['model_sha256']==(digest(args.model) if args.model.is_file() else None)
    assert all(digest(ROOT/'scripts'/k)==v for k,v in report['runtime_sha256'].items())
    summary={}
    for arm in ('before','after'):
        if args.arm not in ('paired',arm):continue
        all_rows=[r[arm] for r in report['cases']]
        primary=[r for r in report['cases'] if r['section']=='Fresh comparisons']
        summary[arm]=dict(correct_local=sum(r['grade']=='Correct local' for r in all_rows),
                          fresh_correct_local=sum(r[arm]['grade']=='Correct local' for r in primary),
                          fresh_count=len(primary),wrong_local=sum(r['grade'] in ('Wrong acceptance','Wrong local') for r in all_rows),
                          operators=sorted({r['expected']['operator'] for r in primary if r[arm]['grade']=='Correct local'}),
                          correct_deferrals=sum(r['grade']=='Correct deferral' for r in all_rows),
                          teacher_positions=sum(r['teacher_positions'] for r in all_rows),
                          errors=sum(r['grade']=='Error' for r in all_rows))
    report['summary']=summary
    write(args.output,report)
    print(summary,flush=True)
if __name__=='__main__':
    main()
