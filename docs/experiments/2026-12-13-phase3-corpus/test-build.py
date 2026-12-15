"""Integration check on synthetic fixtures; no external downloads or model calls."""
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import pyarrow as pa
import pyarrow.parquet as pq

scripts = Path(__file__).resolve().parents[3]/"scripts"
with TemporaryDirectory() as directory:
    root = Path(directory)
    chat=[{"role":"system","content":"A task"},{"role":"user","content":"How many?"},{"role":"assistant","content":"PRIVATE DONOR OUTPUT"}]
    files=[]
    for ds,col,rows in (("smoltalk","messages",[chat,chat]),("fineweb-edu","text",["An educational passage about fractions. "*20])):
        raw=root/"raw"/ds/"shard.parquet"
        raw.parent.mkdir(parents=True)
        pq.write_table(pa.table({col:rows}),raw)
        files.append(dict(dataset=ds,path=raw.name,bytes=raw.stat().st_size,
                          sha256=hashlib.sha256(raw.read_bytes()).hexdigest(),component=ds))
    manifest = root/"raw.json"
    manifest.write_text(json.dumps(dict(files=files)))
    build = [sys.executable,str(scripts/"prepare-phase3-corpus.py"),"--root",str(root),"--manifest",str(manifest)]
    subprocess.run(build,check=True)
    original=(root/"prepared/manifest.json").read_bytes()
    subprocess.run(build,check=True)
    assert original==(root/"prepared/manifest.json").read_bytes()
    report=json.loads(original)
    assert report["source_rows"]==3 and sum(report["splits"].values())==2
    assert report["sources"][0]["excluded"]["duplicate_normalized_input"]==1
    subprocess.run([sys.executable,str(scripts/"audit-phase3-corpus.py"),"--root",str(root),"--output",str(root/"audit.json")],check=True)
    checked=json.loads((root/"audit.json").read_bytes())
    assert checked["duplicate_ids"]==0 and checked["prompts_reconstructed_from_original_source_rows"]==2
    for shard in (root/"prepared").glob("*/*.jsonl.gz"):
        assert "PRIVATE DONOR OUTPUT" not in gzip.open(shard,"rt").read()
    nonempty=next(p for p in (root/"prepared").glob("*/*.jsonl.gz") if gzip.open(p,"rb").read())
    with nonempty.open("ab") as out: out.write(b"changed")
    result=subprocess.run(build,capture_output=True,text=True)
    assert result.returncode!=0 and "completed shard changed" in result.stderr
print("Passed build, restart, disjointness/source replay, donor omission and altered-output rejection")
