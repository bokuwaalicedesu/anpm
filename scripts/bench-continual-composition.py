"""Teach, resume or compare two learned numerical pathways on the WSL Inkling server."""

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import re
import subprocess
from time import perf_counter_ns, time_ns
from urllib.request import build_opener, ProxyHandler

from inkling import save_report
from moc_curriculum import CurriculumTrainer
from moc_curriculum_assets import save_assets
from moc_curriculum_teacher import AMOUNT_POLICY, POLICY, teacher
from moc_curriculum_report import publish
from path_native_client import DEFAULT_URL


ROOT = Path(__file__).resolve().parents[1]
CURRICULUM = ROOT / "benchmarks/curriculum/money-v1.json"
PANEL = ROOT / "benchmarks/curriculum-eval/money-order-v1.json"


def elapsed(start):
    return (perf_counter_ns() - start) / 1e6


def utc():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checkpoints(store):
    return {p.name: sha(p) for p in sorted(store.path.glob("*.apm"))}


def amount(answer):
    tokens = re.findall(
        r"(?:\bUSD\s*|\$\s*)([0-9]+(?:\.[0-9]+)?)", answer.splitlines()[0] if answer else ""
    )
    if len(tokens) == 1:
        return Decimal(tokens[0])
    return None


def model_digest(model):
    # Keep interactive launches from streaming the whole GGUF on every button click.
    stat = model.stat()
    # WSL can report identical mtime and ctime for two writes in the same clock tick.
    # Trust a cached digest only if its original observation was outside that tick.
    settled_at_read = time_ns() - stat.st_ctime_ns > 2_000_000_000
    identity = [
        str(model.resolve()),
        stat.st_dev,
        stat.st_ino,
        stat.st_size,
        stat.st_mtime_ns,
        stat.st_ctime_ns,
    ]
    cache = (
        Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "anpm" / "model-file-digests"
    )
    path = cache / (hashlib.sha256(str(model.resolve()).encode()).hexdigest() + ".json")
    prior_digest = None
    try:
        cached = json.loads(path.read_bytes())
        if cached["identity"] == identity:
            prior_digest = cached["sha256"]
            if cached.get("settled_at_read") is True:
                return prior_digest, "previously hashed with identical file metadata"
    except (OSError, ValueError, KeyError):
        pass
    with model.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if model.stat() != stat:
        # Access time is allowed to advance when reading the file.
        final = model.stat()
        if (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns, final.st_ctime_ns) != tuple(
            identity[1:]
        ):
            raise RuntimeError("The GGUF changed during digest calculation.")
    try:
        save_report(path, {"identity": identity, "sha256": digest, "settled_at_read": settled_at_read})
    except OSError:
        pass  # An optional cache is unnecessary for reproducing this run.
    source = ("previously hashed and verified again" if digest == prior_digest else "hashed for this launch")
    return digest, source


