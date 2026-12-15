"""Reopen the deployed store separately from the pre-sleep snapshot and writable shadow copies."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from moc_ram import Packed, encode
from receipt_check import HERE, check


def compare(before, after):
    decision = json.loads((HERE/"sleep/decision.json").read_bytes())["component_consolidation"]
    active = next(r for r in decision["candidates"] if r["layout"] == decision["selected"])
    key = bytes.fromhex(decision["contract_id"])
    filename = key.hex()+".apm"
    original = Packed.read(before/filename, key)
    if json.loads(original.program) != decision["candidates"][0]["program"]:
        raise ValueError("Pre-sleep checkpoint differs from the measured incumbent")
    if json.loads(Packed.read(after/filename, key).program) != active["program"]:
        raise ValueError("Post-sleep checkpoint differs from the published candidate")
    run_dir = HERE/"receipts"
    check(after, run_dir/"after")
    for row in decision["candidates"][1:]:
        if row["layout"] == active["layout"]:
            continue
        with TemporaryDirectory() as tmp:
            local = Path(tmp)/"shadow"
            shutil.copytree(before, local)
            edited = original._replace(program=encode(row["program"]))
            (local/filename).write_bytes(edited.serialize())
            check(local, run_dir/f"shadow-{row['code_bytes']}B")
    by_size = {json.loads(p.read_bytes())["code_bytes"]:p for p in run_dir.glob("*/receipt-results.json")}
    for row in decision["candidates"]:
        p = by_size[row["code_bytes"]]
        grade = json.loads(p.read_bytes())
        assert grade["served_program"] == row["program"] and grade["local_shared_operands"] == row["references"]
        assert grade["economic_checkpoint_bytes"] == row["record_bytes"]
        assert all(pr["source_shape"]["divisions"] == row["divisions"] for pr in grade["projects"])
        contents = Packed.read(before/filename,key)._replace(program=encode(row["program"])).serialize()
        assert sha256(contents).hexdigest() == grade["checkpoint_sha256"]


if __name__ == "__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("before", type=Path)
    cli.add_argument("after", type=Path)
    args=cli.parse_args()
    compare(args.before,args.after)
