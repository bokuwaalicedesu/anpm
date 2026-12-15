"""Phase 3. Native teacher, ordinary admissions, per-request durable evidence."""
import fcntl
import hashlib
import json
import os
import runpy
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "scripts"))
from inkling import save_report
from moc_admission import ram_admission_store
from moc_ram_guard import require_headroom
import moc_client
import moc_router_cycle as cycle

BATCH = Path.home() / ".local/share/anpm/corpora/phase3-v1/batches/training-00001.json"
STORE = Path.home() / ".local/state/anpm/pathways"
CACHE = Path.home() / ".cache/anpm/study/phase3-first32"
JOURNAL = STORE / cycle.FOLDER
BATCH_SHA = "fe62368fe7f9c838d817f3f05f6da230be727a4f8a7b8f337fdd31f188f18ffe"
MODEL_SHA = "b24188e516ddd88913cb3c7c2079cc5a52c1c860037499b15b2741de13e8e699"


def read(path):
    return json.loads(path.read_text())


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    save_report(path, data)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def inventory():
    graphs = {p.stem: [p.stat().st_size, sha(p.read_bytes())] for p in sorted(STORE.glob("*.apm"))}
    router = JOURNAL / "model.bin"
    return {"graph_count":len(graphs), "checkpoint_bytes":sum(v[0] for v in graphs.values()),
            "graphs":graphs, "router_bytes":router.stat().st_size if router.exists() else 0,
            "router_sha256":sha(router.read_bytes()) if router.exists() else None}


def condensed(i):
    return {k:v for k,v in i.items() if k != "graphs"}


def changes(before, after):
    a,b = before["graphs"],after["graphs"]
    return {"added":sorted(b.keys()-a.keys()),"removed":sorted(a.keys()-b.keys()),
            "changed":sorted(k for k in a.keys() & b.keys() if a[k] != b[k])}


def workers():
    return {p.stem for p in (JOURNAL / "pending").glob("*.json")}


def compact_native(response):
    keys = ("id","answer","elapsed_ms","finish_reason","route","prompt_rows","decode_rows",
            "response_model","engine_timings","teacher_provider","teacher_adapter","token_budget","visible_recovery")
    return {k:response[k] for k in keys if k in response}


