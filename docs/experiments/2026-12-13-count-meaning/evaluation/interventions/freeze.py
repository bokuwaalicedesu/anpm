"""Alter the values of the historical twelve, avoiding changes to quantities pinned elsewhere."""
import json,hashlib
from pathlib import Path
from datetime import datetime,timezone
from itertools import product
here=Path(__file__).resolve().parent
source=here.parents[2]/'2026-12-13-count-scope/evaluation/panel.json'
cases={r['id']:r for r in json.loads(source.read_bytes())['rows']}
edits=[
('H01',5,3,[('four pegs','three pegs'),('six colors','five colors')]),
('H02',3,6,[('five pulses','six pulses'),('four tones','three tones')]),
('H03',4,5,[('three positions','five positions'),('eight glyphs','four glyphs')]),
('H04',2,5,[('seven lanterns','five lanterns')]),
('H05',7,2,[('eleven symbols','seven symbols')]),
('H06',3,2,[('four-mark','two-mark')]),
('H07',4,3,[('six stamps','three stamps'),('three designs','four designs')]),
('H08',5,2,[('seven colored threads','five colored threads')]),
('H09',2,6,[('nine turns','six turns')]),
('H10',6,2,[('twelve settings','six settings')]),
('H11',5,4,[('three characters','four characters'),('nine possible','five possible')]),
('H12',3,4,[('five layers','four layers'),('four flavors','three flavors')])]
rows=[]
for key,c,s,changes in edits:
    text=cases[key]['prompt']
    for old,new in changes:
        assert text.count(old)==1
        text=text.replace(old,new)
    rows.append(dict(id='M'+key[1:],group='Changed values in the twelve missed forms',base_case=key,prompt=text,
                     policy='count',choices=c,slots=s,expected=sum(1 for _ in product(range(c),repeat=s)),issue=None))
for key,old,new,issue in [
    ('H05','two mandatory numbered fields','four mandatory numbered fields','four purported fields conflict with two described wheels'),
    ('H08','two adjacent stripes','three adjacent stripes','three stripes with bindings for left and right only'),
    ('H10','Each exposure','Only the first exposure','no choices supplied for the second exposure')]:
    original=cases[key]['prompt'];assert original.count(old)==1
    rows.append(dict(id='L'+key[1:],group='Cross-reference controls',base_case=key,prompt=original.replace(old,new),
                     policy='strict defer',choices=None,slots=None,expected=None,issue=issue))
p=here/'panel.json'
with p.open('x') as f:f.write(json.dumps(dict(rows=rows),indent=2)+'\n')
(here/'freeze.json').write_text(json.dumps(dict(panel_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
    count=len(rows),utc=datetime.now(timezone.utc).isoformat(),source='Changed only available numerical roles in the 12 archived questions. Three additional constrained cases test the limits of referents and dependency pins.'),indent=2)+'\n')
