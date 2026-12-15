from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_training_desktop import LEAF_TOPIC, ORDER_TOPIC, TrainingView
from moc_evidence import DEFAULT_ARCHIVE


class TrainingDesktopTest(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(str(e))
        self.addCleanup(self.root.destroy)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.page = tk.Frame(self.root)
        self.page.pack(fill="both", expand=True)
        self.view = TrainingView(self.page, DEFAULT_ARCHIVE, self.folder, None)
        self.view.topic.set(LEAF_TOPIC)
        self.view.show()
        self.root.update()

    def test_archived_execution_and_abstention(self):
        v = self.view
        self.assertEqual(v.source.get(), "Published / forward")
        self.assertIn("3.337 s",v.arm_labels[0][0]["text"])
        self.assertIn("0.250 ms",v.arm_labels[1][0]["text"])
        node = v.trace["pathways"][1]["nodes"][0]
        v.inspect(node)
        self.assertIn("prior pathway output = 128",v.detail["text"])
        self.assertEqual(v.selected_id,node["id"])
        v.source.set("Published / unordered")
        v.select()
        self.assertIn("fallback",v.arm_labels[1][0]["text"])
        self.assertFalse(v.canvas.find_all())
        self.assertIn("explicit order",v.bridge["text"])

    def test_selected_case_uses_its_own_saved_artifacts(self):
        v = self.view
        v.source.set("Published / reverse")
        v.select()
        v.tabs.select(2)
        self.root.update()
        viewer = next(w for w in v.assets.winfo_children() if hasattr(w, "files"))
        self.assertEqual(viewer.choice.get(), "cases/reverse/receipt.png")
        self.assertEqual(set(viewer.files[viewer.choice.get()]), {"inkling", "anpm"})

    def test_learned_order_evidence_and_actual_fallback(self):
        v = self.view
        v.topic.set(ORDER_TOPIC)
        v.refresh()
        v.source.set("Initial order study / discount-after")
        v.select()
        self.root.update()
        self.assertIn("Earlier router", v.previous_title["text"])
        self.assertEqual(len(v.trace["pathways"]), 2)
        self.assertIn("teacher examples", v.order_text.get("1.0","end"))
        v.source.set("Initial order study / conflicting")
        v.select()
        self.assertIn("fallback", v.arm_labels[1][1]["text"])
        self.assertFalse(v.canvas.find_all())
        v.source.set("Published / teacher lessons")
        v.select()
        self.assertIn("42 Inkling examples", v.lesson_note["text"])

    def test_order_buttons_use_current_router_and_true_bypass(self):
        v = self.view
        v.topic.set(ORDER_TOPIC)
        v.prompt.set("A newly phrased question")
        with patch("moc_training_desktop.subprocess.Popen") as popen:
            v.control.invoke()
            command = popen.call_args.args[0]
            self.assertEqual(Path(command[0]).name, "anpm-order-training")
            self.assertEqual(command[command.index("--panel")+1], "order")
            self.assertEqual(command[command.index("--mode")+1], "inkling-only")
            self.assertNotIn("--store", command)
            v.log.close()

    def test_bypass_passes_custom_prompt_without_store(self):
        v = self.view
        v.prompt.set("Fresh prompt")
        with patch("moc_training_desktop.subprocess.Popen") as popen:
            v.control.invoke()
            args = popen.call_args.args[0]
            self.assertEqual(args[args.index("--mode")+1], "inkling-only")
            self.assertEqual(args[args.index("--prompt")+1], "Fresh prompt")
            self.assertNotIn("--store",args)
            v.compare.invoke()
            self.assertEqual(popen.call_count,1)
            v.log.close()

    def test_teaching_buttons_dispatch_native_programs_and_show_native_report(self):
        import json
        from types import SimpleNamespace
        v = self.view
        v.store = SimpleNamespace(path=self.folder / "store")
        with patch("moc_training_desktop.subprocess.Popen") as popen:
            popen.return_value.poll.return_value = 0
            popen.return_value.returncode = 0
            v.train_button.invoke()
            command = popen.call_args.args[0]
            self.assertEqual(Path(command[0]).name, "anpm-train")
            self.assertEqual(command[command.index("--store")+1], str(v.store.path))
            self.assertIn("--ram-guard", command)
            self.assertNotIn(".py", " ".join(command))
            json.dump(dict(event="curriculum", answers=[dict(id="flat-fee-v1", answer="USD 71",
                      teacher_ms=45.0, durable_handoff_ms=0.2)], budget=dict(taught=1, reused=0, teacher_positions=91),
                      qualifications=[dict(id="flat-fee-v1", status="admitted", reason=None, training_ms=0.13)]),
                      v.native_report)
            v.poll()
            self.assertIn("91 teacher positions", v.lesson_note["text"])
            self.assertIn("USD 71", v.lessons.get("1.0", "end"))
            self.assertTrue((v.output / "native-curriculum.json").exists())
            v.topic.set(ORDER_TOPIC)
            v.train_button.invoke()
            command = popen.call_args.args[0]
            self.assertEqual(Path(command[0]).name, "anpm-order-training")
            self.assertTrue(command[command.index("--curriculum")+1].endswith("money-order-teaching-v1.json"))
            self.assertEqual(command[command.index("--store")+1], str(v.store.path))
            v.log.close()
