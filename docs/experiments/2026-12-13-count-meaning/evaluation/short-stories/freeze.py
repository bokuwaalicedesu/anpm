"""A separate six-case engineering slice, prospective for the next nominated counting release."""
from datetime import datetime,timezone
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
p=Path(__file__).resolve().parent
pairs=[
(4,3,'Leah makes a three-digit locker PIN. For each digit she can use 2, 4, 6 or 8. A digit may be used again. How many PINs can she make?',
'Leah makes a three-digit locker PIN. For each digit she can use 2, 4, 6 or 8. A digit may be used again. How many PINs start with 2?'),
(5,2,'Milo has a box with five buttons. He presses a button twice, choosing freely each time; it can be the same button. How many different ordered pairs of presses can he make?',
'Milo has a box with five buttons. He presses a button twice, but he never presses the same button twice. How many different ordered pairs of presses can he make?'),
(3,4,'A builder fills four numbered spaces with tiles. Each space gets one of three designs, and there are spare copies of every design. How many rows can she build?',
'A builder fills four numbered spaces with tiles. Each space gets one of three designs, and there are spare copies of every design. One space must match its neighbor. How many rows can she build?'),
(2,3,'Kim flashes a red or green lamp three times. The lamp can show the same color on consecutive flashes. How many different color sequences can Kim send?',
'Kim flashes a red or green lamp three times. The lamp can show the same color on consecutive flashes. What fraction of the sequences start with red?'),
(4,2,'A sign has a left panel and a right panel. Sam can put any of four shapes on either panel, including the same shape on both. How many different signs can Sam arrange?',
'A sign has a left panel and a right panel. Sam can put any of four shapes on either panel, including the same shape on both. If a sign and its mirror image are sold as one design, how many designs are there?'),
(6,3,'Nia picks a badge with three letter positions. Six letters are offered for each position, and a letter can appear more than once. How many badges could she choose?',
'Nia picks a badge with three letter positions. Six letters are offered for each position, and a letter can appear more than once. How many badges have no repeated letter?')]
rows=[]
for i,(c,s,pos,neg) in enumerate(pairs,1):
 for key,text,eligible in [('ST',pos,True),('STB',neg,False)]:
  rows.append(dict(id=key+f'{i:02}',group='Short narratives · '+('eligible' if eligible else 'boundaries'),
     prompt=text,choices=c if eligible else None,slots=s if eligible else None,
     expected=sum(1 for _ in product(range(c),repeat=s)) if eligible else None,
     policy='count' if eligible else 'strict defer',issue=None if eligible else 'Goal or allowed populations changed'))
b=p/'panel.json'
with b.open('x') as f:f.write(json.dumps(dict(rows=rows),indent=2)+'\n')
(p/'freeze.json').write_text(json.dumps(dict(panel_sha256=sha256(b.read_bytes()).hexdigest(),count=len(rows),
    utc=datetime.now(timezone.utc).isoformat(),source='Separate, predeclared six-case follow-on; naturally written short button, PIN and other position narratives. Every positive has a paired boundary. Engineer and native teachers did not see examples before scoring.'),indent=2)+'\n')
