"""Exercise the desktop admission and fallback path without calling a live model."""
from pathlib import Path
import os
import runpy
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from moc_admission import RamAdmissions
from moc_client import ask_moc
from moc_execution_routes import trace_label
from moc_request_map import observed, update_live_explanation


PROMPT = ("Explain why a metal spoon and a wooden spoon feel different to your hand even after both "
          "have been sitting in the same room all day. Describe each material and finish with a brief comparison.")
ANSWER = (
    "A metal spoon feels cold to your hand because metal conducts heat quickly. Heat flows from your warm hand "
    "into the cooler metal spoon. The skin at the contact point loses heat rapidly.\n\n"
    "A wooden spoon is a poor conductor of heat. It draws heat away from your hand slowly, so your skin stays warmer.\n\n"
    "In short, both spoons have the same starting temperature, but metal removes heat faster than wood."
)


def ordinary(prompt, answer=ANSWER):
    return {"route":"inkling","mode":"control","finish_reason":"eos","answer":answer,"id":"native-test-id",
            "prompt":prompt,"prompt_rows":55,"decode_rows":99,"engine_timings":{}}


class ExplanationInference(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {"ANPM_AUTO_SLEEP":"off", "ANPM_SLEEP_GENERATIONS":"auto"})
        env.start()
        self.addCleanup(env.stop)
        self.store = RamAdmissions(self.tmp.name)

    def query(self, prompt, **kwargs):
        return ask_moc(prompt, admissions_path=self.store, grounded=True, save=False, **kwargs)

    def test_ordinary_first_then_resident_explanation_without_teacher(self):
        native = ordinary(PROMPT)
        with patch("moc_client.native_control", return_value=native) as teacher:
            first = self.query(PROMPT)
            self.assertEqual((first["route"],first["answer"]),("inkling",ANSWER))
            self.assertEqual(first["admission"]["decision"],"admitted",first.get("admission"))
            self.assertEqual(trace_label(first),"Inkling + pathway learning")
            self.assertEqual(teacher.call_count,1)
            self.assertIs(teacher.call_args.kwargs["general_text"],True)
        with patch("moc_client.native_control",side_effect=AssertionError("unexpected teacher call")):
            again = self.query(PROMPT)
            subset = self.query("Why does the metal spoon feel colder to my hand?")
        for row in (again,subset):
            self.assertEqual((row["route"],row["prompt_rows"],row["decode_rows"]),("moc",0,0))
            self.assertTrue(row["explanation"]["groups"])
            self.assertIn("decoded",observed(row)["plan"])
            live = {}
            for stage in row["stages"]:
                update_live_explanation(live,stage)
            self.assertEqual(live["explanation"]["node_ids"],row["explanation"]["node_ids"])
            self.assertEqual([g["text"] for g in live["explanation"]["groups"]],
                             [g["text"] for g in row["explanation"]["groups"]])
        self.assertLess(len(subset["explanation"]["node_ids"]),len(again["explanation"]["node_ids"]))

    def test_incomplete_teacher_response_leaves_next_request_unlearned(self):
        incomplete=ordinary(PROMPT)
        incomplete["finish_reason"]="limit"
        with patch("moc_client.native_control",return_value=incomplete) as teacher:
            for _ in range(2):
                row=self.query(PROMPT)
                self.assertEqual(row["route"],"inkling")
                self.assertEqual(row["admission"]["decision"],"rejected")
            self.assertEqual(teacher.call_count,2)

    def test_import_rejects_mismatched_historical_teacher(self):
        import json
        p=Path(self.tmp.name)/"history.jsonl"
        p.write_text(json.dumps({"id":"old","route":"inkling","prompt":PROMPT,"answer":ANSWER,
                                 "native":ordinary("A different question")})+"\n")
        script=Path(__file__).resolve().parents[1]/"scripts/backfill-explanation.py"
        with self.assertRaises(ValueError):
            runpy.run_path(str(script))["load_observations"](p,["old"])
