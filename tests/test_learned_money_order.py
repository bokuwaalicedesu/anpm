import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_client import ask_moc
from moc_curriculum import write_durable
from moc_learned_order import SCHEMA, bind_order, checkpoint_path, fit, label_observation, load_model, serve
from moc_money_composition import compile_job
from moc_order_checkpoint import install
from moc_ram import RamAdmissions


class OrderLearning(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = RamAdmissions(temp.name)
        self.question = "The starting price is USD 110. Add a USD 6 fee before applying a 10% discount."
        self.feature = "between:before"
        self.rows = [
            {"features":[self.feature],"label":"forward","mention_order":["flat_fee","discount"]},
            {"features":[self.feature],"label":"forward","mention_order":["discount","flat_fee"]},
        ]
        self.model = {"schema":SCHEMA,"version":"unit-test","features":fit(self.rows)[0]}

    def test_evidence_direction_flip_and_ablation(self):
        forward = bind_order(self.question, self.model)
        self.assertEqual(["flat_fee","discount"], [s for s,_ in forward["actions"]])
        flip = {**self.model,"features":fit([{**x,"label":"reverse"} for x in self.rows])[0]}
        inverse = bind_order(self.question, flip)
        self.assertEqual(["discount","flat_fee"], [s for s,_ in inverse["actions"]])
        with_zero = bind_order(self.question,{**self.model,"features":{}})
        self.assertNotIn("actions",with_zero)
        conflict = self.rows + [{**self.rows[0],"label":"reverse"}]
        self.assertEqual({},fit(conflict)[0])
        self.assertEqual({},fit([self.rows[0]]*10)[0])

    def test_numeric_ambiguity_truncation_and_unmatched_totals(self):
        obs = {"mention_order":["flat_fee","discount"]}
        totals={("flat_fee","discount"):"104.40",("discount","flat_fee"):"105.00"}
        for result,label in [("USD 105.00","reverse"),("USD 104.40","forward"),("USD 140","rejected"),
                             ("CLARIFY","abstain")]:
            self.assertEqual(label,label_observation({"finish_reason":"eos","answer":result},obs,totals)[0])
        self.assertEqual("rejected",label_observation({"finish_reason":"limit","answer":"USD 105.00"},obs,totals)[0])
        tie={k:"110.00" for k in totals}
        self.assertEqual("rejected",label_observation({"finish_reason":"eos","answer":"USD 110.00"},obs,tie)[0])

    def test_scope_and_extra_work(self):
        model={**self.model,"features":{**self.model["features"],"prefix:start":{"direction":"forward","support":2},
                                       "prefix:before":{"direction":"reverse","support":2}}}
        requests=[
            self.question.replace("before","and"),
            self.question.replace("before","but not before"),
            self.question.replace("USD 6 fee","USD 6% fee"),
            self.question + " Then issue a credit note.",
            self.question.replace("USD 110.","USD 110. Before the deadline,").replace("fee before","fee and"),
            "Start at USD 110. Add a USD 6 fee and apply a 10% discount.",
            self.question + " Apply the discount.",
        ]
        for prompt in requests:
            with self.subTest(prompt=prompt):
                self.assertNotIn("actions",bind_order(prompt,model))

    def test_equivalent_install_preserves_cached_file_identity(self):
        path=checkpoint_path(self.store)
        self.assertTrue(install(path,self.model))
        before=path.stat()
        self.assertFalse(install(path,self.model))
        self.assertEqual((before.st_ino,before.st_mtime_ns),(path.stat().st_ino,path.stat().st_mtime_ns))
        changed={**self.model, "version":"changed"}
        self.assertTrue(install(path,changed))
        self.assertEqual(load_model(self.store),changed)

    def test_checkpoint_lookup_and_ordinary_client(self):
        a = dict(id="fee",operation="flat_fee",base="64",parameter="7",
                 prompt="A purchase starts at USD 64. Add a fixed fee of USD 7. What is the new total?")
        b = dict(id="discount",operation="discount",base="80",parameter="15",
                 prompt="A purchase starts at USD 80. Apply a 15% discount. What is the new total?")
        write_durable(checkpoint_path(self.store),self.model)
        self.assertFalse(serve(self.store,self.question)["accepted"])
        for q,eq in [(a,"USD 71\n64 + 7 = 71"),(b,"USD 68\n80 - 80 * 0.15 = 68")]:
            r=compile_job(q,{"id":"fixture","finish_reason":"stop","prompt_rows":1,"answer":eq},self.store)
            self.assertEqual("admitted",r["status"])
        recovered=RamAdmissions(self.store.path)
        with patch("moc_client.native_control",side_effect=AssertionError("unexpected teacher call")):
            run=ask_moc(self.question,admissions_path=recovered,save=False)
        self.assertEqual("USD 104.40",run["answer"])
        self.assertEqual(9,len(run["composition_trace"]["nodes"]))
        self.assertIn(self.feature,run["composition_trace"]["order_decision"]["votes"])
        self.assertEqual(self.model,load_model(recovered))
