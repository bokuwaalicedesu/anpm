"""Check that a partial report and its displayed source spans match the current signed graph."""

from pathlib import Path
from types import SimpleNamespace
import sys, unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_event_scope import key, select_key, pack, evaluate, SELECTOR
from moc_event_scope_view import explain, describe_facts
from moc_event_graph_view import mark_execution
from moc_context_links import reference
from moc_memory import Record, Projection


class EventScopeDisplay(unittest.TestCase):
    def setUp(self):
        self.model = dict(
            topic="event result",
            q={"who won": [1, "final"]},
            pred={"finished first": 1, "came second": 2},
            scopes={"in qualifying": "qualifying", "in the final": "final"},
        )
        self.reader = Record(key(), pack(self.model), {})
        self.selector = Record(select_key(), list(SELECTOR), {})
        link = reference(
            self.reader.contract,
            "evaluate",
            self.selector.contract,
            "ranks,stages,request",
            "scoped_result",
        )
        projection = Projection([self.reader, self.selector], [link])
        self.lesson = SimpleNamespace(
            view=SimpleNamespace(full_projection=projection), lit=set(), transfers={}
        )
        self.prompt = (
            "Who won? In qualifying, Iris finished first and Will came second."
        )
        self.fields = evaluate(self.prompt, self.model)

    def test_stage_is_displayed_for_both_source_names(self):
        self.assertEqual(self.fields["outcome"], "scope_only")
        report = dict(explain(self.fields, self.prompt))
        self.assertEqual(report["Requested stage"], "Final")
        self.assertEqual(report["Stage supported by the evidence"], "Qualifying")
        self.assertIn("Second place · Qualifying", report["Will"])
        self.assertIn("Qualifying · Iris, Will", report["How the placings connect"])
        self.assertIn("Will came second", report["Will"])
        self.assertFalse(describe_facts(self.fields, "another source"))
        self.assertNotIn("Confirmed winner", report)

    def test_display_only_highlights_observed_current_records(self):
        self.assertEqual((self.reader.step_count, self.selector.step_count), (4, 3))
        broken = dict(self.fields, value="Iris")
        mark_execution(self.lesson, self.prompt, broken)
        self.assertFalse(self.lesson.lit)
        mark_execution(self.lesson, self.prompt, self.fields)
        self.assertTrue({self.reader.key, self.selector.key} <= self.lesson.lit)
        self.assertEqual(len(self.lesson.transfers), 1)
        details = next(iter(self.lesson.transfers.values()))
        self.assertEqual("2 placings · Qualifying", details["value"])
        self.assertIn("Requested first place · Final", details["adapter"])
        self.assertIn("Will came second", details["adapter"])
        self.assertEqual(
            Record(select_key(), list(reversed(SELECTOR)), {}).step_count, 0
        )

    def test_only_the_matching_language_extension_and_its_words_light_up(self):
        from moc_event_updates import _pack_delta, _identity, merge_model, ROLE, INPUT, OUTPUT

        used, idle = [], []
        delta = {"q": {"which athlete prevailed": [1, "final"], "who took victory": [1, "final"]}}
        for contents, target in ((delta, used), ({"scopes": {"at the trials": "qualifying"}}, idle)):
            program = _pack_delta(contents)
            ext = Record(_identity(tuple(self.reader.program), program), list(program), {})
            edge = reference(self.reader.contract, ROLE, ext.contract, INPUT, OUTPUT)
            target.extend((ext, edge))
        incoming = list(self.lesson.view.full_projection.context_links) + [used[1], idle[1]]
        self.lesson.view.full_projection = Projection([self.reader, self.selector, used[0], idle[0]], incoming)
        prompt = self.prompt.replace("Who won", "Which athlete prevailed")
        evidence = evaluate(prompt, merge_model(self.model, delta))
        evidence.update(active_language_extensions=[used[0].key, idle[0].key],
                        used_language_extensions=[used[0].key],
                        used_language_forms={used[0].key: {"q": ["which athlete prevailed"]}})
        mark_execution(self.lesson, prompt, evidence)
        self.assertIn(used[0].key, self.lesson.lit)
        self.assertNotIn(idle[0].key, self.lesson.lit)
        graph = used[0].decoded
        for i, (bank, phrase) in enumerate(graph["forms"]):
            self.assertEqual(f"{used[0].key}/{i}" in self.lesson.lit, phrase == "which athlete prevailed")
        self.assertEqual(len(self.lesson.transfers), 2)
        self.assertIn("which athlete prevailed", [t["adapter"] for t in self.lesson.transfers.values()])
