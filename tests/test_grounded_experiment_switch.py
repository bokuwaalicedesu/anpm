"""The native experiment mode determines the real command and preserves its measurement labels."""
import os
from pathlib import Path
import sys
import tkinter as tk
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_research_desktop import experiment_command, GROUNDED_MODES, ResearchView


@unittest.skipUnless(os.getenv("DISPLAY"), "WSLg required")
class ExperimentModeTests(unittest.TestCase):
    def test_native_switch_dispatches_each_selected_route(self):
        root=tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        view=ResearchView(root)
        view.show("Experiments")
        self.assertIn("grounded-pathways",view.iteration_ids)
        view.iteration.current(view.iteration_ids.index("grounded-pathways"))
        view.choose_iteration()
        for label,(mode,manifest_key) in GROUNDED_MODES.items():
            with (self.subTest(label=label), patch("moc_research_desktop.threading.Thread") as worker,
                  patch.object(view.page, "after")):
                view.pending=None
                view.run_mode.set(label)
                view.start_pairs()
                out,actual_mode,actual_key=worker.call_args.kwargs["args"]
                self.assertEqual((actual_mode,actual_key),(mode,manifest_key))
                cmd=experiment_command(actual_mode,out)
                self.assertEqual(cmd[cmd.index("--mode")+1],mode)
                self.assertEqual(cmd[cmd.index("--output")+1],str(out))
                runner = "bench-grounded-background.py" if mode == "background" else "bench-grounded-pairs.py"
                self.assertIn(runner, [Path(arg).name for arg in cmd])
                self.assertIn("ANPM_VISION_AUTO_FIT=1",cmd)
                self.assertIn(mode,out.name)
                worker.return_value.start.assert_called_once()
