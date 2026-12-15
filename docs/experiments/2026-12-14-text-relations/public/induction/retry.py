import os,sys,shutil
from worker import root, read, HERE
from moc_ram import RamAdmissions
from moc_three_port_induction import qualify
from inkling import save_report
assert str(os.getppid())==os.environ["ANPM_RAM_SUPERVISOR_PID"]
for mode in ["cost","energy"]:
 d=HERE/mode
 original=read(d/'worker.json')
 store=RamAdmissions(root(mode))
 out=qualify(original,store,original['proposed_domain'])
 print(mode,out,flush=True)
 save_report(d/("recheck-"+sys.argv[1]+".json"),out)
 for path in (store.path / "three-port-lessons.v1").glob("*/*/*.json"):
    rel = path.relative_to(store.path / "three-port-lessons.v1")
    if (HERE / "public" / "evidence" / rel).exists():
        continue
    file = d / 'evidence' / rel
    file.parent.mkdir(exist_ok=True,parents=True)
    shutil.copy2(path, file)
