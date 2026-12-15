"""The native scene inspector reads timing and route from the experiment receipts."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_scene_desktop import SceneDialog, examples, scene_details


class SceneDesktopTests(unittest.TestCase):
    def test_scene_hit_keeps_render_cost_distinct_from_graph_time(self):
        scene = dict(graph_id="fixture", nodes=[1, 2], edges=[[1, 2]], ports=[
            dict(material_id=4, geometry="SphereGeometry", color=0xffffff, object="ball")],
            overrides=[dict(material_id=4, rgb=0x00ff00)])
        rows = dict(scene_details(dict(scene=scene, route="ANPM only", wall_ms=2, prompt_positions=0,
                                      decode_positions=0), dict(sandbox=dict(wall_ms=300)), {}))
        self.assertEqual(rows["Answer route"], "ANPM only")
        self.assertEqual(rows["Inkling prompt / decode positions"], "0 / 0")
        self.assertEqual(rows["Generation or graph execution"], "2.00 ms")
        self.assertEqual(rows["Rendering"], "300.0 ms")
        self.assertIn("#ffffff → #00ff00", rows["Mesh materials"])
        self.assertNotIn("Qualification and admission", rows)

    def test_two_green_examples_keep_their_wording_and_show_direction(self):
        prompts = examples()
        self.assertNotEqual(prompts["Green ring"], prompts["Green ring · different wording"])
        binding = {"kind": "typed_constraints", "objects": [
            {"noun": "ring", "material_id": 16}, {"noun": "sphere", "material_id": 24}],
            "relations": [{"subject": 24, "target": 16, "relation": "front", "target_type": "material"}]}
        rows = dict(scene_details({"scene": {"binding_evidence": binding}}, {}, {}))
        self.assertEqual(rows["Matched relationships"], "sphere in front of ring")

    def test_cold_learning_and_deferred_request_describe_only_measured_work(self):
        rows = dict(scene_details({"route":"Inkling fallback"}, {},
            {"decision":"admitted", "graph_id":"fixture", "graph_bytes":30, "nodes":3, "edges":1,
             "editable_ports":[dict(noun="banner", geometry="PlaneGeometry", material_id=1, teacher_rgb=255)],
             "elapsed_ms":900, "validation_render_ms":700}))
        self.assertEqual(rows["Learning decision"], "admitted")
        self.assertIn("banner", rows["Learned color inputs"])
        self.assertEqual(rows["Second render within qualification"], "700.0 ms")
        rows = dict(scene_details(dict(status="deferred", route="ANPM deferred", reason="No scene matches."), {}, {}))
        self.assertNotIn("Rendering", rows)
        self.assertEqual(rows["Reason"], "No scene matches.")

    def test_desktop_passes_auto_or_the_selected_teacher_ceiling(self):
        with TemporaryDirectory() as work:
            for choice, mode, expected in (("Auto", "ANPM enabled", None), ("1024", "Inkling only", "1024"),
                                           ("1024", "ANPM only", None)):
                with self.subTest(choice=choice, mode=mode):
                    view = MagicMock()
                    view.conversation = None
                    view.process = None
                    view.run_root = Path(work)
                    view.store = None
                    view.prompt.get.return_value = "Render an island with a cabin."
                    view.mode.get.return_value = mode
                    view.budget.get.return_value = choice
                    with patch("moc_scene_desktop.subprocess.Popen") as start:
                        SceneDialog.start(view)
                    args = start.call_args.args[0]
                    self.assertEqual(Path(args[0]).name, "anpm-scene")
                    self.assertFalse(any(x.endswith("generate.py") for x in args))
                    self.assertEqual(start.call_args.kwargs["env"]["ANPM_DESKTOP_NATIVE_QUEUE"], "1")
                    value = args[args.index("--max-tokens")+1] if "--max-tokens" in args else None
                    self.assertEqual(value, expected)

    def test_image_inspector_distinguishes_a_teacher_proposal_from_a_learned_preservation_rule(self):
        keep = dict(protected_target="sphere", protected_mesh_id=25, protected_material_id=24,
                    source="connected teacher", rule=None)
        run = dict(scene_edit=dict(noun="ring", mesh_id=17, material_id=16, preservation=keep))
        fields = dict(scene_details(run, {}, {}))
        self.assertIn("Keep the sphere unchanged", fields["Objects in this edit"])
        self.assertIn("material 24", fields["Protected mesh and material"])
        self.assertEqual(fields["Preservation evidence"], "connected teacher")
        self.assertNotIn("Learned preservation rule", fields)
        keep.update(source="learned router", rule="lesson-key")
        fields = dict(scene_details(run, {}, {}))
        self.assertEqual(fields["Learned preservation rule"], "lesson-key")
        self.assertEqual(fields["Preservation evidence"], "learned router")

    def test_fixed_composition_names_the_checked_binding(self):
        rows = dict(scene_details(dict(engine_route="moc", scene={
            "graph_id":"fixture", "nodes":[], "edges":[], "binding_evidence":{"kind":"fixed_composition"}}), {}, {}))
        self.assertIn("Original prompt and canvas size", rows["How the wording matched"])
        self.assertIn("no editable color inputs", rows["Graph inputs"])

    def test_inspector_reports_effective_tokens_and_actual_sampling(self):
        rows = dict(scene_details(dict(max_tokens=3780, engine_route="inkling",
            token_budget=dict(requested=None, effective=3780, prompt_tokens=300, reserve=16,
                              context_size=4096, sampled=2004)), {}, {}))
        self.assertIn("3,780", rows["Teacher output budget"])
        self.assertIn("4,096", rows["Model context"])
        self.assertIn("2,004", rows["Sampled output"])
        # The old native trace has a generation cap and sampled-token count.
        old = dict(scene_details(dict(engine_route="inkling", max_tokens=1728, finish_reason="limit",
                                      engine_timings=dict(predicted_n=1728)), {}, {}))
        self.assertIn("1,728", old["Teacher output budget"])
        self.assertIn("1,728", old["Sampled output"])
        self.assertNotIn("Teacher output budget", dict(scene_details(
            dict(route="ANPM only", engine_route="moc", max_tokens=1728), {}, {})))
