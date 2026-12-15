"""Publish the desktop and public-stream reproductions using the measured request times."""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def arm(result):
    local=result['route']=='moc'
    return dict(route="ANPM only" if local else "Offline deferral",grade=("Local answer" if local else "Deferred"),
                elapsed_ms=result['ms'],positions=0,answer=result.get('answer') or 'Inkling was disconnected.',
                reason=result.get('reason'))


def write(name,title,purpose,baseline,candidate,method,pairs,cases,sources,metrics):
    obj=dict(schema='anpm.desktop-study.v1',iteration='count-scope', title=title,description=purpose,
             overview=dict(purpose=purpose, architecture='Ordinary WSL conversation harness with persistent ANPM.',
                           baseline=baseline,candidate=candidate,method=method,result=metrics[0]['value'],
                           limits='Single-request wall times include process warm-up and, for native training, possible contention.'),
             arm_names=['Before · offline','After · offline'],pairs=pairs,cases=cases,sources=sources,metrics=metrics,
             method=[dict(label='How each pair was measured',value=method)])
    (ROOT/name/'desktop-study.json').write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n')


def desktop():
    folder=ROOT/'desktop-audit'
    old,new=(read(folder/(f+'.json')) for f in ['before','after'])
    assert not old['socket_attempts'] and not new['socket_attempts']
    labels={'zone_inherited':'Los Angeles inherited by tomorrow', 'zone_changed':'Second city overrides first',
            'ambiguous_trailing':'Only the last clause names a city','capacity_change':'RAM falls to 8 GB',
            'capacity_increase':'RAM rises to 36 GB','capacity_missing_context':'No previous workload',
            'capacity_wrong_resource':'Follow-up changes resource','capacity_other_measure':'Change by an amount',
            'merchant':'Source is a grocery store','merchant_typo':'Misspelling with store head present',
            'merchant_opaque_name':'Single unrecognized source word','person':'Source is a person',
            'own_reserve':'Source may already belong to speaker','unsettled_outcome':'Transfer is conditional',
            'internet_mechanism':'How the internet works','new_question_same_facet':'Mechanism wording changed',
            'different_goal':'A personal internet problem'}
    cases=[];pairs=[];gains=[]
    for a,b in zip(old['rows'],new['rows'],strict=True):
        assert a['case']==b['case']
        key=a['case'];before=a['turns'][-1];after=b['turns'][-1]
        name=labels[key]
        if before['route']!='moc' and after['route']=='moc':gains.append(key)
        details=dict(prompt=after['prompt'],turns=[r['prompt'] for r in b['turns']],result=after['answer'],
                     bindings=after['bindings'],previous_reason=before['reason'],current_reason=after['reason'])
        cases.append(dict(name=name,group='Desktop requests and controls',expected='See request and source evidence',
                          predicted=arm(after)['route'],outcome=arm(after)['grade'],correct=None,details=details))
        pairs.append(dict(id=key,name=name,prompt=after['prompt'],baseline=arm(before),candidate=arm(after)))
    write('desktop-audit','Recent conversation failures · before and after','Which failures in the saved user conversations can ANPM now resolve?', 'Disconnected initial checkpoint.','Updated routes and qualified concepts.', 'Each case opens a separate session. The RAM control first establishes the workload. Both arms use the same fixed UTC instant.',pairs,cases,['before.json','after.json','merchant-native.json','mechanism-native.json'],[dict(label='Newly served cases',value=str(len(gains)),scope='Across the seventeen reproductions and boundary conditions')])
    print('desktop',gains)


def phase3():
    d=ROOT/'phase3'
    cases = []
    pairs = []
    sources = ['audit.md', 'retry-104.json']
    served = 0
    for label, folder in [('97–104', d), ('105–112', d/'105-112')]:
        if not (folder/'offline-after-batch.json').is_file():
            continue
        before = read(folder/'offline-before.json')
        after = read(folder/'offline-after-batch.json')
        rows = read(folder/'batch/results.json')['rows']
        assert before['panel_sha256'] == after['panel_sha256']
        assert not before['socket_attempts'] and not after['socket_attempts']
        for file in ('batch/results.json', 'offline-before.json', 'offline-after-batch.json'):
            sources.append(str((folder/file).relative_to(d)))
        for t, a, b in zip(rows, before['rows'], after['rows'], strict=True):
            assert t['ordinal'] == a['case']['ordinal'] == b['case']['ordinal']
            name = f"{t['ordinal']} · {t['source']}"
            prompt = b['case']['prompt']
            review = t['review']
            cases.append(dict(name=name, group='Phase 3 · '+label, expected=b['case']['criterion'],
                              predicted=arm(b)['route'], outcome=arm(b)['grade'], correct=None,
                              details=dict(prompt=prompt, original=t['prompt'], teacher=t['answer'],
                                           finish=t['finish'], foreground_seconds=t['answer_ms']/1000,
                                           review_decision=review['decision'], review_reason=review['reason'])))
            pairs.append(dict(id=str(t['ordinal']), name=name, prompt=prompt, baseline=arm(a), candidate=arm(b)))
            served += int(b['status']=='local')
    last = pairs[-1]['id']
    write('phase3', 'Phase 3 · public prompts 97–'+last,
          'What activities from the public training stream transferred to a differently worded request?',
          'Fresh variants before each batch with Inkling disconnected.',
          'The same variants after the eight original teacher encounters.',
          'Each batch ran eight consecutive original train-split prompts through ordinary teaching and tested eight previously frozen changes. Inspect Cases for the original teacher answer and review, and Paired timings for the disconnected routes.',
          pairs, cases, sources, [dict(label='Fresh questions served offline', value=f'{served}/{len(pairs)}',
                                      scope='Complete changed requests immediately after each eight-prompt batch')])
    print('phase3', served, 'of', len(pairs))


if __name__=='__main__':
    desktop()
    phase3()
