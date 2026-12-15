from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest

MOD=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(MOD))
import generate
from moc_admission import ram_admission_store
from scene_binding import learn
from scene_pathways import save
from scene_program import compile_scene,emit_scene,material_meshes
from scene_revision import restated_material,set_revision

SOURCE=MOD.parents[1]/"docs/experiments/2026-12-12-scene-rendering/studio-inkling-only"


class RestatedMaterialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prompt=(SOURCE/"prompt.txt").read_text()
        cls.program=compile_scene((SOURCE/"scene.mjs").read_text())
        cls.descriptor=learn(cls.prompt,material_meshes(cls.program))
        cls.sphere=next(p["material_id"] for p in cls.descriptor["ports"] if p["noun"]=="sphere")

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.store=ram_admission_store(self.root/"store")
        self.graph=save(self.store,self.prompt,1024,768,self.descriptor,self.program,{"source":"test"})
        self.parent=self.root/"parent"
        self.parent.mkdir()
        original=MOD.parents[1]/"docs/experiments/2026-12-13-ring-color-followup/assets/orange/scene.png"
        (self.parent/"scene.png").write_bytes(original.read_bytes())
        self.overrides={self.sphere:0xff0000}
        module=emit_scene(self.program,self.overrides).encode()
        (self.parent/"scene.mjs").write_bytes(module)
        result=dict(width=1024,height=768,request_id="test",module_sha256=sha256(module).hexdigest())
        set_revision(self.parent,result,"chat",self.graph["graph_id"],sha256(self.program).hexdigest(),
                     [dict(material_id=self.sphere,rgb=0xff0000)],None)
        generate.write_json(self.parent/"inference.json",result)
        self.prompt=self.prompt.replace("cobalt-blue sphere","red sphere")

    def test_real_bound_port_and_prior_edit(self):
        graph,_,values,evidence=restated_material(self.store,self.prompt.replace('tangerine-orange ring','blue ring'),
                                                  1024,768,self.parent,"chat")
        self.assertEqual(graph,self.graph["graph_id"])
        self.assertEqual(values[self.sphere],0xff0000)
        self.assertEqual([p["noun"] for p in evidence["changed_ports"]],["ring"])
        self.assertEqual(evidence["changed_ports"][0]["after_rgb"],255)

    def test_session_canvas_nonmaterial_and_integrity_guards(self):
        args=(self.store,self.prompt,1024,768,self.parent)
        self.assertIsNone(restated_material(*args,"unrelated"))
        self.assertIsNone(restated_material(self.store,self.prompt,512,768,self.parent,"chat"))
        for q in (self.prompt+" but only if it rains",self.prompt.replace("upright","sideways"),
                  self.prompt.replace("a studio","a different studio"),self.prompt.replace("red sphere","not a red sphere")):
            self.assertIsNone(restated_material(self.store,q,1024,768,self.parent,"chat"))
        (self.parent/"scene.mjs").write_text("changed")
        self.assertIsNone(restated_material(*args,"chat"))
