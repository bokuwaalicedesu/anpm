"""Check measured conditional and sleep observations in the native console."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_plan_inspector import OVEN_EXAMPLE, OVEN_PHOTO, PLANNER_REPORT, SLEEP_REPORT
from moc_desktop import CompositionView
from moc_evidence import load_studies
from moc_research_desktop import ResearchView


def planner_fixture():
    steps = [dict(op="branch_true", status="executed", value=7),
             dict(op="branch_false", status="skipped", value=None),
             dict(op="resolve_subtotal", status="executed", method="root_lookup", endpoint="fixture port")]
    return dict(kind="conditional", steps=steps, directory_lookups=1, dendrite_hits=0)


class PlannerStudyTests(unittest.TestCase):
    def test_planner_certificate_requires_matching_role_types_and_bytecode(self):
        from moc_conditional_plan import PARENT, RETAIL, ROLE, INPUT, OUTPUT
        from moc_context_links import reference
        from moc_memory import Projection, Record
        from moc_ram import Packed
        import tarfile
        from dataclasses import replace
        from moc_context_links import contract_id
        seed = Path(__file__).resolve().parents[1]/"docs/experiments/2026-12-12-oven-retail-probe/execution-seed.tar.gz"
        key = contract_id(RETAIL)
        with TemporaryDirectory() as tmp, tarfile.open(seed) as archive:
            file = Path(tmp)/(key + ".apm")
            with archive.extractfile(file.name) as entry:
                file.write_bytes(entry.read())
            data = Packed.read(file, bytes.fromhex(key)).public()
        g = data["graph"]
        record = Record(RETAIL, [n["op"] for n in g["nodes"]], {}, graph=g)
        link = reference(PARENT, ROLE, RETAIL, INPUT, OUTPUT)
        graph = Projection([record], [link])
        d, = graph.dendrites.values()
        self.assertTrue(d.planner)
        self.assertEqual(graph.nodes[d.receiver].title, "Multiply price")
        self.assertEqual(graph.nodes[d.sender].kind, "Planner")
        self.assertFalse(Projection([record], [replace(link, input_type="Temperature")]).dendrites)
        self.assertFalse(Projection([record], [link, replace(link, target="0" * 64)]).dendrites)
        self.assertFalse(Projection([], [link]).dendrites)

    def test_archive_catalog_keeps_control_and_candidate_units(self):
        with TemporaryDirectory() as tmp:
            archive = Path(tmp)
            report = archive / SLEEP_REPORT
            report.parent.mkdir()
            item = dict(id="incumbent", label="Original", packed_bytes=64, net_bytes_saved=0,
                        p50_us=2.3, p95_us=5.1, verified=True, eligible=True, reason="Better latency",
                        helpers=[], logical_nodes_checked=4, teacher_suggested=False)
            summary = dict(winner="incumbent", reason="Original layout retained", source_pathways=15,
                           incumbent_bytes=64, winner_bytes=64, net_bytes_saved=0, published=False,
                           teacher_positions=12, sealed_pass=True)
            report.write_text(json.dumps(dict(summary=summary, candidates=[item])))
            studies, errors = load_studies(archive)
            self.assertEqual(errors, [])
            values = studies[0].inspection["rows"][0]["values"]
            self.assertEqual(values, ("Original", "64", "+0", "2.30", "5.10", "Selected"))
            self.assertIn("Report only", studies[0].method[-1]["value"])


@unittest.skipUnless(os.environ.get("DISPLAY"), "WSLg display required")
class PlannerTkTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()

    def test_live_plan_inspect_and_prefilled_photo(self):
        view = CompositionView(self.root, history=lambda: [])
        view.open_conditional()
        self.assertEqual(view.attachment.path, OVEN_PHOTO)
        self.assertTrue(OVEN_PHOTO.is_file())
        self.assertEqual(view.entry.get("1.0", "end-1c"), OVEN_EXAMPLE)
        plan = planner_fixture()
        stages = [dict(name="planner_" + s["op"], status=s["status"], details=s) for s in plan["steps"]]
        view.display(dict(id="sample", prompt=OVEN_EXAMPLE, planner=plan, route="moc", stages=stages))
        self.assertIn("Conditional request plan", view.graph_title["text"])
        self.assertIn("lookups  1", view.junction["text"])
        view.jump_name("planner_resolve_subtotal")
        self.assertIn("Discovered in retail root", view.detail.get("1.0", "end"))
        view.new_request()
        self.assertIsNone(view.attachment.path)

    def test_archived_planner_keeps_skipped_and_lookup_visible(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / PLANNER_REPORT
            path.parent.mkdir()
            case = dict(name="First lookup", prompt=OVEN_EXAMPLE, route="moc", prompt_rows=0, decode_rows=0,
                        answer="45.85", passed=True, wall_ms=125.0, planner=planner_fixture())
            path.write_text(json.dumps(dict(cases=[case])))
            view = ResearchView(self.root, archive=folder)
            view.show("Experiments")
            view.select_section("Request traces")
            self.root.update()
            self.assertEqual(view.inspection_table.item("0", "values")[3], "ANPM only")
            self.assertIn("1 / 0", view.inspection_text.get("1.0", "end"))
            # Actual step records appear in order including the branch with no supplied output.
            self.assertEqual(view.current.inspection["rows"][0]["steps"][1][:3], ("branch_false", "skipped", ""))
