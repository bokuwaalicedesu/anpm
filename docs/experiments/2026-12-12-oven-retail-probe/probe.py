"""Run the four frozen live desktop requests against isolated filesystem snapshots."""
import argparse
from decimal import Decimal
import hashlib
import importlib
import json
from pathlib import Path
from shutil import copytree
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(HERE.parent / "2026-12-12-fallback-audit"))
from moc_client import ask_moc
from moc_ram import RamAdmissions
from moc_ram_guard import guarded_training
from warm_bypass import environment

CASES = ("independent", "dependent", "oven_alone", "retail_alone")


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(directory):
    return {str(path.relative_to(directory)): fingerprint(path)
            for path in sorted(directory.rglob("*")) if path.is_file()}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", default=Path.home()/".local/state/anpm/pathways", type=Path)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    panel = json.loads((HERE / "panel.json").read_text())
    img = ROOT / panel["image"]
    assert img.is_file()
    source = args.source.resolve()
    if args.output.resolve().is_relative_to(source):
        cli.error("Write the report outside the read-only source snapshot.")
    assert len(list(source.glob("*.apm"))) == 15, "Use the original 15-record store or an equivalent snapshot."
    source_files = manifest(source)
    with guarded_training() as guard, tempfile.TemporaryDirectory(prefix="anpm-oven-retail-") as temp:
        seed = Path(temp)/"seed"
        copytree(source, seed)
        assert source_files == manifest(seed)
        # Ground truth for the live quote, retrieved independently of every measured handler.
        quote = importlib.import_module("bench-supported-six").quote(None)
        assert quote["currency"] == "USD"
        report = dict(panel_sha256=fingerprint(HERE/"panel.json"), image_sha256=fingerprint(img),
                      source_sha256=hashlib.sha256(json.dumps(source_files,sort_keys=True).encode()).hexdigest(),
                      source_checkpoint_hashes={k:v for k,v in source_files.items() if k.endswith(".apm")},
                      reference_quote=quote, expected_seven_bag_subtotal=str(7*Decimal(quote["price"])),
                      environment=environment(), cases={})
        report["ram_before"] = guard.check()
        for case in CASES:
            path = Path(temp)/case
            copytree(seed, path)
            store = RamAdmissions(path)
            initial = store.measure()
            # Use the actual front door. The retail control deliberately has no attachment.
            image = None if case=="retail_alone" else str(img)
            observed = guard.check()
            start = time.perf_counter_ns()
            run = ask_moc(panel[case], desktop_clock=panel["clock"], admissions_path=store,
                          grounded=True, image=image, save=False, on_event=lambda _event:guard.check() if guard.error else None)
            elapsed = (time.perf_counter_ns()-start)/1e6
            guard.check()
            native = run.get("native") or {}
            fields = ("id","route","route_kind","execution_route","reason","answer","accepted","skill",
                      "prompt_rows","decode_rows","admission","evidence","bindings","context_trace",
                      "program","stages","elapsed_ms")
            row = {k:run[k] for k in fields if k in run}
            row.update(prompt=panel[case], image=panel["image"] if image else None, wall_ms=elapsed,
                       store_before=initial,store_after=store.measure(),ram_before=observed,
                       teacher={k:native[k] for k in ("id","finish_reason","engine_timings","rendered_prompt")
                                if k in native})
            report["cases"][case] = row
            args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
            print(case,run.get("execution_route"),round(elapsed,2),run.get("prompt_rows"),run.get("decode_rows"),
                  run["answer"],flush=True)
        report["source_identical_after"] = manifest(source) == source_files
        assert report["source_identical_after"]
        args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")


if __name__ == "__main__":
    main()
