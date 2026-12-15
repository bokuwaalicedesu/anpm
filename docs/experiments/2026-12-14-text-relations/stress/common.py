"""Isolate serving, leave personal memory alone, and permit only intentional local controls."""
from hashlib import sha256
from pathlib import Path
import os
import json
import re
import sys
import socket

D=Path(__file__).resolve().parent
SHA='94372192595b0b9517603e6c7460176efd34a191d74287239c48a40c0459d702'
personal=Path.home()/'.local/state/anpm/pathways'
blocked='The connected teacher is disabled during local qualification.'

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def panel():
    assert digest(D/'panel.json')==SHA
    return json.loads((D/'panel.json').read_bytes())

def new_path(tag):
    assert re.fullmatch(r'[a-zA-Z0-9_-]{1,60}',tag)
    return D/tag

def inventory(folder):
    return {p.name:digest(p) for p in sorted(folder.glob('*.apm'))}

def code():
    modules=Path('scripts')
    return {p.name:digest(p) for p in sorted({modules/'moc_client.py',modules/'moc_conversation.py',
                   *modules.glob('moc*role_projection*.py'),*D.glob("*.py")})}

def guard(out, native=False):
    if os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
        from moc_training_supervisor import supervise
        flags=[]
        if not native:
            os.environ.update(PARENT_NET=os.readlink("/proc/self/ns/net"),
                ANPM_TEACHER_ADAPTER="disconnected", ANPM_ROUTER_TEACHING="off",
                ANPM_AUTO_SLEEP="off", ANPM_SLEEP_GENERATIONS="off")
            flags=["unshare","-Urn","--"]
        out.mkdir(exist_ok=False)
        raise SystemExit(supervise([*flags,sys.executable,*sys.argv],out/"ram-guard.json"))
    if native:
        from moc_connected_teacher import adapter_id
        assert adapter_id()=='native'
        return
    assert socket.if_nameindex()==[(1,'lo')] and os.readlink("/proc/self/ns/net")!=os.environ["PARENT_NET"]
    from moc_client import TEACHER_BLOCKED
    TEACHER_BLOCKED.set(True)
    attempts=[]
    def audit(event,args):
        if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
            attempts.append(str(args[1]))
            raise RuntimeError("Network disabled during evaluation")
    sys.addaudithook(audit)
    return attempts

def save(path,data):
    with path.open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)

def matches_projection(case,r):
    if not case["expected"] or not r or not isinstance(r,dict):
        return False
    expected=case["expected"]
    selectors=(r.get("answer"),list(r.get("span",[])),r.get("index"))
    return selectors==(expected["answer"],expected["span"],expected["index"])

def chat(prompt,opened):
    from moc_client import ask_moc
    from moc_conversation import InventoryConversation
    try:
        r=ask_moc(prompt,grounded=True,admissions_path=opened,conversation=InventoryConversation(),save=False)
    except RuntimeError as exc:
        if str(exc)!=blocked:raise
        return dict(defer=True,reason=blocked)
    assert not r.get('native')
    if r['route']=='error':
        assert r['answer'] is None
        assert any(t.get('name')=='native' and t.get('details',{}).get('error')==blocked for t in r['stages'])
        return dict(defer=True,reason=r.get('reason'),stages=r['stages'])
    assert r["prompt_rows"]==r["decode_rows"]==0 and r["route"]=="moc"
    projection=next((t.get('details') for t in r['stages'] if t['name']=='role_projection'),None)
    clarifies=any('clarification' in stage['name'] for stage in r["stages"]) and '?' in r['answer']
    return dict(defer=False,clarifies=clarifies,answer=r['answer'],projection=projection,stages=r['stages'])
