"""Archive and de-duplicate native permits, contrasts and rejected teacher practice examples."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import gzip
import json
from moc_count_meaning_curriculum import VERSION as PAIR_VERSION
from moc_count_meaning_examples import VERSION
from moc_context_links import contract_id
from moc_connected_teacher import teacher_configuration
from inkling import save_report
here=Path(__file__).resolve().parent
base=Path.home()/'.local/state/anpm/pathways/count-scope-evidence'
ident=contract_id(teacher_configuration())
original=base/'meaning-examples'/ident
groups={'initial author format':[p for p in original.glob('*/*.json')]+[p for p in original.glob('*/*/*.json') if VERSION not in p.parts],
        'revised independent language':list((original/VERSION).rglob('*.json')),
        'complete-puzzle curriculum':list((base/PAIR_VERSION/ident).rglob('*.json'))}
seen={}
for name,paths in groups.items():
    for p in sorted(paths):
        packet=json.loads(p.read_bytes())
        if not isinstance(packet,dict) or not isinstance(packet.get('native'),dict):
            continue
        r=packet['native']
        ident=r['id']
        rec={k:r.get(k) for k in ('id','teacher_identity','teacher_adapter','created_at','finish_reason','answer','prompt_rows','decode_rows','elapsed_ms')}
        rec.update(group=name,system=packet['instruction'],prompt=packet['prompt'],schema=packet['schema'])
        if ident in seen and seen[ident]!=rec: raise ValueError('Conflicting receipts for one native request')
        seen[ident]=rec
counts={}
for k in groups:
    rows=[r for r in seen.values() if r['group']==k]
    counts[k]=dict(requests=len(rows),prompt_positions=sum(r['prompt_rows'] for r in rows),
        decode_positions=sum(r['decode_rows'] for r in rows),total_client_ms=sum(r['elapsed_ms'] for r in rows))
with gzip.GzipFile(here/'native-receipts.jsonl.gz','wb',mtime=0) as f:
    for r in sorted(seen.values(),key=lambda x:x['id']):
        f.write((json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n').encode())
save_report(here/'cost.json',dict(counts=counts,archive_sha256=sha256((here/'native-receipts.jsonl.gz').read_bytes()).hexdigest(),
       note='Counts include failed verification and the initial author format. Summed client times include queuing for the shared native service. They are not elapsed wall time.'))
print(counts)
