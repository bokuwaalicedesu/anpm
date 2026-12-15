import json,sys,statistics,time
from pathlib import Path
from moc_count_code_domain import CredentialReader,materialize,refresh
from moc_admission import ram_admission_store
from moc_count_scope_teacher import reviewed_rows
from moc_router_cycle import _save
here=Path(__file__).parent;st=ram_admission_store();model=materialize(st);reader=CredentialReader(model)
cases=json.loads((here/'code-exercises.json').read_bytes());output={}
for label in ('positive','boundary'):
    rows=[]
    for row in cases[label]:
        text=row if isinstance(row,str) else row[0]
        start=time.perf_counter();result=reader.read(text);us=(time.perf_counter()-start)*1e6
        found=[result[0].choices,result[0].slots] if result else None
        rows.append(dict(prompt=text,found=found,correct=found==(row[1:] if label=='positive' else None),us=us))
    output[label]=rows
print(list(model['types']),[(k,sum(v['correct'] for v in vs),len(vs)) for k,vs in output.items()])
for k,vs in output.items():
    for v in vs:
        if not v['correct']:print(k,v['prompt'],v['found'])
if '--publish' in sys.argv:
    cs=[]
    for p in sorted((st.path/'count-scope-evidence'/'calibration').glob('*.json')):cs+=json.loads(p.read_bytes())
    output['publication']=refresh(st,reviewed_rows(st),cs);print(output['publication'])
_save(here/'credential-qualification.json',output)
