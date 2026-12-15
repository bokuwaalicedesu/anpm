"""Additional role check only for explicitly matching regular -s plurals."""
import json
from pathlib import Path
import sys

root=Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent))
import grade

arm=sys.argv[1]
cases=json.loads((root/"panel.json").read_bytes())
# The older English heuristic guesses a -y singular for all -ies endings.
# Use the declared singular when the observed word is literally its +s form.
regular={ports[k].casefold()+"s":ports[k] for row in cases if (ports:=row.get("expected_ports"))
         for k in ("known_item","target_item") if not ports[k].endswith("s")}
original=grade.original.noun
def noun(word):
    return original(regular.get(word.casefold(),word))
grade.original.noun=noun
results=grade.score("recombine", arm)
(root/(arm+".verified.json")).write_text(json.dumps(results,indent=2)+"\n")
print(arm, [(v["id"],v["answer"] if v["confirmed"] else v["grade"]) for v in results if v["eligible"]])
print(arm,"control deferrals", sum(not v["eligible"] and v["route"]=="deferred" for v in results))
