from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_client import ask_moc
from moc_dendrite_numeric import discover_numeric
from moc_memory import export_records
from moc_numeric_desktop import EXAMPLE, sections
from moc_ram import RamAdmissions


class NumericDesktopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = RamAdmissions(self.tmp.name)
        records = export_records(ROOT / "docs/experiments/2026-12-07-ram-pathways/learned-graph.json")
        for r in records:
            self.store.admit(r.contract, r.program, r.provenance, graph=r.graph)
        discover_numeric(self.store)

    def test_text_control_both_separators_and_customer_order(self):
        q1, q2 = sections(EXAMPLE)
        for sep in (" || ", "\n"):
            with patch("moc_ram.Packed.read", side_effect=AssertionError("Hot inference read a receipt")):
                run = ask_moc(q1 + sep + q2, admissions_path=self.store, save=False)
            self.assertEqual(run["route"], "moc")
            self.assertEqual(run["answer"], "1. 180 litres\n2. 220 litres")
            self.assertEqual(run["prompt_rows"] + run["decode_rows"], 0)
            for v in run["context_trace"]["visits"]:
                self.assertTrue(all(n["node_id"].startswith(v["contract_id"] + "/") for n in v["nodes"]))

    def test_changed_rate_does_not_light_edge(self):
        q1, q2 = sections(EXAMPLE)
        run = ask_moc(
            q1 + " || " + q2.replace("10 percent", "25 percent"), admissions_path=self.store, save=False
        )
        self.assertEqual(run["answer"], "1. 180 litres\n2. 250 litres")
        self.assertFalse(run["context_trace"]["numeric_transfers"])

    def test_ambiguous_or_missing_falls_back_once_on_whole_request(self):
        q1, q2 = sections(EXAMPLE)
        teacher = dict(
            answer="Please specify the starting quantity.",
            id="ordinary",
            prompt_rows=50,
            decode_rows=12,
            finish_reason="eos",
        )
        for text, store in [
            (q1 + " || Using the earlier result, increase it by 20 percent.", self.store),
            (EXAMPLE, RamAdmissions(Path(self.tmp.name) / "empty")),
        ]:
            with patch("moc_client.native_control", return_value=teacher) as control:
                run = ask_moc(text, admissions_path=store, save=False)
                self.assertFalse(run["accepted"])
                self.assertEqual(run["answer"], teacher["answer"])
                control.assert_called_once()
                self.assertEqual(control.call_args.args[0], text)
                self.assertFalse(any("node_id" in s["details"] for s in run["stages"]))

    def partial_store(self):
        store = RamAdmissions(Path(self.tmp.name) / "partial")
        records = export_records(ROOT / "docs/experiments/2026-12-07-ram-pathways/learned-graph.json")
        source = next(r for r in records if r.contract["operation"] == "remaining")
        store.admit(source.contract, source.program, source.provenance, graph=source.graph)
        return store

    @staticmethod
    def teacher(answer, stop="eos"):
        return dict(route="inkling", id="teacher-increase", answer=answer, finish_reason=stop,
                    prompt_rows=29, decode_rows=11, engine_timings={})

    def test_partial_pair_trains_only_missing_and_preserves_order(self):
        remaining, increase = sections(EXAMPLE)
        store = self.partial_store()
        teacher = self.teacher("220 litres\n200 + 200 * 0.1 = 220 litres")
        text = " || ".join((increase, remaining, increase.replace("200 litres", "400 litres")))
        with patch("moc_client.native_control", return_value=teacher) as control:
            run = ask_moc(text, admissions_path=store, save=False)
            self.assertEqual([c.args[0] for c in control.call_args_list], [increase])
            self.assertEqual(run["route"], "hybrid")
            self.assertFalse(run["accepted"])
            self.assertEqual(run["answer"], "1. 220 litres\n2. 180 litres\n3. 440 litres")
            self.assertEqual(run["prompt_rows"], 29)
            self.assertEqual(run["decode_rows"], 11)
            steps = run["subtasks"]
            self.assertEqual([s["answered_by"] for s in steps], ["inkling", "anpm", "anpm"])
            self.assertEqual([s["decision"] for s in steps], ["admitted", "hit", "hit"])
            self.assertEqual(steps[0]["teacher_request_id"], "teacher-increase")
            self.assertEqual([s["details"]["question_number"] for s in run["stages"]
                              if s["name"] == "admission" and s["details"]["decision"] == "admitted"], [1])
            self.assertTrue(any(s["details"].get("candidate_only") and s["details"].get("question_number") == 1
                                for s in run["stages"]))
            self.assertEqual([v["question_number"] for v in run["context_trace"]["visits"]], [2, 3])
            self.assertEqual(len(list(store.path.glob("*.apm"))), 2)
            from moc_dendrite_handoff import resume
            worker = resume(store)
            if worker is not None:
                worker.result(timeout=10)
            replay = ask_moc(text, admissions_path=RamAdmissions(store.path), save=False)
            self.assertEqual(replay["route"], "moc")
            self.assertEqual(replay["answer"], run["answer"])
            self.assertEqual(replay["prompt_rows"] + replay["decode_rows"], 0)
            control.assert_called_once()

    def test_partial_response_rejected_equation_keeps_teacher_answer_and_store(self):
        teacher = self.teacher("220 litres\n200 + 10 + 10 = 220 litres")
        store = self.partial_store()
        with patch("moc_client.native_control", return_value=teacher) as control:
            run = ask_moc(EXAMPLE, admissions_path=store, save=False)
            self.assertEqual(control.call_args.args[0], sections(EXAMPLE)[1])
            self.assertEqual(run["subtasks"][1]["decision"], "rejected")
            self.assertIn(teacher["answer"], run["answer"])
            self.assertEqual(len(store.records()), 1)

    def test_teacher_transport_or_length_error_does_not_retry_whole_prompt(self):
        store = self.partial_store()
        for failure in (dict(side_effect=RuntimeError("offline")),
                        dict(return_value=self.teacher("220 litres", stop="limit"))):
            with self.subTest(failure=failure), patch("moc_client.native_control", **failure) as control:
                run = ask_moc(EXAMPLE, admissions_path=store, save=False)
                control.assert_called_once()
                self.assertEqual(control.call_args.args[0], sections(EXAMPLE)[1])
                self.assertEqual(run["route"], "error")
                self.assertIsNone(run["answer"])
                self.assertEqual(run["subtasks"][0]["answer"], "180 litres")
                self.assertEqual(run["subtasks"][1]["decision"], "rejected")
                self.assertEqual(len(store.records()), 1)

    def test_four_independent_questions_keep_explanation_and_units(self):
        q1, q2 = sections(EXAMPLE)
        run = ask_moc(
            " || ".join((q1, q2 + " Show your steps.", q1.replace("200 litres", "80 litres"), q2)),
            admissions_path=self.store,
            save=False,
        )
        self.assertEqual(len(run["answer"].splitlines()), 4)
        self.assertIn(" = 220", run["answer"].splitlines()[1])
        self.assertEqual(run["answer"].splitlines()[2], "3. 72 litres")
        self.assertIsNone(sections("Explain JavaScript's a || b"))
