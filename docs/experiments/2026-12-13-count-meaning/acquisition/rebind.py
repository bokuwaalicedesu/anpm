"""Acquire observed requests and matched scope contrasts using the ordinary native verifier."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT/'scripts'))
from moc_count_scope_teacher import (VERSION, job_item, learn, enrich_report, refine, neutral_grade,
                                    confirm_neutral, equivalent_source)
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
from moc_router_cycle import _save

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('group', choices=['sources','controls'])
    parser.add_argument('--ids', nargs='+', default=[])
    args=parser.parse_args()
    assert os.environ.get('ANPM_RAM_SUPERVISOR_PID') == str(os.getppid())
    store=RamAdmissions(Path.home()/'.local/state/anpm/pathways')
    prior=ROOT/'docs/experiments/2026-12-13-count-scope/evaluation/panel.json'
    cases=json.loads(prior.read_bytes())['rows']
    if args.ids:
        cases=sorted((r for r in cases if r['id'] in args.ids),key=lambda r:args.ids.index(r['id']))
    for case in cases:
        if not case['group'].startswith('Independent') or ((args.group=='sources') != (case['group']=='Independent eligible')):
            continue
        ident=case['id']; prompt=case['prompt']
        require_headroom()
        target=HERE/'alternate'/(ident+'.json')
        if target.is_file(): continue
        item=job_item(store,prompt)
        from moc_choice_role_teaching import UnfinishedRoleProbe
        try:
            seed=learn(store,item)
            audited=enrich_report(store,item,seed)
            record=equivalent_source(store,item,confirm_neutral(store,item,neutral_grade(store,item,refine(store,item,audited))))
        except UnfinishedRoleProbe as exc:
            record={"source":prompt,"examples":[],"calls":[],"reason":str(exc)}

        target.parent.mkdir(exist_ok=True)
        _save(target,record)
        _save(store.path/'count-scope-evidence'/VERSION/(sha256(prompt.encode()).hexdigest()+'-final.json'),record)
        print(ident,[(e['qualified'],e.get('neutral_check',{}).get('final_answer'), e.get('spans'), e.get('fixed')) for e in record['examples']],flush=True)
if __name__=='__main__':
    main()
