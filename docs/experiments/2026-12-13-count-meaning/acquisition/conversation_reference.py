"""Inspect the co-reference interpretation a user receives from the ordinary, bypassed teacher."""
import os,sys,json
from pathlib import Path
d=Path(__file__).resolve().parent
sys.path.insert(0,str(d.parents[3]/'scripts'))
from moc_client import native_control,clock_value
from moc_ram_guard import require_headroom
from inkling import save_report
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
cases=json.loads((d/'role-witness.json').read_bytes())
out=[]
for r in cases:
    require_headroom()
    task=r['prompt']+' Explain which decisions completely specify the requested output. If information is missing, say what it is.'
    t=native_control(task,clock_value(None),general_text=True)
    out.append(dict(case=r['case'],prompt=task,teacher=t))
    save_report(d/'reference-conversation.json',out)
    print(r['case'],t['answer'],flush=True)
