"""Import the previous verified lecturer's raw packets into the persistent guard-language cache."""
from hashlib import sha256
import json
from pathlib import Path
import sys
here=Path(__file__).resolve().parent;root=here.parents[3]
sys.path.insert(0,str(root/'scripts'))
from moc_connected_teacher import teacher_configuration
from moc_router_cycle import _lock, _save
identity=teacher_configuration()
key=sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
src=here.parent.parent/'2026-12-13-count-scope/guard-language'
dst=Path.home()/'.local/state/anpm/pathways/count-scope-evidence/guard-language-v3'/key
dst.mkdir(exist_ok=True,parents=True)
restored=[]
with _lock(dst/'phrase-qualification.lock'):
    for file in sorted(src.rglob('*.json')):
        obj=json.loads(file.read_bytes())
        if not isinstance(obj,dict) or 'native' not in obj:continue
        assert obj['native']['teacher_identity']==identity and obj['native']['finish_reason']=='eos'
        relative=file.relative_to(src)
        path=dst/relative
        path.parent.mkdir(parents=True,exist_ok=True)
        if path.exists():
            assert json.loads(path.read_bytes())==obj
        else:
            _save(path,obj)
        restored.append(dict(path=str(relative),teacher_id=obj['native']['id']))
_save(here/'reused-previous-teacher-receipts.json',dict(identity=identity,restored=restored))
print('Reused verified raw receipts',len(restored))
