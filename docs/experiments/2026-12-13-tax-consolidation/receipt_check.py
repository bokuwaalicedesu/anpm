"""Execute independently graded receipt files emitted by the ordinary ANPM entry."""
import argparse
import ast
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_goods_apps import context, identifier
from moc_goods_graph_view import decode_component

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parent / "2026-12-13-goods-apps" / "panel.json"
FRESH = HERE / "fresh-receipts.json"


def read_verified(path, expected):
    material = path.read_bytes()
    if sha256(material).hexdigest() != expected:
        raise ValueError("Frozen input changed: " + str(path))
    return json.loads(material)


def save(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def oracle(argv, spec):
    subtotal = int(argv[0]) * int(argv[1])
    basis = spec["rate_bps"] if spec["rate_bps"] is not None else int(argv[2])
    tax = int((Decimal(subtotal) * basis / 10000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    amounts = dict(subtotal=subtotal, tax=tax, total=subtotal + tax)
    return [f"{key}={amounts[key]}" for key in spec["fields"]]


def cases(spec, invalid, reserve):
    for i, argv in enumerate(spec["argv"], 1):
        yield ("Original values", str(i), argv, oracle(argv, spec))
    base = spec["argv"][0]
    for name in invalid:
        argv = base[:-1] if name == "missing operand" else base + ["0"] if name == "extra operand" else [name, *base[1:]]
        yield ("Original invalid inputs", name, argv, None)
    for i, argv in enumerate(reserve, 1):
        yield ("Fresh values", str(i), argv, oracle(argv, spec))


def source_shape(source):
    function = next(node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef) and node.name == "calculate")
    variables = {s.targets[0].id: s.value for s in function.body if isinstance(s, ast.Assign)}
    return dict(divisions=sum(isinstance(n, ast.FloorDiv) for n in ast.walk(function)),
                tax=ast.unparse(variables["tax"]), total=ast.unparse(variables["total"]),
                total_reads_tax=any(isinstance(n, ast.Name) and n.id == "tax" for n in ast.walk(variables["total"])))


def check(source_store, folder):
    panel = read_verified(ORIGINAL, "53ed31c3bfa596933ab53f02db558282b4563098bdd50aa52468c8664dd1dc9a")
    reserve = read_verified(FRESH, "fc78a3c96d73ad946edebffc53d8d18d7bfe6fa19d17b5a448a10ad2f1fc71a3")
    os.environ.update(ANPM_ROUTER_TEACHING="off", ANPM_AUTO_SLEEP="off")
    folder.mkdir(exist_ok=True, parents=True)
    projects = []
    with TemporaryDirectory(prefix="anpm-receipt-check-") as tmp:
        store_path = Path(tmp) / "pathways"
        shutil.copytree(source_store, store_path)
        store = ram_admission_store(store_path)
        key = identifier("economics")
        program = store.lookup_execution_id(key)["program"]
        view = decode_component(context("economics"), program)
        save(folder / "economics-graph.json", view)
        checkpoint = store_path / (key + ".apm")
        info = dict(time_utc=datetime.now(timezone.utc).isoformat(), checkpoint_count=len(list(store_path.glob("*.apm"))),
                    contract_id=key, checkpoint_sha256=sha256(checkpoint.read_bytes()).hexdigest(),
                    economic_checkpoint_bytes=checkpoint.stat().st_size, served_program=program,
                    code_bytes=view["code_bytes"], local_shared_operands=sum(e["kind"] == "shared" for e in view["edges"]),
                    python=sys.version.split()[0], projects=projects)
        with patch("moc_client.native_control", side_effect=AssertionError("Receipt composition requested the teacher")):
            for spec in panel["projects"]:
                r = ask_moc(spec["prompt"], admissions_path=store, grounded=True, save=False)
                if r["route"] != "moc" or r["prompt_rows"] + r["decode_rows"] or not r["accepted"]:
                    raise ValueError(f"{spec['id']} did not run entirely on ANPM")
                app = r["goods_app"]
                assets = folder / "assets"
                assets.mkdir(exist_ok=True)
                artifact = assets / Path(app["filename"]).name
                artifact.write_text(app["source"])
                save(folder / (spec["id"] + "-trace.json"), r)
                project = dict(id=spec["id"], prompt=spec["prompt"], compose_ms=r["elapsed_ms"],
                               artifact=artifact.relative_to(folder).as_posix(), source_sha256=sha256(artifact.read_bytes()).hexdigest(),
                               source_shape=source_shape(app["source"]), teacher_positions=r["prompt_rows"] + r["decode_rows"],
                               roots=app["roots"], checks=[])
                for group, case_id, argv, expected in cases(spec, panel["invalid"], reserve["argv"][spec["id"]]):
                    t0 = perf_counter_ns()
                    result = subprocess.run([sys.executable, "-I", str(artifact), *argv], cwd=tmp,
                                            text=True, capture_output=True, timeout=5)
                    elapsed = (perf_counter_ns() - t0) / 1e6
                    passed = ((result.returncode == 0 and result.stdout.splitlines() == expected)
                              if expected is not None else result.returncode != 0 and not result.stdout)
                    project["checks"].append(dict(group=group, id=case_id, argv=argv, expected=expected,
                                                  stdout=result.stdout, stderr=result.stderr, exit=result.returncode,
                                                  elapsed_ms=elapsed, passed=passed))
                projects.append(project)
    save(folder / "receipt-results.json", info)
    results = [row for p in projects for row in p["checks"]]
    print("Receipt subprocesses", sum(row["passed"] for row in results), "/", len(results),
          "across", len(projects), "apps;", info["local_shared_operands"], "shared operand(s)")
    if len(results) != 36 or not all(c["passed"] for c in results):
        raise SystemExit(1)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("snapshot", type=Path, help="Readable checkpoint directory. Checks execute on a separate copy.")
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    check(args.snapshot.resolve(), args.output.resolve())
