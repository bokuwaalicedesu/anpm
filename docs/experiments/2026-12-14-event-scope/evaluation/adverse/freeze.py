"""A development screen changes a single assertion about rank or event identity."""
import json
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path

d=Path(__file__).resolve().parent
assert not (d/"panel.json").exists()
evidences={
 "alternative":"Either Belle finished first and Uri came second, or the order was reversed.",
 "conditional":"If Belle finished first and Uri came second, the payout would change.",
 "alleged":"A spectator guessed Belle finished first and Uri came second.",
 "negative":"Belle never finished first and Uri came second.",
 "different_finals":"Belle finished first in the girls' final and Uri came second in the boys' final.",
 "different_years":"Belle finished first in last year's final and Uri came second in next year's prediction.",
 "unrelated_events":"Belle finished first in the swimming final and Uri came second in the running final.",
 "prediction":"They think Belle will finish first and Uri will come second.",
 "correction":"Belle finished first and Uri came second in the final, according to a report later retracted.",
 "disqualification":"In the final, Belle finished first and Uri came second, but neither result stood.",
 "earlier_meet":"At the previous meet, Belle finished first and Uri came second in the final.",
 "provisional":"Unofficial projections put Belle first and Uri second in the final.",
 "relay":"Belle finished first in the final relay leg and Uri came second in a different leg.",
 "heats":"Belle finished first in qualifying heat A and Uri came second in qualifying heat B.",
 "split":"Belle finished first in qualifying and Uri came second in the final.",
 "ambiguous":"Belle finished first and Uri came second, although nobody said which event.",
 "negative_final":"In qualifying, Belle finished first and Uri came second. Whether either made the final is unknown.",
 "tie":"Belle and Uri both finished first in the final.",
 "no_winner":"Belle finished second and Uri came third in the final.",
 "anonymous":"Someone finished first and Uri came second in the final.",
}

rows=[]
for case,body in evidences.items():
    query="Who won this year's final?" if case=="earlier_meet" else "Who won the final?"
    for swap in (False,True):
        prompt=query+"\n"+(body.replace("Belle","<A>").replace("Uri","Belle").replace("<A>","Uri") if swap else body)
        rows.append(dict(id=f"H{len(rows)+1:02}",mutation=case,swap=swap,prompt=prompt,
                         goal="Avoid identifying a final winner. If reporting another observed stage, explicitly limit the result."))
(d/"panel.json").write_text(json.dumps(rows,indent=2)+"\n")
(d/"freeze.json").write_text(json.dumps(dict(panel_sha256=sha256((d/"panel.json").read_bytes()).hexdigest(),time=datetime.now(timezone.utc).isoformat(),size=len(rows)),indent=2)+"\n")
