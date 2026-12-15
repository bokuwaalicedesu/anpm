"""Run native maintenance diagnostics on a throwaway copy. Record; never change the source."""
import hashlib
import json
import os
import socket
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

out = Path(__file__).resolve().parent
source = Path.home()/".local/state/anpm/pathways"
build = Path.home()/".cache/anpm"/hashlib.sha256(os.fsencode(Path.cwd())).hexdigest()[:12]/"build-Release"

def hashes(store):
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(store.glob("*.apm"))}

def digest(items):
    return hashlib.sha256(json.dumps(items,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def run(label, argv, expected):
    cmd=list(map(str,argv))
    result = subprocess.run(cmd, text=True, capture_output=True, timeout=120)
    (out/(label+".json")).write_text(result.stdout)
    if result.stderr:
        (out/(label+".stderr")).write_text(result.stderr)
    if result.returncode != expected:
        raise RuntimeError((cmd, result.returncode, result.stderr, result.stdout[:250]))
    return json.loads(result.stdout)

assert socket.if_nameindex() == [(1, "lo")]
with TemporaryDirectory() as td:
    target = shutil.copytree(source, Path(td)/"pathways")
    os.environ.update(ANPM_CHECKPOINT_DIR=str(target), XDG_STATE_HOME=td, ANPM_ROUTER_TEACHING="off", ANPM_AUTO_SLEEP="off")
    before = hashes(source)
    assert before == hashes(target)
    train = [build/"anpm-train", "--store", target]
    audit = run("evidence-audit", [*train, "--evidence-audit"], 0)
    state = run("router-status", [*train,"--status"],0)
    agenda = run("teaching-agenda", [*train,"--agenda"],0)
    scan = run("sleep-scan", [build/"anpm-consolidate","--store",target],0)
    assert hashes(target) == before
    sample = sorted(target.glob("*.apm"))[0]
    content = bytearray(sample.read_bytes())
    content[-1] ^= 1
    sample.write_bytes(content)
    tampered = run("altered-checkpoint", [*train,"--evidence-audit"], 1)
    assert audit["valid"] and not tampered["valid"] and before == hashes(source)
    (out/"maintenance.json").write_text(json.dumps(dict(sha256_apm_manifest=digest(before), records=len(before), unchanged_after_audit_agenda_status_scan=True,source_unchanged=True,corrupt_copy_detected=True,forged_on_temp=sample.name),indent=2)+"\n")
