"""Scene operands, verified marker recovery and the common ANPM resident budget."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BASE), str(BASE.parents[1]/"scripts")]
import scene_binding
import scene_pathways as paths
from scene_program import compile_scene, material_meshes
from moc_ram import RamAdmissions


class SceneMemoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = BASE.parents[1]/"docs/experiments/2026-12-12-scene-rendering/studio-anpm-enabled"
        cls.prompt = (fixture/"prompt.txt").read_text()
        cls.program = compile_scene((fixture/"scene.mjs").read_text())
        cls.binding = scene_binding.learn(cls.prompt,material_meshes(cls.program))
        cls.edited = cls.prompt.replace("tangerine-orange","green")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = RamAdmissions(self.temp.name)
        self.question = {"domain":"qa","operation":"question"}
        self.store.admit(self.question,["verified_example"],{"source":"unit fixture"})
        self.saved = paths.save(self.store,self.prompt,1024,768,self.binding,self.program,{})

    def test_memory_snapshot_counts_binary_and_index_but_does_not_hydrate_on_recovery(self):
        fresh = RamAdmissions(self.temp.name)
        before = fresh.measure(scene_disk=True)
        self.assertEqual(before["scene_checkpoint_bytes"], self.saved["packed_bytes"])
        self.assertEqual(before["scene_checkpoint_files"], 1)
        self.assertEqual(before["auxiliary_payload_bytes"], {})
        with patch.object(paths,"_directory_keys",side_effect=AssertionError("Exact lookup scanned scenes")):
            hit,_ = paths.lookup(fresh,self.prompt,1024,768)
        self.assertEqual(hit["graph_id"],self.saved["graph_id"])
        after = fresh.measure()
        self.assertEqual(after["auxiliary_payload_bytes"]["scene_payloads"],self.saved["packed_bytes"])
        self.assertGreater(after["breakdown"]["scene_payloads"],self.saved["packed_bytes"])
        self.assertGreater(after["resident_bytes"],before["resident_bytes"])
        self.assertEqual(after["resident_bytes"],sum(after["breakdown"].values()))
        self.assertEqual(after["resident_records"],2)

    def test_paraphrase_directory_does_not_rescan_a_stable_folder(self):
        with patch.object(paths.os,"scandir",wraps=paths.os.scandir) as scan:
            first,_ = paths.lookup(self.store,self.edited,1024,768)
            second,_ = paths.lookup(self.store,self.edited,1024,768)
            self.assertEqual(first["graph_id"],second["graph_id"])
            scene_dir = self.store.path / paths.FOLDER
            self.assertEqual(sum(call.args == (scene_dir,) for call in scan.call_args_list),1)
        self.assertEqual(self.store.measure()["auxiliary_payload_bytes"]["scene_directory"],32)

    def test_zero_budget_serves_disk_and_ordinary_records_compete_with_scenes(self):
        cold = RamAdmissions(self.temp.name,budget_bytes=0)
        for _ in range(2):
            hit,_ = paths.lookup(cold,self.prompt,1024,768)
            self.assertEqual(hit["graph_id"],self.saved["graph_id"])
            self.assertEqual(cold.lookup_execution(self.question)["program"],["verified_example"])
            m = cold.measure(scene_disk=True)
            self.assertEqual(m["entry_budget_used_bytes"],0)
            self.assertEqual(m["auxiliary_payload_bytes"],{})
            self.assertEqual(m["resident_records"],0)
            self.assertEqual(m["scene_checkpoint_bytes"],self.saved["packed_bytes"])
        current = self.store.measure()
        self.store.budget_bytes = current["entry_budget_used_bytes"]
        self.store.admit({"domain":"qa","operation":"second"},["second_verified_example"],{})
        changed = self.store.measure()
        self.assertEqual(changed["auxiliary_payload_bytes"],{})
        self.assertTrue(0 < changed["entry_budget_used_bytes"] <= self.store.budget_bytes)
        self.assertEqual(changed["resident_records"],3)
        self.assertIsNotNone(paths.lookup(self.store,self.prompt,1024,768)[0])
        self.assertEqual(self.store.measure()["auxiliary_payload_bytes"],{})

    def test_no_uncommitted_program_serves_and_recovery_checks_payload(self):
        directory=Path(self.temp.name)
        orphan=directory/"orphans"
        import shutil
        shutil.copytree(directory/paths.FOLDER,orphan/paths.FOLDER)
        self.assertIsNone(paths.lookup(RamAdmissions(orphan), self.prompt,1024,768)[0])
        file=directory/paths.FOLDER/(self.saved["graph_id"]+".bin")
        file.write_bytes(file.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError,"digest mismatch"):
            paths.lookup(RamAdmissions(directory),self.prompt,1024,768)


if __name__ == "__main__":
    unittest.main()
