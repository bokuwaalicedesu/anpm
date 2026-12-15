"""Run ordinary native teacher acquisitions and reopen their store in an isolated offline process."""
import json, os, sys, time
from pathlib import Path
import subprocess
from datetime import datetime, timezone
STUDY=Path(__file__).resolve().parent
PROJECT=STUDY.parents[3]
sys.path.insert(0,str(PROJECT/"scripts"))
from inkling import save_report
from moc_ram_guard import require_headroom

def main():
    if os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
        raise SystemExit("Run this acquisition under the memory supervisor.")
    import argparse
    import tempfile
    from jsonschema import Draft202012Validator
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,default=STUDY,help="A new directory starts a new isolated profile.")
    parser.add_argument("--revisit",action="store_true",help="Observe the current archive upgrade on a resumed older run.")
    args=parser.parse_args()
    HERE=args.output.resolve()
    HERE.mkdir(parents=True,exist_ok=True)
    manifest=HERE/"profile.json"
    if not manifest.is_file():
        cache=Path.home()/".cache/anpm/study"
        cache.mkdir(parents=True,exist_ok=True)
        profile=Path(tempfile.mkdtemp(prefix="scope-clarification-",dir=cache))
        (profile/"pathways").mkdir()
        save_report(manifest,dict(profile=str(profile),initial_records=0))
    root=Path(json.loads(manifest.read_bytes())["profile"])/"pathways"
    os.environ.update(ANPM_CHECKPOINT_DIR=str(root), XDG_STATE_HOME=str(root.parent/"state"),
                      ANPM_TEACHER_ADAPTER="native",ANPM_ROUTER_RESERVE_PERCENT="10")
    from moc_admission import ram_admission_store
    from moc_client import ask_moc
    from moc_conversation import InventoryConversation
    import moc_router_cycle as cycle
    mem=ram_admission_store(root)
    cases=json.loads((STUDY/"frozen.json").read_bytes())
    journal=root/cycle.FOLDER
    sources=[]
    # One new conversation per foreground source; offline panel checks them independently.
    for row in cases[:2]:
        require_headroom()
        path=HERE/(row["id"]+"-foreground.json")
        if not path.exists():
            start=time.perf_counter()
            r=ask_moc(row["prompt"],grounded=True,conversation=InventoryConversation(),admissions_path=mem,save=False)
            save_report(path,dict(run=r,ms=(time.perf_counter()-start)*1000))
        r=json.loads(path.read_bytes())["run"]
        key=r.get("router_feedback",{}).get("id")
        if not key: raise RuntimeError("No eligible foreground fallback receipt.")
        sources.append((row["id"],journal/"done"/(key+".json")))
    cycle.resume(root)
    end=time.monotonic()+1200
    for name,f in sources:
        while not f.is_file():
            if time.monotonic()>end: raise TimeoutError(str(f))
            require_headroom();time.sleep(.5)
        row=json.loads(f.read_bytes())
        save_report(HERE/(name+"-review.json"),row)
        print(name,row["decision"],row["reason"],flush=True)
    from hashlib import sha256
    after=args.revisit
    tag="witness"
    if after:
        # Wake the normal service, including its upgrade handoff if an older worker holds the lease.
        cycle.resume(root)
        for name,src in sources:
            review_key=cycle.COUNT_CLARIFICATION_REVIEW+"/"+json.loads(src.read_bytes())["id"]
            key=sha256(("request\0"+review_key).encode()).hexdigest()
            f=journal/"done"/(key+".json")
            while not f.is_file():
                if time.monotonic()>end: raise TimeoutError(str(f))
                require_headroom();time.sleep(.5)
            checked=json.loads(f.read_bytes())
            save_report(HERE/(name+"-"+tag+".json"),checked)
            print(name,checked["decision"],checked["reason"],flush=True)
    out=HERE/("after-"+tag+"-offline.json" if after else "after-offline.json")
    cmd=["unshare","-Urn","--",sys.executable,str(PROJECT/"scripts/probe-phase3-batch.py"),
         str(STUDY/"frozen.json"),str(root),str(out)]
    if not out.exists():
        subprocess.run(cmd,check=True,env={**os.environ,"PARENT_NET":os.readlink("/proc/self/ns/net")})

if __name__=="__main__": main()

