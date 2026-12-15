import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_calendar_compound import independent_questions
from moc_capacity_followup import Demand, PREVIOUS, bind
from moc_concept_explanation import parse
from moc_transfer_learning import bind as transfer, portable_context


class ScopeContextTests(unittest.TestCase):
    def test_zone_direction(self):
        self.assertIsNotNone(independent_questions("What day is today in Los Angeles? And what day is tomorrow?"))
        self.assertIsNone(independent_questions("What day is today and what day is tomorrow in Los Angeles?"))
        self.assertIsNone(independent_questions("What day is today in Tokyo? And what day is tomorrow in an unknown place?"))

    def test_capacity_binding_is_session_local_and_absolute(self):
        msg = "If my RAM capacity drops to 8 GB what would happen?"
        self.assertIsNone(bind(msg))
        token = PREVIOUS.set(Demand("ram", "9 GB", "installed", 2))
        try:
            frame, source = bind(msg)
            self.assertEqual((frame.rank, source, frame.show(frame.demand)), (-1, 2, "9 GB"))
            self.assertIsNone(bind(msg.replace("drops to", "drops by")))
            self.assertIsNone(bind(msg.replace("RAM", "disk")))
            self.assertIsNone(bind(msg.replace("what would happen", "and my workload doubles what would happen")))
        finally:
            PREVIOUS.reset(token)
        self.assertIsNone(bind(msg))

    def test_mechanism_is_its_own_facet(self):
        self.assertEqual(parse("How does the Internet works?").facet, "how")
        self.assertEqual(parse("How does the Internet work?").subject, "Internet")
        self.assertIsNone(parse("How does the Internet work if my modem is disconnected?"))

    def test_unfinished_program_retries_only_at_automatic_limit(self):
        from moc_client import _exhausted_free_text
        row = dict(route="inkling", finish_reason="limit", answer="Example\n```python\nreturn points[", token_budget={"requested":None,"effective":32,"sampled":32})
        self.assertTrue(_exhausted_free_text(row))
        self.assertFalse(_exhausted_free_text(dict(row,answer="Partial prose")))
        self.assertFalse(_exhausted_free_text(dict(row,answer=row["answer"]+"0]\n```")))
        self.assertFalse(_exhausted_free_text(dict(row,token_budget={"requested":32,"effective":32,"sampled":32})))

    def test_terminal_unanswered_review_returns_immediately(self):
        import json
        from tempfile import TemporaryDirectory
        import runpy
        runner = runpy.run_path(str(Path(__file__).resolve().parents[1]/"scripts/run-phase3-batch.py"))
        with TemporaryDirectory() as tmp:
            journal=Path(tmp)
            (journal/"unanswered").mkdir()
            receipt={"id":"failed","decision":"unanswered","created_at":10}
            (journal/"unanswered/failed.json").write_text(json.dumps(receipt))
            self.assertEqual(runner["wait_for_job"](journal,"failed",0),receipt)

    def test_retail_role_and_limits(self):
        q="I have 5 apples and get 1 apple from {}. How many apples do I have now?"
        site=transfer(q.format("a grocery store"))
        self.assertEqual(site.context["counterparty_kind"],"retail_premises")
        self.assertEqual(transfer(q.format("rocery store")).context,site.context)
        self.assertNotIn("counterparty_kind",transfer(q.format("Alice")).context)
        self.assertEqual(portable_context(site)["counterparty_kind"],"retail_premises")
        for invalid in ("rocery","my own pantry","a grocery store if it opens","a shop or myself"):
            self.assertIsNone(transfer(q.format(invalid)))


if __name__=="__main__":
    unittest.main()
