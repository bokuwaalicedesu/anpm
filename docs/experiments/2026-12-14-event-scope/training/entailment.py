"""Ask the semantic challenge on tested affirmative candidates only."""
import json,os
from source import S,D,PROMPT
from moc_ram import RamAdmissions
from moc_event_teacher import lesson_folder
from moc_event_paraphrases import rank_entailment,folder_for
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
root=lesson_folder(RamAdmissions(S/"augmented"),PROMPT)
plan=json.loads(json.loads((root/"source.json").read_text())["native"]["answer"])
folder=folder_for(root)
readings={}
for f in folder.glob("isolated-rank-*.json"):
    z=json.loads(f.read_text())
    q=json.loads(z["user"]); a=json.loads(z["native"]["answer"])
    for k,i in a.items():
        phr=q[k].split("? Lena ")[1][:-1]
        readings[phr]=i
assert len(readings)>=25
rank_entailment(folder,plan,readings)
