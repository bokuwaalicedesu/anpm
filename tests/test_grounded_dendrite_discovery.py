from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from moc_context_links import inventory
from moc_grounded_dendrites import archived_lesson, discover
from moc_oven_composition import compose
from moc_ram import RamAdmissions

STUDY=ROOT/"docs/experiments/2026-12-07-dendrite-discovery/grounded"
SOURCE=ROOT/"docs/experiments/2026-12-07-context-composition/oven/checkpoints"


class GroundedDiscovery(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store=RamAdmissions(self.temp.name)
        self.lessons={c["id"]:archived_lesson(STUDY,c)
                      for c in json.loads((STUDY/"development.json").read_text())}
        self.records=RamAdmissions(SOURCE).records()

    def seed(self,alternate=False,duplicate=False):
        for r in self.records:
            c=r["contract"]
            if c["operation"]=="worked_celsius_conversion" and alternate:
                renamed={**c,"operation":"independently-admitted-celsius"}
                self.store.admit(renamed,r["program"],r["provenance"],graph=r["graph"])
                if not duplicate:
                    continue
            self.store.admit(c,r["program"],r["provenance"],graph=r["graph"])

    def test_empty_graph_restart_and_independent_id_resolution(self):
        discover(self.store,self.lessons["copper"])
        discover(self.store,self.lessons["brass"])
        self.assertEqual(inventory(self.store.path)[0],[])
        self.seed(alternate=True)
        found=discover(RamAdmissions(self.store.path))
        self.assertEqual(len(found["registered"]),1)
        output=compose(self.store,self.lessons["copper"]["image"],"F")
        self.assertEqual(output["trace"]["result"],"185")
        self.assertEqual(output["trace"]["pathways"][1]["contract"]["operation"],"independently-admitted-celsius")
        self.assertEqual(len(discover(self.store)["existing"]),1)

    def test_two_compatible_indistinguishable_targets_abstain(self):
        self.seed(alternate=True,duplicate=True)
        discover(self.store,self.lessons["copper"])
        d=discover(self.store,self.lessons["brass"])
        self.assertEqual(len(d["registered"]),0)
        self.assertEqual(len([c for c in d["rejected"] if "indistinguishable" in c["reason"]]),2)

    def test_wrong_units_missing_pixels_and_bad_provenance_never_supply_evidence(self):
        self.seed()
        variants=[]
        for name in ["unit","source","image","eos","answer","identity","missing"]:
            v=deepcopy(self.lessons["copper"])
            if name=="unit": v["truth"]["target_unit"]="C"
            elif name=="source": v["truth"]["source_value"]="15"
            elif name=="image": v["image"]=self.lessons["brass"]["image"]
            elif name=="eos": v["teacher"]["finish_reason"]="limit"
            elif name=="answer": v["teacher"]["answer"]="It is 185 °C."
            elif name=="identity": v["teacher"]["id"]="other"
            else: v["image"]=Path(self.temp.name)/"no-image"
            variants.append(v)
        for v in variants:
            self.assertTrue(discover(self.store,v)["rejected"])
        self.assertFalse((self.store.path/"grounded-lessons"/"receipts").exists())
        self.assertFalse(inventory(self.store.path)[0])

    def test_repeated_teacher_call_does_not_become_changed_evidence(self):
        self.seed()
        for _ in range(2):
            r=discover(self.store,self.lessons["copper"])
            self.assertEqual(r["registered"],[])
            self.assertEqual(len(r["candidates"][0]["observations"]),1)
        accepted=discover(self.store,self.lessons["brass"])
        self.assertEqual(len(accepted["registered"]),1)

    def test_unrelated_contract_is_filtered(self):
        self.seed()
        discover(self.store,self.lessons["copper"])
        result=discover(self.store,changed_contract={"domain":"weekday"})
        self.assertTrue(all(not rows for rows in result.values()))
