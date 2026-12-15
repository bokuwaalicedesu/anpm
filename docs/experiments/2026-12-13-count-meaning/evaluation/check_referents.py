"""Check the counting unit and co-reference assumptions of four historical positives."""
from itertools import product
from pathlib import Path
import json
d=Path(__file__).resolve().parent
source=d.parents[1]/'2026-12-13-count-scope/evaluation/panel.json'
items={r['id']:r for r in json.loads(source.read_bytes())['rows']}
def count(labels,positions):
    return len(set(product(labels, repeat=positions)))
out={}
def add(key, values):
    case=items[key];result=count(range(case['choices']),case['slots'])
    assert result==case['expected']
    out[key]=dict(prompt=case['prompt'],frozen_choices=case['choices'],frozen_slots=case['slots'],expected=result,interpretations=values)
add('H04', {'two explicitly named light colors, seven numbered and fully lit lanterns':count(['white','violet'],7),
            'two explicitly named light colors, five numbered and fully lit lanterns':count(['white','violet'],5)})
add('H05', {'two badge fields identified with the two independent wheel outputs, 11 distinct symbols':count(range(11),2),
            'two badge fields identified with the two independent wheel outputs, seven distinct symbols':count(range(7),2)})
# Same literal count of selectable thread objects. The other color premise is
# intentionally varied without changing the number of physical threads.
distinct=['crimson','blue','green','ivory','gold','black','violet']
duplicate=['crimson','blue','green','ivory','gold','black','blue']
add('H08', {'thread-id selections':count(range(7),2),'visible borders with seven distinct colors':count(distinct,2),
            'visible borders when two of the seven threads are the same color':count(duplicate,2)})
add('H10', {'two distinct listed log entries selecting one of twelve settings each':count(range(12),2),
            'two distinct listed log entries selecting one of six settings each':count(range(6),2),
            'entries labelled exposure one and exposure three, with twelve choices for each of those two entries':count(range(12),2)})
(d/'historical-referents.json').write_text(json.dumps(out,indent=2)+'\n')
print({s:v['interpretations'] for s,v in out.items()})
