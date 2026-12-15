from datetime import datetime, timezone
from pathlib import Path
from unittest import TestCase
from tempfile import TemporaryDirectory
from fractions import Fraction
import sys

from moc_event_count import bind,qualify
from moc_clarification import render,graph_for
from moc_ram import RamAdmissions
from moc_graph_codec import pack_graph,unpack_graph

PROMPT=("Daily, Noor copies q files. If Noor has 80 copied files now, she will have 200 files "
        "at the end of July. What is the value of q?")
NOW="2026-12-13T07:00:00+00:00"

class EqualDailyTests(TestCase):
    def setUp(self):
        self.store=RamAdmissions(Path(self.enterContext(TemporaryDirectory()))/"pathways")
        self.item=dict(prompt=PROMPT,teacher_finish="eos",teacher_answer="It depends.",
                       teacher_id="primary",teacher_adapter="native",reference=NOW,prompt_positions=28,decode_positions=11)
        self.frame=bind(PROMPT,NOW)
        self.assertIsNotNone(self.frame)

    def test_admission_requires_two_distinct_completed_counts_and_teacher_clarification(self):
        f=self.frame
        def nomination(q,choices):
            for label in ("SAME_ADDITION","CONDITION_ON_ELAPSED_DAYS","ASK_INTERVAL"):
                if label in choices:
                    return label
        def probe(q):
            n=next(n for n in f.days if "exactly "+str(n)+" daily additions" in q)
            return {"prompt":q,"id":"probe-"+str(n),"teacher_adapter":"native","finish_reason":"eos","route":"inkling",
                    "prompt_rows":30,"decode_rows":10,"answer":"RESULT = "+str((f.final-f.initial)//n)}
        failed=qualify(self.store,self.item,"basic_math",nomination,probe=lambda q:{**probe(q),"answer":"RESULT = 888"})
        self.assertEqual(failed["decision"],"withheld")
        self.assertIsNone(self.store.lookup_execution(f.contract()))
        echo=qualify(self.store,self.item,"basic_math",nomination,probe=lambda q:{**probe(q),"prompt":PROMPT})
        self.assertEqual(echo["decision"],"withheld")
        stand=qualify(self.store,self.item,"basic_math",
                lambda q,opts: "UNCONDITIONAL_SUPPORTED" if "UNCONDITIONAL_SUPPORTED" in opts else nomination(q,opts),probe=probe)
        self.assertEqual(stand["decision"],"withheld")
        self.assertIsNone(self.store.lookup_execution(f.contract()))
        result=qualify(self.store,self.item,"inventory_count",nomination,probe=probe)
        self.assertEqual(result["decision"],"admitted")
        record=RamAdmissions(self.store.path).lookup_execution(f.contract())
        self.assertEqual(record["graph"],graph_for(f.reason))
        self.assertEqual(unpack_graph(*pack_graph(record["graph"],record["program"])),record["graph"])
        self.assertIn("How many daily additions",render(record["program"][-1],f.value))

    def test_duration_and_scope_controls_do_not_request_missing_count(self):
        for q in (PROMPT.replace("What is", "Exactly 10 daily additions will occur. What is"),
                  PROMPT.replace("Noor copies q","Noor copies two"),
                  PROMPT.replace("80 copied files","80 encrypted files"),
                  PROMPT.replace("200 files","200 pages"),
                  PROMPT.replace("she will","Rob will")):
            self.assertIsNone(bind(q,NOW))
        # July 1 allows 30 or 31 daily additions, 120/30 is integral.
        self.assertIsNone(bind(PROMPT,"2027-07-01T10:00:00+00:00"))
        self.assertNotEqual(bind(PROMPT,NOW).contract(),
                            bind(PROMPT.replace("copies q files","saves q files").replace("copied files","saved files"),NOW).contract())
