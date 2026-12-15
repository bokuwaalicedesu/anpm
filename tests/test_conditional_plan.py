import json
import sys
import tarfile
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import moc_conditional_plan as planner
from moc_client import ask_moc
from moc_context_links import contract_id, inventory
from moc_grounded_vision import Line
from moc_ram import RamAdmissions

STUDY = ROOT / "docs/experiments/2026-12-12-oven-retail-probe"
PROMPT = json.loads((STUDY / "conditional-observer.json").read_text())["prompt"]
ORIGINAL = json.loads((STUDY / "panel.json").read_text())


def lines(*values):
    return [Line("OVEN", 0, 180, 0, 15), Line("SET TEMPERATURE", 50, 250, 20, 40),
            *(Line(v, 100, 200, 60+30*i, 80+30*i) for i, v in enumerate(values))]


class ConditionalPlanTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        with tarfile.open(STUDY / "execution-seed.tar.gz") as archive:
            archive.extractall(self.path, filter="data")
        self.store = RamAdmissions(self.path)

    def request(self, prompt, image="oven.png"):
        return ask_moc(prompt, image=image, grounded=True, admissions_path=self.store,
                       desktop_clock=ORIGINAL["clock"], save=False)

    def test_discover_then_follow_after_reopen(self):
        with patch("moc_client.native_control") as teacher, patch("moc_grounded_desktop.live_oat_quote") as feed:
            with patch("moc_grounded.read_ocr", return_value=lines("205 °C")) as observer:
                first = self.request(PROMPT)
            self.assertEqual(first["answer"], "401 °F, 7 bags of oats, USD 45.85 before tax.")
            self.assertEqual(first["planner"]["directory_lookups"], 1)
            self.assertEqual(first["planner"]["dendrite_publication"], "qualified")
            self.assertEqual(first["planner"]["dendrite_hits"], 0)
            self.assertIn("plus_32", first["program"])
            self.assertEqual(observer.call_count, 1)
            self.store = RamAdmissions(self.path)
            original_open = Path.open
            def guard_checkpoint(path, *args, **kwargs):
                if path.suffix == ".apm":
                    raise AssertionError(f"Canonical resident hit opened {path.name}")
                return original_open(path, *args, **kwargs)
            with patch.object(Path, "open", guard_checkpoint), patch.object(self.store, "iter_records", side_effect=AssertionError("Repeated directory scan")), \
                 patch("moc_grounded.read_ocr", return_value=lines("399 °F")) as observer:
                second = self.request(ORIGINAL["dependent"].replace("6.55","2.11"))
            self.assertEqual(second["answer"], "399 °F, 3 bags of oats, USD 6.33 before tax.")
            self.assertEqual(second["planner"]["directory_lookups"], 0)
            self.assertEqual(second["planner"]["dendrite_hits"], 1)
            self.assertEqual(observer.call_count, 1)
            statuses = {s["op"]:s["status"] for s in second["planner"]["steps"]}
            self.assertEqual((statuses["branch_true"], statuses["branch_false"]), ("skipped","executed"))
            self.assertEqual(second["prompt_rows"] + second["decode_rows"], 0)
            self.assertEqual(sum(link.role == planner.ROLE for link in inventory(self.path)[0]), 1)
            teacher.assert_not_called()
            feed.assert_not_called()

    def test_equality_different_operator_and_fresh_bindings(self):
        with patch("moc_client.native_control") as teacher, patch("moc_grounded.read_ocr", return_value=lines("400 °F")):
            for words, count, amount in (("above", 3, "19.65"), ("at least", 7, "45.85"), ("below", 3, "19.65")):
                with self.subTest(words=words):
                    row = self.request(PROMPT.replace("above", words))
                    self.assertIn(f"{count} bags of oats, USD {amount}", row["answer"])
            less = self.request(PROMPT.replace("above 400","below 410").replace("seven","9").replace("$6.55","$0.31"))
            self.assertIn("9 bags of oats, USD 2.79", less["answer"])
            teacher.assert_not_called()

    def test_unknown_keeps_quote_and_executes_no_branch_or_price(self):
        with patch("moc_client.native_control") as teacher, patch("moc_grounded.read_ocr", return_value=lines("?")):
            for filename in (None,"unreadable.png"):
                row = self.request(PROMPT, filename)
                self.assertEqual(row["route_kind"], "anpm_clarification")
                self.assertEqual(row["planner"]["bindings"]["price"], "6.55")
                blocked = {s["op"] for s in row["planner"]["steps"] if s["status"]=="blocked"}
                self.assertTrue({"compare_temperature","branch_true","branch_false","multiply_price"} <= blocked)
                self.assertFalse(any(link.role == planner.ROLE for link in inventory(self.path)[0]))
            teacher.assert_not_called()

    def test_conflicting_dual_display_defers_and_carries_observations(self):
        reply = dict(id="fixture", route="inkling", finish_reason="eos", answer="Please check the display.",
                     prompt_rows=2, decode_rows=3, engine_timings={})
        with patch("moc_grounded.read_ocr",return_value=lines("150 °C","315 °F")) as observer, \
             patch("moc_client.native_control",return_value=reply) as teacher:
            row = self.request(PROMPT)
        self.assertEqual(row["route_kind"], "fallback")
        self.assertEqual(observer.call_count, 1)
        self.assertIn("disagree", teacher.call_args.kwargs["grounded_evidence"]["gate_reason"])
        self.assertNotIn("multiply_price", row["program"])

    def test_missing_price_port_sends_only_subtotal_to_teacher(self):
        (self.path / (contract_id(planner.RETAIL)+".apm")).unlink()
        self.store = RamAdmissions(self.path)
        reply = dict(id="fixture", route="inkling", finish_reason="eos", answer="USD 45.85.",
                     prompt_rows=2, decode_rows=3, engine_timings={})
        with patch("moc_grounded.read_ocr",return_value=lines("401 °F")), \
             patch("moc_client.native_control",return_value=reply) as teacher:
            row = self.request(PROMPT)
        self.assertEqual(row["route_kind"], "hybrid_subtasks")
        self.assertEqual(teacher.call_args.args[0], "At USD 6.55 per bag, what is the subtotal for 7 bags of oats before tax?")
        self.assertEqual(row["answer"], "401 °F, 7 bags of oats. USD 45.85.")
        self.assertEqual(row["prompt_rows"]+row["decode_rows"], 5)
        self.assertFalse(any(link.role == planner.ROLE for link in inventory(self.path)[0]))

    def test_capability_discovery_finds_alternate_owner_and_rejects_ties(self):
        original = self.store.lookup(planner.RETAIL)
        alternate = {**planner.RETAIL,"operation":"equivalent_oats_receipt"}
        self.store.admit(alternate,original["program"],original["provenance"],graph=original["graph"])
        trace = dict(directory_lookups=0,dendrite_hits=0)
        with self.assertRaisesRegex(ValueError,"found 2"):
            planner.resolve_port(self.store,trace)
        self.assertFalse(any(link.role == planner.ROLE for link in inventory(self.path)[0]))
        (self.path / (contract_id(planner.RETAIL)+".apm")).unlink()
        self.store = RamAdmissions(self.path)
        with patch("moc_grounded.read_ocr",return_value=lines("401 °F")),patch("moc_client.native_control") as teacher:
            first = self.request(PROMPT)
            endpoint = next(s for s in first["planner"]["steps"] if s["op"] == "resolve_subtotal")
            self.assertEqual(endpoint["target_contract"],alternate)
            self.assertTrue(endpoint["node_id"].startswith(contract_id(alternate)+"/"))
            self.assertEqual(self.request(PROMPT)["planner"]["dendrite_hits"],1)
            teacher.assert_not_called()

    def test_cold_store_falls_back_with_ocr(self):
        self.store = RamAdmissions(self.path/"empty")
        reply = dict(id="cold", route="inkling", finish_reason="eos", answer="401 °F, 7 bags, USD 45.85",
                     prompt_rows=8, decode_rows=3,engine_timings={})
        with patch("moc_grounded.read_ocr",return_value=lines("401 °F")) as observer, \
             patch("moc_client.native_control",return_value=reply) as teacher:
            row = self.request(PROMPT)
        self.assertEqual(row["route_kind"],"fallback")
        observer.assert_called_once()
        self.assertEqual(teacher.call_args.args[0],PROMPT)
        self.assertIn("OCR from the attached PNG",teacher.call_args.kwargs["grounded_evidence"])
        self.assertFalse(inventory(self.store.path)[0])

    def test_full_coverage(self):
        self.assertIsNotNone(planner.bind(PROMPT))
        self.assertIsNotNone(planner.bind(ORIGINAL["dependent"]))
        for text in (PROMPT.replace("If it is", "If either of them is"), PROMPT + " Also send an order.",
                     PROMPT.replace("400 °F","400 °C"), PROMPT.replace("three.","three bags of rice."),
                     PROMPT.replace("above","not above"), PROMPT.replace("6.55","6.555"),
                     PROMPT.replace("what is the temperature","what is twice the temperature")):
            self.assertIsNone(planner.bind(text), text)

    def test_independent_slots_scope_image_and_live_quote(self):
        quote = {"merchant":"Store","price":"2.50","currency":"USD","product":"Rolled oats","size":"one pound bag",
                 "page":"https://example.test/oats","fetched_utc":"2026-12-12T12:00:00+00:00"}
        for prompt in (ORIGINAL["independent"], ORIGINAL["retail_alone"]+" "+ORIGINAL["oven_alone"]):
            with patch("moc_grounded.read_ocr", return_value=lines("205 °C")) as observer, \
                 patch("moc_grounded_desktop.live_oat_quote", return_value=quote) as feed, \
                 patch("moc_client.native_control") as teacher:
                row=self.request(prompt)
            self.assertEqual(row["route_kind"], "independent_plan")
            self.assertEqual(observer.call_count, 1)
            self.assertEqual(feed.call_count, 1)
            teacher.assert_not_called()
            self.assertIn("401 °F", row["answer"])
            self.assertIn("USD 17.50", row["answer"])
            self.assertEqual(row["subtasks"][0]["prompt"], prompt.split("? ")[0]+"?" if prompt.startswith("What") else ORIGINAL["retail_alone"])


if __name__ == "__main__":
    unittest.main()
