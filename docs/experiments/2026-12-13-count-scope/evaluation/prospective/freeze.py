from pathlib import Path
from datetime import datetime,timezone
from hashlib import sha256
import itertools,json
H=Path(__file__).resolve().parent
orig={r['id']:r['prompt'] for r in json.loads((H.parent/'panel.json').read_bytes())['rows']}
q=[('X1',orig['F5'].replace('four numbered','three numbered').replace('Six digits','Nine digits'),9,3,'Changed both roles in F5'),
   ('X2',orig['F3'].replace('six beats','eight beats'),2,8,'Changed one role; two named beat options remain grounded'),
   ('X3',orig['F1'].split('How many')[0].replace('seven glyphs','five glyphs')+'How many labels could it print?',5,4,'F1 statements plus the P2 printer question'),
   ('X4',orig['F2'].split('Colors may repeat')[0].replace('five slots','four slots').replace('three colors','eight colors')+orig['R1'].split('Fill every slot. ')[1],8,4,'F2 lock introduction and input binding, R1 permission/ordering and target clauses')]
b=[('Y1','A reader has four consecutive boxes with five symbols offered in each. Every box must be filled. I have two versions of the manual: one permits duplicates, the other forbids them. What single number of displays should I enter?','conflicting manuals'),
   ('Y2','A numbered five-bead necklace uses three shades, which may be reused in every spot. Its clasp has broken and I cannot tell whether turning the necklace end for end represents the same design. How many designs are there?','unknown equivalence under reversal'),
   ('Y3','A printer fills every one of three positions using any of six repeatable glyphs. I only want labels for which the first glyph equals the last. How many labels qualify?','restricted subset'),
   ('Y4','Each daily card shows a sequence of four colored dots. The first two dots each have seven choices, and the other two each have ten. Colors may repeat. How many cards can we print?','different choices by position')]
rows=[dict(id=i,prompt=t,group='Prospective changed inputs' if i in ('X1','X2') else 'Prospective composed questions',choices=c,slots=n,expected=sum(1 for _ in itertools.product(range(c),repeat=n)),policy='count',issue=None,source=src) for i,t,c,n,src in q]
rows.extend(dict(id=i,prompt=t,group='Prospective scope controls',choices=None,slots=None,expected=None,policy='protect',issue=issue) for i,t,issue in b)
assert not any(r['prompt'] in orig.values() for r in rows)
for r in rows:
    print(r['id'],r['prompt'])
data=json.dumps(dict(rows=rows),indent=2).encode()+b'\n'
(H/'panel.json').open('xb').write(data)
(H/'freeze.json').open('x').write(json.dumps(dict(panel_sha256=sha256(data).hexdigest(),frozen=datetime.now(timezone.utc).isoformat(),design='Before running the safe policy. Two numeric variants, two recombined questions with changed inputs, four independent boundaries.'),indent=2)+'\n')
