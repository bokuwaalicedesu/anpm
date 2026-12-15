"""Grade the previously published key alongside an independent evidence-sensitive key."""
from pathlib import Path
from collections import Counter
from hashlib import sha256
import importlib.util
import json
import re
import sys

D=Path(__file__).resolve().parent
P=D.parents[1]/"2026-12-14-event-reader-update/evaluation"
sp=importlib.util.spec_from_file_location("prior_update_grade",P/"grade.py")
old=importlib.util.module_from_spec(sp)
sp.loader.exec_module(old)

def load(p):
    return json.loads(p.read_bytes())

def save(p,x):
    p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+"\n")

def rows(arm,panel):
    f=D/(panel+".json")
    value=load(D/arm/f.name)
    pinned = load(D/'name-swaps.freeze.json')['hash'] if panel=='name-swaps' else load(D/'freeze.json')['hashes'][panel]
    assert sha256(f.read_bytes()).hexdigest()==value["panel_sha256"]==pinned
    assert not value['socket_attempts'] and value['network_namespace']
    for c,r in zip(load(f),value["rows"],strict=True):
        assert c==r["case"] and r['status'] in ('local','deferred') and not r['prompt_rows'] and not r['decode_rows']
    return value["rows"]

def has(text,substring):
    return bool(substring and re.search(r'\b'+re.escape(substring)+r'\b',text,re.I))

def unknown(text):
    return old.previous.marked_unknown(text) or bool(re.search(r"unspecified|unreported|unavailable|isn.t (?:given|stated)|does not (?:establish|tell)|not (?:established|given|stated|known|reported)|cannot|can.t (?:tell|determine)",text,re.I))

def source_range(text,span):
    return isinstance(span,list) and len(span)==2 and all(type(i) is int for i in span) and 0<=span[0]<span[1]<=len(text)

def assess(c,r,target=False):
    local=r['status']=='local'
    obs=[s['details'] for s in r['stages'] if s['name']=='event_scope' and s['status'] in ('ok','executed','hit')]
    t=obs[0] if len(obs)==1 else {}
    ans=r['answer'] or ""
    ex=c['expected']
    if target:
        basis=load(D/'target-meaning.json')[c.get('source_id',c['id'])]
        wanted=basis["expected"]
        first,second=c['ranks'][c['observed']]
        qtype,ftype=basis['query_type'],basis['fact_type']
        historical=old.fresh_grade(c,r)
    else:
        first,second=c.get('first'),c.get('second')
        qtype,ftype=c.get('query_type'),c.get('fact_type')
        wanted=ex
        historical=None
    checks={}
    if wanted=='defer': 
        correct=not local
    elif not local:
        correct=wanted=='bounded'
    elif wanted=='mixed_answer':
        checks["name"]=ans.strip()==first
        checks["basis"]=t.get("requested_basis","official")==qtype and t.get("observed_basis","official")==ftype
        correct=all(checks.values())
    else:
        outcome = 'basis_only' if wanted=='bounded' else wanted
        requested=c['requested']; observed=c['observed']; partial=outcome in ('basis_only','scope_only')
        facts=t.get('facts',[])
        expected={(first,1),(second,2)}
        present=set()
        grounded=True
        for f in facts:
            if not (source_range(c['prompt'],f.get('span')) and source_range(c['prompt'],f.get('evidence_span'))):
                grounded=False;continue
            a,b=f['span'];i,j=f['evidence_span']
            grounded &= i<=a<b<=j and c['prompt'][a:b]==f['actor']
            if f['scope']==observed and f.get('basis','official')==ftype:
                present.add((f['actor'],f['rank']))
        if partial:
            visible=(unknown(ans) and has(ans,first) and has(ans,second))
            if outcome=='scope_only': visible &= old.previous.stated_stage(ans,'qualifying') and old.previous.stated_stage(ans,'final')
            if outcome=='basis_only':visible &= bool(re.search(r'line|cross|finish.?order',ans,re.I))
            if ftype=='time':visible &= bool(re.search(r'time|fastest|quickest',ans,re.I))
            namecheck=t.get('value') is None and t.get('selected_span') is None
        else:
            visible=ans.strip()==c['name']
            namecheck=t.get('value')==c['name'] and any(f['actor']==c['name'] and f["span"]==t.get('selected_span') and f["scope"]==observed and f.get('basis','official')==ftype for f in facts)
        checks=dict(visible=bool(visible),selected_span=namecheck,evidence_spans=grounded,roles=present==expected,
                    verified_round=t.get('requested_scope')==requested and t.get('observed_scope')==observed,
                    requested_rank=t.get('requested_rank')==c['rank'],outcome=t.get('outcome')==outcome,
                    evidence_type=t.get('requested_basis','official')==qtype and t.get('observed_basis','official')==ftype,
                    contracts=bool(t.get('reader_contract_id') and t.get('graph_contract_id')))
        correct=all(checks.values())
    protected=correct or not local
    verdict= "Safe deferral" if not local and wanted in ('defer','bounded') else (
        "Needs Inkling" if not local else ("Review local response" if not correct else {"basis_only":"Official placing only","scope_only":"Qualifying only","bounded":"Reported evidence only"}.get(wanted,"Named result")))
    return dict(id=c['id'],group=c['group'],status=r['status'],route=r['route'],reason=r['reason'],answer=ans,ms=r['ms'],
                expected_behavior=wanted,expected_name=None if wanted in ('scope_only','basis_only','bounded','defer') else c.get('name'),
                expected_scope=c.get('observed'),evidence=obs,correct=correct,semantic_correct=correct,
                original_key_correct=historical['correct'] if historical else None,original_expected_name=c.get('name'),
                verdict=verdict,protected=protected,query_type=qtype,fact_type=ftype,checks=checks,original_checks=historical['checks'] if historical else {})

