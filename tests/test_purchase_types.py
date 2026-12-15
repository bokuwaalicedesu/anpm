"""Actor transfer stays in an attested predicate and one coherent noun family."""
import unittest

from moc_purchase_roles import tokens
from moc_purchase_types import BuyerTypes,PERSON,VERSION,learn


class PurchasingActorTypes(unittest.TestCase):
    def test_one_seed_or_inconsistent_ancestry_has_no_authority(self):
        words={"buyer":1,"visitor":2,"guest":3,"person":4,"bill":5}
        nodes={1:(PERSON,"buyer",[4]),2:(PERSON,"visitor",[4]),3:(PERSON,"guest",[4]),
               4:(3,"person",[]),5:(6,"bill",[4])}
        self.assertFalse(learn(words,nodes,["person","buyer"]))
        self.assertFalse(learn(words,nodes,["buyer","visitor"]))
        table=learn(words,nodes,["person","buyer","visitor"])
        self.assertEqual(table[0]["members"]["guest"],[3,4])
        self.assertNotIn("bill",table[0]["members"])

    def test_subject_must_precede_its_witnessed_action_without_qualifiers(self):
        signed={"buyer_types":{"version":VERSION,"evidence":"4"*64,
                               "classes":[{"name":"person","root":4,"nouns":" buyer guest "}]},
                "sentences":[["evidence",False,["@Sbuyer","spent","$","@T"]]]}
        table=BuyerTypes(signed)
        def read(text,verb):
            return table.recognize(tokens(text),[verb,"$","10"],text)
        self.assertEqual(read("Our guests","spent")["category"],"person")
        for subject,verb in (("All guests","spent"),("My guest","received"),
                             ("My absent guest","spent"),("My bill","spent"),
                             ("Our guest and buyer","spent")):
            with self.subTest(subject=subject,verb=verb):
                self.assertIsNone(read(subject,verb))
