"""Record independent teacher confirmation for receipts with an earlier arithmetic-only restriction."""
import json,os,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from moc_choice_role_teaching import variable_role_proof
import moc_router_cycle as cycle
from inkling import save_report
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
store=Path.home()/".local/state/anpm/pathways"
covered=[]
for path in sorted((HERE/"choice-role-source-review-v4").glob("P*.json")):
 row=json.loads(path.read_bytes());row["store"]=str(store)
 for role in {name for name,_ in (row.get("role_form") or {}).get("requalified",[])}:
    if role in row.get("secondary_cardinal_references",{}):
        continue
    pairs={x["value"]:x for x in row["role_checks"] if x["role"]==role and x["expected"]==x["observed"]}
    roles=row["source_roles"]; receipts=[]
    data,why=variable_role_proof(row,role,roles["choices"],roles["slots"],row["role_checks"],list(pairs.values()),
                             row["scope_counterexamples"],receipts)
    covered.append({"source":path.name,"role":role,"result":why,"data":data,"proofs":receipts})
    print(path.name,why,len(receipts),flush=True)
save_report(HERE/"symbolic-qualification.json",covered)
