"""Seal a second independent panel, reserving one post-development reveal."""
from datetime import datetime,timezone
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
here=Path(__file__).resolve().parent
examples=[
("A puzzle lock has two slots. Each holds a peg in one of six colors. Fill every slot. Colors may repeat, and changing their order changes the code. How many different codes are possible?",6,2),
("Before sending a batch the machine stamps three ordered marks. Each mark must be any one of eight glyphs. The palette is the same each time, glyphs may be reused, and blanks are forbidden. How many batches can be distinguished by their marks?",8,3),
("The suffix uses exactly four symbols, read from left to right, and there are five options for each. All positions must be filled. The choices do not constrain each other, so a symbol may recur. How many distinct suffixes can I write?",5,4),
("A weather station transmits five flashes in order. At each flash it must show either violet or amber, freely and independently of previous flashes. How many complete messages can it send?",2,5)]
negatives=[
(examples[0][0].replace("Colors may repeat","All peg colors must differ"),"no reuse"),
(examples[1][0].replace("blanks are forbidden","one mark may instead be blank"),"optional blank"),
(examples[2][0].replace("The choices do not constrain each other, so a symbol may recur.","The first symbol fixes the last symbol; the middle symbols are free."),"dependent position"),
(examples[3][0].replace("How many complete messages can it send?","How many complete messages use both colors?"),"required color pair")]
rows=[dict(id=f"R{i}", group="Reserve new wording", prompt=p, choices=c, slots=s,
           expected=sum(1 for _ in product(range(c),repeat=s)), reason=None) for i,(p,c,s) in enumerate(examples,1)]
rows.extend(dict(id=f"B{i}",group="Reserve controls",prompt=p,choices=None,slots=None,expected=None,reason=why)
            for i,(p,why) in enumerate(negatives,1))
other=json.loads((here.parent/"panel.json").read_text())["rows"]
assert len({c["prompt"] for c in [*rows,*other]})==len(rows)+len(other)
payload=json.dumps(dict(rows=rows),indent=2,ensure_ascii=False)+"\n"
if (here/"panel.json").exists():
    assert (here/"panel.json").read_text()==payload
else:
    (here/"panel.json").write_text(payload)
    (here/"freeze.json").write_text(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(),panel_sha256=sha256(payload.encode()).hexdigest()),indent=2)+"\n")
print(sha256(payload.encode()).hexdigest())
