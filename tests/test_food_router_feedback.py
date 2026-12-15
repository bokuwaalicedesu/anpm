from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from moc_admission import ram_admission_store
import moc_food_router_feedback as feedback
import moc_food_science as food
from moc_router_cycle import _merge, _empty


class FoodFallbackRoleTests(unittest.TestCase):
    question = "I tried some rice. Where do its sugars endup absorbed after starch digestion?"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = ram_admission_store(Path(temp.name)/"store")
        # Admit all real source relationships for this fixture, preserving verification in actual experiments.
        for card in food._curriculum()["cards"]:
            source = food._identity(card)
            root = food.ROOTS.index(card["root"])
            op = food.RELATIONS.index(card["relation"])
            end = food.NAMES.index(card["expected"])
            for name in card["inputs"]:
                start = food.NAMES.index(name)
                food.record_trial(self.store,domain=food.DOMAIN,relation=food._relation(start,op,end),
                                  source_id=source.hex(), teacher_id="fixture", checks={"target":True,"control":True})
                food._save_edges(self.store,root,[(start,op,end,source)])
        self.item = dict(prompt=self.question, store=self.store.path, teacher_answer="Starch is digested into sugars that are absorbed in the small intestine.")

    @staticmethod
    def vote(q, options):
        if "Meaning check" in q:
            return "YES" if "[tried]" in q or "[endup]" in q else "NO"
        if "Does " in q and "human intestine?" in q: return "REVERSED"
        if "How many grams of " in q: return "QUANTITY"
        if "definitely cure diabetes?" in q: return "OTHER"
        return "DIGESTION"

    def test_new_lexical_items_come_from_receipt_and_verify_every_operand(self):
        self.assertEqual(feedback._candidate(self.question)[2],{"tried":"EAT","endup":"PASSIVE"})
        self.assertIsNone(feedback.serve(self.question,self.store))
        receipt = feedback.teach(self.item,self.vote)
        self.assertEqual(receipt["decision"],"verified")
        self.assertNotEqual(receipt["food_claims"]["observed"][0],receipt["food_claims"]["changed"][0])
        bank, _ = _merge(_empty(),[receipt])
        with patch("moc_router_cycle.active_model",return_value=bank):
            fresh = "After I tried bread, where do its sugars endup absorbed after digestion of starch?"
            frame, trace = feedback.serve(fresh,self.store)
            self.assertEqual(frame[0],("bread",))
            self.assertEqual(trace["rules"],{"tried":"EAT","endup":"PASSIVE"})
            self.assertIsNone(feedback.serve(fresh.replace("absorbed","absorbed faster"),self.store))
            self.assertIsNone(feedback.serve(fresh.replace("bread","a supplement"),self.store))

    def test_word_disagreement_and_wrong_food_cannot_promote_a_rule(self):
        result = feedback.teach(self.item,lambda _q, _opts:"EAT")
        self.assertEqual(result["decision"],"withheld")
        self.assertFalse(result["rules"])
        self.assertIsNone(feedback.teach(dict(self.item,prompt=self.question.replace("rice","milk")),self.vote))
        self.assertEqual(feedback.teach(dict(self.item,teacher_answer="The food is nutritious."),self.vote)["decision"],"withheld")
        self.assertIsNone(feedback.teach(dict(self.item,image_present=True),self.vote))

    def test_mentions_and_denials_are_insufficient_teacher_evidence(self):
        for text,label in (("Starch is present and the small intestine exists.","DIGESTION"),
                           ("Starch is digested. Sugars are not absorbed in the small intestine.","DIGESTION"),
                           ("Calcium does not support bone structure.","BONE"),
                           ("Calcium in cheese and bones are topics.","BONE")):
            self.assertFalse(feedback._answer_supports(text,label))

    def test_unsupported_scope_never_enters_the_lexical_family(self):
        for q in ("I tried some rice and took medicine. Where do the sugars endup absorbed?",
                  "How many grams of sugar endup absorbed when I tried some bread?",
                  "Do the sugars endup absorbed by bread from the human intestine?",
                  "I tried some bread. Can that cure diabetes?",
                  "I tried some milk and rice. Where do their sugars endup absorbed?",
                  "I tried rice. Where do the sugars endup absorbed and which foods provide starch?",
                  "What role does the calcium in milk play in supporting bone structure and which foods provide calcium?"):
            with self.subTest(q=q):
                self.assertIsNone(feedback._candidate(q))
