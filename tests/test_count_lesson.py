import operator
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_client import ask_moc
from moc_count_lesson import admit_observation, bind, observed_value, value_of
from moc_ram import RamAdmissions


def native(prompt, text, stop="eos"):
    return {"id": "test-" + prompt, "route": "inkling", "finish_reason": stop,
            "prompt_rows": 4, "decode_rows": 7, "answer": text, "engine_timings": {}}


class CountLessons(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = RamAdmissions(tmp.name)

    def test_unknown_verb_learns_operation_from_teacher(self):
        prompt = "If I have 20 pears and I quux 4 how many do I have left?"
        for op, name in ((operator.add, "add"), (operator.sub, "subtract")):
            with self.subTest(operation=name), TemporaryDirectory() as directory:
                def teacher(q, *args, **kwargs):
                    self.assertEqual(kwargs["max_tokens"], 555)
                    return native(q, f"You have {op(*bind(q).inputs)} pears left.")
                with patch("moc_client.native_control", side_effect=teacher) as call:
                    first = ask_moc(prompt, admissions_path=RamAdmissions(directory), save=False, general_max_tokens=555)
                    self.assertEqual(first["admission"]["decision"], "admitted")
                    self.assertEqual(call.call_count, 3)
                    self.assertEqual(first["qualification"]["decode_positions"], 14)
                with patch("moc_client.native_control", side_effect=AssertionError("Unexpected teacher")):
                    warm = ask_moc(prompt.replace("20", "43"), admissions_path=RamAdmissions(directory), save=False)
                self.assertEqual(warm["answer"], f"{op(43,4)} pears left.")
                self.assertEqual((warm["route"], warm["program"][-1], warm["decode_rows"]), ("moc", name, 0))
                self.assertEqual(len([s for s in warm["stages"] if s["name"].startswith("node_count_")]), 3)

    def test_viewer_distinguishes_unrecognized_from_empty_or_rejected_teacher(self):
        from moc_desktop import learning_status
        run = {"route": "inkling","admission": {"decision": "unrecognized"}, "reason":"Insufficient reference score."}
        self.assertIn("router", learning_status(run))
        run["native"] = {"answer": "", "finish_reason": "limit"}
        self.assertIn("token limit", learning_status(run))
        run["admission"] = {"decision": "rejected", "reason": "Two contradictory values."}
        self.assertIn("Two contradictory values", learning_status(run))

    def test_unit_guards_read_the_entire_prompt(self):
        for prompt in ("200 apples minus 3 pears", "200 - 3 apples", "if I have 10 pears and Sue ate 4, how many are left?",
                       "I have 10 apples and I do not eat 4 how many do I have left?", "2 - 1 and double that",
                       "2.5 - 1", "11 pears minus 2?", "200 mg - 3 kg", "I had 5 pears and I eat 4 apples how many pears remain?"):
            self.assertIsNone(bind(prompt), prompt)

    def test_explicit_symbols_and_matched_units_share_graph(self):
        p = "200 apples minus 3 apples"
        def teacher(q):
            x, y = bind(q).inputs
            return native(q, f"{x} − {y} = {x-y}.")
        self.assertTrue(admit_observation(self.store, p, native(p, "197 apples"), teacher)["changed"])
        for q, value in (("200 - 3", 197), ("What is 12 pears minus 14 pears?", -2)):
            frame = bind(q)
            self.assertEqual(value_of(self.store.lookup_execution(frame.context), frame), value)
        duplicate = admit_observation(self.store, "8 - 4", native("8 - 4","4"), lambda q:self.fail(q))
        self.assertFalse(duplicate["changed"])
        with self.assertRaises(ValueError):
            admit_observation(self.store, "8 - 4", native("8 - 4","5"), lambda q:self.fail(q))

    def test_invalid_teacher_does_not_persist(self):
        p = "25 apples minus 3 apples"
        for text, stop in (("25 − 4 = 21.", "eos"), ("22 oranges", "eos"), ("22 apples, possibly 28 apples.", "eos"), ("22 apples", "limit")):
            with self.assertRaises(ValueError):
                observed_value(native(p,text,stop), bind(p))
        with self.assertRaises(ValueError):
            admit_observation(self.store, p, native(p,"22 apples"), lambda q: native(q,"99 apples"))
        self.assertIsNone(self.store.lookup_execution(bind(p).context))

    def test_user_word_order_shares_admitted_graph_and_formats_singular(self):
        prompt = "if I have 3 apples and I eat 2 apples how many apples I have left ?"
        def teacher(q, *args, **kw):
            x,y = bind(q).inputs
            value = x-y
            unit = "apple" if value==1 else "apples"
            return native(q, f"You have {value} {unit} left ({x} − {y} = {value}).")
        with patch("moc_client.native_control",side_effect=teacher) as calls:
            first=ask_moc(prompt,admissions_path=self.store,save=False)
            self.assertEqual(first["admission"]["decision"],"admitted")
            self.assertEqual(calls.call_count,3)
        with patch("moc_client.native_control",side_effect=AssertionError("Unexpected teacher")):
            for q,want in ((prompt,"1 apple left."),
                           ("I had 9 apples and eat 2 of them. How many do I still have left?","7 apples left."),
                           ("I have 1 apple and I eat 1 apple. How many are left?", "0 apples left.")):
                r=ask_moc(q,admissions_path=self.store,save=False)
                self.assertEqual((r["answer"],r["prompt_rows"],r["decode_rows"]),(want,0,0))

    def test_quantity_agreement_keeps_entities_and_checks_equation_witness(self):
        prompt = "I have 3 apples and I eat 2 apples. How many apples I have left?"
        frame = bind(prompt)
        self.assertEqual(observed_value(native(prompt,"There is 1 apple left."),frame),1)
        self.assertEqual(observed_value(native(prompt,"You have 1 apple left (3 − 2 = 1)."),frame),1)
        for text in ("You have 1 pear left.", "1 apple (3 + 2 = 1).", "1 apple (4 − 3 = 1).",
                     "1 apple or 2 apples.", "0 apples (3 − 2 = 1)."):
            with self.subTest(text=text), self.assertRaises(ValueError):
                observed_value(native(prompt,text),frame)
        for q,want in (("8 apples minus 1 apple","7 apples."),("8 pears minus 7 pears","1 pear."),
                       ("2 kg minus 1 kg","1 kg."),("3 kg minus 1 kg","2 kg.")):
            f = bind(q)
            a,b=f.inputs
            self.assertEqual(f.format_answer(a-b),want)
        from moc_explanation_lesson import is_explanation_request
        self.assertFalse(is_explanation_request(prompt.replace("I eat","Sue eats")))
        self.assertFalse(is_explanation_request(prompt + " Explain why."))

    def test_received_count_verifies_owner_item_and_direction(self):
        q = "If I have 2 apples and get 3 apples from another person, how many apples do I have now ?"
        frame = bind(q)
        self.assertEqual(frame.inputs, (2, 3))
        self.assertEqual(frame.format_answer(5), "5 apples now.")
        self.assertEqual(observed_value(native(q, "You have 5 apples now (2 + 3 = 5)."), frame), 5)
        one = bind("I have 1 apple and get 1 more apple from Alice. How many apples do I now have?")
        self.assertEqual(one.changed_prompt(31, 7),
                         "I have 31 apples and get 7 more apples from Alice. How many apples do I now have?")
        self.assertEqual(frame.context, one.context)
        for old, new in (("another person","myself"), ("another person","my own basket"),
                         ("get","might get"), ("from another person","for another person"),
                         ("3 apples","3 pears"), ("3 apples","3 bags of apples"),
                         ("and get","and someone else gets"), ("have now", "owe now")):
            self.assertIsNone(bind(q.replace(old, new)), (old,new))
        wrong = q.replace("2 apples", "8 apples")
        with self.assertRaisesRegex(ValueError, "decreased"):
            admit_observation(self.store, wrong, native(wrong, "5 apples now (8 - 3 = 5)."),
                              lambda _: self.fail("Conflicting receipt should stop before a teacher probe"))
        self.assertIsNone(self.store.lookup_execution(frame.context))

    def test_old_singular_learner_key_is_reused(self):
        from moc_teacher_graph import pack
        prompt="I have 4 pears and I quux 1 pear. How many pears remain?"
        frame=bind(prompt)
        graph=pack(("subtract",("base",),("rate",)))
        self.store.admit(dict(frame.context,unit="pear"),["base","rate","subtract"],
                         {"source":"legacy-fixture"},graph=graph)
        with patch("moc_client.native_control",side_effect=AssertionError("Unexpected teacher")):
            run = ask_moc(prompt,admissions_path=self.store,save=False)
        self.assertEqual((run["route"],run["answer"]),("moc","3 pears left."))

    def test_failed_probe_and_negative_inventory(self):
        p = "I have 20 pears and I quux 4 how many pears remain?"
        def teacher(q, *a, **kw):
            return native(q, "16 pears" if q == p else "The result is unclear.")
        with patch("moc_client.native_control", side_effect=teacher):
            result = ask_moc(p, admissions_path=self.store, save=False)
        self.assertEqual(result["answer"], "16 pears")
        self.assertEqual(result["admission"]["decision"], "rejected")
        self.assertEqual(result["qualification"]["teacher_calls"], 1)
        self.assertIsNone(self.store.lookup_execution(bind(p).context))
        def correct(q):
            x,y = bind(q).inputs
            return native(q, f"{x-y} pears")
        admit_observation(self.store,p,correct(p),correct)
        with patch("moc_client.native_control", return_value=native(p,"There are too few pears.")) as calls:
            result = ask_moc(p.replace("20","2"), admissions_path=self.store, save=False)
            self.assertEqual((calls.call_count,result["route"]), (1,"inkling"))
