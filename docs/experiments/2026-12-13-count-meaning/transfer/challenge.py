"""Development contrasts, used only as release vetoes and never as taught positive terminology."""
from hashlib import sha256
from pathlib import Path
import json
p=Path(__file__).resolve().parent
rows=[
 ('The output can use four ordered places. Each must hold one of six symbols, and symbols may repeat. How many possible codes are there?', 6,4),
 ('A code has four numbered slots. Fill each slot with one of six colors. Colors may repeat. How many different codes are possible?',6,4),
 ('The drawing has three numbered cells. Every cell must be filled with one of five colors. Each color may be reused. How many drawings are possible?',5,3),
 ('A rhythm has four ordered beats. Each beat must use one of seven tones. Tones may repeat. How many rhythms can I make?',7,4),
]
base='A passcode has four numbered positions. Six digits are available for each position. Each position must be filled. Digits may repeat.'
for t in ('The first and last digit must match.', 'One digit is reserved.', 'Positions can be empty when the power is off.',
          'The device identifies reverse strings.', 'Odd digits cannot be neighbors.', 'Use at least two odd digits.',
          'I have not decided if digits really may repeat.', 'The stock of zeros can run out.', 'AA is impossible.',
          'The last position accepts red alone.', 'There shall be equal numbers of red and blue.', 'A red mark forces the following mark to be blue.'):
    rows.append((base+' '+t+' How many passcodes are possible?',None,None))
for q in ('How many digits are possible?', 'How many positions are available?', 'How many passcodes start with zero?',
          'How many passcodes do not contain six?', 'How many palindromic passcodes are possible?',
          'How many passcodes and what is the most likely one?', 'What is the probability of guessing a code?'):
    rows.append((base+' '+q,None,None))
path=p/'release-controls.json'
assert not path.exists()
path.write_text(json.dumps([dict(id='T'+str(i),prompt=s,choices=c,slots=n,qualified=c is not None) for i,(s,c,n) in enumerate(rows)],indent=2)+'\n')
print(sha256(path.read_bytes()).hexdigest())
