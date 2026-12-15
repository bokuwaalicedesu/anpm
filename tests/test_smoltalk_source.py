import json
import runpy
import unittest
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GRADER = runpy.run_path(str(ROOT / "scripts/grade-smoltalk-pilot.py"))
SOURCE = runpy.run_path(str(ROOT / "scripts/prepare-smoltalk-pilot.py"))
RULES = json.loads(GRADER["RUBRIC"].read_bytes())["cases"]


class PublicCorpusChecks(unittest.TestCase):
    def test_frozen_inputs_contain_only_the_first_user_message(self):
        raw = GRADER["PILOT"].read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), SOURCE["FROZEN_MANIFEST"])
        plan = json.loads(raw)
        self.assertEqual(len(plan["examples"]), 6)
        for example in plan["examples"]:
            self.assertEqual(example["messages"], [{"role": "user", "content": example["prompt"]}])
            self.assertEqual(sha256(example["prompt"].encode()).hexdigest(), example["prompt_sha256"])
        self.assertEqual(sha256(GRADER["RUBRIC"].read_bytes()).hexdigest(), GRADER["RUBRIC_SHA"])

    def test_code_needs_correct_behavior_on_changed_inputs(self):
        rule = RULES["self-oss-instruct-0000"]
        for expression, status in [
            ("8", "failed"),
            ("a*b*c", "passed"),
            ("open('unavailable')", "ungraded"),
        ]:
            result = GRADER["isolated_code"]("def max_volume(a,b,c):\n return " + expression, rule)
            self.assertEqual(result["outcome"], status)
        rule = RULES["self-oss-instruct-0002"]
        result = GRADER["isolated_code"]("def add(a):\n return [sum(x for x in a if x%2==0)]", rule)
        self.assertEqual(result["outcome"], "failed")
        self.assertFalse(result["checks"][-1]["passed"])
        self.assertTrue(all(x["passed"] for x in result["checks"][:-1]))

    def test_grade_only_a_final_numeric_result(self):
        fn = GRADER["numerical_verdict"]
        self.assertEqual(fn(r"So the speed is \boxed{16\,\text{mph}}.", 16)["outcome"], "passed")
        self.assertEqual(fn("Possibly 9; final answer 6.", 9)["outcome"], "failed")
        self.assertEqual(fn("It could be 9 with different conditions.", 9)["outcome"], "ungraded")
