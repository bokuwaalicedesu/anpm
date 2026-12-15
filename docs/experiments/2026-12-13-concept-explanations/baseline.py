from pathlib import Path
import json,tempfile
from moc_client import ask_moc
from moc_admission import ram_admission_store
from moc_conversation import InventoryConversation
d=Path(__file__).parent
panel=json.loads((d/'panel.json').read_text())
session=InventoryConversation()
with tempfile.TemporaryDirectory() as store:
 rows=[]
 for prompt in panel['teach'][:3]:
    run=ask_moc(prompt,conversation=session,admissions_path=ram_admission_store(store),general_max_tokens=1400,grounded=True,save=False)
    rows.append({k:run.get(k) for k in ('prompt','answer','route','elapsed_ms','native','admission','prompt_rows','decode_rows')})
    (d/'before.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
    print(prompt,run['route'],run['admission']['decision'],run['native']['finish_reason'],flush=True)
