"""Check a retained HTTP status predicate using a structural match and an independent truth table."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import re

here=Path(__file__).parent
raw=json.loads((here/"batch"/"row-125.json").read_bytes())
code=re.fullmatch(r"```python\s*\n(.*?)\n```",raw["answer"].strip(),re.S)
if code is None:raise ValueError("This audit expects one complete Python code block.")
tree=ast.parse(code[1])
template=ast.parse("def check_http_response(response):\n    return 200 <= response.status_code <= 299\n")
if ast.dump(tree)!=ast.dump(template):raise ValueError("Review changed syntax before evaluating this teacher answer.")
test_cases=[(199,False),(200,True),(204,True),(299,True),(300,False),(503,False)]
lower=tree.body[0].body[0].value.left.value
upper=tree.body[0].body[0].value.comparators[1].value
records=[dict(status=value,expected=correct,observed=(lower<=value<=upper)) for value,correct in test_cases]
assert all(r['expected'] is r['observed'] for r in records)
out=dict(ordinal=125,source_id=raw['source_id'],teacher_request=raw['native_request'],answer_sha256=sha256(raw['answer'].encode()).hexdigest(),
         scope='Independently checked source answer. Only a whole AST exactly matching the specified bounded comparison is accepted. No generated code was executed.',
         cases=records)
(here/"source125-audit.json").write_text(json.dumps(out,indent=2)+'\n')
