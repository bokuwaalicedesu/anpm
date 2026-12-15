"""Stress the source and clock restrictions without invoking a teacher."""
from datetime import datetime, timezone
import json
from pathlib import Path
import unittest
try:
    from moc_event_count import bind
except ImportError:
    from staged_event_count import bind
here=Path(__file__).resolve().parent
base=json.loads((here/"panel.json").read_bytes())["rows"][0]["prompt"]
instant=datetime(2026,12,13,3,tzinfo=timezone.utc)
class Guard(unittest.TestCase):
    def test_countermodels(self):
        b=bind(base,instant)
        self.assertEqual((b.initial,b.final,b.unit),(400,1330,"pages"))
        self.assertEqual(b.actual_clock_days,(108,109))
        self.assertEqual(b.days,(30,31))
        self.assertNotEqual((b.final-b.initial)//b.days[0],(b.final-b.initial)//b.days[1])
    def test_explicit_days_ambiguity_and_calendar(self):
        rows=json.loads((here/"panel.json").read_bytes())["rows"]
        for r in rows[1:]:
            self.assertIsNone(bind(r['prompt'],instant))
        # March 1 permits an integral reading on 30 or 31 additions.
        self.assertIsNone(bind(base, datetime(2027,3,1,5,tzinfo=timezone.utc)))
        # A single-week reading yields 10/day for this changed delta.
        self.assertIsNone(bind(base.replace("1330","470"),instant))
    def test_scope_and_binding_controls(self):
        for probe in (base.replace("She will","Lea will"),
                      base.replace("in her bookmarks library at","in his bookmarks library at"),
                      base.replace("400 bookmarked pages","400 archived pages"),
                      base.replace("in a week","for exactly six days"),
                      base.replace("end of March","end of next week"),
                      base.replace("every day","sometimes").replace("Every day","Sometimes"),
                      base.replace("400 bookmarked pages","400 bookmarks"),
                      base.replace("variable x","variable y")):
            self.assertIsNone(bind(probe,instant),probe)
    def test_other_objects_and_changed_modifier(self):
        another=("Daily, Noor copies q files. If Noor has 80 copied files now, she will have 200 files "
                 "at the end of July. What is the value of q?")
        f=bind(another,instant)
        self.assertEqual((f.action,f.unit),("copies","files"))
        changed=base.replace("from the research she does on her browser","from assigned tasks")
        self.assertNotEqual(bind(base,instant).contract(),bind(changed,instant).contract())
if __name__=="__main__":unittest.main()
