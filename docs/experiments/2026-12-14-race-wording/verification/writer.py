"""Exercise native checkpointing against the first set of six independently captured proofs."""
from concurrent.futures import ThreadPoolExecutor
import ctypes as C
from hashlib import sha256
from pathlib import Path
import shutil
import socket
from tempfile import TemporaryDirectory

from moc_context_links import contract_id
from moc_event_report import library
from moc_native_report_admission import publish
from moc_ram import RamAdmissions, encode
from moc_router_cycle import _read

study = Path(__file__).resolve().parents[1]
cache = Path.home()/".cache/anpm/study"/study.name
candidate = RamAdmissions(cache/"candidate")
decisions = _read(study/"training/candidate-worker.json")["summary"]["items"]
assert socket.if_nameindex()==[(1,"lo")]
with TemporaryDirectory() as folder:
    dest = shutil.copytree(cache/"eval-before", Path(folder)/"trial")
    store = RamAdmissions(dest)
    for entry in decisions:
        assert entry["decision"]=="admitted"
        digest = entry["contract_id"]
        meta = candidate.lookup_id(digest)["provenance"]
        ref=Path(meta["source_path"])
        (dest/ref).mkdir(parents=True, exist_ok=True)
        shutil.copy2(candidate.path/ref/"proof.json", dest/ref/"proof.json")
        proof = _read(dest/ref/"proof.json")
        delta = proof["lesson"]["delta"]
        def persist(_):
            return publish(store, delta, meta)
        with ThreadPoolExecutor(2) as jobs:
            assert list(jobs.map(persist, [0,1]))==[digest,digest]
        assert (dest/(digest+".apm")).read_bytes()==(candidate.path/(digest+".apm")).read_bytes()
        edge=next(p for p in (dest/"context-links").glob("*.acl") if p.read_bytes()[36:68].hex()==digest)
        edge.unlink()  # Simulate interruption after this trial checkpoint, before its link is durable.
        assert persist(None)==digest and edge.is_file()
        try:
            publish(store,delta,dict(meta,proof="0"*64))
        except ValueError:
            pass
        else:
            raise AssertionError("A tampered proof was accepted")
        print(digest,"checkpoint/edge, retry and tamper checks passed")
