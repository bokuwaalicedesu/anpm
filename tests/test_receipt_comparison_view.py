import copy
import json
from pathlib import Path
import unittest

from moc_evidence import manifest
from moc_experiment_assets import asset_files, asset_views
from moc_receipt_view import focus

HERE=Path(__file__).resolve().parents[1]/"docs/experiments/2026-12-13-tax-consolidation"


class ReceiptViewTests(unittest.TestCase):
    def test_drawn_reference_matches_encoded_source_and_consumer_in_each_layout(self):
        for arm, label in (("before",None),("after","Subtotal × rate"),
                           ("shadow-14B","Divide by 10000"),("shadow-18B","Add 5000")):
            graph=json.loads((HERE/"receipts"/arm/"economics-graph.json").read_bytes())
            view=focus(graph)
            self.assertEqual(view["shared_operations"],[label] if label else [])
            actual=[(e["source"],e["target"]) for e in graph["edges"] if e["kind"]=="shared"]
            shown=[(e["source"],e["target"]) for e in view["edges"] if e["kind"]=="shared"]
            self.assertEqual(shown,actual)
            self.assertSetEqual({n["id"] for n in view["nodes"]},
                                {n["id"] for n in graph["nodes"] if n["kind"] in ("operation","output")})

    def test_archived_comparison_matches_measurements_and_assets(self):
        study=manifest(HERE/"desktop-study.json")
        self.assertEqual(len(study.inspection["rows"]),4)
        self.assertEqual(len(study.pairs),3)
        self.assertEqual(len(study.cases),36)
        self.assertTrue(all(row["correct"] for row in study.cases))
        self.assertEqual(len(asset_views(HERE)),3)
        self.assertEqual(len(asset_files(HERE)),3)
        self.assertTrue(all(len(sides)==4 for sides in asset_files(HERE).values()))
