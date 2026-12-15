"""Check the production desktop starts directly in its composition inspector."""
import os
import sys
import tkinter as tk
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from path_desktop import Desktop


@unittest.skipUnless(os.environ.get("DISPLAY"), "WSLg/X display required")
class DesktopTests(unittest.TestCase):
    def test_composition_is_the_desktop_entry_point(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        desktop = Desktop(root, history=lambda: [])
        self.assertIn("Composition", root.title())
        view = desktop.composition
        self.assertEqual(set(view.inspect_buttons), {"stages", "visits", "study"})
        self.assertEqual(view.active, None)
        self.assertEqual(str(view.ask["state"]), "normal")
        self.assertEqual(str(view.compare["state"]), "normal")

    def test_pipeline_opens_warmed_control_without_counting_first_bypass(self):
        import json
        import tempfile
        from moc_evidence import WARM_CONTROL_REPORT

        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / WARM_CONTROL_REPORT
            report.parent.mkdir()
            row = dict(n=3, wall_ms_min=1, wall_ms_max=4, prompt_rows=10,
                       decode_rows=8, cached_prompt_positions=0)
            summary = {key: dict(row, wall_ms_median=ms) for key, ms in (
                ("bypass_warmup", 9999), ("bypass_second", 2.5), ("learn", 3),
                ("hit", 0.45), ("changed_hit", 0.4))}
            for key in ("hit", "changed_hit"):
                summary[key].update(prompt_rows=0, decode_rows=0, cached_prompt_positions=None)
            report.write_text(json.dumps(dict(summary=summary, prompts=dict(matched="same", changed="new"))))
            app = Desktop(root, archive=Path(tmp), history=lambda: [])
            app.open_page("Pipeline")
            app.pipeline.warm_button.invoke()
            view = app.research
            self.assertEqual(app.current_page, "Benchmarks")
            self.assertEqual(view.current.folder, report.parent)
            rows = [view.metrics.item(i, "values") for i in view.metrics.get_children()]
            self.assertEqual(len(rows), 4)
            self.assertEqual(rows[0][1], "2.500 ms")
            self.assertIn("0 cached prompt positions", rows[0][2])
            self.assertIn("0 prompt + 0 decode", rows[2][2])
            self.assertIn("excluded", view.desc.cget("text"))
            cache_rows = {key: dict(summary[key], cached_prompt_positions=9, prompt_rows=1)
                          for key in ("bypass_second", "learn")}
            (report.parent / "prefix-pairs.json").write_text(json.dumps(dict(summary=cache_rows)))
            view.refresh()
            rows = [view.metrics.item(i, "values") for i in view.metrics.get_children()]
            self.assertEqual(len(rows), 6)
            self.assertIn("prefix cache on", rows[4][0])
            self.assertIn("9 cached prompt positions", rows[4][2])
            app.composition.close()

    def test_benchmark_cases_methods_and_sources_open_without_a_prompt(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        desktop = Desktop(root, history=lambda: [])
        self.assertEqual(desktop.current_page, "Inference")
        desktop.nav["Benchmarks"].invoke()
        view = desktop.research
        # This archived training study belongs to the teacher-first architecture.
        view.iteration.current(view.iteration_ids.index("teacher-first"))
        view.choose_iteration()
        titles = [study.title for study in view.scoped]
        view.chooser.current(titles.index("Context router · pilot"))
        view.choose()
        self.assertIn("0 / 6", view.metrics.item("0", "values"))
        desktop.nav["Experiments"].invoke()
        self.assertEqual(view.current.title, "Context router · pilot")
        self.assertEqual(view.section, "Overview")
        self.assertIn("score", view.overview_text.get("1.0", "end").lower())
        self.assertEqual(view.iteration_ids[view.iteration.current()], "teacher-first")
        self.assertIn("Compound task recognition", titles)
        self.assertNotIn("Inkling native throughput", titles)
        view.select_section("Cases")
        view.group.set("Fresh compounds")
        view.outcome.set("Abstained")
        view.filter_cases()
        self.assertEqual(len(view.cases.get_children()), 1)
        self.assertIn("fresh-09", view.case_text.get("1.0", "end"))
        view.select_section("Method")
        self.assertIn("Supervision", view.method_text.get("1.0", "end"))
        view.select_section("Source files")
        self.assertIn("Beyond calendar prompts", view.source_text.get("1.0", "end"))
        desktop.nav["Inference"].invoke()
        self.assertIsNone(desktop.composition.active)

    def test_paired_timings_and_saved_reruns(self):
        import json
        import tempfile
        from unittest.mock import patch

        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        with tempfile.TemporaryDirectory() as temp:
            parent = Path(temp)
            study_dir = parent / "archive" / "study"
            study_dir.mkdir(parents=True)
            sample = {"name": "Convert temperature", "id": "demo",
                      "baseline": {"elapsed_ms": 1700, "route": "Inkling", "positions": 145, "grade": "Passed"},
                      "candidate": {"elapsed_ms": 2, "route": "ANPM skill", "positions": 0, "grade": "Passed"}}
            data = dict(schema="anpm.desktop-study.v1", title="Paired test", description="Scope", metrics=[],
                        cases=[], sources=[], method=[], iteration="teacher-first", pairs=[sample],
                        rerun_key="six-pairs", overview=dict(purpose="Who answered?", method="Compare two calls."))
            (study_dir / "desktop-study.json").write_text(json.dumps(data))
            app = Desktop(root, history=lambda: [], archive=study_dir.parent)
            view = app.research
            view.run_root = parent / "runs"
            app.open_page("Experiments")
            self.assertEqual(view.section, "Overview")
            view.select_section("Paired timings")
            self.assertIn("ANPM only", view.pair_table.item("0", "values"))
            self.assertIn("Inkling only", view.pair_table.item("0", "values"))
            self.assertIn("145 / 0", view.pair_table.item("0", "values"))
            with patch("moc_research_desktop.threading.Thread") as thread:
                view.start_button.invoke()
                thread.return_value.start.assert_called_once()
                view.start_pairs()
                self.assertEqual(thread.call_count, 1)
                self.assertEqual(str(view.start_button["state"]), "disabled")
            view.messages.put(("progress", "Pass 1 of 2"))
            view.poll_pairs()
            self.assertIn("Pass 1", view.progress.cget("text"))
            saved = view.pending
            saved.mkdir(parents=True)
            (saved / "desktop-study.json").write_text(json.dumps(data))
            view.messages.put(("done", saved.name.removeprefix("six-pairs-")))
            view.poll_pairs()
            self.assertEqual(view.current.folder, saved)
            self.assertEqual(str(view.start_button["state"]), "normal")
            view.refresh()
            self.assertEqual(view.current.folder, saved)
            view.select_section("Paired timings")
            view.run_choice.set("Published study")
            view.select_run()
            self.assertEqual(view.current.folder, study_dir)
            view.messages.put(("error", "Server unavailable"))
            view.poll_pairs()
            self.assertIn("Server unavailable", view.progress.cget("text"))

    def test_worker_reads_progress_and_checks_completed_manifest(self):
        import json
        import tempfile
        from unittest.mock import patch

        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        app = Desktop(root, history=lambda: [])
        view = app.research
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            runner = folder / "synthetic.py"
            sample = dict(name="Fixture", id="test", baseline={}, candidate={})
            data = dict(schema="anpm.desktop-study.v1", title="Synthetic test fixture", description="",
                        metrics=[], cases=[], method=[], sources=[], rerun_key="six-pairs", pairs=[sample]*6)
            runner.write_text("import json, pathlib, sys\n"
                              "out = pathlib.Path(sys.argv[2]); out.mkdir()\n"
                              "print(json.dumps(dict(event='case', index=1, total=6, name='Fixture', **{'pass': 1})))\n"
                              f"(out/'desktop-study.json').write_text({json.dumps(data)!r})\n")
            with patch("moc_research_desktop.PAIR_SCRIPT", runner):
                view.run_pairs(folder / "six-pairs-fixture")
            self.assertEqual(view.messages.get_nowait(), ("progress", "Pass 1 of 2  ·  1/6  ·  Fixture"))
            self.assertEqual(view.messages.get_nowait(), ("done", "fixture"))
