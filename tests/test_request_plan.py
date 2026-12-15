import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from moc_request_plan import Step, UNKNOWN, execute_plan


class RequestPlanTest(unittest.TestCase):
    def run_choice(self, condition):
        # Declare the consumer first. Only dependencies define execution order.
        steps = [Step("result","Count",select=("pred","left","right")),
                 Step("right","Count",when=("pred",False)), Step("left","Count",when=("pred",True))]
        events = {}
        calls = []
        def action(node, args):
            calls.append(node.name)
            return 0 if node.name == "right" else 7
        values = execute_plan(steps, {"pred":("Boolean",condition)}, action,
                              lambda n,s,v: events.update({n.name:s}))
        return values["result"], events, calls

    def test_only_selected_branch_executes_even_when_zero(self):
        for condition, chosen, skipped, count in ((True,"left","right",7),(False,"right","left",0)):
            value, events, calls = self.run_choice(condition)
            self.assertEqual((value, calls), (count, [chosen]))
            self.assertEqual(events, {chosen:"executed", skipped:"skipped","result":"executed"})

    def test_unknown_never_becomes_else(self):
        value, events, calls = self.run_choice(UNKNOWN)
        self.assertIs(value, UNKNOWN)
        self.assertFalse(calls)
        self.assertEqual(set(events.values()), {"blocked"})
        with self.assertRaisesRegex(ValueError, "predicate"):
            self.run_choice(1)

    def test_invalid_plan_rejected_before_any_operation(self):
        source = [Step("value","Price")]
        bad = ([Step("read","Count",(("value","Count"),))],
               [Step("read","Count",(("z","Count"),))], [Step("value","Price")],
               [Step("loop","Count",(("loop","Count"),))])
        for rest in bad:
            with self.subTest(rest=rest), self.assertRaises(ValueError):
                execute_plan(source+rest,{},lambda *_: self.fail("Invalid plan started executing"))

    def test_shared_read_runs_once_and_independent_branch_completes(self):
        calls = []
        def execute(node,args):
            calls.append(node.name)
            if node.name=="result": return sum(args)
            return 4
        steps = [Step("result","Count",(("a","Count"),("a","Count"))),
                 Step("blocked","Count",(("missing","Count"),)), Step("a","Count")]
        out=execute_plan(steps, {"missing":("Count",UNKNOWN)}, execute)
        self.assertEqual(calls,["a","result"])
        self.assertEqual(out["result"],8)
        self.assertIs(out["blocked"],UNKNOWN)
