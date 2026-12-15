from pathlib import Path
import json
from hashlib import sha256
import moc_count_lesson as counter
here=Path(__file__).resolve().parent
data=json.loads((here/'panel.json').read_text())
rows=[]
for group in ('teaching','positive','negative'):
    for id_, prompt,*expected in data[group]:
        bound=counter.bind(prompt)
        rows.append({'id':id_,'group':group,'bound':bound is not None,
                     'contract':bound.context if bound else None})
out={'code_sha256':sha256(Path(counter.__file__).read_bytes()).hexdigest(),
     'panel_sha256':sha256((here/'panel.json').read_bytes()).hexdigest(),'rows':rows}
print(json.dumps(out,indent=2))
