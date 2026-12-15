"""Verify the learned clause calls through both packed indexes and each memory layout."""
from pathlib import Path
import json,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
from moc_packed_index import PackedIndex
from moc_ram import RamAdmissions
from moc_repeated_choices import handle
from moc_sleep import candidates,discover,load_roots,pack
from moc_sleep_direct import DirectImage
import argparse
p=argparse.ArgumentParser();p.add_argument("store",type=Path);args=p.parse_args()
rows=json.loads((HERE/"worker-panel.json").read_text())
worker=json.loads((HERE/"worker.json").read_text())
def check(reader):
    for row in rows:
        run={}
        status=handle(row["prompt"],reader,run,lambda *a:None,lambda *a,**kw:None)
        assert (status and run["answer"]==row["criterion"]) if row["criterion"]!="defer" else not status
    return len(rows)
store=RamAdmissions(args.store)
classes=check(PackedIndex(store))
roots=load_roots(args.store)
groups=discover(roots)
layouts=[]
for helpers,nested in candidates(groups):
    image=DirectImage(pack(roots,groups,helpers,nested)[0])
    try:
        n=check(image)
        layouts.append({"helpers":helpers,"nested":nested,"cases":n})
    finally: image.close()
save_report(HERE/"packed.json",{"store":str(args.store),"pathways":len(roots),"index_cases":classes,"layouts":layouts,
     "graph_family_bytes":worker["clause_program_bytes"],
     "checkpoint_with_evidence_bytes":(args.store/(worker["clause_contract_id"]+".apm")).stat().st_size})
