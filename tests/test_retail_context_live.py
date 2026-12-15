"""The active decimal graph must match its policy, receipt and durable dendrite."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from moc_client import ask_moc
from moc_ram import RamAdmissions
from moc_retail_live import handle, fallback_prompt

STUDY=ROOT/"docs/experiments/2026-12-07-context-composition"
HIT="The notebook costs $40. With a coupon, the notebook is 15% off. I have a coupon. What is the final price of the notebook?"
MISS=HIT.replace("I have a coupon.","I do not have a coupon.")


class LiveRetailTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        store_dir=self.base/"graphs"
        shutil.copytree(STUDY/"phrasing/graph-store",store_dir)
        self.store=RamAdmissions(store_dir)
        publication=json.loads((STUDY/"phrasing/publication.json").read_bytes())
        parent=publication["parent"]
        active=store_dir/"retail-context"
        dest=active/parent["checkpoint_sha256"]
        dest.mkdir(parents=True)
        self.marker=active/"active.json"
        self.marker.write_text(json.dumps({"parent":parent,"readers":publication["readers"]}))
        shutil.copyfile(STUDY/"retail/retail.bin",dest/"retail.bin")

    def test_observed_gate_calls_and_ambiguous_request_falls_back(self):
        raw=dict(id="fallback",answer="The reduction requires a coupon.",prompt_rows=24,decode_rows=9)
        with patch("moc_client.native_control",return_value=raw) as native:
            with patch("moc_ram.Packed.read", side_effect=AssertionError("Retail hit read a receipt")):
                hit=ask_moc(HIT,grounded=True,admissions_path=self.store,save=False)
            self.assertEqual(hit["route_kind"],"anpm_only")
            self.assertTrue(hit["answer"].startswith("34 dollars"))
            self.assertEqual(len(hit["context_trace"]["calls"]),1)
            native.assert_not_called()
            guard=ask_moc(MISS,grounded=True,admissions_path=self.store,save=False)
            self.assertEqual(guard["route_kind"],"fallback")
            self.assertFalse(guard["context_trace"]["calls"])
            native.assert_called_once()
            self.assertEqual(native.call_args.args[0],fallback_prompt(MISS))
            self.assertEqual(guard["prompt"],MISS)

    def test_silent_or_truncated_fallback_retains_budget_reason_and_positions(self):
        for answer, expected in (("", "empty"), ("Partial answer", "truncated")):
            raw=dict(id="native-limit",answer=answer,finish_reason="limit",prompt_rows=178,decode_rows=2047)
            with self.subTest(expected=expected), patch("moc_client.native_control",return_value=raw) as call:
                run=ask_moc(MISS,grounded=True,admissions_path=self.store,save=False)
                self.assertEqual(run["route_kind"],"fallback")
                self.assertEqual(run["fallback_status"],expected)
                self.assertEqual(run["fallback_token_budget"],call.call_args.kwargs["max_tokens"])
                self.assertEqual(run["prompt_rows"]+run["decode_rows"],2225)
                native=next(stage for stage in run["stages"] if stage["name"]=="native")
                self.assertEqual(native["status"],"incomplete")
                self.assertEqual(native["details"]["finish_reason"],"limit")

    def test_missing_link_or_damaged_policy_cannot_run_graph(self):
        for f in (self.store.path/"context-links").glob("*.acl"):
            f.unlink()
        raw=dict(id="fallback",answer="Teacher",prompt_rows=1,decode_rows=1)
        with patch("moc_client.native_control",return_value=raw):
            for damaged in [False,True]:
                if damaged:self.marker.write_text("{}")
                run=ask_moc(HIT,admissions_path=self.store,save=False)
                self.assertEqual(run["route_kind"],"fallback")
                self.assertEqual(run["context_trace"]["node_trace"],[])

    def test_empty_store_does_not_claim_a_scope(self):
        self.assertFalse(handle(HIT,RamAdmissions(self.base/"empty"),None,{},None,None,None,None))
