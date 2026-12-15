"""First encounter, admitted transfer and bounded validation on the actual desktop request path."""
from fractions import Fraction
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import moc_client
import moc_temperature as skill


PUBLISHED = json.loads((ROOT / "benchmarks/moc-task-compounds-v1.json").read_bytes())["fresh"]
DIAL = next(case["prompt"] for case in PUBLISHED if case["id"] == "fresh-06")
GOOD = "175 °C = **347 °F**.\nConversion: Fahrenheit = Celsius × 9/5 + 32.\n175 × 9/5 = 315; then 315 + 32 = 347."
CLOCK = "2026-12-07T10:00:00+00:00"


def native_output(answer):
    return {"id": "teacher-check", "answer": answer, "route": "inkling", "finish_reason": "eos",
            "prompt_rows": 61, "decode_rows": 81, "engine_timings": {}}


class TemperatureTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "admissions.sqlite3"

    def request(self, prompt):
        return moc_client.ask_moc(prompt, admissions_path=self.db, desktop_clock=CLOCK, save=False)

    def test_cold_teacher_and_parameterized_warm_execution(self):
        with patch.object(moc_client, "native_control", return_value=native_output(GOOD)) as teacher:
            first = self.request(DIAL)
            warmed = self.request("Convert -12.5 °C to °F and show your work.")
            self.assertEqual(teacher.call_count, 1)
            self.assertTrue(teacher.call_args.kwargs["general_text"])
            self.assertIsNone(teacher.call_args.kwargs["max_tokens"])
            self.assertEqual(teacher.call_args.args[1].isoformat(), CLOCK)
        self.assertEqual((first["admission"]["decision"], first["route"]), ("admitted", "inkling"))
        self.assertEqual(first["answer"], GOOD)
        self.assertEqual(first["clock_source"], "fixed_desktop_clock")
        self.assertGreaterEqual(first["ordinary_wall_ms"], 0)
        self.assertNotIn("ordinary_wall_ms", warmed)
        self.assertEqual((warmed["admission"]["decision"], warmed["route"], warmed["prompt_rows"], warmed["decode_rows"]),
                         ("hit", "moc", 0, 0))
        self.assertEqual(warmed["answer"], "-12.5 °C = 9.5 °F. (-12.5 × 9/5) + 32 = 9.5.")
        self.assertEqual(warmed["program"], first["candidate_program"])
        stage = next(s for s in warmed["stages"] if s["name"] == "plan")
        self.assertEqual(stage["details"]["origin"], "supplied_skill")
        self.assertEqual(warmed["new_junctions"], [])
        with sqlite3.connect(self.db) as db:
            stored, program, evidence = db.execute("SELECT contract,program,provenance FROM procedures").fetchone()
        self.assertNotIn("175", stored + program)
        self.assertEqual(json.loads(stored)["arguments"], ["source temperature"])
        self.assertEqual(len(json.loads(evidence)["changed_inputs"]), 4)

    def test_extra_tasks_unbound_input_and_negation_cannot_use_skill(self):
        for prompt in (DIAL + " Then create an SVG.", "Do not " + DIAL, "Translate: '" + DIAL + "'",
                       "Convert Celsius to Fahrenheit and show your work.", "Convert 20 Celsius to Celsius.",
                       "Convert 7 or 8 Celsius to Fahrenheit.", "Convert 5 C to F and round to 100.",
                       "Convert 10 Celsius to Fahrenheit but also subtract 2 first.",
                       *(case["prompt"] for case in PUBLISHED if case["id"] != "fresh-06")):
            with self.subTest(prompt=prompt):
                self.assertIsNone(skill.bind(prompt))
        with patch.object(moc_client, "native_control", return_value=native_output(GOOD)) as teacher:
            self.request(DIAL)
            unsupported = self.request(DIAL + " Then create an SVG.")
        self.assertEqual(teacher.call_count, 2)
        self.assertEqual((unsupported["route"], unsupported["admission"]["decision"]), ("inkling", "unrecognized"))

    def test_failed_proofs_preserve_the_cold_contract(self):
        for answer in ("347°F", "F = C*9/5+32.", GOOD + "\nActually it is 348°F.",
                       GOOD.replace("315 + 32 = 347", "315 + 32 = 348"), GOOD.replace("9/5 + 32", "9/5 - 32"),
                       GOOD.replace("347 °F", "1/0 °F"), GOOD.replace("347 °F", "347 °C")):
            with self.subTest(answer=answer), patch.object(moc_client, "native_control", return_value=native_output(answer)):
                result = self.request(DIAL)
                self.assertEqual((result["route"], result["admission"]["decision"]), ("inkling", "rejected"))
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM procedures").fetchone()[0], 0)

    def test_request_contract_separates_direction_and_presentation(self):
        for prompt, teacher_text, expected in (
            ("Convert 32 Fahrenheit to Celsius and explain the conversion.", "32 °F = 0 °C.\nC = (F-32)*5/9.", "0 °C"),
            ("Convert 175 Celsius to Fahrenheit.", "347°F.", "347 °F"),
        ):
            with self.subTest(prompt=prompt), patch.object(moc_client, "native_control", return_value=native_output(teacher_text)) as teacher:
                first = self.request(prompt)
                second = self.request(prompt)
                self.assertEqual(teacher.call_count, 1)
                self.assertEqual((first["route"], second["route"]), ("inkling", "moc"))
                self.assertIn(expected, second["answer"])
        with patch.object(moc_client, "native_control", return_value=native_output(GOOD)):
            self.assertEqual(self.request(DIAL)["route"], "inkling")
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM procedures").fetchone()[0], 3)

    def test_reverse_nonterminating_result_stays_exact(self):
        b = skill.bind("What is 1 Fahrenheit in Celsius?")
        answer, value = skill.execute(skill.compose(b), b)
        self.assertEqual(value, Fraction(-155, 9))
        self.assertEqual(answer, "1 °F = -155/9 °C.")
        with self.assertRaises(ValueError):
            skill.execute(["render_temperature"], b)

    def test_reject_two_clock_sources(self):
        with self.assertRaises(ValueError):
            moc_client.ask_moc(DIAL, desktop_clock=CLOCK, instant=CLOCK, save=False)
