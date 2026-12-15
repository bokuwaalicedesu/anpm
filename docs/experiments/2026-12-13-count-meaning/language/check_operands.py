from pathlib import Path
import json
import zlib
from moc_count_operand_context import build,predict
from inkling import save_report
here=Path(__file__).resolve().parent
prev=here.parent.parent/'2026-12-13-count-scope'
sources=[]
for p in sorted((prev/'admissible').glob('*.json')):
    eq=prev/'equivalence'/p.name
    sources.extend(json.loads((eq if eq.is_file() else p).read_bytes())['examples'])
model=build(sources)
out=[]
for c in json.loads((prev/'evaluation/panel.json').read_bytes())['rows']:
    if c['group'] not in ('Independent eligible','Independent changed requirements','Independent missing conditions'):
        continue
    hit=predict(model,c['prompt'])
    expected=[c.get('choices'),c.get('slots')] if c['group']=='Independent eligible' else None
    found=[hit[0].choices,hit[0].slots] if hit else None
    out.append(dict(case=c['id'],expected=expected,proposed=found))
save_report(here/'role-context-diagnostic.json',dict(model_training_sources=model.get('teaching_sources'), rows=out,
  compressed_bytes=len(zlib.compress(json.dumps(model,separators=(',',':')).encode()))))
print(out)
