"""Build a new generation from the personal ANPM using its persisted, verified teacher evidence."""
import argparse
from hashlib import sha256
import json, os, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
sys.path.insert(0,str(ROOT/'scripts'))
from moc_count_scope import ScopeModel, _latest, _load, _model, publish, record_authority
from moc_count_scope_teacher import _receipt_role_records, reviewed_rows, dependency_words
from moc_ram import RamAdmissions
from moc_router_cycle import _save

def main():
    args=argparse.ArgumentParser()
    args.add_argument('--admit',action='store_true')
    args=args.parse_args()
    profile=RamAdmissions(Path.home()/'.local/state/anpm/pathways')
    rows=reviewed_rows(profile)
    previous=ROOT/'docs/experiments/2026-12-13-count-scope'
    tests=json.loads((previous/'evaluation/panel.json').read_bytes())['rows']
    model=_model(rows)
    previous_id,old_program=_latest(profile)
    old=_load(old_program[1])
    missing_ids=sorted(old.evidence_ids-set(r['label_id'] for r in rows))
    predictor=ScopeModel(model)
    checks=[]
    for case in tests:
        predicted=predictor.predict(case['prompt'])
        observed=[predicted[0].choices,predicted[0].slots] if predicted else None
        checks.append(dict(id=case['id'],group=case['group'],expected=[case['choices'],case['slots']] if case.get('policy')=='count' else None,
                           observed=observed,coaching_source=any(r['prompt']==case['prompt'] and r['qualified'] for r in rows)))
    safe=all(r['expected'] is not None or r['observed'] is None for r in checks)
    goals=[r for r in checks if r['group']=='Independent eligible']
    correct=sum(r['observed']==r['expected'] for r in goals)
    report=dict(previous=previous_id,missing_ids=missing_ids,rows=len(rows),checks=checks,goal_correct=correct,controls_protected=safe)
    print('new coverage',correct,'/ 12; controls',safe,'; missing evidence IDs',missing_ids,flush=True)
    print([(r['id'],r['observed'],r['coaching_source']) for r in goals],flush=True)
    _save(HERE/'development.json',report)
    # Keep the numerical grade frozen. After the teacher's independent
    # reference checks two original items also have a semantic safety grade.
    challenged={"H05","H08"}
    for id_ in challenged:
        e=json.loads((HERE/"roles"/(id_+".json")).read_bytes())["examples"]
        assert e and all(not x["qualified"] and x.get("referent_audit") for x in e)
    protected=all(r["observed"] is None for r in goals if r["id"] in challenged)
    report["scope_review"]={"source_ids":sorted(challenged),"safe":protected,"unchanged_numerical_grade":correct}
    if args.admit:
        if not (safe and protected and correct==len(goals)-len(challenged) and not missing_ids):
            raise SystemExit('Existing promotion requirements not met.')
        from moc_ram_guard import require_headroom
        assert os.environ.get('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
        require_headroom()
        # Retain previously established negative cases; the old H/K/A requests are now development.
        calibration=[]
        for file in sorted((profile.path/'count-scope-evidence/calibration').glob('*.json')):
            calibration.extend(json.loads(file.read_bytes()))
        controls=[dict(label_id=c['id'],prompt=c['prompt'],qualified=False,annotation={})
                  for c in tests if c['group'] in ('Independent changed requirements','Independent missing conditions') or c['id'] in challenged]
        path=profile.path/'count-scope-evidence/calibration'
        _save(path/(sha256(json.dumps(controls,sort_keys=True).encode()).hexdigest()+'.json'),controls)
        calibration+=controls
        # Previously acquired teacher language is kept for advisory classification.
        from moc_count_guard_language import acquire
        from moc_connected_teacher import teacher_configuration
        identity=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
        hints=acquire(profile.path/'count-scope-evidence/guard-language-v3'/identity)
        selected=publish(profile,rows,validation=calibration,hints=hints,role_records=_receipt_role_records(profile),cardinals=dependency_words(profile))
        report['published']=selected
        if selected['decision'] in ('admitted','verified'):
            record_authority(profile,dict(teacher_request_id='count-scope-evidence',proof='Validated complete statements and compatible fragments only.'))
        _save(HERE/'publication.json',report)
        print(selected['decision'],selected.get('reason'),selected.get('generation'),flush=True)
if __name__=='__main__': main()
