"""Numerical records should render semantic instructions and their true operands."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import moc_discrete_relation as integer
import moc_interval_induction as duration
from moc_memory import Record, Projection
from moc_memory_desktop import procedure_storage
from moc_spatial_layout import layout


class NumericGraphProjection(unittest.TestCase):
    def test_integer_code_stays_out_of_labels(self):
        record = Record(integer.key("power_digit"),
                        integer.pack("power_digit", {"POWER": ["raised to"], "DIGIT": [], "POSITION": []}), {})
        self.assertEqual(record.parents(3), [0, 1, 2])
        self.assertEqual(record.parents(4), [3])
        self.assertEqual(record.decoded["nodes"][3]["label"], "Power mod 10")
        self.assertEqual(record.decoded["code_bytes"], 4)
        world = Projection([record])
        self.assertTrue(layout(world))
        self.assertNotIn(record.program[2], [node.title for node in world.nodes.values()])
        self.assertIn("Instruction bytes", dict(procedure_storage(record, None)[0]))
        self.assertIn("error", Record(record.contract, record.program[:2] + ["bad"], {}).decoded)

    def test_absolute_gap_selects_the_two_rates_before_the_duration(self):
        from moc_three_port_calculus import VERSION, graph
        code = bytes([0,1,36,2,34])
        rec = Record(graph(code),[VERSION,code.hex()], {})
        self.assertEqual(rec.title,"|A − B| × C")
        self.assertEqual(rec.parents(2),[0,1])
        self.assertEqual(rec.parents(4),[2,3])
        self.assertEqual(Record(graph(code),[VERSION,"0001200222"],{}).step_count,0)

    def test_packed_rate_reader_shows_meaningful_sources(self):
        from unittest.mock import patch
        from moc_rate_composition import VERSION, key
        from moc_numeric_graph_view import three_port_fields
        row=dict(source="ab"*32, claim="One travels at {0} and another at {1}", goal="how far in {2}",
                 code="0001200222", names=["first rate","second rate","time"], basis="km/h")
        with patch("moc_rate_composition.decode", return_value=[[row]]):
            r=Record(key(0),[VERSION,"compact"],{})
        self.assertEqual(r.parents(3),[0,1,2])
        self.assertEqual([n["label"] for n in r.decoded["nodes"]],["Statement","Question","Rate unit","Bind quantities"])
        self.assertIn(row["source"], r.decoded["rows"])
        self.assertIn("error", Record(key(0),[VERSION,"invalid"],{}).decoded)
        self.assertFalse(three_port_fields(dict(postfix="ff")))

    def test_repeated_divisor_preserves_offsets(self):
        rec = Record(integer.key("multiple"),integer.pack("multiple",{"MAX":[],"LIMIT":[],"STEP":[]}),{})
        self.assertEqual(rec.parents(6), [4, 5])
        self.assertEqual(rec.parents(4), [2, 3])
        self.assertEqual([n["offset"] for n in rec.decoded["nodes"] if n.get("port")=="divisor"], [3, 5])

    def test_reversed_currency_binding_lights_up_the_registered_call(self):
        from types import SimpleNamespace
        from moc_two_port_frames import BOTH, MONEY_GRAPH, VERSION
        from moc_context_links import reference
        from moc_numeric_graph_view import mark_execution

        key = dict(domain="basic_economics", policy=VERSION, operation="bind_pair", shape="b"*64)
        buyer = Record(key, [VERSION,"05"], {})
        self.assertEqual(buyer.decoded["nodes"][0]["label"],"First price · #2")
        self.assertEqual(Record(key,[VERSION,"02"],{}).step_count,0)
        price = Record(BOTH, ["base","rate","multiply","add"], {}, graph=MONEY_GRAPH)
        link = reference(key, "evaluate", BOTH, "price,factor", "dollars")
        world = Projection([buyer, price], [link])
        lesson = SimpleNamespace(view=SimpleNamespace(full_projection=world), lit=set(), transfers={})
        trace = dict(stages=[dict(name="relative_price", status="ok", details=dict(
            reader_contract_id=buyer.key, graph_contract_id=price.key, roles={"known_price":8,"multiplier":4}
        ))])
        mark_execution(lesson,trace)
        self.assertEqual(len(lesson.transfers), 1)
        self.assertEqual(len(lesson.lit), 8)
        self.assertIn("Second price",world.nodes[price.key+"/2"].title)

    def test_duration_mapping_and_grouped_subtraction(self):
        graph = Record(duration.GRAPH, [duration.VERSION,"0001022021"], {})
        self.assertEqual(graph.parents(4), [0,3])
        self.assertEqual(graph.step_name(3), "add")
        key = dict(duration.FRAME, form="a"*64, unit="minute")
        mapping = Record(key, [duration.VERSION,"01000201"], {})
        self.assertEqual(mapping.decoded["nodes"][0]["label"], "Total time · #2")
        self.assertIn("Zero", mapping.decoded["summary"])
        self.assertTrue(layout(Projection([graph, mapping])))
        self.assertEqual(Record(key, [duration.VERSION,"000102ff"], {}).step_count, 0)


if __name__ == "__main__":
    unittest.main()
