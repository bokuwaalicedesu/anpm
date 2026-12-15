from pathlib import Path
import sys,json
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[3]/'scripts'))
from fractions import Fraction
from lift import alternatives,quantities,equations,evaluate,encode,run
r=json.loads((d.parent/'113-120/batch/row-117.json').read_bytes());q=r['prompt']
vals=[p['value'] for p in quantities(q)]
cand=alternatives(r['answer'],q,'x')
rows=[dict(tree=t,program=encode(t).hex(),observed=str(run(encode(t),vals)),
           unequal_English_21=str(evaluate(t,[21,35,'7.50',525]))) for t in cand]
report=dict(source_id=r['source_id'],teacher_receipt=r['native_request'],answer=r['answer'],measured_ms=r['answer_ms'],
            original_route=r['route'],background_issue=(r.get('review') or {}).get('teaching_issue'),
            equation_candidates=list(equations(r['answer'],'x')),mapping_ambiguity=rows)
(d/'source-audit.json').write_text(json.dumps(report,indent=2)+'\n');print(rows)
