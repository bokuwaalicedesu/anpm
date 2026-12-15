"""Replay the J-excluded numerical and predicate learner through the normal offline harness."""
import json,os,shutil,time
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from unittest.mock import patch
from moc_ram import RamAdmissions
from moc_count_predicate_store import inputs
from moc_count_relational_store import extras,publish
from moc_count_scope_teacher import reviewed_rows
from moc_connected_teacher import teacher_configuration
from moc_count_guard_language import acquire
from moc_client import ask_moc
from moc_admission import ram_admission_store
from moc_router_cycle import _save
from statistics import median,quantiles

def main():
 here=Path(__file__).resolve().parent
 live=ram_admission_store();s=live.path/'count-scope-evidence'
 prompts=json.loads((here.parent/'evaluation/panel.json').read_bytes())['rows']
 withheld={sha256(r['prompt'].encode()).hexdigest() for r in prompts if r['id'][0] in 'JV'}
 native=[r for r in reviewed_rows(live) if r.get('source_group') not in withheld and sha256(r['prompt'].encode()).hexdigest() not in withheld]
 rows,other,lex=inputs(live,native); role,ops,contrasts,actions,widths=extras(live,native)
 teacher=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
 hints=[*acquire(s/'guard-language-v3'/teacher),*other]
 profile=Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after'
 with TemporaryDirectory() as tmp:
    path=Path(tmp)/'anpm';path.mkdir()
    # Execution records only. The captured after profile predates the J teaching round.
    for f in profile.glob('*.apm'):shutil.copyfile(f,path/f.name)
    store=RamAdmissions(path)
    external=json.loads((here/'counteractions.json').read_bytes())+json.loads((here.parent/'verification/constraints/veto.json').read_bytes())
    r=publish(store,rows,role,hints,lex,ops,contrasts,actions,widths,external)
    if r['decision'] not in ('admitted','verified'):raise RuntimeError(r)
    sample=next(r['prompt'] for r in prompts if r['id']=='J04')
    with patch.dict(os.environ,{'ANPM_ROUTER_TEACHING':'manual'}),patch('moc_client.native_control',side_effect=AssertionError('offline teacher endpoint')) as native_call:
        got=[];st=time.perf_counter();first=ask_moc(sample,grounded=True,save=False,admissions_path=store);cold=time.perf_counter()-st
        for _ in range(15):
            st=time.perf_counter();t=ask_moc(sample,grounded=True,save=False,admissions_path=store);got.append((time.perf_counter()-st)*1000)
        assert first.get('answer')=='125' and native_call.call_count==0,(first.get('answer'),native_call.call_count)
        assert first.get('router_binding',{}).get('kind')=='learned_count_relations',str(first.get('router_binding'))
    out=dict(fixture='Historical H-coached snapshot, only APM records, no J/V receipts in learning',request=sample,cold_ms=1000*cold,repeat_ms=got,median_ms=median(got),p95_ms=quantiles(got,n=20)[-1],
             teacher_calls=native_call.call_count,result=first,state=r)
    _save(here/'source-excluded-native.json',out)
    print(first['answer'],first['router_binding']['kind'],native_call.call_count,round(median(got),3))
if __name__=='__main__':main()
