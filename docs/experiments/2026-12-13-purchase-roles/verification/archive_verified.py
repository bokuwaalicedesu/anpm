"""Keep the actual nominated source rows so the paper can reproduce the reader."""
from pathlib import Path
import json
import shutil
from hashlib import sha256
from inkling import save_report

D=Path(__file__).resolve().parents[1]
release=json.loads((D/'reader/release-production.json').read_bytes())
archive=Path(release['candidate'])/'purchase-role-evidence'/f"qualification-{release['generation']}.json"
rows=json.loads(archive.read_bytes())['rows']
dest=D/'reader'/'signed-sources.json'
shutil.copyfile(archive,dest)
assert sorted(x['source_id'] for x in rows)==sorted(release['source_ids'])
roles={}
for x in rows:
    family=x.get('source_kind') or 'observed purchase or teacher clarification'
    roles[family]=roles.get(family,0)+1
save_report(D/'reader'/'signed-manifest.json',dict(artifact=dest.name,sha256=sha256(dest.read_bytes()).hexdigest(),
            sources=roles,reader_sha256=release['hash'],seeds=release['seeds']))
