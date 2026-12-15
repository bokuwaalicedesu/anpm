import itertools
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from moc_ram import RamAdmissions
from moc_transfer_learning import bind, learn, serve


def receipt(answer, seq):
    return dict(answer=answer, id=f"teacher-{seq}", route="inkling", teacher_provider="test-adapter-v1",
                finish_reason="eos", prompt_rows=23, decode_rows=8)


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = RamAdmissions(Path(self.tmp.name))
        self.seq = itertools.count()

    def teach(self, prompt, value, *observed, callback=None):
        answers = iter(observed)
        call = callback or (lambda q: receipt(next(answers), next(self.seq)))
        return learn(self.store, bind(prompt), receipt(value,next(self.seq)), call)

    def test_identical_surface_grammar_can_learn_opposite_signs(self):
        # Opaque invented cues ensure neither a verb nor the word "to" selects an opcode here.
        for cue, value, probe, peer, direction, op, fresh in [
            ("dax","5","24","36, 34","OUT","subtract",6),
            ("wug","11","38","58, 12","IN","add",14),
        ]:
            with self.subTest(cue=cue):
                q = f"I have 8 apples and {cue} 3 to a friend."
                f = bind(q)
                self.assertIsNone(serve(self.store,f))
                learned = self.teach(q,value,direction,probe,peer,"21" if direction=="OUT" else "31")
                self.assertEqual(learned["operation"],op)
                self.assertEqual([r["provider"] for r in learned["observations"]], ["test-adapter-v1"]*5)
                self.assertIn("Maya",learned["observations"][2]["prompt"])
                self.assertIn("Lena",learned["observations"][3]["prompt"])
                new = bind(f"I have 10 apples. I {cue} 4 apples to Alice. How many apples do I have?")
                self.assertEqual(serve(RamAdmissions(self.tmp.name),new)["value"],fresh)
                self.assertIsNone(serve(self.store,bind(q.replace("to a friend","from Alice"))))
                self.assertEqual(serve(self.store,bind(q.replace("apples","crayons")))["value"],int(value))
                self.assertIsNone(serve(self.store,bind(q.replace("apples","minutes"))))

    def test_injected_teacher_identity_and_stop_convention(self):
        frame = bind("I have 8 apples and deliver 3 to a friend.")
        answers = iter(("OUT", "24", "36, 34", "21"))
        def observation(answer):
            return dict(receipt(answer, next(self.seq)), route="teacher", teacher_provider="alternate-local",
                        finish_reason="stop")
        result = learn(self.store, frame, observation("5"), lambda _: observation(next(answers)))
        self.assertEqual(result["operation"], "subtract")
        self.assertEqual({o["provider"] for o in result["observations"]}, {"alternate-local"})

    def test_explicit_declaration_and_double_object_construction(self):
        self.assertIsNotNone(bind("I have 8 apples and give 3 to a friend."))
        f=bind("I have 8 apples and lend a friend 3 apples.")
        self.assertEqual(f.form,"double_object")
        self.assertEqual(f.event(11,"Maya"),"I lend Maya 11 apples")
        self.assertEqual(self.teach(f.text,"Noted.","5","OUT","24","36,34","21")["value"],5)

    def test_incomplete_ambiguous_and_non_speaker_events_do_not_bind(self):
        qs = ["I have 8 apples and give 3 oranges to Alice.",
              "I have 8 apples and might give 3 to a friend.",
              "I have 8 apples and give 3 to a friend, if she arrives.",
              "I have 8 apples and Jo gives 3 apples to Maya.",
              "I have 8 apples and give 3 to myself.",
              "I have 8 apples and give 3 to Alex. How many does Alex have now?",
              "I have 8 apples and get 3 from Mary and give 2 to Ed.",
              "I have 8 apples and give 3 boxes of apples to Mary.",
              "I have 8 apples and give 3 to a friend. How many pears do I have?",
              "If I have 8 apples and give 3 to a friend.",
              "They have 8 apples and give 3 to a friend."]
        for q in qs:
            with self.subTest(q=q):
                self.assertIsNone(bind(q))

    def test_failed_verification_never_publishes(self):
        q="I have 8 apples and give 3 to a friend."
        for ordinary, checks in [
            ("This could be 5 apples or 11 apples.", []),
            ("You have 5 apples now.",["OTHER"]),
            ("You have 5 apples now.",["IN"]),
            ("You have 5 apples now.",["OUT","38"]),
            ("You have 5 apples now.",["OUT","24","36, 12"]),
        ]:
            with self.subTest(ordinary=ordinary,checks=checks), self.assertRaises(ValueError):
                self.teach(q,ordinary,*checks)
            self.assertIsNone(serve(self.store,bind(q)))
        invalid = Mock(return_value=dict(receipt("OUT",0),finish_reason="limit"))
        with self.assertRaises(ValueError):
            self.teach(q,"5",callback=invalid)
        self.assertIsNone(serve(self.store,bind(q)))

    def test_visible_count_with_parenthesized_expression(self):
        q = "I have 11 apples and collect 4 from Maya."
        accepted = self.teach(q, "You end up with 15 apples (11 + 4).", "IN", "38", "58, 12", "31")
        self.assertEqual(accepted["operation"], "add")

    def test_wrong_or_unbound_arithmetic_witness_is_withheld(self):
        q = "I have 11 apples and collect 4 from Maya."
        for answer in ["You end up with 15 apples (4 + 11).",
                       "You end up with 15 apples (11 - 4).",
                       "You end up with 7 apples (11 - 4 = 15).",
                       "You end up with 15 pears (11 + 4).",
                       "Maya ends up with 15 apples (11 + 4).",
                       "You end up with 15 apples (10 + 5)."]:
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                self.teach(q, answer)
            self.assertIsNone(serve(self.store, bind(q)))

    def test_incomplete_telemetry_and_mixed_providers_never_publish(self):
        frame = bind("I have 8 apples and deliver 3 to a friend.")
        def sample(value, request_id):
            return dict(receipt(value, request_id), teacher_provider="lab", model="teacher-A",
                        teacher_adapter="engine:complete", route="teacher")
        original = sample("5", "original")
        for invalid in [{"prompt_rows":True}, {"decode_rows":-1}, {"decode_rows":False},
                        {"prompt_rows":0}, {"decode_rows":None}, {"finish_reason":"length"},
                        {"provider_finish_reason":"timeout"}, {"id":" "}, {"id":15}, {"model":None},
                        {"id":original["id"]}, {"teacher_provider":"other lab"},
                        {"model":"teacher-B"}, {"teacher_adapter":"backup:complete"}]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                learn(self.store, frame, original, lambda q: dict(sample("OUT","probe"), **invalid))
            self.assertIsNone(serve(self.store, frame))

    def test_no_cross_item_hit_without_typed_teacher_support(self):
        q = "I have 8 apples and deliver 3 to a friend."
        result = self.teach(q, "5", "OUT", "24", "36, 34", "31")
        self.assertEqual(result["contract"]["unit"], "apples")
        self.assertEqual(result["observations"][-1]["value"], 31)
        store = RamAdmissions(self.tmp.name)
        self.assertEqual(serve(store,bind(q))["value"], 5)
        self.assertIsNone(serve(store,bind(q.replace("apples", "pears"))))

    def test_changed_physical_item_and_abstract_or_mixed_controls(self):
        q = "I have 9 apples and deliver 2 to Alice."
        result = self.teach(q, "7", "OUT", "24", "36, 34", "21")
        self.assertEqual(result["observations"][-1]["kind"], "changed_item")
        store = RamAdmissions(self.tmp.name)
        for fresh in ("pears", "pencils", "toys"):
            hit = serve(store,bind(q.replace("apples", fresh)))
            self.assertEqual((hit["value"],hit["unit"]),(7,fresh))
        for out_of_scope in ("points", "minutes", "hours", "litres", "options", "people"):
            self.assertIsNone(serve(store,bind(q.replace("apples",out_of_scope))))
        self.assertIsNone(bind(q.replace("2 to Alice", "2 plums to Alice")))

    def test_no_negative_inventory_execution(self):
        q="I have 8 apples and give 3 to a friend."
        self.teach(q,"5","OUT","24","36, 34","21")
        with self.assertRaisesRegex(ValueError,"negative"):
            serve(self.store,bind(q.replace("8 apples","2 apples")))
