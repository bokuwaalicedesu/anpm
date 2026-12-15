import os
from worker import root, read, HERE
from moc_ram import RamAdmissions
from moc_three_port_teacher import directory, goal_pair, annotate, contrast
assert str(os.getppid())==os.environ["ANPM_RAM_SUPERVISOR_PID"]
for mode in ["cost","energy"]:
    q=read(HERE/mode/'worker.json')['prompt']
    store=RamAdmissions(root(mode))
    d=directory(store,q)
    try:
        uid, (yes,no)=goal_pair(d,q)
        new=q.replace(yes,no)
        print(yes,no,new,flush=True)
        s=directory(store,new)
        s.mkdir(parents=True,exist_ok=True)
        print(annotate(s,new),flush=True)
        print(goal_pair(s,new),flush=True)
        print(contrast(d,q,yes,no),flush=True)
    except ValueError as exc: print(str(exc))
