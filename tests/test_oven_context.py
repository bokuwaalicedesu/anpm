import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from moc_client import ask_moc
from moc_context_links import remember
from moc_grounded_vision import Line
from moc_oven_composition import OVEN, bind, compose, displayed, reference
from moc_ram import RamAdmissions


def observations(*labels, title="OVEN"):
    return [Line(title,0,150,0,10),Line("SET TEMPERATURE",50,250,20,40),
            *(Line(text,100,200,60+30*i,80+30*i) for i,text in enumerate(labels))]


class OvenContext(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = RamAdmissions(self.temp.name)
        self.study = RamAdmissions(ROOT/"docs/experiments/2026-12-07-context-composition/oven/checkpoints")

    def load(self, source):
        for c in (OVEN,reference(source)[2]):
            r=self.study.lookup(c)
            self.store.admit(c,r["program"],r["provenance"],graph=r["graph"])

    def test_root_and_typed_link_required(self):
        with patch("moc_grounded.read_ocr") as read:
            self.assertIn("Missing admitted",compose(self.store,"img","F")["reason"])
            self.load("C")
            self.assertIn("No validated",compose(self.store,"img","F")["reason"])
            self.assertIn("Missing admitted",compose(self.store,"img","C")["reason"])
            read.assert_not_called()

    def test_direction_and_changed_inputs_on_recovered_graphs(self):
        for source,target,printed,expected in (("F","C","113 °F","45"),("C","F","10 °C","50"),
                                               ("F","C","99 °F","335/9")):
            self.load(source)
            remember(self.store.path,*reference(source))
            with patch("moc_grounded.read_ocr",return_value=observations(printed)):
                result=compose(RamAdmissions(self.store.path),"img",target)
                tr=result["trace"]
                self.assertEqual(tr["result"],expected)
                self.assertTrue(tr["link"]["registered"] and tr["link"]["used"])
                self.assertEqual([n["op"] for n in tr["nodes"][:2]],["source_png","read_ocr"])
                self.assertEqual(tr["edges"][-1]["to"],tr["nodes"][2]["id"])
                self.assertEqual(len({n["contract_id"] for n in tr["nodes"]}),2)

    def test_ambiguity_and_device_identity(self):
        for p in ("What is the oven setting in C or F?", "What is the oven's timer in F?",
                  "What is the oven setting in C if it were 25 degrees warmer?"):
            self.assertIsNone(bind(p))
        for readings in (observations("150"),observations("?"),observations("175 °C","176 °C"),
                         observations("150 °C",title="WATER HEATER")):
            with self.assertRaises(ValueError):
                displayed(readings)

    def test_disagreeing_readout_falls_back_after_child_execution(self):
        self.load("C")
        remember(self.store.path,*reference("C"))
        with patch("moc_grounded.read_ocr",return_value=observations("150 °C","315 °F")):
            candidate=compose(self.store,"img","F")
            self.assertIsNone(candidate["answer"])
            self.assertIn("disagree",candidate["reason"])
            self.assertTrue(candidate["trace"]["link"]["used"])
            self.assertEqual(len(candidate["trace"]["nodes"]),6)

    def test_desktop_events_locate_real_nodes_and_typed_input(self):
        self.load("C")
        remember(self.store.path,*reference("C"))
        events=[]
        with patch("moc_grounded.read_ocr",return_value=observations("215 °C")):
            run=ask_moc("What is the oven setting in Fahrenheit?",image="img",grounded=True,
                        admissions_path=self.store,save=False,on_event=events.append)
        self.assertEqual(run["execution_route"],"ANPM + OCR")
        self.assertEqual(run["prompt_rows"]+run["decode_rows"],0)
        self.assertEqual(run["context_trace"]["result"],"419")
        hits=[e["stage"]["details"] for e in events if e["stage"]["name"]=="admission"]
        self.assertEqual({h["contract"]["domain"] for h in hits},{"temperature","oven"})
        stages=[e["stage"]["details"] for e in events if e["stage"]["name"].startswith("node_")]
        self.assertEqual(len(stages),6)
        self.assertEqual(stages[2]["input_value"],["215","C"])
        self.assertTrue(all("output_value" in n and "input_value" in n for n in stages))
