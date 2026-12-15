"""Measure report-only shadow arrangements against a frozen ANPM execution snapshot."""

import argparse
import ctypes as C
from fractions import Fraction
from hashlib import sha256
import json
from unittest.mock import patch
import os
from pathlib import Path
import platform
import random
import resource
import shutil
from statistics import median
import subprocess
import sys
import tarfile
import tempfile
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_client import ask_moc
from moc_dendrite_numeric import values
from moc_native_arena import NativeArena, NativeRangeError, resident_stats
from moc_numeric_desktop import AMOUNT_EXAMPLE
from moc_ram import RamAdmissions, Resident, encode, executable_fields
from moc_ram_guard import guarded_training
from moc_sleep import (
    MAX_CANDIDATES,
    candidates,
    describe,
    discover,
    load_roots,
    pack,
    teacher_augmented_population,
)

SEED = HERE.parent / "2026-12-12-oven-retail-probe/execution-seed.tar.gz"
UTC = "2026-12-12T00:00:00+00:00"
B = C.c_ubyte
U = C.c_uint
P = C.POINTER(B)


def library(dest):
    out = dest / "sleep-expand.so"
    cmd = [
        "g++-13",
        "-O3",
        "-std=c++20",
        "-fPIC",
        "-shared",
        "-Wall",
        "-Wextra",
        "-Werror",
        str(HERE / "expand.cpp"),
        "-o",
        str(out),
    ]
    subprocess.run(cmd, check=True)
    lib = C.CDLL(str(out))
    lib.sleep_snapshot.argtypes = [C.c_char_p, C.c_size_t]
    lib.sleep_snapshot.restype = C.c_void_p
    lib.sleep_capacity.argtypes = [C.c_void_p]
    lib.sleep_capacity.restype = C.c_size_t
    lib.sleep_release.argtypes = [C.c_void_p]
    lib.sleep_release.restype = None
    lib.sleep_expand.argtypes = [C.c_void_p, C.c_size_t, C.c_char_p, P, P, U, C.POINTER(U)]
    lib.sleep_expand.restype = C.c_int
    return lib


class ShadowStore(RamAdmissions):
    """Read-only numeric public-dispatch adapter; immutable bytes are its entire lookup index."""

    def __init__(self, path, lib, blob):
        self.path, self.lib, self.size = path, lib, len(blob)
        self.ptr = lib.sleep_snapshot(blob, self.size)
        if not self.ptr:
            raise MemoryError("Cannot allocate shadow generation")
        self.capacity = lib.sleep_capacity(self.ptr)

    def __del__(self):
        if getattr(self, "ptr", None):
            self.lib.sleep_release(self.ptr)

    def raw(self, key):
        if not isinstance(key, bytes) or len(key) != 32:
            raise ValueError("A contract digest must contain exactly 32 bytes")
        # Scratch is request-local. Most small graphs need only the fixed bound of this codec.
        capacity = max(512, self.size)
        nodes, edges, lengths = (B * capacity)(), (B * capacity)(), (U * 3)()
        result = self.lib.sleep_expand(self.ptr, self.size, key, nodes, edges, capacity, lengths)
        if result < 0:
            raise ValueError("Damaged or unsupported sleep candidate payload")
        if not result:
            return None
        n, e, qualified = lengths
        raw = bytes(edges[:e])
        return Resident(b"" if n else raw, bytes(nodes[:n]), raw if n else b"", bool(qualified))

    def lookup_execution(self, context):
        r = self.raw(sha256(encode(context)).digest())
        return None if r is None else dict(**executable_fields(r), numeric_qualified=r.numeric_qualified)

    def admit(self, *args, **kwargs):
        raise AssertionError("Study adapter is immutable")