def acquire(index, item, store, group="rows"):
    cap = 1024 if group == "rows" else None
    target = HERE / group / f"{index:02}.json"
    if target.exists():
        row = read(target)
        if row["id"] != item["id"]:
            raise RuntimeError("Cannot resume a different corpus row")
        return row
    private = CACHE / "receipts" / f"{index:02}"
    original_private = private
    if group != "rows":
        private = private / group
    start_file = private / "start.json"
    if not start_file.exists():
        reference = (read(original_private / "recovery/start.json")["instant"] if group == "visible"
                     else datetime.now(timezone.utc).isoformat())
        save(start_file, {"instant":reference, "snapshot":inventory(),
                          "prompt_sha256":sha(item["prompt"].encode())})
    start = read(start_file)
    assert start["prompt_sha256"] == sha(item["prompt"].encode())
    native = moc_client.native_control
    calls = []
    def record(*args, **kwargs):
        signature = json.dumps([str(a) for a in args] +
            [{k:v for k,v in kwargs.items() if k != "on_event"}], sort_keys=True, default=str)
        path = private / (sha(signature.encode()) + ".json")
        recovered = path.exists()
        if recovered:
            data = read(path)
        else:
            data = native(*args, **kwargs)
            # Preserve the real request ID for recovery before the admission step.
            # The durable record needs visible output and timings, never private token pieces.
            save(path, {k:v for k,v in data.items() if k not in ("tokens","ids","trace","sampled_ids","pieces","reasoning_content")})
        calls.append(dict(compact_native(data), resumed=recovered, prompt_sha256=sha(args[0].encode())))
        return data
    # Resume an already physical full-slot call at the automatic recovery boundary.
    # Its response ID and clock must match; reuse that receipt once and meter the
    # new visible-channel continuation independently.
    transport = moc_client.ask
    resumed_full_slot = []
    def replay_exhausted(prompt, **opts):
        if group == "visible" and not resumed_full_slot and prompt == item["prompt"]:
            full = read(HERE/"recovery"/f"{index:02}.json")["primary_teacher"]
            receipt = next(read(p) for p in (original_private/"recovery").glob("*.json")
                           if p.name != "start.json" and read(p).get("id") == full["id"])
            if not moc_client._exhausted_free_text(receipt) or opts["messages"][0]["content"] not in receipt["rendered_prompt"]:
                raise RuntimeError("Cannot resume a different exhausted teacher request")
            resumed_full_slot.append(receipt["id"])
            return receipt
        return transport(prompt, **opts)
    tic = time.perf_counter()
    with patch.object(moc_client, "native_control", record), patch.object(moc_client,"ask",replay_exhausted):
        run = moc_client.ask_moc(item["prompt"], instant=start["instant"], admissions_path=store,
                                 grounded=True, save=False, general_max_tokens=cap)
        forced = not any(c["prompt_sha256"] == start["prompt_sha256"] for c in calls)
        if forced:
            record(item["prompt"], start["instant"], general_text=True, max_tokens=cap)
    elapsed = (time.perf_counter() - tic) * 1000
    after = inventory()
    primary = next(c for c in calls if c["prompt_sha256"] == start["prompt_sha256"])
    feedback = run.get("router_feedback") or {}
    row = {"index":index,"id":item["id"],"source":item["source_component"],
           "prompt":item["prompt"],"prompt_sha256":start["prompt_sha256"],"answer":run.get("answer"),
           "route":run.get("route"),"reason":run.get("reason"), "request_id":run.get("id"),
           "answer_wall_ms":run.get("elapsed_ms"),"acquisition_ms":elapsed,
           "primary_teacher":compact_native(primary),"supplemental_teacher_control":forced,
           "teacher_calls":calls,"resumed_full_slot_ids":resumed_full_slot,"admission":run.get("admission"),"feedback":feedback,
           "stages":[{k:s.get(k) for k in ("name","label","status","elapsed_us")} for s in run.get("stages",[])],
           "before":condensed(start["snapshot"]),"after":condensed(after),"graph_changes":changes(start["snapshot"],after)}
    save(target, row)
    print(index, row["route"], primary.get("finish_reason"), round(elapsed), feedback.get("decision"), flush=True)
    return row


def review(rows, store):
    done = JOURNAL / "done"
    root = HERE / "review"
    root.mkdir(parents=True, exist_ok=True)
    receipts = sorted(root.glob("batch-*.json"))
    while workers():
        require_headroom()
        before = inventory()
        start = time.perf_counter()
        report = cycle.drain(store)
        elapsed = (time.perf_counter()-start)*1000
        if report["decision"] == "busy":
            # A desktop may already have started the same durable worker. Observe
            # that worker's receipts and native event times, never claim its work.
            time.sleep(1)
            continue
        after = inventory()
        entry = {"ms":elapsed, "report":report, "before":condensed(before),"after":condensed(after),
                 "graph_changes":changes(before,after)}
        number = len(receipts)+1
        path = root / f"batch-{number:03}.json"
        save(path, entry)
        print("review", number, report["decision"], report.get("completed"), round(elapsed), flush=True)
        if report.get("failed") or report["decision"] != "finished":
            raise RuntimeError(str(report))
        receipts.append(path)
    results = []
    for row in rows:
        work_id = row["feedback"].get("id")
        reviews = []
        for receipt in done.glob("*.json"):
            reviewed = read(receipt)
            if reviewed.get("teacher_id") == row["primary_teacher"]["id"] or receipt.stem == work_id:
                reviews.append(cycle._receipt_summary(reviewed))
        results.append({k:v for k,v in row.items() if k not in ("teacher_calls","stages","before","after")}
                       | {"reviews":reviews})
    return results


