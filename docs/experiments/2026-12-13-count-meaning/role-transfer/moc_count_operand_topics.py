"""Teach operand roles on concrete nouns and cross-check counterfactual arithmetic."""
from hashlib import sha256
import json
from pathlib import Path
from moc_choice_role_forms import number_spans
from moc_count_guard_language import call,obj,STRING
from moc_count_meaning_curriculum import NEUTRAL,RESULT
from moc_ram_guard import require_headroom
from moc_router_cycle import _lock
from inkling import save_report

VERSION='contextual-count-arguments.v2'
SCENARIOS=('arranging items in a shop window','marking time in a rehearsal','placing ingredients on a tray',
           'organizing a family reunion','controlling an elevator','printing a magazine cover',
           'storing clothes for a trip','planning the stops of a delivery run','laying out a neighborhood',
           'arranging glassware for a dinner','assembling a mixture of colored lights','preparing a quiz')
ROLES=('places','alternatives','products')
META={'places','positions','slots','choices','alternatives','options','things','objects','items','products'}
FORMS=('Write a short two-sentence school question','Begin with the finished product and describe how to make it',
       'Begin by explaining what is available, then ask the question','Write it as an instruction, not a definition')
NUM={'type':'integer'}


def acquire(folder):
    root=Path(folder);root.mkdir(parents=True,exist_ok=True)
    report=root/'decisions.json'
    with _lock(root/'acquire.lock'):
        if report.is_file():
            saved=json.loads(report.read_bytes())
            if saved.get('complete'):
                return saved['rows']
        rows=[];logs=[]
        for i,topic in enumerate(SCENARIOS):
            require_headroom()
            base=root/str(i);base.mkdir(exist_ok=True)
            c,s=(3+i%4,2+i%3)
            if s==c:c+=2
            maker,nouns=call(base,'roles','Invent one concrete situation where a finite menu can be reused on each distinct part of a finished whole. Name each role with ONE ordinary PLURAL noun drawn from the particular physical scenario. No abstract nouns such as "choices" or "positions".',
                              topic,obj({x:STRING for x in ROLES}))
            names={r:nouns[r].strip().lower() for r in ROLES}
            if len(set(names.values()))!=3 or any(n in META or not n.isalpha() for n in names.values()):continue
            aid,qpack=call(base,'task',FORMS[i%4]+'. Use the original concrete nouns as written. Give both numbers as digits. Do not mention formulas or answers. Describe how a person can make independent selections and what it means for two outcomes to differ. Do not say "slot", "choice" or "alternative".',
                f"Scenario: {topic}. A finished item uses {s} {names['places']}. At each, the maker may pick any of {c} {names['alternatives']}. Ask how many {names['products']} can be made.",
                obj({'first':STRING,'second':STRING}))
            if not any(len(t.split())>=10 for t in qpack.values()):
                aid,qpack=call(base,'article',
                    'You are the AUTHOR of a classroom exercise. Write one original English story ending with a counting question. The reader has not seen these instructions. The story must contain every fact needed to solve it on its own. Use the given nouns in the actual story. Return the FULL story in exercise_text. Do not solve it or return digits alone.',
                    f'Compose a student problem about {topic}. Include these labels literally: {names}. Put {s} {names["places"]} in the story. For each allow every one of {c} {names["alternatives"]}. Ask the number of different complete {names["products"]}.',
                    obj({'exercise_text':{'type':'string','minLength':70}}))
            for form,q in qpack.items():
                askdir=base/form;askdir.mkdir(exist_ok=True)
                log={'source':q,'role_words':names,'naming':maker,'writer':aid,'verified':False};logs.append(log)
                if not all(n in q.lower() for n in names.values()):continue
                nums=number_spans(q)
                spans={}
                for role,n in (('choices',c),('slots',s)):
                    hits=[x for x in nums if x['value']==n]
                    if len(hits)==1:spans[role]=hits[0]
                if len(spans)!=2:continue
                # Independent questions are sent separately, with no formula, sign
                # or possible answer visible. The source can therefore refute its author.
                checks=[]
                for term in ('original','slots','choices'):
                    altered=q;expected=c**s
                    if term!='original':
                        n=next(x for x in (4,3,2,5) if x not in (s,c));span=spans[term]
                        altered=q[:span['start']]+str(n)+q[span['end']:]
                        expected=c**n if term=='slots' else n**s
                    sid,answer=call(askdir,term,NEUTRAL,altered,RESULT)
                    checks.append(dict(teacher=sid,source=altered,value=answer['result'],expected=expected))
                    if answer['result']!=expected:break
                log['checks']=checks
                if len(checks)==3 and all(x['value']==x['expected'] for x in checks) and len({maker,aid,*(x['teacher'] for x in checks)})==5:
                    log['verified']=True
                    rows.append(dict(prompt=q,qualified=True,label_id=checks[0]['teacher'],source_group=maker,
                        names={'choices_noun':names['alternatives'],'slots_noun':names['places'],'outcomes_noun':names['products']},
                        spans=spans,annotation={'choices':c,'slots':s}))
            save_report(report,dict(rows=rows,decisions=logs,complete=False))
        save_report(report,dict(rows=rows,decisions=logs,complete=True))
        return rows
