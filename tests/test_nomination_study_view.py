import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_evidence import load_studies
from moc_nomination_view import NOMINATION_REPORT


class NominationStudyViewTests(unittest.TestCase):
    def test_half_measured_pair_is_visible_as_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / NOMINATION_REPORT
            path.parent.mkdir()
            path.write_text(json.dumps({"cases":[{"name":"pending", "before":{"grade":"Teacher fallback"}}]}))
            studies, errors = load_studies(root)
            self.assertFalse(errors)
            self.assertEqual(studies[0].inspection["rows"], [])
            self.assertIn("0 of 1 pairs measured", studies[0].overview["result"])

    def test_teacher_fallback_and_learned_abstention_have_separate_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / NOMINATION_REPORT
            path.parent.mkdir()
            fallback = dict(route="inkling", grade="Teacher fallback", answer="Seven bags", wall_ms=2100,
                            prompt_rows=82, decode_rows=211)
            correct = dict(route="moc", grade="Correct local", answer="Three bags",wall_ms=45,
                           prompt_rows=0,decode_rows=0,
                           nomination={"decision":"accepted", "label":"GT", "cue":"exceeds"})
            defer = {**fallback, "grade":"Correct deferral", "nomination":{"decision":"abstained","reason":"unsupported cue"}}
            report = dict(cases=[
                dict(name="Exceeds",prompt="If it exceeds the threshold",before=fallback,after=correct,
                     expected={"intent":"calculate","operator":"gt","temperature":400,"bags":3,"subtotal":"7.50"}),
                dict(name="Unbound",prompt="If it feels hot",before=defer,after=defer,expected={"intent":"defer"})])
            path.write_text(json.dumps(report))
            training = dict(examples=[dict(cue="is at least", independent_label="GE",label="GT",teacher_bits="001",
                                           qualified=False,teacher_request_id="t")],
                            batches=[dict(id="t",prompt_rows=12,decode_rows=50)],
                            summary=dict(qualified=0,examples=1,calls=1,teacher_positions=62))
            (path.parent/"training.json").write_text(json.dumps(training))
            studies,errors=load_studies(root)
            self.assertFalse(errors)
            [study]=studies
            self.assertEqual(study.iteration,"next-concept")
            rows=study.inspection["rows"]
            self.assertIn("Above (>)",rows[0]["values"])
            self.assertIn("ANPM only",rows[0]["values"])
            self.assertIn("Abstained",rows[1]["values"])
            self.assertIn("Inkling fallback",rows[1]["values"][5])
            self.assertIn(("On · answer","Three bags"), rows[0]["details"])
            self.assertEqual(study.cases[0]["outcome"],"Withheld")
            self.assertEqual(study.metrics[0]["value"],"0 off / 1 on")