def main():
    for k,v in {"ANPM_TEACHER_ADAPTER":"native","ANPM_NATIVE_URL":"http://127.0.0.1:18769",
                "ANPM_ROUTER_TEACHING":"manual","ANPM_ROUTER_BATCH_SIZE":"8","ANPM_AUTO_SLEEP":"off"}.items():
        os.environ[k] = v
    if os.environ.get("ANPM_RAM_SUPERVISOR_PID") != str(os.getppid()):
        raise RuntimeError("Use with-training-ram.py to enforce the physical RAM floor")
    batch = read(BATCH)
    if sha(BATCH.read_bytes()) != BATCH_SHA or batch["split"] != "train":
        raise RuntimeError("Input batch differs from the frozen training manifest")
    model = Path.home() / ".local/share/anpm/models/Inkling-2-Mini-8GB-32K.gguf"
    digest, method = runpy.run_path(str(REPO/"scripts/bench-continual-composition.py"))["model_digest"](model)
    if digest != MODEL_SHA:
        raise RuntimeError("Frozen Inkling identity mismatch")
    proc = Path("/proc") / os.popen("systemctl --user show -p MainPID --value anpm-native.service").read().strip()
    argv = (proc/"cmdline").read_bytes().decode().split(chr(0))
    if str(model) not in argv:
        raise RuntimeError(f"Unexpected server command {argv}")
    print("Pinned native model:", method, flush=True)
    store = ram_admission_store(STORE)
    start = HERE / "teaching-before.json"
    if not start.exists():
        if workers():
            raise RuntimeError("An unrelated review is pending at entry")
        save(start, {"time":datetime.now(timezone.utc).isoformat(),"model_sha256":digest,"model_digest_method":method,
                     "batch_sha256":BATCH_SHA,"runtime_sha256":sha((proc/"exe").read_bytes()),
                     "server_args":argv,"inventory":inventory(),"output_budget":1024,"review_batch":8})
    rows = []
    for index,item in enumerate(batch["examples"],1):
        require_headroom()
        rows.append(acquire(index,item,store))
    # Keep every first attempt. The retry asks the same production route for a complete
    # receipt using the available model context, with the normal EOS/admission gates.
    acquisition_ms = sum(r["acquisition_ms"] for r in rows)
    for k,row in enumerate(rows):
        if row["primary_teacher"]["finish_reason"] != "eos" or not (row["primary_teacher"]["answer"] or "").strip():
            retried = acquire(k+1,batch["examples"][k],store,group="recovery")
            acquisition_ms += retried["acquisition_ms"]
            rows[k] = dict(retried, first_attempt={name:row[name] for name in
                           ("primary_teacher","feedback","answer_wall_ms","acquisition_ms")})
            if moc_client._exhausted_free_text(retried["primary_teacher"]) and not retried["primary_teacher"].get("visible_recovery"):
                visible = acquire(k+1,batch["examples"][k],store,group="visible")
                acquisition_ms += visible["acquisition_ms"]
                rows[k] = dict(visible, first_attempt=rows[k]["first_attempt"],
                               full_slot_attempt={name:retried[name] for name in
                               ("primary_teacher","feedback","answer_wall_ms","acquisition_ms")})
    results = review(rows,store)
    after = inventory()
    save(HERE/"results.json", {"rows":results,"before":condensed(read(start)["inventory"]),
        "after":condensed(after),"changes":changes(read(start)["inventory"],after),
        "acquisition_ms_sum":acquisition_ms,
        "review_ms_sum":sum(b["ms"] for b in (read(p) for p in sorted((HERE/"review").glob("batch-*.json"))) if b["report"]["decision"]=="finished")})
    save(HERE/"teaching-after.json", after)


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    with (CACHE / "teacher.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        main()