def environment(opts):
    endpoint = (opts.endpoint or os.getenv("ANPM_NATIVE_URL", DEFAULT_URL)).rstrip("/")
    opener = build_opener(ProxyHandler({}))
    with opener.open(endpoint + "/props", timeout=10) as response:
        props = json.load(response)
    if props.get("anpm_runtime") != "inkling-observer-v1":
        raise ValueError("The study needs the regular local Inkling observer endpoint")
    source_names = (
        "bench-continual-composition.py",
        "moc_curriculum.py",
        "moc_curriculum_teacher.py",
        "moc_money_composition.py",
        "moc_money_learning.py",
        "moc_graph_codec.py",
        "moc_curriculum_assets.py",
        "moc_curriculum_report.py",
        "moc_ram.py",
        "path_native_client.py",
    )
    model = Path(props["model_path"])
    model_sha, digest_scope = model_digest(model)
    return {
        "utc": utc(),
        "kernel": platform.release(),
        "python": platform.python_version(),
        "gpu": subprocess.check_output(
            [shutil.which("nvidia-smi") or "/usr/lib/wsl/lib/nvidia-smi",
             "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
            text=True,
        ).strip(),
        "engine": props.get("build_info"),
        "runtime": props["anpm_runtime"],
        "model": model.name,
        "model_sha256": model_sha,
        "model_hash_source": digest_scope,
        "endpoint": endpoint,
        "slots": props["total_slots"],
        "context": props["default_generation_settings"]["n_ctx"],
        "sampler": {"seed": 42, "temperature": 0, "cache_prompt": False, "max_tokens": 2048},
        "policy": POLICY if opts.mode in ("study", "train") else AMOUNT_POLICY,
        "source_sha256": {n: sha(ROOT / "scripts" / n) for n in source_names},
        "curriculum_sha256": sha(opts.curriculum),
        "evaluation_sha256": sha(PANEL),
    }


def progress(event, **fields):
    print(json.dumps({"event": event, **fields}), flush=True)


def train(run, folder, store, opts, examples):
    from moc_money_composition import compile_job

    call = lambda item: teacher(item, opts.endpoint)
    directory = opts.journal or store.path / "curriculum" / "money-v1"
    training = run["training"] = {"journal": str(directory), "lessons": [], "activity": []}
    with CurriculumTrainer(directory, store, call, compile_job) as t:
        for i, example in enumerate(examples, 1):
            progress(
                "case", **{"pass": "Train", "index": i, "total": len(examples), "name": example["id"]}
            )
            captured = {
                "id": example["id"],
                "operation": example["operation"],
                "prompt": example["prompt"],
            }
            training["activity"].append({"before_lesson": example["id"], **t.activity})
            # On purpose, do not wait for the previous validation or checkpoint between requests.
            rec = t.teach(example)
            captured["receipt"] = rec
            training["lessons"].append(captured)
            lesson_id = example["id"]
            safe_id = (
                lesson_id
                if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", lesson_id)
                else rec["job_id"]
            )
            dest = folder / "assets" / "training" / safe_id
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "answer.txt").write_text(rec["answer"]["answer"] + "\n")
        for row in training["lessons"]:
            row["completion"] = t.wait(row["receipt"]["job_id"], timeout=300)
            if row["completion"]["status"] not in ("known", "admitted"):
                raise RuntimeError("Qualification failed: " + json.dumps(row["completion"]))
        training["idle_after_drain"] = t.activity

    # Reopening the trainer must re-use durable jobs without an ordinary neural invocation.
    def unexpected_model(_):
        raise AssertionError("Completed curriculum replayed an ordinary teacher request")

    with CurriculumTrainer(directory, store, unexpected_model, compile_job) as recovered:
        training["resume"] = [
            {"job_id": r["job_id"], "reused_job": r["reused_job"]}
            for r in (recovered.teach(x) for x in examples)
        ]
    save_report(folder / "run.json", run)


def make_trace(raw, direct, served, graph_ms, fallback, artifacts):
    execution = served or {}
    paths = []
    for pathway in execution.get("pathways", []):
        identity = pathway["contract_id"]
        own = [
            {**node, "value": str(node["value"])}
            for node in execution["nodes"]
            if node["contract_id"] == identity
        ]
        paths.append({**pathway, "name": pathway["operation"].replace("_", " ").title(), "nodes": own})
    accepted = bool(served and served.get("accepted"))
    reason = (served or {}).get("reason") or (
        "Both admitted contracts bound in the requested order."
        if accepted
        else "The composition binder did not recognize the whole request."
    )
    if accepted:
        route, answer, positions = "ANPM only", served["answer"], 0
    elif fallback:
        route, answer, positions = "ANPM → Inkling fallback", fallback["answer"], fallback["positions"]
    else:
        route, answer, positions = "ANPM bypassed", "", None
        reason = "Direct-only experiment. The RAM store and graph engine were bypassed."
    edges = (served or {}).get("edges", [])
    node_path = {n["id"]: p["contract_id"] for p in paths for n in p["nodes"]}
    bridges = [
        e
        for e in edges
        if e["source"] in node_path
        and e["target"] in node_path
        and node_path[e["source"]] != node_path[e["target"]]
    ]
    return {
        "schema": "anpm.composed-request.v1",
        "id": raw["id"],
        "prompt": raw["prompt"],
        "inkling": {
            "route": "Inkling only",
            "answer": direct["answer"],
            "elapsed_ms": direct["elapsed_ms"],
            "positions": direct["positions"],
            "assets": artifacts["baseline"],
        },
        "anpm": {
            "route": route,
            "reason": reason,
            "answer": answer,
            "elapsed_ms": graph_ms,
            "positions": positions,
            "accepted": accepted,
            "assets": artifacts["candidate"],
        },
        "pathways": paths,
        "nodes": (served or {}).get("nodes", []),
        "edges": edges,
        "bridges": bridges,
        "plan_candidates": (served or {}).get("plan_candidates", []),
        "trace_scope": "Recorded graph-operation trace and cross-contract handoff. SVG/PNG are shared presentation renderings of each actual answer.",
        "timings_ms": (served or {}).get("timings_ms", {}),
    }


