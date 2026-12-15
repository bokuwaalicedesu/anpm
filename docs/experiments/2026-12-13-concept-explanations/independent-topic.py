import json,sys,time
from pathlib import Path
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_conversation import InventoryConversation
d=Path(__file__).parent
items=json.loads((d/'independent-topic.json').read_text())
session=InventoryConversation()
store=ram_admission_store(d/'final/store')
results=[]
for prompt,want,meaning in items:
    start=time.perf_counter()
    run=ask_moc(prompt, admissions_path=store,conversation=session,save=False,grounded=True,general_max_tokens=1400)
    record={k:run.get(k) for k in ('prompt','answer','route','concept_explanation','admission','native','qualification','prompt_rows','decode_rows','foreground_teacher_calls')}
    record.update(expected_route=want,expected_meaning=meaning,wall_ms=(time.perf_counter()-start)*1000)
    results.append(record)
    (d/'final/independent-topic.json').write_text(json.dumps(results,indent=2,ensure_ascii=False)+'\n')
    print(prompt,record['route'],record['admission']['decision'],flush=True)
