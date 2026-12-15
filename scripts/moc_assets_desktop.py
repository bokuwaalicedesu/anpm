"""Native side-by-side inspector for saved artifacts from a single study."""
import json
from math import ceil
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import ttk

from moc_experiment_assets import asset_views
from desktop_sizes import format_size
from desktop_style import ANPM, BG, FONT, INK, MONO, MUTED, NEURAL, PANEL, card, label


IMAGE_EXT = {".png", ".gif", ".pgm", ".ppm"}
TEXT_EXT = {".txt", ".md", ".js", ".html", ".css", ".svg", ".csv", ".json", ".jsonl", ".xml", ".py"}


def route_caption(study, key):
    """Use the measured candidate route when the experiment recorded it."""
    pieces = Path(key).parts
    if pieces[0] == "training":
        return "Lesson acquisition"
    trace = study / ("trace-" + pieces[1] + ".json" if len(pieces) >= 3 and pieces[0] == "cases"
                     else "composition-trace.json")
    try:
        route = json.loads(trace.read_text())["anpm"]["route"]
    except (OSError, ValueError, KeyError, TypeError):
        return "ANPM"
    return str(route)


def default_asset(files):
    images = [key for key in files if Path(key).suffix.lower() in IMAGE_EXT]
    primary = [key for key in images if len(Path(key).parts) == 1]
    return next(iter(primary or images or files), "")


class AssetComparison(tk.Frame):
    def __init__(self, parent, study, files):
        super().__init__(parent, bg=PANEL)
        self.study = Path(study).resolve()
        self.files = files
        self.photos = []
        self.views = asset_views(self.study)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        if not files:
            label(self, "This experiment has no saved output assets.", color=MUTED).grid(
                row=0, column=0, sticky="w", padx=12, pady=14)
            return
        bar = tk.Frame(self, bg=PANEL)
        bar.grid(row=0, column=0, sticky="ew", pady=(2, 8))
        self.view_name = tk.StringVar(value=next(iter(self.views)))
        if len(self.views) > 1:
            view = ttk.Combobox(bar, textvariable=self.view_name, values=list(self.views), state="readonly", width=27)
            view.pack(side="left", padx=(0,10))
            view.bind("<<ComboboxSelected>>", lambda _: self.show())
        label(bar, "Output file", bold=True).pack(side="left", padx=(2, 9))
        self.choice = tk.StringVar(value=default_asset(files))
        picker = ttk.Combobox(bar, textvariable=self.choice, values=sorted(files), state="readonly", width=44)
        picker.pack(side="left", fill="x", expand=True)
        picker.bind("<<ComboboxSelected>>", lambda _: self.show())
        self.panes = tk.Frame(self, bg=PANEL)
        self.panes.grid(row=1, column=0, sticky="nsew")
        self.panes.columnconfigure((0, 1), weight=1, uniform="arm")
        self.panes.rowconfigure(0, weight=1)
        self.show()

    def show(self):
        key = self.choice.get()
        pair = self.files[key]
        for child in self.panes.winfo_children():
            child.destroy()
        self.photos.clear()
        arms = self.views[self.view_name.get()]
        self.panes.columnconfigure(1,weight=int(len(arms) == 2),uniform="arm" if len(arms) == 2 else "")
        for index, (arm, caption) in enumerate(arms.items()):
            pane = card(self.panes)
            pane.grid(row=0, column=index, sticky="nsew", padx=(0, 3) if not index else (3, 0))
            pane.columnconfigure(0, weight=1)
            pane.rowconfigure(2, weight=1)
            heading = caption or route_caption(self.study, key)
            if key.startswith("training/") and arm == "anpm":
                heading = "ANPM"
            label(pane, heading, size=14, bold=True, color=NEURAL if not index else ANPM).grid(
                row=0, column=0, sticky="ew", padx=12, pady=(10, 1))
            path = pair.get(arm)
            if path is None:
                text = "Only the teacher supplied this training answer." if key.startswith("training/") else (
                    "No output file from this arm was recorded for this item.")
                label(pane, text, color=MUTED, wraplength=290).grid(row=1, column=0, sticky="nw", padx=12, pady=8)
                continue
            try:
                rel = path.relative_to(self.study / "assets")
                metadata = f"{rel}  ·  {format_size(path.stat().st_size, exact=True)}"
                if path.name in {"receipt.png", "receipt.svg"}:
                    metadata += "  ·  receipt rendered from saved answer"
                label(pane, metadata, size=10, color=MUTED, wraplength=390).grid(
                    row=1, column=0, sticky="ew", padx=12, pady=(0, 9))
                self.preview(pane, path)
            except (tk.TclError, OSError, ValueError) as exc:
                label(pane, "Preview unavailable. " + str(exc), color=MUTED, wraplength=320).grid(
                    row=2, column=0, sticky="nw", padx=12)

    def preview(self, pane, path):
        ext = path.suffix.lower()
        if ext in IMAGE_EXT:
            original = tk.PhotoImage(master=pane, file=str(path))
            ratio = max(1, original.width()/540, original.height()/355)
            image = original
            if ratio > 1:
                image = self.thumbnail(pane, original, path, ratio)
            self.photos.append(image)
            tk.Label(pane, image=image, bg=BG, anchor="center").grid(
                row=2, column=0, sticky="nsew", padx=8, pady=(0, 8))
        elif ext in TEXT_EXT:
            with path.open(encoding="utf-8", errors="replace") as stream:
                content = stream.read(96001)
            text = tk.Text(pane, bg=PANEL, fg=INK, wrap="word", width=16, height=7, padx=10, pady=8,
                           font=(FONT, 12) if ext in {".txt", ".md"} else (MONO, 10),
                           highlightthickness=0, borderwidth=0)
            text.insert("1.0", content[:96000])
            if len(content) > 96000:
                text.insert("end", "\n\nPreview limited to the first 96,000 characters.")
            text.configure(state="disabled")
            text.grid(row=2, column=0, sticky="nsew", padx=(3, 0), pady=(0, 8))
            scroll = ttk.Scrollbar(pane, orient="vertical", command=text.yview)
            scroll.grid(row=2, column=1, sticky="ns", pady=(0, 8))
            text.configure(yscrollcommand=scroll.set)
        else:
            label(pane, "This format has no inline preview.", color=MUTED).grid(
                row=2, column=0, sticky="nw", padx=12)

    @staticmethod
    def thumbnail(pane, original, path, ratio):
        # GDK preserves the small type on receipts and screenshots at fractional scales.
        if which("gdk-pixbuf-thumbnailer"):
            size = str(round(max(original.width(), original.height()) / ratio))
            try:
                with TemporaryDirectory() as folder:
                    dest = Path(folder) / "preview.png"
                    subprocess.run(["gdk-pixbuf-thumbnailer", "-s", size, str(path), str(dest)],
                                   timeout=4, capture_output=True, check=True)
                    return tk.PhotoImage(master=pane, file=str(dest))
            except (OSError, subprocess.SubprocessError, tk.TclError):
                pass
        return original.subsample(ceil(ratio))
