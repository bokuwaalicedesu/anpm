"""Run the source-excluded diagnostic, then grade the coached candidate before publication."""
import argparse,json
from hashlib import sha256
from pathlib import Path
from moc_admission import ram_admission_store
from moc_connected_teacher import teacher_configuration
from moc_count_guard_language import acquire as guard_language
from moc_count_scope_teacher import reviewed_rows
from moc_count_predicate_store import inputs,grade
from moc_count_relational_store import compile_data,extras,Reader,prepare,publish
from moc_router_cycle import _save

def main():
 d=Path(__file__).resolve().parent;state=ram_admission_store();root=state.path/'count-scope-evidence'
 cli=argparse.ArgumentParser();cli.add_argument('--publish',action='store_true'); args=cli.parse_args()
 native=reviewed_rows(state)
 rows,extra,lex=inputs(state,native)
 teacher=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
 hints=[*guard_language(root/'guard-language-v3'/teacher),*extra]
 roles,ops,contrasts,acts,widths=extras(state,native)
 cases=[r for r in json.loads((d.parent/'evaluation/panel.json').read_bytes())['rows'] if r['id'][0] in 'JV']
 excludes={sha256(r['prompt'].encode()).hexdigest() for r in cases}
 subset=[r for r in rows if r.get('source_group') not in excludes and sha256(r['prompt'].encode()).hexdigest() not in excludes]
 rset=[r for r in roles if sha256(r['prompt'].encode()).hexdigest() not in excludes]
 frozen=Reader(compile_data(subset,rset,hints,lex,ops,contrasts,acts,widths))
 pending=[]
 for r in cases:
    got,why=frozen.read(r['prompt']);valid=got and r['policy']=='count' and [got.choices,got.slots]==[r['choices'],r['slots']]
    pending.append(dict(id=r['id'],expected=r['policy'],answer=None if got is None else got.choices**got.slots,correct=bool(valid),details=why))
 _save(d/'frozen-source-excluded.json',pending)
 print('pre-J independent operand + semantic scope',[(r['id'],r['correct']) for r in pending if r['answer'] is not None],flush=True)
 controls=[r for p in sorted((root/'calibration').glob('*.json')) for r in json.loads(p.read_bytes())]
 # These four developer expressions must retain their bindings. They are not added as training instances.
 controls.extend(r for r in json.loads((d/'release-controls.json').read_bytes()) if r['qualified'])
 new_veto=json.loads((d/'counteractions.json').read_bytes())
 controls.extend(new_veto)
 if args.publish:
    _save(root/'calibration'/(sha256(json.dumps(new_veto,sort_keys=True).encode()).hexdigest()+'.json'),new_veto)
 args_=rows,roles,hints,lex,ops,contrasts,acts,widths,controls
 if args.publish:
    if not any(r['correct'] for r in pending) or any(r['answer'] is not None and not r['correct'] for r in pending):
        raise SystemExit('Source-excluded gate failed')
    outcome=publish(state,*args_)
    _save(d/'relation-promotion.json',outcome)
 else:
    model,qualification=prepare(*args_)
    outcome={'qualification':qualification}
    _save(d/'relation-qualification.json',outcome)
 print({k:(len(v) if isinstance(v,list) else v) for k,v in outcome['qualification'].items()},flush=True)
 print('wrong',outcome['qualification']['unsafe'],outcome['qualification']['held_out_errors'])
if __name__=='__main__':main()
