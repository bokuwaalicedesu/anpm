"""Verify natural-language lookup, independently selectable parts and byte-exact archival recovery."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_admission import ram_admission_store
from moc_client import ask_moc, history_file
from moc_execution_routes import trace_label
from moc_explanation_lesson import bind
from moc_explanation_memory import catalog, explain, measure, read_teacher_answer

requests = json.loads((HERE / 'personal-before.json').read_text())['original_question_run_ids']
rows = runpy.run_path(str(ROOT / 'scripts/backfill-explanation.py'))['load_observations'](history_file(),requests)
prompt,teacher = rows[requests[0]]
original = teacher['answer'].encode()
digest = sha256(original).hexdigest()
assert all(p == prompt and row['answer'].encode() == original for p,row in rows.values())
store = ram_admission_store()
record = next(r for r in catalog(store) if r['routing']['prompt'] == prompt)
def run(q):
    assert bind(q, [record]), q
    with patch('moc_client.native_control',side_effect=AssertionError('Expected a real local hit')) as teacher_call:
        result=ask_moc(q,grounded=True,admissions_path=store,save=False)
    assert result['route']=='moc' and not teacher_call.called and result['prompt_rows']==result['decode_rows']==0
    return {**{k:result[k] for k in ('prompt','id','answer','elapsed_ms','prompt_rows','decode_rows','explanation')},
            'route':trace_label(result)}
whole=run(prompt)
samples=[run(q) for q in ('Why is the sky blue at noon?', 'Why do sunsets look red?',
                          'Briefly compare the blue sky at midday and red sunsets.',
                          'Can dust and haze make a sunset redder?')]
groups=record['routing']['groups']
assert [g['paragraph'] for g in groups]==[1,2,3,3]
assert len(whole['answer'].split('\n\n'))==3
selection=[]
for paragraph in (1,2,3):
    ids=[n for g in groups if g['paragraph']==paragraph for n in g['nodes']]
    result=explain(store,ids,topic=record['topic'],groups=[ids])
    assert result['groups'][0]['text']==whole['answer'].split('\n\n')[paragraph-1]
    selection.append({'paragraph':paragraph,'nodes':ids,'answer':result['answer']})
archive = read_teacher_answer(store,digest)
archive=archive.encode() if isinstance(archive,str) else archive
assert archive==original
(HERE/'verbatim-original.txt').write_bytes(archive)
output=dict(store=str(store.path), topic=record['topic'], source_sha256=digest,
    original_bytes=len(original),archived_identical=True,composed_matches_original=whole['answer'].encode()==archive,
    source_requests=[dict(desktop_id=id_,native_id=row['id'],sha256=sha256(row['answer'].encode()).hexdigest())
                     for id_,(_,row) in rows.items()], runtime_sizes=measure(store),whole=whole, parts=selection,
    natural_queries=samples, structural_groups=groups)
(HERE/'personal-replay.json').write_text(json.dumps(output,indent=2,ensure_ascii=False)+'\n')
print(whole['route'],whole['elapsed_ms'],len(archive),len(selection),len(groups),output['runtime_sizes'])
