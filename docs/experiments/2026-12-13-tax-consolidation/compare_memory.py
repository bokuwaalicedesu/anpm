"""Measure the same 42 pathway records under the same reader lifecycle, in one interpreter."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from moc_goods_apps import context, identifier
from moc_ram import RamAdmissions

before, after, output = map(Path, sys.argv[1:])
def measure(folder):
    store=RamAdmissions(folder)
    for key in sorted(p.stem for p in folder.glob("*.apm")):
        store.lookup_execution_id(key)
    counts=store.measure()
    hashes={p.name:sha256(p.read_bytes()).hexdigest() for p in folder.glob("*.apm")}
    return counts,hashes
left,hash_a=measure(before)
right,hash_b=measure(after)
changed=[k for k in sorted(hash_a.keys()|hash_b.keys()) if hash_a.get(k)!=hash_b.get(k)]
assert changed==[identifier("economics")+".apm"], changed
output.write_text(json.dumps(dict(before=left,after=right,changed=changed),indent=2)+"\n")
print({k:(left[k],right[k]) for k in ("resident_records","resident_bytes","checkpoint_bytes")})
