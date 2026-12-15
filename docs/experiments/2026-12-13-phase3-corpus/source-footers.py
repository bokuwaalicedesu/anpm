"""Summarize Parquet footers without decoding a single prompt, document or supplied assistant message."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import pyarrow
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
RAW = Path.home() / ".local/share/anpm/corpora/phase3-v1/raw"
manifest = (HERE/"sources.json").read_bytes()
digest = sha256(manifest).hexdigest()
assert digest == (HERE/"sources.sha256").read_text().split()[0]
files = []
rows = Counter()
for source in json.loads(manifest)["files"]:
    path = RAW/source["dataset"]/source["path"]
    if path.stat().st_size != source["bytes"]:
        raise ValueError(f"Incomplete input: {path}")
    parquet = pq.ParquetFile(path)
    meta = parquet.metadata
    files.append(dict(component=source["component"], path=source["path"], rows=meta.num_rows,
                      row_groups=meta.num_row_groups, top_level_fields=parquet.schema_arrow.names))
    rows[source["component"]] += meta.num_rows
report = dict(source_manifest_sha256=digest,pyarrow=pyarrow.__version__,method="Read Parquet metadata only; no data-page scan or content export.",
              source_rows_by_component=dict(rows),source_rows=sum(rows.values()),files=files)
save = HERE/"source-footers.json"
data = json.dumps(report, indent=2)+"\n"
if save.exists() and save.read_text()!=data:
    raise ValueError("Existing footer summary differs")
save.write_text(data)
print(dict(rows), "total", sum(rows.values()))
