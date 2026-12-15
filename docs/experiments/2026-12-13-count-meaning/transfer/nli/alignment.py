"""Diagnostic clause-level bidirectional entailment against actual signed Inkling spans."""
import argparse,collections,json,math,re,time,resource
from pathlib import Path
from assess import Assessor
HERE=Path(__file__).resolve().parent
G=('ordered','filled','independent_reuse','total_count')
def base(w):
    w=w.lower()
    if w.endswith('ies'):return w[:-3]+'y'
    if len(w)>3 and w.endswith('s') and not w.endswith('ss'):return w[:-1]
    return w
TOK=re.compile(r"[A-Za-z]+|[0-9]+|[^\w\s]")
CLS={'choices':'symbol','slots':'position','outcomes':'pattern'}
def noun_heads(text):
    return [base(x) for x in re.findall('[A-Za-z]+',text)]
def inventory(source):
    names=collections.defaultdict(set)
    for r in source:
        if not r['qualified']:continue
        for k in CLS:
            s=r.get('names',{}).get(k+'_noun','')
            t=noun_heads(s)
            if len(t)==1:names[t[0]].add(k)
    return {w:k for w,v in names.items() if len(v)==1 for k in v}
def typed(text,names):
    def sub(m):
        w=m.group();k=names.get(base(w))
        if k:return CLS[k]+('s' if w.lower().endswith('s') else '')
        return w
    return re.sub('[A-Za-z]+',sub,text).strip(' .?!;,:')
def units(text):
    # Keep assignment, exception and negation jointly in their containing clause.
    return [v.strip() for v in re.split(r'[.?!;]+|,\s+|(?<=\s)and(?=\s)',text) if v.strip()]
def signatures(text):
    words=[base(x) for x in re.findall('[a-z]+',text.lower())]
    return set(words)|set(zip(words,words[1:]))
def build(rows):
    names=inventory(rows); texts={}
    groups=collections.defaultdict(list); occurrences=collections.Counter(); denomin=0
    for row in rows:
        a=row['annotation'];n=names.copy()
        for k in CLS:
            role=noun_heads(row.get('names',{}).get(k+'_noun',''))
            if len(role)==1:n[role[0]]=k
        for g in G:
            s=a.get(g+'_evidence','')
            if not s or row['prompt'].lower().count(s.strip(' ?!.').lower())!=1:continue
            if not row['qualified'] and a[g]:continue
            for v in [s]:
                v=typed(v,n)
                if len(v)<5:continue
                key=(g,row['qualified'],v)
                if key in texts:continue
                texts[key]=row['label_id']; sig=signatures(v); occurrences.update(sig);denomin+=1
                groups[g,row['qualified']].append((v,sig,row['label_id']))
    idf={w:math.log((denomin+1)/(f+1))+.05 for w,f in occurrences.items()}
    return names,groups,idf
def closest(current,system):
    n,gs,idf=system; pieces=units(current); source=[typed(p,n) for p in pieces]
    nominees={}
    for i,phrase in enumerate(source):
        scope=signatures(phrase)
        for (g,pol),bank in gs.items():
            graded=[]
            for target,ts,author in bank:
                matching=sum(idf[t] for t in scope&ts)
                overlap=matching/(sum(idf[t] for t in ts)**.5*(sum(idf.get(t,1) for t in scope)**.5))
                if matching and overlap>.025:graded.append((overlap,target,author))
            for score,target,author in sorted(graded,reverse=True)[:2]:
                nominees[(i,g,pol,target)]=(phrase,target,score,author)
    return source,nominees
def score(prompt,system,engine,cache):
    ps,qs=closest(prompt,system)
    missing=set()
    for phrase,target,rank,author in qs.values():
        for pair in [(phrase,target),(target,phrase)]:
            if pair not in cache:missing.add(pair)
    missing=sorted(missing,key=lambda q:len(q[0])+len(q[1]))
    cache.update(zip(missing,engine.scores(missing)))
    rows=[]
    for (i,g,pol,target),(p,t,sim,author) in qs.items():
        f=cache[p,t];b=cache[t,p]
        rows.append(dict(i=i,g=g,pol=pol,source=p,target=t,id=author,similarity=round(sim,3),
                         forward=[round(x,3) for x in f],backward=[round(x,3) for x in b]))
    return rows
if __name__=='__main__':
    cli=argparse.ArgumentParser();cli.add_argument('training',type=Path);cli.add_argument('cases',type=Path);cli.add_argument('output',type=Path)
    cli.add_argument('--ids',nargs='*');args=cli.parse_args()
    training=json.loads(args.training.read_bytes()); data=json.loads(args.cases.read_bytes())
    if args.ids:data=[r for r in data if r['id'][0] in args.ids]
    system=build(training);engine=Assessor();cache={};out=[]
    for r in data:
        t=time.perf_counter();scored=score(r['prompt'],system,engine,cache);t=time.perf_counter()-t
        out.append(dict(id=r['id'],qualified=r['qualified'],scored=scored,elapsed=t))
        print(r['id'],r['qualified'],len(scored),round(t,2), flush=True)
        args.output.write_text(json.dumps(dict(records=out,rss_kb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)))
