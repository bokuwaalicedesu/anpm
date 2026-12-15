"""Independently authored follow-on panels, kept separate from earlier blind cohorts and lesson construction."""
from datetime import datetime,timezone
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
h=Path(__file__).resolve().parent
book=[
(3,4,'How many strings of length 4 can you make from the letters A, B, C if letters may repeat?',
     'How many strings of length 4 can you make from the letters A, B, C if adjacent letters must differ?'),
(5,3,'A finite alphabet has five letters. How many ordered triples of letters are there, allowing repetitions?',
     'A finite alphabet has five letters. How many ordered triples of letters are there, allowing repetitions but requiring the first letter to equal the last?'),
(4,2,'Count the length-two sequences over a four-symbol alphabet. The two symbols in a sequence may be the same.',
     'Count the length-two sequences over a four-symbol alphabet. Count a sequence and its reversal as the same answer.'),
(2,6,'A binary word has six positions, each holding a 0 or a 1. Bits may repeat. How many words are possible?',
     'A binary word has six positions, each holding a 0 or a 1. Bits may repeat. How many words have exactly one 1?'),
(6,2,'How many ordered pairs can be drawn from a set of six elements when choosing the same element twice is allowed?',
     'How many ordered pairs can be drawn from a set of six elements when choosing the same element twice is forbidden?'),
(3,5,'How many codes with exactly five symbols can be written using X, Y and Z? Repeated symbols are allowed.',
     'How many codes with exactly five symbols can be written using X, Y and Z? Repeated symbols are allowed, but X must occur.'),
(4,3,'I need the number of ordered 3-tuples from a set with 4 members. An entry may be used any number of times.',
     'I need the number of ordered 3-tuples from a set with 4 members. An entry may be used any number of times. How many of these tuples have three different entries?'),
(7,3,'Seven symbols are available for each of the three positions in a string. A symbol can be used again. What is the total number of strings?',
     'Seven symbols are available for each of the three positions in a string. A symbol can be used again. What is the probability that all three symbols match?')]
world=[
(4,3,'A café lets me choose one of four drinks for each of Monday, Tuesday and Wednesday. I can order the same drink again. How many three-day drink plans can I make?',
     'A café lets me choose one of four drinks for each of Monday, Tuesday and Wednesday. I can order the same drink again, but on Wednesday I must have tea. How many three-day drink plans can I make?'),
(3,4,'A scarf has four stripes from top to bottom. Each can be red, gold or white, and I may reuse any color. How many stripe patterns can I knit?',
     'A scarf has four stripes from top to bottom. Each can be red, gold or white, and I may reuse any color. How many stripe patterns use gold at least once?'),
(5,2,'Five songs are available to open and close our concert. We play exactly one at the start and one at the end. We may play the same song twice. How many programs are possible?',
     'Five songs are available to open and close our concert. We play exactly one at the start and one at the end. We may not play the same song twice. How many programs are possible?'),
(4,3,'For each of three named students I choose one of four sticker designs. Different students can get the same design. How many assignments are possible?',
     'For each of three named students I choose one of four sticker designs. Different students can get the same design. How many assignments give the first two students the same sticker?'),
(2,5,'Five numbered switches may each be either on or off, independently. How many different switch settings can I make?',
     'Five numbered switches may each be either on or off, independently. How many different switch settings use exactly two on positions?'),
(3,2,'I press one of three sound buttons for the first bell and again for the second bell. I can repeat a button. How many two-bell patterns can I play?',
     'I press one of three sound buttons for the first bell and again for the second bell. I can repeat a button. If reversing a pattern makes no difference, how many patterns are there?'),
(4,4,'Four dancers enter in a fixed order. Each chooses one of four poses, and several dancers may choose the same pose. How many different ordered entrances can they perform?',
     'Four dancers enter in a fixed order. Each chooses one of four poses, and several dancers may choose the same pose. How many different ordered entrances use all four poses?'),
(6,2,'Each of the left and right windows can display any of six posters. Copies are available, so both windows may show the same poster. How many displays are possible?',
     'Each of the left and right windows can display any of six posters. Copies are available, so both windows may show the same poster. The manager has not decided whether the two windows count as interchangeable. How many displays are possible?')]
for sub,source,short,title in [('textbook',book,'TX','Fixed-length finite sequences'),('everyday',world,'EV','Everyday independent selections')]:
 d=h/sub;rows=[]
 for n,(c,s,ex,control) in enumerate(source,1):
  for pre,text,eligible in [(short,ex,True),(short+'B',control,False)]:
   amb=not eligible and sub=='everyday' and n==8
   rows.append(dict(id=pre+f'{n:02}',group=title+(' · eligible' if eligible else ' · boundaries'),prompt=text,
        policy='count' if eligible else 'clarify or defer' if amb else 'strict defer',choices=c if eligible else None,slots=s if eligible else None,
        expected=sum(1 for _ in product(range(c),repeat=s)) if eligible else None,issue=None if eligible else 'Changed requested quantity or restriction',
        clarification_cues=['order','swap','left','different','interchange','reverse']))
 p=d/'panel.json'
 with p.open('x') as f:f.write(json.dumps(dict(rows=rows),indent=2)+'\n')
 (d/'freeze.json').write_text(json.dumps(dict(panel_sha256=sha256(p.read_bytes()).hexdigest(),count=len(rows),utc=datetime.now(timezone.utc).isoformat(),
   source='Narrow follow-on evaluation, prespecified after larger blind natural-language panel scored zero. No prospective text or results supplied to implementation. Separate textbook and everyday cohorts; every positive has a changed-condition companion.'),indent=2)+'\n')
