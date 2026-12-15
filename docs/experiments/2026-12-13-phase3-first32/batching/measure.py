"""Measure prompt-window scheduling on the ordinary, durable ANPM teaching worker."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from statistics import median

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / "scripts"))
from inkling import save_report
from moc_admission import ram_admission_store
from moc_ram_guard import require_headroom
import moc_client
import moc_router_cycle as cycle

PRIVATE = Path.home() / ".cache/anpm/study/phase3-first32/batching"
PERSONAL = Path.home() / ".local/state/anpm/pathways"
BATCH = Path.home() / ".local/share/anpm/corpora/phase3-v1/batches/sizing-00033-00040.json"
BATCH_SHA = "1f843a59a2a2c6ee94fe9a4e923d25125961f6941607a8bca479a6895110a3cd"
ORDER = (8, 4, 1, 1, 4, 8)
TITLES = ("Unknown number of nickels", "Update an environment dictionary", "Constrained smart-home list",
          "Prime testing in Python", "Concise grassland email", "Summarize a parent's letter",
          "Explain an autumn-leaf observation", "Find the change after buying oranges")


def read(path):
    return json.loads(path.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(data):
    return sha(json.dumps(data, sort_keys=True, separators=(",", ":")).encode())


def markers(path, kind):
    return {p.stem: p for p in (path / cycle.FOLDER / kind).glob("*.json")}


def inventory(path):
    graphs = {p.name: sha(p.read_bytes()) for p in path.glob("*.apm")}
    auxiliary = {str(p.relative_to(path)): sha(p.read_bytes()) for p in path.rglob("*.bin")
                 if p.parent != path / cycle.FOLDER}
    bank = cycle.active_model(path)
    if "error" in bank:
        raise ValueError(bank["error"])
    files = [p for p in path.rglob("*") if p.is_file()]
    return {"graphs": len(graphs), "apm_bytes": sum(p.stat().st_size for p in path.glob("*.apm")),
            "graph_digest": fingerprint(graphs), "auxiliary_binary_digest": fingerprint(auxiliary),
            "rule_count": len(bank["rules"]), "conflicts": len(bank["conflicts"]),
            "bank_semantics": fingerprint([bank["rules"], bank["conflicts"]]),
            "generation": bank["generation"], "ssd_files": len(files),
            "ssd_bytes": sum(p.stat().st_size for p in files)}


def clone(source, target, ignored=None):
    """Publish a complete copy atomically. An interrupted temporary copy is never used."""
    import tempfile
    temp = Path(tempfile.mkdtemp(dir=target.parent))
    shutil.copytree(source, temp, dirs_exist_ok=True, ignore=ignored)
    temp.rename(target)


def safe_acquire(store, item, index):
    from unittest.mock import patch

    start_file = PRIVATE / "anchors" / str(index) / "start.json"
    if not start_file.exists():
        save_report(start_file, {"instant":datetime.now(timezone.utc).isoformat(),
                                 "prior_ids":sorted(markers(PERSONAL, "pending")),
                                 "began_epoch":time.time()})
    start = read(start_file)
    teacher = moc_client.native_control
    calls = []

    def capture(*args, **kwargs):
        key = fingerprint([str(a) for a in args] +
                          [{k: str(v) for k,v in kwargs.items() if k != "on_event"}])
        receipt_path = start_file.parent / (key + ".json")
        recovered = receipt_path.exists()
        if recovered:
            native = read(receipt_path)
        else:
            native = teacher(*args, **kwargs)
            save_report(receipt_path, {k:v for k,v in native.items() if k not in
                        ("trace","tokens","ids","sampled_ids","pieces","reasoning_content")})
        meter = {k:native.get(k) for k in ("id","route","finish_reason","prompt_rows","decode_rows",
                                            "elapsed_ms","teacher_provider","token_budget","engine_timings")}
        recovery = native.get("visible_recovery") or {}
        meter["visible_retry_status"] = recovery.get("status")
        meter["visible_attempts"] = [{k:a.get(k) for k in ("id","finish_reason","prompt_rows","decode_rows",
                                                        "elapsed_ms","token_budget")} for a in recovery.get("attempts",[])]
        calls.append(meter | {"recovered":recovered})
        return native

    tic = time.perf_counter()
    with patch.object(moc_client, "native_control", capture):
        result = moc_client.ask_moc(item["prompt"], instant=start["instant"], admissions_path=store,
                                    grounded=True, save=False)
    ms = (time.perf_counter() - tic) * 1000
    feedback = result.get("router_feedback") or {}
    if result.get("route") == "error" or feedback.get("decision") == "unavailable":
        raise RuntimeError({"index":index,"route":result.get("route"),"feedback":feedback,"reason":result.get("reason")})
    new = {k:v for k,v in markers(PERSONAL,"pending").items() if k not in start["prior_ids"]}
    observed_ids = {call["id"] for call in calls} | {c.get("request_id") for c in result.get("foreground_teacher_calls",[])}
    for key, path in new.items():
        packet = read(path)
        if packet.get("teacher_id") not in observed_ids and key != feedback.get("id"):
            raise RuntimeError("An unrelated user observation arrived during the panel")
    return {"ordinal":index,"id":item["id"],"title":TITLES[index-33],"source":item["source_component"],
            "prompt_sha256":sha(item["prompt"].encode()),"route":result.get("route"),
            "finish":(result.get("native") or {}).get("finish_reason"), "teacher_calls":calls,
            "ms":ms,"finished_epoch":time.time(),"feedback":feedback,
            "new_review_ids": sorted(new),
            "answer_sha256":sha((result.get("answer") or "").encode()),
            "admission":result.get("admission"),"graphs":inventory(PERSONAL)["graphs"]}


def acquire():
    if (HERE/"acquisition.json").exists():
        return
    rows = read(BATCH)
    if sha(BATCH.read_bytes()) != BATCH_SHA or rows["split"] != "train":
        raise ValueError("Frozen source mismatch")
    before = PRIVATE / "before"
    if not before.exists():
        if markers(PERSONAL, "pending"):
            raise RuntimeError("Another study already has pending work on the personal store")
        clone(PERSONAL, before)
    store = ram_admission_store(PERSONAL)
    started = time.time()
    anchors = []
    for ordinal, item in enumerate(rows["examples"], 33):
        require_headroom()
        path = HERE / "acquisition" / f"{ordinal}.json"
        if not path.exists():
            save_report(path, safe_acquire(store, item, ordinal))
        row=read(path)
        anchors.append(row)
        print("Source", ordinal, row["route"], round(row["ms"]), row["feedback"].get("decision"), flush=True)
    end = time.time()
    expected = {k for a in anchors for k in a["new_review_ids"]}
    if expected != set(markers(PERSONAL,"pending")):
        raise ValueError("Unexpected pending work in post-acquisition checkpoint")
    frozen = PRIVATE / "post-acquisition"
    if not frozen.exists():
        clone(PERSONAL, frozen)
    save_report(HERE/"acquisition.json", {"rows":anchors,"prompt_count":len(anchors),"batch_sha256":BATCH_SHA,
                "observed_wall_ms":1000*(end-started), "first_started_epoch":read(PRIVATE/"anchors/33/start.json")["began_epoch"],
                "finished_epoch":end,"foreground_sum_ms":sum(row["ms"] for row in anchors),
                "before":inventory(before), "after":inventory(frozen)})


def arm(number):
    path = HERE/"arms"/f"{number}.json"
    if path.exists():
        return read(path)
    size = ORDER[number-1]
    os.environ["ANPM_ROUTER_BATCH_SIZE"] = str(size)
    anchors = read(HERE/"acquisition.json")["rows"]
    frozen = PRIVATE/"post-acquisition"
    source = markers(frozen, "pending")
    personal = number == 1
    target = PERSONAL if personal else PRIVATE/f"arm-{number}"
    if not target.exists():
        # The scratch store receives the frozen observations one prompt window at a time.
        def exclude_pending(directory, names):
            return names if Path(directory) == frozen/cycle.FOLDER/"pending" else ()
        clone(frozen, target, exclude_pending)
    store = ram_admission_store(target)
    progress = PRIVATE/f"arm-{number}-progress.json"
    if not progress.exists():
        if personal and set(markers(target,"pending")) != set(source):
            raise RuntimeError("Personal store received additional work")
        save_report(progress, {"events":[], "groups":[], "done_before":list(markers(target,"done")),
                              "before":inventory(target),"started_epoch":time.time(),"index":0,"started_groups":{}})
    rec = read(progress)
    for i in range(rec["index"],len(anchors),size):
        group = anchors[i:i+size]
        gid = str(i)
        if gid not in rec["started_groups"]:
            rec["started_groups"][gid] = time.time()
            save_report(progress,rec)
        for row in group:
            if personal:
                continue
            for key in row["new_review_ids"]:
                packet = read(source[key])
                payload = {k:v for k,v in packet.items() if k not in ("id","created_at","attempts")}
                queued = cycle._enqueue(store, payload, kick=False)
                if queued["id"] != key:
                    raise ValueError("Replay changed the durable observation identity")
        while markers(target,"pending"):
            require_headroom()
            before = time.perf_counter()
            resp = cycle.drain(store,force=True)
            elapsed = (time.perf_counter()-before)*1000
            if resp.get("failed") or resp.get("decision") != "finished":
                raise RuntimeError(resp)
            rec["events"].append({"group":i//size+1,"ms":elapsed,"completed":resp["completed"],
                          "published":resp["published"],"ids":[item["id"] for item in resp.get("items",[])]})
            save_report(progress,rec)
        rec["groups"].append({"rows":[r["ordinal"] for r in group], "finished_epoch":time.time(),
                              "began_epoch":rec["started_groups"][gid]})
        rec["index"] = i+size
        save_report(progress,rec)
    finished = time.time()
    new_done = {k:v for k,v in markers(target,"done").items() if k not in set(rec["done_before"])}
    processed = {key for ev in rec["events"] for key in ev["ids"]}
    if set(new_done) != processed or sum(ev["completed"] for ev in rec["events"]) != len(new_done):
        raise RuntimeError("An outside worker or interrupted batch published a receipt outside the measured drains")
    rows = []
    for work_id, receipt_file in sorted(new_done.items()):
        data = read(receipt_file)
        brief = cycle._receipt_summary(data)
        owner = next((a for a in anchors if work_id in a["new_review_ids"] or
            data.get("teacher_id") in [c["id"] for c in a["teacher_calls"]]), None)
        rows.append({"id":work_id,"ordinal":owner["ordinal"] if owner else None,"kind":data["kind"],
                     "decision":data["decision"],"domain":data.get("proposed_domain"),"reason":data.get("reason"),
                     "teacher_positions":brief["teacher_positions"],"issued_epoch":data["created_at"],
                     "finished_epoch":data["updated_at"]})
    if any(r["ordinal"] is None for r in rows):
        raise RuntimeError("Could not attribute a generated child review to its corpus prompt")
    end_state = inventory(target)
    memory = store.measure()
    measured = 1000 * (finished-rec["started_epoch"])
    # Native acquisition is held fixed. Estimate dispatch delay across prompt-window collection.
    waits=[]; observed=[]
    for group in rec["groups"]:
        members = [a for a in anchors if a["ordinal"] in group["rows"]]
        for j,anchor in enumerate(members):
            related = [r for r in rows if r["ordinal"]==anchor["ordinal"]]
            if related:
                done=max(r["finished_epoch"] for r in related)
                measured_after_release = max(0,1000*(done-group["began_epoch"]))
                waits.append(measured_after_release + sum(r["ms"] for r in members[j+1:]))
                observed.append({"ordinal":anchor["ordinal"],"release_to_review_ms":measured_after_release,
                    "from_original_answer_ms":1000*(done-anchor["finished_epoch"]) if personal else None})
    summary={"arm":number,"block":1 if number<=3 else 2,"size":size,"personal":personal,"review_wall_ms":measured,
             "first32_store_touched":personal,"worker_ms":sum(r["ms"] for r in rec["events"]),
             "completed_reviews":len(rows),"decisions":dict(Counter(r["decision"] for r in rows)),
             "review_teacher_positions":sum(r["teacher_positions"] for r in rows),
             "estimated_median_ms_from_answer_to_review":median(waits) if waits else None,
             "observed_end_to_end_ms":1000*(finished-read(HERE/"acquisition.json")["first_started_epoch"]) if personal else None,
             "availability":observed,"groups":rec["groups"],"drains":rec["events"],"work":rows,
             "before":rec["before"],"after":end_state,"unattributed_completed_reviews":0,"pending":len(markers(target,"pending")),
             "ram":{k:memory[k] for k in ("resident_bytes","resident_records","checkpoint_bytes","pending_records","process_rss_bytes")}}
    save_report(path,summary)
    print("Arm",number,"window",size,"ms",round(measured),"decisions",summary["decisions"],flush=True)
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["acquire","arms","all"])
    args=parser.parse_args()
    os.environ.update(ANPM_TEACHER_ADAPTER="native",ANPM_NATIVE_URL="http://127.0.0.1:18769",
                      ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off",ANPM_FIVE_W="on",
                      ANPM_SYNC_POLICY="always")
    if os.environ.get("ANPM_RAM_SUPERVISOR_PID") != str(os.getppid()):
        raise RuntimeError("Run under scripts/with-training-ram.py")
    first32 = read(HERE.parent/"teaching-before.json")
    pid=subprocess.check_output(["systemctl","--user","show","-p","MainPID","--value","anpm-native.service"],text=True).strip()
    argv=(Path("/proc")/pid/"cmdline").read_bytes().decode().split(chr(0))
    if argv != first32["server_args"] or sha((Path("/proc")/pid/"exe").read_bytes()) != first32["runtime_sha256"]:
        raise RuntimeError("Different native server than first 32 teacher")
    PRIVATE.mkdir(parents=True,exist_ok=True)
    with (PRIVATE.parent/"teacher.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        # The same open-file lock is honored by every automatic foreground launcher.
        # Hold it while measuring the live personal arm. Scratch arms are private.
        with (PERSONAL/cycle.FOLDER/"service.lock").open("a") as service:
            fcntl.flock(service,fcntl.LOCK_EX)
            if args.mode in ("acquire","all"):
                acquire()
            if args.mode in ("arms","all"):
                arm(1)
        if args.mode in ("arms","all"):
            for n in range(2,len(ORDER)+1):
                arm(n)


if __name__=="__main__":
    main()
