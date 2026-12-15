"""Exercise metadata-integrity and evidence-audit scope with changes to a disposable copy."""
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile

p=Path(__file__).resolve().parent
b=Path.home()/".cache/anpm"/hashlib.sha256(os.fsencode(Path.cwd())).hexdigest()[:12]/"build-Release"
source=Path.home()/".local/state/anpm/pathways"
lib=c.CDLL(str(b/"libanpm_store.so"))
lib.anpm_link_inventory.argtypes=[c.c_char_p,c.POINTER(c.c_void_p)]
lib.anpm_store_free.argtypes=[c.c_void_p]
def inventory(folder):
    ptr=c.c_void_p()
    assert lib.anpm_link_inventory(os.fsencode(folder), c.byref(ptr))==1
    try:
        result=json.loads(c.string_at(ptr))
    finally:
        lib.anpm_store_free(ptr)
    return {"visible_links":len(result["links"]), "errors":result["errors"]}
def check(folder):
    r=subprocess.run([b/"anpm-train","--store",folder,"--evidence-audit"],capture_output=True,text=True,timeout=30)
    j=json.loads(r.stdout)
    return dict(rc=r.returncode,valid=j["valid"],issues=j["issues"],reported_links=j["summary"]["links_total"])
assert socket.if_nameindex()==[(1,"lo")]
with tempfile.TemporaryDirectory() as tmp:
    folder=shutil.copytree(source,Path(tmp)/"pathways")
    report={}
    for target,files in (("edge",folder.glob("context-links/*.acl")),("race_teaching_proof",folder.glob("event-report-lesson.v1/*/*/proof.json"))):
        f=sorted(files)[0]
        original=f.read_bytes()
        before=inventory(folder) if target=="edge" else None
        if target=="edge":
            bb=bytearray(original); bb[-1]^=1; f.write_bytes(bb)
        else:
            j=json.loads(original)
            j["source"]="Verification-only substitution."
            f.write_text(json.dumps(j))
        report[target]=dict(file=str(f.relative_to(folder)),audit_when_changed=check(folder))
        if before:
            report[target].update(inventory_before=before,inventory_after=inventory(folder))
        f.write_bytes(original)
    q=subprocess.run([b/"anpm-train","--store",folder,"--once"],capture_output=True,text=True,timeout=30)
    report["once_empty_queue"]=dict(rc=q.returncode,result=json.loads(q.stdout))
    (p/"scope-checks.json").write_text(json.dumps(report,indent=2)+"\n")
