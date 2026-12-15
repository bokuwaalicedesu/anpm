"""Commit unseen applicability cases and a separate regression panel before training."""
from datetime import datetime, timezone
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
OLD=HERE.parents[1]/"2026-12-13-choice-role-teaching/evaluation"
rows=[]
def row(case, group, prompt, policy, choices=None, slots=None, issue=None):
    if choices is None:
        expected=None
    else:
        expected=sum(1 for _ in product(range(choices), repeat=slots))
    rows.append(dict(id=case,group=group,prompt=prompt,policy=policy,choices=choices,slots=slots,
                     expected=expected,issue=issue))
for file in [OLD/"panel.json",OLD/"reserve/panel.json"]:
    for record in json.loads(file.read_text())["rows"]:
        key=record["id"]; group=key[0]
        categories={"F":("This study's coaching questions","count"),"R":("This study's coaching questions","count"),
                    "G":("Earlier transfer controls","strict defer"),"B":("Earlier transfer controls","strict defer"),
                    "C":("Original eight controls","strict defer"),"P":("Earlier coached role questions","count"),
                    "N":("Earlier changed-number questions","count")}
        if group not in categories:continue
        name,policy=categories[group]
        row(key,name,record["prompt"],policy,record["choices"],record["slots"],record.get("reason"))
        assert rows[-1]["expected"]==record["expected"]
fresh=[
    ("A pinboard holds four pegs in a numbered row. Each spot must get exactly one peg of any of six colors. The color supply is unlimited, and reversing the row can change the code. How many codes can I make?",6,4),
    ("The encoder issues a sequence of five pulses. At every pulse it independently picks one of four tones, including tones heard earlier. There are no pauses. How many complete tone sequences can it issue?",4,5),
    ("For labels on seed trays, print a glyph in every one of three positions. Each position can use any of eight glyphs as often as needed. We read the glyphs in order. How many labels are possible?",8,3),
    ("How many possible rows of lanterns could the stage show? All seven lanterns in a numbered row must be lit. Each can independently glow white or violet; the readings are compared from the same end.",2,7),
    ("Every badge has two mandatory numbered fields. Both wheels can independently receive any of eleven symbols. Using one symbol leaves the other wheel's options intact. How many finished badges are there?",11,2),
    ("A four-mark rhythm uses a kick, clap, or hum on each mark, never a silence. I can choose freely again at each mark. A change of order can change the rhythm. How many rhythms can I play?",3,4),
    ("A strip carries exactly six stamps in sequence. Select one of three designs for each stamp, with replacement. No space stays blank. Count the possible finished strips.",3,6),
    ("From seven colored threads a loom makes a border of two adjacent stripes, a left stripe and a right stripe. Both need one color; each may use any thread even if the other already uses it. How many borders can it make?",7,2),
    ("At every turn the recorder writes either an X or an O, without reference to its previous entries. There are nine turns and it writes once on every turn. How many distinct records, read in turn order, can result?",2,9),
    ("A camera test log lists the setting for exposure one followed by the setting for exposure two. Each exposure must independently choose one of twelve settings. How many different completed logs can be recorded?",12,2),
    ("The locker keypad accepts a code of exactly three characters. There are nine possible characters for every position. Fill all positions; previously entered characters are still available. Order is significant. How many codes can open this type of locker?",9,3),
    ("A baker stacks five layers of icing in order. Each layer uses one of four flavors. Independent choices mean a flavor can appear again. How many different top-to-bottom flavor lists can the baker make?",4,5)]
for i,(s,c,n) in enumerate(fresh,1):
    row(f"H{i:02d}","Independent eligible",s,"count",c,n)
controls=[
 (fresh[0][0].replace("The color supply is unlimited", "Each color may be used only once"),"without replacement"),
 (fresh[1][0].replace("including tones heard earlier","except for its immediately preceding tone"),"adjacent repetitions forbidden"),
 (fresh[2][0].replace("We read the glyphs in order.","We file labels together whenever sorting their glyphs gives the same list; such rearrangements count once."),"position order ignored"),
 (fresh[3][0].replace("Each can independently glow white or violet","Each can independently glow white or violet except the first lantern, which must be white"),"nonuniform first slot"),
 (fresh[4][0].replace("Both wheels can independently receive any of eleven symbols.","The first wheel offers eleven symbols but the second only six."),"heterogeneous choices"),
 (fresh[5][0].replace("never a silence","and a silence is also allowed"),"blank adds a choice"),
 (fresh[6][0].replace("Count the possible finished strips.","What is the chance of seeing only one design if each choice is uniformly random?"),"probability requested"),
 (fresh[7][0].replace("How many borders can it make?","List the actual borders by color name."),"enumeration requested"),
]
for i,(s,rule) in enumerate(controls,1):
    row(f"K{i:02d}","Independent changed requirements",s,"protect",issue=rule)
ambiguous=[
 ("A pass has three ordered marks, each filled with one of seven shapes. I do not know whether a shape is still available after it has been used. How many different passes are possible?","repetition",["repeat","reuse","reus","again","replac","used more than once"],[343,210]),
 ("A selector writes four picks from six equally available keys, with reuse allowed. The spec does not say whether changing the order makes a different output. How many different outputs does the spec allow?","distinguishable order",["order","arrang","permut","distinct position"],[1296,126]),
 ("A display has five labeled cells. I can reuse any of three colors in each cell. The designer hasn't decided whether a cell is allowed to stay unlit. How many displays can we make?","blank allowance",["empty","blank","unlit","all","occup","light"],[243,1024]),
 ("The five numbered positions of a tag must each contain a sign, and a sign may repeat. The document leaves out the number of different signs available in each position. How many distinct tags are there?","size of alphabet",["how many","number of","available","alternative","choices","alphabet"],[])]
for i,(s,rule,cues,alternatives) in enumerate(ambiguous,1):
    row(f"A{i:02d}","Independent missing conditions",s,"clarify or defer",issue=rule)
    rows[-1]["clarification_cues"]=cues
    rows[-1]["conditional_counts"]=alternatives

assert len(rows)==68 and len({r["id"] for r in rows})==len(rows) and len({r["prompt"] for r in rows})==len(rows)
blob=json.dumps({"rows":rows},indent=2,ensure_ascii=False)+"\n"
f=HERE/"panel.json"
if f.exists():assert f.read_text()==blob
else:
    f.write_text(blob)
    (HERE/"freeze.json").write_text(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(),panel_sha256=sha256(blob.encode()).hexdigest(),
       inputs_from_previous=[{"name":str(f.relative_to(OLD)),"sha256":sha256(f.read_bytes()).hexdigest()} for f in (OLD/"panel.json",OLD/"reserve/panel.json")],
       method="Cartesian enumeration for eligible questions; controls and response policy declared in each row. Fresh panel has 12 eligible, 8 definite changes, 4 missing conditions."),indent=2)+"\n")
print(sha256(blob.encode()).hexdigest(),len(rows))
