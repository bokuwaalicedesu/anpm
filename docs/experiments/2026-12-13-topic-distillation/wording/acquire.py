"""Reproduce the repair from the two previously published misses through the local HTTP API."""

import argparse
import json
from pathlib import Path
import shutil
import sys
from time import perf_counter

from moc_induced_teaching import active_records
from moc_admission import ram_admission_store
from moc_purchase_wording import FOLDER
from moc_portable_server import create_server
from threading import Thread
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent.parent / "2026-12-13-example-induction"
panel = json.loads((PREVIOUS / "panel.json").read_bytes())
previous = json.loads((PREVIOUS / "repair/runs/relocated.json").read_bytes())
parser = argparse.ArgumentParser()
parser.add_argument("--store", type=Path, required=True)
parser.add_argument("--out", type=Path, default=HERE)
parser.add_argument("--roles", action="store_true")
parser.add_argument("--scaffold", action="store_true")
parser.add_argument("--reserve-scaffold", action="store_true")
args = parser.parse_args()
args.out.mkdir(exist_ok=True, parents=True)
(src,) = (row for row in active_records(ram_admission_store(args.store)) if "tessel" in row["aliases"])
misses = {r["id"] for r in previous["results"] if r["kind"] == "supported" and not r["verified"]}
assert len(misses) == 2
prompts = [r["prompt"] for r in panel["supported"] if r["id"] in misses]
body = dict(graph_id=src["id"], lesson_id="tessel-wording-01", prompts=prompts)
if args.roles or args.reserve_scaffold:
    former_reserve = json.loads((PREVIOUS / "repair-reserve.json").read_bytes())
    reserve_result = json.loads((PREVIOUS / "repair/runs/sealed-reserve.json").read_bytes())
    earlier_misses = {
        r["id"] for r in reserve_result["results"] if r["kind"] == "supported" and not r["verified"]
    }
    body.update(
        lesson_id="tessel-wording-roles-02",
        curriculum="roles",
        prompts=prompts + [r["prompt"] for r in former_reserve["supported"] if r["id"] in earlier_misses],
    )
if args.scaffold:
    body.update(lesson_id="tessel-wording-scaffold-03", curriculum="scaffold")
if args.reserve_scaffold:
    body.update(lesson_id="tessel-wording-scaffold-04", curriculum="scaffold", prompts=body["prompts"][-1:])
with create_server(args.store, port=0) as srv:
    t = Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        start = perf_counter()
        req = Request(
            f"http://127.0.0.1:{srv.server_port}/v1/discover/wording",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(req, timeout=900) as stream:
            out = json.load(stream)
        elapsed = perf_counter() - start
    finally:
        srv.shutdown()
        t.join()
with (args.out / "acquisition.json").open("x") as f:
    json.dump(dict(input=body, response=out, wall_ms=1000 * elapsed), f, indent=2)
shutil.copytree(args.store / FOLDER, args.out / FOLDER, ignore=shutil.ignore_patterns("*.lock"))
print(
    out["status"], len(out.get("accepted", [])), len(out.get("declined", [])), round(elapsed, 2), flush=True
)
