import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from moc_assets_desktop import AssetComparison, default_asset, route_caption
from moc_experiment_assets import asset_files


class AssetBrowserTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.study = Path(tmp.name)
        self.assets = self.study / "assets"
        for name in ("inkling/model.txt", "cases/unclear/inkling/answer.txt",
                     "cases/unclear/anpm/answer.txt", "training/fee/answer.txt"):
            path = self.assets / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name)
        self.study.joinpath("trace-unclear.json").write_text(json.dumps({"anpm":{"route":"ANPM → Inkling fallback"}}))

    def test_case_and_arm_identity_are_preserved(self):
        outside = self.study / "input.txt"
        outside.write_text("private input")
        (self.assets / "inkling" / "outside.txt").symlink_to(outside)
        indexed = asset_files(self.study)
        self.assertEqual(set(indexed), {"model.txt", "cases/unclear/answer.txt", "training/fee/answer.txt"})
        pair = indexed["cases/unclear/answer.txt"]
        self.assertEqual(set(pair), {"anpm", "inkling"})
        self.assertNotEqual(pair["anpm"].read_text(), pair["inkling"].read_text())
        self.assertEqual(set(indexed["training/fee/answer.txt"]), {"inkling"})
        self.assertEqual(route_caption(self.study, "cases/unclear/answer.txt"), "ANPM → Inkling fallback")

    def test_museum_method_panes_use_actual_reader_and_separate_oracle(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(root.destroy)
        root.withdraw()
        folder = Path(__file__).resolve().parents[1] / "docs/experiments/2026-12-07-museum-perception"
        files = asset_files(folder)
        key = "cases/earlier-Coastal-Archive/render.png"
        self.assertEqual(set(files[key]), {"spatial-arrow-check", "gold-transcription"})
        browser = AssetComparison(root, folder, files)
        browser.choice.set(key)
        browser.show()
        def headers():
            return [pane.winfo_children()[0]["text"] for pane in browser.panes.winfo_children()]
        self.assertEqual(headers(), ["ANPM · Original OCR", "ANPM · Spatial arrow check"])
        self.assertEqual(len(browser.photos), 1)
        browser.view_name.set("Gold transcription control")
        browser.show()
        self.assertEqual(headers(), ["ANPM · Gold transcription"])
        self.assertEqual(len(browser.photos), 1)

    def test_native_image_text_and_empty_previews(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"WSLg or X11 required: {exc}")
        self.addCleanup(root.destroy)
        root.withdraw()
        png = self.assets / "anpm" / "sample.png"
        png.parent.mkdir()
        picture = tk.PhotoImage(master=root, width=30, height=20)
        picture.put("red", to=(0,0,30,20))
        picture.write(str(png), format="png")
        files = asset_files(self.study)
        self.assertEqual(default_asset(files), "sample.png")
        browser = AssetComparison(root, self.study, files)
        self.assertEqual((browser.photos[0].width(), browser.photos[0].height()), (30,20))
        def contents():
            result = []
            for pane in browser.panes.winfo_children():
                for child in pane.winfo_children():
                    if isinstance(child, tk.Text):
                        result.append(child.get("1.0", "end-1c"))
                    elif isinstance(child, tk.Label):
                        result.append(child.cget("text"))
            return result
        self.assertIn("No output file from this arm was recorded for this item.", contents())
        browser.choice.set("cases/unclear/answer.txt")
        browser.show()
        self.assertIn("ANPM → Inkling fallback", contents())
        self.assertIn("cases/unclear/inkling/answer.txt", contents())
        self.assertIn("cases/unclear/anpm/answer.txt", contents())
        browser.choice.set("training/fee/answer.txt")
        browser.show()
        self.assertIn("Only the teacher supplied this training answer.", contents())
        empty = AssetComparison(root, self.study, {})
        self.assertIn("no saved output assets", empty.winfo_children()[0].cget("text"))


if __name__ == "__main__":
    unittest.main()
