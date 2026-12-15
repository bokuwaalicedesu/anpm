"""Compare preregistered test strings against all archived foreground wording messages."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re

from publish import HERE, STUDY, read, write

def strings(item):
    if isinstance(item,str):
        yield item
    elif isinstance(item,list):
        for child in item:yield from strings(child)
    elif isinstance(item,dict):
        for child in item.values():yield from strings(child)

def norm(s):
    s=s.casefold().replace('’',"'").replace('‘',"'")
    return ' '.join(s.split())

def shape(s):
    return re.sub(r'\b\d+\b','<number>',re.sub(r'\$\d+(?:\.\d{1,2})?', '<price>',norm(s)))

def main():
    seen=set()
    prompts=set()
    receipts=[]
    for p in sorted((STUDY/'wording').glob('**/acquisition.json')):
        rec=read(p)
        receipts.append(str(p.relative_to(STUDY)))
        for v in rec.get('input',{}).get('prompts',[]):prompts.add(v)
        for role in ('accepted','declined'):
            for r in rec.get('response',{}).get(role,[]):
                if r.get('prompt'):prompts.add(r['prompt'])
    paths=list((STUDY/'wording').glob('**/jobs/*/*.json'))
    for file in paths:
        for line in strings(read(file)):
            seen.add(norm(line))
    query_templates={shape(r) for r in prompts}
    paired=set()
    for s in prompts:
        quantities=re.findall(r'\b(\d+)\s+tessels?\b',s,re.I)
        prices=re.findall(r'\$(\d+(?:\.\d{1,2})?)',s)
        if len(quantities)==1 and len(prices)==1:
            paired.add((int(quantities[0]),int(Decimal(prices[0])*100)))
    oracle=read(HERE/'oracle.json')
    panel=read(HERE/'panel.json')
    results=[]
    for q in (x for x in panel if x['group']=='Fresh purchases'):
        text=q['prompt']; qid=q['id']
        results.append(dict(id=qid,verbatim_occurrence_in_any_message=any(norm(text) in s for s in seen),
                            normalized_number_masked_shape_in_archived_proposals=shape(text) in query_templates,
                            identical_count_and_price_pair_in_archived_proposals=(oracle[qid]['count'],oracle[qid]['price_cents']) in paired))
    write(HERE/'novelty.json',dict(lesson_receipts=receipts,structured_query_and_response_files=len(paths),
                                   distinct_archived_prompts=len(prompts),evaluable_numerical_pairs=len(paired),fresh=results))
if __name__=='__main__':main()
