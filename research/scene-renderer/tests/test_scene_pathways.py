"""Exercise admission boundaries independently of a saved PNG, default inference and scene text."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

MOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MOD))
import generate
from moc_admission import ram_admission_store
from moc_client import ask_moc
from scene_binding import learn
from scene_pathways import decode, lookup, packed, save
from scene_program import compile_scene, material_meshes

ARCHIVE = MOD.parents[1]/"docs/experiments/2026-12-12-scene-rendering/studio-inkling-only"


class SceneAdmissions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prompt = (ARCHIVE/'prompt.txt').read_text()
        cls.program = compile_scene((ARCHIVE/'scene.mjs').read_text())
        cls.binding = learn(cls.prompt, material_meshes(cls.program))
        cls.receipt = json.loads((ARCHIVE/'inference.json').read_text())
        cls.report = json.loads((ARCHIVE/'renderer.json').read_text())

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.store = ram_admission_store(self.dir/'store')

    def test_committed_record_needed_for_a_hit(self):
        record = packed(self.prompt,1024,768,self.binding,self.program)
        from scene_pathways import digest
        d = self.store.path/'scene-pathways-v1'
        d.mkdir(parents=True)
        (d/(digest(record)+'.bin')).write_bytes(record)
        self.assertIsNone(lookup(self.store,self.prompt,1024,768)[0])
        proof = save(self.store,self.prompt,1024,768,self.binding,self.program,{"source":"test"})
        hit, _ = lookup(self.store,self.prompt.replace('cobalt-blue sphere','green sphere'),1024,768)
        self.assertEqual(len(hit['overrides']),1)
        self.assertEqual(hit['graph_id'],proof['graph_id'])
        self.assertIsNone(lookup(self.store,self.prompt,768,1024)[0])
        self.assertEqual(decode(record)[2],self.program)

    def test_incompatible_duplicate_cannot_accumulate_unreferenced_operands(self):
        save(self.store,self.prompt,1024,768,self.binding,self.program,{"source":"test"})
        different = compile_scene((ARCHIVE/'scene.mjs').read_text().replace("3.2, 2.4, 6.4","4.2, 2.4, 6.4"))
        with self.assertRaisesRegex(ValueError, "already occupies"):
            save(self.store,self.prompt,1024,768,self.binding,different,{"source":"test"})
        self.assertEqual(len(list((self.store.path/"scene-pathways-v1").glob("*.bin"))),1)

    def test_unfinished_or_different_pixels_do_not_teach(self):
        target = self.dir/'result'
        target.mkdir()
        for file in ('scene.mjs','scene.png'):
            (target/file).write_bytes((ARCHIVE/file).read_bytes())
        result = generate.qualify(self.prompt,target,self.store,dict(self.receipt,finish_reason='limit'),
                                  self.report,'software')
        self.assertEqual(result['decision'],'withheld')
        def changed_pixels(src,folder,*args):
            (folder/'scene.png').write_bytes(b'different pixels')
            return self.report
        with patch.object(generate,'render_file',side_effect=changed_pixels):
            result = generate.qualify(self.prompt,target,self.store,self.receipt,self.report,'software')
        self.assertEqual(result['decision'],'withheld')
        self.assertEqual(self.store.measure()['checkpoint_records'],0)

    def test_anpm_only_miss_never_calls_teacher_or_renderer(self):
        with patch('moc_client.native_control',side_effect=AssertionError('unexpected teacher')), \
             patch.object(generate,'render_file',side_effect=AssertionError('unexpected renderer')):
            result = generate.run_scene('Unknown topology', 'anpm-only', self.dir/'out', 1024,768,store=self.store.path)
        self.assertEqual((result['status'],result['prompt_positions'],result['decode_positions']),('deferred',0,0))
        self.assertFalse((self.dir/'out/scene.png').exists())

    def test_explicit_route_requires_matching_prompt_and_geometry(self):
        with self.assertRaises(ValueError):
            ask_moc('what day is today?',save=False,admissions_path=self.store,
                    scene_spec=('unrelated scene',1024,768,True))
