"""The router must verify a complete request before a taught phrase can authorize execution."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import moc_percentage as percent
import moc_temperature as temperature
import moc_teacher_graph as graphs
import moc_router_text as router
from moc_ram import RamAdmissions

REFERENCE = datetime(2026, 12, 12, 2, 30, tzinfo=timezone.utc)


class RouterFeedbackTextTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = RamAdmissions(Path(directory.name))
        # This suite qualifies the local decision and never starts an inference service.
        guard = patch("moc_client.native_control", side_effect=AssertionError("Unexpected native inference"))
        guard.start()
        self.addCleanup(guard.stop)

    def checked_lesson(self, core, answer, domain):
        return router.teach(dict(prompt="Quick question: " + core, teacher_answer=answer, teacher_finish="eos",
            store=str(self.store.path), reference=REFERENCE.isoformat(), default_zone="UTC"),
            lambda q, labels: "INTRO" if "INTRO" in labels else domain)

    def test_calendar_claim_must_match_reference_and_actual_weekday(self):
        expected = "Sunday, 2026-12-13"
        core = "What day is tomorrow?"
        for answer in (expected, "Tomorrow is Sunday, December 13, 2026.", "It will be Sunday, 2026-12-13."):
            self.assertTrue(router.agreed(answer, expected, core, "calendar"), answer)
        for answer in ("Today is Sunday, 2026-12-13.", "Yesterday was Sunday, 2026-12-13.",
                       "It was Sunday, 2026-12-13.", "Monday, December 13, 2026.",
                       "Sunday, 2026-12-13, and Monday, 2026-12-14.", None):
            self.assertFalse(router.agreed(answer, expected, core, "calendar"), answer)
        self.assertFalse(router.agreed("Monday, 2026-12-13", "Monday, 2026-12-13", core, "calendar"))

    def test_empty_and_malformed_release_cannot_authorize(self):
        for model in (None, {}, {"rules": None}, {"rules": [None, {"label": []}]}):
            with self.subTest(model=model), patch("moc_router_cycle.active_model",return_value=model):
                self.assertIsNone(router.serve("Quick question: what is 30 C in F?", self.store, REFERENCE, "UTC"))
        for bank in (None, [None], [dict(schema=router.VERSION, use="nomination", label="x", features=[[]])]):
            self.assertIsNone(router.nomination("this is a question",bank))
        self.assertIsNone(router.frame(None))
        self.assertIsNone(router.frame("Do not convert this: what is 30 C in F?"))

    def test_challenges_never_repeat_training_operands_or_cross_a_role(self):
        core = "Convert 50 F to C."
        temperatures = list(router.changed_measurements(core, "temperature_conversion"))
        self.assertEqual(temperatures, ["Convert 95 F to C.", "Convert 5 F to C."])
        core = "Compute 10% of 200 people."
        changed = [percent.bind(q) for q in router.changed_measurements(core, "percentage_change")]
        self.assertEqual([(b["base"],b["rate"]) for b in changed],[("400","25"),("800","25"),("800","20")])
        self.assertTrue(all(b["unit"]=="people" for b in changed))

    def test_temperature_transfer_rechecks_values_and_obeys_contract_scope(self):
        core = "Convert 20 °C to °F."
        bound = temperature.bind(core)
        self.store.admit(temperature.contract(bound), temperature.compose(bound), {"source": "test fixture"})
        opposite = temperature.bind("Convert 68 F to C.")
        self.store.admit(temperature.contract(opposite), temperature.compose(opposite), {"source": "test fixture"})
        with patch.object(router,"preview",wraps=router.preview) as preview:
            proposal=self.checked_lesson(core,"68 °F","temperature_conversion")
            self.assertEqual(proposal["decision"],"verified",proposal)
            self.assertEqual([x.args[0] for x in preview.call_args_list],
                             [core,"Convert 50 °C to °F.","Convert 95 °C to °F."])
        model=dict(generation=2,rules=proposal["rules"])
        with patch("moc_router_cycle.active_model",return_value=model):
            result=router.serve("Quick question: convert 10 C to F?",self.store,REFERENCE,"UTC")
            self.assertEqual(result[0]["answer"],"10 °C = 50 °F.")
            self.assertIsNone(router.serve("Quick question: convert 68 F to C?",self.store,REFERENCE,"UTC"))
            self.assertIsNone(router.serve("Quick question: convert 10 C to F and then double it.",self.store,REFERENCE,"UTC"))
        self.assertEqual(self.checked_lesson(core,"68 °C","temperature_conversion")["decision"],"withheld")
        with patch("moc_router_cycle.active_model",return_value=dict(rules=[router.make_rule(
                "intro", ["quick question","temperature_conversion"], "temperature_conversion", prefix="quick question")])):
            self.assertIsNone(router.serve("Quick question: convert 20 C to F?",self.store,REFERENCE,"UTC"))

    def test_percentage_role_swap_and_stale_graph_outputs_fail_independent_challenge(self):
        core="What is 15% of 60 litres?"
        bound=percent.bind(core)
        ctx={**percent.contract(bound),"policy":graphs.POLICY,"graph_schema":graphs.SCHEMA}
        answer="9 litres\n60 * (15/100) = 9"
        graph,evidence=graphs.compile_teacher(dict(route="inkling",id="unit-test",finish_reason="eos",
                                                    prompt_rows=1,answer=answer),bound)
        self.store.admit(ctx,[n["op"] for n in graph["nodes"]],evidence,graph=graph)
        with patch.object(router,"preview",wraps=router.preview) as preview:
            proposal=self.checked_lesson(core,answer,"percentage_change")
            self.assertEqual(proposal["decision"],"verified",proposal)
            queries=[c.args[0] for c in preview.call_args_list]
            self.assertEqual(queries,[core,"What is 10% of 200 litres?","What is 10% of 400 litres?","What is 25% of 400 litres?"])
        with patch("moc_router_cycle.active_model",return_value=dict(generation=1,rules=proposal["rules"])):
            result=router.serve("Quick question: what is 3% of 90 litres?",self.store,REFERENCE,"UTC")
            self.assertTrue(result[0]["answer"].startswith("2.7 litres."))
        real_preview=router.preview
        def stale(text,*args):
            result=real_preview(text,*args)
            if text!=core and result:
                return {**result[0],"answer":answer},result[1]
            return result
        with patch.object(router,"preview",side_effect=stale):
            self.assertEqual(self.checked_lesson(core,answer,"percentage_change")["decision"],"withheld")
        for bad in ("9 dollars\n60 * (15/100) = 9","9 litres\n9 + 0 = 9","8 litres\n60 * (15/100) = 8"):
            self.assertEqual(self.checked_lesson(core,bad,"percentage_change")["decision"],"withheld")
