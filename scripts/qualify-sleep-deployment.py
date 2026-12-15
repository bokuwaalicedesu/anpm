"""Independently benchmark a snapshot and register its measured deployment decision for a future sleep."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
from time import monotonic

from moc_packed_selection import qualified_slot
from moc_ram import ensure_dir, fsync_dir
from moc_ram_guard import guarded_training
from moc_sleep import discover, load_roots
from moc_sleep_cycle import FOREGROUND_PROTOCOL, ROOT, runtime_identity, tracked_deployment
from moc_sleep_priority import plan_scan, trace_uses
from moc_sleep_generation import DIRECTORY, StaleGeneration, _source_files, head, incumbent_image, pin, source_identity


def measure(command, log_file, check, *, deployment=False):
    # The secondary benchmark can launch workers and a teacher control. Keep its processes together.
    env = dict(os.environ, PYTHONPATH=str(ROOT / "scripts"), ANPM_AUTO_SLEEP="off")
    # The offline search stays isolated. Each deployment worker enrolls its actual copied store.
    env.pop("ANPM_DEPLOYMENT_FOREGROUND", None)
    if deployment:
        env.pop("ANPM_AUTO_SLEEP")
        env["ANPM_DEPLOYMENT_FOREGROUND"] = FOREGROUND_PROTOCOL
    with log_file.open("w") as log:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        try:
            while True:
                check()
                try:
                    code = process.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    continue
                if code:
                    log.flush()
                    tail = "\n".join(log_file.read_text().splitlines()[-8:])
                    raise RuntimeError(f"Independent benchmark failed with status {code}\n{tail}")
                return
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()


def capture_serving_head(path, target, expected_head, source):
    """Copy the exact serving pointer and its pinned objects without changing the primary snapshot."""
    target.mkdir()
    folder = path / DIRECTORY
    with pin(path) as active:
        if head(path) != expected_head or (active.id if active else None) != expected_head["active"]:
            raise StaleGeneration("Serving pointer changed during benchmark capture")
        if expected_head["revision"]:
            shutil.copy2(folder / "head.json", target / "head.json")
            (target / "writer.lock").touch()
        if active:
            (target / "arenas").mkdir()
            (target / "evidence").mkdir()
            (target / "arenas" / active.path.name).write_bytes(active.read())
            name = active.id + ".json"
            shutil.copy2(folder / "evidence" / name, target / "evidence" / name)
        if head(path) != expected_head:
            raise StaleGeneration("Serving pointer moved during benchmark capture")
        return "leased" if active and active.source == source else "growing"


def qualify(path, directory, cpu, check):
    path, directory = Path(path).resolve(strict=True), Path(directory).expanduser().resolve()
    if directory.is_relative_to(path):
        raise ValueError("Place the independent qualification directory outside the learned store")
    check()
    started = monotonic()
    source, baseline, runtime = source_identity(path, check=check), head(path), runtime_identity()
    image = incumbent_image(path, source, baseline, check=check)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = qualified_slot(directory, source, baseline, runtime)
    if target.exists():
        raise FileExistsError(f"A study already exists for this source in {directory}. Use another qualification directory.")
    with tempfile.TemporaryDirectory(dir=directory, prefix=".measurement-") as temporary:
        temp = Path(temporary)
        snapshot, bundle = temp / "snapshot", temp / "bundle"
        serving_head = temp / "serving-head"
        baseline_mode = capture_serving_head(path, serving_head, baseline, source)
        snapshot.mkdir()
        bundle.mkdir()
        for file in _source_files(path):
            check()
            copied = snapshot / file.relative_to(path)
            copied.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, copied)
        if source_identity(snapshot, check=check) != source:
            raise StaleGeneration("Canonical state changed during snapshot")
        roots = load_roots(snapshot, check)
        scan = plan_scan(roots, snapshot, trace_uses(path, check))
        order = [row["contract"] for row in scan["roots"]]
        priority = {key: i for i, key in enumerate(order)}
        if not discover(roots, check, priority=priority):
            raise ValueError("No checked numerical subexpression is shared across roots. There is no challenger to qualify.")
        order_file = bundle / "scan-order.json"
        order_file.write_text(json.dumps(order) + "\n")
        baseline_file = temp / "baseline.arena"
        baseline_file.write_bytes(image)
        benchmark = str(ROOT / "scripts/moc_packed_benchmark.py")
        args = ["--store", str(snapshot), "--cpu", str(cpu), "--baseline", str(baseline_file), "--baseline-mode", baseline_mode,
                "--scan-order", str(order_file), "--serving-head", str(serving_head)]
        measure([sys.executable, benchmark, "primary", *args, "--output", str(bundle/"results.json")],
                bundle/"primary.log", check)
        after_primary = monotonic()
        measure([sys.executable, benchmark, "deployment", *args, "--primary", str(bundle/"results.json"),
                 "--output", str(bundle/"decision.json")], bundle/"deployment.log", check, deployment=True)
        after_deployment = monotonic()
        decision_path = bundle / "decision.json"
        report = json.loads(decision_path.read_bytes())
        check()
        if (report.get("source") != source or source_identity(snapshot, check=check) != source or source_identity(path, check=check) != source
            or head(path) != baseline or runtime_identity() != runtime):
            raise StaleGeneration("Learned source, serving head or runtime changed during independent qualification")
        if report.get("profiles") or report.get("eligible") is True:
            if not tracked_deployment(report["profiles"]):
                raise ValueError("Deployment lacks measured foreground activity on both enrolled serving arms")
            report["foreground_protocol"] = FOREGROUND_PROTOCOL
        report.update(runtime_sha256=runtime, baseline_head=baseline, elapsed_seconds={
            "capture_and_primary": after_primary - started, "deployment": after_deployment - after_primary,
            "through_verification": monotonic() - started,
        })
        decision_path.write_text(json.dumps(report, indent=2) + "\n")
        for file in bundle.iterdir():
            with file.open("rb") as f:
                os.fsync(f.fileno())
        fsync_dir(bundle)
        check()
        ensure_dir(target.parent)
        os.rename(bundle, target)
        fsync_dir(target.parent)
    return target


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--store", required=True, type=Path)
    cli.add_argument("--directory", type=Path, default=Path(os.environ.get("ANPM_SLEEP_QUALIFICATION_DIR",
                     Path(os.environ.get("XDG_STATE_HOME", Path.home()/".local/state"))/"anpm/sleep-qualifications")))
    cli.add_argument("--cpu", type=int, default=2)
    args = cli.parse_args()
    with guarded_training() as guard:
        print(qualify(args.store, args.directory, args.cpu, guard.check))