def compare(folder, store, opts, raw, index, endpoint):
    from moc_money_composition import serve

    prompt = raw["prompt"]
    policy = POLICY if opts.mode == "study" else AMOUNT_POLICY
    direct = teacher({"prompt": prompt}, endpoint, policy=policy)
    served = fallback = None
    graph_ms = None
    if store is not None:
        start = perf_counter_ns()
        served = serve(store, prompt)
        graph_ms = elapsed(start)
        if not served or not served.get("accepted"):
            # Keep a separate call and wall time even when direct already computed this prompt.
            fallback = teacher({"prompt": prompt}, endpoint, policy=policy)
        total = elapsed(start)
    else:
        total = None
    asset_root = Path("assets") if index == 0 else Path("assets/cases") / raw["id"]
    art = {
        "baseline": save_assets(folder, asset_root / "inkling", "Inkling only", direct["answer"]),
        "candidate": [],
    }
    if store is not None:
        answer = fallback["answer"] if fallback else served["answer"]
        label = "ANPM + Inkling fallback" if fallback else "ANPM composition"
        art["candidate"] = save_assets(folder, asset_root / "anpm", label, answer)
    tr = make_trace(raw, direct, served, total, fallback, art)
    tr["output_policy"] = policy
    expected = raw.get("expected")
    if expected is not None:
        check = {
            "direct_value": amount(direct["answer"]) == Decimal(expected)
            and direct["finish_reason"] == "eos",
            "graph_value": bool(
                served and served.get("accepted") and Decimal(served["total"]) == Decimal(expected)
            ),
            "graph_order": [p["operation"] for p in tr["pathways"]] == raw["order"],
        }
    elif "expected" in raw:
        check = {"guard_abstained": bool(store is not None and not tr["anpm"]["accepted"])}
    else:
        check = {"expected_value": "User prompt has no external oracle; see both answers"}
    return {
        "id": raw["id"],
        "prompt": prompt,
        "expected": expected,
        "check": check,
        "graph_ms": graph_ms,
        "teacher": direct,
        "fallback": fallback,
        "graph_verdict": served,
        "trace": tr,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--curriculum", type=Path, default=CURRICULUM)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--journal", type=Path)
    parser.add_argument("--endpoint")
    parser.add_argument("--prompt")
    parser.add_argument("--mode", choices=("study", "train", "compare", "inkling-only"), default="study")
    opts = parser.parse_args()
    if opts.prompt and (opts.mode in ("train", "study") or not 0 < len(opts.prompt.strip()) <= 4096):
        parser.error(
            "A custom prompt of 1–4096 characters is supported in compare or inkling-only mode."
        )
    folder = opts.output.expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        parser.error("Use a new or empty results directory.")
    examples = json.loads(opts.curriculum.read_bytes())["examples"]
    panel = json.loads(PANEL.read_bytes())["cases"]
    env = environment(opts)
    save_report(folder / "environment.json", env)
    store = None
    run = {
        "schema": "anpm.curriculum-study.v1",
        "started": utc(),
        "status": "running",
        "mode": opts.mode,
        "cases": [],
    }
    save_report(folder / "run.json", run)
    try:
        if opts.mode != "inkling-only":
            from moc_admission import admission_store, ram_admission_store
            from moc_ram import RamAdmissions

            store = ram_admission_store(opts.store) if opts.store is not None else admission_store()
            if not isinstance(store, RamAdmissions):
                raise RuntimeError("This experiment requires a RAM admissions store.")
            run.update(
                store=str(store.path),
                initial_memory=store.measure(),
                initial_checkpoints=checkpoints(store),
            )
        if opts.mode == "study":
            run["lesson_controls_before"] = [teacher(e, opts.endpoint) for e in examples]
            save_report(folder / "run.json", run)
        if opts.mode in ("study", "train"):
            train(run, folder, store, opts, examples)
        if opts.mode == "study":
            run["lesson_controls_after"] = [teacher(e, opts.endpoint) for e in reversed(examples)]
            run["lesson_controls_after"].reverse()
        if store is not None:
            run["before_eval_checkpoints"] = checkpoints(store)
        if opts.mode != "train":
            selected = (
                panel
                if opts.mode == "study"
                else [{"id": "custom", "prompt": opts.prompt}]
                if opts.prompt
                else [panel[0]]
            )
            for i, case in enumerate(selected):
                progress(
                    "case",
                    **{"pass": "Compare", "index": i + 1, "total": len(selected), "name": case["id"]},
                )
                row = compare(folder, store, opts, case, i, opts.endpoint)
                run["cases"].append(row)
                save_report(
                    folder / ("composition-trace.json" if i == 0 else f"trace-{case['id']}.json"),
                    row["trace"],
                )
                save_report(folder / "run.json", run)
        if store is not None:
            run.update(final_memory=store.measure(), final_checkpoints=checkpoints(store))
            if run["final_checkpoints"] != run["before_eval_checkpoints"]:
                raise RuntimeError("A graph checkpoint changed during the evaluation window.")
        run.update(status="complete", finished=utc())
        save_report(folder / "run.json", run)
        publish(folder, run)
    except Exception as exc:
        run.update(status="failed", error=f"{type(exc).__name__}: {exc}", finished=utc())
        save_report(folder / "run.json", run)
        raise


if __name__ == "__main__":
    main()
