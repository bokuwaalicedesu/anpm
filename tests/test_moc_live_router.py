import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_live_router import BANK, load_live_router, train, wire

INSTANT = dt.datetime(2026, 12, 31, 15, 30, tzinfo=dt.timezone.utc)


class LiveRouterTests(unittest.TestCase):
    def test_shipped_weights_reproduce_from_training_and_format_policy_is_visible(self):
        self.assertEqual(BANK.read_bytes(), wire(train()))
        router = load_live_router()
        run = router.run("what day is today", INSTANT)
        self.assertEqual(run["bindings"]["format"], "weekday_iso")
        self.assertEqual(run["answer"], "Friday, 2027-01-01")
        self.assertEqual(run["stages"][0]["details"]["source"], "what day is today")
        self.assertIn("desktop default", run["stages"][0]["details"]["format_source"])

    def test_inference_on_a_held_out_wording_and_zone(self):
        run = load_live_router().run("What day of the week is it today in Los Angeles?", INSTANT)
        self.assertEqual(run["answer"], "Thursday, 2026-12-31")
        self.assertEqual(run["program"], ["local_date", "weekday_iso"])

    def test_live_router_evaluates_the_full_desktop_input(self):
        router = load_live_router()
        # Put the operative reference at the far end of the desktop input.
        for prefix in ("What day is", "Give me the weekday and ISO date for"):
            for size in (513, 2048, 4096):
                text = prefix + " " * (size - len(prefix) - len("tomorrow?")) + "tomorrow?"
                with self.subTest(size=size, prefix=prefix):
                    self.assertEqual(router.run(text, INSTANT)["answer"], "Saturday, 2027-01-02")
        self.assertFalse(router.run("What day is" + " " * 4096 + "today?", INSTANT)["accepted"])

    def test_long_source_or_conflicting_tail_cannot_activate_a_calendar_graph(self):
        router = load_live_router()
        head = "Give me the weekday and ISO date for today."
        for end in (" Translate the date into French.", " Also give me tomorrow.",
                    " In Los Angeles and in Tokyo."):
            text = head + " " * 800 + end
            run = router.run(text, INSTANT)
            with self.subTest(end=end):
                self.assertFalse(run["accepted"])
                self.assertEqual(run["stages"][0]["name"], "normalize")
                self.assertEqual(run["stages"][0]["details"]["source"], text)
                self.assertNotIn("oversized", run["reason"])

    def test_format_default_does_not_override_other_tasks(self):
        for text in ("Translate what day is today into French", "what day is today in Boston",
                     "what day is today and tomorrow", "what day is today in Tokyo and Los Angeles"):
            with self.subTest(text=text):
                self.assertFalse(load_live_router().run(text, INSTANT)["accepted"])

    def test_plain_relative_days_reuse_the_explicit_program_and_shift_the_local_date(self):
        router = load_live_router()
        for plain, explicit, expected, offset in (
            ("what day is tomorrow ?", "Give me the weekday and ISO date for tomorrow.", "Saturday, 2027-01-02", 1),
            ("What's tomorrow's date in Los Angeles?", "Give me the weekday and ISO date for tomorrow in Los Angeles.",
             "Friday, 2027-01-01", 1),
            ("What day was it yesterday in America/Los_Angeles?",
             "Give me the weekday and ISO date for yesterday in America/Los_Angeles.", "Wednesday, 2026-12-30", -1),
        ):
            with self.subTest(plain=plain):
                plain_run = router.run(plain, INSTANT)
                labelled = router.run(explicit, INSTANT)
                self.assertEqual(plain_run["answer"], expected)
                self.assertEqual(plain_run["bindings"], labelled["bindings"])
                self.assertEqual(plain_run["bindings"]["offset_days"], offset)
                self.assertEqual(plain_run["program"], ["local_date", "shift_days", "weekday_iso"])
                self.assertEqual(plain_run["stages"][0]["details"]["source"], plain)
                self.assertEqual(plain_run["stages"][0]["details"]["effective_prompt"], explicit)

    def test_unknown_location_tense_conflict_and_other_tasks_never_get_the_plain_day_default(self):
        from moc_live_router import default_calendar_request
        for prompt in ("What day is tomorrow in Boston?", "What day is tomorrow in zone?",
                       "What day is tomorrow in Tokyo and Los Angeles?", "What day is today or tomorrow?",
                       "What day was it tomorrow?", "What day will it be yesterday?", "Is tomorrow a holiday?",
                       "What day is tomorrow? Also send an email.", "Translate 'what day is tomorrow' into French."):
            with self.subTest(prompt=prompt):
                self.assertIsNone(default_calendar_request(prompt))
                self.assertFalse(load_live_router().run(prompt, INSTANT)["accepted"])
