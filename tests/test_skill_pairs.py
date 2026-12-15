"""Contract tests for publishing the two timed requests and grading available evidence."""
from pathlib import Path
import runpy
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
BENCH = runpy.run_path(str(ROOT / "scripts/bench-skill-pairs.py"))


class PairedBenchmarkTests(unittest.TestCase):
    def test_missing_source_stays_ungraded_even_with_plausible_answer(self):
        g = BENCH["grade"]("fresh-01", {"answer": "Eight bags cost $36."})
        self.assertIsNone(g["pass"])

    def test_temperature_requires_completed_value_and_method(self):
        grade = BENCH["grade"]
        answer = "175 °C equals 347 °F. Multiply by 1.8 and add 32."
        self.assertTrue(grade("fresh-06", {"answer": answer})["pass"])
        for record in ({"answer": answer, "native": {"finish_reason": "limit"}},
                       {"answer": answer.replace("347", "337")}, {"answer": "347 °F."}):
            self.assertFalse(grade("fresh-06", record)["pass"])

    def test_ticket_checks_text_inside_svg(self):
        grade = BENCH["grade"]
        self.assertTrue(grade("fresh-11", {"answer": '<svg><text>Tuesday</text></svg>'})["pass"])
        for text in ("Tuesday <svg><text>Monday</text></svg>", "<svg><desc>Tuesday</desc></svg>",
                     "<svg><text>Tuesday</text>"):
            self.assertFalse(grade("fresh-11", {"answer": text})["pass"])

    def test_mismatched_teacher_inputs_reject_pair(self):
        check = {"prompt_ids_sha256": "abc", "rendered_sha256": "foo", "output_ids_sha256": "output"}
        row = {"id": "comparison", "baseline": {"native_check": check},
               "candidate": {"native_check": {**check, "prompt_ids_sha256": "changed"}}}
        with self.assertRaisesRegex(ValueError, "different prompt"):
            BENCH["complete"]({"cases": [row]})
