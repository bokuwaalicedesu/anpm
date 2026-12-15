"""Measure scene payloads at process start and after loading both persisted scene graphs."""
from pathlib import Path
import sys,json
from tempfile import TemporaryDirectory
from shutil import copyfile,copytree

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT/'scripts'),str(ROOT/'research/scene-renderer')]
from moc_admission import ram_admission_store
from moc_ram import RamAdmissions
from scene_pathways import lookup, FOLDER

def capture(store, prompt=None):
    if prompt:
        graph, _ = lookup(store,prompt,1024,768)
        assert graph is not None
    m = store.measure(scene_disk=True)
    keys = ('resident_bytes','resident_records','checkpoint_records','entry_budget_used_bytes','budget_bytes',
            'scene_checkpoint_bytes','scene_checkpoint_files','auxiliary_payload_bytes','breakdown')
    return {k:m[k] for k in keys}

if __name__=='__main__':
    personal=ram_admission_store()
    p=json.loads((HERE.parent/'2026-12-12-scene-rendering/prompts.json').read_text())
    with TemporaryDirectory() as tmp:
        d=Path(tmp)
        for f in personal.path.glob('*.apm'):
            copyfile(f,d/f.name)
        copytree(personal.path/FOLDER,d/FOLDER)
        s=RamAdmissions(d)
        rows={'cold':capture(s),'studio':capture(s,p['studio']),'both':capture(s,p['island']),
              'changed_inputs':capture(s,p['studio'].replace('cobalt-blue sphere','red sphere')),
              'zero_budget':capture(RamAdmissions(d,budget_bytes=0),p['studio'])}
    print(json.dumps(rows,indent=2))