def tail(samples):
    return sorted(samples)[(len(samples) * 95 + 99) // 100 - 1]


def request(store, prompt):
    run = ask_moc(prompt, desktop_clock=UTC, admissions_path=store, save=False)
    if run.get("route_kind") != "anpm_only" or run["prompt_rows"] or run["decode_rows"]:
        raise RuntimeError(f"Unexpected route for numerical paired request: {run.get('reason')}")
    trace = run["context_trace"]
    return run["answer"], trace["numeric_transfers"], trace["visits"], trace["numeric_backend"]


def timed(store, prompt=AMOUNT_EXAMPLE):
    start = perf_counter_ns()
    request(store, prompt)
    return (perf_counter_ns() - start) / 1000


def teacher_proposals(path, groups):
    if path is None:
        return [], 0, 0, 0
    row = json.loads(path.read_text())
    if row["finish_reason"] != "eos":
        raise ValueError("An incomplete teacher response cannot propose a layout")
    text = row["answer"]
    if text.startswith("```json") and text.rstrip().endswith("```"):
        text = text[7:].rstrip()[:-3]
    proposals = json.loads(text)["proposals"]
    if not isinstance(proposals, list) or len(proposals) > 3:
        raise ValueError("Teacher proposal budget exceeded")
    checked = []
    for prop in proposals:
        names = prop["helpers"]
        valid = (
            isinstance(names, list)
            and 0 < len(names) <= 3
            and all(isinstance(k, str) and k in groups for k in names)
        )
        checked.append(
            dict(
                helpers=names,
                parent=prop["parent"],
                counterexample=prop["counterexample"],
                executable=valid,
                reason="independently matched exact structure"
                if valid
                else "no qualified recurring computational subgraph; retained as a concept suggestion",
            )
        )
    return checked, row["prompt_rows"] + row["decode_rows"], row["wall_ms"], len(proposals)


def input_snapshot(source, target):
    target.mkdir()
    if source is None:
        with tarfile.open(SEED) as archive:
            archive.extractall(target, filter="data")
        return
    if target.is_relative_to(source.resolve()):
        raise ValueError("Temporary snapshot would nest inside the live store")

    # Match the immutable .apm bodies and active manifest across the acquisition boundary.
    def state():
        return {
            p.relative_to(source): sha256(p.read_bytes()).hexdigest()
            for p in list(source.glob("*.apm"))
            + list((source / "context-links").glob("*.acl"))
            + list((source / "context-links").glob("*.bin"))
        }

    manifest = state()
    for relative, digest in manifest.items():
        import shutil

        dest = target / relative
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(source / relative, dest)
        if sha256(dest.read_bytes()).hexdigest() != digest:
            raise RuntimeError("Concurrent change while copying snapshot. Retry.")
    if state() != manifest:
        raise RuntimeError("Concurrent change at snapshot boundary. Retry.")


def checked_outcome(root, graph, x, y):
    arena = NativeArena()

    plan = arena.prepare([(None, root.contract, graph)], [])
    key = "parameter" if root.contract["domain"] == "purchase_adjustment" else "rate"
    unit = "USD" if key == "parameter" else "litres"
    try:
        value = plan.run([{"base": Fraction(x), key: Fraction(y), "unit": unit}])[0]["value"]
        return ("value", str(value))
    except NativeRangeError as error:
        return ("range_error", str(error))


def run(args):
    def teacher_disabled(*args, **kwargs):
        raise AssertionError("Benchmark requires a local hit. Use consolidate-anpm.py for other stores.")

    # The measured workload is a local-only comparison; an inappropriate input must never call a teacher.
    with (
        tempfile.TemporaryDirectory() as tmp,
        guarded_training() as guard,
        patch("moc_client.native_control", new=teacher_disabled),
    ):
        tmp = Path(tmp)
        path = tmp / "snapshot"
        input_snapshot(args.source, path)
        if args.source:
            with tarfile.open(SEED) as archive:
                frozen = {
                    Path(m.name).name: sha256(archive.extractfile(m).read()).digest()
                    for m in archive
                    if m.isfile() and m.name.endswith(".apm")
                }
            current = {f.name: sha256(f.read_bytes()).digest() for f in path.glob("*.apm")}
            if current != frozen:
                raise ValueError(
                    "This latency workload requires the frozen records. Scan other stores with scripts/consolidate-anpm.py."
                )
        roots = load_roots(path, guard.check)
        groups = discover(roots, guard.check)
        proposals, teacher_positions, teacher_ms, _ = teacher_proposals(args.teacher, groups)
        pilot_positions = 0
        if args.teacher and (pilot := args.teacher.with_name("teacher-pilot-limit.json")).is_file():
            pilot = json.loads(pilot.read_text())
            pilot_positions = pilot["prompt_rows"] + pilot["decode_rows"]
        lib = library(tmp)
        stores = {}
        records = {}
        build_start = perf_counter_ns()
        observed = RamAdmissions(path)
        reference = request(observed, AMOUNT_EXAMPLE)
        seen = {}
        deterministic = set(candidates(groups))
        for names, nested in teacher_augmented_population(groups, proposals):
            guard.check()
            blob, charges = pack(roots, groups, names, nested)
            digest = sha256(blob).hexdigest()
            if digest in seen:
                prior = stores[seen[digest]]
                if blob != C.string_at(prior.ptr, prior.size):
                    raise ValueError("Candidate fingerprint collision")
                continue
            identifier = ("nested_" if nested else "") + "+".join(names) if names else "incumbent"
            seen[digest] = identifier
            store = ShadowStore(path, lib, blob)
            stores[identifier] = store
            proof = all(store.raw(root.key) == root.record for root in roots)
            if not proof:
                raise ValueError(f"Candidate did not recover original logical programs: {identifier}")
            good = request(store, AMOUNT_EXAMPLE) == reference
            if not good:
                raise ValueError(f"Candidate changed public result: {identifier}")
            record = dict(
                id=identifier,
                label="Original local programs"
                if not names
                else " + ".join(k.replace("_", " ") for k in names) + (" (nested)" if nested else ""),
                helpers=list(names),
                nested=nested,
                deterministic=(names, nested) in deterministic,
                packed_bytes=len(blob),
                usable_native_bytes=store.capacity,
                verified=proof and good,
                reason="",
                teacher_suggested=any(
                    x["executable"] and set(names) == set(x["helpers"]) for x in proposals
                ),
                charges=charges,
                logical_nodes_checked=sum(
                    len(root.record.nodes) - 2 for root in roots if root.record.nodes
                ),
                payload_sha256=sha256(blob).hexdigest(),
            )
            records[identifier] = record
        prep_ms = (perf_counter_ns() - build_start) / 1e6
        base = stores["incumbent"]
        for s in stores.values():
            for _ in range(20):
                timed(s)
        calibrations = [tail([timed(base) for _ in range(args.blocks)]) for _ in range(5)]
        tolerance = max(0.05, 2 * (max(calibrations) - min(calibrations)) / median(calibrations))
        rng = random.Random(49128)
        observations = {k: [] for k in records}
        keys = list(records)
        watch_start = perf_counter_ns()
        for i in range(args.blocks):
            guard.check()
            rng.shuffle(keys)
            for key in keys:
                observations[key].append(timed(stores[key]))
        scoring_ms = (perf_counter_ns() - watch_start) / 1e6
        limit = tail(observations["incumbent"]) * (1 + tolerance)
        for key, row in records.items():
            samples = observations[key]
            row.update(
                p50_us=median(samples),
                p95_us=tail(samples),
                net_bytes_saved=base.size - row["packed_bytes"],
                eligible=tail(samples) <= limit,
            )
            row["reason"] = (
                "within latency tolerance and all logical roots preserved"
                if row["eligible"]
                else "public request p95 exceeded preregistered tolerance"
            )
        chosen = min(
            (r for r in records.values() if r["eligible"]),
            key=lambda r: (
                r["packed_bytes"],
                len(r["helpers"]),
                r["charges"]["helper_reference_opcodes"],
                r["id"],
            ),
        )
        proposed = chosen["id"]
        sealed = json.loads((HERE / "sealed.json").read_text())
        checks = []
        winner = stores[proposed]
        for root in roots:
            if root.pattern:
                original = executable_fields(root.record)["graph"]
                decoded = winner.lookup_execution(root.contract)["graph"]
                for x, y in sealed["numeric_inputs"]:
                    expected = checked_outcome(root, original, x, y)
                    actual = checked_outcome(root, decoded, x, y)
                    exact = values(original, root.contract, x, y) == values(decoded, root.contract, x, y)
                    checks.append(
                        dict(
                            operation=root.contract["operation"],
                            base=x,
                            parameter=y,
                            native_outcome=actual,
                            passed=exact and expected == actual,
                        )
                    )
        checks.append(
            dict(case="absent contract", passed=winner.lookup_execution(sealed["absent_contract"]) is None)
        )
        for pair in sealed["changed_prompt_pairs"]:
            prompt = " || ".join(pair)
            expected = request(observed, prompt)
            actual = request(winner, prompt)
            checks.append(
                dict(case="changed bindings public route", answer=actual[0], passed=actual == expected)
            )
        passed = all(x["passed"] for x in checks)
        if not passed:
            chosen = records["incumbent"]
        snapshot = guard.check()
        summary = dict(
            winner=chosen["id"],
            incumbent_bytes=base.size,
            winner_bytes=chosen["packed_bytes"],
            net_bytes_saved=chosen["net_bytes_saved"],
            source_pathways=len(roots),
            candidate_count=len(records),
            published=False,
            teacher_positions=teacher_positions + pilot_positions,
            sealed_pass=passed,
            reason=(
                "Smallest physically materialized verified snapshot within the public p95 limit."
                if chosen["id"] != "incumbent"
                else "The incumbent retained the best qualifying outcome."
            ),
        )
        result = dict(
            summary=summary,
            candidates=list(records.values()),
            discovery=dict(
                groups=describe(groups),
                scan_order=[
                    r.contract["operation"] for r in sorted(roots, key=lambda r: (-r.changed, r.key))
                ],
                qualified_roots=sum(bool(r.pattern) for r in roots),
                teacher=proposals,
                teacher_positions_completed=teacher_positions,
                teacher_positions_incomplete=pilot_positions,
                teacher_completed_wall_ms=teacher_ms,
                teacher_incremental_verified_layouts=sum(
                    not row["deterministic"] for row in records.values()
                ),
            ),
            protocol=dict(
                candidate_budget=MAX_CANDIDATES,
                seed=49128,
                blocks=args.blocks,
                p95_tolerance=tolerance,
                p95_limit_us=limit,
                calibration_p95_us=calibrations,
                sealed_sha256=sha256((HERE / "sealed.json").read_bytes()).hexdigest(),
            ),
            measurements=dict(
                individual_public_request_us=observations,
                build_and_precheck_ms=prep_ms,
                selection_timing_loop_ms=scoring_ms,
                usable_incumbent_bytes=base.capacity,
                usable_winner_bytes=stores[chosen["id"]].capacity,
                peak_process_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                simultaneous_blob_bytes=sum(s.size for s in stores.values()),
                native_active_plan=resident_stats(winner),
                memory_guard=snapshot,
                python=sys.version,
                platform=platform.platform(),
                affinity=sorted(os.sched_getaffinity(0)),
                runtime_source_hashes={
                    str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest()
                    for p in (
                        HERE / "expand.cpp",
                        HERE / "study.py",
                        ROOT / "scripts/moc_sleep.py",
                        ROOT / "scripts/moc_numeric_desktop.py",
                        ROOT / "scripts/moc_client.py",
                        ROOT / "scripts/moc_native_arena.py",
                    )
                },
            ),
            checks=dict(
                provisional_winner=proposed,
                sealed=checks,
                public_reference_answer=reference[0],
                public_reference_backend=reference[-1],
                all_logical_roots_byte_identical=True,
            ),
            input_sha256={
                r.key.hex(): sha256((path / (r.key.hex() + ".apm")).read_bytes()).hexdigest() for r in roots
            },
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, help="Read-only source directory; defaults to frozen 15-root execution seed."
    )
    parser.add_argument(
        "--teacher", type=Path, default=None, help="Optional complete teacher proposal receipt."
    )
    parser.add_argument("--blocks", type=int, default=128)
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.blocks < 30:
        parser.error("Use at least 30 balanced blocks")
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    personal = Path(os.getenv("ANPM_CHECKPOINT_DIR", str(Path.home() / ".local/state/anpm/pathways")))
    if any(p and args.output.resolve().is_relative_to(p.resolve()) for p in (personal, args.source)):
        parser.error("Write the report outside the input store")
    run(args)
