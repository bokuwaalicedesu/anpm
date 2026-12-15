"""Qualify two-word relations on their complete finite truth table; enumerate without ambiguity priming."""
import os,sys,json
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_guard_language import call,obj,STRING
from moc_router_cycle import _save
from moc_count_scope_teacher import reviewed_rows
from moc_ram import RamAdmissions
from moc_count_meaning import stem
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
rows=reviewed_rows(RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after'))
words=set()
import re
for r in rows:
 if r.get('qualified'):words.update(re.findall(r'\b(?:different|distinct|identical|same)\b',r['annotation']['total_count_evidence']+' '+r['annotation']['ordered_evidence'],re.I))
folder=d/'relation-checks';folder.mkdir(exist_ok=True);accepted={}
for w in sorted(set(map(str.lower,words))):
    ii,vals=call(folder,'table-'+w,"Grade the factual statements about literal strings. For each statement answer true if and only if it is correct.",
       f"b1: X and Y are {w} strings. b2: Y and Y are {w} strings. b3: X and X are {w} strings. b4: Y and X are {w} strings.",
       obj({k:{'type':'boolean'} for k in ('b1','b2','b3','b4')}))
    jj,reverse=call(folder,'world-'+w,"Two records contain literal symbols. Count distinct records using the rule supplied by the user.",
       f"The records are [P], [Q], [P]. Treat {w} records as separate outcomes. How many outcomes are there?",
       obj({'count':{'type':'integer'}}))
    result=[vals[k] for k in ('b1','b2','b3','b4')]==[True,False,False,True]
    if result and reverse['count']!=2:
        kk,mirror=call(folder,'proper-grade-'+w,"Grade literal comparisons between color labels. True means that the supplied English comparison actually holds; use false otherwise.",
            f"v1: Red and Red are {w} labels. v2: Blue and Red are {w} labels. v3: Red and Blue are {w} labels. v4: Blue and Blue are {w} labels.",
            obj({k:{'type':'boolean'} for k in ('v1','v2','v3','v4')}))
        if [mirror[k] for k in ('v1','v2','v3','v4')]==[False,True,True,False]:accepted[stem(w)]=[ii,kk]
    elif result:accepted[stem(w)]=[ii,jj]
    print(w,vals,reverse,flush=True)
_save(d/'equality-resolved.json',accepted)
