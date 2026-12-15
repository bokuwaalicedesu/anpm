"""Obtain the teacher's ordinary worked answer and extract a single monetary conclusion."""
from pathlib import Path
from fractions import Fraction
import json,re
from moc_connected_teacher import request_teacher,teacher_configuration
from moc_router_cycle import _save
from moc_ram_guard import require_headroom

def money(folder,name,question):
    file=folder/(name+'-worked.json')
    system='Solve the word problem and show the equation and arithmetic. End with a single line: Final price = <decimal amount> dollars.'
    if file.exists():
        row=json.loads(file.read_bytes())
        if (row['instruction'],row['prompt'])!=(system,question):raise ValueError('Mismatched saved case')
        out=row['native']
    else:
        require_headroom()
        out=request_teacher([{'role':'system','content':system},{'role':'user','content':question}],max_tokens=1800)
        _save(file,dict(instruction=system,prompt=question,native=out))
    if out.get('teacher_identity')!=teacher_configuration():return out.get('id'),None
    if out.get('finish_reason')!='eos':
        retry=file.with_name(name+'-targeted.json')
        direct=('First identify which item the final sentence asks about. Use its stated unit price if supplied, '
                'or solve for it from the stated total. Express the monetary conclusion exactly. '
                'End on one line: Final price = <decimal amount> dollars.')
        if retry.is_file():
            record=json.loads(retry.read_bytes())
            if (record['prompt'],record['instruction'])!=(question,direct):raise ValueError('Changed retry question')
            out=record['native']
        else:
            require_headroom()
            out=request_teacher([{'role':'system','content':direct},{'role':'user','content':question}],max_tokens=2400)
            _save(retry,dict(instruction=direct,prompt=question,native=out))
        if out.get('finish_reason')!='eos' or out.get('teacher_identity')!=teacher_configuration():return out.get('id'),None
    answer=out['answer'];a=re.sub(r'\*|\\\(|\\\)|\\\[|\\\]|\\boxed\{|\\text\{|\}', '',answer).rstrip()
    results=re.findall(r'final\s+price\s*(?:=|:|is)\s*\$?\s*(\d+(?:\.\d+)?)\s*(?:dollars?)?\s*[.!]?\s*$',a,re.I)
    if len(results)!=1:return out['id'],None
    cents=Fraction(results[0])*100
    return out['id'],int(cents) if cents.denominator==1 else None
