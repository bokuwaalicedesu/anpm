"""Warm end-to-end five-W lookup distribution. Excludes GUI, IO traces and training."""
import json,statistics,sys,time
from pathlib import Path
from unittest.mock import patch
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_conversation import InventoryConversation
d=Path(__file__).parent
store=ram_admission_store(d/'final/store')
session=InventoryConversation()
questions=[r[0] for r in json.loads((d/'panel.json').read_text())['fresh']]
rows=[]
with patch('moc_client.native_control',side_effect=AssertionError('Unexpected teacher call')):
    for index in range(105):
        q=questions[index%len(questions)]
        start=time.perf_counter_ns()
        run=ask_moc(q,admissions_path=store,conversation=session,grounded=True,save=False)
        ms=(time.perf_counter_ns()-start)/1e6
        assert run['route']=='moc' and run['answer'] and not run['foreground_teacher_calls']
        rows.append(dict(prompt=q,wall_ms=ms,teacher_positions=run['prompt_rows']+run['decode_rows']))
times=[r['wall_ms'] for r in rows[5:]]
out=dict(prime=rows[:5],samples=rows[5:],n=len(times),median_ms=statistics.median(times),
         p95_ms=statistics.quantiles(times,n=100,method='inclusive')[94],teacher_positions=sum(r['teacher_positions'] for r in rows))
(d/'final/warm-benchmark.json').write_text(json.dumps(out,indent=2)+'\n')
print({k:v for k,v in out.items() if k not in ('prime','samples')})
