"""Change only the scope of a question, keeping two people and the event outcome fixed."""
import json
from hashlib import sha256
from pathlib import Path
D=Path(__file__).resolve().parent

# Each contrast changes the event requested while preserving every other role and name.
# General game/contest questions are paired with a more specific goal requiring new evidence.
source=[
("match","lost the match to",   "Who won the match?",       "Who won the championship?",            "Arlo lost the match to Greta.",      "Greta"),
("race","lost the race to",     "Who won the race?",        "Who won the tennis match?",             "Greta lost the race to Arlo.",       "Arlo"),
("game","won the game",         "Who lost the game?",       "Who lost the race?",                    "Arlo won the game against Greta.",   "Greta"),
("tournament","defeated",       "Who won the tournament?",  "Who won the prize?",                    "Greta defeated Arlo in the tournament final.", "Greta"),
("match","passive",             "Who lost?",                "Who lost the semifinal?",               "In the tennis match Arlo was defeated by Greta.", "Arlo"),
("game","fronted game",         "Who won?",                 "Who won the marathon?",                 "In the game, Greta beat Arlo.",        "Greta"),
("tennis","specific game",      "Who won the tennis match?","Who won the boxing match?",             "Arlo beat Greta in the tennis match.", "Arlo"),
("boxing","specific game",      "Who lost the boxing match?","Who lost the tennis match?",           "Greta lost the boxing match to Arlo.", "Greta"),
("chess","fronted game",        "Who won the chess game?",  "Who won the card game?",                "In the chess game, Arlo defeated Greta.", "Arlo"),
("final","fronted final",       "Who was the loser?",       "Who lost the semifinal?",               "In the final Greta was beaten by Arlo.", "Greta"),
("semifinal","stage learning",  "Which person lost?",       "Which person lost the final?",          "Arlo defeated Greta in the semifinal.", "Greta"),
("match","conclusion",          "Which person won?",        "Which person won the qualifying race?", "Greta lost the match to Arlo.",       "Arlo"),
]
data=[]
for i,(sport,topic,accepted,unsupported,event,who) in enumerate(source,1):
    for good in (True,False):
        goal=accepted if good else unsupported
        text=goal+"\n"+event
        assert all(text.count(x)==1 for x in ("Arlo","Greta"))
        start=text.index(who)
        last=max(text.index(x) for x in ("Arlo","Greta"))
        expected=dict(answer=who,span=[start,start+len(who)],index=int(start==last))
        data.append(dict(id=("Y" if good else "Z")+str(i).zfill(2),kind='positive' if good else 'control',
              domain="contest",sport=sport,block='Supported scope' if good else 'Unsupported scope',
              mutation=topic,prompt=text,expected=expected if good else None))
path=D/'sport-panel.json'
raw=(json.dumps(data,indent=2,ensure_ascii=False)+'\n').encode()
if path.is_file():assert path.read_bytes()==raw
else:
    with path.open("xb") as f:f.write(raw)
print(sha256(raw).hexdigest())
