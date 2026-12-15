"""Check the native composition inspector and its two-clock comparison."""

import datetime as dt
import gc
import json
import os
import tempfile
import sys
import time
import tkinter as tk
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_core import CalendarMoC
from moc_desktop import CITIES, FIXTURE, FIXTURE_PROMPTS, CompositionView, answer_text


def graph_run(prompt, *, on_event=None):
    instant = dt.datetime.fromisoformat(FIXTURE)
    result = CalendarMoC().run(prompt, instant)
    gate = {"name": "admission", "label": "Check admitted pathway", "status": "ok",
            "details": {"decision": "hit"}, "elapsed_us": 1}
    plan_index = next(i for i, stage in enumerate(result["stages"]) if stage["name"] == "plan")
    stages = result["stages"][:plan_index] + [gate] + result["stages"][plan_index:]
    stages.append({"name": "native", "status": "skipped", "details": {}, "elapsed_us": 0})
    if on_event:
        for stage in stages:
            on_event({"kind": "stage", "stage": stage})
    return {**result, "id": prompt, "route": "moc", "prompt": prompt, "instant": FIXTURE,
            "clock_source": "fixture", "admission": gate["details"], "prompt_rows": 0,
            "decode_rows": 0, "stages": stages}


@unittest.skipUnless(os.environ.get("DISPLAY"), "WSLg/X display required")
class CompositionDesktopTests(unittest.TestCase):
    def test_throughput_strip_stays_mapped_from_blank_trace_to_result_and_reset(self):
        receipt = dict(id="saved", prompt="Show the total.", answer="15", elapsed_ms=25,
                       stages=[], route="moc", foreground_teacher_calls=[])
        self.root.deiconify()
        view = CompositionView(self.root, history=lambda: [receipt])
        meter = view.throughput
        meter.count = lambda answer, ms: {"tokens": 1, "rate": 1000/ms}
        widgets = (meter.title, meter.answer, meter.decode, meter.prefill)

        def visible():
            self.root.update()
            for widget in widgets:
                self.assertTrue(widget.winfo_viewable())
                self.assertLessEqual(widget.winfo_rootx() + widget.winfo_reqwidth(),
                                     meter.frame.winfo_rootx() + meter.frame.winfo_width())
            self.assertLess(meter.frame.winfo_rooty(), view.flow.winfo_rooty())

        for size in ("1280x825", "910x700"):
            self.root.geometry(size)
            visible()
            self.assertFalse(view.summary.winfo_viewable())
            self.assertTrue(all("— tok/s" in w["text"] for w in widgets[1:]))
        view.traces.current(0)
        view.pick_run()
        deadline = time.monotonic() + 3
        while "40.0 tok/s" not in meter.answer["text"]:
            self.root.update()
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.005)
        visible()
        self.assertIn("no model call", meter.decode["text"])
        view.new_request()
        visible()
        self.assertFalse(view.summary.winfo_viewable())
        self.assertIn("— tok/s", meter.answer["text"])
        self.assertNotIn("40.0", meter.answer["text"])

    def test_mixed_result_and_clarification_explain_the_answering_route(self):
        view = CompositionView(self.root, history=lambda: [])
        clauses = [dict(question_number=1, prompt="Remaining?", answer="180 litres", answered_by="anpm",
                        prompt_rows=0, decode_rows=0, decision="hit"),
                   dict(question_number=2, prompt="Increase?", answer="220 litres", answered_by="inkling",
                        prompt_rows=163, decode_rows=330, decision="admitted")]
        stages = [dict(name="subtask", label="Clause " + str(c["question_number"]), status="ok", details=c)
                  for c in clauses]
        result = dict(id="pair", route="hybrid", route_kind="hybrid_subtasks",
                      execution_route="ANPM + Inkling · independent clauses", subtasks=clauses,
                      stages=stages, admission=dict(decision="subtasks"), prompt_rows=163, decode_rows=330)
        view.display(result)
        self.root.update()
        self.assertEqual(view.graph_title["text"], "Answering engine by clause")
        self.assertIn("ANPM + Inkling", view.route["text"])
        view.go_stage(1)
        self.assertIn("Increase?", view.detail.get("1.0", "end"))
        self.assertIn("163 prompt + 330 decode", view.detail.get("1.0", "end"))
        view.display(dict(id="ask-image", route="moc", execution_route="ANPM clarification", stages=[],
                          admission=dict(decision="hit"), negative_lesson=dict(reason="oven_missing_image",decision="hit")))
        self.assertEqual(view.graph_title["text"], "Clarification pathway")

    def setUp(self):
        gc.collect()  # Destroy stale Tcl variables on the Tk thread before a request worker starts.
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def completed(self, view):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self.root.update()
            if not view.busy:
                return
            time.sleep(0.01)
        self.fail("composition request timed out")

    def test_guide_examples_and_multiline_prompt(self):
        calls = []
        def client(prompt, **kw):
            calls.append((prompt, kw["instant"]))
            return {"id": "science", "prompt": prompt, "route": "inkling",
                    "admission": {"decision": "unrecognized"}, "answer": "line 1\n" * 10,
                    "prompt_rows": 4, "decode_rows": 6, "stages": []}
        view = CompositionView(self.root, client=client, history=lambda: [])
        self.assertEqual(view.fixture_tools.winfo_manager(), "")
        self.assertNotIn("today", view.entry.get("1.0", "end"))
        self.assertEqual(view.tree.item("guide_native", "text").strip(), "Inkling 2 Mini")
        view.jump_name("validation")
        self.assertIn("independent check", view.detail.get("1.0", "end"))
        view.example_menu.invoke(0)
        self.assertEqual(view.entry.get("1.0", "end-1c"), "Why is the sky blue?")
        view.open_fixture()
        self.assertEqual(view.fixture_tools.winfo_manager(), "grid")
        view.new_request("Explain sky color.\nUse two sentences.")
        view.run_shortcut()
        self.completed(view)
        self.assertEqual(calls, [("Explain sky color.\nUse two sentences.", None)])
        self.assertNotIn("clock", view.metric["text"])
        self.assertIn("4 prompt / 6 decode", view.metric["text"])
        expanded = view.show_full_response()
        self.assertIsInstance(expanded, tk.Toplevel)
        expanded.destroy()
        view.new_request()
        self.assertEqual(view.entry.get("1.0", "end-1c"), "")

    def test_observed_facets_stay_visible_when_no_serving_procedure_exists(self):
        stage = {"name": "task_facets", "label": "Describe requested work", "status": "ok", "details": {
            "facets": ["explain"], "scores": {"explain": .82, "calendar": .03}, "threshold": .6,
            "evidence": {"explain": ["explain"]}, "scope": "Observed tasks only."}}
        run = {"id": "science", "prompt": "Why is the sky blue?", "route": "inkling", "answer": "Scattering.",
               "admission": {"decision": "unrecognized"}, "stages": [stage]}
        view = CompositionView(self.root, history=lambda: [])
        view.display(run)
        self.assertIn("Predicted task facets", view.detail.get("1.0", "end"))
        self.assertIn("explain    0.820", view.detail.get("1.0", "end"))
        self.assertIn("No eligible procedure", view.route["text"])

    def test_pair_uses_one_instant_and_inspects_each_actual_value(self):
        calls = []

        def ask(prompt, **kwargs):
            calls.append((prompt, kwargs["instant"]))
            return graph_run(prompt, on_event=kwargs["on_event"])

        view = CompositionView(self.root, client=ask, history=lambda: [])
        view.submit(True)
        self.completed(view)
        self.assertEqual(calls, [(p, FIXTURE) for p in FIXTURE_PROMPTS])
        self.assertEqual(view.last_pair[CITIES[0]]["answer"], "Saturday, 2027-01-02")
        self.assertEqual(view.last_pair[CITIES[1]]["answer"], "Friday, 2027-01-01")
        self.assertIn("1 junction unseen", view.junction.cget("text"))
        view.pick_city("Tokyo")
        view.jump_name("shift_days")
        self.assertIn("2027-01-01", view.detail.get("1.0", "end"))
        self.assertIn("2027-01-02", view.detail.get("1.0", "end"))
        view.jump_name("plan")
        self.assertIn("New junction", view.detail.get("1.0", "end"))
        view.jump_name("route")
        self.assertIn("margin", view.detail.get("1.0", "end"))
        view.raw.set(True)
        view.show_stage()
        self.assertIn('"details"', view.detail.get("1.0", "end"))

    def test_supplied_temperature_steps_have_visible_provenance(self):
        program = ["scale_to_fahrenheit", "add_fahrenheit_offset", "render_conversion_work"]
        plan = {"name": "plan", "details": {"origin": "supplied_skill", "program": program}}
        run = {"id": "warm", "skill": "temperature_conversion", "route": "moc", "program": program, "stages": [plan],
               "admission": {"decision": "hit"}, "answer": "9.5 °F", "prompt_rows": 0, "decode_rows": 0}
        view = CompositionView(self.root, history=lambda: [])
        view.display(run)
        view.jump_name("plan")
        self.assertIn("Scale by 9/5", view.detail.get("1.0", "end"))
        self.assertIn("come from the temperature skill", view.detail.get("1.0", "end"))
        self.assertEqual(view.junction["text"], "Validated temperature skill")

    def test_model_metadata_stays_distinct_from_runtime_observations(self):
        model = {
            "source": "Test GGUF",
            "visits": [
                {
                    "visit": 0,
                    "block": 0,
                    "pass_name": "early",
                    "attention": "sliding",
                    "weight_tensors": 6,
                    "example_shapes": {"block.0.w": [4, 3]},
                },
                {"visit": 1, "block": 1, "pass_name": "middle", "attention": "full"},
            ],
        }
        run = graph_run(FIXTURE_PROMPTS[0])
        view = CompositionView(self.root, client=None, history=lambda: [run], layer_loader=lambda: model)
        view.inspect_saved(run)
        view.set_inspect_mode("visits")
        self.assertEqual(len(view.tree.get_children()), 2)
        self.assertIn("Bypassed", view.detail.get("1.0", "end"))
        self.assertIn("block.0.w", view.detail.get("1.0", "end"))
        fallback = dict(run, route="inkling", prompt_rows=38, decode_rows=10, program=[])
        view.display(fallback)
        self.assertIn("38 prompt and 10 decode", view.detail.get("1.0", "end"))
        view.set_inspect_mode("stages")
        self.assertEqual(view.stages[-1]["name"], "native")
        self.assertIn(
            "token limit", answer_text({"native": {"finish_reason": "limit"}, "route": "inkling"}, False)
        )

    def test_teacher_route_keeps_candidate_separate_from_observed_answer(self):
        run = graph_run(FIXTURE_PROMPTS[0])
        candidate = run["program"]
        check = next(s for s in run["stages"] if s["name"] == "admission")
        check.update(status="miss", details={"decision": "miss"})
        plan = next(s for s in run["stages"] if s["name"] == "plan")
        plan["details"]["candidate_only"] = True
        final_check = {"name": "admission", "label": "Validate candidate", "status": "ok",
                       "details": {"decision": "admitted", "teacher_request_id": "teacher-123"}}
        run.update(route="inkling", program=[], candidate_program=candidate, prompt_rows=130,
                   decode_rows=100, admission=final_check["details"], answer="Teacher result")
        run["stages"] = [check, plan, {"name": "native", "status": "executed", "details": {}}, final_check]
        view = CompositionView(self.root, history=lambda: [run])
        view.inspect_saved(run)
        self.assertIn("Inkling 2 Mini", view.route["text"])
        self.assertIn("admitted", view.route["text"])
        self.assertEqual(view.answer.get("1.0", "end-1c"), "Teacher result")
        self.assertIn("teacher-123", view.detail.get("1.0", "end"))
        with patch.object(view.graph, "winfo_width", return_value=1100):
            view.draw()
            items = [view.graph.itemcget(i, "text") for i in view.graph.find_all() if view.graph.type(i) == "text"]
            self.assertIn("Inkling 2 Mini", items)
            self.assertIn("First encounter", items)
            self.assertIn("Pathway admitted", items)
            self.assertTrue(any(t.startswith("Candidate composition") for t in items))
            self.assertFalse(view.graph.find_withtag("fragment0"))
            view.jump_name("admission")
            self.assertEqual(view.stages[view.selected]["details"]["decision"], "miss")
            view.jump_name("validation")
            self.assertEqual(view.stages[view.selected]["details"]["decision"], "admitted")
            view.jump_name("plan")
            self.assertIn("Candidate program", view.detail.get("1.0", "end"))

    def test_pending_teacher_selection_and_archived_pairs(self):
        archive = [graph_run(prompt) for prompt in FIXTURE_PROMPTS]
        for r in archive:
            del r["admission"]
        view = CompositionView(self.root, history=lambda: archive)
        self.assertIsNone(view.active)
        self.assertEqual(view.last_pair, {})
        self.assertIn("Archived", view.traces["values"][0])
        view.traces.current(0)
        view.pick_run()
        self.assertIn("Archived", view.route["text"])
        view.events.put(("begin", (FIXTURE_PROMPTS[0], FIXTURE)))
        view.events.put(("event", {"kind": "stage", "stage": {
            "name": "admission", "status": "miss", "details": {"decision": "miss"},
        }}))
        view.poll()
        self.assertIn("Waiting for Inkling", view.route["text"])
        self.assertEqual(view.answer.get("1.0", "end-1c"), "Processing…")
        self.assertEqual(view.graph_title["text"], "Answer route")

    def test_reference_measurements_require_matching_phase_visit_and_physical_block(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "capture.json"
            model = {"visits": [{"visit": 1, "block": 0, "attention": "sliding", "pass_name": "test"}]}
            view = CompositionView(
                self.root, history=lambda: [], layer_loader=lambda: model, reference_path=path
            )
            view.set_inspect_mode("visits")
            view.evidence.current(1)
            view.show_visit()
            self.assertIn("Capture unavailable", view.detail.get("1.0", "end"))
            row = {
                "visit": 0,
                "physical_layer": 0,
                "activation": {
                    "observed": True,
                    "name": "out",
                    "shape": [2, 1],
                    "dtype": "f32",
                    "rms": 2,
                    "min": -2,
                    "max": 2,
                },
                "experts": {"observed": True, "ids": [2, 4]},
            }
            fixture = {
                "source_request_id": "independent-id",
                "label": "Separate run",
                "prefill": {"position": 6, "token_id": 220, "visits": [row]},
                "decode": {"position": 7, "token_id": 42, "visits": []},
            }
            path.write_text(json.dumps(fixture))
            view.show_visit()
            details = view.detail.get("1.0", "end")
            self.assertIn("RMS 2", details)
            self.assertIn("independent-id", details)
            self.assertIn("[2, 4]", details)
            view.evidence.current(2)
            view.show_visit()
            self.assertIn("Visit unavailable", view.detail.get("1.0", "end"))
            self.assertNotIn("RMS 2", view.detail.get("1.0", "end"))
            view.evidence.current(0)
            view.show_visit()
            self.assertNotIn("independent-id", view.detail.get("1.0", "end"))

    def test_live_clock_request_failure_unlocks_form(self):
        calls = []

        def offline(prompt, **kwargs):
            calls.append(kwargs["instant"])
            raise OSError("offline")

        view = CompositionView(self.root, client=offline, history=lambda: [])
        view.set_prompt("What day is today?")
        view.submit(False)
        self.completed(view)
        self.assertEqual(calls, [None])
        self.assertIn("offline", view.status.cget("text"))
        self.assertEqual(str(view.ask["state"]), "normal")


if __name__ == "__main__":
    unittest.main()
