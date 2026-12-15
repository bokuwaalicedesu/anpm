"""Find the first parser rejection for declared positives missed by the frozen router."""
from pathlib import Path
import json
import sys
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
sys.path.insert(0,str(ROOT/"scripts"))
sys.path.insert(0,str(ROOT/"research/scene-renderer"))
from scene_binding import _tokens,_shape_words,_rgb
from scene_constraints import parse,PortIndex,OutsideGrammar
from scene_pathways import decode
packed=next((HERE.parents[1]/"2026-12-12-scene-pathways/measurements/store/scene-pathways-v1").glob("*.bin"))
_,descriptor,_=decode(packed.read_bytes())
index=PortIndex(descriptor["ports"],_shape_words,_rgb)
panel=json.loads((HERE/"panel.json").read_text())
rows=json.loads((HERE/"after/verified.json").read_text())["rows"]
details=[]
for case,row in zip(panel["cases"],rows):
    if row["expected"]!="local" or row["actual"]!="defer":
        continue
    tokens=_tokens(case["prompt"])
    try:
        parse(tokens,index)
    except OutsideGrammar as err:
        tb=err.__traceback__
        while tb.tb_next:tb=tb.tb_next
        frame=tb.tb_frame
        details.append({"id":case["id"],"first_rejection":frame.f_code.co_name,"source_line":tb.tb_lineno,
                        "phrase":frame.f_locals.get("clause") or " ".join(tokens[:7])})
    else:
        details.append({"id":case["id"],"first_rejection":"parsed; check equivalence with the learned invariant"})
(HERE/"misses.json").write_text(json.dumps(details,indent=2,ensure_ascii=False)+"\n")
