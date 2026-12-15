"""Compare the full personal pathway tree with the manifest taken before verification."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import gzip
import json

out = Path(__file__).resolve().parent
base = Path.home() / ".local/state/anpm/pathways"
source = out / "store-before.sha256"
compressed = source.with_suffix(".sha256.gz")
raw = source.read_bytes() if source.exists() else gzip.decompress(compressed.read_bytes())
before = dict((p, h) for h,p in (l.split("  ",1) for l in raw.decode().splitlines()))
after = {"./"+p.relative_to(base).as_posix(): sha256(p.read_bytes()).hexdigest()
         for p in base.rglob("*") if p.is_file()}
diff = [{"path":p,"before":before.get(p),"after":after.get(p)}
        for p in sorted(before.keys() | after.keys()) if before.get(p)!=after.get(p)]
summary = dict(store=str(base), before_files=len(before), after_files=len(after),
               top_level_checkpoints=len(list(base.glob("*.apm"))),
               registered_link_files=len(list((base/"context-links").glob("*.acl"))),
               before_manifest_sha256=sha256(raw).hexdigest(),differences=diff)
print(json.dumps(summary,indent=2))
(out/"store-integrity.json").write_text(json.dumps(summary,indent=2)+"\n")
if source.exists():
    compressed.write_bytes(gzip.compress(raw,mtime=0))
    assert gzip.decompress(compressed.read_bytes()) == raw
    source.unlink()
