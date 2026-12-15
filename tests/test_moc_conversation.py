"""Conversation state depends on independently verified executions, even on a compound turn."""
import gc
import os
from pathlib import Path
import sys
from threading import Event
import time
import tkinter as tk
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_conversation import InventoryConversation, teacher_messages
from moc_transfer_learning import bind


class TeacherFixture:
    """An instrumented stand-in for request dispatch. The subject receives no verb/opcode dictionary."""
    def __init__(self):
        self.seen = []
        self.history = []

    def __call__(self, q):
        self.seen.append(q)
        self.history.append(teacher_messages(q))
        frame = bind(q)
        run = dict(id=str(len(self.seen)), prompt=q, route="teacher", teacher_provider="research fixture",
                   prompt_rows=19, decode_rows=6, stages=[], native={"id":"example"}, program=[],
                   answer="Please clarify the transfer.")
        if frame and frame.cue in ("give", "receive", "hand"):
            value = frame.base + (frame.amount if frame.cue == "receive" else -frame.amount)
            run.update(answer=f"{value} {frame.item}.", learned_transfer=dict(
                value=value, unit=frame.item, verified=True, owner="speaker"))
        return run


class ConversationTests(unittest.TestCase):
    def setUp(self):
        self.c = InventoryConversation()
        self.client = TeacherFixture()

    def ask(self,q):
        return self.c.ask(q, self.client, save=False)

    def test_exact_original_then_follow_with_new_numbers(self):
        original = "I have 11 apples and give 3 to a friend."
        self.assertEqual(self.ask(original)["answer"], "8 apples.")
        self.assertEqual(self.client.seen, [original])
        second = self.ask("Then I give 2 of them to a friend.")
        self.assertEqual(self.client.seen[-1], "I have 8 apples and give 2 of them to a friend.")
        origin = second["conversation"]["steps"][0]
        self.assertEqual((origin["previous"], origin["source_turn"], origin["value"]), (8,1,6))
        self.assertIn("6 apples", self.ask("How many do I still have?")["answer"])
        self.assertEqual(len(self.client.seen), 2)
        self.assertEqual(self.client.history, [[], []])

    def test_two_items_ordered_transfers_and_unknown_referents(self):
        self.ask("I have 10 apples.")
        self.ask("I have 8 pears.")
        ambiguous = self.ask("Then I give a friend 1 of them.")
        self.assertTrue(ambiguous["conversation"]["clarification"])
        self.assertEqual(self.client.seen, [])
        grouped = self.ask("I have 12 apples and give 3 to a friend, then I receive 4 pears from a friend.")
        self.assertEqual(grouped["route"],"teacher")
        self.assertEqual(grouped["teacher_provider"],"research fixture")
        self.assertEqual(grouped["answer"], "You have 9 apples and 12 pears.")
        self.assertEqual(grouped["prompt_rows"],38)
        self.assertEqual(self.ask("How many pears do I have now?")["prompt_rows"],0)
        before = self.c.snapshot()
        unclear = self.ask("I might give a friend 2 apples tomorrow. How many do I have?")
        self.assertFalse(unclear["conversation"]["committed"])
        self.assertIn("?", unclear["answer"])
        self.assertEqual(before, self.c.snapshot())
        self.c.reset()
        self.assertFalse(self.c.snapshot())
        empty = self.ask("Then I give a friend 4 of them.")
        self.assertEqual(empty["conversation"]["turn"],1)
        self.assertTrue(empty["conversation"]["clarification"])

    def test_unverified_second_step_rolls_back_first(self):
        self.ask("I have 12 pears.")
        before = self.c.snapshot()
        result = self.ask("Then I give 3 to a friend, then I promise 2 to my friend.")
        self.assertEqual(self.c.snapshot(), before)
        self.assertFalse(result["conversation"]["committed"])
        # A structurally valid new surface construction may return a teacher answer that fails verification.
        result = self.ask("Then I give 3 to a friend, then I offer 2 to my friend.")
        self.assertEqual(self.c.snapshot(), before)
        self.assertFalse(result["conversation"]["committed"])
        self.assertEqual([s["verified"] for s in result["conversation"]["steps"]], [True, False])
        self.assertIn("9 pears",self.client.seen[-1])

    def test_secondary_teacher_requests_do_not_see_chat_or_mutate_it(self):
        self.ask("I have 7 apples.")
        before = self.c.snapshot()
        for prompt in ("A friend gave someone else 9 apples. Does that change my count?",
                       "If I have 20 apples and give 4 to a friend, how many apples do I have?"):
            def dispatch(q):
                self.assertTrue(teacher_messages(q))
                self.assertFalse(teacher_messages("changed inputs probe"))
                roles = [m["role"] for m in teacher_messages(q)]
                self.assertEqual(roles, ["user","assistant"] * (len(roles)//2))
                return self.client(q)
            result = self.c.ask(prompt, dispatch, save=False)
            self.assertTrue(result["conversation"]["prior_turns_sent_to_teacher"])
            self.assertEqual(before, self.c.snapshot())
        self.assertFalse(teacher_messages(prompt))

    def test_peer_total_needs_its_own_initial_count(self):
        self.ask("I have 19 stones.")
        before = self.c.snapshot()
        result = self.ask("I have 19 stones and give 4 to Kim. How many stones does Kim hold now?")
        self.assertTrue(result["conversation"]["clarification"])
        self.assertEqual(before, self.c.snapshot())
        self.assertFalse(self.client.seen)

    def test_recipient_first_surface_and_local_declaration_source(self):
        self.ask("I have 14 stamps.")
        first = self.ask("Then I hand a friend 5 stamps.")
        self.assertEqual(first["conversation"]["steps"][0]["value"],9)
        self.assertEqual(first["conversation"]["steps"][0]["source_turn"],1)


@unittest.skipUnless(os.environ.get("DISPLAY"), "WSLg display required")
class ConversationWindowTests(unittest.TestCase):
    def test_ordinary_answer_is_visible_while_teacher_verifies_direction(self):
        from moc_desktop import CompositionView
        release = Event()
        root = tk.Tk()
        self.addCleanup(gc.collect)
        self.addCleanup(root.destroy)
        def run(q, **kwargs):
            callback = kwargs["on_event"]
            def stage(name, details):
                callback(dict(kind="stage",stage=dict(name=name,label=name,status="executed",details=details)))
            stage("bind", {"requested_result":"speaker's current holding"})
            stage("native", {"output":"You have 5 apples.", "prompt_rows":33, "decode_rows":7})
            stage("transfer_probe", {"prompt_positions":11, "decode_positions":2})
            release.wait(4)
            return dict(id="first", prompt=q, answer="You have 5 apples.", route="inkling", stages=[],
                        qualification=dict(teacher_calls=1,prompt_positions=11,decode_positions=2))
        view = CompositionView(root,history=lambda:[],client=run)
        view.set_prompt("I have 8 apples and give 3 to a friend.")
        view.ask.invoke()
        deadline = time.monotonic() + 3
        while ("verifying transfer" not in view.route.cget("text") and time.monotonic() < deadline):
            root.update()
            time.sleep(.01)
        try:
            self.assertTrue(view.busy)
            self.assertIn("5 apples", view.answer.get("1.0","end"))
            self.assertIn("verifying transfer",view.route.cget("text"))
            self.assertIn("33 prompt / 7 decode", view.metric.cget("text"))
            self.assertIn("11 prompt / 2 decode", view.metric.cget("text"))
        finally:
            release.set()
            deadline = time.monotonic() + 3
            while view.busy and time.monotonic() < deadline:
                root.update()
                time.sleep(.01)

    def test_next_turn_new_conversation_and_plain_request_use_native_controls(self):
        from moc_desktop import CompositionView
        from moc_client import ask_moc
        root = tk.Tk()
        self.addCleanup(gc.collect)
        self.addCleanup(root.destroy)
        seen = []
        def run(prompt, **kwargs):
            seen.append(kwargs.get("conversation"))
            if prompt == "A single request" or kwargs.get("instant") is not None:
                return dict(id="single", prompt=prompt, answer="Single", route="moc", stages=[])
            return ask_moc(prompt, save=False, **kwargs)
        view = CompositionView(root,history=lambda:[],client=run)
        def submit(text):
            view.set_prompt(text)
            view.ask.invoke()
            deadline = time.monotonic()+8
            while view.busy and time.monotonic()<deadline:
                root.update()
                time.sleep(.01)
            self.assertFalse(view.busy)
            self.assertEqual(view.active["prompt"],text)
            return view.active
        self.assertTrue(view.conversation_on.get())
        self.assertEqual(view.entry.get("1.0", "end-1c"), "")
        self.assertEqual(view.clear.cget("text"), "Next turn")
        self.assertEqual(view.new_chat.winfo_manager(), "pack")
        result = submit("I have 6 stones.")
        self.assertEqual(result["conversation"]["turn"],1)
        view.clear.invoke()
        self.assertEqual(view.clear.cget("text"), "Next turn")
        self.assertIn("6 stones",submit("How many stones do I have?")["answer"])
        from moc_desktop import FIXTURE_PROMPTS
        start = len(seen)
        view.submit(True)
        deadline = time.monotonic() + 8
        while view.busy and time.monotonic() < deadline:
            root.update()
            time.sleep(.01)
        self.assertFalse(view.busy)
        self.assertEqual(seen[start:], [None] * len(FIXTURE_PROMPTS))
        self.assertEqual(view.conversation.turn, 2)
        view.new_chat.invoke()
        reset = submit("How many stones do I have?")
        self.assertTrue(reset["conversation"]["clarification"])
        self.assertNotEqual(result["conversation"]["id"],reset["conversation"]["id"])
        view.conversation_switch.invoke()
        submit("A single request")
        self.assertIsNone(seen[-1])


if __name__ == "__main__":
    unittest.main()
