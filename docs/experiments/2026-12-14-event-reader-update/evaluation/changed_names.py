"""Counterfactuals of the four fallback sources using frozen people, positions and clause orders."""
from hashlib import sha256
import json
from pathlib import Path
from datetime import datetime, timezone

D=Path(__file__).resolve().parent

def build():
    # Each tuple gives the two attested rank predicates and original question placement.
    families={
        "U01":("Who won the race?", "", "finished first", "came in second", "event"),
        "U02":("Which runner won the race?", "", "took first place", "finished second", "event"),
        "U03":("Who won the final?", "In the final, ", "came in first", "came in second", "final"),
        "U06":("Who won the final?", "During qualifying, ", "finished first", "finished second", "qualifying"),
    }
    panel=[]
    for source,(q,marker,p1,p2,scope) in families.items():
        for person in range(2):
            names = ("Mika","Lior") if not person else ("Lior","Mika")
            for order in range(2):
                clauses = [names[0]+" "+p1, names[1]+" "+p2]
                if order:
                    clauses.reverse()
                text = marker + " and ".join(clauses)+"."
                prompt = text+" "+q if source=="U02" else q+"\n"+text
                partial=scope=="qualifying"
                panel.append(dict(id=f"{source}-{person}{order}",source=source,group=source,prompt=prompt,
                    expected="scope_only" if partial else "answer", name=None if partial else names[0],
                    requested="final" if partial else scope,observed=scope,rank=1,ranks={scope:list(names)}))
    return panel

if __name__=="__main__":
    file=D/"changed-names.json"
    with file.open("x") as out:
        out.write(json.dumps(build(),indent=2)+"\n")
    with (D/"changed-names.freeze.json").open("x") as out:
        out.write(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(),sha256=sha256(file.read_bytes()).hexdigest()),indent=2)+"\n")
