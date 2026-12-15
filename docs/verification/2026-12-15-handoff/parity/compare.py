"""Compare archived controls and positive examples using both offline product entry points."""
from pathlib import Path
from tempfile import TemporaryDirectory
import collections
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
ARCHIVE = ROOT / 'docs/experiments'
def read(path):
    return json.loads(path.read_bytes())
def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')

def panel():
    out = []
    def add(domain, label, prompt, positive):
        out.append(dict(id=f'{domain}-{label}', domain=domain, prompt=prompt, positive=positive))
    for folder, domain, target in [('2026-12-14-text-relations/evaluation/first','roles','expected'),
                                    ('2026-12-14-purchase-transfer/evaluation/recombine','purchase','amount')]:
        for row in read(ARCHIVE/folder/'panel.json'):
            add(domain, row['id'], row['prompt'], row[target] is not None)
    for folder, domain in [('2026-12-13-learned-capacity','ram'),('2026-12-13-food-science','food')]:
        source = read(ARCHIVE/folder/'panel.json')
        for group in ('positive','controls'):
            for i,row in enumerate(source[group],1):
                prompt = (row[1] if domain=='food' else row[0]) if isinstance(row, list) else row
                add(domain, f'{group}-{i}', prompt, group=='positive')
    return out

def main():
    assert socket.if_nameindex() == [(1,'lo')]
    build = Path(sys.argv[1])
    store = Path(sys.argv[2]).resolve()
    cases = panel()
    with TemporaryDirectory() as temp:
        t = Path(temp)
        write(t/'panel.json', cases)
        env = dict(os.environ, ANPM_ROUTER_TEACHING='manual', ANPM_AUTO_SLEEP='off', ANPM_TEACHER_ADAPTER='disconnected')
        desktop_run=subprocess.run([sys.executable,str(ROOT/'scripts/probe-phase3-batch.py'),str(t/'panel.json'),str(store),str(t/'desktop.json')],env=env)
        assert (t/'desktop.json').is_file()
        assert not read(t/'desktop.json')['socket_attempts']
        native_store = shutil.copytree(store,t/'cpp')
        rows=[]
        for ref in read(t/'desktop.json')['rows']:
            case=ref['case']
            proc=subprocess.run([str(build/'anpm-serve'),'--store',str(native_store),'--offline','--grounded','--json','--prompt',case['prompt']],capture_output=True,text=True,env=env)
            n = json.loads(proc.stdout) if proc.stdout.strip() else {}
            native=dict(stages=n.get('stages',[]) if n.get('route')!='moc' else [],route=n.get('route'),answer=n.get('answer'),reason=n.get('reason'),exit=proc.returncode,
                        positions=[n.get('prompt_rows'),n.get('decode_rows')],error=proc.stderr.strip() or None)
            if native['route']=='moc' and native['answer']: ns='local'
            elif n.get('route')=='error' and any('disabled' in str(s).lower() or 'blocked' in str(s).lower() for s in n.get('stages',[])): ns='deferred'
            else: ns='other'
            native['status']=ns
            rows.append(dict(**case,desktop=dict({k:ref[k] for k in ('status','answer','reason','route','prompt_rows','decode_rows')}, stages=ref['stages'] if ref['status']=='error' else []),native=native,
                             same_status=ref['status']==ns,
                             same_local_text=(ref['answer']==native['answer'] if ref['status']==ns=='local' else None)))
        result={}
        for domain in dict.fromkeys(r['domain'] for r in rows):
            subset=[r for r in rows if r['domain']==domain]
            result[domain]=dict(n=len(subset),desktop_local=sum(r['desktop']['status']=='local' for r in subset),
                 native_local=sum(r['native']['status']=='local' for r in subset),same_status=sum(r['same_status'] for r in subset),
                 identical_local_answers=sum(r['same_local_text'] is True for r in subset),
                 native_statuses=dict(collections.Counter(r['native']['status'] for r in subset)),
                 controls_answered=[r['id'] for r in subset if not r['positive'] and r['native']['status']=='local'])
        write(HERE/'cases.json',rows)
        write(HERE/'summary.json',dict(rows=len(rows),panel_sha256=hashlib.sha256((t/'panel.json').read_bytes()).hexdigest(),desktop_exit=desktop_run.returncode,desktop_socket_attempts=read(t/'desktop.json')['socket_attempts'],domains=result))
        print(result)
if __name__=='__main__':
    main()
