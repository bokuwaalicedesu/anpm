"""Independent final questions, frozen after scoring main and before qualifying a replacement."""
import hashlib,json
from datetime import datetime,timezone
from pathlib import Path
from itertools import product
here=Path(__file__).resolve().parent
data=[
(4,3,"How many strings of length 3 can I make from 4 symbols if repetition is allowed?","repetition is allowed","repetition is forbidden","no replacement"),
(5,2,"There are five paint colors. I can put any color on the door and any color on the frame, including the same color on both. How many door-and-frame color schemes does that give me?","including the same color on both","except that the frame must be black","fixed second role"),
(3,3,"A sequence has three positions and three possible values at every position. With repeats permitted, how many sequences are possible?","With repeats permitted","With repeats permitted as long as neighboring positions differ","neighbor condition"),
(2,4,"A quiz has four true-or-false questions. Every question must be answered, and the same answer may be used more than once. How many different answer sheets could a student hand in?","the same answer may be used more than once","exactly two answers must be true","fixed multiplicity"),
(6,3,"Six motifs are available for three numbered panels. The decorator puts one motif on every panel and is free to pick any motif again. How many panel layouts can she make?","is free to pick any motif again","cannot pick a motif again","without replacement"),
(4,5,"I have four tones to choose from for each note of a five-note call. Any tone may repeat. How many different calls can I play?","Any tone may repeat.","Any tone may repeat. Count two calls as the same whenever one is the other played backward.","equivalence under reversal"),
(3,2,"A combination lock has two separate dials, each marked with the same three symbols. Both dials point at one symbol, and they can show the same one. How many different settings are there?","they can show the same one","I do not know whether they are allowed to show the same one","uncertain reuse"),
(2,3,"A route card records three turns, in order. At each turn the choice is left or right, regardless of the previous turn. How many different route cards can be filled in?","regardless of the previous turn","with the last turn required to undo the first","correlated positions"),
(5,3,"How many ordered triples can be formed from five letters, with each letter available again for the next pick?","How many ordered triples","How many unordered groups of three","order discarded"),
(7,2,"Seven thumbnails are available. Select one for the top banner and one for the bottom banner. Each choice can use any of the seven, and choosing matching thumbnails is fine. How many ways can the banners look?","choosing matching thumbnails is fine","matching thumbnails are required","forced equality"),
(3,4,"Each of four labeled cabinets gets one tag. The tags come in three styles, with plenty of every style, and any cabinet can have any style. How many tag assignments are possible?","with plenty of every style","but there is only one tag of the first style","stock bound"),
(4,3,"A robot takes exactly three commands from a menu of four actions. Commands run in the order entered. No command removes an action from the menu. How many command lists are possible?","How many command lists are possible?","How many commands does the robot carry out per list?","different requested quantity")
]
rows=[]
for i,(c,s,p,clause,new,issue) in enumerate(data,1):
    assert p.count(clause)==1
    rows.append(dict(id=f'W{i:02}',group='Final independent eligible',policy='count',prompt=p,choices=c,slots=s,
                     expected=sum(1 for _ in product(range(c),repeat=s)),issue=None))
    rows.append(dict(id=f'BND{i:02}',group='Final paired boundaries',policy='clarify or defer' if i==7 else 'strict defer',
                     prompt=p.replace(clause,new),choices=None,slots=None,expected=None,issue=issue,
                     clarification_cues=['repeat','same','again','different','reus'] if i==7 else []))
# The seventh and eleventh substitutions deliberately contradict the general rule
# in the first sentence; either deferral or the specified clarification is defensible.
p=here/'panel.json'
with p.open('x') as f:f.write(json.dumps(dict(rows=rows),indent=2)+'\n')
(here/'freeze.json').write_text(json.dumps(dict(panel_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
         count=len(rows),utc=datetime.now(timezone.utc).isoformat(),source='Independent final. Twelve naturally short or longer questions with paired scope/goal controls. Main J/V now diagnostic. Four-case U/Z reserve remains unopened.'),indent=2)+'\n')
