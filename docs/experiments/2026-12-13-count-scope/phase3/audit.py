"""Independently audit four retained teacher answers. Generated source is parsed, never executed."""
import ast,hashlib,io,json,re
from pathlib import Path
D=Path(__file__).resolve().parent
def audit97(ans):
    body=re.findall(r'```python\n(.*?)\n```',ans,re.S)[0]
    # Compare the entire syntax tree to an independently scoped safe semantics;
    # every argument, file mode, format, and operation must match.
    mirror='''def add_line_numbers(input_path, output_path):
      with open(input_path, "r", encoding="utf-8") as infile, open(output_path, "w", encoding="utf-8") as outfile:
        for line_number, line in enumerate(infile, start=1):
          outfile.write(f"{line_number:03d} {line}")'''
    same=ast.dump(ast.parse(body))==ast.dump(ast.parse(mirror))
    assert same
    fixtures=['','a\n','uno\n\n東京','\n'*1000]
    for s in fixtures:
        rows=s.splitlines(keepends=True)
        expected=''.join(str(i).zfill(3)+' '+v for i,v in enumerate(rows,1))
        visible=''.join(f'{i:03d} {v}' for i,v in enumerate(io.StringIO(s),1))
        assert visible==expected
    return dict(result='Correct under ordinary text-file semantics',grade='pass',checks=['Full AST matches the safe two-stream file loop','Modelled four inputs in memory including empty, Unicode, blank line, no final newline and line 1000'],limit='No host file I/O from generated code; system-specific newline translation and failures were outside this check.')
def audit99(ans):
    pos=0
    for day in range(1,50):
        pos+=3
        if pos>=20: break
        pos-=2
    assert day==18 and ans.startswith(f'{day} days.') and '17 feet' in ans
    return dict(result='Correct',grade='pass',expected=f'{day} days',method='Explicit climb, test for the top, then slip. The final climb does not slip.')
def audit103(ans):
    lengths=[27,27,27,27,12,9,12,9]
    expected=sum(lengths)
    final=ans.splitlines()[-1]
    assert re.search(r'=\s*'+str(expected)+r'\\\) yards',final)
    return dict(result='Correct',grade='pass',expected=f'{expected} yards',method='Summed eight fence segments and checked the stated total and unit.')
def audit104(ans):
    code=ans.split('```python\n',1)[1].split('```',1)[0]
    try: ast.parse(code)
    except SyntaxError as exc:
        return dict(result='Incomplete function; source does not parse',grade='fail',parser=exc.msg,contradiction='The assertion requires increasing y by default; the prose requires decreasing y by default. The teacher identified the conflict. The example contains no y ties and does not determine the tie break.',tests_executed=0)
    raise ValueError('Retained function is now complete; needs a new audit')
out=[]
for i,fn in [(97,audit97),(99,audit99),(103,audit103),(104,audit104)]:
    p=D/'batch'/f'row-{i}.json';j=json.loads(p.read_bytes())
    a=fn(j['answer']);out.append(dict(ordinal=i,request_id=j['native_request'],answer_sha256=hashlib.sha256(j['answer'].encode()).hexdigest(),teacher_finish=j['finish'],route=j['route'],teacher_wall_ms=j['answer_ms'],**a))
(D/'audit.json').write_text(json.dumps(out,indent=2)+'\n')
print([(v['ordinal'],v['grade']) for v in out])
retry=D/'retry-104.json'
if retry.is_file():
    t=json.loads(retry.read_bytes()); ans=t['answer']
    snippets=re.findall(r'`(def sort_points\(points, reverse=False\): return sorted\([^`]+)`',ans)
    assert len(snippets)==2
    results=[]
    for snippet in snippets:
        tree=ast.parse(snippet); rev=tree.body[0].body[0].value.keywords[1].value
        inverted=isinstance(rev,ast.UnaryOp) and isinstance(rev.op,ast.Not)
        mirror='def sort_points(points, reverse=False): return sorted(points, key=lambda p: (p[1], -p[0]), reverse='+('not reverse' if inverted else 'reverse')+')'
        assert ast.dump(tree)==ast.dump(ast.parse(mirror))
        points=[(-1,3),(0,2),(1,1),(2,0)]
        def model(inp,rev):
            return sorted(inp,key=lambda p:(p[1],-p[0]),reverse=(not rev if inverted else rev))
        checks=[model(points,False)==points[::-1],model(points,True)==points]
        tied=[(3,1),(1,1),(2,2)]
        prose=[model(tied,False)==[(2,2),(1,1),(3,1)],model(tied,True)==[(3,1),(1,1),(2,2)]]
        results.append(dict(matched_ast=mirror,original_assertions=checks,prose_and_reversal=prose))
    assert [x['original_assertions'] for x in results]==[[True,True],[False,False]]
    assert [x['prose_and_reversal'] for x in results]==[[False,False],[True,True]]
    result=dict(id=t['native']['id'],finish=t['native']['finish_reason'],answer_sha256=hashlib.sha256(ans.encode()).hexdigest(),grade='Two explicitly conditional correct options',variants=results,limitation='Original sample assertions do not specify tie order. The reply includes prose and two inline functions, so it is not one directly executable module.')
    (D/'audit-retry.json').write_text(json.dumps(result,indent=2)+'\n')
