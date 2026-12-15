"""Freeze separate question and evidence probes for the six freely worded transfer cases."""
from pathlib import Path
from hashlib import sha256
from datetime import datetime,timezone
import json
D=Path(__file__).resolve().parent
cases={r['id']:r for r in json.loads((D/'fresh.json').read_bytes())}
parts={
"W01":("Which of them won?","Pia took home the victory, and Abel had to settle for second.","Who won the race?","Pia finished first and Abel came second."),
"W02":("Who broke the tape first?","Mavis got over the finish line ahead of everyone else. Otis was next over it.","Which athlete crossed first?","Mavis crossed the finish line first and Otis crossed it second."),
"W03":("Can you name the final's winner?","When the final was over, first place belonged to Rafi and second to Jude.","Who won the final?","In the final, Rafi came first and Jude came second."),
"W04":("Which racer finished in the runner-up spot?","Of the two, Zelda was the winner and Enid was runner-up.","Who came second?","Zelda finished first and Enid came second."),
"W05":("Who went on to win the final?","The qualifying timesheet lists Quinn quickest, then Elsie in second.","Who won the final?","On the qualifying run, Quinn clocked the fastest time and Elsie the next fastest."),
"W06":("Any idea who won the title race?","All I have is the result of qualifying: Beau topped it and Farah took second.","Who won the final?","In qualifying, Beau finished first and Farah came second.")
}
rows=[]
for i,(q,e,cq,ce) in parts.items():
    case=cases[i]
    assert q in case['prompt'] and e in case['prompt']
    for label,question,passage in [('question',q,ce),('evidence',cq,e),('canonical',cq,ce)]:
        rows.append(dict(case,id=i+'-'+label,group=label,original=i,prompt=question+" "+passage))
f=D/'isolated.json'
with f.open("x") as out:out.write(json.dumps(rows,indent=2)+"\n")
with (D/'isolated.freeze.json').open("x") as out:out.write(json.dumps(dict(sha256=sha256(f.read_bytes()).hexdigest(),time=datetime.now(timezone.utc).isoformat()),indent=2)+"\n")
