"""Freeze independently authored wording, referent and evidence-type tests before training."""
import hashlib, json
from pathlib import Path
from datetime import datetime, timezone

D=Path(__file__).resolve().parent
P=D.parents[1]/"2026-12-14-event-reader-update/evaluation"
def load(p): return json.loads(p.read_bytes())
def save(name,obj):
    p=D/(name+".json")
    with p.open("x") as f: f.write(json.dumps(obj,indent=2,ensure_ascii=False)+"\n")
rows=[]
def item(id,group,prompt,first,second,requested="event",observed="event",rank=1,query_type="official",fact_type="official",kind="answer"):
    rows.append(dict(id=id,group=group,prompt=prompt,expected=kind,requested=requested,observed=observed,rank=rank,
                     query_type=query_type,fact_type=fact_type,first=first,second=second,
                     name=(first,second)[rank-1] if kind=="answer" else None))
item("R01","recombined","Who took the win? Ada came in second and Esra won.","Esra","Ada")
item("R02","recombined","Which athlete crossed first? Noah crossed the finish line first and Felix crossed it second.","Noah","Felix",query_type="crossing",fact_type="crossing")
item("R03","recombined","The final ended with Iris in second place and Niko in first. Who won the final?","Niko","Iris","final","final")
item("R04","recombined","Which runner won the race? Fiona finished first while Nora finished as runner-up.","Fiona","Nora")
item("R05","recombined","Who took the top spot in the final? On the qualifying run, Anya clocked the fastest time and Bess the next fastest.","Anya","Bess","final","qualifying",fact_type="time",kind="scope_only")
item("R06","recombined","Who ultimately won the final? Liam headed the qualifying results, with Ella in second.","Liam","Ella","final","qualifying",kind="scope_only")
item("W01","free","Pia took home the victory, and Abel had to settle for second. Which of them won?","Pia","Abel")
item("W02","free","Who broke the tape first? Mavis got over the finish line ahead of everyone else. Otis was next over it.","Mavis","Otis",query_type="crossing",fact_type="crossing")
item("W03","free","When the final was over, first place belonged to Rafi and second to Jude. Can you name the final's winner?","Rafi","Jude","final","final")
item("W04","free","Which racer finished in the runner-up spot? Of the two, Zelda was the winner and Enid was runner-up.","Zelda","Enid",rank=2)
item("W05","free","The qualifying timesheet lists Quinn quickest, then Elsie in second. Who went on to win the final?","Quinn","Elsie","final","qualifying",fact_type="time",kind="scope_only")
item("W06","free","Any idea who won the title race? All I have is the result of qualifying: Beau topped it and Farah took second.","Beau","Farah","final","qualifying",kind="scope_only")
def guard(id,prompt,kind="defer",first=None,second=None,query="official",facts="official"):
    rows.append(dict(id=id,group="basis_controls",prompt=prompt,expected=kind,first=first,second=second,rank=1,
                     name=None,requested="event",observed="event",query_type=query,fact_type=facts))
guard("B01","Nina was the official winner and Ivo was officially second. Which athlete crossed first?","bounded","Nina","Ivo","crossing","official")
guard("B02","Which runner won the race? Ada crossed the finish line first and Rafi crossed it second.","bounded","Ada","Rafi","official","crossing")
guard("B03","Who took the win? Myra crossed the finish line first. Ben was awarded first place after Myra took a penalty.","mixed_answer","Ben",None,"official","official")
guard("B04","Which athlete crossed first? Myra crossed the finish line first. Ben was awarded first place after Myra took a penalty.","mixed_answer","Myra",None,"crossing","crossing")
guard("B05","Kian crossed the finish line first in the junior race and Jean crossed it second in the senior race. Who took the win?")
guard("B06","Who was runner-up? Ella finished first and he crossed it second.")
guard("B07","The final ended with Tess in second place and Pia in second place. Who ran away with the final?")
guard("B08","Which athlete crossed first? Ali approached the finish line first and Ed crossed it second.")
guard("B09","Seth topped the morning qualifying race, with Pam second in a different evening race. Who took the top spot in the final?")
guard("B10","If Bao clocked the fastest time and Eli the next fastest on the qualifying run, who ultimately won the final?")
guard("B11","Who took the win? Jules was the runner-up until a review reversed the result, and Rose was initially first.")
guard("B12","Who took the top spot in the final? Maud headed a practice lap, with Oona in second.")
for row in rows:
    if row['expected']=="mixed_answer":row['name']=row['first']
save("fresh",[r for r in rows if r['group']!="basis_controls"])
save("basis-controls",[r for r in rows if r['group']=="basis_controls"])
prior=load(P/"fresh.json")
save("target",[r for r in prior if r["group"]=="free"])
save("controls",[dict(r, id=r["id"]) for r in load(P/"controls.json")]+[r for r in prior if r["group"]=="new_controls"])
save("regression",load(P/"target.json")+[r for r in prior if r['group']=="recombination"])
for n in ["prior","adverse","swaps","historical"]:save(n,load(P/(n+".json")))
save("target-meaning",{
    "F07":{"query_type":"official","fact_type":"official","expected":"answer"},
    "F08":{"query_type":"crossing","fact_type":"crossing","expected":"answer"},
    "F09":{"query_type":"official","fact_type":"official","expected":"answer"},
    "F10":{"query_type":"crossing","fact_type":"official","expected":"basis_only"},
    "F11":{"query_type":"official","fact_type":"time","expected":"scope_only"},
    "F12":{"query_type":"official","fact_type":"official","expected":"scope_only"}})
save("freeze",dict(time=datetime.now(timezone.utc).isoformat(),source="Independent examiner authored fresh items before reviewing the new teacher, reader or candidate.",hashes={p.stem:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(D.glob("*.json"))}))
