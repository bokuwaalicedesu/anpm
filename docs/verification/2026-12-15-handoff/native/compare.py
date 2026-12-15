"""Run under unshare -Urn from checkout, using the project Python and PYTHONPATH=scripts."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path.cwd().resolve()
OUT = Path(__file__).resolve().parent
BUILD = Path.home() / '.cache/anpm' / hashlib.sha256(str(ROOT).encode()).hexdigest()[:12] / 'build-Release'
SOURCE = Path.home() / '.local/state/anpm/pathways'
FIXED = '2026-12-31T15:30:00+00:00'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checkpoint_manifest(path):
    return {str(p.relative_to(path)): digest(p) for pattern in ('*.apm','context-links/*.acl') for p in sorted(path.glob(pattern))}


def concise(data):
    return {key:data.get(key) for key in ('route','answer','reason','admission','skill','prompt_rows','decode_rows')} | {
        'bindings':data.get('bindings'), 'stages':[
            [s.get('name'),s.get('status')] for s in data.get('stages',[])
        ]}


def main():
    assert socket.if_nameindex() == [(1,'lo')], 'Expected disconnected network namespace'
    target = json.loads((ROOT/'docs/experiments/2026-12-14-race-wording/evaluation/target.json').read_bytes())
    prompts = [(row['id'],row['prompt']) for row in target]
    fresh = json.loads((ROOT/'benchmarks/moc-task-compounds-v1.json').read_bytes())['fresh']
    prompts += [
        ('calendar','What day is tomorrow?'),('factoring','Factor 6x + 9.'),
        ('temperature-short','Convert 100 C to F.'),('temperature-full','Convert 175 Celsius to Fahrenheit.'),
        ('temperature-show','Convert -12.5 °C to °F and show your work.'),
        ('temperature-study',next(r['prompt'] for r in fresh if r['id']=='fresh-06')),
        ('temperature-reverse','What is 1 Fahrenheit in Celsius?'),
        ('inventory','If I have 8 apples and give 3 to a friend, how many apples do I have left?'),
        ('arithmetic','7 + 8'),('percent','What is the remaining volume after 200 litres loses 10%?'),
        ('unlearned','Estimate the speed of a field mouse wearing boots.'),
    ]
    with TemporaryDirectory() as tmp:
        state=Path(tmp)/'state'
        os.environ.update(XDG_STATE_HOME=str(state), ANPM_AUTO_SLEEP='off', ANPM_ROUTER_TEACHING='off', ANPM_SLEEP_GENERATIONS='off')
        npath=shutil.copytree(SOURCE,Path(tmp)/'native')
        ppath=shutil.copytree(SOURCE,Path(tmp)/'desktop')
        original=checkpoint_manifest(SOURCE)
        assert checkpoint_manifest(npath)==original==checkpoint_manifest(ppath)
        from moc_client import ask_moc, TEACHER_BLOCKED
        from moc_ram import RamAdmissions
        import moc_temperature
        from moc_context_links import contract_id
        from moc_conversation import InventoryConversation
        TEACHER_BLOCKED.set(True)
        store=RamAdmissions(ppath)
        report={'git':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),'binary_sha256':digest(BUILD/'anpm-serve'),'clock':FIXED,'rows':{}}
        for label,prompt in prompts:
            args=[str(BUILD/'anpm-serve'),'--store',str(npath),'--offline','--grounded','--reference',FIXED,'--zone','Asia/Tokyo','--json','--prompt',prompt]
            proc=subprocess.run(args,capture_output=True,text=True,env=os.environ|{'ANPM_CHECKPOINT_DIR':str(npath)},timeout=15)
            native=concise(json.loads(proc.stdout)) if proc.stdout else {'error':proc.stderr.strip()}
            os.environ['ANPM_CHECKPOINT_DIR']=str(ppath)
            pycalls=set()
            def profile(frame,event,arg):
                if event=='call' and frame.f_code.co_filename.startswith(str(ROOT/'scripts')+'/'):
                    pycalls.add(Path(frame.f_code.co_filename).stem+'.'+frame.f_code.co_name)
            sys.setprofile(profile)
            try:
                desktop=concise(ask_moc(prompt,instant=FIXED,admissions_path=store,grounded=True,save=False,conversation=InventoryConversation()))
            except RuntimeError as exc:
                desktop={'error':str(exc)}
            finally:
                sys.setprofile(None)
            row={'prompt':prompt,'native_exit':proc.returncode,'native':native,'desktop':desktop,'executed_python_calls':sorted(pycalls)}
            if label.startswith('temperature'):
                binding=moc_temperature.bind(prompt)
                key=moc_temperature.contract(binding) if binding else None
                row['temperature_probe']={'binding':binding,'requested_contract':key,'digest':contract_id(key) if key else None,'present_in_store':store.lookup_execution(key) is not None if key else False}
            report['rows'][label]=row
            print(label, native.get('route',native.get('error')), str(native.get('answer'))[:90], desktop.get('route',desktop.get('error')), str(desktop.get('answer'))[:90], flush=True)
        report['unchanged']={s:checkpoint_manifest(p)==original for s,p in [('source',SOURCE),('native_copy',npath),('desktop_copy',ppath)]}
        assert all(report['unchanged'].values())
        report['record_count']=len(list(npath.glob('*.apm')))
        report['link_count']=len(list((npath/'context-links').glob('*.acl')))
        report['stored_temperature_contracts']=[r.get('contract') for r in store.records(include_evidence=False) if 'temperature' in str(r.get('contract',{})).lower()]
        (OUT/'native-desktop-comparison.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':
    main()
