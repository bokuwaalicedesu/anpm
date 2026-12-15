from pathlib import Path
import json
from moc_purchase_curriculum import paraphrases
from moc_ram import RamAdmissions
from inkling import save_report
d=Path(__file__).resolve().parent
rows=[json.loads(p.read_bytes()) for p in (d/"acquisition").glob("?"*64+".json")]
print([(r.get("qualified"),r.get("source_id")) for r in rows],flush=True)
out=paraphrases(RamAdmissions(Path.home()/".local/state/anpm/pathways"),rows)
save_report(d/"paraphrase-lessons.json",out)
print(len(out),"verified rewritten questions")
