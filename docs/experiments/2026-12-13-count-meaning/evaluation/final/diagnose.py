"""Attribute final deferrals to the released readers after freezing the full score."""
from collections import Counter
import json
from pathlib import Path
from moc_count_predicate_store import _latest,_unpack
from moc_count_relational_store import latest as relations_latest,_unpack as relations_unpack
from moc_count_scope import _latest as scope_latest,_load,inspect_scope
from moc_count_finite_relations import lookup as finite
from moc_count_tiles import lookup as tile
from moc_ram import RamAdmissions
p=Path(__file__).resolve().parent
scores=json.loads((p/'semantic-final.json').read_bytes());store=RamAdmissions(Path(scores['snapshot']))
pred=_unpack(_latest(store)[1][1]);sem=relations_unpack(relations_latest(store)[1][2]);scope=_load(scope_latest(store)[1][1]);rows=[]
for ex,r in zip(json.loads((p/'panel.json').read_bytes())['rows'],scores['rows'],strict=True):
 text=ex['prompt']
 _,why=pred.read(text);_,cert=sem.read(text)
 rows.append(dict(id=ex['id'],route=r['status'],source_guard=scope.permits_new_reading(text),predicate=why,semantic=cert,
              tiles=bool(tile(store,text)),finite=bool(finite(store,text)),scope=bool(inspect_scope(store,text))))
(p/'first-diagnostic.json').write_text(json.dumps(rows,indent=2)+'\n')
for subset in ['W','BND']:
 print(subset,Counter(e['semantic'].get('stop','') for e in rows if e['id'].startswith(subset)))
