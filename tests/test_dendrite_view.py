from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import sys
import tkinter as tk
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_admission import RamAdmissions
from moc_memory_desktop import MemoryView
from moc_retail_subcall import INPUT, OUTPUT, ROLE, TARGET
from moc_context_links import remember
from moc_memory import Projection, Record


class DendriteViewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        folder = Path(self.tmp.name) / "fixture"
        src = ROOT / "docs/experiments/2026-12-07-context-composition/oven/checkpoints"
        shutil.copytree(src, folder)
        self.root = tk.Tk()
        self.addCleanup(self.close_widgets)
        self.root.geometry("1160x810")
        self.view = MemoryView(self.root, ROOT / "docs/experiments", database=RamAdmissions(folder))
        self.view.show()
        self.root.update()
        self.key, self.d = next(
            (k, d)
            for k, d in self.view.full_projection.dendrites.items()
            if d.link.role == "convert_oven_C_to_F"
        )
        self.lesson = self.view.lesson

    def close_widgets(self):
        # Tcl interpreter finalizers must run on the UI thread, including during
        # the later threaded learner tests in a shared unittest process.
        import gc
        self.root.destroy()
        if hasattr(self,"lesson"):
            self.lesson.view=None
            self.view.lesson=None
            self.lesson=None
        self.view=None
        self.root=None
        gc.collect()

    def plan(self, accepted=True):
        return dict(
            name="plan",
            status="ok" if accepted else "deferred",
            details=dict(
                dendrite=dict(role=self.d.link.role, registered=True, used=True, accepted=accepted),
                bindings=dict(number="37.5", source_unit="C"),
                edges=[
                    {
                        "from": self.d.sender,
                        "to": self.d.receiver,
                        "role": self.d.link.role,
                        "adapter": "test labelled setting",
                    }
                ],
            ),
        )

    def test_rejected_attempt_stays_idle_and_resets_previous_value(self):
        self.view.focus_connection(self.key)
        self.assertTrue(self.d.at_ports)
        self.assertEqual(
            self.view.projection.nodes[self.d.sender].record.program[
                self.view.projection.nodes[self.d.sender].index
            ],
            "read_ocr",
        )
        self.assertEqual(
            self.view.projection.nodes[self.d.receiver].record.program[
                self.view.projection.nodes[self.d.receiver].index
            ],
            "source_celsius",
        )
        self.lesson.show_inference_result(
            dict(route="inkling", accepted=False, stages=[self.plan(False)])
        )
        self.assertFalse(self.lesson.transfers)
        self.lesson._stage(self.plan(False))
        self.assertFalse(self.lesson.pending_transfers)
        self.assertFalse(self.view.canvas.find_withtag("link-used"))
        self.assertIn("Registered · idle", self.view.details.get("1.0", "end"))

    def test_completed_transfer_requires_both_ports_and_works_in_2d(self):
        nodes = [
            dict(
                name="op",
                status="ok",
                details=dict(node_id=key, node=i, operation="source", input_value=[], output_value=value),
            )
            for key, i, value in [(self.d.sender, 1, "OCR lines"), (self.d.receiver, 0, "37.5")]
        ]
        run = dict(route="moc", accepted=True, execution_route="ANPM + OCR", stages=[self.plan(), *nodes])
        self.lesson.show_inference_result(run)
        self.assertIn("37.5 °C", self.view.details.get("1.0", "end"))
        self.view.set_mode("2D")
        self.assertTrue(self.view.canvas.find_withtag("link-used"))
        self.lesson.show_inference_result({**run, "stages": [self.plan(), nodes[-1]]})
        self.assertFalse(self.lesson.transfers)
        self.assertFalse(self.view.canvas.find_withtag("link-used"))

    def test_unknown_parent_shows_incoming_retail_evidence_without_synthesizing_neurons(self):
        g = dict(schema="anpm.teacher-equation.v1", nodes=[dict(op="base", inputs=[])], output=0)
        from moc_teacher_graph import SCHEMA

        g["schema"] = SCHEMA
        rec = Record(TARGET, ["base"], {}, graph=g)
        link = remember(
            Path(self.tmp.name), {"domain": "retail_offer_scope"}, ROLE, TARGET, INPUT, OUTPUT
        )
        self.view.projection = self.view.full_projection = Projection([rec], [link])
        self.view.selected_link = None
        self.view.selected = rec.key
        self.lesson._stage(
            dict(
                name="context_call",
                status="ok",
                details=dict(calls=[asdict(link)], inputs=dict(base="80", rate="15", unit="euros")),
            )
        )
        self.view.inspect()
        content = self.view.details.get("1.0", "end")
        self.assertIn("unverified active checkpoint", content)
        self.assertNotIn("80 euros, 15%", content)
        self.assertNotIn(link.parent, self.view.projection.nodes)

    def test_active_policy_marker_and_operands_are_verified_before_draw_and_use(self):
        from hashlib import sha256
        import json
        from moc_memory import verified_retail_policy
        from moc_retail_subcall import parent_for

        source = ROOT / "docs/experiments/2026-12-07-context-composition/retail"
        fixture = Path(self.tmp.name) / "retail"
        study = source / "retail.bin"
        key = sha256(study.read_bytes()).hexdigest()
        policy_dir = fixture / "retail-context"
        (policy_dir / key).mkdir(parents=True)
        ckpt = policy_dir / key / "retail.bin"
        shutil.copyfile(study, ckpt)
        files = ("moc_retail_phrasing.py", "moc_retail_context.py", "moc_retail_subcall.py")
        readers = {name: sha256((ROOT / "scripts" / name).read_bytes()).hexdigest() for name in files}
        policy = {**parent_for(ckpt), "clause_reader": readers[files[0]]}
        marker = policy_dir / "active.json"
        marker.write_text(json.dumps(dict(parent=policy, readers=readers)))
        self.assertEqual(verified_retail_policy(fixture), policy)
        store = RamAdmissions(source / "graph-store")
        records, _ = store.snapshot()
        rec = next(Record(**r) for r in records if r["contract"] == TARGET)
        link = remember(fixture, policy, ROLE, TARGET, INPUT, OUTPUT)
        other = remember(fixture, {**policy, "checkpoint_sha256": "0" * 64}, ROLE, TARGET, INPUT, OUTPUT)
        g = Projection([rec], [link, other], verified_retail_policy(fixture))
        self.assertEqual(len(g.dendrites), 1)
        (d,) = g.dendrites.values()
        self.assertEqual(g.nodes[d.sender].kind, "Policy")
        self.assertEqual([g.nodes[p].title for p in d.input_ports], ["Base", "Rate"])
        self.view.projection = self.view.full_projection = g
        fields = dict(calls=[asdict(link)], inputs=dict(base="40", rate="15", unit="dollars"))
        self.lesson._stage(dict(name="context_call", status="ok", details=fields))
        self.lesson.trace_values[d.input_ports[0]] = dict(output_value="40")
        self.lesson.confirm_policy_transfers()
        self.assertFalse(self.lesson.transfers)
        self.lesson.trace_values[d.input_ports[1]] = dict(output_value="14")
        self.lesson.confirm_policy_transfers()
        self.assertFalse(self.lesson.transfers)
        self.lesson._stage(dict(name="context_call", status="ok", details=fields))
        self.lesson.trace_values[d.input_ports[1]] = dict(output_value="15")
        self.lesson.confirm_policy_transfers()
        self.assertEqual(self.lesson.transfers[d.key]["value"], "40 dollars, 15%")
        ckpt.write_bytes(ckpt.read_bytes()[:-1])
        self.assertIsNone(verified_retail_policy(fixture))
        self.assertFalse(Projection([rec], [link], verified_retail_policy(fixture)).dendrites)

    def test_discovery_resolves_real_operation_indices_and_requires_observed_handoff(self):
        from moc_context_links import inventory
        from moc_dendrite_numeric import NumericalRequest, discover_numeric
        from moc_memory import export_records
        from dataclasses import replace

        records = export_records(ROOT / "docs/experiments/2026-12-07-ram-pathways/learned-graph.json")
        store = RamAdmissions(Path(self.tmp.name) / "numeric")
        for r in records:
            store.admit(r.contract, r.program, r.provenance, graph=r.graph)
        discover_numeric(store)
        links, _ = inventory(store.path)
        g = Projection(records, links)
        key, d = next(iter(g.dendrites.items()))
        a, b = g.nodes[d.sender], g.nodes[d.receiver]
        self.assertEqual(a.kind, b.kind)
        self.assertEqual(a.record.program[a.index], b.record.program[b.index])
        ctx = NumericalRequest(store)
        binding = {"base": "87", "rate": "12.5", "unit": "dollars"}
        ctx.evaluate(a.record.contract, binding)
        result = ctx.evaluate(b.record.contract, binding)
        row = next(r for r in result["reused"] if r["role"] == d.link.role)
        self.view.full_projection = g
        self.lesson.record_numeric_transfers(
            dict(accepted=False, route="inkling", context_trace={"numeric_transfers": [row]})
        )
        self.assertFalse(self.lesson.transfers)
        self.lesson.record_numeric_transfers(
            dict(
                accepted=True,
                route="moc",
                context_trace={"numeric_transfers": [{**row, "target_id": d.sender}]},
            )
        )
        self.assertFalse(self.lesson.transfers)
        self.lesson.record_numeric_transfers(
            dict(accepted=True, route="moc", context_trace={"numeric_transfers": [row]})
        )
        self.assertIn(key, self.lesson.transfers)
        self.assertEqual(self.lesson.lit, {d.sender, d.receiver})
        corrupted = replace(d.link, role=d.link.role[:-1] + ("0" if d.link.role[-1] != "0" else "1"))
        self.assertFalse(Projection(records, [corrupted]).dendrites)
