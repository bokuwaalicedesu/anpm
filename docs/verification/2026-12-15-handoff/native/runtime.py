"""Cross-check C ABI timing and the source of the desktop's memory counter, offline on a copy."""
import ctypes as C
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from statistics import median

ROOT=Path.cwd()
OUT=Path(__file__).resolve().parent
assert socket.if_nameindex()==[(1,'lo')]
with TemporaryDirectory() as tmp:
    store=shutil.copytree(Path.home()/'.local/state/anpm/pathways',Path(tmp)/'store')
    os.environ.update(XDG_STATE_HOME=str(Path(tmp)/'state'),ANPM_CHECKPOINT_DIR=str(store),ANPM_AUTO_SLEEP='off',ANPM_ROUTER_TEACHING='off',ANPM_SLEEP_GENERATIONS='off')
    from moc_native_engine import lib, NULL_TEACHER_CB, NULL_EVENT_CB, take_json, last_error
    from moc_ram import RamAdmissions
    from moc_conversation import InventoryConversation
    from moc_client import ask_moc, TEACHER_BLOCKED
    TEACHER_BLOCKED.set(True)
    owner=RamAdmissions(store)
    memory=owner.measure()
    cpp=lib()
    def ask(prompt,conversation):
        out=C.c_void_p()
        opt=dict(instant='2026-12-31T15:30:00+00:00', default_zone='Asia/Tokyo',grounded=True,save=False,offline=True,read_only=True)
        if conversation is not None: opt['conversation']=conversation
        parameters=os.fsencode(store),prompt.encode(),json.dumps(opt).encode(),NULL_TEACHER_CB,None,NULL_EVENT_CB,None,C.byref(out)
        begin=perf_counter_ns()
        code=cpp.anpm_engine_ask(*parameters)
        wall=(perf_counter_ns()-begin)/1e6
        if code!=1: raise RuntimeError(last_error())
        val=take_json(out)
        return dict(answer=val.get('answer'),route=val.get('route'),elapsed_ms=val['elapsed_ms'],wall_ms=wall,teacher_positions=[val.get('prompt_rows'),val.get('decode_rows')]),val.get('conversation_state')
    timing={}
    for label,state in [('native_conversation',{}),('native_single_request',None)]:
        samples=[ask('Nora was the runner-up and Ruben won. Who took the win?',state)[0] for _ in range(9)]
        assert all(r['answer']=='Ruben' for r in samples)
        timing[label]={'first_excluded_from_medians':True,'samples':samples,'median_reported_ms':median(r['elapsed_ms'] for r in samples[1:]),'median_wall_ms':median(r['wall_ms'] for r in samples[1:])}
    desktop=InventoryConversation()
    native_state={}
    turns=[]
    for prompt in ['I have 8 apples.','I give 3 to a friend.','How many apples do I have left?']:
        a,native_state=ask(prompt,native_state)
        try:
            raw=ask_moc(prompt,instant='2026-12-31T15:30:00+00:00',grounded=True,save=False,admissions_path=owner,conversation=desktop)
            b={k:raw.get(k) for k in ('answer','route','elapsed_ms','prompt_rows','decode_rows')}
        except ValueError as exc:
            b={'error':str(exc)}
        turns.append({'prompt':prompt,'cpp':a,'desktop':b})
    build=Path.home()/'.cache/anpm'/hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]/'build-Release'
    targets={}
    for obj in sorted(list(build.glob('libanpm_*.so'))+[build/t for t in ('anpm-serve','anpm-train','anpm-race','anpm-consolidate','anpm-portable-server')]):
        result=subprocess.run(['ldd',str(obj)],capture_output=True,text=True,check=True)
        targets[obj.name]={'sha256':hashlib.sha256(obj.read_bytes()).hexdigest(),'links_python':('libpython' in result.stdout.lower()),'unresolved':('not found' in result.stdout)}
    out={'memory':memory,'timing':timing,'turns':turns,'targets':targets}
    (OUT/'runtime.json').write_text(json.dumps(out,indent=2)+'\n')
    print('assets',len(targets),'memory',memory['resident_bytes'],memory['resident_records'])
    for k,v in timing.items(): print(k,v['median_reported_ms'],v['median_wall_ms'])
    for turn in turns: print(turn)
