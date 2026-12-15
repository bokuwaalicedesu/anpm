import re
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from moc_goods_apps import context
from moc_goods_ir import compile_actions, compile_function
from moc_goods_graph_view import decode_component


def read(kind, blob):
    return decode_component(context(kind), ["0"*64,blob.hex()])


class GoodsGraphViewTests(unittest.TestCase):
    def test_ordered_operands_and_roles_follow_the_encoded_expression(self):
        blob=compile_function("math","def extend(unit,count):\n    return count - unit")
        graph=read("math",blob)
        self.assertEqual(graph["code_bytes"],3)
        operator=next(n for n in graph["nodes"] if n["op"]=="subtract")
        self.assertEqual(operator["offset"],0)
        self.assertEqual(graph["input_ports"],{"price":0,"quantity":1})
        operands=[(edge["label"],edge["source"]) for edge in graph["edges"] if edge["target"]==operator["id"]]
        self.assertEqual(operands,[("Left operand",1),("Right operand",0)])
        self.assertEqual(graph["edges"][-1]["target"],graph["output_ports"]["subtotal"])
        self.assertFalse(any(re.fullmatch(r"[0-9a-f]+",n["label"]) for n in graph["nodes"]))

    def test_two_separately_encoded_outputs_do_not_invent_a_shared_tax_node(self):
        blob=compile_function("economics","def levy(net,bps):\n tax=(net*bps+5000)//10000\n return tax,net+tax")
        graph=read("economics",blob)
        self.assertEqual(graph["code_bytes"],24)
        self.assertEqual(set(graph["output_ports"]),{"tax","total"})
        self.assertEqual([n["offset"] for n in graph["nodes"] if n["op"]=="floor_divide"],[0,13])
        self.assertCountEqual([n['value'] for n in graph['nodes'] if n['kind']=='constant'],[5000,10000,5000,10000])
        self.assertFalse(any(e['source']==graph['output_ports']['tax'] for e in graph['edges']))
        self.assertTrue(all(e["source"]<e["target"] for e in graph["edges"]))

    def test_actual_cli_order_is_separate_from_data_dependencies(self):
        ordered="ARGS PARSE NATURAL ARITY APPLY LABEL"
        graph=read("python",compile_actions(ordered))
        ops=graph["action_nodes"]
        self.assertEqual(list(ops),ordered.split())
        control=[(e["source"],e["target"]) for e in graph["edges"] if e["kind"]=="control"]
        self.assertEqual(control,list(zip(list(ops.values())[:-1],list(ops.values())[1:])))
        data=[(e["source"],e["target"]) for e in graph["edges"] if e["kind"]=="data"]
        self.assertIn((ops["PARSE"],ops["APPLY"]),data)
        self.assertIn((graph["input_ports"]["labels"],ops["LABEL"]),data)
        self.assertNotIn((ops["ARITY"],ops["APPLY"]),data)
        self.assertEqual(graph["edges"][-1]["target"],graph["output_ports"]["stdout"])

    def test_invalid_frames_unknown_policy_and_read_before_write(self):
        self.assertIsNone(decode_component({"domain":"unrelated"},["bad","bad"]))
        for program in (["bad","0001"], ["0"*64,"zz"], ["0"*64,"0000"], ["0"*64,"05"]):
            with self.assertRaises(ValueError):
                decode_component(context("math"),program)
        with self.assertRaises(ValueError):
            read("economics",compile_function("economics","def levy(a,b):\n return a, b")+b"\0")
        with self.assertRaises(ValueError):
            read("python",compile_actions("ARGS APPLY PARSE NATURAL ARITY LABEL"))
