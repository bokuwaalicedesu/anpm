"""Ground the role of an action upon an alternative by direct, contrasting teacher judgments."""
from hashlib import sha256
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import call,obj,STRING
from moc_count_meaning import stem
from moc_router_cycle import _lock,_save

VERSION='selection-affordance-v1'
CONTEXTS=('electronic controls and game inputs','making an image or marking a surface','rhythm, sound and music','board games or school work','codes, messages and printing','an itinerary and travel')
def acquire(store):
    folder=store.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration());folder.mkdir(parents=True,exist_ok=True)
    with _lock(folder/'lock'):
        outcomes=[]
        for i,topic in enumerate(CONTEXTS):
            uid,result=call(folder,f'{i}-proposals','Give three diverse verb/noun pairs fitting the context. '
                 'Each pair should express actively making ONE selected discrete input, with a single verb and its single direct object (singular noun). '
                 'Also give a verb for physically observing or maintaining that object that does not select it. Use plain dictionary base forms.',
                 topic,obj({k:obj({'action':STRING,'object':STRING,'unrelated':STRING}) for k in ('one','two','three')}))
            pool={}
            for _,view in result.items():
                a,o,n=[view[k].strip().lower() for k in ('action','object','unrelated')]
                if a==n or not all(w.isalpha() and 2<=len(w)<=20 for w in (a,o,n)):continue
                pool[(a,o)]=True;pool[(n,o)]=False
            survivors={pair for pair,t in pool.items() if t};verified=[]
            if not survivors:continue
            for j in (0,1):
                labels={chr(65+h):pair for h,pair in enumerate(sorted(pool,key=lambda p:sha256((str(j)+str(p)).encode()).digest()))}
                question=('A person may choose among several alternatives. Would the following action ordinarily mean making the actual selection, '
                     'instead of merely inspecting, cleaning or adjusting the physical object?' if not j else
                     'A particular alternative is to be entered. Does performing the described action on that object itself constitute an input/choice in this context?')
                gid,ans=call(folder,f'{i}-verify-{j}',question+' Judge each independently and do not assume unstated rules.',
                      topic+'\n'+'\n'.join(label+' '+w+' the '+o for label,(w,o) in labels.items()),obj({label:{'type':'boolean'} for label in labels}))
                for key,val in ans.items():
                    term=labels[key]
                    if not pool[term] and val:survivors={p for p in survivors if p[1]!=term[1]}
                    if not val:survivors.discard(term)
                verified.append(gid)
            outcomes.extend(dict(verb=w,noun=o,teacher=uid,checks=verified) for w,o in sorted(survivors))
            _save(folder/'qualified.json',dict(completed=i,pairs=outcomes))
    return outcomes
