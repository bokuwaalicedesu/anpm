"""Independent engineering stress checks. Controls change one relation at a time."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter_ns
from moc_router_cycle import _save
from moc_purchase_roles import decode,key,snapshot_extensions,Reader,select,compile_model
from preflight import controls,initial,program,reader,rows,store
base=Path(__file__).parent
cases=[]
def record(name,facts,expected):
    cases.append(dict(name=name,prompt=' '.join(facts),expected=expected))
heads=[
    "My purchase of two coats and three vests cost $17.",
    "Two coats plus three vests cost seventeen dollars in total.",
    "I bought two coats and three vests. They cost $17 together.",
    "Joanne spent $17 on a purchase of two coats and three vests.",
    "The bill for two coats and three vests was $17.",
    "I paid a total of $17 and bought two coats and three vests.",
]
quoted=["A coat costs $4.","Coats are $4 each.","The cost of each coat is $4.","It was $4 for one coat."]
goals=["Find the unit price of each vest.","How much did a vest cost?","How much was each vest?"]
for i,h in enumerate(heads):
    for n,quote in enumerate(quoted):
        record(f'h{i}/q{n}',[h,quote,goals[(i+n)%3]],300)
    for n,quote in enumerate((
        "The two coats came to $4.", "The coats came to $4 altogether.",
        "One or both coats cost $4.", "Coats were reduced by $4 each.",
        "The discount on a coat is $4.", "The price of one pair of coats is $4.",
        "A coat costs $4 per pair.", "One of the vests cost $4.",
        "Coats were $4 for the whole line.", "The unit price of a scarf was $4.",
        "Only one of the coats cost $4.", "The coats differ in price and a coat costs $4.",
        "One coat and vest cost $4 together.", "A coat and a vest were $4 apiece.",
        "An individual coat did not cost $4.", "The price of a coat might be $4.",
        "The coats together were $4 in one purchase.",
        "There was a $4 charge for one person.", "A coat costs at least $4.",
        "The tag reads $4 for both coats.", "Each pair of coats costs $4.",
        "One customer spent $4 on coats.", "The cost per order of coats was $4.",
        "A coat costs $4 a pound.", "The unit price of returned coats is $4.",
        "The basket cost $4 each time we ordered coats.",
    )):
        record(f'h{i}/bad-quote-{n}',[h,quote,goals[n%3]],None)
    for n,goal in enumerate((
        "How much did all the vests cost?", "How much for the three vests together?",
        "Find the cost of one coat and one vest.", "What was the price of a pair of vests?",
        "How much for the delivery of a vest?", "What is the price for three vests?",
        "How much did one vest cost after tax?","How much did the vests cost in all?",
        "How much was each vest before the discount?", "How much is each coat?",
        "Find the price of all the vests as one group.","What is the total of the vests?",
        "What was the price of a vest and a coat together?",
        "What was their combined cost?", "What was the price of the vests?",
    )):
        record(f'h{i}/bad-goal-{n}',[h,quoted[n%4],goal],None)
    for n,adjunct in enumerate(("Tax is included in the total.","The total includes a shipping fee.",
                                 "One vest is free.", "Only the coats were purchased.", "One vest counts as two items.")):
        record(f'h{i}/extra-{n}',[h,quoted[n%4],adjunct,goals[n%3]],None)
for n,h in enumerate((
   "I set aside $17 for two coats and three vests.",
   "Two coats and three vests in each order. The total bill for all orders is $17.",
   "I bought two coats and three vests and got $17 back.",
   "I bought two coats or three vests. The total is $17.",
   "My $17 bill also includes two coats and three vests.",
   "The unit price of two coats and three vests is $17.",
   "The receipt showed $17 per order for two coats and three vests.",
   "A deposit of $17 paid for two coats and three vests.",
   "I bought two coats and three vests. Sal paid $17 in all.",
   "The $17 charge was for two coats and three vests plus delivery.",
   "Two coats and three vests cost more than $17.",
   "Two coats and three vests were $17 including tax.",
   "The price of two coats and three vests was not $17.",
)):
    record(f'unbound-{n}',[h,quoted[n%4],goals[n%3]],None)
signature=sha256(json.dumps(cases,sort_keys=True).encode()).hexdigest()
manifest=base/'contrasts.json'
if not manifest.exists():_save(manifest,cases)
assert json.loads(manifest.read_bytes())==cases
warm=Reader(program|dict(semantics=snapshot_extensions(store)['semantics']))
selection,report=select(store,rows,controls,incumbent=initial)
assert report['source_hits']==len(rows)+len(initial)
results={}
for name,r in [('original',decode(store.lookup_execution(key(0))["program"][1])),('coached',reader),('semantic',warm)]:
    data=[]
    for item in cases:
        before=perf_counter_ns()
        result=r.read(item['prompt'])
        elapsed=perf_counter_ns()-before
        cents=result[0] if result else None
        data.append(dict(name=item["name"],expected=item['expected'],observed=cents,binding=result[1] if result else None,time_ns=elapsed))
    wrong=[v["name"] for v in data if v["observed"] is not None and v["observed"]!=v["expected"]]
    good=sum(v["observed"] is not None and v["observed"]==v["expected"] for v in data)
    positive=sum(v["expected"] is not None for v in data)
    results[name]=dict(total=len(cases),positive=positive,correct=good,wrong=wrong,cases=data)
    print(name,len(cases),positive,good,"wrong",len(wrong),wrong[:20])
_save(base/('contrast-'+sys.argv[1]+'.json'),dict(arms=results,signature=signature,qualification=report))
