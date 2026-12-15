"""Reopen a snapshot and exercise the ordinary conversation path, including co-reference."""
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import socket
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2].parent/"scripts"))
from inkling import save_report
from moc_client import TEACHER_BLOCKED, ask_moc
from moc_conversation import InventoryConversation
from moc_ram import RamAdmissions

CAP="The job's peak resident footprint comes to 9 GB. My machine is fitted with 27 GB of RAM. Would an upgrade help?"
CAL="what day is today in los angeles? and what day will it be tomorrow ?"
RAM="if my RAM capacity drops to 8 GB what would happen ?"
MERCHANT="I have 5 apples and get 1 apples from {}. How many apples do I have now?"
NET="how does the internet works"
CASES=[
    ("zone_inherited",[CAL]),("zone_changed",[CAL.replace("tomorrow ?", "tomorrow in Tokyo ?")]),
    ("ambiguous_trailing",["What day is today and what day is tomorrow in Los Angeles?"]),
    ("capacity_change",[CAP,RAM]),("capacity_increase",[CAP,RAM.replace("drops to 8 GB","rises to 36 GB")]),
    ("capacity_missing_context",[RAM]),("capacity_wrong_resource",[CAP,RAM.replace("RAM", "disk")]),
    ("capacity_other_measure",[CAP,RAM.replace("drops to", "drops by")]),
    ("merchant",[MERCHANT.format("a grocery store")]),("merchant_typo",[MERCHANT.format("rocery store")]),
    ("merchant_opaque_name",[MERCHANT.format("rocery")]),("person",[MERCHANT.format("Alice")]),
    ("own_reserve",[MERCHANT.format("my own pantry")]),("unsettled_outcome",[MERCHANT.format("a grocery store if it opens")]),
    ("internet_mechanism",[NET]),("new_question_same_facet",["How does the internet work?"]),
    ("different_goal",["Why is the internet slow at my house?"])]
def main():
    if socket.if_nameindex()!=[(1,"lo")] or os.readlink("/proc/self/ns/net")==os.environ["PARENT_NET"]:
        raise ValueError("Use a disconnected network namespace")
    source, dest=map(Path,sys.argv[1:])
    socket_attempts=[]
    def network(event,args):
        if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
            socket_attempts.append(str(args[1]))
            raise RuntimeError("Unexpected network access")
    sys.addaudithook(network)
    os.environ.update(ANPM_TEACHER_ADAPTER="disconnected",ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off")
    TEACHER_BLOCKED.set(True)
    with TemporaryDirectory() as tmp:
        root=shutil.copytree(source, Path(tmp)/"pathways")
        os.environ["ANPM_CHECKPOINT_DIR"]=str(root)
        store=RamAdmissions(root)
        rows=[]
        for name,sequence in CASES:
            convo=InventoryConversation()
            turns=[]
            for prompt in sequence:
                t=perf_counter()
                out=ask_moc(prompt,grounded=True,instant=datetime.fromisoformat("2026-12-31T15:30:00+00:00"),admissions_path=store,conversation=convo,save=False)
                turns.append(dict(prompt=prompt,ms=(perf_counter()-t)*1000,route=out["route"],answer=out.get("answer"),reason=out.get("reason"),variant=out.get("variant"),bindings=out.get("bindings"),conversation=out.get("conversation")))
            rows.append(dict(case=name,turns=turns))
    save_report(dest,dict(source=str(source),rows=rows,socket_attempts=socket_attempts))
    assert not socket_attempts
if __name__=="__main__":
    main()
