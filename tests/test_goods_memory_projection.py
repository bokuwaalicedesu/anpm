from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_goods_apps import context
from moc_memory import Projection, Record
from moc_memory_live import MemoryLesson
from moc_spatial_layout import layout


class GoodsMemoryProjectionTest(unittest.TestCase):
    def test_numeric_operands_share_a_level_and_opaque_text_stays_out_of_the_graph(self):
        math = Record(context("math"), ["a"*64, "050001"], {})
        unknown = Record({"domain":"extension"}, ["unknown_format", "b"*64], {})
        combined = Projection([math, unknown])
        self.assertEqual(unknown.step_count, 0)
        self.assertIn("error", unknown.decoded)
        self.assertIn(math, combined.contexts.members["Goods-tax app components"])
        self.assertEqual(math.step_count, 4)
        world = layout(Projection([math]))
        price, quantity, times, subtotal = [world[f"{math.key}/{i}"] for i in range(4)]
        self.assertEqual(price[1], quantity[1])
        self.assertLess(price[1], times[1])
        self.assertLess(times[1], subtotal[1])
        self.assertEqual({e["label"] for e in combined.decoded_edges.values()},
                         {"Left operand", "Right operand", "Produces subtotal"})

    def test_a_request_highlights_only_the_component_versions_it_really_used(self):
        components = [Record(context(kind), [digest*64, body], {}) for kind, digest, body in
                      (("math","a","050001"),("economics","b","060305000102138802271003000603050001021388022710"),
                       ("python","c","000102030405"))]
        g = Projection(components)
        math, economics, python = components
        lesson = SimpleNamespace(lit=set(), component_links={}, view=SimpleNamespace(full_projection=g))
        trace = dict(accepted=True, route="moc", goods_app=dict(
            roots=[dict(graph_id=r.key, root=r.decoded["kind"], source_id=r.program[0]) for r in components],
            links=[dict(source=math.key, target=economics.key, port="subtotal"),
                   dict(source=economics.key, target=python.key, port="tax")]))
        MemoryLesson.record_goods_build(lesson, trace)
        self.assertEqual(lesson.lit, {r.key for r in components})
        self.assertEqual(len(lesson.component_links[economics.key]), 2)
        lesson.lit.clear()
        lesson.component_links.clear()
        trace["goods_app"]["roots"][0]["source_id"] = "d"*64
        MemoryLesson.record_goods_build(lesson, trace)
        self.assertEqual(lesson.lit, set())
        self.assertEqual(lesson.component_links, {})
