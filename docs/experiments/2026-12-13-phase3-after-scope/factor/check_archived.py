"""Regrade all prior worked receipts with every network call and personal write blocked."""
from pathlib import Path
from unittest.mock import patch
import json
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
import moc_linear_factor as factor
from moc_ram import RamAdmissions

class AuditStore:
    def __init__(self,path):
        self.path=path
        self.captured=None
    def lookup_execution(self,contract):
        return None
    def admit(self,contract,program,evidence,*,graph):
        self.captured=graph

def main():
    store=AuditStore(Path.home()/".local/state/anpm/pathways")
    item=json.loads((HERE/"attempt-v5.json").read_bytes())["review"]
    choices=iter([p["label"] for p in item["probes"][1:]])
    def saved_choice(query,offered):
        label=next(choices)
        assert label in offered
        return label
    with patch("moc_scalar_relation.worked_probe",side_effect=AssertionError("Unexpected new teacher call")):
        result=factor.teach(item,store,item["proposed_domain"],saved_choice)
    assert result["decision"]=="admitted" and all(r["reused_from_review"] for r in result["quantity_probes"])
    assert store.captured == RamAdmissions(store.path).lookup_execution(factor.CONTRACT)["graph"]
    save_report(HERE/"archive-check.json",{"teacher_calls":0,"personal_writes":0,"selected":result["factor_selection"],
        "source_ids":[r["id"] for r in result["quantity_probes"]],"matched_personal_graph":True})
if __name__=="__main__":
    main()
