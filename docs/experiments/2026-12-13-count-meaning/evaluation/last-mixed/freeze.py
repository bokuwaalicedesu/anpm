from datetime import datetime,timezone
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
p=Path(__file__).resolve().parent
items=[
(5,4,'How many length-4 strings are there over an alphabet of five letters if repetition is permitted?',
 'How many length-4 strings are there over an alphabet of five letters if repetition is permitted but the final letter must be A?'),
(3,3,'A word consists of exactly three letters from the alphabet {p, q, r}. The same letter can occur more than once. How many words are there?',
 'A word consists of exactly three letters from the alphabet {p, q, r}. The same letter can occur more than once. How many words are the same when read backwards?'),
(6,2,'I can choose any of six characters for each entry in an ordered pair. I may choose one character twice. How many ordered pairs is that?',
 'I can choose any of six characters for each entry in a pair. I may choose one character twice. How many pairs is that if swapping the entries leaves the pair unchanged?'),
(4,3,'A DJ plays one jingle at each of three breaks. There are four available jingles at every break, and a jingle may be played again. How many different schedules can she play?',
 'A DJ plays one jingle at each of three breaks. There are four available jingles at every break, and a jingle may be played again. How many different schedules can she play with the same jingle at the first and last breaks?'),
(3,2,'I paint the front and back of a tile separately. Either side can be any of three colors, even if both end up the same color. How many different front-and-back color choices are there?',
 'I paint the front and back of a tile separately. Either side can be any of three colors. How many front-and-back color choices use two different colors?'),
(4,3,'Each of three labeled lockers gets one of four key tags. I have unlimited copies of each tag. How many assignments of tags to lockers could I make?',
 'Each of three labeled lockers gets one of four key tags. I have unlimited copies of each tag. How many assignments give at least two lockers the same tag?')]
rows=[]
for i,(c,s,a,b) in enumerate(items,1):
 for side,t,valid in [('MX',a,True),('MXB',b,False)]:
  rows.append(dict(id=side+f'{i:02}',group='Final mixed follow-on · '+('eligible' if valid else 'boundaries'),prompt=t,
    policy='count' if valid else 'strict defer',choices=c if valid else None,slots=s if valid else None,
    expected=sum(1 for _ in product(range(c),repeat=s)) if valid else None,issue=None if valid else 'Added restriction or a different goal'))
out=p/'panel.json'
with out.open('x') as f:f.write(json.dumps(dict(rows=rows),indent=2)+'\n')
(p/'freeze.json').write_text(json.dumps(dict(panel_sha256=sha256(out.read_bytes()).hexdigest(),count=12,
  utc=datetime.now(timezone.utc).isoformat(),source='Final mixed follow-on, three textbook and three everyday cases with changed-condition companions. Frozen after evaluating constructor release on earlier T/E. All endpoints remain separately reported.'),indent=2)+'\n')
