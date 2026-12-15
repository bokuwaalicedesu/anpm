"""One idle consolidation pass over durable admissions. Only a measured deployment can replace them."""
from argparse import ArgumentParser
from fractions import Fraction
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import platform
import sys
from time import perf_counter_ns
from statistics import median

from moc_native_arena import NativeArena, NativeRangeError, library_path
from moc_ram import encode, executable_fields
from moc_sleep import candidates, discover, load_roots, pack
from moc_sleep_direct import DirectImage
from moc_sleep_generation import (SELECTION_POLICY, StaleGeneration, _check_qualification, head,
                                  incumbent_image, pin, publish, source_identity)
from moc_packed_selection import qualified_slot, ranked_challengers
from moc_sleep_priority import plan_scan, trace_uses

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "docs/experiments/2026-12-12-direct-consolidation"
GATES = ("behavior", "source_stable", "packed_size", "tail_latency")
PROBES = ((0, 0), (207, 100), (Fraction(45, 2), Fraction(1, 3)), (2**62, 199))
REPEATS = 64
FOREGROUND_PROTOCOL = "enrolled-idle-v1"


class CandidateMismatch(ValueError):
    """Shadow execution differed from the canonical pathway."""


def runtime_identity():
    """Conservative release binding for a new measured full-deployment decision."""
    hasher = sha256()
    protocol = [REFERENCE / name for name in (
        "study.py", "serving-worker.py", "workload.json", "sealed.json", "deployment-cases.json", "scan.json")]
    for file in [*sorted((ROOT / "scripts").glob("moc_*.py")), library_path(),
                 ROOT / "scripts/qualify-sleep-deployment.py", *protocol,
                 REFERENCE.parent / "2026-12-12-sleep-selection/study.py"]:
        hasher.update(file.name.encode() + b"\0" + sha256(file.read_bytes()).digest())
    cpu = next((line.split(":", 1)[-1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name")), platform.machine())
    hasher.update(encode([sys.version, platform.release(), platform.machine(), cpu]))
    return hasher.hexdigest()


def _evaluate(run):
    try:
        return run()
    except NativeRangeError:
        return "native range deferral"


def _profile(image, roots, store, check):
    """Recover each logical instruction and operand. Independently execute the typed numerical roots."""
    traces = 0
    kernel = []
    for root in roots:
        check()
        row = image.lookup_execution_id(root.key)
        reference = executable_fields(root.record)
        if row is None or row["numeric_qualified"] != root.record.numeric_qualified:
            raise CandidateMismatch("Qualification differs for " + root.key.hex())
        graph = row.get("graph")
        decoded = dict(graph, nodes=list(graph["nodes"])) if graph is not None else None
        if reference.get("graph") != decoded or reference["program"] != row["program"]:
            raise CandidateMismatch("Logical nodes, result or ordered operands differ for " + root.key.hex())
        if not root.pattern:
            continue
        is_price = root.contract["domain"] == "purchase_adjustment"
        for i, (base, percent) in enumerate(PROBES):
            binding = {"base": base, "parameter" if is_price else "rate": percent,
                       "unit": "USD" if is_price else "litres"}
            direct = image.prepare([(binding, root.contract, graph)], {}, store)
            native = NativeArena().prepare([(binding, root.contract, reference["graph"])], [])
            if _evaluate(direct.run) != _evaluate(lambda: native.run([binding])):
                raise CandidateMismatch("Native result, trace or range deferral differs for " + root.key.hex())
            traces += 1
            if i == 1:
                kernel.append(direct.clock_runs(REPEATS) / REPEATS)
    if image.lookup_execution_id(bytes(32)) is not None and all(r.key != bytes(32) for r in roots):
        raise CandidateMismatch("Unknown contract unexpectedly resolved")
    return dict(roots_verified=len(roots), numeric_probes=traces,
                median_root_kernel_ns=median(kernel) if kernel else None, kernel_repetitions=REPEATS)


def tracked_deployment(profiles):
    for mode, count in (("baseline", 4), ("candidate", 4), ("switch", 1)):
        workers = profiles.get(mode, [])
        if len(workers) != count:
            return False
        for row in workers:
            receipt = row.get("foreground") or {}
            if (receipt.get("protocol") != FOREGROUND_PROTOCOL or receipt.get("marker_advanced") is not True
                or receipt.get("idle_before") is not True or receipt.get("idle_after") is not True
                or not row.get("public_us") or receipt.get("timed_requests") != len(row["public_us"])):
                return False
    return True


def _p95(samples):
    if not samples or any(type(v) not in (int, float) or not isfinite(v) or v <= 0 for v in samples):
        raise ValueError("Missing or invalid public request latency samples")
    return sorted(samples)[(95 * len(samples) + 99) // 100 - 1]


def _ranked_primary(report, measured, baseline, incumbent_mode):
    """Replay the layout ranking from the complete candidate set and its correctness/latency evidence."""
    summary = report["summary"]
    limit = summary["p95_limit_us"]
    baseline_id = "direct:" + baseline["layout"]
    if (report.get("selection_policy") != SELECTION_POLICY or
        report.get("baseline_arena_sha256") != baseline["arena_sha256"] or
        report.get("baseline_layout") != baseline["layout"] or
        report.get("baseline_serving_mode") != incumbent_mode or
        report["native_library_sha256"] != sha256(library_path().read_bytes()).hexdigest()):
        raise ValueError("Primary evaluation does not match this policy, serving baseline or native library")

    protocol = report["protocol"]
    if (summary["baseline_id"] != baseline_id or
        protocol["workload_sha256"] != sha256((REFERENCE / "workload.json").read_bytes()).hexdigest() or
        protocol["holdout_sha256"] != sha256((REFERENCE / "sealed.json").read_bytes()).hexdigest()):
        raise ValueError("Primary evaluation differs from the frozen workload or baseline")
    rows = [r for r in report["candidates"] if r["arm"] == "direct"]
    heldout = json.loads((REFERENCE / "sealed.json").read_bytes())
    checked_roots = baseline["numeric_probes"] // len(PROBES)
    expected_checks = checked_roots * len(heldout["numeric_inputs"]) + len(heldout["public_pairs"]) + 6
    if (len(rows) != len(measured) or {r["arena_sha256"] for r in rows} != set(measured)):
        raise ValueError("Independent ranking does not cover the current packed layouts")
    for row in rows:
        actual = measured[row["arena_sha256"]]
        trials = report["checks"]["by_candidate"].get(row["id"], [])
        setup = report["checks"]["public_setup"].get(row["id"], {})
        preflight = (setup.get("logical_roots") == baseline["roots_verified"] and setup.get("public_workloads", 0) > 0)
        sealed = bool(trials) and all(t.get("passed") is True for t in trials)
        if (row["id"] != "direct:" + actual["layout"] or row["layout"] != actual["layout"] or
            row["packed_bytes"] != actual["image_bytes"] or row["preflight_passed"] != preflight or
            row["sealed_passed"] != sealed or (sealed and not actual.get("equivalent"))):
            raise ValueError("Independent graph size or correctness results disagree with the packed layout")
        if sealed and len(trials) != expected_checks:
            raise ValueError("Incomplete sealed behavior panel for " + row["id"])
        if preflight and row["packed_bytes"] < baseline["image_bytes"] and row["public_p95_us"] <= limit and not trials:
            raise ValueError("Missing sealed checks for a size- and latency-qualified layout")
        samples = report["measurements"]["public_us"].get(row["id"], [])
        if preflight and (len(samples) != protocol["blocks"] or _p95(samples) != row["public_p95_us"]):
            raise ValueError("Primary public latency differs from the underlying request timings")

    calibration = report["protocol"]["calibration_us"]
    _p95(calibration)
    tolerance = max(.05, 2 * (max(calibration) - min(calibration)) / median(calibration))
    if (tolerance != report["protocol"]["tolerance"] or
        limit != _p95(report["measurements"]["public_us"][baseline_id]) * (1 + tolerance)):
        raise ValueError("Primary latency limit exceeds its measured baseline tolerance")

    ranked = ranked_challengers(rows, baseline_id, limit)
    if summary["ranked"] != [r["id"] for r in ranked] or summary["winner"] != (ranked[0]["id"] if ranked else baseline_id):
        raise ValueError("Primary selection does not follow the packed-size ranking")
    return ranked


def _verify_attempt(attempt, row, report, baseline, incumbent_mode):
    """Recompute inference gates from actual-path latency and behavior; resident memory is diagnostic."""
    profiles = attempt["profiles"]
    if (attempt["selected_shadow"] != row["id"] or attempt["selected_arena_sha256"] != row["arena_sha256"]
        or attempt["baseline_serving_mode"] != incumbent_mode or not tracked_deployment(profiles)):
        raise ValueError("Deployment attempt has the wrong graph, baseline or foreground measurements")
    public = {}
    for mode, expected in (("baseline", incumbent_mode), ("candidate", "leased"), ("switch", "switch")):
        workers = profiles[mode]
        digest = baseline["arena_sha256"] if mode == "baseline" else row["arena_sha256"]
        expected_hash = None if expected == "growing" else digest
        for w in workers:
            if w["arena_sha256"] != expected_hash or w["mode"] != expected or w["teacher_positions"] != 0 or w["public_p95_us"] != _p95(w["public_us"]):
                raise ValueError("A public inference profile disagrees with its serving mode, teacher or raw timings")
        if mode != "switch":
            timed = [w["public_p95_us"] for w in workers if w["traced"] is False]
            if len(timed) != 3 or sum(w["traced"] is True for w in workers) != 1:
                raise ValueError("Missing untraced public inference profiles")
            public[mode] = median(timed)
            if attempt["measured"][mode]["public_p95_us"] != public[mode]:
                raise ValueError("Deployment latency disagrees with raw timed workers")
    control = profiles["baseline"][0]["cases"]
    behaviors = set(control) == {"pair", "equality"} and control == profiles["candidate"][0]["cases"] == profiles["switch"][0]["cases"]
    limit = min(report["summary"]["p95_limit_us"], public["baseline"] * (1 + report["protocol"]["tolerance"]))
    gates = dict(behavior=behaviors, source_stable=True, packed_size=row["packed_bytes"] < baseline["image_bytes"],
                 tail_latency=public["candidate"] <= limit)
    if (attempt["p95_limit_us"] != limit or any(attempt["gates"].get(k) is not v for k, v in gates.items())
        or attempt["eligible"] is not all(gates.values())):
        raise ValueError("Deployment decision disagrees with measured behavior, packed bytes or public latency")


def _qualification(folder, source, measured, baseline, incumbent_mode, previous, runtime, check, evidence):
    """Independently replay a versioned qualification. Historical reports remain available for diagnosis."""
    decision_path = folder / "decision.json"
    if not decision_path.exists():
        return None, "This learned state and incumbent need an independent packed-size and public latency qualification."
    data = decision_path.read_bytes()
    decision = json.loads(data)
    if decision.get("selection_policy") != SELECTION_POLICY:
        return None, "This is a historical decision. A fresh qualification under the packed graph policy is required."
    if (decision.get("fixture") is not False or decision.get("source") != source or
        decision.get("baseline_head") != previous or decision.get("runtime_sha256") != runtime or
        decision.get("baseline_arena_sha256") != baseline["arena_sha256"]):
        return None, "Independent evidence does not match the current source, serving runtime or incumbent."
    check()
    primary = (folder / "results.json").read_bytes()
    digest = sha256(primary).hexdigest()
    if decision.get("primary_report_sha256") != digest:
        return None, "The primary benchmark checksum differs from the independent decision."
    report = json.loads(primary)
    if report.get("source") != source:
        raise ValueError("Primary measurements have a different learned source")
    ranked = _ranked_primary(report, measured, baseline, incumbent_mode)
    evidence.update(selection_policy=SELECTION_POLICY, primary_sha256=digest, decision_sha256=sha256(data).hexdigest())
    if not ranked:
        return None, "No smaller packed graph passed the independent behavior and primary latency checks."
    if decision.get("foreground_protocol") != FOREGROUND_PROTOCOL:
        return None, "Missing measured activity on the actual public serving path."
    attempts = [*decision.get("deployment_attempts", []), decision]
    if len(attempts) > len(ranked):
        raise ValueError("Unexpected deployment attempt outside the packed-size ranking")
    for i, (attempt, row) in enumerate(zip(attempts, ranked)):
        _verify_attempt(attempt, row, report, baseline, incumbent_mode)
        if i < len(attempts)-1 and attempt["eligible"]:
            raise ValueError("A smaller eligible packed graph passed deployment first")
    target = decision["selected_arena_sha256"]
    evidence.update(arena_sha256=target, tested_layout=measured[target]["layout"], gates=decision["gates"])
    if not decision["eligible"]:
        failed = ", ".join(k.replace("_", " ") for k in GATES if not decision["gates"][k])
        if len(attempts) < len(ranked):
            return None, "Independent deployment did not finish testing the remaining smaller layouts."
        return None, "The independently tested candidates did not pass deployment: " + failed + "."

    q = decision["publication_qualification"]
    _check_qualification(q, source, target)
    sealed = report["checks"]["by_candidate"][decision["selected_shadow"]]
    if (q.get("fixture") or q.get("primary_sha256") != digest or q.get("release_checkpointed") is not False
        or q["baseline_arena_sha256"] != baseline["arena_sha256"] or q["baseline_packed_bytes"] != baseline["image_bytes"]
        or q["candidate_packed_bytes"] != measured[target]["image_bytes"]
        or q["candidate_p95_us"] != decision["measured"]["candidate"]["public_p95_us"]
        or q["limit_p95_us"] != decision["p95_limit_us"]
        or q["heldout_cases"] != len(sealed) + len(decision["profiles"]["baseline"][0]["cases"])):
        return None, "The publication receipt disagrees with packed graph size, checked cases or public inference latency."
    return dict(q, decision_sha256=evidence["decision_sha256"], primary_report_sha256=digest), (
        "Selected the smallest independently qualified packed graph within the public inference latency limit.")


_ORIG_SOURCE_IDENTITY = source_identity


def run_cycle(store_path, *, check=lambda: None, qualification_dir=None, expected_head=None,
              expected_source=None, expected_arena=None, component_journal=None):
    """Inspect current executable roots and publish only an independently qualified packed layout."""
    if source_identity is _ORIG_SOURCE_IDENTITY and qualification_dir is None:
        import ctypes as C
        from moc_native_sleep import (
            ANPM_SLEEP_ERR_FOREGROUND,
            ANPM_SLEEP_ERR_LOW_MEMORY,
            ANPM_SLEEP_ERR_STALE,
            SLEEP_CHECK_FN,
            lib as _sleep_lib,
            raise_sleep,
            take_json as _sleep_take_json,
            to_json_bytes as _sleep_json,
        )
        from moc_ram_guard import LowMemoryError

        opts = {}
        if expected_head is not None:
            opts["expected_head"] = expected_head
        if expected_source is not None:
            opts["expected_source"] = expected_source
        if expected_arena is not None:
            opts["expected_arena"] = expected_arena
        if component_journal is not None:
            opts["component_journal"] = str(component_journal)

        captured = []

        @SLEEP_CHECK_FN
        def cb(_ctx):
            try:
                check()
                return 0
            except LowMemoryError as exc:
                captured.append(exc)
                return ANPM_SLEEP_ERR_LOW_MEMORY
            except Exception as exc:
                captured.append(exc)
                return ANPM_SLEEP_ERR_FOREGROUND

        out = C.c_void_p()
        rc = _sleep_lib().anpm_sleep_run_cycle(
            os.fsencode(Path(store_path)),
            _sleep_json(opts) if opts else None,
            cb,
            None,
            C.byref(out),
        )
        if captured:
            raise captured[0]
        if rc == ANPM_SLEEP_ERR_STALE:
            raise_sleep(rc, StaleGeneration)
        if rc != 1:
            raise_sleep(rc, ValueError)
        return _sleep_take_json(out)
    start = perf_counter_ns()
    check()
    path = Path(store_path).expanduser().resolve()
    if not path.is_dir():
        raise ValueError("Supply an existing ANPM store directory")
    source = source_identity(path, check=check)
    previous = head(path)
    if ((expected_head is not None and previous != expected_head) or
        (expected_source is not None and source != expected_source)):
        raise StaleGeneration("Learned state or serving head differs from the supplied baseline")
    roots = load_roots(path, check)
    scan = plan_scan(roots, path, trace_uses(path, check))
    priority = {row["contract"]: i for i, row in enumerate(scan["roots"])}
    groups = discover(roots, check, priority=priority)
    result = dict(status="retained", published=False, source=source, selected="incumbent", proposed_layout=None,
                  selection_policy=SELECTION_POLICY, pathways=len(roots),
                  qualified_numeric_roots=sum(bool(r.pattern) for r in roots), overlap_groups=list(groups),
                  candidates=[], teacher_positions=0, head_before=previous, deployment={})
    measured = {}
    for names, nested in candidates(groups):
        check()
        blob, charges = pack(roots, groups, names, nested, check=check)
        digest = sha256(blob).hexdigest()
        if digest in measured:
            continue
        layout = ("nested_" if nested else "") + "+".join(sorted(names)) if names else "local"
        row = dict(layout=layout, helpers=list(names), nested=nested, arena_sha256=digest,
                   image_bytes=len(blob), byte_breakdown=charges, helper_calls=charges["helper_reference_opcodes"])
        if groups:
            image = DirectImage(blob)
            try:
                row.update(_profile(image, roots, path, check), allocation=image.stats(), equivalent=True)
            except CandidateMismatch as exc:
                row.update(equivalent=False, rejection=str(exc))
            finally:
                image.close()
        measured[digest] = row
    q = None
    if groups:
        with pin(path) as generation:
            incumbent_mode = "leased" if generation is not None and generation.source == source else "growing"
        baseline_blob = incumbent_image(path, source, previous, check=check)
        baseline_hash = sha256(baseline_blob).hexdigest()
        if baseline_hash not in measured:
            image = DirectImage(baseline_blob)
            try:
                measured[baseline_hash] = dict(layout="incumbent", arena_sha256=baseline_hash, image_bytes=len(baseline_blob),
                                               equivalent=True, **_profile(image, roots, path, check))
            finally:
                image.close()
        baseline = measured[baseline_hash]
        verified = [row for row in measured.values() if row.get("equivalent")]
        smallest = min(verified, key=lambda row: (row["image_bytes"], row["layout"])) if verified else None
        if smallest:
            result["smallest_image"] = smallest["layout"]
        if not baseline.get("equivalent"):
            reason = "The serving baseline could not reproduce the canonical pathways."
        elif smallest["image_bytes"] >= baseline["image_bytes"]:
            reason = "No verified arrangement is smaller than the incumbent packed graph."
        else:
            directory = qualification_dir or os.environ.get("ANPM_SLEEP_QUALIFICATION_DIR")
            base = Path(directory or (Path(os.environ.get("XDG_STATE_HOME", Path.home()/".local/state"))
                                      / "anpm/sleep-qualifications")).expanduser().resolve()
            runtime = runtime_identity()
            folder = qualified_slot(base, source, previous, runtime)
            if directory and not folder.is_dir() and (base / "decision.json").is_file():
                folder = base
            if base == path or base.is_relative_to(path) or folder.resolve().is_relative_to(path):
                raise ValueError("Deployment evidence must come from an independent directory outside the learned store")
            try:
                q, reason = _qualification(folder, source, measured, baseline, incumbent_mode, previous,
                                           runtime, check, result["deployment"])
            except (KeyError, IndexError, TypeError, ValueError, FileNotFoundError) as exc:
                reason = f"Invalid independent deployment evidence. The incumbent stays active ({exc})."

        if smallest and baseline.get("equivalent"):
            compared = measured.get(result["deployment"].get("arena_sha256"), smallest)
            result["proposed_layout"] = compared["layout"] if compared["image_bytes"] < baseline["image_bytes"] else None
            result["graph_comparison"] = dict(
                reference_layout=baseline["layout"], candidate_layout=compared["layout"],
                basis="independently tested" if result["deployment"].get("arena_sha256") else "smallest verified",
                reference_bytes=baseline["image_bytes"], candidate_bytes=compared["image_bytes"],
                bytes_saved=baseline["image_bytes"] - compared["image_bytes"],
                reference_kernel_ns=baseline["median_root_kernel_ns"], candidate_kernel_ns=compared["median_root_kernel_ns"],
                smallest_layout=smallest["layout"], smallest_bytes=smallest["image_bytes"])
    else:
        reason = "The store is empty." if not roots else "No checked numerical expression is shared across two roots."
    result.update(candidates=list(measured.values()), candidate_count=len(measured))
    check()
    if source_identity(path, check=check) != source or head(path) != previous:
        raise StaleGeneration("Learned state or serving head changed while evaluating sleep candidates")
    if q is not None:
        if expected_arena is not None and q["arena_sha256"] != expected_arena:
            raise StaleGeneration("Qualified graph differs from the requested publication")
        row = measured[q["arena_sha256"]]
        blob, _ = pack(roots, groups, row["helpers"], row["nested"], check=check)
        check()
        key = publish(path, blob, source=source, expected_head=previous, qualification=q, check=check)
        if key != previous["active"]:
            result.update(selected=row["layout"], status="published", published=True)
        else:
            reason = "This qualified generation already serves the store."
    # A scoped physical re-encoding retains the existing contract and teaching proof.
    # A qualified immutable generation has its own source-bound publication protocol.
    if (not previous["active"] and q is None and expected_head is None and expected_source is None and expected_arena is None
            and any(r.contract.get("policy") == "typed-component-v1" for r in roots)):
        from moc_component_sleep import consolidate
        component = consolidate(path, check, expected_head=previous, journal=component_journal)
        if component:
            result["component_consolidation"] = component
            if component["published"]:
                result.update(published=True, status="published", selected=component["selected"])
                reason = component["reason"]
    result.update(reason=reason, head_after=head(path), elapsed_ms=(perf_counter_ns()-start) / 1e6)
    return result


if __name__ == "__main__":
    from moc_ram_guard import guarded_training
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--store", required=True, type=Path)
    args = parser.parse_args()
    with guarded_training() as guard:
        print(json.dumps(run_cycle(args.store, check=guard.check), indent=2))
