import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from moc_portable_teaching import ROOT, _observation, get_result, submit_lesson, verify_installed
from moc_ram import RamAdmissions

IDENTITY={"adapter":"submitted","model":"fixture"}
PROPOSAL={"implementation":"def extend(unit_price_cents, quantity):\n    return unit_price_cents * quantity"}
RECEIPT={"teacher_identity":IDENTITY,"finish_reason":"eos","id":"external-1"}


class ReceiptIntegrityTests(unittest.TestCase):
    def test_all_supplied_views_agree_even_with_different_spacing(self):
        row=_observation(PROPOSAL,{**RECEIPT,"structured":PROPOSAL,"answer":"\n"+json.dumps(PROPOSAL,indent=2)},IDENTITY)
        self.assertEqual(json.loads(row["receipt"]["answer"]),PROPOSAL)
        self.assertIsNone(_observation(PROPOSAL,RECEIPT,IDENTITY)["receipt"]["answer"])
        for changes in ({"answer":"{}"},{"answer":"not JSON"},{"structured":{"implementation":"unrelated"}},
                        {"answer":"{\"implementation\":\"a\",\"implementation\":\"b\"}"}):
            with self.assertRaises(ValueError):
                _observation(PROPOSAL,{**RECEIPT,**changes},IDENTITY)
        with self.assertRaisesRegex(ValueError,"different"):
            _observation({"a":1},{**RECEIPT,"answer":'{"a":true}'},IDENTITY)

    def test_mismatch_rejected_at_submission_and_when_rechecking_stored_evidence(self):
        with TemporaryDirectory() as directory:
            store=RamAdmissions(Path(directory))
            raw=json.dumps(PROPOSAL)
            with self.assertRaisesRegex(ValueError,"different"):
                submit_lesson(store,"line_subtotal","new-1",PROPOSAL,{**RECEIPT,"answer":"{}"})
            self.assertEqual(get_result(store,"new-1")["status"],"unknown")
            submit_lesson(store,"line_subtotal","new-1",PROPOSAL,{**RECEIPT,"answer":raw})
            self.assertTrue(verify_installed(store,"new-1"))
            source=Path(directory)/ROOT/"jobs/new-1/observation.json"
            modified=json.loads(source.read_text())
            modified["receipt"]["answer"]="{}"
            source.write_text(json.dumps(modified))
            with self.assertRaisesRegex(ValueError,"different"):
                verify_installed(store,"new-1")
