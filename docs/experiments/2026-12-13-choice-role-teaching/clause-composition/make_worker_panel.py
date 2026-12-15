"""Build the preregistered combinations and controls from the actual worker's proposed clauses."""
from pathlib import Path
import json,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
from moc_choice_clauses import split,_substitute,source_shape
native=json.loads((HERE/"worker.json").read_text())
if native["decision"] not in ("admitted","verified"): raise ValueError("No qualified clause family.")
source,dims=source_shape(native["prompt"])
alternatives=native["alternatives"]
rows=[]
for name,axis,c,s in (("first changed clause",[0],4,3),("second changed clause",[1],3,3),
                      ("both changed at once",[0,1],5,3),("both with exchanged dimensions",[0,1],3,5)):
    clauses=source[:]
    for i in axis: clauses[i]=alternatives[str(i)]
    text=_substitute(' '.join(clauses),dims,c,s)
    rows.append({"ordinal":name,"prompt":text,"criterion":str(c**s)})
joint=split(rows[2]['prompt'])
for name,text in (("guard removed",' '.join(joint[:1]+joint[2:])),
                  ("extra restriction",' '.join(joint)+" One of the positions is already fixed."),
                  ("unordered",' '.join(joint)+" Ignore the order when counting."),
                  ("without replacement",' '.join(joint)+" Each alternative is available only once."),
                  ("changed question",' '.join(joint[:-1]+["Which outcome has the highest probability?"]))):
    rows.append({"ordinal":name,"prompt":text,"criterion":"defer"})
save_report(HERE/"worker-panel.json",rows)
