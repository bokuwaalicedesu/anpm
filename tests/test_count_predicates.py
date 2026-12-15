from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from moc_count_predicate_store import Reader, compile_model, update
from moc_count_scope import ScopeModel, _model
from moc_ram import RamAdmissions
from test_count_scope import fixture


class PredicateRouter(unittest.TestCase):
    def test_veto_preserves_pending_qualification_and_literal_pins(self):
        text="Choose 6 marks for 3 bars. Occupy only one place. How many codes?"
        row=fixture(text,"marks","bars","codes",6,3)
        deny=fixture(text.replace("only","at most"),"marks","bars","codes",6,3,qual=False)
        model=ScopeModel(_model([row,deny]))
        self.assertFalse(model.permits_new_reading(text.replace("one","two")))
        self.assertFalse(model.permits_new_reading(deny["prompt"].replace("3 bars","5 bars")))
        self.assertTrue(model.permits_new_reading("Count the possible outputs for 2 positions and 9 symbols."))

    def test_teacher_only_runs_after_enough_verified_positives_and_negatives(self):
        with TemporaryDirectory() as d, patch("moc_count_predicate_store.inputs") as teacher:
            self.assertEqual(update(RamAdmissions(Path(d)),[],[],[])["decision"],"withheld")
            teacher.assert_not_called()

    def test_proposal_without_semantic_witness_stays_offline(self):
        text="Choose 4 sounds for 3 beats. Order matters. Occupy all places with one mark. Reuse is free. How many records?"
        other=text.replace("4 sounds","7 inks").replace("3 beats","5 boxes")
        rows=[fixture(text,"sounds","beats","records",4,3,group="first"),
              fixture(other,"inks","boxes","records",7,5,group="second")]
        rd=Reader(compile_model(rows,[],{}))
        denied=text.replace("Order matters.","The relation between order and output is unclear.")
        self.assertIsNone(rd.read(denied)[0])
        self.assertIsNone(rd.read(text+" Take only the arrangements whose ends match.")[0])
        query="Choose 8 inks for 2 beats. Occupy all places with one mark. Order matters. Reuse is free. How many records?"
        found,receipt=rd.read(query)
        self.assertIsNotNone(found,receipt)
        self.assertEqual((found.choices,found.slots),(8,2))
        self.assertEqual(set(receipt["verified_guards"]),{"total_count","independent_reuse","ordered","filled"})

if __name__=="__main__":
    unittest.main()
