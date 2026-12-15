from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))

from moc_goods_apps import Spec, bind, link
from moc_goods_ir import check_actions, check_math, compile_actions, compile_function, expressions, extract_actions


class GoodsTests(unittest.TestCase):
    def test_restrict_compiler_and_control_on_rounding(self):
        right=compile_function("math","def extend(unit, count):\n    return count * unit")
        self.assertEqual(expressions(right,(7,4),1),(28,))
        self.assertEqual(check_math("math",right),{"target":True,"control":True})
        with self.assertRaises(ValueError):
            compile_function("math","def extend(unit, count):\n    return int(count) * unit")
        with self.assertRaises(ValueError):
            compile_function("math","def extend(unit, count):\n    if count > 5: raise ValueError()\n    return count * unit")
        wrong=compile_function("economics","def levy(net,bps):\n    val = net*bps//10000\n    return val, net+val")
        self.assertFalse(check_math("economics",wrong)["control"])
        with self.assertRaises(ValueError):
            compile_function("economics","def levy(net,bps):\n    return net//bps,net")

    def test_cli_learning_validates_accepted_and_misordered_operations(self):
        self.assertTrue(all(check_actions(compile_actions("ARGS ARITY PARSE NATURAL APPLY LABEL")).values()))
        self.assertTrue(all(check_actions(compile_actions("ARGS PARSE NATURAL ARITY APPLY LABEL")).values()))
        self.assertFalse(check_actions(compile_actions("ARGS PARSE APPLY ARITY NATURAL LABEL"))["target"])

    def test_visible_teacher_steps_supply_the_program(self):
        lesson=("1. Read the positional fields.\n2. Parse fields as nonnegative integers.\n"
                "3. Check the exact count.\n4. Run the calculation.\n5. Print the labeled outputs in order.")
        learned=extract_actions(lesson)
        self.assertEqual(learned,compile_actions("ARGS PARSE NATURAL ARITY APPLY LABEL"))
        self.assertTrue(all(check_actions(learned).values()))
        with self.assertRaises(ValueError):
            extract_actions(lesson.replace("nonnegative integers","integers"))
        self.assertFalse(check_actions(extract_actions(lesson.replace("Parse fields as nonnegative integers.",
            "Run the calculation.").replace("4. Run the calculation.","4. Parse fields as nonnegative integers.")))["target"])

    def test_demand_for_programming_and_math_and_tax_component(self):
        ctx=Spec("widgets",975,("total","tax"))
        codes=dict(math=compile_function("math","def extend(a,b):\n return a*b"),
                   economics=compile_function("economics","def levy(a,b):\n tax=(a*b+5000)//10000\n return tax,a+tax"),
                   python=compile_actions("ARGS ARITY PARSE NATURAL APPLY LABEL"))
        available={k:(v,{"root":k}) for k,v in codes.items()}
        code,roots,links=link(ctx,available)
        self.assertEqual(roots,[{"root":"math"},{"root":"economics"},{"root":"python"}])
        self.assertIn("rate = 975",code)
        self.assertEqual([l["port"] for l in links][-2:],["total","tax"])
        for k in codes:
            with self.assertRaisesRegex(ValueError,k):
                link(ctx,{n:v for n,v in available.items() if n!=k})

    def test_decline_unbound_constraints(self):
        q=("Build a Python CLI for paper sales with a fictional 2.5% add-on tax. "
           "Take unit price in cents and quantity. Show tax and total. "
           "Use half-up cent rounding on the line.")
        self.assertEqual(bind(q)[0],Spec("paper",250,("tax","total")))
        for other in (" Apply a student rebate.", " Read and upload a sales file.", " Tax each individual piece."):
            self.assertIsNone(bind(q+other)[0])
        self.assertIsNone(bind(q.replace("2.5%","2.555%"))[0])
        for bad in (("paper\nmore",10,("total",)), ("paper",True,("total",)), ("paper",None,("unknown",))):
            with self.assertRaises(ValueError):
                Spec(*bad)
