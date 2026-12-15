import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_money_composition import compile_job, serve, parse
from moc_ram import RamAdmissions
import moc_client

# All teacher envelopes here are unit fixtures. Published observations use the live model.
EXAMPLES = [
    ("flat_fee", "64", "7", "Add a fixed handling fee of USD 7", "USD 71\n64 + 7 = 71"),
    ("discount", "80", "15", "Apply a 15% discount", "USD 68\n80 - 80 * 0.15 = 68"),
]


def train(store, row):
    op, x, p, action, answer = row
    example = {"id":"fixture", "operation":op,"base":x,"parameter":p,
               "prompt":f"A purchase starts at USD {x}. {action}. What is the new total?"}
    return compile_job(example, {"id":"fixture", "finish_reason":"stop", "prompt_rows":3,"answer":answer},store)


class Composition(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = RamAdmissions(self.directory.name)

    @staticmethod
    def query(actions):
        return "A purchase starts at USD 120. " + actions + ". What is the final total?"

    def test_no_partial_execution_and_true_intergraph_value_edge(self):
        q = self.query("Add a fixed handling fee of USD 8, then apply a 25% discount")
        self.assertFalse(serve(self.store,q)["accepted"])
        train(self.store,EXAMPLES[0])
        with patch("moc_money_composition.evaluate",side_effect=AssertionError("ran an incomplete plan")):
            missing = serve(self.store,q)
        self.assertFalse(missing["accepted"])
        self.assertFalse(missing["nodes"])
        train(self.store,EXAMPLES[1])
        fresh = RamAdmissions(self.directory.name)
        run = serve(fresh,q)
        self.assertEqual(run["total"],"96.00")
        source, sink = run["pathways"]
        bridge, = [e for e in run["edges"] if e["kind"] == "pathway"]
        self.assertEqual(bridge["source"],source["output_node"])
        consumer = next(n for n in run["nodes"] if n["id"] == bridge["target"])
        self.assertEqual(consumer["contract_id"],sink["contract_id"])
        self.assertEqual(consumer["input_values"],["128"])
        self.assertEqual(len(run["plan_candidates"]),2)

    def test_order_reversal_and_equal_output_do_not_impute_semantics(self):
        for row in EXAMPLES:
            train(self.store,row)
        rev = serve(self.store,self.query("Apply a 25% discount, then add a fixed handling fee of USD 8"))
        self.assertEqual(rev["total"],"98.00")
        self.assertEqual([r["operation"] for r in rev["pathways"]],["discount","flat_fee"])
        zero = serve(self.store,self.query("Add a fixed handling fee of USD 0 and apply a 25% discount"))
        self.assertFalse(zero["accepted"])
        self.assertFalse(any(p["selected"] for p in zero["plan_candidates"]))
        self.assertFalse(zero["nodes"])

    def test_candidate_that_only_matches_training_literal_is_rejected(self):
        row = (*EXAMPLES[0][:-1], "USD 71\n71 = 71")
        self.assertEqual(train(self.store,row)["status"],"rejected")
        self.assertFalse(self.store.records())
        for op, x, p, act, ans in EXAMPLES:
            evidence = train(self.store,(op,x,p,act,ans))
            self.assertEqual(evidence["status"],"admitted")
            stats = evidence["qualification"]
            self.assertGreater(stats["type_compatible"],stats["fit_teacher_number"])
            self.assertTrue(all(c["actual"]==c["expected"] for c in stats["checks"]))
        self.assertEqual(train(self.store,EXAMPLES[0])["status"],"known")
        self.assertEqual(len(self.store.records()),2)

    def test_binding_keeps_currency_and_entire_request(self):
        ex = "The starting price is USD 48. Add a handling fee of USD 4 followed by take 10% off. Give the final total."
        self.assertEqual(parse(ex)["actions"],[("flat_fee","4"),("discount","10")])
        self.assertIsNone(parse("What city is this?"))
        for act in ("Apply a 101% discount","Add a fixed fee of EUR 4",
                    "Add a fixed fee of USD 3, then give me a shipping date",
                    "Add a fixed fee of USD 2 and calculate tax"):
            self.assertFalse(serve(self.store,self.query(act))["accepted"])

    def test_desktop_runs_both_stored_graphs_and_emits_stable_node_ids(self):
        for row in EXAMPLES:
            train(self.store, row)
        q = self.query("Add a fixed handling fee of USD 8, then apply a 25% discount")
        events = []
        with patch.object(moc_client, "native_control", side_effect=AssertionError("unnecessary inference")):
            run = moc_client.ask_moc(q, admissions_path=self.store, grounded=True, save=False, on_event=events.append)
        self.assertEqual((run["answer"], run["route_kind"], run["prompt_rows"], run["decode_rows"]),
                         ("USD 96.00", "anpm_only", 0, 0))
        trace = run["composition_trace"]
        stages = [ev["stage"] for ev in events if ev["kind"] == "stage"]
        node_ids = [ev["details"]["node_id"] for ev in stages if "node_id" in ev["details"]]
        self.assertEqual(node_ids, [node["id"] for node in trace["nodes"]])
        self.assertEqual([s["details"]["contract"]["operation"] for s in stages if s["name"] == "admission"],
                         ["flat_fee", "discount"])

    def test_desktop_fallback_keeps_complete_question_and_graph_abstention(self):
        ordinary = {"id":"fixture", "answer":"Please specify the order.", "finish_reason":"eos",
                    "prompt_rows":41, "decode_rows":5, "engine_timings":{}}
        for actions, reason in [("Add a fixed fee of USD 8, then apply a 25% discount", "No admitted"),
                                ("Add a fixed fee of USD 8 and apply a 25% discount", "explicit order")]:
            q = self.query(actions)
            with self.subTest(q=q), patch.object(moc_client, "native_control", return_value=ordinary) as native:
                run = moc_client.ask_moc(q, admissions_path=self.store, grounded=True, save=False)
                self.assertEqual(native.call_args.args[0], q)
                self.assertEqual((run["route_kind"], run["route"], run["decode_rows"]), ("fallback", "inkling", 5))
                self.assertIn(reason, run["reason"])
                self.assertEqual(run["composition_trace"]["nodes"], [])
