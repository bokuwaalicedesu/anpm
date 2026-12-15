"""CLI and desktop-artifact contract tests. All teacher responses in this file are offline fixtures."""

from contextlib import redirect_stdout
import importlib.util
from io import StringIO
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location(
    "curriculum_experiment_driver", SCRIPTS / "bench-continual-composition.py"
)
driver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(driver)


def answer(example, endpoint=None, *, policy=None):
    text = {"flat_fee": "USD 71\n64 + 7 = 71", "discount": "USD 68\n80 - 80 * 0.15 = 68"}.get(
        example.get("operation"), "USD 96"
    )
    return {
        "id": "fixture",
        "answer": text,
        "finish_reason": "eos",
        "prompt_rows": 1,
        "positions": 3,
        "elapsed_ms": 2.0,
    }


class ContinualExperimentModes(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.store = self.root / "memory"

    def run_mode(self, mode, name, *args):
        output = self.root / name
        argv = ["study", "--mode", mode, "--output", str(output), "--store", str(self.store), *args]
        with (
            patch.object(driver, "environment", return_value={"fixture": True}),
            patch.object(driver, "teacher", side_effect=answer) as mock,
            patch.object(sys, "argv", argv),
            redirect_stdout(StringIO()),
        ):
            driver.main()
        manifest = json.loads((output / "desktop-study.json").read_bytes())
        self.assertEqual("continual", manifest["iteration"])
        self.assertTrue(all((output / p).is_file() for p in manifest["sources"]))
        self.assertEqual("complete", json.loads((output / "run.json").read_bytes())["status"])
        if mode in ("compare", "inkling-only"):
            self.assertTrue(
                all(call.kwargs["policy"] == driver.AMOUNT_POLICY for call in mock.call_args_list)
            )
        return output, manifest, mock.call_count

    def test_train_resume_compose_and_fallback(self):
        _, _, calls = self.run_mode("train", "initial")
        self.assertEqual(2, calls)
        _, manifest, calls = self.run_mode("train", "repeat")
        self.assertEqual(0, calls)
        self.assertIn("2 were restored", manifest["overview"]["result"])
        q = "A purchase starts at USD 120. Add a fixed handling fee of USD 8, then apply a 25% discount. What is the final total?"
        output, _, calls = self.run_mode("compare", "hit", "--prompt", q)
        self.assertEqual(1, calls)  # only the independent baseline
        trace = json.loads((output / "composition-trace.json").read_bytes())
        self.assertEqual("USD 96.00", trace["anpm"]["answer"])
        self.assertEqual(2, len(trace["pathways"]))
        self.assertEqual(1, len(trace["bridges"]))
        self.assertTrue(all((output / p).is_file() for p in trace["anpm"]["assets"]))
        single = (
            "A purchase starts at USD 120. Add a fixed handling fee of USD 8. What is the final total?"
        )
        output, _, calls = self.run_mode("compare", "single", "--prompt", single)
        one = json.loads((output / "composition-trace.json").read_bytes())
        self.assertEqual(
            (1, 1, [], "USD 128.00"),
            (calls, len(one["pathways"]), one["bridges"], one["anpm"]["answer"]),
        )
        _, manifest, calls = self.run_mode("compare", "miss", "--prompt", "How much is this?")
        self.assertEqual(2, calls)
        self.assertEqual("ANPM → Inkling fallback", manifest["pairs"][0]["candidate"]["route"])

    def test_selected_store_honors_budget_and_checkpoint_policies(self):
        options = {
            "ANPM_RAM_BUDGET_BYTES": "2048",
            "ANPM_SYNC_POLICY": "batch",
            "ANPM_SYNC_BATCH": "7",
            "ANPM_SYNC_RULES": json.dumps(
                {"roots": {"money": "manual"}, "operations": {"money.flat_fee": "always"}}
            ),
            "ANPM_CHECKPOINT_DIR": str(self.root / "unused"),
        }
        with patch.dict(os.environ, options):
            output, _, _ = self.run_mode("train", "policy")
        run = json.loads((output / "run.json").read_bytes())
        self.assertEqual(str(self.store), run["store"])
        self.assertFalse((self.root / "unused").exists())
        for name in ("initial_memory", "final_memory"):
            snapshot = run[name]
            self.assertEqual(
                (2048, "batch", 7),
                (snapshot["budget_bytes"], snapshot["sync_policy"], snapshot["batch_size"]),
            )
            self.assertEqual({"money": "manual"}, snapshot["root_policies"])
            self.assertEqual({"money.flat_fee": "always"}, snapshot["operation_policies"])
        self.assertEqual(2, run["final_memory"]["checkpoint_records"])

    def test_fallback_trace_keeps_executed_first_path(self):
        import moc_money_composition

        self.run_mode("train", "taught")
        evaluate = moc_money_composition.evaluate

        def fail_second(graph, amount, parameter, record_id, source=None):
            if source is not None:
                raise ValueError("second pathway failed")
            return evaluate(graph, amount, parameter, record_id, source)

        q = "A purchase starts at USD 120. Add a fixed handling fee of USD 8, then apply a 25% discount. What is the final total?"
        with patch("moc_money_composition.evaluate", side_effect=fail_second):
            output, _, calls = self.run_mode("compare", "partial", "--prompt", q)
        trace = json.loads((output / "composition-trace.json").read_bytes())
        self.assertEqual(2, calls)
        self.assertEqual("ANPM → Inkling fallback", trace["anpm"]["route"])
        self.assertFalse(trace["anpm"]["accepted"])
        self.assertEqual("USD 96", trace["anpm"]["answer"])
        self.assertEqual(1, len(trace["pathways"]))
        path = trace["pathways"][0]
        self.assertEqual(("flat_fee", "128"), (path["operation"], path["output_value"]))
        self.assertEqual(trace["nodes"], path["nodes"])
        self.assertFalse(trace["bridges"])

    def test_model_digest_rechecked_after_file_change(self):
        model = self.root / "fixture.gguf"
        with patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.root)}):
            model.write_bytes(b"old")
            self.assertEqual(hashlib.sha256(b"old").hexdigest(), driver.model_digest(model)[0])
            self.assertIn("previously", driver.model_digest(model)[1])
            model.write_bytes(b"new")
            self.assertEqual(
                (hashlib.sha256(b"new").hexdigest(), "hashed for this launch"),
                driver.model_digest(model),
            )

    def test_bypass_without_opening_a_store(self):
        output, _, calls = self.run_mode("inkling-only", "control", "--prompt", "How much is this?")
        self.assertEqual(1, calls)
        self.assertFalse(self.store.exists())
        trace = json.loads((output / "composition-trace.json").read_bytes())
        self.assertEqual("ANPM bypassed", trace["anpm"]["route"])
        self.assertIsNone(trace["anpm"]["elapsed_ms"])
        self.assertFalse(trace["anpm"]["assets"])
