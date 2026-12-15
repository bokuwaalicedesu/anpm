from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from moc_count_clarification import lookup, qualify, RESOLUTIONS
from moc_ram import RamAdmissions
from moc_conversation import InventoryConversation

SOURCE = ("I fill 3 numbered fields using 5 distinct marks. The instructions allow the same mark again "
          "but also forbid it. How many codes are possible?")
ANSWER = "Allowing repetition yields 125. Forbidding repetition yields 60. These instructions conflict."
ITEM = dict(prompt=SOURCE, teacher_id="native-source", teacher_answer=ANSWER, teacher_finish="eos",
            store="unused", image_present=False)


class CountClarificationTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.store=RamAdmissions(Path(temp.name))

    def teach(self, wrong=False):
        rows=[dict(state="contradictory",clause_index=0,answer_line=0),dict(first=125,second=60),
              dict(undetermined=True),dict(yes=True),dict(yes=True if wrong else False)]
        def teacher(item,messages,schema,cache):
            row=dict(id=str(len(cache)),structured=rows[len(cache)] if len(cache)<len(rows) else {"derivation":"Unresolved.", "countable":False,"outcomes":0})
            cache.append(row)
            return row
        with patch("moc_choice_role_teaching._read_or_ask",teacher):
            return qualify(ITEM,self.store,"basic_math")

    def test_grounded_rule_and_changed_values(self):
        self.assertEqual(self.teach()["decision"],"admitted")
        reopened=RamAdmissions(self.store.path)
        altered=SOURCE.replace("3 numbered","4 numbered").replace("5 distinct","7 distinct")
        hit=lookup(reopened,altered)
        self.assertEqual((hit["rule"],hit["state"],hit["choices"],hit["slots"]),("reuse","contradictory",7,4))
        self.assertIsNone(lookup(reopened,altered.replace("but also forbid it","and confirm it")))
        self.assertIsNone(lookup(reopened,altered+" I need a list of the codes."))

    def test_wrong_counterfactual_withholds(self):
        self.assertEqual(self.teach(wrong=True)["decision"],"withheld")
        self.assertIsNone(lookup(self.store,SOURCE))

    def test_numbered_clarification_is_one_turn_only(self):
        c=InventoryConversation(); seen=[]
        def dispatch(q):
            seen.append(q)
            if q==SOURCE:
                return dict(variant="learned_count_clarification",route="moc",accepted=True,answer="Which rule?",
                            clarification_binding={"rule":"reuse","clause_index":0},stages=[])
            return dict(route="moc",accepted=True,answer="fixture",stages=[])
        c.ask(SOURCE,dispatch,save=False)
        c.ask("2",dispatch,save=False)
        self.assertIn(RESOLUTIONS["reuse"][1],seen[-1])
        self.assertNotIn("also forbid it",seen[-1])
        c.ask("2",dispatch,save=False)
        self.assertEqual(seen[-1],"2")
        c.ask(SOURCE,dispatch,save=False)
        c.reset();c.ask("1",dispatch,save=False)
        self.assertEqual(seen[-1],"1")

    def test_detached_transfer_receives_output_question_and_known_item_survives(self):
        c=InventoryConversation(); seen=[]
        def dispatch(q):
            seen.append(q)
            if q.endswith("How many peaches do I have now?"):
                return dict(id="verified",route="moc",accepted=True,answer="6 peaches.",stages=[],
                            learned_transfer={"verified":True,"owner":"speaker","value":6,"unit":"peaches"})
            raise AssertionError(q)
        case="I have 5 peaches and get 1 peach from Alex. How many apples do I have now?"
        missing=c.ask(case,dispatch,save=False)
        self.assertIn("apples",missing["conversation"]["clarification"])
        self.assertEqual(c.snapshot(),{})
        c.ask("I have 6 apples.",dispatch,save=False)
        result=c.ask(case,dispatch,save=False)
        self.assertIn("6 apples",result["answer"])
        self.assertEqual(result["conversation"]["after"]["peaches"]["value"],6)
        self.assertEqual(result["conversation"]["after"]["apples"]["turn"],2)
        self.assertEqual(len(seen),1)


    def test_unverified_transfer_does_not_hide_an_independent_known_balance(self):
        c=InventoryConversation()
        def unverified(q):
            return dict(id="failed",route="inkling",answer="I cannot verify that.",accepted=False,stages=[])
        c.ask("I have 6 apples.",unverified,save=False)
        snap=c.snapshot()
        r=c.ask("I have 5 peaches and get 1 peach from Alex. How many apples do I have now?",unverified,save=False)
        self.assertIn("6 apples",r["answer"])
        self.assertIn("could not be verified",r["answer"])
        self.assertFalse(r["accepted"])
        self.assertEqual(c.snapshot(),snap)

    def test_qualified_reply_retains_every_word_and_cannot_force_an_arithmetic_handoff(self):
        from moc_count_clarification import resolve_reply
        pending=(SOURCE,{"rule":"reuse","clause_index":0,"choices":5,"slots":3,"contract_id":"ref"})
        q, handoff=resolve_reply(pending,"Yes, repeats are allowed except in the last field.")
        self.assertIn("except in the last field",q)
        self.assertIn("How many codes",q)
        self.assertIsNone(handoff)
        _,handoff=resolve_reply(pending,"Yes.")
        self.assertEqual(handoff["choices"],5)
        self.assertEqual(resolve_reply(pending,"Yes, allow reuse.")[1]["choices"],5)
        self.assertIsNotNone(resolve_reply(pending,RESOLUTIONS["reuse"][0])[1])
        for phrase in ("No, allow reuse.", "Yes, allow reuse except at the last position.",
                       "Yes, repeats are allowed.", "Allow reuse except in the last field."):
            self.assertIsNone(resolve_reply(pending,phrase)[1])
            self.assertIn(phrase,resolve_reply(pending,phrase)[0])
        self.assertIsNone(resolve_reply(pending,"No.")[1])
        self.assertEqual(resolve_reply(pending,"What is RAM?"),(None,None))
