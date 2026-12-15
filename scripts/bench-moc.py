"""Frozen calendar composition experiment. Run via scripts/dev.sh run python."""
import argparse
from collections import Counter
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import time
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "benchmarks/moc-calendar-v1.json"
FIXTURE_SHA = "ea92334268dc15905cdd5356fdc5490c91d7f79d5493202903be2b7bfebfccee"
TRAIN_CLOCK = dt.datetime.fromisoformat("2024-06-15T12:00:00+00:00")
VARIANTS = ("compose", "whole", "direct", "rules")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def iso(value):
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def fixtures():
    if digest(FIXTURE.read_bytes()) != FIXTURE_SHA:
        raise ValueError("Frozen fixture fingerprint changed; create a new study version.")
    f = json.loads(FIXTURE.read_text())
    for case in f["cases"]:
        if oracle(case) != case["expected"]:
            raise ValueError("GNU calendar oracle disagrees with hand label for " + case["id"])
    return f


def oracle(case):
    """Cross-check the predeclared answer with GNU coreutils rather than the router."""
    if case["split"] == "reject":
        return None
    env = {**os.environ, "LC_ALL": "C", "TZ": case["zone"] or "UTC"}
    def date(spec, fmt):
        return subprocess.check_output(["date", "-d", spec, fmt], env=env, text=True).strip()
    ref = case["reference"]
    if isinstance(ref, int):
        local_day = date(case["instant"], "+%F")
        # Operate on the civil date. Midnight UTC avoids DST offset arithmetic.
        env["TZ"] = "UTC"
        spec = f"{local_day} {ref:+d} days"
    else:
        spec = ref
    return date(spec, "+%A, %F" if case["format"] == "weekday_iso" else "+%F")


def grade(case, accepted, answer):
    expected = case["expected"]
    return {"accepted": bool(accepted),
            "graph_correct": bool(accepted and expected is not None and answer == expected),
            "route_and_answer_correct": (not accepted) if expected is None else bool(accepted and answer == expected),
            "wrong_accept": bool(accepted and (expected is None or answer != expected))}


def latency(times):
    if not times:
        return {"n": 0}
    s = sorted(times)
    return {"n": len(s), "median_ms": statistics.median(s), "p95_ms": s[math.ceil(.95 * len(s)) - 1],
            "min_ms": s[0], "max_ms": s[-1]}


def timed(call):
    start = time.perf_counter_ns()
    result = call()
    return result, (time.perf_counter_ns() - start) / 1e6


def memory():
    data = {}
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.split(":", 1)[0] in ("VmRSS", "VmHWM"):
            data[line.split(":")[0] + "_kib"] = int(line.split()[1])
    return data


def git(*parts):
    return subprocess.check_output(["git", *parts], cwd=ROOT, text=True).strip()


def words(text):
    return set(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


def normalize_prompt(text):
    s = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    s = re.sub(r"\b(tokyo|los angeles|asia/tokyo|america/los_angeles)\b", "<city>", s)
    return " ".join(re.sub(r"\d{4}-\d{2}-\d{2}", "<date>", s).split()).strip(".?!")


def make_exemplars(engine, manifest):
    # Obtain observed whole training answers at a clock disjoint from evaluation.
    entries = []
    for row in manifest["training_rows"]:
        prompt = row["text"]
        run = engine.run(prompt, TRAIN_CLOCK, variant="direct")
        if run["accepted"]:
            entries.append({"prompt": prompt, "clock": TRAIN_CLOCK.isoformat(), "answer": run["answer"],
                            "bindings": run["bindings"], "program": run["program"]})
    return entries


def nearest_response(case, routed, exemplars):
    if not routed["accepted"] or not exemplars:
        return {"accepted": False, "answer": None, "reason": "router abstained or no stored training answer"}
    slots = ("reference", "format", "zone", "offset_days", "literal_date")
    query = words(case["prompt"])
    def key(example):
        tokens = words(example["prompt"])
        binding = example["bindings"]
        matches = sum(routed["bindings"].get(k) == binding.get(k) for k in slots)
        return matches, len(query & tokens) / len(query | tokens)
    best = max(exemplars, key=key)
    return {"accepted": True, "answer": best["answer"], "source": best["prompt"], "matches": key(best)}


def summarize(records):
    by_method = {}
    for method in [*VARIANTS, "exact", "nearest_whole"]:
        by_split = {}
        for split in ("heldout", "known", "reject", "all"):
            rows = [r for r in records if split == "all" or r["split"] == split]
            grades = [r["methods"][method]["grade"] for r in rows]
            accepted = sum(g["accepted"] for g in grades)
            wrong = sum(g["wrong_accept"] for g in grades)
            by_split[split] = {"n": len(rows), "accepted": accepted,
                "graph_correct": sum(g["graph_correct"] for g in grades),
                "route_and_answer_correct": sum(g["route_and_answer_correct"] for g in grades),
                "wrong_accepts": wrong, "wrong_among_accepted": wrong / accepted if accepted else None,
                "correct_coverage_all_cases": sum(g["graph_correct"] for g in grades) / len(grades)}
        by_method[method] = by_split
    return by_method


def save(path, obj):
    tmp = path.with_name(path.name + ".partial")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)


