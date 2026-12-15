"""Inspect actual scene packets with no compiler, renderer or serving-cache writes."""
from hashlib import sha256
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from moc_memory import Projection, Record
from moc_ram import RamAdmissions
from moc_scene_memory import from_store_row

STUDIO = ROOT/"docs/experiments/2026-12-12-scene-router-transfer/verified-store"


class SceneMemoryProjection(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/"store"
        shutil.copytree(STUDIO, self.path)
        self.store = RamAdmissions(self.path)
        self.row = self.store.records(include_evidence=False)[0]

    def test_known_studio_recovers_measured_nodes_role_edges_and_output_bytes(self):
        self.assertEqual(self.store.measure()["auxiliary_payload_bytes"],{})
        rec = from_store_row(self.store,self.row)
        scene = rec.scene
        self.assertEqual((len(scene["nodes"]),len(scene["edges"]),scene["bytes"]),(51,83,788))
        self.assertEqual(len(rec.program),51)
        self.assertIn("tangerine-orange ring",rec.title)
        self.assertIn(scene["id"][:8],rec.title)
        decoded = b"".join(bytes.fromhex(n["hex"]) for n in scene["nodes"])
        self.assertEqual(len(decoded)+10,scene["bytes"])
        self.assertEqual(scene["nodes"][0]["packed_offset"],6)
        self.assertTrue(all(n["encoded_bytes"]==len(bytes.fromhex(n["hex"])) for n in scene["nodes"]))
        self.assertEqual(scene["nodes"][scene["scene_id"]]["primitive"],"Scene")
        self.assertEqual(scene["nodes"][scene["camera_id"]]["primitive"],"PerspectiveCamera")
        self.assertEqual(scene["nodes"][scene["output"]]["family"],"return")
        d=Projection([rec])
        incoming={(e["from"],e["role"]) for e in scene["edges"] if e["to"]==scene["output"]}
        self.assertIn((scene["scene_id"],"scene"),incoming)
        self.assertIn((scene["camera_id"],"camera"),incoming)
        for e in scene["edges"]:
            self.assertIn((f"{rec.key}/{e['from']}",f"{rec.key}/{e['to']}",
                           e["role"].replace("_"," ").capitalize()),d.edges)
        self.assertEqual(len(d.nodes),53)
        self.assertEqual(len(d.edges),85)
        self.assertEqual(d.dendrites,{})
        ring=next(p for p in scene["ports"] if p.get("noun")=="ring")
        self.assertEqual((ring["material_id"],ring["color"]),(16,0xff8a2a))
        self.assertIn((f"{rec.key}/16",f"{rec.key}/{ring['mesh_id']}","Material"),d.edges)
        self.assertEqual(self.store.measure()["auxiliary_payload_bytes"],{})

    def test_compact_overview_keeps_scene_identity_and_skips_local_node_namespace(self):
        rec = from_store_row(self.store,self.row)
        compact = Projection([rec],compact_scenes=True)
        self.assertEqual(set(compact.nodes),{"domain:scene_generation",rec.key})
        self.assertIs(compact.nodes[rec.key].record,rec)
        self.assertEqual(compact.edges,[("domain:scene_generation",rec.key,"Groups by domain")])
        with self.assertRaisesRegex(ValueError,"Duplicate admission"):
            Projection([rec,rec])

    def test_duplicate_payload_reference_cannot_impersonate_second_contract(self):
        from copy import deepcopy
        other=deepcopy(self.row)
        other["contract"]["source_context"]=sha256(b"a different subject").hexdigest()
        one, two = (from_store_row(self.store,row) for row in (self.row,other))
        self.assertNotEqual(one.key,two.key)
        self.assertEqual(one.scene["id"],two.scene["id"])
        self.assertIn("differs",two.scene["error"])
        d=Projection([one,two])
        self.assertIn(f"{one.key}/16",d.nodes)
        self.assertFalse(any(k.startswith(two.key+"/") for k in d.nodes))

    def test_fixed_scene_reveals_the_compiled_nodes_and_binding_in_memory(self):
        from moc_scene_bridge import scene_modules
        from moc_scene_memory_view import inspect_scene
        from unittest.mock import MagicMock
        api = scene_modules()
        _, _, program = api.decode((self.path/api.FOLDER/(self.row["program"][1]+".bin")).read_bytes())
        prompt = "Render the studio still life."
        binding = api.scene_binding.learn(prompt, api.material_meshes(program))
        saved = api.save(self.store,prompt,1024,768,binding,program,{})
        row = next(r for r in self.store.records(include_evidence=False) if r["program"][1] == saved["graph_id"])
        rec = from_store_row(self.store,row)
        self.assertTrue(rec.scene["fixed_composition"])
        projection = Projection([rec])
        host = MagicMock()
        inspect_scene(host, projection.nodes[rec.key])
        fields = dict(host.write.call_args_list[0].args[1])
        self.assertIn("51 nodes",fields["Construction graph"])
        self.assertIn("Original prompt and canvas size",fields["Binding"])

    def test_same_numerical_program_under_two_verified_markers_has_separate_node_ids(self):
        from moc_scene_bridge import scene_modules
        api=scene_modules()
        first_key=self.row["program"][1]
        blob=(self.path/api.FOLDER/(first_key+".bin")).read_bytes()
        _,binding,program=api.decode(blob)
        # Different input contracts can legitimately point to identical ASG1 instructions.
        another=api.save(self.store,"a separate confirmed source phrasing",1024,768,binding,program,{})
        records=[from_store_row(self.store,r) for r in self.store.records(include_evidence=False)]
        self.assertEqual(len({r.title for r in records}),2)
        self.assertEqual({r.scene["id"] for r in records},{first_key,another["graph_id"]})
        d=Projection(records)
        for rec in records:
            self.assertEqual(d.nodes[f"{rec.key}/16"].record.key,rec.key)
            self.assertEqual(d.nodes[f"{rec.key}/16"].title,"ring · MeshStandardMaterial")
        for left,right,_ in d.edges:
            if "/" in left and "/" in right:
                self.assertEqual(left.split("/")[0],right.split("/")[0])
        self.assertEqual(d.dendrites,{})

    def test_missing_tampered_and_symlinked_payload_isolate_one_procedure(self):
        key=self.row["program"][1]
        target=self.path/"scene-pathways-v1"/(key+".bin")
        outside=self.path/"other.bin"
        target.rename(outside)
        def rejected():
            invalid=from_store_row(self.store,self.row)
            self.assertIn("error",invalid.scene)
            ordinary=Record({"domain":"calendar","operation":"example"},["known"],{})
            proj=Projection([invalid,ordinary])
            self.assertIn(f"{ordinary.key}/0",proj.nodes)
            self.assertFalse(any(k.startswith(invalid.key+"/") for k in proj.nodes))
        rejected()
        target.symlink_to(outside)
        rejected()
        target.unlink()
        target.write_bytes(outside.read_bytes()[:-1])
        rejected()

    def test_ordinary_paths_still_project_their_original_operators(self):
        row={"contract":{"domain":"calendar","operation":"known"},"program":["a","b"],"provenance":{}}
        rec=from_store_row(self.store,row)
        self.assertIsNone(rec.scene)
        self.assertEqual(Projection([rec]).edges[-1],(rec.key+"/0",rec.key+"/1","Next step"))
