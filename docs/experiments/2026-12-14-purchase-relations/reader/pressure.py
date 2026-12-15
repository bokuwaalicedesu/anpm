"""Test actual pricing-basis and exhaustion confounds plus malformed predicates."""
from hashlib import sha256
from pathlib import Path
import json
import sys
from moc_purchase_roles import Reader,snapshot_extensions
from moc_router_cycle import _save
from preflight import program,store
root=Path(__file__).parent
head="Sophia bought four bowls and three cups for $29."
rate="Each bowl was $5."
goal="How much was each cup?"
rows=[dict(group="positive",prompt=" ".join([head,rate,goal]),cents=300)]
heads=(
 "Four bowls and three cups are among the goods covered by my $29 bill.",
 "The $29 purchase also covered four bowls and three cups.",
 "My $29 purchase included four bowls and three cups, among other goods.",
 "I budgeted $29 to buy four bowls and three cups.",
 "I paid $29 toward four bowls and three cups.",
 "I paid the first $29 for four bowls and three cups.",
 "My $29 bill included the cost of four bowls and three cups plus a fee.",
 "My $29 purchase contained four bowls, three cups and plates.",
 "I might have paid $29 for four bowls and three cups.",
 "Each of my friends paid $29 for four bowls and three cups.",
 "Not all of the $29 was for four bowls and three cups.",
 "The $29 bill covered both shipping and four bowls and three cups.",
 "I paid $29 each for four bowls and three cups.",
 "Four bowls and three cups cost $29 for each order, but another order also contains them.",
 "Four bowls and three cups. My receipt gives a partial total of $29.",
 "I bought four bowls and three cups, but the $29 charge was for something else.",
)
rates=(
 "The bowls cost $5 combined in one purchase.",
 "The bowls came to $5 for one set.",
 "A purchase of bowls cost $5.",
 "Each set of bowls costs $5.",
 "A bowl costs $5 per pair.",
 "A bowl costs $5 per box.",
 "The bowls in each order cost $5 together.",
 "It cost $5 to ship one bowl.",
 "I paid $5 for all the bowls together.",
 "Only one bowl was priced at $5.",
 "One bowl originally cost $5.",
 "Each bowl costs $5 more.",
 "Each bowl costs $5 less.",
 "A bowl has $5 off the unit price.",
 "The per-order price of bowls is $5.",
 "The bundle unit price of the bowls is $5.",
 "The unit price of a set of bowls was $5.",
 "The unit price of the cups and bowls together was $5.",
 "The order price of the bowls was $5 per unit of sale, a group.",
 "The bowls were $5 combined, one was cheaper.",
 "The price paid to ship the bowls was $5 apiece.",
 "For each purchase of bowls the price is $5.",
 "Bowls cost $5 collectively for one order.",
 "I spent $5 on bowls in each order.",
 "The unit price of cups was $5.",
 "Bowls cost $5 apiece each day.",
 "Each bowl costs $5 dollars per day.",
 "Each bowl costs 5 cents dollars.",
 "Each bowl costs $5 cents.",
 "Each bowl costs $5-6.",
 "Each bowl costs $5.555.",
 "Each bowl costs 0.001 dollars.",
 "Each bowl is -$5.",
 "A bowl costs $-5.",
 "Each bowl was $5?",
 "Each bowl costs $5 plus tax.",
)
goals=(
 "What was the unit price of each pair of cups?",
 "What was the price of the cups in one order?",
 "How much did each order of cups cost?",
 "What was the price of the cups per order?",
 "What are the prices of both a cup and a bowl?",
 "How much was each cup with a $5 discount?",
 "Please tell me the shipping price of each cup.",
 "What was the combined price of the cups if one was free?",
 "What was the total price of the three cups?",
 "How much did all the cups cost?",
 "How much were the cups together and the bowls together?",
)
for mode,prompts in ((0,heads),(1,rates),(2,goals)):
    for txt in prompts:
        fields=[head,rate,goal]
        fields[mode]=txt
        rows.append(dict(group=("exhaustion","unit","goal")[mode],prompt=" ".join(fields),cents=None))
name=root/'pressure-inputs.json'
if not name.exists():_save(name,rows)
assert json.loads(name.read_bytes())==rows
reader=Reader(program|dict(semantics=snapshot_extensions(store)["semantics"]))
outputs=[]
for case in rows:
    response=reader.read(case["prompt"])
    correct=(response[0] if response else None)==case["cents"]
    if not correct:print('ERROR',case["prompt"])
    outputs.append(dict(case=case,result=response,correct=correct))
sources={p.name:sha256(p.read_bytes()).hexdigest() for p in Path('scripts').glob('moc_purchase*.py')}
_save(root/('pressure-'+sys.argv[1]+'.json'),dict(cases_sha256=sha256(name.read_bytes()).hexdigest(),code=sources,results=outputs))
print('ok',sum(row["correct"] for row in outputs),"of",len(outputs))
