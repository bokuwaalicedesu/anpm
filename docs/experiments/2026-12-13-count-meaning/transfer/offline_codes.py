from pathlib import Path
from unittest.mock import patch
import time,json,statistics,os
from moc_admission import ram_admission_store
from moc_router_cycle import _save
from moc_client import ask_moc

def main():
    here=Path(__file__).parent
    cases=json.loads((here/'code-exercises.json').read_bytes())
    st=ram_admission_store();out=[]
    class Offline(Exception):pass
    with patch.dict(os.environ,{'ANPM_ROUTER_TEACHING':'manual'}),patch('moc_client.native_control',side_effect=Offline('teacher disconnected')) as teacher:
        for kind,examples in cases.items():
            if kind not in ('positive','boundary'):continue
            for i,row in enumerate(examples):
                text=row if isinstance(row,str) else row[0]
                answer=None;receipt={};times=[]
                n=teacher.call_count
                for _ in range(5):
                    start=time.perf_counter_ns()
                    try:
                        v=ask_moc(text,grounded=True,save=False,admissions_path=st)
                        answer=v['answer'];receipt=v.get('router_binding') or {}
                    except Offline:pass
                    times.append((time.perf_counter_ns()-start)/1e6)
                expected=str(row[1]**row[2]) if kind=='positive' else None
                out.append(dict(kind=kind,id=i+1,prompt=text,expected=expected,answer=answer,correct=answer==expected,teacher_call_attempts=teacher.call_count-n,
                                route=receipt.get('kind'),wall_ms=times))
    _save(here/'credential-offline.json',out)
    for k in ('positive','boundary'):
        rows=[r for r in out if r['kind']==k]
        print(k,sum(r['correct'] for r in rows),len(rows),'median',statistics.median(x for r in rows for x in r['wall_ms']))
        for r in rows:
            if not r['correct']:print(r)
if __name__=='__main__':main()
