"""Run frozen scene or text panels on isolated snapshots through the actual request harness."""
import json
import sys
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
STUDY = HERE.parent
sys.path[:0] = [str(ROOT/'research/scene-renderer'),str(ROOT/'scripts')]
from generate import generate,render_file
from moc_client import ask_moc
from moc_admission import ram_admission_store

def read(path):
    return json.loads(path.read_bytes())

def write(path, obj):
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n')

def check_freeze():
    for entry in (HERE/'frozen.sha256').read_text().splitlines():
        checksum,name=entry.split()
        assert sha256((HERE/name).read_bytes()).hexdigest()==checksum, name

def scene(arm):
    data=read(HERE/'panel.json')
    seed=read(STUDY/'runs/seed/learning.json')
    out=STUDY/'runs'/('scene-'+arm)
    out.mkdir(exist_ok=False)
    rows=[]
    for name,prompt,expected,*colors in data['cases']:
        case=out/name
        r=generate(prompt,'anpm-only',case,1024,768,store=Path(sys.argv[3]),max_tokens=1728)
        actual='local' if r['engine_route']=='moc' else 'defer' if r['engine_route']=='deferred' else 'error'
        row={'case':name,'expected':expected,'actual':actual,'colors':colors,'graph':(r.get('scene') or {}).get('graph_id'),'ms':r['wall_ms'],
             'positions':[r['prompt_positions'],r['decode_positions']],'reason':r['reason'],'request_id':r['request_id']}
        if actual=='local':
            render_file(case/'scene.mjs',case,1024,768,'software')
            rr=read(case/'renderer.json')
            row.update(png=sha256((case/'scene.png').read_bytes()).hexdigest(),render_ms=rr['sandbox']['wall_ms'])
        row['route_correct']=(actual==expected and row['positions']==[0,0] and (expected!='local' or row['graph']==seed['graph_id']))
        rows.append(row)
        write(out/'results.json',rows)
        print(name,expected,actual,round(row['ms'],2),flush=True)

def text(arm):
    out=STUDY/'runs'/('text-'+arm)
    out.mkdir(exist_ok=False)
    rows=[]
    for name,prompt,clock,expected in read(HERE/'text-panel.json')['cases']:
        calls=[]
        def boundary(p,*args,**kw):
            calls.append(p)
            raise RuntimeError('Test instrument at foreground Inkling boundary')
        with TemporaryDirectory(prefix='anpm-language-probe-') as scratch:
            isolated=copytree(sys.argv[3],Path(scratch)/'state')
            with patch('moc_client.native_control',side_effect=boundary):
                r=ask_moc(prompt,instant=clock,default_zone='Asia/Tokyo',admissions_path=ram_admission_store(isolated),
                          grounded=True,save=False)
        skim={k:r.get(k) for k in ['route','id','variant','answer','reason','elapsed_ms','prompt_rows','decode_rows','admission','program','router_lesson','router_learning','router_binding','router_teaching']}
        rows.append({'case':name,'expected':expected,'teacher_attempts':len(calls),'run':skim})
        print(name,skim['route'],skim['answer'],flush=True)
        write(out/'results.json',rows)

if __name__=='__main__':
    check_freeze()
    {'scene':scene,'text':text}[sys.argv[1]](sys.argv[2])
