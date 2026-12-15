"""Inspect routing on the seven inference rows without access to a teacher or second scene."""
from pathlib import Path
import argparse
import hashlib
import json
import sys
from tempfile import TemporaryDirectory
from shutil import copytree
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / '2026-12-12-scene-pathways'
MOD = HERE.parents[2] / 'research/scene-renderer'
sys.path.insert(0,str(MOD))
import generate
from scene_pathways import records
from moc_admission import ram_admission_store
HASH = '578fbf1df553dc3ba2c5d0ec7c78e913a264453f4691b247f09b328af1611c85'

if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('--out',type=Path,required=True)
    args = cli.parse_args()
    if args.out.exists():
        raise SystemExit('Use a new result path.')
    panel_data = (OLD/'panel.json').read_bytes()
    assert hashlib.sha256(panel_data).hexdigest() == HASH
    cases = json.loads(panel_data)['cases'][1:]
    with TemporaryDirectory() as temp:
        copy = Path(temp)/'store'
        copytree(OLD/'measurements/store',copy)
        store = ram_admission_store(copy)
        keys = [item[0] for item in records(store)]
        assert keys == [json.loads((OLD/'runs/cold/learning.json').read_text())['graph_id']]
        rows = []
        with patch('moc_client.native_control',side_effect=AssertionError('Unexpected teacher call')):
            for case in cases:
                out = Path(temp) / case['id']
                data = generate.generate(case['prompt'],'anpm-only',out,1024,768,copy)
                graph = data.get('scene',{})
                rows.append(dict(id=case['id'],expected=case['expected'],route=data['route'],
                                 scene_id=graph.get('graph_id'),binding=graph.get('binding_evidence'),
                                 overrides=graph.get('overrides'),generation_ms=data['wall_ms'],
                                 teacher_positions=[data['prompt_positions'],data['decode_positions']]))
        args.out.write_text(json.dumps(dict(router_sha256=hashlib.sha256((MOD/'scene_binding.py').read_bytes()).hexdigest(),
            panel_sha256=HASH,study='seven post-admission requests; no render',graph_ids=keys,rows=rows),indent=2)+'\n')
        print([(row['id'], row['route']) for row in rows])
