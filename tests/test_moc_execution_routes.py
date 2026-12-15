"""Verify route accounting against measured paired trials and teaching traces."""
import json
from pathlib import Path
from statistics import median
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_evidence import DEFAULT_ARCHIVE, load_studies
from moc_execution_routes import NAMES, route_groups, route_label


class ExecutionRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        studies, errors = load_studies()
        if errors:
            raise AssertionError(errors)
        cls.studies = {s.folder.name: s for s in studies}

    def groups(self, suffix):
        return route_groups(self.studies["2026-12-07-" + suffix].route_samples)

    def test_percentage_matches_the_same_ordinary_rows_by_case(self):
        raw = json.loads((DEFAULT_ARCHIVE / "2026-12-07-ram-pathways/runtime.json").read_text())
        groups = {g["route"]: g for g in self.groups("ram-inference")}
        self.assertEqual({k: g["count"] for k, g in groups.items()},
                         {"Inkling only": 24, "ANPM only": 9, NAMES["fallback"]: 15, NAMES["teacher_learning"]: 3})
        for route, flag in (("ANPM only", "moc"), (NAMES["fallback"], "inkling")):
            records = [c for c in raw["cases"] if c["hybrid"]["route"] == flag]
            ordinary = [c["direct"]["elapsed_ms"] for c in records]
            group = groups[route]
            self.assertEqual(group["matched"], len(records))
            self.assertEqual([r["id"] for r in group["rows"]], [r["id"] for r in records])
            self.assertEqual(group["ref_total_ms"], sum(ordinary))
            self.assertEqual(group["ref_median_ms"], median(ordinary))
            self.assertEqual(group["total_ms"], sum(c["hybrid"]["elapsed_ms"] for c in records))
        self.assertIsNone(groups[NAMES["teacher_learning"]]["ref_total_ms"])

    def test_first_encounter_and_nested_ordinary_call_are_separate(self):
        groups = self.groups("skill-pairs")
        learning = next(g for g in groups if g["route"] == NAMES["teacher_learning"])
        self.assertEqual(learning["series"], "First encounter")
        self.assertEqual(learning["count"], 1)
        self.assertIn("within first encounter", learning["reference_scope"])
        self.assertGreater(learning["total_ms"], learning["ref_total_ms"])
        self.assertEqual([(g["route"], g["count"]) for g in groups if g["series"].startswith("Second")],
                         [(NAMES["fallback"], 5), ("ANPM only", 1)])

    def test_direct_tool_and_budget_arms_keep_their_identity(self):
        budget = self.groups("percentage-budget")
        self.assertEqual([(g["route"], g["count"]) for g in budget], [("Inkling only", 12)] * 2)
        self.assertNotEqual(budget[0]["series"], budget[1]["series"])
        self.assertEqual(budget[0]["total_ms"], budget[1]["ref_total_ms"])
        self.assertTrue(any(r["id"] == "T4" and r["elapsed_ms"] > 0 for r in budget[0]["rows"]))
        supported = self.groups("six-supported")
        assisted = [g for g in supported if g["matched"]]
        self.assertEqual({g["route"]:g["count"] for g in assisted},
                         {"Inkling + vision":3, "Inkling + tools":2, "Inkling only":1})
        self.assertEqual(route_label({"elapsed_ms":0.001}), "Unrecorded route")

    def test_warm_wall_times_keep_history_modes_and_trials_separate(self):
        groups = self.groups("pathway-latency")
        self.assertEqual({g["series"]:g["count"] for g in groups if g["series"].startswith("History")},
                         {"History on":360, "History off":360})
        self.assertEqual(sum(g["matched"] for g in groups), 24)
