"""Exercise desktop study discovery and grading without starting inference."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_evidence import DEFAULT_ARCHIVE, case_status, load_studies
from moc_research_desktop import compared_score, repeat_route_fields


class EvidenceTests(unittest.TestCase):
    def test_subtask_study_uses_observed_clauses_and_measured_positions(self):
        with tempfile.TemporaryDirectory() as tmp:
            study_dir = Path(tmp) / "2026-12-12-subtask-learning"
            study_dir.mkdir()
            row = dict(id="mixed", label="Mixed request", group="Percentage", prompt="Known || New", route="Mixed",
                       answer="180 and 220", reason="One clause needed Inkling", decision="subtasks",
                       passed=True, wall_ms=8000, prompt_rows=12, decode_rows=23,
                       teacher_calls=[dict(submitted="New")], checkpoints_before=["one"], checkpoints_after=["one","two"])
            (study_dir / "results.json").write_text(json.dumps(dict(schema=1, cases=[row], checks={})))
            studies, errors = load_studies(Path(tmp))
            self.assertEqual(errors, [])
            self.assertEqual(studies[0].iteration, "subtask-learning")
            self.assertIn("12 prompt + 23 decode", studies[0].metrics[0]["scope"])
            self.assertEqual(studies[0].cases[0]["details"]["teacher_received"], "New")
            self.assertEqual(case_status(studies[0].cases[0]), "Correct")

    def test_paired_comparison_uses_a_common_denominator(self):
        self.assertEqual(compared_score("0/6 → 6/6"), (0, 6, 6))
        for value in ("6/6", "3/4 → 6/6", "3/0 → 6/0", "8/6 → 6/6", "40 → 120 B"):
            self.assertIsNone(compared_score(value))

    def test_paired_route_reasons_come_from_the_gate(self):
        rows = json.loads((DEFAULT_ARCHIVE / "2026-12-07-skill-pairs/desktop-study.json").read_bytes())["cases"]
        details = {row["details"]["case_id"]: dict(repeat_route_fields(row["details"])) for row in rows}
        self.assertIn("current price feed", details["fresh-01"]["Input missing in this experiment"])
        self.assertIn("first encounter", details["fresh-01"]["Why Inkling answered"])
        self.assertIn("non-calendar", details["fresh-11"]["Recorded gate reason"])
        self.assertIn("token limit", details["fresh-11"]["After fallback"])
        self.assertIn("Steps executed", details["fresh-06"])
        self.assertNotIn("Why Inkling answered", details["fresh-06"])

    def test_revision_beside_parent_is_a_separate_experiment_in_same_architecture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            study = root / "parent"
            revision = study / "revision"
            revision.mkdir(parents=True)
            for folder, title in ((study, "Parent"), (revision, "Revision")):
                data = dict(schema="anpm.desktop-study.v1", title=title, description="Test",
                            iteration="context-roots", metrics=[], method=[], sources=[], cases=[])
                (folder / "desktop-study.json").write_text(json.dumps(data))
            studies, errors = load_studies(root)
            self.assertFalse(errors)
            self.assertEqual({(s.title,s.iteration) for s in studies},
                             {("Parent","context-roots"), ("Revision","context-roots")})

    def test_partial_and_empty_facet_predictions(self):
        def outcome(expected, predicted):
            return case_status(dict(expected=expected, predicted=predicted, correct=set(expected) == set(predicted)))
        self.assertEqual(outcome(["lookup","compute"], ["compute"]), "Partial")
        self.assertEqual(outcome(["compute"], []), "Abstained")
        self.assertEqual(outcome([], []), "Correct abstention")
        self.assertEqual(outcome([], ["compute"]), "Incorrect")

    def test_archive_adapters_keep_old_study_counts_and_units(self):
        studies, errors = load_studies(DEFAULT_ARCHIVE)
        self.assertEqual(errors, [])
        studies = {s.title:s for s in studies}
        frozen = {r["label"]:r for r in studies["Frozen composition and controls"].metrics}
        self.assertEqual(frozen["Inkling positions avoided"]["value"], "41.62%")
        self.assertIsNone(frozen["Neural-operation NCAR"]["value"])
        self.assertEqual(len(studies["Teacher-first pathway admission"].cases), 2)
        article = studies["Inkling article · local trials"]
        omissions = [r for r in article.cases if case_status(r) == "Omitted"]
        self.assertEqual(len(omissions), 6)
        pilot = studies["Context router · pilot"]
        self.assertEqual(sum(r["group"] == "Fresh compounds" for r in pilot.cases), 6)

    def test_malformed_study_does_not_hide_working_or_absent_studies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(load_studies(root), ([], []))
            for name, payload in (("working", dict(schema="anpm.desktop-study.v1", title="Trial", description="",
                                                    metrics=[], cases=[], method=[], sources=[])),
                                  ("incomplete", dict(schema="anpm.desktop-study.v1"))):
                (root/name).mkdir()
                (root/name/"desktop-study.json").write_text(json.dumps(payload))
            studies, errors = load_studies(root)
            self.assertEqual([s.title for s in studies], ["Trial"])
            self.assertEqual(len(errors), 1)
