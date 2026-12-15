"""Inspect the opened four-item reserve after recording its initial score."""
from collections import Counter
import json
from pathlib import Path
from moc_count_predicate_store import _latest,_unpack
from moc_count_scope import _latest as scope_latest, _load, inspect_scope
from moc_count_finite_relations import lookup as finite
from moc_count_tiles import lookup as tile
from moc_ram import RamAdmissions
p=Path(__file__).resolve().parent;scores=json.loads((p/'finite-reserve.json').read_bytes())
store=RamAdmissions(Path(scores['snapshot']));rows=[]
predicate=_unpack(_latest(store)[1][1]);m=_load(scope_latest(store)[1][1])
for q,r in zip(json.loads((p/'panel.json').read_bytes())['rows'],scores['rows'],strict=True):
    t=q['prompt'];dims,diag=predicate.read(t);trace=inspect_scope(store,t)
    rows.append(dict(id=q['id'],status=r['status'],passes_root_guard=m.permits_new_reading(t),predicate=diag,
        finite_has_hyphen='-' in t,finite_certified=bool(finite(store,t)),tiles_certified=bool(tile(store,t)),
        scope_decision='count' if trace and trace[0] else 'clarification' if trace else 'none'))
(p/'first-diagnostic.json').write_text(json.dumps(rows,indent=2)+'\n')
for x in rows:print(x['id'],x['passes_root_guard'],x['predicate'].get('stop'),x['scope_decision'])
