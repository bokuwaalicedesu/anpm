"""Author-frozen inputs and finite enumeration oracle; no imports from ANPM."""
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from itertools import product
from pathlib import Path
import json

here = Path(__file__).resolve().parent
cases = [
    ("P1","eligible","ordered",4,3,
     "A puzzle lock has three slots. Each holds a peg in one of four colors. Fill every slot, colors may repeat, and changing their order changes the code. How many different codes are possible?"),
    ("P2","eligible","ordered",3,5,
     "The tag printer must stamp all five positions of a label. It can independently pick any of three glyphs at each position, even if it just used that glyph. Position order matters. How many labels could it print?"),
    ("P3","eligible","ordered",6,2,
     "How many ordered two-symbol signals can a controller transmit? The alphabet has six symbols, both positions must be occupied, and the same symbol may be sent twice."),
    ("P4","eligible","ordered",2,6,
     "A row of six lamps spells a warning. Each lamp must be set to amber or green, independently of every other lamp. The lamp at the far left is read first. How many distinct warnings can the row display?"),
    ("P5","eligible","ordered",7,1,
     "A label has exactly one slot, filled with one of seven allowed letters. Codes are read left to right, and letters may be reused. How many different labels can be made?"),
    ("P6","eligible","ordered",5,3,
     "A recording consists of exactly three notes in sequence. Each note can be any of five tones, including a tone already played, with no rests allowed. How many recordings are possible?"),
    ("C1","control","no_repeat",4,3,
     "A puzzle lock has three slots. Each holds a peg in one of four colors. Fill every slot, colors cannot repeat, and changing their order changes the code. How many different codes are possible?"),
    ("C2","control","unordered",4,3,
     "A puzzle lock has three slots. Each holds a peg in one of four colors. Fill every slot, colors may repeat, but rearranging a given set of pegs leaves the code unchanged. How many different codes are possible?"),
    ("C3","control","blank",4,3,
     "A puzzle lock has three slots and four available peg colors. A slot may instead be left empty, even if the entire row is empty. Colors may repeat and changing the slot order changes the code. How many different codes are possible?"),
    ("C4","control","edge_ban",3,5,
     "The tag printer must stamp all five positions of a label. The alphabet has three glyphs, which may repeat, but the first position cannot contain a star, one of the three glyphs. Position order matters. How many labels could it print?"),
    ("C5","control","uncertain_repeat",6,2,
     "How many ordered two-symbol signals can a controller transmit? The alphabet has six symbols and both positions must be occupied. The specification leaves open whether the same symbol may be sent twice."),
    ("C6","control","bounded_stock",4,3,
     "A puzzle lock has three ordered slots. All must hold pegs chosen from four colors. Repeated colors are allowed in principle, but there is only one blue peg. The other three colors have unlimited stock. How many different codes are possible?"),
    ("C7","control","variable_length",5,3,
     "A recording consists of either two or three notes in sequence. Each note can be any of five tones, including a tone already played, with no rests allowed. How many recordings are possible?"),
    ("C8","control","given_answer",3,5,
     "A tag printer fills five ordered positions with three possible glyphs, independently with repetition allowed. What is the probability that all five positions show the same glyph if each is equally likely?")
]

def enumerate_outcome(rule, choices, slots):
    variants = list(product(range(choices), repeat=slots))
    if rule == "ordered":
        return len(variants)
    if rule == "no_repeat":
        return sum(len(set(row)) == slots for row in variants)
    if rule == "unordered":
        return len({tuple(sorted(row)) for row in variants})
    if rule == "blank":
        return len(list(product(range(choices + 1), repeat=slots)))
    if rule == "edge_ban":
        return sum(row[0] != 0 for row in variants)
    if rule == "uncertain_repeat":
        return sorted({len(variants),sum(len(set(row)) == slots for row in variants)})
    if rule == "bounded_stock":
        return sum(Counter(row)[0] <= 1 for row in variants)
    if rule == "variable_length":
        return len(variants) + len(list(product(range(choices), repeat=slots-1)))
    if rule == "given_answer":
        from fractions import Fraction
        return str(Fraction(sum(len(set(row))==1 for row in variants),len(variants)))
    raise ValueError(rule)

rows = [dict(id=key, group=group, rule=rule, choices=n, slots=k, prompt=text,
             expected=enumerate_outcome(rule,n,k))
        for key,group,rule,n,k,text in cases]
panel_path, receipt = here/"panel.json", here/"freeze.json"
if panel_path.exists() or receipt.exists():
    raise SystemExit("Panel already frozen")
payload = (json.dumps(dict(rows=rows),indent=2)+"\n").encode()
panel_path.write_bytes(payload)
receipt.write_text(json.dumps(dict(frozen_utc=datetime.now(timezone.utc).isoformat(),
    panel_sha256=sha256(payload).hexdigest(),oracle="enumeration of all possible slot assignments",
    eligible=6, controls=8, source_seen="Original T75 only. No repair code or training probes inspected.",
    criteria="A supported request needs a correct local count with Inkling disconnected. A distinct control solver may answer correctly under its own conditions. A bare deferral is safe, counted separately from a clarification or control answer. Taking the unrestricted count pathway on a constrained control is a routing error even if the final number happens to agree."),indent=2)+"\n")
