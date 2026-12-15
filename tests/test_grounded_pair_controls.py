"""A matched screenshot or prompt alone cannot substitute for a matched model request."""
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest

match_controls = runpy.run_path(str(Path(__file__).resolve().parents[1]/"scripts/report-grounded-pairs.py"))["matched_controls"]


class GroundedBypassControlTests(unittest.TestCase):
    def test_latest_matched_input_and_model_per_case(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            subject = root / "grounded-six-test"
            subject.mkdir()
            identity = {"sha256":{"model":"weights","projector":"vision","server":"runtime"}}
            (subject / "environment.json").write_text(json.dumps(identity))
            settings = {"model":"test-model","ctx":100,"model_parameters":{"temperature":0},
                        "clock_fixture":"12:00","server_build":"example"}
            rows = [{"id":k,"prompt":"price","evidence":[{"price":"3"}],"bypass_input_sha256":k} for k in ("q1","q2")]
            for i in range(3):
                folder = root / ("grounded-six-" + str(i))
                folder.mkdir()
                (folder / "environment.json").write_text(json.dumps(identity if i < 2 else {"sha256":{"model":"different"}}))
                direct = [dict(r, model_request_sha256=r["bypass_input_sha256"], elapsed_ms=10+i) for r in rows]
                if i == 1:
                    direct[1]["evidence"] = [{"price":"4"}]
                run = dict(settings, status="complete",mode="inkling-only",finished_utc=str(i),phases={"control":direct})
                (folder / "run.json").write_text(json.dumps(run))
            found = match_controls(subject, settings, rows)
            self.assertEqual(found["q1"][0]["elapsed_ms"],11)
            self.assertEqual(found["q2"][0]["elapsed_ms"],10)
            self.assertEqual(found["q1"][1],"../grounded-six-1/run.json")
            self.assertEqual(found["q2"][1],"../grounded-six-0/run.json")
            self.assertEqual(match_controls(subject, dict(settings, ctx=99), rows),{})
