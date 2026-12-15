"""Record the prospective scope audit and withdraw numerical authority from the lexical arm."""
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_count_scope import record_authority,_latest
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from hashlib import sha256
s=RamAdmissions(Path.home()/".local/state/anpm/pathways")
g,p=_latest(s)
result={"teacher_request_id":"prospective-applicability-audit","proof":"One prospective boundary received a numerical answer from lexical scoring.",
        "generation_tested":g,"payload_sha256":sha256(p[1].encode()).hexdigest(),
        "action":"Numerical execution restricted to complete source evidence and certified composition. Lexical results may nominate only."}
result["authority_id"]=record_authority(s,result)
_save(HERE/"execution-authority.json",result)
print(result)
