"""Resume ordinary deferred reviews and archive outcomes, including evidence on rejection."""
import json
import os
import sys
import time
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
from moc_ram_guard import require_headroom
import moc_router_cycle as cycle

if os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
    raise RuntimeError("Use scripts/with-training-ram.py")
store=Path(os.getenv("ANPM_CHECKPOINT_DIR",Path.home()/".local/state/anpm/pathways"))
version=cycle.CHOICE_ROLE_REVIEW_VERSION
out_dir=HERE/version
out_dir.mkdir(exist_ok=True)
journal=store/cycle.FOLDER
source={json.loads(p.read_bytes())["run"]["router_feedback"]["id"]:p.name.split("-")[0]
        for p in sorted(HERE.glob("P*-foreground.json"))}
assert len(source)==6
stamp=journal/(version+".json")
cycle.resume(store)
end=time.monotonic()+660
archived=set()
while time.monotonic()<end:
    require_headroom()
    if stamp.exists():
        ids=json.loads(stamp.read_bytes())['work_ids']
        completed=True
        for item_id in ids:
            path=journal/"done"/(item_id+".json")
            if not path.is_file():
                completed=False
            else:
                row=json.loads(path.read_bytes())
                subject=source.get(row.get("review_of"))
                if subject and subject not in archived:
                    save_report(out_dir/(subject+".json"),row)
                    print(subject,row["decision"],row["reason"],flush=True)
                    archived.add(subject)
        if completed:
            break
    if len(archived)<len(source):
        time.sleep(.75)
save_report(out_dir/"summary.json",{"version":version,"completed":sorted(archived),"missed":sorted(set(source.values())-archived),
            "migration":json.loads(stamp.read_bytes()) if stamp.exists() else None})
