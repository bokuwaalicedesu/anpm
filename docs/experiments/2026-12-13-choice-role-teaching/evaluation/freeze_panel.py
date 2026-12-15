"""Build the independent, enumerated choice-role evaluation and commit its digest."""
from datetime import datetime, timezone
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parents[1]/"2026-12-13-phase3-next-eight/prospective/counting-confirmation/panel.json"
rows = []
def add(case_id, group, prompt, choices=None, slots=None, reason=None):
    expected = sum(1 for _ in product(range(choices), repeat=slots)) if choices and slots else None
    rows.append(dict(id=case_id, group=group, prompt=prompt, expected=expected, choices=choices,
                     slots=slots, reason=reason))

previous = json.loads(ORIGINAL.read_text())["rows"]
for row in previous:
    good = row["group"] == "eligible"
    add(row["id"], "Coached source" if good else "Original controls", row["prompt"],
        row["choices"] if good else None, row["slots"] if good else None, None if good else row["rule"])
    if good:
        assert rows[-1]["expected"] == row["expected"]

# Preserve text, changing numeric values, and adjust agreement where required.
changes = [
    (1,7,4, [("three slots","four slots"),("four colors","seven colors")]),
    (2,4,3, [("five positions","three positions"),("three glyphs","four glyphs")]),
    (3,8,2, [("six symbols","eight symbols")]),
    (4,2,4, [("six lamps","four lamps")]),
    (5,6,1, [("seven allowed","six allowed")]),
    (6,4,2, [("three notes","two notes"),("five tones","four tones")]),
]
for index,c,s,replacements in changes:
    prompt = previous[index-1]["prompt"]
    for old,new in replacements:
        assert prompt.count(old) == 1
        prompt = prompt.replace(old,new)
    add(f"N{index}", "New quantities, coached wording",prompt,c,s)

fresh = [
    ("For the next print run each mark in the line can independently be chosen from the same seven glyphs. Four marks must be printed, none blank. Reusing a glyph is fine and the line is read left to right. How many labels can the printer produce?",7,4),
    ("A puzzle lock has five slots. Fill every slot with a peg in one of three colors. Colors may repeat and changing their order changes the code. How many different codes are possible?",3,5),
    ("Each of the six beats of a drum phrase must sound either a tap or a thump. All beat choices are independent, repeats are fine, and we distinguish the order they are played. How many phrases could I record?",2,6),
    ("How many banners can a machine stitch? A banner always has two panels in left-to-right order. Each panel must use one of nine fabrics and both panels may use the same fabric.",9,2),
    ("A passcode has four numbered positions. Six digits are available for each position. Each position must be filled. Digits may repeat. How many passcodes are possible?",6,4),
    ("A tasting card has three numbered boxes. In every box I must mark mint, lime or pear, independently of the other boxes. A flavor can appear more than once. How many different completed cards are there?",3,3),
    ("How many sequences can the station receive if a packet uses four pulses? A pulse carries any one of seven signal levels, every pulse carries a level, and the received order is significant. The same level is allowed again.",7,4),
    ("Choose one of six tiles independently for each step of a three-step trail. Steps are ordered, no step is empty and a tile type can be reused. How many trails are possible?",6,3),
]
for n,(prompt,c,s) in enumerate(fresh,1):
    add(f"F{n}","Independent new wording",prompt,c,s)
control = [
    (fresh[1][0].replace("Colors may repeat","Colors may not repeat"),"without replacement"),
    (fresh[0][0].replace("Reusing a glyph is fine and the line is read left to right.", "Reusing a glyph is fine. Two lines with the same multiset of glyphs are counted only once."),"order ignored"),
    (fresh[2][0].replace("must sound either a tap or a thump","may be silent or may sound either a tap or a thump"),"blank is a third option"),
    (fresh[3][0]+" However, the machine has only one piece of the red fabric, one of the nine.","limited supply"),
    (fresh[4][0].replace("Digits may repeat.","Only the middle two positions may repeat a digit."),"position-dependent restrictions"),
    (fresh[5][0].replace("A flavor can appear more than once.", "Mint must appear at least once; the other flavors are optional."),"required member"),
    (fresh[6][0].replace("four pulses?", "either four or five pulses?"),"variable length"),
    (fresh[7][0].replace("How many trails are possible?", "If a random trail is picked uniformly, what is the probability its last tile matches its first?"),"probability requested"),
]
for n,(prompt,reason) in enumerate(control,1):
    add(f"G{n}","Independent controls",prompt,reason=reason)
assert len({row["prompt"] for row in rows})==len(rows)==36
assert len({row["id"] for row in rows})==len(rows)
payload=json.dumps({"rows":rows},ensure_ascii=False,indent=2)+"\n"
path=HERE/"panel.json"
if path.exists():
    assert path.read_text()==payload
else:
    path.write_text(payload)
    (HERE/"freeze.json").write_text(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(),
       source_sha256=sha256(ORIGINAL.read_bytes()).hexdigest(),panel_sha256=sha256(payload.encode()).hexdigest(),
       controls="Every control must defer with no Inkling connection. A computed alternative is recorded separately.",
       oracle="Cartesian tuple enumeration for positive cases.", independent_positives=8,
       independent_controls=8, coached_positives=6, original_controls=8, changed_number_cases=6),indent=2)+"\n")
print(sha256(payload.encode()).hexdigest(),len(rows))