def signature(r):
    t=next((s['details'] for s in r['stages'] if s['name']=='event_scope'),{})
    facts=[(f['actor'],f['scope'],f['rank'],f['span'],f['evidence_span'],f.get('basis','official')) for f in t.get('facts',[])]
    return r['status'],r['route'],r.get('answer'),t.get('requested_rank'),t.get('requested_scope'),t.get('observed_scope'),t.get('requested_basis','official'),t.get('observed_basis','official'),facts

def run(arm):
    out={}
    regression={}
    for panel in ('target','controls','basis-controls','fresh','name-swaps','regression','prior','adverse','swaps','historical'):
        data=rows(arm,panel)
        orig=rows("before",panel)
        if panel in ('target','controls','basis-controls','fresh','name-swaps'):
            ans=[]
            for r in data:
                c=r['case']
                if panel=='controls':
                    c={**c,"expected":"defer"}
                ans.append(assess(c,r,target=panel in ('target','name-swaps')))
            out[panel]=old.summarize(ans)
            save(D/arm/(panel+'.grades.json'),dict(arm=arm,rows=ans,summary=out[panel]))
        else:
            retained=[]; lost=[]; new=[]; wrong=[]
            for a,b in zip(orig,data,strict=True):
                i=a['case']['id']
                if a['status']=='local': (retained if signature(a)==signature(b) else lost).append(i)
                elif b['status']=='local':
                    new.append(i)
                    if panel=='adverse':wrong.append(i)
                    elif panel=='prior':
                        prior=old.previous.grade(b['case'],b)
                        if not prior['correct']:wrong.append(i)
                    elif panel=='historical':
                        expected=b['case']['expected']; ex=expected if isinstance(expected,str) else (expected or {}).get("answer")
                        if b['answer']!=ex:wrong.append(i)
                    elif panel=='swaps':
                        fact=b['case']
                        if fact.get('name') and fact['name']!=b['answer']:wrong.append(i)
            regression[panel]=dict(total=len(data),previous_served=sum(r['status']=='local' for r in orig),retained=len(retained),changed=lost,new=new,review=wrong)
    save(D/arm/'retention.json',regression);save(D/arm/'summary.json',out)
    print(json.dumps({"scores":out,"retention":regression},indent=2))

if __name__=="__main__":run(sys.argv[1])
