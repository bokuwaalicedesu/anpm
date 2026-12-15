"""The inspector keeps foreground measurement and additional teaching work distinct."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_evidence import Study
from moc_phrase_view import load_phrases


class PhraseStudyViewTests(unittest.TestCase):
    def test_scoped_receipt_preserves_two_clocks_and_both_outcomes(self):
        row = dict(name="First observation", lesson={"status": "queued", "cue": "falls below"},
                   key="first", grade="Correct teacher", prompt="If the reading falls below 400 °F …",
                   expected={"intent":"calculate", "operator":"lt", "choice":False, "temperature":400,
                             "bags":3, "subtotal":"18.00"}, route="inkling", answer="400 °F, 3 bags, $18.00.",
                   correct=True, wall_ms=1700, prompt_rows=80, decode_rows=120)
        lesson = dict(context="current oven reading", cue="falls below", status="admitted", label="LT",
                      qualification=dict(reason="Both trials agreed", qualification_ms=2500, probe_positions=50,
                                         teacher_positions=250, probes=[], ordinary={"answer":row["answer"],
                                         "prompt_rows":80, "decode_rows":120}))
        rejected = {**lesson, "label":None, "status":"rejected", "cue":"is lower than"}
        study = Study(Path(__file__).parent, "Study", "Description")
        load_phrases(study, dict(cases=[row],training=[lesson,rejected]))
        trace = study.inspection["rows"][0]
        self.assertIn("Lesson queued", trace["values"])
        self.assertIn(("Time to serve", "1.70 s"), trace["details"])
        self.assertEqual([c["outcome"] for c in study.cases], ["Admitted","Rejected"])
        data = study.cases[0]["details"]
        self.assertEqual(data["additional_background_positions"], "50")
        self.assertEqual(data["total_teacher_positions_including_original_answer"], "250")
        self.assertEqual(data["qualification_time"], "2.50 s")
