"""Prove reproducibility from a blank pathway catalog and archived teacher receipt files."""

import os
import shutil
import socket
import tempfile
from pathlib import Path
from unittest.mock import patch

from inkling import save_report
from moc_ram import RamAdmissions
from moc_router_text import teach
from moc_three_port_induction import handle
from release import HERE, digest, files, read


def main():
    assert socket.if_nameindex() == [(1,"lo")]
    assert os.environ["PARENT_NET"] != os.readlink("/proc/self/ns/net")
    candidate = read(HERE/"nomination.json")
    assert {f.name:digest(f) for f in Path("scripts").glob("moc_three_port_*.py")} == candidate["code"]
    with tempfile.TemporaryDirectory(prefix="anpm-three-port-") as d:
        store = RamAdmissions(d)
        assert not files(store.path)
        receipts = []
        for name in ("public","cost","energy"):
            item = read(HERE/name/"worker.json")
            item["store"] = str(store.path)
            # Restore teacher evidence only. Exclude any saved approval.
            for f in (HERE/name/"evidence").glob("*/*/*.json"):
                if f.name=="lesson.json":continue
                dest=store.path/"three-port-lessons.v1"/f.relative_to(HERE/name/"evidence")
                dest.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(f,dest)
            # Reuse the earlier actual domain vote. Domain options normally
            # depend on current store contents; only the evidence authorizes.
            with patch("moc_three_port_teacher.request_teacher",side_effect=AssertionError("new call")):
                result=teach(item,lambda *args:item["proposed_domain"])
            assert result["decision"] == ("withheld" if name=="energy" else "admitted")
            receipts.append(dict(mode=name,decision=result["decision"],reason=result["reason"]))
        assert files(store.path)==candidate["diff"]
        store=RamAdmissions(d)
        panel=read(HERE/"quantities.json")
        for item in panel:
            run={}
            handle(item["prompt"],store,run,lambda *a,**k:None,lambda *a,**k:None)
            assert run.get("answer")==item["expected"]
        outcome=dict(restored=len(files(store.path)),verified=len(panel),receipts=receipts,
                     signature_sha256=digest(HERE/"nomination.json"),native_calls=0)
        saved=HERE/"replay.json"
        if saved.exists():assert read(saved)==outcome
        else:save_report(saved,outcome)
        print(outcome)


if __name__=="__main__":main()
