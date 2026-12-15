"""Distinguish repeated logical visits from physical expert banks when auditing a probe."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from corpus_expert_audit import read_phase, summarize


class ExpertAuditTests(unittest.TestCase):
    def test_repeated_physical_bank(self):
        data = {"rows": 1, "argmax_checked": 0, "argmax_matched": 0, "counts_by_cache_slot": [[1, 0], [1, 0]]}
        physical, logical = read_phase(data, {0: 0, 1: 0}, 2, 1)
        self.assertEqual(physical, {(0, 0): 2})
        self.assertEqual(logical, {(0, 0): 1, (1, 0): 1})
        data["counts_by_cache_slot"] = [[2, 0], [1, 0]]
        with self.assertRaises(ValueError):
            read_phase(data, {0: 0, 1: 0}, 2, 1)

    def test_decode_and_second_case_marginal(self):
        inputs = {"model_sha256": "m", "manifest_sha256": "s", "cases": []}
        report = {"model_sha256": "m", "device": "toy", "n_experts": 128, "selected": 8, "n_slots": 48,
                  "visits": [{"cache_index": i, "physical_layer": i % 24} for i in range(48)], "cases": []}
        for i in range(2):
            record = {"id": str(i), "request_id": str(i)}
            inputs["cases"].append({**record, "source_subset": "unit", "prompt_rows": 1, "decode_rows": 0})
            report["cases"].append({**record, "prompt": {"rows": 1, "argmax_checked": 1, "argmax_matched": 1,
                "counts_by_cache_slot": [[1]*8 + [0]*120 for _ in range(48)]},
                "decode": {"rows": 0, "argmax_checked": 0, "argmax_matched": 0,
                           "counts_by_cache_slot": [[0]*128 for _ in range(48)]}})
        result = summarize(report, inputs)
        self.assertEqual(result["in_corpus_order"][0]["prompt"]["first_seen_physical"], 24*8)
        self.assertEqual(result["in_corpus_order"][1]["prompt"]["first_seen_physical"], 0)
        self.assertEqual(result["totals"]["both"]["physical"]["selected_once"], 0)
        self.assertEqual(result["totals"]["both"]["logical"]["observed"], 48*8)
        self.assertEqual(result["totals"]["both"]["selected_assignments"], 2*48*8)
        self.assertEqual(result["totals"]["decode"]["logical"]["never_selected"], 48*128)
