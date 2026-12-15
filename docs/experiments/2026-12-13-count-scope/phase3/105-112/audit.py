"""Check original Phase 3 receipts independently from the teaching queue."""
import ast
from fractions import Fraction
import json
from pathlib import Path
import re

here = Path(__file__).resolve().parent
def answer(i):
    return json.loads((here/'batch'/f'row-{i}.json').read_bytes())['answer']
def words(text):
    return re.findall(r"[a-z]+(?:['’][a-z]+)?", text.lower())

out = {}
city = answer(105)
out[105] = dict(asks_for_city='provide the city' in city.lower(), word_count=len(words(city)),
                markdown_highlight=bool(re.search(r'\*\*[^*]+\*\*', city)))
summary = answer(108)
out[108] = dict(sentences=len(re.findall(r'[.!?](?:\s|$)', summary)),
                second_or_third_person_pronouns=[w for w in words(summary) if w in
                'you your yours yourself yourselves he him his she her hers it its they them their theirs themselves'.split()],
                source_names_mentioned=all(w in summary for w in ['Sarah', 'John']))
homes = 200 * (1-Fraction(2, 5)) * (1-Fraction(60, 100))
out[110] = dict(expected_homes=int(homes), correct=answer(110).splitlines()[0] == f'{homes} homes')
code = re.search(r'```python\n(.*?)\n```', answer(111), re.S).group(1)
node = next(n for n in ast.parse(code).body if isinstance(n, ast.FunctionDef))
body = 'def get_layer_type(module):\n    return module.__class__.__name__'
reference = ast.parse(body).body[0]
same = len(node.body)==len(reference.body)==1 and ast.dump(node.body[0])==ast.dump(reference.body[0])
out[111] = dict(function=node.name, return_expression_matches_concrete_class_name=same,
                method='Parsed the emitted source and checked its return expression against the class-name operation.')
poem = answer(112)
terms = words(poem)
out[112] = dict(word_count=len(terms), love_mentions=terms.count('love'),
                forbidden=sorted(set(terms).intersection('sadness pain hurt anger hate'.split())),
                lowercase=poem==poem.lower(), title=bool(re.match(r'^<<[^<>\n]+>>', poem)))
(here/'audit.json').write_text(json.dumps(out,indent=2)+'\n')
print(out)
