"""Ordinary desktop learning survives a process and stays separate from cold-start experiments."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_admission import RamAdmissions, admission_store
from moc_client import ask_moc
from moc_grounded import bind, contract
from moc_memory import op_types
from moc_memory_desktop import MemoryView, LIVE
from moc_sessions import recover_previous_sessions


class PersistenceTests(unittest.TestCase):
    def test_prior_sessions_are_deduplicated_without_replacing_existing_or_importing_benchmarks(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp) / "pathways"
            previous_root = base.with_name("pathways-sessions")
            source = RamAdmissions(previous_root / "20261111T080000Z-prior")
            experiment = RamAdmissions(base.with_name("pathways-experiments") / "20261111T100000Z-study")
            prior_context = {"domain": "calendar", "format": "iso"}
            another_context = {"domain": "temperature_conversion", "format": "worked"}
            source.admit(prior_context, ["step1"], {"source": "old"})
            source.admit(another_context, ["step2"], {"source": "old"})
            experiment.admit({"domain": "study"}, ["benchmark"], {})
            target = RamAdmissions(base)
            target.admit(prior_context, ["canonical"], {"source": "main"})
            originals = {p.name: p.read_bytes() for p in source.path.glob("*.apm")}
            for _ in range(2):
                recover_previous_sessions(target)
                self.assertEqual(target.lookup(prior_context)["program"], ["canonical"])
                self.assertEqual(target.lookup(another_context)["provenance"], {"source": "old"})
                self.assertIsNone(target.lookup({"domain": "study"}))
                self.assertTrue(target.checkpoint_errors)
                self.assertEqual(originals, {p.name: p.read_bytes() for p in source.path.glob("*.apm")})

    @unittest.skipUnless(os.environ.get("DISPLAY"), "Requires WSLg or X")
    def test_new_desktop_process_uses_pathway_from_previous_launch(self):
        code = """
import json,sys,tkinter as tk
from unittest.mock import patch
sys.path.insert(0,"scripts")
from path_desktop import Desktop
from moc_memory_live import PROMPTS
from moc_memory_desktop import LIVE
r=tk.Tk()
d=Desktop(r,history=lambda: [])
d.open_page("Memory")
assert d.memory.source.get() == LIVE and d.memory.active_store is d.store
# Exercise the actual desktop ABI. Only the outbound teacher is a fixture.
import ctypes as C
import moc_native_engine as native
libc = C.CDLL(None)
libc.strdup.argtypes = [C.c_char_p]
libc.strdup.restype = C.c_void_p
calls = []
@native.TEACHER_CB_TYPE
def teacher(ctx, request, response, error):
    calls.append(json.loads(request))
    receipt = {"id":"fixture","route":"inkling","answer":"220 litres\\n200 + 200 * 0.10 = 220 litres",
               "finish_reason":"eos","prompt_rows":2,"decode_rows":5,"engine_timings":{}}
    C.cast(response, C.POINTER(C.c_void_p))[0] = libc.strdup(native.to_json_bytes(receipt))
    return 1
with patch.object(native, "NULL_TEACHER_CB", teacher):
    if sys.argv[1]=="learn":
        result=d.memory.lesson.client(PROMPTS[0],admissions_path=d.memory.active_store,save=False)
    else:
        d.open_page("Inference")
        result=d.composition.client(PROMPTS[1],save=False)
        d.open_page("Memory")
        assert len(d.memory.projection.records)==1
    print(json.dumps([str(d.store.path),result["route"],len(calls),result["answer"]]))
d.close()
"""
        with tempfile.TemporaryDirectory() as state:
            directory = os.path.join(state, "memory")
            env = dict(os.environ, ANPM_CHECKPOINT_DIR=directory)
            env.pop("ANPM_MOC_ADMISSIONS", None)
            for mode, route, calls, substring in (("learn", "inkling", 1, "220"), ("reuse", "moc", 0, "70.5 kg")):
                result = subprocess.run([sys.executable, "-c", code, mode], cwd=ROOT, env=env,
                                        check=True, capture_output=True, text=True)
                path, actual, n, answer = json.loads(result.stdout)
                self.assertEqual((path, actual, n), (directory, route, calls))
                self.assertIn(substring, answer)

    @unittest.skipUnless(os.environ.get("DISPLAY"), "Requires WSLg or X")
    def test_typed_graph_desktop_hit_and_missing_attachment_fallback(self):
        prompt = "In the attached picture, read the oven dial and explain why it is marked in two units."
        img = ROOT / "docs/experiments/2026-12-07-six-supported/oven.png"
        graph = {"schema": "anpm.grounded-dag.v1", "output": 3, "nodes": [
            {"op": "source_png", "inputs": []}, {"op": "read_ocr", "inputs": [0]},
            {"op": "oven_readout", "inputs": [1]}, {"op": "equivalent_scales", "inputs": [2]}]}
        with tempfile.TemporaryDirectory() as state:
            store = RamAdmissions(state)
            receipt = {"teacher_request_id": "oven-proof-sentinel"}
            store.admit(contract(bind(prompt)), [v["op"] for v in graph["nodes"]], receipt, graph=graph)
            with patch("moc_ram.Packed.read", side_effect=AssertionError("Hot inference read a receipt")), \
                    patch("moc_grounded.read_ocr") as reader, patch("moc_client.native_control") as teacher:
                from moc_grounded_vision import Line
                reader.return_value = [Line("SET TEMPERATURE", 0,100,0,10),
                                       Line("200 °C", 0,35,20,35), Line("392 °F", 50,95,20,35)]
                run = ask_moc(prompt, grounded=True, image=img, admissions_path=store, save=False)
                self.assertIn("392", run["answer"])
                self.assertEqual((teacher.call_count, run["route"], run["prompt_rows"], run["decode_rows"]),
                                 (0, "moc", 0, 0))
                self.assertEqual(reader.call_args.args, (img,))
                teacher.return_value = {"id": "missing", "answer": "Please attach the picture.",
                                        "finish_reason": "eos", "prompt_rows": 81, "decode_rows": 8}
                miss = ask_moc(prompt, grounded=True, admissions_path=store, save=False)
                self.assertEqual((miss["route"], teacher.call_count), ("inkling", 1))
                self.assertIn("attached PNG", miss["reason"])
            root = tk.Tk()
            self.addCleanup(root.destroy)
            view = MemoryView(root, ROOT / "docs/experiments", database=store)
            view.show()
            record, = view.projection.records
            view.select(record.key)
            fields = view.fields.get("1.0", "end")
            self.assertTrue(fields.startswith("Packed graph\n9 B   ·   4 nodes   ·   3 operand references"))
            self.assertIn("Graph header · 2 B\n81 03", fields)
            self.assertIn("Ordered operands · 3 B\n00 01 02", fields)
            self.assertEqual(record.provenance, {})
            self.assertIn("oven-proof-sentinel", fields)
            self.assertIn("Contract ID · 32 B", fields)
            self.assertIn("Checkpoint on SSD", fields)
            self.assertIn("Evidence   ", fields)
            self.assertIn(f"{next(Path(state).glob('*.apm')).stat().st_size} B when serialized", fields)
            self.assertIn("source_png", fields)
            self.assertNotIn('"inputs"', fields)
            view.select(record.key + "/1")
            self.assertEqual(op_types(record, "read_ocr"), ("Image", "OCR lines", "Typed operation signature"))
            fields = view.fields.get("1.0", "end")
            self.assertIn("2 bytes for node 1", fields)
            self.assertIn("Ordered operand bytes\n00", fields)
            self.assertNotIn("JSON primary key", fields)
