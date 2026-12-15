"""Independent size/latency qualification of native packed images on a disposable snapshot."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
from unittest.mock import patch

from moc_native_arena import library_path
from moc_packed_selection import ranked_challengers, select_layout
from moc_ram_guard import guarded_training
from moc_sleep_cycle import REFERENCE
from moc_sleep_generation import (
    DIRECTORY,
    SELECTION_POLICY,
    benchmark_workspace,
    head,
    source_identity,
    stage_benchmark,
)

sys.path.insert(0, str(REFERENCE))
import study


def build_primary(args, temp, guard):
    path = args.store
    before = args.baseline.read_bytes()
    baseline_hash = sha256(before).hexdigest()
    order = json.loads(args.scan_order.read_bytes())
    roots, _, layouts = study.build_images(path, temp, scan_order=order)
    if set(order) != {r.key.hex() for r in roots}:
        raise ValueError("Captured root IDs differ from the original snapshot")
    layout = next((k for k, v in layouts.items() if v["sha256"] == baseline_hash), "incumbent")
    if layout == "incumbent":
        layouts[layout] = dict(path=args.baseline, bytes=len(before), sha256=baseline_hash, helpers=[])
    baseline = "direct:" + layout
    items, setup, rows = {}, {}, []
    canonical = study.store_for(path, "growing")
    with patch(
        "moc_client.native_control", side_effect=AssertionError("Unexpected teacher request in native timing")
    ):
        for name, spec in layouts.items():
            guard.check()
            key = "direct:" + name
            candidate = study.store_for(path, "direct", spec["path"])
            item = ("direct", name, spec["path"], candidate)
            try:
                proof, _ = study.preflight({key: item}, roots, canonical)
            except (AssertionError, ValueError) as exc:
                if key == baseline:
                    raise
                setup[key] = {"error": str(exc)}
            else:
                setup.update(proof)
                items[key] = item
            rows.append(
                dict(
                    id=key,
                    arm="direct",
                    layout=name,
                    helpers=spec["helpers"],
                    packed_bytes=spec["bytes"],
                    preflight_passed=key in items,
                    sealed_passed=False,
                    eligible=False,
                    public_p95_us=None,
                    arena_sha256=spec["sha256"],
                )
            )
        calibration, tolerance, samples = study.timings(items, baseline)
    limit = study.tail(samples[baseline]) * (1 + tolerance)
    sealed, reference_teacher = {}, {}
    positions = 0
    for row in rows:
        key = row["id"]
        if key not in samples:
            continue
        row["public_p95_us"] = study.tail(samples[key])
        if key == baseline or row["packed_bytes"] >= len(before) or row["public_p95_us"] > limit:
            continue
        guard.check()
        try:
            checks, transcripts = study.heldout(
                path,
                canonical,
                items[key][3],
                "direct",
                row["layout"],
                None,
                roots,
                reference_teacher=reference_teacher or None,
                scan_order=order,
            )
        except (AssertionError, ValueError) as exc:
            checks = [dict(name="Sealed behavior", passed=False, reason=str(exc))]
        else:
            if not reference_teacher:
                reference_teacher = {k: v["control"]["requests"] for k, v in transcripts.items()}
                positions = sum(v["control"]["teacher_positions_measured"] for v in transcripts.values())
        sealed[key] = checks
        row["sealed_passed"] = bool(checks) and all(c["passed"] is True for c in checks)
    ranked = ranked_challengers(rows, baseline, limit)
    for row in ranked:
        row["eligible"] = True
    winner = select_layout(rows, baseline, limit)
    checks = sealed.get(winner["id"], [])
    return dict(
        selection_policy=SELECTION_POLICY,
        source=source_identity(path),
        baseline_layout=layout,
        baseline_arena_sha256=baseline_hash,
        baseline_serving_mode=args.baseline_mode,
        summary=dict(
            roots=len(roots),
            winner=winner["id"],
            ranked=[row["id"] for row in ranked],
            baseline_id=baseline,
            checks_total=len(checks),
            checks_passed=sum(c["passed"] for c in checks),
            candidate_count=len(rows),
            p95_limit_us=limit,
            teacher_positions_for_search=0,
            teacher_positions_for_control=positions,
        ),
        candidates=rows,
        checks=dict(
            public_setup=setup,
            by_candidate=sealed,
            sealed=checks,
            selected=winner["id"],
            reference_teacher=reference_teacher,
        ),
        protocol=dict(
            tolerance=tolerance,
            calibration_us=calibration,
            random_seed=study.SEED,
            blocks=study.SCALE,
            scan_order_sha256=study.digest(args.scan_order),
            workload_sha256=study.digest(REFERENCE / "workload.json"),
            holdout_sha256=study.digest(REFERENCE / "sealed.json"),
        ),
        measurements=dict(public_us=samples),
        native_library_sha256=study.digest(library_path()),
    )


def profile(store, mode, *, checks=False, traced=False, compare=False):
    cmd = [sys.executable, str(REFERENCE / "serving-worker.py"), "--store", str(store), "--mode", mode]
    cmd.append("--desktop-auto")
    if checks:
        cmd.append("--checks")
    if traced:
        cmd.append("--traced")
    if checks and compare:
        cmd.append("--report-mismatches")
    result = subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ, PYTHONHASHSEED="37"))
    if result.returncode:
        raise RuntimeError("Serving benchmark failed: " + result.stderr[-2000:])
    return json.loads(result.stdout)


def summary(profiles):
    timed = [r for r in profiles if not r["traced"]]
    traced = next(r for r in profiles if r["traced"])
    result = dict(
        public_p50_us=median(r["public_p50_us"] for r in timed),
        public_p95_us=median(r["public_p95_us"] for r in timed),
    )
    if all(isinstance(traced.get(k), int) for k in ("heap_delta", "native_bytes")):
        result["accounted_resident_bytes"] = traced["heap_delta"] + traced["native_bytes"]
    if all(isinstance(r.get("pss_delta"), int) for r in timed):
        result["pss_bounds"] = [min(r["pss_delta"] for r in timed), max(r["pss_delta"] for r in timed)]
    return result


def fixture(store, blob, source):
    return stage_benchmark(
        store,
        blob,
        source=source,
        expected_head=head(store),
        qualification=dict(
            fixture="isolated public inference trial",
            source=source,
            arena_sha256=sha256(blob).hexdigest(),
            release_checkpointed=False,
        ),
    )


def deployment(args, tmp, guard):
    d = json.loads(args.primary.read_bytes())
    digest = study.digest(args.primary)
    before = args.baseline.read_bytes()
    baseline_hash = sha256(before).hexdigest()
    source = source_identity(args.store)
    limit = d["summary"]["p95_limit_us"]
    ranked = ranked_challengers(d["candidates"], d["summary"]["baseline_id"], limit)
    if (
        d["selection_policy"] != SELECTION_POLICY
        or d["baseline_arena_sha256"] != baseline_hash
        or d["source"] != source
    ):
        raise ValueError("Primary report differs from the baseline image or source")
    decision = dict(
        selection_policy=SELECTION_POLICY,
        primary_report_sha256=digest,
        fixture=False,
        eligible=False,
        publication_qualification=None,
        deployment_attempts=[],
        profiles={},
        source=source,
        baseline_layout=d["baseline_layout"],
        baseline_packed_bytes=len(before),
        baseline_arena_sha256=baseline_hash,
        baseline_serving_mode=args.baseline_mode,
        selected_shadow=d["summary"]["baseline_id"],
        personal_published=False,
    )
    if not ranked:
        decision["description"] = (
            "The incumbent won the packed size, public latency and correctness comparison."
        )
        return decision
    baseline_store = tmp / "baseline-store"
    shutil.copytree(args.store, baseline_store)
    if (args.serving_head / "head.json").is_file():
        shutil.copytree(args.serving_head, baseline_store / DIRECTORY)
    if d["protocol"]["scan_order_sha256"] != study.digest(args.scan_order):
        raise ValueError("Primary and deployment used different scan orders")
    _, _, layouts = study.build_images(args.store, tmp, scan_order=json.loads(args.scan_order.read_bytes()))
    failed = []
    for index, candidate in enumerate(ranked):
        guard.check()
        candidate_store = tmp / f"candidate-{index}"
        shutil.copytree(args.store, candidate_store)
        if candidate["layout"] not in layouts:
            raise ValueError("Ranked challenger cannot be regenerated from this snapshot")
        blob = layouts[candidate["layout"]]["path"].read_bytes()
        checksum = sha256(blob).hexdigest()
        if checksum != candidate["arena_sha256"]:
            raise ValueError("Deployment candidate differs from primary")
        fixture(candidate_store, blob, source)
        profiles = {"baseline": [], "candidate": [], "switch": []}
        for i in range(4):
            arms = ("baseline", "candidate") if i % 2 == 0 else ("candidate", "baseline")
            for arm in arms:
                guard.check()
                store, mode = (
                    (baseline_store, args.baseline_mode) if arm == "baseline" else (candidate_store, "leased")
                )
                profiles[arm].append(
                    profile(store, mode, checks=i == 0, traced=i == 3, compare=arm == "candidate")
                )
        profiles["switch"].append(profile(candidate_store, "switch", checks=True, compare=True))
        measured = {arm: summary(profiles[arm]) for arm in ("baseline", "candidate")}
        old, new = measured["baseline"], measured["candidate"]
        bound = min(limit, old["public_p95_us"] * (1 + d["protocol"]["tolerance"]))
        results = [profiles[k][0]["cases"] for k in ("baseline", "candidate", "switch")]
        gates = dict(
            behavior=bool(results[0]) and all(r == results[0] for r in results),
            source_stable=source_identity(candidate_store) == source_identity(baseline_store) == source,
            packed_size=len(blob) < len(before),
            tail_latency=new["public_p95_us"] <= bound,
        )
        if not gates["source_stable"]:
            raise ValueError("Source changed during public serving comparison")
        attempt = dict(
            selected_shadow=candidate["id"],
            selected_arena_sha256=checksum,
            candidate_packed_bytes=len(blob),
            baseline_serving_mode=args.baseline_mode,
            measured=measured,
            profiles=profiles,
            p95_limit_us=bound,
            gates=gates,
            eligible=all(gates.values()),
        )
        decision.update(attempt, deployment_attempts=list(failed))
        if attempt["eligible"]:
            checks = d["checks"]["by_candidate"][candidate["id"]]
            count = len(checks) + len(profiles["candidate"][0]["cases"])
            decision["publication_qualification"] = dict(
                selection_policy=SELECTION_POLICY,
                source=source,
                arena_sha256=checksum,
                primary_sha256=digest,
                baseline_packed_bytes=len(before),
                candidate_packed_bytes=len(blob),
                baseline_arena_sha256=baseline_hash,
                heldout_cases=count,
                heldout_passed=count,
                regressions=0,
                candidate_p95_us=measured["candidate"]["public_p95_us"],
                limit_p95_us=bound,
                release_checkpointed=False,
            )
            decision["description"] = (
                "The smallest qualified graph passed the public serving latency and behavior checks."
            )
            (args.output.parent / "selected-arena.bin").write_bytes(blob)
            decision["arena_file"] = "selected-arena.bin"
            break
        failed.append(attempt)
        decision["description"] = (
            "The incumbent remains active. Each smaller primary candidate failed a deployment check."
        )
    return decision


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("primary", "deployment"))
    cli.add_argument("--store", required=True, type=Path)
    cli.add_argument("--baseline", required=True, type=Path)
    cli.add_argument("--scan-order", required=True, type=Path)
    cli.add_argument("--serving-head", required=True, type=Path)
    cli.add_argument("--baseline-mode", required=True, choices=("growing", "leased"))
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--primary", type=Path)
    cli.add_argument("--cpu", default=2, type=int)
    args = cli.parse_args()
    os.sched_setaffinity(0, {args.cpu})
    os.environ.pop("ANPM_NEXT_CONCEPT_MODEL", None)
    os.environ.update(ANPM_PHRASE_LEARNING="on", ANPM_NUMERIC_BACKEND="auto")
    with benchmark_workspace(prefix="anpm-packed-benchmark-") as temp, guarded_training() as guard:
        report = (
            build_primary(args, temp, guard) if args.phase == "primary" else deployment(args, temp, guard)
        )
        study.write(args.output, report)
