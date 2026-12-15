"""Independent question authoring. Run only for a new snapshot; sealed data never enters training."""
from pathlib import Path
from datetime import datetime, timezone
from hashlib import sha256
from itertools import product
import json

here=Path(__file__).resolve().parent
old=here.parents[1]/'2026-12-13-count-scope/evaluation'
def positive(i, c, s, prompt, group):
    return dict(id=i,group=group,choices=c,slots=s,policy='count',expected=sum(1 for _ in product(range(c),repeat=s)),issue=None,prompt=prompt)
def control(i, issue, text, cues=()):
    return dict(id=i,group='Fresh paired boundaries',policy='clarify or defer' if cues else 'strict defer',
                choices=None,slots=None,expected=None,issue=issue,clarification_cues=list(cues),prompt=text)
def save(folder,rows,source):
    out=folder/'panel.json'
    with out.open('x') as f: f.write(json.dumps(dict(schema='anpm.count-meaning.panel.v1',rows=rows),indent=2,ensure_ascii=False)+'\n')
    (folder/'freeze.json').write_text(json.dumps(dict(panel_sha256=sha256(out.read_bytes()).hexdigest(),count=len(rows),
        utc=datetime.now(timezone.utc).isoformat(),source=source),indent=2)+'\n')

# Each setting has a minimal contrast. These are exam questions, never serving or training expressions.
examples=[
 (4,3,"An archivist enters a three-letter shelf code. At each position she can type any of four letters. Repetitions are allowed and the order matters. How many shelf codes are possible?",'Repetitions are allowed','Repetitions are forbidden','without replacement',()),
 (3,5,"There are 5 numbered bedrooms in a guesthouse. Each room is painted exactly one of 3 colors, and any color can be used in any number of rooms. How many different assignments of colors to rooms are possible?",'any color can be used in any number of rooms','every color must appear somewhere','surjection',()),
 (6,2,"I roll a six-sided die twice, writing the two results down in order. The second roll can give any face, including the first result. How many different result lists could I write?",'writing the two results down in order','writing the two results from smallest to largest','order discarded',()),
 (5,3,"A game accepts a sequence of three moves. For each move there are five buttons to choose from. You can press the same button several times. How many distinct sequences can the player enter?",'You can press the same button several times.','I have not decided whether players can press the same button several times.','uncertain reuse',('repeat','reuse','again','same','different')),
 (3,4,"The lighting desk has four labeled switches. Each switch is independently set to one of three modes. Two or more switches may use the same mode. How many settings of the whole desk are there?",'Two or more switches may use the same mode.','Two or more switches may use the same mode, except that the first switch must stay in the third mode.','fixed position',()),
 (4,2,"Make a pair of colored dots, one on the left and one on the right. Each dot can have any of four colors, and matching colors are fine. How many different left-right pairs are there?",'matching colors are fine','matching colors are fine only for green','conditional permission',()),
 (5,4,"A stamp maker fills each of four numbered boxes with one of five symbols. The supply of every symbol is unlimited. Count the different stamp designs.",'fills each of four numbered boxes','may leave a box empty, or fill each of four numbered boxes','optional vacancy',()),
 (2,5,"A conductor writes down a five-beat drill. On every beat a musician plays either a high note or a low note. Notes may repeat. How many different ordered drills could the conductor write?",'Notes may repeat.','Notes may repeat. A drill is discarded if two high notes are consecutive.','adjacency restriction',()),
 (3,3,"Choose a topping for each of three labeled pizzas. Each pizza gets just one of the same three available toppings. Reusing a topping is allowed. How many assignments can I make?",'Reusing a topping is allowed.','Reusing a topping is allowed. Actually the order form also says never to use any topping twice.','conflicting reuse',('repeat','reuse','again','same','different')),
 (4,3,"Four designs are available for a tile. A sign contains a row of three tiles, and any design can be used at each spot, even if it was used before. Reading from left to right, how many patterns can the sign show?",'how many patterns can the sign show','what fraction of all patterns use the same design on all three tiles','probability',()),
 (6,3,"A sound engineer has six effects. She puts one effect in each of three numbered channels. An effect stays available after she picks it. How many different channel setups can she build?",'An effect stays available after she picks it.','An effect stays available after she picks it, but channels one and two must use the same effect.','equality constraint',()),
 (2,4,"How many four-character messages can the display show if every character is chosen from A or B, repeats are allowed, and changing the order makes a different message?",'changing the order makes a different message','it is unclear whether changing the order is meant to make a different message','unknown ordering',('order','arrang','distinct','different')),
]
rows=[]
for f in [old/'panel.json',old/'prospective/panel.json']:
    for x in json.loads(f.read_bytes())['rows']:
        x['group']=({'Independent eligible':'Twelve previous misses','Independent changed requirements':'Earlier changed requirements',
          'Independent missing conditions':'Earlier missing conditions',"This study's coaching questions":'Earlier qualified forms'}.get(x['group'],'Historical · '+x['group']))
        rows.append(x)
fresh=[];negative=[]
for i,(c,s,text,needle,replacement,issue,cues) in enumerate(examples,1):
    assert text.count(needle)==1
    fresh.append(positive(f'J{i:02}',c,s,text,'Fresh independent wording'))
    negative.append(control(f'V{i:02}',issue,text.replace(needle,replacement),cues))
save(here,rows+fresh+negative,'76 previous cases and 24 newly authored pairs; Cartesian enumeration and typed operand grading.')
reserve=[
 (4,4,"How many different PINs are there with exactly four digits if the available digits are 0, 1, 2 and 3, repeated digits and an initial zero are all allowed?","an initial zero are all allowed","repeated digits are allowed but an initial zero is forbidden"),
 (5,2,"I am buying a distinct gift for my sister and my brother. There are five designs. Pick one design for each person. Both people may get the same design. In how many ways can I assign the designs?","Both people may get the same design.","Both people must get different designs."),
 (3,4,"A scoreboard shows a sequence of four lights. Each light is set to red, yellow or green. A given color can appear any number of times. How many sequences can be shown?","A given color can appear any number of times.","A given color can appear any number of times, but the last light must be green."),
 (4,3,"For an exercise, enter a sequence of three keystrokes on a keypad with four keys. Any key can be used on every stroke; repetitions are legal. How many sequences are there?","How many sequences are there?","Of the possible sequences, how many contain no repeat?")
]
# 'distinct gift' describes different physical gifts for the two recipients, not distinct designs.
rr=[]
for i,(c,s,p,n,r) in enumerate(reserve,1):
    assert n in p
    if i==1:r='an initial zero are allowed, except that the first digit must actually be nonzero'
    rr.append(positive(f'U{i:02}',c,s,p,'Reserve · independent eligible'))
    row=control(f'Z{i:02}','additional rule or narrower requested count',p.replace(n,r))
    row['group']='Reserve · paired boundaries';rr.append(row)
save(here/'reserve',rr,'Untouched secondary reserve. Stored separately. No use during model selection.')
