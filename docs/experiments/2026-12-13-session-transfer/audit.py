"""Reconcile every recorded tutor call with the real native observer's completed operations."""
from pathlib import Path
from collections import Counter
from hashlib import sha256
import json
import sys
from path_native_client import journal_path
root=Path(sys.argv[1]); requests={}
for file in sorted(root.glob('session_*.json')):
    for row in json.loads(file.read_text())['rows']:
        for call in row['native_calls']:
            rid=call['id']; assert rid and rid not in requests
            requests[rid]=(row['id'],call)
bypass=root/'bypass.json'
if bypass.exists():
    for row in json.loads(bypass.read_text()):
        for call in row['native_calls']:
            rid=call['id']; assert rid and rid not in requests
            requests[rid]=(f"bypass {row['id']} pass {row['pass_number']}",call)
found={}; counts=Counter()
with journal_path().open('rb') as stream:
    for line in stream:
        if b'"kind":"finish"' not in line: continue
        event=json.loads(line)
        rid=event.get('request_id')
        if rid not in requests: continue
        assert rid not in found, 'duplicate native finish'
        case,call=requests[rid]; meta=event['anpm']
        status=dict(case=case,native_id=rid,finish=event['reason'],prompt=meta['prompt_rows'],decode=meta['decode_rows'],
                    namespace=meta['namespace'],answer_sha256=sha256((call.get('answer') or '').encode()).hexdigest())
        assert [status['prompt'],status['decode'],status['finish'],meta['route']]==[call['prompt_rows'],call['decode_rows'],call['finish'],call['route']]
        found[rid]=status
        counts[status['namespace']]+=1
assert set(found)==set(requests), set(requests)-set(found)
out=dict(total=len(found),by_namespace=dict(counts),calls=list(found.values()))
(root/'audit.json').write_text(json.dumps(out,indent=2)+'\n')
print(out['total'],out['by_namespace'])
