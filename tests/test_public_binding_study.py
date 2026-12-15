"""Source-label extraction and independent controls for the public binding study."""
import json
from pathlib import Path
from runpy import run_path
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from moc_evidence import manifest
from moc_execution_routes import route_label
from moc_public_binding_grade import summarize


class PublicBindingStudyTests(unittest.TestCase):
    def test_reference_comes_from_indicated_aqua_option(self):
        scalar = run_path(str(SCRIPTS / "prepare-public-binding.py"))["scalar"]
        row = {"correct": "B", "options": ["A)70", "B)B)$1,234.50", "C)80", "D)90", "E)100"]}
        self.assertEqual(scalar("aqua", row), "1234.50")
        row["options"][1] = "C)1,234.50"
        self.assertIsNone(scalar("aqua", row))
        row["options"][1] = "B)1,234.50 or 1,237.50"
        self.assertIsNone(scalar("aqua", row))

    def test_direct_call_paired_with_defer_has_distinct_cost_scope(self):
        report = run_path(str(SCRIPTS / "report-automatic-binding.py"))
        row = {"id":"sample", "prompt":"Fixture question", "served":False, "elapsed_ms":0.25,
               "grade":{"id":"sample", "outcome":"correct_deferral", "supported":False,
                        "served":False, "family":"fixture"}}
        direct = {"case_id":"sample", "prompt":row["prompt"], "route":"inkling", "positions":40,
                  "elapsed_ms":100, "answer":"Recorded direct response"}
        arms = {}
        for name, positions in zip(report["ARMS"], (0, 10, 11, 21), strict=True):
            summary = summarize([row["grade"]], positions)
            summary.update(incremental_correct=0, incremental_per_1000=None if positions == 0 else 0)
            arms[name] = {"rows":[row], "summary":summary}
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name, payload in {"evaluation":{"arms":arms},
                                  "controls":{"rows":[direct]},
                                  "qualification":{"complete":True, "results":[]}}.items():
                (folder / (name + ".json")).write_text(json.dumps(payload))
            target = folder / "desktop-study.json"
            target.write_text(json.dumps(report["build"](folder)))
            study = manifest(target)
        first, second = (study.pairs[0][key] for key in ("baseline","candidate"))
        self.assertEqual(route_label(first), "Inkling only")
        self.assertIn("would defer", route_label(second))
        self.assertEqual(second["timing_scope"], "CPU routing decision only")
        self.assertEqual((first["positions"], second["positions"]), (40, 0))
        self.assertTrue(any(v["value"] == "Undefined" for v in study.metrics))


if __name__ == "__main__":
    unittest.main()
