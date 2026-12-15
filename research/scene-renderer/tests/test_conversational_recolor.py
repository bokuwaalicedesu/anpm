import json
from pathlib import Path
import sys
import tempfile
import unittest

MOD=Path(__file__).resolve().parents[1]
ROOT=MOD.parents[1]
sys.path[:0]=[str(MOD),str(ROOT/'scripts')]
from moc_admission import ram_admission_store
from moc_scene_edit_intent import is_edit_request
from scene_edit_learning import _induce, _lineage, _rows, _select, teach
from scene_program import compile_scene
from scene_revision import parse_edit, load_parent

STUDY=ROOT/'docs/experiments/2026-12-13-conversational-recolor'


class SceneRevisions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.red=(STUDY/'lessons/red/scene.mjs').read_text()
        cls.green=(STUDY/'lessons/green/scene.mjs').read_text()
        cls.program=compile_scene(cls.red)
        cls.sources=[_rows(cls.program),_rows(compile_scene(cls.green))]

    def test_independent_geometry_prediction_and_same_lineage_exclusion(self):
        first, second=self.sources
        target=next(r for r in first if r['object']=='house')
        selector=_induce(first,target)
        self.assertEqual(_select(second,selector)['object'],'body')
        changed=compile_scene(self.red.replace("0xc0392b","0x2419fc").replace('house','shape'))
        self.assertEqual(_lineage(first),_lineage(_rows(changed)))
        self.assertNotEqual(_lineage(first),_lineage(second))

    def test_tied_primary_mesh_cannot_be_chosen(self):
        first,_=self.sources
        target=next(r for r in first if r['object']=='house')
        selector=_induce(first,target)
        self.assertIsNone(_select([*first,dict(target,mesh_id=99)],selector))

    def test_shared_paint_with_other_objects_cannot_be_learned(self):
        source=self.red.replace("const house = new THREE.Mesh(", "const paint = new THREE.MeshLambertMaterial({ color: 0xc0392b });\n  const house = new THREE.Mesh(")
        source=source.replace("new THREE.MeshLambertMaterial({ color: 0xc0392b })\n  );", "paint\n  );")
        source=source.replace("new THREE.MeshLambertMaterial({ color: 0x3e2723 })", "paint")
        program=compile_scene(source)
        target=next(r for r in _rows(program) if r['object']=='house')
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/'scene.mjs').write_text(source)
            store=ram_admission_store(folder/'store')
            receipts=json.loads((STUDY/'lessons/red/learning.json').read_text())['scene_connection']['teacher_calls']
            votes=[dict(r,answer=s) for r,s in zip(receipts,(f"M{target['mesh_id']}",'0xc0392b'))]
            result=teach(store,'Generate a red house',folder,program,{},'software',
                         render=lambda *a:self.fail('A shared paint passed the ownership guard'),
                         receipt={'teacher_request_id':'fixture'},observe=lambda *a:votes)
            self.assertEqual(result['decision'],'withheld')
            self.assertIn("shared",result['reason'])

    def test_context_guards_and_text_routing(self):
        self.assertEqual(parse_edit('Please make it blue!', 'house'),255)
        self.assertEqual(parse_edit('paint this house #123456','house'),0x123456)
        for q in ('make it blue and add a door','paint the roof blue','make both blue'):
            self.assertTrue(is_edit_request(q))
            with self.assertRaises(ValueError):
                parse_edit(q,'house')
        for q in ('make it more concise','generate a red house','what is RAM?'):
            self.assertFalse(is_edit_request(q))

    def test_missing_or_tampered_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            s=ram_admission_store(p/'store')
            with self.assertRaisesRegex(ValueError,'Which image'):
                load_parent(None,'session',s,1024,768)
            (p/'inference.json').write_text(json.dumps({'scene_revision':{'conversation_id':'foreign'}}))
            with self.assertRaisesRegex(ValueError,'matching parent'):
                load_parent(p,'session',s,1024,768)
            (p/'inference.json').write_text(json.dumps({'scene_revision':{'conversation_id':'session','schema':1,'revision_id':'abc'}}))
            with self.assertRaisesRegex(ValueError,'integrity'):
                load_parent(p,'session',s,1024,768)

    def test_disagreement_cannot_admit_or_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=ram_admission_store(Path(tmp)/'store')
            folder=STUDY/'lessons/red'
            wrong=[dict(ob,answer=answer) for ob,answer in zip(
                json.loads((folder/'learning.json').read_text())['scene_connection']['teacher_calls'],
                ('M14','0x7b241c'))]
            no_render=lambda *a: self.fail('a contradictory source intervention cannot render')
            result=teach(store,'Generate a red house',folder,self.program,{},'software',
                         render=no_render,receipt={'teacher_request_id':'fixture'},observe=lambda *a:wrong)
            self.assertEqual(result['decision'],'withheld')
            self.assertFalse(result['checks']['target'])
