"""Elicit operand interventions from the configured teacher without supplying serving phrases."""
from pathlib import Path
from moc_count_guard_language import call,obj,STRING
from moc_count_meaning_curriculum import NEUTRAL,RESULT
from moc_choice_role_forms import number_spans
from moc_router_cycle import _lock
from inkling import save_report

VERSION='count-operand-interventions.v1'
# Contexts describe a training distribution. Only distinct literal spans that
# survive independent answers on altered inputs become positive role examples.
TOPICS=('music notation','toy furniture','travel tickets','an industrial controller',
        'sorting parcels','a dance rehearsal','weaving','a museum display',
        'a board game','a village ceremony','baking molds','a series of photographs')
STYLES=('a short first-person question','two declarative sentences followed by an imperative',
        'a single natural sentence','describe an everyday job then ask what is possible')
INT={'type':'integer'}

def acquire(folder):
    from moc_ram_guard import require_headroom
    root=Path(folder);root.mkdir(exist_ok=True,parents=True)
    with _lock(root/'acquire.lock'):
        all_rows=[];decisions=[]
        for i,theme in enumerate(TOPICS):
            require_headroom()
            dest=root/str(i);dest.mkdir(exist_ok=True)
            slots=(2,4,3)[i%3]; choices=(5,6,7,4)[i%4]
            if slots==choices:choices+=1
            aid,authored=call(dest,'writer',
                'Write three linguistically different short counting problems on this subject. Ask naturally. Use exactly the specified whole number of distinct places and alternatives. Write those two quantities explicitly as digits. Vary verbs, order of information and concrete nouns. Each place takes one option from the same original menu, independently. Distinct placements are distinct complete outcomes. Ask how many complete outcomes can be made. Never give any answer, mathematical formula or explanation.',
                f'{theme}. Style: {STYLES[i%len(STYLES)]}. Places={slots}, alternatives={choices}.',
                obj({k:STRING for k in ('a','b','c')}))
            for k,q in authored.items():
                sec=dest/k;sec.mkdir(exist_ok=True)
                numbers=number_spans(q); roles={}
                for role,n in (('choices',choices),('slots',slots)):
                    ln=[x for x in numbers if x['value']==n]
                    if len(ln)==1:roles[role]=ln[0]
                log=dict(author=aid,source=q,verified=False);decisions.append(log)
                if len(roles)!=2 or any(x['value'] not in (choices,slots,1) for x in numbers):continue
                def change(role,n):
                    span=roles[role]
                    return q[:span['start']]+str(n)+q[span['end']:]
                v=next(x for x in (3,4,2,5) if x not in (choices,slots))
                w=next(x for x in (2,3,4) if x!=slots and x!=choices)
                rows={'q0':(q,choices**slots),'q1':(change('choices',v),v**slots),
                      'q2':(change('slots',w),choices**w)}
                # Counterbalance the order so the numbers and channel names do not
                # indicate which quantity was changed to the verifier.
                order=('q1','q0','q2') if i%2 else ('q2','q1','q0')
                key_order=('x','y','z')
                req='\n'.join(code+'. '+rows[idx][0] for code,idx in zip(key_order,order))
                vid,answers=call(sec,'solve','Solve each of the three separate complete requests. '+NEUTRAL,
                                 req,obj({j:INT for j in key_order}))
                log.update(native_id=vid,original_and_interventions={code:rows[idx] for code,idx in zip(key_order,order)},answers=answers)
                if any(answers[code]!=rows[idx][1] for code,idx in zip(key_order,order)):continue
                # Another unprimed call, with no sibling tasks visible, must also
                # solve the original question before it can train either reader.
                iid,single=call(sec,'alone',NEUTRAL,q,RESULT)
                log.update(independent_id=iid,independent_answer=single)
                if len({aid,vid,iid})!=3 or single['result']!=choices**slots:continue
                log['verified']=True
                all_rows.append(dict(prompt=q,qualified=True,spans=roles,label_id=iid,source_group=aid,
                                     annotation={'choices':choices,'slots':slots}))
            save_report(root/'decisions.json',dict(rows=all_rows,decisions=decisions,complete=i+1==len(TOPICS)))
    return all_rows
