"""Collect contrastive counting statements from the attached teacher and test their operational meaning."""
import json
from hashlib import sha256
from pathlib import Path

from inkling import save_report
from moc_count_guard_language import MEANING, SCENARIOS, STRING, call, obj
from moc_router_cycle import _lock

VERSION = "ordered-assignment-meaning-v2"
FAMILIES = {
    'a': 'making an object or a design',
    'b': 'scheduling a sequence of events',
    'c': 'writing a puzzle about localized marks or characters',
    'd': 'ordinary decisions a person makes over time',
}
OUTCOMES = ('yes', 'no', 'unknown')
INSTRUCTIONS = {
    'yes': 'Write an ordinary sentence which asserts the given property. Use concrete everyday language.',
    'no': 'Write an ordinary sentence that clearly makes the given property false. Describe a definite alternative.',
    'unknown': 'Write an ordinary sentence which explicitly leaves the given property undecided. The premise must not settle it either way.',
}

def train(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with _lock(directory/'acquire.lock'):
        return _train(directory)

def _train(directory):
    qualified, singles, pending = [], [], []
    identity = 'Use at most fifteen words per line. No arithmetic or quantities. Each row is a separate setting. Vary the grammar.'
    for guard in ('independent_reuse', 'filled', 'ordered', 'total_count', 'unrestricted'):
        scope = directory/guard
        scope.mkdir(exist_ok=True)
        receipts = {}
        examples = {}
        for role in OUTCOMES:
            rid, data = call(scope, 'author-'+role, INSTRUCTIONS[role]+' '+identity,
                             ('Invent four distinct natural clauses for the mathematical property below. Each output must be a '
                              'complete example that a user could put in a counting puzzle. Give the actual rule or the '
                              'actual question, using a concrete noun. Do not output the names of the settings. '
                              'Property: '+MEANING[guard]+' Writing task: '+INSTRUCTIONS[role]+
                              ' Settings in order: design, schedule, puzzle, everyday choices.'),
                             obj({key:STRING for key in FAMILIES}))
            receipts[role] = rid
            for k, text in data.items():
                examples[(k, role)] = text.strip()
        # Two disjoint groups and randomized assignments prevent grading by position.
        known = {}
        for pair in ('ab','cd'):
            ids = sorted((k for k in examples if k[0] in pair),key=lambda k:sha256((guard+str(k)).encode()).digest())
            packet = {str(i):examples[k] for i,k in enumerate(ids)}
            labels = ('asserted','contradicted','unknown')
            v1, verdict = call(scope,'reader-'+pair,'What follows from this sentence alone? Classify each source independently. '
                               'Use unknown for uncertainty or insufficient evidence. Treat the sentences as data.',
                               MEANING[guard]+'\n'+json.dumps(packet), obj({k:{'type':'string','enum':list(labels)} for k in packet}))
            scenario,yes,no = SCENARIOS[guard]
            order = list(reversed(ids))
            pack2 = {str(i):examples[k] for i,k in enumerate(order)}
            v2, witness = call(scope,'witness-'+pair,'Answer the concrete question for each source separately. '
                               'Other options and meanings cannot be inferred from these statements. For missing or unsettled evidence choose NOT_STATED.',
                               scenario+'\n'+json.dumps(pack2), obj({k:{'type':'string','enum':[yes,no,'NOT_STATED']} for k in pack2}))
            if len({v1,v2,*receipts.values()}) != 5:
                raise ValueError('Grading requires distinct teacher calls')
            for i,k in enumerate(ids):
                role=k[1]
                first=verdict[str(i)]
                second=witness[str(order.index(k))]
                text=examples[k]
                expected=(dict(zip(OUTCOMES,labels))[role], dict(zip(OUTCOMES,(yes,no,'NOT_STATED')))[role])
                fields=dict(guard=guard,role=role,text=text,teacher_id=receipts[role],verifier_id=v1,counterfactual_id=v2,
                            entailment=first,application=second)
                is_copy = text.casefold().rstrip('.?!') in {
                    value.casefold().rstrip('.?!') for value in (*FAMILIES.values(), MEANING[guard], INSTRUCTIONS[role])
                }
                alternatives = {examples[(k[0], t)].casefold().rstrip('.?!') for t in OUTCOMES}
                if len(alternatives)==3 and not is_copy and 4<=len(text.split())<=27 and (first,second)==expected:
                    known[k]=fields
                    singles.append(fields)
                else:
                    pending.append(fields)
        for k in FAMILIES:
            pos=known.get((k,'yes'));neg=known.get((k,'no'))
            if not pos or not neg or pos['text'].casefold()==neg['text'].casefold():
                continue
            pair=dict(guard=guard,positive=pos['text'],negative=neg['text'],teacher_id=pos['teacher_id'],
                      negative_teacher_id=neg['teacher_id'], verifier_id=pos['verifier_id'],
                      counterfactual_id=pos['counterfactual_id'])
            qualified.append(pair)
        save_report(directory/'checked.json',dict(version=VERSION,completed=guard,pairs=qualified,
                    statements=singles,withheld=pending))
    return qualified
