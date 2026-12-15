"""Guards and live variable binding for typed grounded teacher proposals."""
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from moc_grounded import bind, learn, try_serve, validate
from moc_grounded_ops import SCHEMA
from moc_ram import RamAdmissions


def dag(*rows):
    nodes = [{"op":op,"inputs":list(refs)} for op,*refs in rows]
    return {"schema":SCHEMA,"nodes":nodes,"output":len(nodes)-1}


CONVERSION = dag(("source_celsius",),("scale_nine_fifths",0),("plus_32",1),("worked_conversion",0,2))


class Grounded(unittest.TestCase):
    def test_changed_value_compiled_by_teacher(self):
        with TemporaryDirectory() as tmp:
            store = RamAdmissions(tmp)
            b = bind("The dial reads 175 Celsius. Give the Fahrenheit equivalent and explain how you converted it.")
            self.assertIsNone(try_serve(store,b)[0])
            no = learn(store,b,"344 °F using C × 9/5 + 32",verified=True,proposed_graph=CONVERSION)
            self.assertFalse(no["admitted"])
            self.assertFalse(learn(store,b,"347 °F using C × 9/5 + 32",verified=False,proposed_graph=CONVERSION)["admitted"])
            rejected = learn(store,b,"347 °F using C × 9/5 + 32",verified=True,proposed_graph=CONVERSION,
                             validate_candidate=lambda result: "stale artifact" in result["answer"])
            self.assertFalse(rejected["admitted"])
            self.assertFalse(store.records())
            yes = learn(store,b,"347 °F using C × 9/5 + 32",verified=True,proposed_graph=CONVERSION)
            self.assertTrue(yes["admitted"],yes)
            new = bind("Convert -12.5 Celsius to Fahrenheit and show the calculation")
            row,why = try_serve(RamAdmissions(tmp),new)
            self.assertIsNotNone(row,why)
            self.assertIn("9.5 °F",row["answer"])
            self.assertEqual([n["inputs"] for n in row["nodes"]],[[],[0],[1],[0,2]])
            self.assertIsNone(bind("Convert -12.5 Celsius to Fahrenheit and email the results"))

    def test_dead_nodes_wrong_types_or_fake_values_are_rejected(self):
        for graph in (dag(("source_celsius",),("plus_32",0)),dag(("source_celsius",),("source_png",)),
                      dag(("source_celsius",),("scale_nine_fifths",2)),dag(("read_ocr",))):
            with self.assertRaises(ValueError):
                validate(graph,"Conversion")
        wrong = dag(("source_celsius",))
        wrong["nodes"][0]["value"]="175"
        with self.assertRaises(ValueError):
            validate(wrong,"Celsius")

    def test_calendar_date_rebound_with_time_zone(self):
        graph = dag(("request_zone",),("reference_instant",),("local_date",1,0),("add_one_day",2),
                    ("weekday",3),("svg_ticket",0,4))
        with TemporaryDirectory() as tmp:
            store = RamAdmissions(tmp)
            b = bind("Return tomorrow's weekday in Seoul and create an SVG ticket displaying it.")
            args = dict(instant="2026-12-07T12:00:00+00:00")
            checked = learn(store,b,"Tuesday",verified=True,proposed_graph=graph,**args)
            self.assertTrue(checked["admitted"],checked)
            b=bind("Give tomorrow’s weekday in Los Angeles and make an SVG ticket showing it")
            row,why = try_serve(store,b,instant="2026-12-07T00:05:00+00:00")
            self.assertIsNotNone(row,why)
            self.assertIn("Monday",row["answer"])
            self.assertIn("Los Angeles",row["answer"])
            self.assertIsNone(try_serve(store,b,instant="2026-12-07")[0])
