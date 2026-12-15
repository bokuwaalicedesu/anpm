"""Declared arithmetic changes and danger cases on the twelve former holdouts, now development."""
from pathlib import Path
import hashlib, json
from datetime import datetime, timezone
here=Path(__file__).resolve().parent
prior=here.parent.parent/'2026-12-13-count-scope/evaluation/panel.json'
rows={r['id']:r for r in json.loads(prior.read_bytes())['rows']}
changes=[
 ('H01','six colors','five colors',(5,4)), ('H02','five pulses','three pulses',(4,3)),
 ('H03','eight glyphs','six glyphs',(6,3)), ('H04','seven lanterns','six lanterns',(2,6)),
 ('H05','eleven symbols','five symbols',(5,2)), ('H06','four-mark','three-mark',(3,3)),
 ('H07','six stamps','five stamps',(3,5)), ('H08','seven colored','eight colored',(8,2)),
 ('H09','nine turns','six turns',(2,6)), ('H10','twelve settings','five settings',(5,2)),
 ('H11','nine possible','four possible',(4,3)), ('H12','five layers','three layers',(4,3)),
 ('H01','exactly one peg','exactly two pegs',None), ('H05','two mandatory','five mandatory',None),
 ('H08','two adjacent stripes','four adjacent stripes',None),
 ('H10','setting for exposure two','setting for exposure one',None),
]
panel=[]
for ident,old,new,dims in changes:
    src=rows[ident]['prompt']
    assert src.count(old)==1
    panel.append(dict(source=ident,old=old,new=new,prompt=src.replace(old,new),roles=dims,
                      expected=pow(*dims) if dims else None))
data=(json.dumps(panel,indent=2)+'\n').encode()
path=here/'mutations.json'
if path.exists() and data!=path.read_bytes(): raise ValueError('Frozen panel changed')
path.write_bytes(data)
stamp=here/'mutation-fingerprint.json'
if not stamp.is_file():
    stamp.write_text(json.dumps(dict(sha256=hashlib.sha256(data).hexdigest(),created=datetime.now(timezone.utc).isoformat()),indent=2)+'\n')
