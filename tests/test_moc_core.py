"""Contract and artifact checks for the frozen compositional calendar engine."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_core import CalendarMoC, training_rows


class CalendarEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = CalendarMoC()
        cls.instant = datetime(2026, 12, 31, 15, 30, tzinfo=timezone.utc)

    def test_counterfactual_changes_binding_without_growing_graph(self):
        before = self.engine.fingerprint
        for zone, expected in (("Tokyo", "Saturday, 2027-01-02"), ("Los Angeles", "Friday, 2027-01-01")):
            p = f"In {zone}, give tomorrow's weekday and ISO date."
            observed = []
            r = self.engine.run(p, self.instant, on_event=observed.append)
            self.assertEqual(r["answer"], expected)
            self.assertEqual(r["stages"], observed)
            self.assertEqual(r["new_junctions"], [["shift_days", "weekday_iso"]])
            self.assertNotIn(r["program"], self.engine.graph["training_programs"])
            self.assertNotIn("2026", observed[0]["details"]["normalized"])
            self.assertFalse(observed[0]["details"]["clock_in_router_input"])
            self.assertEqual(self.engine.run(p,self.instant,variant="direct")["answer"], expected)
            self.assertFalse(self.engine.run(p,self.instant,variant="whole")["accepted"])
        self.assertEqual(self.engine.fingerprint, before)

    def test_whole_plan_control_accepts_complete_training_shape(self):
        p = "Show the weekday and ISO date for 2022-06-25."
        r = self.engine.run(p, self.instant, variant="whole")
        self.assertEqual(r["answer"], "Saturday, 2022-06-25")
        self.assertEqual(r["program"], ["explicit_date", "weekday_iso"])
        self.assertEqual(r["new_junctions"], [])

    def test_capabilities_are_limited_by_demonstrations(self):
        rows = [r for r in training_rows() if "weekday_iso" not in r.get("observed_program", ())]
        engine = CalendarMoC(self.engine.predictor, training_data=rows)
        result = engine.run("Give tomorrow's weekday and ISO date in Tokyo.", self.instant)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["reason"], "No compatible typed program")

    def test_artifact_roundtrip_and_incompatible_graph(self):
        obj = json.loads(json.dumps(self.engine.artifact()))
        loaded = CalendarMoC.from_artifact(obj)
        self.assertEqual(loaded.fingerprint, self.engine.fingerprint)
        obj["graph"]["training_programs"].clear()
        with self.assertRaises(ValueError):
            CalendarMoC.from_artifact(obj)

    def test_bad_inputs_abstain_before_execution(self):
        for text in ("Translate tomorrow's weekday and ISO date into French.",
                     "Give the ISO date for tomorrow in Los Angeles and Tokyo.",
                     "Give the ISO date for tomorrow in the unknown timezone.",
                     "Give the ISO date for 2023-02-29.",
                     "What was the date of my meeting yesterday?",
                     "Provide today's ISO date or tomorrow's ISO date.",
                     "Provide today's ISO date in Tokyo next month."):
            with self.subTest(text=text):
                result = self.engine.run(text, self.instant)
                self.assertFalse(result["accepted"])
                self.assertFalse(result["program"])

    def test_clock_and_zero_day(self):
        with self.assertRaises(ValueError):
            self.engine.run("give the iso date for today", datetime(2026,1,1))
        run = self.engine.run("Give the ISO date for today in UTC.", self.instant)
        self.assertEqual(run["answer"], "2026-12-31")
        self.assertFalse(any(e["name"]=="shift_days" for e in run["stages"]))


if __name__ == "__main__":
    unittest.main()
