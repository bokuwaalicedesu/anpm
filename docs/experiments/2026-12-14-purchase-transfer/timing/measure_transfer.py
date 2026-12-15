"""Run the frozen panel over ordinary conversation in a disconnected WSL namespace."""
from hashlib import sha256
from pathlib import Path
from fractions import Fraction
from tempfile import TemporaryDirectory
import json,os,socket,sys,shutil

from moc_training_supervisor import supervise
from moc_purchase_roles import key,contract_id,_latest
from moc_ram import RamAdmissions
from moc_client import TEACHER_BLOCKED,ask_moc
from moc_conversation import InventoryConversation

D=Path(__file__).resolve().parent
source=D/"transfer-inputs.json"
fingerprint="9aa1e46189fc926f4b06474f7220f04a40a2877ba1ab2ae9096e82d94b793afa"
digest=lambda p:sha256(p.read_bytes()).hexdigest()
assert digest(source)==fingerprint
if os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
    os.environ.update(PARENT_NET=os.readlink("/proc/self/ns/net"),ANPM_TEACHER_ADAPTER="disconnected",
                      ANPM_ROUTER_TEACHING="off",ANPM_AUTO_SLEEP="off")
    raise SystemExit(supervise(["unshare","-Urn","--",sys.executable,__file__],D/"transfer-ram.json"))

assert socket.if_nameindex()==[(1,"lo")] and os.readlink("/proc/self/ns/net")!=os.environ["PARENT_NET"]
TEACHER_BLOCKED.set(True)
contacts=[]
def audit(event,args):
    if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
        contacts.append(str(args[1]))
        raise RuntimeError("Network disabled for this comparison")
sys.addaudithook(audit)

def span_matches(prompt,span):
    return prompt[span["start"]:span["end"]]==span["text"]

def matches(case,binding,answer):
    q=case["prompt"]
    expected=case["expected"]
    if not expected or not binding or binding["generation"]!=6:
        return False
    if answer.strip()!=f"${expected['cents']/100:.2f}":
        return False
    for port in ("known_quantity","unknown_quantity","known_unit_price","total"):
        span=binding["ports"][port]
        mult=100 if port in ("total","known_unit_price") else 1
        if not span_matches(q,span) or Fraction(span["value"])*mult!=expected[port]:
            return False
        if Fraction(span["text"].lstrip("$"))*mult!=expected[port]:
            return False
    for kind,product in (("known",expected["known"]),("unknown",expected["target"])):
        item=binding["items"][kind]
        for field in ("quantity","unit_price" if kind=="known" else "goal"):
            span=item[field]
            if not span_matches(q,span) or span["text"].lower() not in (product,product+"s"):
                return False
    return True

original=Path.home()/".local/state/anpm/pathways"
file=contract_id(key(6))+".apm"
checkpoint=json.loads((D.parent/"final-coaching/automatic-activation.json").read_bytes())["binary_sha256"]
assert digest(original/file)==checkpoint
result={"generation":6,"checkpoint_sha256":checkpoint,"panel_sha256":fingerprint,"rows":[]}
with TemporaryDirectory() as tmp:
    dest=Path(tmp)/"snapshot"
    shutil.copytree(original,dest)
    os.environ["ANPM_CHECKPOINT_DIR"]=str(dest)
    opened=RamAdmissions(dest)
    assert _latest(opened)[0]==6 and digest(dest/file)==checkpoint
    for case in json.loads(source.read_bytes()):
        try:
            r=ask_moc(case["prompt"],grounded=True,admissions_path=opened,conversation=InventoryConversation(),save=False)
        except RuntimeError as exc:
            if str(exc)!="The connected teacher is disabled during local qualification.":raise
            row=dict(case=case,defer=True,reason=str(exc),passed=case["expected"] is None)
        else:
            if r['route']=='error':
                blocked='The connected teacher is disabled during local qualification.'
                assert r['answer'] is None and not r.get('native')
                assert any(t.get('name')=='native' and t.get('details',{}).get('error')==blocked for t in r['stages'])
                row=dict(case=case,defer=True,reason=r.get('reason'),stages=r['stages'],passed=case['expected'] is None)
            else:
                assert r["prompt_rows"]==r["decode_rows"]==0 and r["route"]=="moc"
                b=next((t["details"] for t in r["stages"] if t["name"]=="purchase_roles"),None)
                row=dict(case=case,defer=False,answer=r["answer"],stages=r["stages"],
                         passed=matches(case,b,r["answer"]))
        print(case["id"],case["arm"],row.get("answer","deferred"),row["passed"])
        result["rows"].append(row)
    assert _latest(opened)[0]==6 and digest(dest/file)==checkpoint
assert not contacts and digest(original/file)==checkpoint
result.update(socket_contacts=contacts,teacher_positions=0)
with (D/"transfer-traces.json").open("x") as out:json.dump(result,out,indent=2)
