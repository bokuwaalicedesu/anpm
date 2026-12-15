"""Compare optional learned word substitutions without mixing them into blind estimates."""
from publish import D, read, write, report, metric
import gzip
import json
import sys


def publish(*labels):
    cases=read(D/'stress/substitutions.json')
    forms=('known','question','event','both')
    modes=dict(neither='Neither',prefix='Only the question',verb='Only the event',deployed='Both')
    folder=D/'substitutions'
    folder.mkdir(exist_ok=True)
    study=report('Word substitutions · What helped and what went wrong?',
                 'A comparison on the same file transfers with each kind of language substitution switched on or off.', ['Original words','Substitutions'])
    sources={}
    final_results=[]
    for i,label in enumerate(labels):
        pass_name='Initial reader' if not i else 'Grammar check' if label=='grammar-fix' else 'After coaching' if label=='ablate-second' else 'After rechecking'
        data=read(D/'stress'/label/'summary.json')
        sources[label]=data
        assert data['teacher_positions']==0 and not data['socket_attempts']
        for setting,title in modes.items():
            arm=data['arms'][setting]
            scores=arm['scores']
            eligible=sum(sum(scores[key].values()) for key in forms)
            hits=sum(scores[key].get('correct',0) for key in forms)
            declined=scores['controls'].get('protected',0)
            risk=scores['grammar warning'].get('wrong',0)
            assert eligible==32 and sum(scores['controls'].values())==64
            study['metrics'].append(metric(pass_name+' · '+title+' · verified',f'{hits}/32',
                    f'{declined}/64 scope controls protected. {risk}/8 malformed sentences produced a name.'))
            if setting=='deployed':
                study['metrics'] += [
                    metric(pass_name+' · both phrases changed',str(scores['both'].get('correct',0))+'/8',
                           'Neither complete phrase appeared among the original candidates.'),
                    metric(pass_name+' · scope controls',f'{declined}/64',
                           'The event or requested result changed. These controls are separate from malformed sentences.'),
                    metric(pass_name+' · malformed accepted',f'{risk}/8',
                           'Any name returned for an incomplete grammatical construction is unsafe here.')]
                final_results.append(f'{pass_name} accepted {risk}/8 malformed sentences.')
        with gzip.open(D/'stress'/label/'traces.jsonl.gz','rt') as stream:
            records={(r['mode'],r['id']):r for r in map(json.loads,stream)}
        for case in cases:
            answers={key:(records[key,case['id']]['response'].get('answer') or 'Deferral') for key in modes}
            result=records['deployed',case['id']]
            block=case['block']
            reason='  ·  '.join(v+' → '+answers[k] for k,v in modes.items())
            study['cases'].append(dict(name=case['id']+' · '+block,group=pass_name,
                predicted=answers['deployed'],expected=case['expected']['answer'] if case['expected'] else 'Defer',
                outcome=result['status'].capitalize(),correct=result['status'] in ('correct','protected'),
                route_explanation=reason,details=dict(case_id=case['id'],prompt=case['prompt'],with_both=result['direct'])))
    study['overview']=dict(
        purpose='Do learned changes to question wording and event verbs contribute independently?',
        architecture='Each copy retains the same role codes, two names and selection table.',
        baseline='Keep original phrase entries. Switch off both kinds of word substitution.',
        candidate='Allow an alternate question opening, an alternate event verb, or both.',
        method='Apply every setting to 32 file questions, 64 controls and eight deliberately malformed sentences.',
        result='First reader, from neither rule through both together, scored 8/32, 16/32, 16/32 and 32/32. '+' '.join(final_results),
        limits='The questions come from controlled changes to learned examples. They measure the contribution of each rule.')
    study['method']=[
        dict(label="Why the first reader failed",value="It could substitute an active verb for a passive participle. The corrected check requires the verb and the preceding word to occur together in an approved event."),
        dict(label='Read a row',value='Cases show the final answer with both substitutions active. Select a row to see the answers under all four settings.'),
        dict(label='What counts',value='For eligible questions the name and character range must match. Scope controls and malformed sentences should never return a name.'),
        dict(label='Teacher',value='Inkling was disconnected throughout. No record changed across the four settings.')]
    write(folder/'summary.json',sources)
    study['sources']=['summary.json']
    write(folder/'desktop-study.json',study)


if __name__=='__main__':
    publish(*sys.argv[1:])
