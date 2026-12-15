"""Exercise publication transitions on a disposable restored store with explicit fixture gates."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "scripts"))
from moc_client import ask_moc
import moc_sleep_generation as lifecycle
from moc_ram import RamAdmissions
from moc_sleep import discover, load_roots, pack


def request(store, prompt):
    run = ask_moc(
        prompt, admissions_path=store, grounded=True, save=False, desktop_clock="2026-12-12T00:00:00+00:00"
    )
    return {k: run.get(k) for k in ("route", "answer", "prompt_rows", "decode_rows")} | {
        "backend": run["context_trace"]["numeric_backend"]
    }


def trial():
    os.environ["ANPM_SLEEP_GENERATIONS"] = "on"
    os.environ["ANPM_NATIVE_URL"] = "http://127.0.0.1:1"
    prompt = " || ".join(json.loads((HERE / "workload.json").read_text())[0])
    with lifecycle.benchmark_workspace(prefix="sleep-generation-drill-") as tmp:
        root = Path(tmp)
        with tarfile.open(HERE / "serving-seed.tar.gz") as tar:
            tar.extractall(root, filter="data")
        canonical = RamAdmissions(root)
        source = lifecycle.source_identity(root)
        evidence = [("before", request(canonical, prompt))]
        roots = load_roots(root)
        groups = discover(roots)
        blob, _ = pack(roots, groups, ["rate_fraction", "percentage_amount"], nested=True)
        gates = dict(
            source=source,
            arena_sha256=sha256(blob).hexdigest(),
            heldout_cases=1,
            heldout_passed=1,
            regressions=0,
            baseline_resident_bytes=2,
            candidate_resident_bytes=1,
            limit_p95_us=2.0,
            candidate_p95_us=1.0,
            fixture="Deliberately synthetic gate values to reach lifecycle states; no efficiency claim",
        )
        new = lifecycle.stage_benchmark(
            root, blob, source=source, expected_head=lifecycle.head(root), qualification=gates
        )
        evidence.append(("published", request(canonical, prompt)))
        worker = subprocess.run(
            [sys.executable, __file__, "--worker", str(root)], text=True, check=True, capture_output=True
        )
        evidence.append(("restarted", json.loads(worker.stdout)))
        with lifecycle.serving_store(canonical) as in_flight:
            assert in_flight is not canonical
            lifecycle.rollback(root, expected_head=lifecycle.head(root))
            evidence.append(("existing_reader_after_rollback", request(in_flight, prompt)))
        evidence.append(("new_reader_after_rollback", request(canonical, prompt)))
        assert lifecycle.source_identity(root) == source
        assert all(r["route"] == "moc" and r["prompt_rows"] == r["decode_rows"] == 0 for _, r in evidence)
        assert len({r["answer"] for _, r in evidence}) == 1
        assert "20 litres" in evidence[0][1]["answer"] and "220 litres" in evidence[0][1]["answer"]
        assert all("direct" in r["backend"].lower() for _, r in evidence[1:4])
        assert all("direct" not in r["backend"].lower() for _, r in (evidence[0], evidence[4]))
        return dict(
            note=gates["fixture"],
            source=source,
            source_unchanged=True,
            store="disposable seeded copy",
            published_generation=new,
            arena_bytes=len(blob),
            requests=dict(evidence),
            final_head=lifecycle.head(root),
        )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", type=Path)
    args = parser.parse_args()
    if args.worker:
        prompt = " || ".join(json.loads((HERE / "workload.json").read_text())[0])
        print(json.dumps(request(RamAdmissions(args.worker), prompt)))
    else:
        data = json.dumps(trial(), indent=2, ensure_ascii=False) + "\n"
        if args.output:
            args.output.write_text(data)
        else:
            print(data)
