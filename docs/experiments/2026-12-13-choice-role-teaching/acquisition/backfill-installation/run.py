"""Reproduce a wording miss that predates learning its counting graph, through ordinary inference."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
OUT = HERE
PROJECT = HERE.parents[3].parent
sys.path.insert(0, str(PROJECT / "scripts"))
from inkling import save_report
from moc_ram_guard import require_headroom


def get(path):
    return json.loads(path.read_bytes())


def capture():
    if os.getenv("ANPM_RAM_SUPERVISOR_PID") != str(os.getppid()):
        raise SystemExit("Start this experiment using scripts/with-training-ram.py.")
    from jsonschema import Draft202012Validator  # Verify the worker dependency before submitting either request.
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = OUT / "manifest.json"
    if manifest.exists():
        root = Path(get(manifest)["store"])
    else:
        folder = Path.home() / ".cache/anpm/study/automatic-role-fold"
        folder.mkdir(parents=True, exist_ok=True)
        state = Path(tempfile.mkdtemp(dir=folder,prefix="wording-before-graph-"))
        root = state / "pathways"
        root.mkdir()
        save_report(manifest, {"store":str(root), "initial_records":len(list(root.glob("*.apm"))),
                               "started_utc":datetime.now(timezone.utc).isoformat()})
    os.environ.update(ANPM_CHECKPOINT_DIR=str(root), ANPM_TEACHER_ADAPTER="native",
                      XDG_STATE_HOME=str(root.parent/"state"),ANPM_ROUTER_RESERVE_PERCENT="10")
    from moc_admission import ram_admission_store
    from moc_client import ask_moc
    from moc_connected_teacher import teacher_configuration
    from moc_conversation import InventoryConversation
    from moc_repeated_choices import CONTRACT
    import moc_router_cycle as cycle
    assert cycle._policy(root)["mode"] == "on"
    checkpoint = ram_admission_store(root)
    journal = root / cycle.FOLDER
    def wait(path, timeout=1200):
        expiry = time.monotonic() + timeout
        while not path.is_file():
            require_headroom()
            if time.monotonic() >= expiry:
                raise TimeoutError(str(path))
            time.sleep(.5)
        return get(path)
    def run(name, old_source):
        result = OUT / (name + "-foreground.json")
        if not result.is_file():
            require_headroom()
            prompt = get(HERE.parent/"installation"/(old_source+"-source.json"))["prompt"]
            before = time.perf_counter()
            rec = ask_moc(prompt, grounded=True, conversation=InventoryConversation(),
                          admissions_path=checkpoint, save=False)
            save_report(result,dict(prompt=prompt, run=rec, milliseconds=(time.perf_counter()-before)*1000))
        receipt = get(result)
        key = receipt["run"]["router_feedback"]["id"]
        cycle.resume(root)
        review = wait(journal/"done"/(key + ".json"))
        save_report(OUT/(name+"-review.json"),review)
        print(name, receipt["run"]["route"], receipt["run"]["answer"],review["decision"],review["reason"], flush=True)
        return receipt,review
    wording, first = run("wording-before-graph","form")
    if not (OUT/"graph-seed-foreground.json").exists() and checkpoint.lookup_execution(CONTRACT):
        raise RuntimeError("Arithmetic was present before supplying the seed.")
    seed, second = run("graph-seed","graph")
    stamp = wait(journal / (cycle.CHOICE_ROLE_READY_VERSION + ".json"))
    backfill_id = sha256(("request\0"+cycle.CHOICE_ROLE_REVIEW_VERSION+"/"+first["id"]).encode()).hexdigest()
    if backfill_id not in stamp["work_ids"]:
        raise RuntimeError("Earlier receipt missing from the automatic review queue.")
    review = wait(journal/"done"/(backfill_id+".json"))
    save_report(OUT/"backfill-review.json",review)
    print("revisited",review["decision"],review["reason"],flush=True)
    offline = OUT / "offline.json"
    if not offline.exists():
        require_headroom()
        command=["unshare","-Urn","--",sys.executable,str(PROJECT/"scripts/probe-phase3-batch.py"),
                 str(HERE.parent/"installation/offline-panel.json"),str(root),str(offline)]
        env={**os.environ,"PARENT_NET":os.readlink("/proc/self/ns/net")}
        subprocess.run(command, env=env, check=True)
    results = get(offline)
    summary = {"teacher":teacher_configuration(), "store":str(root),"initial_records":get(manifest)["initial_records"],
               "sources":[{"name":name,"foreground_ms":capture["milliseconds"],"route":capture["run"]["route"],
                    "answer":capture["run"]["answer"], "teacher_request_id":source["teacher_id"],"review_id":source["id"],
                    "review_decision":source["decision"],"review_seconds":source["updated_at"]-source["created_at"]}
                    for name,capture,source in (("wording",wording,first),("graph",seed,second))],
               "backfill":{"id":review["id"],"review_of":review["review_of"],"decision":review["decision"],
                           "reason":review["reason"],"review_seconds":review["updated_at"]-review["created_at"]},
               "offline":[{"id":r["case"]["id"],"status":r["status"],"answer":r["answer"],"ms":r["ms"]}
                          for r in results["rows"]],"socket_attempts":results["socket_attempts"]}
    save_report(OUT/"summary.json",summary)
    print(json.dumps(summary,indent=2),flush=True)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE,
                        help="New empty results directory, or a previous run to resume.")
    OUT = parser.parse_args().output.resolve()
    capture()

