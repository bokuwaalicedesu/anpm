"""Make the native comparison for completed Phase 3 families in this study."""
from collections import Counter
from pathlib import Path
from statistics import median
import json
import re

here=Path(__file__).resolve().parent/'phase3'
def get(p): return json.loads(p.read_bytes())
def arm(row):
    return dict(route='ANPM only' if row['status']=='local' else 'Offline deferral',
                grade='Answered' if row['status']=='local' else 'Teacher needed', elapsed_ms=row['ms'],
                positions=0,answer=row['answer'] or 'Inkling was disconnected.',reason=row['reason'])
def main():
    pairs=[]; cases=[]; sources=[]; metrics=[]; windows=[]
    for folder in sorted(here.glob('*-*')):
        if not re.fullmatch(r'[0-9]+-[0-9]+',folder.name) or not (folder/'after.json').is_file():
            continue
        trained=get(folder/'batch/results.json')['rows']
        before,after=[get(folder/(name+'.json')) for name in ('before','after')]
        assert not before['socket_attempts'] and not after['socket_attempts']
        assert before['panel_sha256']==after['panel_sha256']
        window=folder.name
        for path in ['training.json','fresh.json','before.json','after.json','batch/results.json','ram.json']:
            sources.append(str((folder/path).relative_to(here)))
        for name in ['README.md','audit.json','audit.py','assessment.json','source125-audit.json']:
            if (folder/name).is_file():sources.append(str((folder/name).relative_to(here)))
        totals=Counter()
        for t,b,a in zip(trained,before['rows'],after['rows'],strict=True):
            assert a['case']['ordinal']==t['ordinal']==b['case']['ordinal']
            n=t['ordinal']; q=a['case']['prompt']
            pair=dict(id=str(n), name=f"{n} · {t['source']}",prompt=q,baseline=arm(b),candidate=arm(a))
            pairs.append(pair)
            cases.append(dict(name=pair['name'],group=window,expected=a['case']['criterion'],predicted=pair['candidate']['route'],
                         outcome=pair['candidate']['grade'],correct=None,
                         details=dict(prompt=q,original=t['prompt'],teacher_answer=t['answer'], teacher_route=t['route'],
                                      native_finish=t['finish'],foreground_ms=t['answer_ms'], review_ms=t.get('review_wait_ms'),
                                      admission=t['admission'],review=(t.get('review') or {}).get('decision'),reason=(t.get('review') or {}).get('reason',t.get('reason')))))
            totals['local_before']+=b['status']=='local'
            totals['local_after']+=a['status']=='local'
            totals['prompt_positions']+=t.get('prompt_rows') or 0
            totals['decode_positions']+=t.get('decode_rows') or 0
            totals['foreground_ms']+=t['answer_ms']
            totals['review_wait_ms']+=t.get('review_wait_ms') or 0
            totals['completed']+=1
        windows.append(dict(window=window,**totals))
        metrics.append(dict(label='Prompts '+window,value=f"{totals['local_before']}/{len(trained)} → {totals['local_after']}/{len(trained)}",
                            scope='Complete changed requests served locally before and after the eight native encounters'))
        for label, source_ms, scope in (
            ('Original request', [r['answer_ms'] for r in trained], 'Includes routing and teacher wall time on the original public prompts.'),
            ('Background review', [r['review_wait_ms'] for r in trained if 'review_wait_ms' in r], 'Wall time between returning the original answer and observing the completed review.'),
            ('Changed prompt after teaching', [r['ms'] for r in after['rows']], 'Offline time to return a local answer or establish that Inkling is needed.')):
            if source_ms:
                metrics.append(dict(label=window+' · '+label,value=f"{median(source_ms):,.2f} ms median",scope=scope))
    summary=dict(windows=windows,rows=len(pairs))
    (here/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    j=dict(schema='anpm.desktop-study.v1',iteration='count-meaning',
           title='Phase 3 after the counting repair',description='What did the next public prompts teach ANPM?',
           overview=dict(purpose='Test transfer from the next contiguous batches of eight public examples.',
                         architecture='Desktop conversation entry point with persistent memory and ordinary Inkling teaching.',
                         baseline='One frozen changed request per original, given to the old store before the batch with Inkling disabled.',
                         candidate='The same requests with the growing store after the batch and Inkling disabled.',
                         method='Separate foreground return, background review, and disconnected timings. Click a case for the original answer and withholding reason.',
                         result='. '.join(m['label']+' · '+m['value'] for m in metrics if m['label'].startswith('Prompts')),
                         limits='One timing per changed prompt and arm. Review wait includes native service availability.'),
           arm_names=['Before batch · offline','After batch · offline'],pairs=pairs,cases=cases,sources=sources,metrics=metrics,
           method=[dict(label='Original and changed prompts',value='Training used original public train-split items. Changed questions were frozen and run offline before any original in that batch.')])
    (here/'desktop-study.json').write_text(json.dumps(j,indent=2,ensure_ascii=False)+'\n')
    print(summary)
if __name__=='__main__':main()
