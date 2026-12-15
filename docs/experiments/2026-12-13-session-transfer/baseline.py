from pathlib import Path
import json, os, time
from moc_client import ask_moc
from moc_admission import ram_admission_store

here=Path(__file__).resolve().parent
panel=json.loads((here/"panel.json").read_text())
s=ram_admission_store(here/"store-before")
question=panel["session_A"][0][2]
started=time.perf_counter()
r=ask_moc(question,grounded=True,admissions_path=s,save=False,general_max_tokens=1024)
data={k:r.get(k) for k in ("id","route","prompt","answer","admission","program","prompt_rows","decode_rows","native","router_feedback")}
n=data.pop("native") or {}
data["native"]={k:n.get(k) for k in ("id","finish_reason","answer","prompt_rows","decode_rows","elapsed_ms")}
data["wall_ms"]=(time.perf_counter()-started)*1000
data["runtime"]="Original stateless ask_moc, fresh empty isolated store."
(here/"baseline.json").write_text(json.dumps(data,indent=2)+"\n")
print(data)
