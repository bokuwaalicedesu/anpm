"""Read the actual personal history and the final worker decisions by durable ID."""
import json
from pathlib import Path
here=Path(__file__).resolve().parent
state=Path.home()/".local/state/anpm"
ids={"e188b0cdd54048408bdb1aa23abed9e1","4d7793b3a8e34f708fdde9636ef5e387"}
data=[]
for row in map(json.loads,(state/"moc-runs.jsonl").open()):
    if row["id"] not in ids:
        continue
    job=row["router_feedback"]["id"]
    target=state/"pathways/router-teaching-v1/done"/(job+".json")
    work=json.loads(target.read_text())
    data.append(dict(trace={k:row[k] for k in ("id","created_at","prompt","answer","reason","admission","router_feedback","elapsed_ms","ordinary_wall_ms")},
                     native={k:row["native"][k] for k in ("id","finish_reason","prompt_rows","decode_rows","engine_timings","elapsed_ms")},
                     review={k:work[k] for k in ("id","decision","reason","proposed_domain","rules","updated_at","probes")}))
assert {r["trace"]["id"] for r in data}==ids
(here/"original-history.json").write_text(json.dumps(data,indent=2)+"\n")
