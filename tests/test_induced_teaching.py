from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import moc_induced_teaching as subsystem
from moc_ram import RamAdmissions
from moc_portable_teaching import submit_lesson

IDENTITY = {"adapter":"test","model":"fixture"}
LESSON = "A spall supplies three pieces. An order includes two extra pieces once. The unit names are spall and spalls."


class InductionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.store = RamAdmissions(Path(self.tmp)/"pathways")
        self.enterContext(patch.dict("os.environ",{"ANPM_AUTO_SLEEP":"off","ANPM_ROUTER_TEACHING":"off"}))
        self.enterContext(patch.object(subsystem,"teacher_configuration",return_value=IDENTITY))
        submit_lesson(self.store,"line_subtotal","arithmetic",{"implementation":"def extend(x,y): return x*y"},
                      {"id":"math-fixture","teacher_identity":IDENTITY,"finish_reason":"stop"})

    @staticmethod
    def teacher(messages,*,response_schema,max_tokens):
        fields=response_schema["properties"]
        obj={}
        if "per_unit_quote" in fields:
            obj={"rule":"uniform","per_unit_quote":"three pieces","once_per_order_quote":"two extra pieces"}
            return {"id":"source-audit","answer":json.dumps(obj),"structured":obj,"usage":{"kind":"unavailable"},
                    "finish_reason":"eos","elapsed_ms":1,"teacher_identity":IDENTITY}
        for key in fields:
            if key=="port":
                obj[key]="quantity"
            elif key.startswith("surface_"):
                n=int(key.split("_")[1])
                obj[key]=f"{n} "+("spall" if n==1 else "spalls")
            elif key.startswith("value_"):
                obj[key]=int(key.split("_")[1])*3+2
            else:
                line=next(s for s in messages[-1]["content"].splitlines() if s.startswith(key+" = "))
                obj[key]=line.split(" = ")[-1] in ("'spalls'","'spall'")
        return {"id":"challenge" if "applies_0" in fields else "demonstrations","answer":json.dumps(obj),
                "structured":obj,"usage":{"kind":"unavailable"},"finish_reason":"eos","elapsed_ms":1,
                "teacher_identity":IDENTITY}

    def test_persistent_graph_and_concurrent_retry(self):
        with patch.object(subsystem,"request_teacher",side_effect=self.teacher) as calls:
            with ThreadPoolExecutor(2) as callers:
                jobs=list(callers.map(lambda _:subsystem.discover(self.store,"job",LESSON),range(2)))
            self.assertEqual(calls.call_count,3)
        self.assertEqual(jobs[0],jobs[1])
        self.assertEqual(jobs[0]["status"],"admitted")
        rows=subsystem.active_records(RamAdmissions(self.store.path))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["aliases"],["spall","spalls"])
        from moc_induced_program import evaluate
        self.assertEqual(evaluate(rows[0]["program"],8),26)
        with self.assertRaisesRegex(ValueError,"different lesson"):
            subsystem.discover(self.store,"job",LESSON+" However another use exists.")

    def test_withhold_if_blind_challenge_denies_alias(self):
        def wrong(*args,**kw):
            r=self.teacher(*args,**kw)
            if r["id"]=="challenge":
                r["structured"]["applies_0"]=not r["structured"]["applies_0"]
                r["answer"]=json.dumps(r["structured"])
            return r
        with patch.object(subsystem,"request_teacher",side_effect=wrong):
            result=subsystem.discover(self.store,"wrong",LESSON)
        self.assertEqual(result["status"],"withheld")
        self.assertEqual(subsystem.active_records(self.store),[])

    def test_two_agreeing_teacher_calls_cannot_admit_wrong_physical_quantity(self):
        def correlated(*args,**kw):
            r = self.teacher(*args,**kw)
            for key in r["structured"]:
                if key.startswith("value_"):
                    r["structured"][key]=int(key.split("_")[1])
            r["answer"]=json.dumps(r["structured"])
            return r
        with patch.object(subsystem,"request_teacher",side_effect=correlated):
            result=subsystem.discover(self.store,"wrong-quantity",LESSON)
        self.assertEqual(result["status"],"withheld")
        self.assertIn("Source audit failed",result["reason"])
        self.assertEqual(subsystem.active_records(self.store),[])

    def test_recover_publication_without_teacher(self):
        with patch.object(subsystem,"request_teacher",side_effect=self.teacher) as calls:
            with patch.object(subsystem,"record_trial",side_effect=OSError("offline disk")):
                with self.assertRaises(OSError):
                    subsystem.discover(self.store,"resume",LESSON)
            self.assertEqual(subsystem.active_records(self.store),[])
            result=subsystem.discover(RamAdmissions(self.store.path),"resume",LESSON)
            self.assertEqual(result["status"],"admitted")
            self.assertEqual(calls.call_count,3)

    def test_historical_count_requalification_reuses_all_saved_responses(self):
        key = "role-recheck"
        with patch.object(subsystem, "request_teacher", side_effect=self.teacher):
            with patch.object(subsystem, "_qualify", side_effect=ValueError(subsystem.PREVIOUS_COUNT_REASON)):
                result = subsystem.discover(self.store, key, LESSON)
        job = self.store.path / subsystem.FOLDER / "jobs" / key
        self.assertEqual(result["status"], "withheld")
        # Model the exact format written by the earlier verifier.
        result.pop("source_verifier")
        (job / "result.json").write_text(json.dumps(result))
        with patch.object(subsystem, "request_teacher", side_effect=AssertionError("Offline retry contacted teacher")):
            current = subsystem.discover(self.store, key, LESSON)
            self.assertEqual(current["status"], "admitted")
            self.assertEqual(subsystem.discover(self.store, key, LESSON), current)
        self.assertEqual(json.loads((job / "before-count-roles-v1.json").read_bytes()), result)

    def test_historical_retry_with_missing_evidence_cannot_call_teacher(self):
        key = "role-missing"
        with patch.object(subsystem, "request_teacher", side_effect=self.teacher):
            with patch.object(subsystem, "_qualify", side_effect=ValueError(subsystem.PREVIOUS_COUNT_REASON)):
                previous = subsystem.discover(self.store, key, LESSON)
        job = self.store.path / subsystem.FOLDER / "jobs" / key
        previous.pop("source_verifier")
        (job / "result.json").write_text(json.dumps(previous))
        (job / "challenges-query.json").unlink()
        with patch.object(subsystem, "request_teacher", side_effect=AssertionError("New teacher call")):
            checked = subsystem.discover(self.store, key, LESSON)
            self.assertEqual(checked["status"], "withheld")
            self.assertIn("original query and response", checked["reason"])
            self.assertEqual(subsystem.discover(self.store, key, LESSON), checked)
        self.assertEqual(subsystem.active_records(self.store), [])
