from pathlib import Path
import datetime as dt
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from moc_calendar_compound import independent_questions
from moc_client import ask_moc
from moc_ram import RamAdmissions

INSTANT=dt.datetime(2026,12,31,15,30,tzinfo=dt.timezone.utc)
PROMPT="what day is today ? and what day will it be tomorrow ?"


class CalendarCompoundTest(unittest.TestCase):
    def test_delimiters_preserve_format_and_scope(self):
        for req in ("Give me tomorrow’s weekday and ISO date in Tokyo.",
                    "What day is today and what day is tomorrow in Los Angeles?",
                    "What day is today and what is two plus two?",
                    "What day is today? What day will it be tomorrow if we cross the date line?",
                    "What day is today or what day is tomorrow?",
                    'Translate "what day is today? what day is tomorrow?"',
                    "What day is today? What day is tomorrow in Cairo?",
                    "Give me today’s ISO date in <zone> and give me tomorrow’s ISO date in <zone>",
                    "What day is today and tomorrow?"):
            with self.subTest(req=req):
                self.assertIsNone(independent_questions(req))
        first="Give me today’s weekday and ISO date in Tokyo."
        second="Give me tomorrow’s ISO date in Los Angeles."
        self.assertEqual(independent_questions(first+" and "+second),[first,second])
        self.assertEqual(independent_questions("What day is it today? What day is tomorrow?"),
                         ["What day is it today","What day is tomorrow?"])

    def test_partial_learns_only_missing_clause_and_restarts(self):
        calls=[]
        def teacher(question,*unused,**options):
            calls.append(question)
            answer="Saturday, 2027-01-02" if "tomorrow" in question else "Friday, 2027-01-01"
            return dict(id="mock-teacher",answer=answer,route="inkling",finish_reason="eos",
                        prompt_rows=32,decode_rows=8,engine_timings={})
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            with patch("moc_client.native_control",side_effect=teacher):
                ask_moc("what day is today ?",instant=INSTANT,admissions_path=RamAdmissions(path),save=False)
                calls.clear()
                events=[]
                r=ask_moc(PROMPT,instant=INSTANT,admissions_path=RamAdmissions(path),save=False,
                          on_event=events.append)
            self.assertEqual(calls,["what day will it be tomorrow ?"])
            self.assertEqual([s["decision"] for s in r["subtasks"]],["hit","admitted"])
            self.assertEqual((r["prompt_rows"],r["decode_rows"],r["route"]), (32,8,"hybrid"))
            self.assertEqual(len(r["foreground_teacher_calls"]),1)
            self.assertEqual([e["stage"] for e in events if e["kind"]=="stage"],r["stages"])
            self.assertEqual(len(list(path.glob("*.apm"))),2)
            with patch("moc_client.native_control",side_effect=AssertionError("unexpected fallback")):
                r=ask_moc("Which day is tomorrow and what day is today?",instant=INSTANT,
                          admissions_path=RamAdmissions(path),save=False)
            self.assertEqual((r["prompt_rows"],r["decode_rows"],r["route"]), (0,0,"moc"))
            self.assertEqual(r["answer"],"1. Saturday, 2027-01-02\n2. Friday, 2027-01-01")
            self.assertCountEqual([s["decision"] for s in r["subtasks"]],["hit","hit"])


if __name__=="__main__":
    unittest.main()
