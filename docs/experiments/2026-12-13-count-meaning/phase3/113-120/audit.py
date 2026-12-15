"""Independent checks of three original teacher outputs with executable or definite criteria."""
import hashlib,json,re
from pathlib import Path
p=Path(__file__).resolve().parent
def answer(i):return json.loads((p/f'batch/row-{i}.json').read_bytes())['answer']
out={}
out[117]=dict(expected=(630-35*7.5)/35,teacher_final_mentions_10_50=bool(re.search(r'\$10\.50',answer(117))),method='Original purchases and known price determine the unit cost.')
code=re.search(r'```python\n(.*?)\n```',answer(118),re.S)[1]
assert hashlib.sha256(code.encode()).hexdigest()=='7c9286d5ffa25b46cafb63e7e9312c068e87eb10a66751c22d2fc4c532c2a8a4'
# This exact reviewed function uses only range, integer operations, coordinate indexing and list.append.
env={'__builtins__':{'range':range}}
exec(compile(code,'<reviewed teacher output 118>','exec'),env)
class Grid:
    shape=(5,5)
    def __getitem__(self,loc):
        row,col=loc
        return row*5+col
fn=env['window_values'];odd=fn(Grid(),2,2,3);even=fn(Grid(),2,2,2)
out[118]=dict(odd=odd,odd_expected=[6,7,8,11,12,13,16,17,18],odd_pass=odd==[6,7,8,11,12,13,16,17,18],
    even=even,even_cells_expected=4,even_cells_observed=len(even),even_pass=len(even)==4,
    method='Executed the reviewed function on an in-bounds 5 by 5 grayscale grid. Either convention for centering a 2 by 2 window requires exactly four samples.')
a=answer(119)
out[119]=dict(english_uppercase=a.upper()==a,bullet_count=len(re.findall(r'^\* ',a,re.M)),
    title=bool(re.match(r'^<<[^<>\n]+>>',a)),ps=bool(re.search(r'^P\.S\. .+',a,re.M)))
(p/'audit.json').write_text(json.dumps(out,indent=2)+'\n')
print(out)