def open_report(path, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as out:
        json.dump({"started_utc": now(), "status": "started", "mode": mode}, out)


def native_result(run):
    return {k: run[k] for k in ("id", "created_at", "route", "rendered_prompt", "answer",
        "finish_reason", "elapsed_ms", "prompt_rows", "decode_rows", "native", "tokens")}


def native_samples(f, path):
    from moc_client import native_control
    open_report(path, "ordinary_native_control")
    cases = {c["id"]: c for c in f["cases"]}
    record = {"started_utc": now(), "fixture_sha256": FIXTURE_SHA,
        "method": "One ordinary warmup, then paired subset in predefined order. Outer wall covers native_control; elapsed_ms inside run covers HTTP completion. Compare semantic output exactly against target string.", "samples": []}
    try:
        native_control("What is seven plus eight?", TRAIN_CLOCK, default_zone="Asia/Tokyo")
        for cid in f["native_subset"]:
            c = cases[cid]
            run, wall = timed(lambda: native_control(c["prompt"], iso(c["instant"]), default_zone=f["default_zone"]))
            if run["route"] != "inkling" or not run["prompt_rows"]:
                raise ValueError("Ordinary Inkling control did not execute native inference.")
            record["samples"].append({"id": cid, "wall_ms": wall, "run": native_result(run)})
            save(path, record)
        record["status"] = "completed"
    except Exception as exc:
        record.update(status="error", error=str(exc))
        raise
    finally:
        record["completed_utc"] = now()
        save(path, record)


def experiment(f, path, native_path, repeats):
    from moc_core import CalendarMoC
    open_report(path, "frozen_test")
    native = json.loads(native_path.read_text()) if native_path else None
    if native and (native["status"] != "completed" or native["fixture_sha256"] != FIXTURE_SHA):
        raise ValueError("Native reference incomplete or from a different fixture.")
    reference = {r["id"]: r for r in native["samples"]} if native else {}
    rec = {"started_utc": now(), "fixture": str(FIXTURE.relative_to(ROOT)), "fixture_sha256": FIXTURE_SHA,
           "native_reference_sha256": digest(native_path.read_bytes()) if native_path else None,
           "source_sha256": {s: digest((ROOT / "scripts" / s).read_bytes()) for s in ("bench-moc.py", "moc_core.py")},
           "method": {"offline_clock": "perf_counter_ns around full core including stage construction",
                      "oracle": "Hand-annotated values independently checked using GNU date in the named IANA zone.",
                      "frozen": "No training/admission on test inputs; run manifest and whole-output membership checked.",
                      "output_contract": "Exact ISO or English Weekday, YYYY-MM-DD; correct abstention required on negative controls.",
                      "warm_repetitions_per_case": repeats,
                      "retrieval_controls": "Training-text/instant exact whole answer; nearest whole answer on frozen routed slots with Jaccard token-overlap tiebreak, prediction-only use of the direct baseline output fields. Both draw answers solely from training text at an earlier date.",
                      "cold": "Engine construction and first run measured separately in a fresh Python process; module imports excluded.",
                      "native_baseline": "Clock and default zone communicated to ordinary Inkling through a system message; actual native run, same output contract and same prompts. Core receives structured clock/zone. Compare elapsed_ms only with the described boundaries."},
           "environment": {"python": platform.python_version(), "kernel": platform.release(),
                           "repo_head": git("rev-parse", "HEAD"), "rss_preinit": memory()},
           "cases": [], "native_pairs": []}
    try:
        engine, rec["init_ms"] = timed(CalendarMoC)
        manifest = engine.manifest()
        rec["manifest"] = manifest
        initial = digest(canonical(manifest))
        rec["environment"]["rss_postinit"] = memory()
        rec["frozen_manifest_sha256"] = initial
        # Preserve first ever query of the new router before executing training exemplars.
        first = f["cases"][0]
        sample, duration = timed(lambda: engine.run(first["prompt"], iso(first["instant"]), variant="compose"))
        rec["first_query"] = {"id": first["id"], "wall_ms": duration, "run": sample, "grade": grade(first,sample["accepted"], sample["answer"])}
        origins = make_exemplars(engine, manifest)
        rec["whole_answer_population"] = origins
        outputs = {e["answer"] for e in origins}
        spelling = {normalize_prompt(row["text"]) for row in manifest["training_rows"]}
        exact = {(e["prompt"], e["clock"]): e for e in origins}
        for c in f["cases"]:
            instant = iso(c["instant"])
            row = {"id": c["id"], "split": c["split"], "wording_family": c["wording_family"], "oracle": c["expected"],
                   "target_seen_in_training_answer_bank": c["expected"] in outputs,
                   "normalized_prompt_seen_in_training": normalize_prompt(c["prompt"]) in spelling, "methods": {}}
            for mode in VARIANTS:
                run, elapsed = timed(lambda: engine.run(c["prompt"], instant, default_zone=f["default_zone"], variant=mode))
                row["methods"][mode] = {"run": run, "wall_ms": elapsed, "grade": grade(c, run["accepted"], run["answer"])}
            match = exact.get((c["prompt"], instant.isoformat()))
            hit = {"accepted": match is not None, "answer": match["answer"] if match else None}
            row["methods"]["exact"] = {"run": hit, "grade": grade(c, hit["accepted"], hit["answer"])}
            hit = nearest_response(c, row["methods"]["direct"]["run"], origins)
            row["methods"]["nearest_whole"] = {"run": hit, "grade": grade(c, hit["accepted"], hit["answer"])}
            rec["cases"].append(row)
        rec["summary"] = summarize(rec["cases"])
        rec["warm_wall_ms"] = {}
        rec["warm_summary"] = {}
        for mode in VARIANTS:
            times = []
            for trial in range(repeats):
                # Rotate order deterministically; no graph admissions or answer caching.
                cases = f["cases"]
                shift = trial % len(cases)
                for c in cases[shift:] + cases[:shift]:
                    instant = iso(c["instant"])
                    _, elapsed = timed(lambda: engine.run(c["prompt"], instant, default_zone=f["default_zone"], variant=mode))
                    times.append(elapsed)
            rec["warm_wall_ms"][mode] = times
            rec["warm_summary"][mode] = latency(times)
        save(path, rec)
        if native:
            from moc_client import native_control
            for c in f["cases"]:
                if c["id"] not in reference:
                    continue
                ref = reference[c["id"]]
                start = time.perf_counter_ns()
                result = engine.run(c["prompt"], iso(c["instant"]), default_zone=f["default_zone"])
                fallback = None
                if not result["accepted"]:
                    fallback = native_result(native_control(c["prompt"], iso(c["instant"]), default_zone=f["default_zone"]))
                hybrid_ms = (time.perf_counter_ns()-start)/1e6
                if fallback and (fallback["route"] != "inkling" or fallback["rendered_prompt"] != ref["run"]["rendered_prompt"]):
                    raise ValueError("Fallback and matched ordinary control context differ.")
                answer = fallback["answer"] if fallback else result["answer"]
                rec["native_pairs"].append({"id": c["id"], "hybrid_wall_ms": hybrid_ms,
                    "control_wall_ms": ref["wall_ms"], "control_http_ms": ref["run"]["elapsed_ms"],
                    "control_prompt_rows": ref["run"]["prompt_rows"], "control_decode_rows": ref["run"]["decode_rows"],
                    "control_answer": ref["run"]["answer"], "hybrid_answer": answer, "expected": c["expected"],
                    "control_exact": (ref["run"]["answer"] == c["expected"]) if c["expected"] is not None else None,
                    "hybrid_exact": (answer == c["expected"]) if c["expected"] is not None else None,
                    "graph_route": bool(result["accepted"]), "router_work": result["router_work"], "fallback": fallback})
            pairs = rec["native_pairs"]
            work = {}
            for key in ("prompt_rows", "decode_rows"):
                baseline = sum(e["control_" + key] for e in pairs)
                actual = sum(e["fallback"][key] for e in pairs if e["fallback"])
                work[key] = {"ordinary": baseline, "hybrid_inkling": actual,
                             "inkling_row_avoidance": 1 - actual/baseline if baseline else None}
            nc = sum(e["ordinary"] for e in work.values())
            nh = sum(e["hybrid_inkling"] for e in work.values())
            scored = [e for e in pairs if e["expected"] is not None]
            rec["paired_summary"]={"n": len(pairs), "n_calendar": len(scored), "rows": work,
                "ordinary_all_rows": nc, "hybrid_inkling_all_rows": nh, "inkling_row_avoidance": 1-nh/nc,
                "neural_op_ncar": None, "ncar_note": "No common arithmetic-operation denominator. Inkling input/continuation rows and lightweight router work are separately counted.",
                "n_fallback": sum(e["fallback"] is not None for e in pairs),
                "n_ordinary_exact":sum(e["control_exact"] for e in scored), "n_hybrid_exact":sum(e["hybrid_exact"] for e in scored),
                "ordinary_full_wall":latency([e["control_wall_ms"] for e in pairs]),
                "hybrid_full_wall":latency([e["hybrid_wall_ms"] for e in pairs])}
        rec["after_manifest_sha256"] = digest(canonical(engine.manifest()))
        rec["frozen_during_test"] = rec["after_manifest_sha256"] == initial
        rec["environment"]["rss_end_including_evidence"] = memory()
        rec["status"] = "completed"
    except Exception as exc:
        rec.update(status="error", error=str(exc))
        raise
    finally:
        rec["completed_utc"] = now()
        save(path, rec)
    for method, summary in rec["summary"].items():
        print(method, summary["heldout"], summary["reject"])
    print("paired", rec.get("paired_summary"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="A new JSON file.")
    parser.add_argument("--native-control-only", action="store_true")
    parser.add_argument("--native-reference", type=Path)
    parser.add_argument("--repeats", type=int, default=10)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("A positive repetition count is required.")
    f = fixtures()
    if args.native_control_only:
        native_samples(f, args.output)
    else:
        experiment(f, args.output, args.native_reference, args.repeats)

if __name__ == "__main__":
    main()
