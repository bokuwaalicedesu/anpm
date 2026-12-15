"""Archive normal-worker and teacher-generated follow-up receipts for the coaching cases."""
from pathlib import Path
from collections import Counter
import json,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
read=lambda p:json.loads(p.read_bytes())
store=Path.home()/".local/state/anpm/pathways"
journal=store/"router-teaching-v1"
totals={}
primary=[]
parent_ids={}
native_positions=0
for path in sorted(HERE.glob("P*-foreground.json")):
    case=path.name[:2]
    data=read(path);r=data["run"]
    row={"case":case,"primary_id":r["native"]["id"],"primary_wall_ms":data["wall_ms"],
         "positions":r["prompt_rows"]+r["decode_rows"],"primary_job":r["router_feedback"]["id"],"versions":[]}
    native_positions+=row["positions"]
    save_report(HERE/"initial-reviews"/(case+".json"),read(journal/"done"/(row["primary_job"]+".json")))
    for version in sorted(HERE.glob("choice-role-source-review-v*")):
        evidence=version/(case+".json")
        if not evidence.is_file():continue
        packet=read(evidence)
        parent_ids[packet["id"]]=case
        row["versions"].append({"version":version.name,"id":packet["id"],"decision":packet["decision"],
                                "new_form":(packet.get("role_form") or {}).get("decision"),"reason":packet["reason"],
                                "end_to_end_review_s":packet["updated_at"]-packet["created_at"],
                                "fixed_roles":packet.get("fixed_roles"),"other_cardinals":packet.get("secondary_cardinal_references")})
    primary.append(row)
children=[]
for p in sorted((journal/"done").glob("*.json")):
    r=read(p)
    if r.get("kind")!="request" or r.get("role_parent") not in parent_ids:continue
    save_report(HERE/"authored-reviews"/p.name,r)
    children.append({"id":r["id"],"original":parent_ids[r["role_parent"]],"author":r["role_author"],
                     "source":r["teacher_id"],"review_of":r.get("review_of"),"decision":r["decision"],
                     "reason":r["reason"],"form":(r.get("role_form") or {}).get("contract_id"),"prompt":r["prompt"]})
def source_ids(records):
    labels={};proofs={}
    def collect(row):
        for q in row.get("probes",[]):
            if q.get("request_id"): labels[q["request_id"]]=sum(q[k] for k in ("prompt_positions","decode_positions"))
        for q in row.get("quantity_probes",[])+((row.get("authored_alternative") or {}).get("observations") or []):
            proofs[q["id"]]=sum(q[k] for k in ("prompt_rows","decode_rows"))
    for p in records:collect(read(p))
    # At this point proof folders contain any partial trials that never became an application.
    return {**labels,**proofs}
records=list(HERE.glob("choice-role-source-review-v*/P*.json"))+list((HERE/"authored-reviews").glob("*.json"))
observed=source_ids(records)
sym=HERE/"symbolic-qualification.json"
if sym.exists():
    for row in read(sym):
        for z in row["proofs"]:
            observed[z["id"]]=sum(z[k] for k in ("prompt_rows","decode_rows"))
save_report(HERE/"teaching-summary.json",{"originals":primary,"native_foreground_positions":native_positions,
    "these_archived_reviews_unique_background_calls":len(observed),"these_archived_reviews_background_positions":sum(observed.values()),
    "cost_scope":"Foreground + deduplicated role training, re-reviews and authored-variant reviews. Excludes five-W inquiries, clause study and isolated installation.",
    "authored":children,"authored_distinct_sources":len(set(x["source"] for x in children)),
    "authored_distinct_admitted_forms":len(set(x["form"] for x in children if x["form"]))})
print("primary",len(primary),"authored unique",len(set(x["source"] for x in children)),"admitted forms",len(set(x["form"] for x in children if x["form"])),
      "foreground positions",native_positions,"background",len(observed),sum(observed.values()))
