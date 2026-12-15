"""Re-audit frozen study 39 with the present working tree. Run in an isolated network namespace.

From repo root: PYTHONPATH="$PWD/scripts:$PWD/tests" unshare -Urn bash scripts/dev.sh run python docs/verification/2026-12-15-handoff/race/verify.py
Historical records and scores are inputs only. Transient run trees live under /tmp.
"""
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile

OUT = Path(__file__).resolve().parent
REPO = Path.cwd()
STUDY = REPO / "docs/experiments/2026-12-14-race-wording"
CACHED = Path.home() / ".cache/anpm/study" / STUDY.name
LIVE = Path.home() / ".local/state/anpm/pathways"
BUILD = Path.home() / ".cache/anpm" / hashlib.sha256(str(REPO).encode()).hexdigest()[:12] / "build-Release"
PANELS = "target controls basis-controls fresh name-swaps regression prior adverse swaps historical".split()

def load(path):
    return json.loads(path.read_bytes())

def save(name, data):
    (OUT / (name + ".json")).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")

def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()

def records(directory):
    return {p.name: sha(p) for p in sorted(directory.glob("*.apm"))}

def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    lib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lib)
    return lib

def frozen_records(arm):
    return {p:h for h,p in [line.split() for line in (STUDY / "evaluation" / arm / "checkpoints.sha256").read_text().splitlines()]}

def audit(tmp):
    grade = module("study39_grade", STUDY / "evaluation/grade.py")
    archive = grade.D
    for f in archive.glob("*.json"):
        (tmp / f.name).symlink_to(f)
    (tmp / "before").symlink_to(archive / "before")
    grade.D = tmp
    native = module("study39_native_audit", archive / "native_audit.py")
    native.D = tmp
    binary = tmp / "native-probe"
    subprocess.run(["g++-13", "-std=c++20", "-O2", "-Iinclude", str(archive / "native_probe.cpp"), "-L" + str(BUILD), "-Wl,-rpath," + str(BUILD), "-lanpm_race", "-o", binary], check=True)
    mem = module("study39_measure", STUDY / "memory/measure.py")
    timing = module("study39_time", STUDY / "verification/time_requests.py")
    timing.HERE = tmp
    matched = {}
    live_start = records(LIVE)
    original = frozen_records("no-lesson")
    published = frozen_records("after")
    live_old = records(CACHED / "eval-before")
    base_subset = all(live_start.get(p) == h for p,h in original.items())
    ids = load(STUDY / "verification/personal.json")["ids"]
    assert base_subset and live_start == published and original == live_old
    assert set(live_start) - set(original) == {i + ".apm" for i in ids}
    for name, value in ids.items():
        assert live_start[name + ".apm"] == value["checkpoint"]
    from moc_ram import RamAdmissions
    storecopy = tmp / "records"
    shutil.copytree(LIVE, storecopy)
    ram = RamAdmissions(storecopy)
    from moc_context_links import contract_id
    for name, value in ids.items():
        prov = ram.lookup_id(name)["provenance"]
        proof = load(storecopy / prov["source_path"] / "proof.json")
        assert contract_id(proof) == prov["proof"] == value["proof"]
    proofs_checked = len(ids)
    diag = {}
    for arm, source, previous in [("no-lesson",CACHED / "eval-before","no-lesson"),("after",storecopy,"after")]:
        d = tmp / arm
        d.mkdir()
        changes = {}
        for panel in PANELS:
            args = [sys.executable, str(REPO / "scripts/probe-phase3-batch.py"), str(archive / (panel + ".json")), str(source), str(d / (panel + ".json"))]
            result = subprocess.run(args, capture_output=True, text=True)
            if result.returncode:
                print(result.stderr + result.stdout,flush=True)
                raise RuntimeError(f"Offline probe failed for {arm}/{panel}")
            current = grade.rows(arm,panel)
            prior = load(archive / previous / (panel + ".json"))["rows"]
            assert len(prior) == len(current)
            changes[panel] = [a["case"]["id"] for a,b in zip(current,prior,strict=True) if grade.signature(a) != grade.signature(b)]
        grade.run(arm)
        native.main(arm,source,binary)
        evidence = load(d / "native-audit.json")
        m = mem.measure(source)
        diag[arm] = dict(network_namespace=evidence["network_namespace"],semantic_changes=changes,
                         memory=dict(count=m["record_count"],packed_B=m["packed"]["native_requested_bytes"],
                                     pathway_B=m["python"]["resident_bytes"]),
                         cxx_direct=evidence["standalone_stats"],cxx_agreement=len(evidence["cases"]),
                         backend=evidence["library_sha256"],blocked_python_attempts=evidence["blocked_python_attempts"],
                         socket_attempts=evidence["socket_attempts"],scores=load(d / "summary.json"),retention=load(d / "retention.json"))
        timing.measure(source,arm)
        matched[arm] = load(tmp / (arm + "-times.json"))
        with gzip.open(OUT / (arm + "-probes.json.gz"), "wt") as out:
            json.dump({panel:load(d / (panel + ".json")) for panel in PANELS},out,separators=(",",":"))
    p0 = "Who won the game? Nora was the runner-up and Ruben won."
    p1 = "Who took the win? Nora was the runner-up and Ruben won."
    candidates = {}
    for name, source in [("expanded",CACHED / "reviewed"),("published",storecopy)]:
        p = subprocess.run([BUILD / "anpm-race", source, p0, p1],text=True,capture_output=True,check=True)
        answers = [json.loads(x) for x in p.stdout.splitlines()]
        candidates[name] = {"answers":[a and a["answer"] for a in answers],"reader":json.loads(p.stderr)}
    assert candidates["expanded"]["answers"] == ["Ruben","Ruben"]
    assert candidates["published"]["answers"] == [None,"Ruben"]
    for a in candidates.values():
        a["prompts"] = [p0,p1]
    assert records(LIVE) == live_start
    save("scores",diag)
    save("timing",matched)
    save("checkpoint-and-alias",dict(git=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
        previous_checkpoints=len(original),published=len(published),old_hashes_unchanged=base_subset,
        live_exact_manifest=True,new_proofs_checked=proofs_checked,live_apm_after_identical=True,
        probes=candidates))
    print("Stored independently reproduced evidence.",flush=True)

if __name__ == "__main__":
    assert socket.if_nameindex() == [(1,"lo")]
    os.environ.update(ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="off",ANPM_TEACHER_ADAPTER="disconnected")
    with tempfile.TemporaryDirectory(prefix="anpm-handoff-race-") as work:
        audit(Path(work))
