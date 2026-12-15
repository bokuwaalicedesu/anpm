"""Recover native receipts via ordinary admission. Qualify in a staging store before promotion."""
from pathlib import Path
import hashlib,json,os,sys,shutil,tempfile
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[4]
sys.path.insert(0,str(ROOT/'research/scene-renderer'))
from generate import qualify,render_file,write_json,run_scene
from moc_admission import ram_admission_store
from moc_client import TEACHER_BLOCKED
from scene_program import compile_scene,emit_scene,material_meshes
from scene_pathways import records
from scene_edit_learning import subject
TEACHER_BLOCKED.set(True)
os.environ.update(ANPM_ROUTER_TEACHING='manual',ANPM_AUTO_SLEEP='off',ANPM_TEACHER_ADAPTER='disconnected')
live='--live' in sys.argv
output=HERE/('live' if live else 'evidence')
output.mkdir(exist_ok=False)
path=Path.home()/'.local/state/anpm/pathways' if live else Path.home()/'.cache/anpm/study/2026-12-13-count-scope/scenes'
if not live: path.mkdir(parents=True,exist_ok=False)
store=ram_admission_store(path)
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def norequest(*args,**kwargs): raise AssertionError('Unexpected new teacher request')
seen={}
results=[]
for f in sorted(HERE.glob('island-*/scene.mjs')):
    a=f.parent; prompt=(a/'prompt.txt').read_text(); old=json.loads((a/'inference.json').read_bytes()); report=json.loads((a/'renderer.json').read_bytes())
    assert subject(prompt) is None
    if live:
        proof=json.loads((HERE/'evidence'/a.name/'learning.json').read_bytes())
        assert proof['decision']=='admitted'
    dst=output/a.name; dst.mkdir()
    for name in ('scene.mjs','scene.png'): shutil.copyfile(a/name,dst/name)
    if live and prompt in seen:
        assert seen[prompt]==digest(f)
        results.append(dict(run=a.name,promoted=False,reason='Same request and identical payload already recovered',teacher_id=old['teacher_request_id'])); continue
    read=qualify(prompt,dst,store,old,report,'software',observe_link=norequest)
    results.append(dict(run=a.name,teacher_id=old['teacher_request_id'],decision=read))
    write_json(output/'summary.json',results)
    assert read['decision']=='admitted', read
    seen[prompt]=digest(f)
    trace=run_scene(prompt,'anpm-only',dst/'repeat',1024,768,'software',store=path)
    assert trace['route']=='ANPM only' and trace['decode_positions']==0 and digest(dst/'repeat'/'scene.png')==digest(dst/'scene.png'),trace
    results[-1].update(offline_route=trace['route'],offline_ms=trace['wall_ms'],teacher_positions=trace['prompt_positions']+trace['decode_positions'],repeat_png_sha=digest(dst/'repeat'/'scene.png'))
    write_json(output/'summary.json',results)
if not live:
    a=HERE/'island-2'; source=(a/'scene.mjs').read_text()
    old='0x3f6f5a'; target=0xae3153
    assert source.count(old)==1
    graph=compile_scene(source)
    mid,={n['material_id'] for n in material_meshes(graph) if n['color']==int(old,16)}
    checks=[]
    for key,js in [('changed-original',source.replace(old,hex(target))),('changed-graph',emit_scene(graph,{mid:target}))]:
        out=output/key;out.mkdir();f=out/'scene.mjs';f.write_text(js)
        rep=render_file(f,out,1024,768,'software')
        checks.append(dict(key=key,material=mid,png=digest(out/'scene.png'),backend=rep['backend'],pixel=rep.get('pixels')))
    assert checks[0]['png']==checks[1]['png']!=digest(a/'scene.png')
    with tempfile.TemporaryDirectory() as temp:
        tmp=Path(temp); invalid=qualify((a/'prompt.txt').read_text(),tmp,store,json.loads((a/'inference.json').read_bytes()),{'ok':False,'status':'failed'},'software')
        assert invalid['decision']=='withheld' and 'successful render' in invalid['reason']
    write_json(output/'change.json',dict(changed=checks,original=digest(a/'scene.png'),invalid=invalid))
write_json(output/'summary.json',results)
print([(r['run'],r.get('offline_route'),r.get('offline_ms')) for r in results],flush=True)
