from fractions import Fraction
import json
import operator
import os
from pathlib import Path
import re
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import moc_phrase_learning as learning
import moc_phrase_memory as memory
from moc_client import ask_moc
from moc_grounded_vision import Line
from moc_ram import RamAdmissions

STUDIES = ROOT/"docs/experiments"
OLD = json.loads((STUDIES/"2026-12-12-next-concept/evaluation.json").read_text())
CASE = next(r for r in OLD["cases"] if r["name"]=="Falls below at equality")
PROMPT = CASE["prompt"]
VISIBLE = CASE["before"]["answer"]


def native(text):
    return dict(id="instrumented-fallback",route="inkling",answer=text,finish_reason="eos",
                prompt_rows=17,decode_rows=5,engine_timings={})


def lines(reading):
    return [Line("OVEN",0,130,0,15),Line("SET TEMPERATURE",40,200,25,45),Line(reading,60,160,60,80)]


def trial(prompt, op):
    pairs = re.findall(r"is (\d+) °[FC]\. Evaluate:.*? (\d+) °[FC]\.",prompt)
    assert len(pairs)==3
    return native(json.dumps([int(op(int(a),int(b))) for a,b in pairs]))


class PhraseLearningTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        with tarfile.open(STUDIES/"2026-12-12-oven-retail-probe/execution-seed.tar.gz") as seed:
            seed.extractall(self.path,filter="data")
        self.store = RamAdmissions(self.path)
        self.addCleanup(patch.stopall)
        patch.dict(os.environ,{"ANPM_NEXT_CONCEPT_MODEL":"","ANPM_PHRASE_LEARNING":"on"}).start()

    def ask(self, prompt):
        return ask_moc(prompt,grounded=True,image="instrument.png",admissions_path=self.store,save=False)

    def request_and_finish(self, prompt=PROMPT,answer=VISIBLE,op=operator.lt):
        with patch("moc_grounded_desktop.read_ocr",return_value=lines("400 °F")), \
             patch("moc_client.native_control",return_value=native(answer)) as inkling, \
             patch.object(learning,"ask_probe",side_effect=lambda q:trial(q,op)) as probe:
            first = self.ask(prompt)
            self.assertTrue(memory.wait(self.path,15))
        self.assertEqual(inkling.call_count,1)
        self.assertEqual(inkling.call_args.args[0],prompt)
        return first,probe.call_count

    def test_cold_ordinary_checkpoint_and_reopened_execution_with_fresh_operands(self):
        first,n = self.request_and_finish()
        self.assertEqual(first["answer"],VISIBLE)
        self.assertEqual(first["route_kind"],"fallback")
        self.assertEqual(n,2)
        self.assertEqual((first["prompt_rows"],first["decode_rows"]),(17,5))
        info = first["phrase_learning"]
        self.assertEqual(info["status"],"queued")
        receipt = memory.receipt(self.path,info["context_key"],info["cue"])
        self.assertEqual((receipt["status"],receipt["label"]),("admitted","LT"))
        self.assertEqual((receipt["qualification"]["teacher_positions"],receipt["qualification"]["probe_positions"]),(66,44))
        self.store = RamAdmissions(self.path)
        prompt = PROMPT.replace("400","380").replace("2 bags","8 bags").replace("6.09","0.53")
        with patch("moc_client.native_control",side_effect=AssertionError("Unexpected fallback")), \
             patch("moc_grounded.read_ocr",return_value=lines("375 °F")):
            repeat = self.ask(prompt)
        self.assertEqual(repeat["phrase_learning"]["status"],"hit")
        self.assertEqual(repeat["answer"],"375 °F, 8 bags of oats, USD 4.24 before tax.")
        self.assertEqual((repeat["prompt_rows"],repeat["decode_rows"]),(0,0))
        with patch.dict(os.environ,{"ANPM_PHRASE_LEARNING":"off"}), \
             patch("moc_client.native_control",return_value=native(VISIBLE)), \
             patch("moc_grounded_desktop.read_ocr",return_value=lines("400 °F")):
            bypass = self.ask(PROMPT)
        self.assertEqual(bypass["route_kind"],"fallback")
        self.assertNotIn("phrase_learning",bypass)

    def test_malformed_or_self_contradictory_visible_answer_does_not_spawn_probes(self):
        for wrong in (VISIBLE+" Actually use 2 bags.", VISIBLE.replace("$30.45","$2.00"),
                      VISIBLE.replace("not below","below"),VISIBLE.replace("Temperature: 400","Temperature: 398")):
            row,n=self.request_and_finish(answer=wrong)
            self.assertEqual(row["answer"],wrong)
            self.assertEqual(row["phrase_learning"]["status"],"deferred")
            self.assertEqual(n,0)
        self.assertEqual(memory.stats(self.path)["pending"],0)

    def test_rejection_retains_ordinary_answer_and_never_executes_conflicting_rule(self):
        row, n = self.request_and_finish(op=operator.le)
        info = row["phrase_learning"]
        key = (self.path,info["context_key"],info["cue"])
        self.assertEqual(n,2)
        self.assertIsNone(memory.lookup(*key))
        self.assertIn("contradict",memory.receipt(*key)["qualification"]["reason"])
        again,n = self.request_and_finish()
        self.assertEqual(again["route_kind"],"fallback")
        self.assertEqual(n,0)

    def test_negation_unit_referent_scope_and_vague_cues(self):
        positive = learning.candidate(PROMPT.replace("falls below","is below"))
        negative = learning.candidate(PROMPT.replace("falls below","is not below"))
        self.assertNotEqual(positive[1:],negative[1:])
        metric = learning.candidate(PROMPT.replace("Fahrenheit","Celsius").replace("°F","°C"))
        self.assertNotEqual(metric[2],positive[2])
        for text in (PROMPT.replace("falls below","is roughly below"),PROMPT.replace("falls below","was below"),
                     PROMPT.replace("the reading","the kitchen temperature"), PROMPT+" Place an order.",
                     PROMPT.replace("400 °F","400 °C"),PROMPT.replace("need 5","need 2"),
                     PROMPT.replace("falls below","has stayed below"),PROMPT.replace("falls below","is not not above")):
            self.assertIsNone(learning.candidate(text),text)

    def test_no_standalone_binding_without_root_or_true_ordinary_teacher(self):
        self.store=RamAdmissions(self.path/"cold")
        row,n=self.request_and_finish()
        self.assertEqual(row["route_kind"],"fallback")
        self.assertEqual(row["phrase_learning"]["status"],"deferred")
        self.assertEqual(n,0)

    def test_verified_gate_metadata_and_complete_comparison_in_the_count_field(self):
        b,_,_=learning.candidate(PROMPT.replace("falls below","exceeds").replace("400","412"))
        answer = ('Oven reading: 410 °F\nGate check: one setting (“SET TEMPERATURE”) and one unit (“F”) — identified.\n'
                  'Since 410 °F does not exceed 412 °F, bag count: 5\nSubtotal: 5 × $6.09 = $30.45')
        def witness(text,units=("F",)):
            return learning.branch_witness(text,b,Fraction(410),units)
        self.assertFalse(witness(answer)["branch"])
        self.assertIsNone(witness(answer,("C",)))
        self.assertIsNone(witness(answer,("C","F")))
        for wrong in (answer.replace("does not exceed","exceeds"),answer.replace("°F,", "°C,"),
                      answer.replace("412 °F","409 °F"),answer.replace("TEMPERATURE","TIMER"),
                      answer.replace("identified.","unidentified."),answer.replace("410 °F does","415 °F does"),
                      answer.replace("bag count: 5","bag count: 3 or 5"),answer+"\nActually use two."):
            self.assertIsNone(witness(wrong),wrong)
        boundary = answer.replace("410","412").replace("does not exceed","is at least")
        self.assertIsNotNone(learning.branch_witness(boundary,b,Fraction(412),["F"]))
        self.assertIsNone(learning.branch_witness(boundary.replace("is at least","is not at least"),b,Fraction(412),["F"]))

    def test_independent_panels_distinguish_all_four_relations(self):
        b, cue, context = learning.candidate(PROMPT)
        obs=dict(binding=b,cue=cue,context_key=context,prompt=PROMPT)
        panels=list(learning.probe_rows(obs))
        self.assertNotEqual(panels[0][0]["threshold"],panels[1][0]["threshold"])
        self.assertNotEqual([r["reading"]==r["threshold"] for r in panels[0]],
                            [r["reading"]==r["threshold"] for r in panels[1]])
        for rows in panels:
            for op, label in ((operator.le,"LE"),(operator.lt,"LT"),(operator.gt,"GT"),(operator.ge,"GE")):
                answer=json.dumps([int(op(r["reading"],r["threshold"])) for r in rows])
                self.assertEqual(learning.parse_probe(answer,rows),label)
            for invalid in ("X","true","[true,false,true]","[1,0,1] otherwise X","[1,2,3]","[0,0,0]"):
                self.assertIsNone(learning.parse_probe(invalid,rows))
