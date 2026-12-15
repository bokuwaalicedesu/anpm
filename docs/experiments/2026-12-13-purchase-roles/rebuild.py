"""Reconstruct both purchase contracts without a teacher connection."""
import json
import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from inkling import save_report
from moc_packed_index import PackedIndex
from moc_purchase_roles import key, lookup, _latest
from moc_ram import RamAdmissions
from moc_receipt_role_teacher import qualify, teacher_folder

HERE = Path(__file__).resolve().parent


def main():
    origin = Path.home() / ".local/state/anpm/pathways"
    baseline = Path.home() / ".cache/anpm/study/2026-12-13-purchase-roles/before"
    if os.readlink("/proc/self/ns/net") == os.environ["PARENT_NET"]:
        raise RuntimeError("Run in an isolated network namespace.")
    with tempfile.TemporaryDirectory(prefix="purchase-rebuild-",dir=baseline.parent) as tmp:
        root = Path(tmp)
        # Restore the old graph and dated evidence. Do not import a new serving image.
        for p in baseline.glob("*.apm"):
            shutil.copyfile(p, root / p.name)
        for name in ("purchase-role-evidence","purchase-role-evidence-v1"):
            shutil.copytree(origin / name, root / name,
                            ignore=shutil.ignore_patterns("qualification-[0-9]*.json", "*.lock"))
        source = RamAdmissions(root)
        assert _latest(source) is None
        ledgers = sorted(teacher_folder(source).glob("*/qualified.json"))
        test_row = next(json.loads(p.read_bytes()) for p in ledgers
                        if "packets of tea" in json.loads(p.read_bytes())["prompt"])
        pending = dict(prompt=test_row["prompt"], teacher_id=test_row["teacher_id"], teacher_finish="eos",
                       teacher_answer=f"Final price = {test_row['cents']/100:.2f} dollars.")
        with patch.object(socket.socket, "connect", side_effect=AssertionError("Unexpected teacher connection")) as sockets:
            issued = qualify(pending,source,"basic_economics")
            assert issued and issued["decision"]=="admitted", issued
            recheck = qualify(pending,source,"basic_economics")
            assert recheck and recheck["decision"]=="verified", recheck
            actual = _latest(source)
            reference = Path(sys.argv[1]) if len(sys.argv) > 1 else origin
            expected = _latest(RamAdmissions(reference))
            assert actual[1] == expected[1], "The serving payload differs from the ordinary automatic rebuild."
            graph = PackedIndex(source)
            packed = graph.lookup_execution(key(actual[0]))
            assert packed["program"][1] == actual[1]
            decoded = lookup(graph,test_row["prompt"])
            assert decoded and decoded[0] == test_row["cents"] and sockets.call_count==0
            save_report(HERE/"verification/rebuild.json", dict(
                initial_purchase_reader=False, seed_rows=len(ledgers), qualification=issued,repeat_decision=recheck,
                identical_payload=True,teacher_socket_attempts=sockets.call_count,packed_control_cents=decoded[0],
                numerical_contract=decoded[1]["graph_contract_id"],eligible_serving_record=key(actual[0])))


if __name__=="__main__":
    main()
