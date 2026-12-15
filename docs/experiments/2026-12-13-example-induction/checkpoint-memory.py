"""Compare identically loaded RamAdmissions readers over the two recorded checkpoint inventories."""
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from moc_admission import ram_admission_store
from snapshot import HERE,PERSONAL,descriptor,dump

before = json.loads((HERE/"personal-before.json").read_bytes())["checkpoints"]
delta = json.loads((HERE/"personal-after.json").read_bytes())["changes"]
assert not delta["changed"] and not delta["removed"]
after = {**before, **delta["added"]}

def measure(records):
    with TemporaryDirectory() as directory:
        target = Path(directory)
        for name, expected in sorted(records.items()):
            copy = target / name
            shutil.copyfile(PERSONAL/name, copy)
            if descriptor(copy) != expected:
                raise RuntimeError(f"Checkpoint changed since the trial: {name}")
        cache = ram_admission_store(target)
        for name in sorted(records):
            if cache.lookup_execution_id(Path(name).stem) is None:
                raise RuntimeError(f"Reader did not open checkpoint: {name}")
        result = cache.measure()
        return {k:result[k] for k in ("resident_bytes","resident_records","checkpoint_bytes","checkpoint_records",
                                       "contract_id_payload_bytes","entry_budget_used_bytes","breakdown")}

first,second = measure(before),measure(after)
dump(HERE/"promotion"/"checkpoint-memory.json",dict(
    method="Same Python interpreter and RamAdmissions implementation; load each verified .apm once in sorted order into a fresh reader. This accounts for the reader's retained objects only. Excludes router alias catalogs, learned-claim objects outside the reader, teacher evidence on disk, developer tooling and process RSS.",
    before=first,after=second,retained_reader_delta_bytes=second["resident_bytes"]-first["resident_bytes"]))
print(first["resident_bytes"],second["resident_bytes"],second["resident_bytes"]-first["resident_bytes"])
