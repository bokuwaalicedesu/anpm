from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import moc_portable_teaching as harness
from moc_goods_apps import context
from moc_goods_sharing import rewrite_program
from moc_portable_capabilities import Capability
from moc_ram import RamAdmissions

MODEL = {"adapter": "test", "model": "unit-test-model"}
SUBTOTAL = {"implementation": "def extend(a,b):\n return a*b"}
LEVY = {"implementation": "def levy(a,b):\n tax=(a*b+5000)//10000\n return tax,a+tax"}


def receipt(proposal, request_id="test-only-1"):
    return {
        "id": request_id,
        "teacher_identity": MODEL,
        "structured": proposal,
        "answer": json.dumps(proposal),
        "finish_reason": "eos",
        "usage": {"kind": "unavailable"},
        "elapsed_ms": None,
    }


class TeachingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = RamAdmissions(directory.name)
        self.enterContext(patch.dict(os.environ, {"ANPM_AUTO_SLEEP": "off", "ANPM_ROUTER_TEACHING": "off"}))
        self.enterContext(patch("moc_connected_teacher.teacher_configuration", return_value=MODEL))
        self.enterContext(patch.object(harness, "guarded_training", side_effect=lambda: nullcontext(Mock())))

    def submit(self, capability, key, proposal, **kw):
        return harness.submit_lesson(self.store, capability, key, proposal, receipt(proposal), **kw)

    def test_two_submissions_need_both_dependencies_on_new_values(self):
        query = "How much tax and total for 3 pencils at $2.75 each with 7.25% sales tax?"
        for cap, lesson, proposal in (
            ("line_subtotal", "first", SUBTOTAL),
            ("exclusive_tax", "second", LEVY),
        ):
            self.assertEqual(harness.offline_answer(self.store, query)["status"], "deferred")
            self.assertEqual(self.submit(cap, lesson, proposal)["status"], "admitted")
            self.assertTrue(harness.verify_installed(self.store, lesson))
        result = harness.offline_answer(self.store, query)
        self.assertEqual(result["outputs"], dict(subtotal_cents=825, tax_cents=60, total_cents=885))
        self.assertEqual(result["connections"][0]["value"], 825)
        self.assertEqual(result["teacher_calls"], 0)
        self.assertIn("$8.85", result["answer"])
        for question in (
            query + " plus shipping",
            query.replace("7.25%", "107.25%"),
            query.replace("tax?", "tax included?"),
        ):
            self.assertEqual(harness.offline_answer(self.store, question)["status"], "deferred")
        old = self.store.lookup(context("economics"))["program"]
        shared = rewrite_program(context("economics"), old)
        self.assertIsNotNone(shared)
        record = self.store.lookup(context("economics"))
        with patch.object(self.store, "lookup", return_value={**record, "program": shared}):
            self.assertTrue(harness.verify_installed(self.store, "second"))

    def test_interrupted_publication_reuses_observed_response(self):
        with patch("moc_connected_teacher.request_teacher", return_value=receipt(SUBTOTAL)) as teacher:
            with patch.object(harness, "record_trial", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    harness.teach(self.store, "line_subtotal", "crash")
            fresh = RamAdmissions(self.store.path)
            self.assertEqual(harness.describe(fresh)["generation"], 1)
            self.assertEqual(harness.teach(fresh, "line_subtotal", "crash")["status"], "admitted")
            self.assertEqual(teacher.call_count, 1)
            self.assertFalse((self.store.path / harness.ROOT / "installing.json").exists())

    def test_concurrent_job_only_calls_model_once(self):
        with patch("moc_connected_teacher.request_teacher", return_value=receipt(SUBTOTAL)) as model:
            with ThreadPoolExecutor(max_workers=3) as pool:
                rows = list(
                    pool.map(lambda _: harness.teach(self.store, "line_subtotal", "same-id"), range(3))
                )
        self.assertEqual(model.call_count, 1)
        self.assertEqual(rows, [rows[0]] * 3)
        self.assertEqual(harness.describe(self.store)["generation"], 1)

    def test_revision_is_bounded_and_reuses_recorded_response(self):
        wrong = {"implementation": "def extend(a,b):\n return a + b"}
        with patch(
            "moc_connected_teacher.request_teacher",
            side_effect=[
                receipt(wrong),
                receipt({"subtotal_cents": "unit_price_cents * quantity"}, "second"),
            ],
        ) as teacher:
            result = harness.train(self.store, "line_subtotal", "lesson", attempts=3)
            self.assertEqual([a["status"] for a in result["attempts"]], ["withheld", "admitted"])
            self.assertEqual(teacher.call_args.kwargs["response_schema"]["required"], ["subtotal_cents"])
            messages = teacher.call_args.args[0]
            self.assertIn("independent checks", messages[-1]["content"])
            self.assertIn(wrong["implementation"], json.loads(messages[-2]["content"])["implementation"])
            self.assertEqual(harness.train(self.store, "line_subtotal", "lesson"), result)
            self.assertEqual(teacher.call_count, 2)

    def test_stale_proposal_and_modified_resubmission(self):
        self.submit("line_subtotal", "first", SUBTOTAL, expected_generation=0)
        result = self.submit("exclusive_tax", "stale", LEVY, expected_generation=0)
        self.assertEqual(result["status"], "withheld")
        self.assertEqual(harness.describe(self.store)["generation"], 1)
        with self.assertRaisesRegex(ValueError, "different teacher observation"):
            self.submit("line_subtotal", "first", {"implementation": "other"}, expected_generation=0)
        with self.assertRaisesRegex(ValueError, "teacher receipt"):
            harness.submit_lesson(self.store, "exclusive_tax", "invalid", LEVY, None)

    def test_two_expression_response_reuses_same_integer_verifier(self):
        fields = {
            "tax_cents": "(subtotal_cents * rate_bps + 5000) // 10000",
            "total_cents": "subtotal_cents + tax_cents",
        }
        variants = [
            {**fields, "tax_cents": "subtotal_cents * rate_bps // 10000"},
            {**fields, "total_cents": "subtotal_cents - tax_cents"},
            {**fields, "tax_cents": "subtotal_cents = 3"},
            {**fields, "total_cents": "subtotal_cents + 3; ignored = 0"},
        ]
        for i, proposal in enumerate(variants):
            self.assertEqual(self.submit("exclusive_tax", f"wrong-{i}", proposal)["status"], "withheld")
        first = self.submit("exclusive_tax", "two-fields", fields)
        self.assertEqual(first["status"], "admitted")
        self.assertEqual(first["code_bytes"], len(harness._cap("exclusive_tax").compile(LEVY)))
        self.assertTrue(harness.verify_installed(self.store, "two-fields"))

    def test_bare_one_line_teacher_function_without_trailing_newline(self):
        proposal = {"implementation": "def extend(price, count): return price * count"}
        self.assertEqual(self.submit("line_subtotal", "one-line", proposal)["status"], "admitted")

    def test_fresh_domain_uses_same_harness(self):
        schema = {
            "type": "object",
            "properties": {"value": {"type": "integer"}},
            "required": ["value"],
            "additionalProperties": False,
        }
        cap = Capability(
            "new_domain",
            "test-v1",
            {"domain": "test", "operation": "constant"},
            "test_claim",
            (),
            ("answer",),
            "Teach a one-byte constant",
            schema,
            lambda p: bytes([p["value"]]),
            lambda code: {"target": code == b"*", "control": len(code) == 1},
        )
        with (
            patch("moc_portable_capabilities.import_module", return_value=Mock(provide=lambda: [cap])),
            patch.dict(os.environ, {"ANPM_TEACHING_PLUGINS": "trusted_test_fixture:provide"}),
        ):
            result = self.submit("new_domain", "other-contract", {"value": 42})
            self.assertEqual(result["code_bytes"], 1)
            self.assertTrue(harness.verify_installed(self.store, "other-contract"))
            self.assertEqual(harness.describe(self.store)["lessons"], {"other-contract": "new_domain"})
        with self.assertRaisesRegex(ValueError, "Unknown registered capability"):
            harness.verify_installed(self.store, "other-contract")
