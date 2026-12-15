import json, os, sys, time
from pathlib import Path
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_router_cycle import _journal
target=Path(sys.argv[1]).resolve()
target.mkdir(parents=True,exist_ok=False)
store=ram_admission_store(target/'store')
prompt="Which shelf holds the missing sketch? I haven't said which room or which sketch."
run=ask_moc(prompt,admissions_path=store,save=False,grounded=True)
(target/'ordinary.json').write_text(json.dumps(run,indent=2))
root=_journal(store)
end=time.monotonic()+180
while time.monotonic()<end:
    rows=[json.loads(f.read_bytes()) for f in (root/'done').glob('*.json')]
    result=next((r for r in rows if r['kind']=='inquiry'),None)
    if result:
        assert set(result.get('five_w',{}))=={'what','who','where','when','why'},result
        assert result['decision']=='proposed' and not result['rules']
        (target/'result.json').write_text(json.dumps(result,indent=2))
        print(result['five_w'],flush=True)
        break
    time.sleep(1)
else:
    print([(f.name,json.loads(f.read_bytes()).get("last_error")) for f in (root/'pending').glob('*.json')])
    raise RuntimeError("No five-W review completed within three minutes")
