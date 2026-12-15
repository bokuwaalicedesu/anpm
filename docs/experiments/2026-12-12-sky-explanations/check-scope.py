"""Replay the admission boundary on recorded native answers, without a second teacher call."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/'scripts'))
from moc_admission import ram_admission_store
from moc_explanation_inference import admit_observation
from moc_explanation_memory import catalog,measure
from moc_task_router import describe_task
rows=[]
with TemporaryDirectory() as temp:
    store=ram_admission_store(Path(temp))
    for name,should_admit in [('sky-08',False),('spoons-05',False),('sky-cold',True),('spoons-cold',True)]:
        saved=json.loads((HERE/'live-v3'/f'{name}.json').read_bytes())
        assert saved['route']=='inkling' and saved['teacher_id'] and saved['teacher_finish']=='eos'
        native=dict(id=saved['teacher_id'],route=saved['route'],mode='control',answer=saved['answer'],
                    prompt=saved['prompt'],finish_reason=saved['teacher_finish'])
        before=len(catalog(store))
        try:
            receipt=admit_observation(store,saved['prompt'],native)
        except ValueError as error:
            admitted=False;reason=str(error)
        else:
            admitted=receipt['changed'];reason='verified and admitted'
        after=len(catalog(store))
        assert admitted==should_admit and after-before==int(should_admit), (name,reason)
        rows.append(dict(trace=f'live-v3/{name}.json',native_id=saved['teacher_id'],previous=saved['admission']['decision'],
                         revised=reason,before_topics=before,after_topics=after,teacher_calls=0,
                         facets=describe_task(saved['prompt'])['facets'],
                         answer_sha256=sha256(saved['answer'].encode()).hexdigest()))
(HERE/'scope-replay.json').write_text(json.dumps(rows,indent=2)+'\n')
print([(r['trace'],r['previous'],r['revised']) for r in rows])
