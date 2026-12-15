"""Native file control for a request's optional PNG evidence."""
from pathlib import Path
import tkinter as tk
from tkinter import filedialog

from desktop_style import PANEL, flat_button


class PngAttachment(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=PANEL)
        self.path = None
        self.pick = flat_button(self, "Attach PNG…", self.choose)
        self.pick.pack(side="left")
        self.remove = flat_button(self, "Remove", self.clear)

    def choose(self):
        selected = filedialog.askopenfilename(parent=self.winfo_toplevel(), title="Attach a PNG to this request",
                                               filetypes=[("PNG images", "*.png")])
        if selected:
            self.set_path(selected)

    def set_path(self, path):
        self.path = Path(path)
        self.pick.configure(text=self.path.name if len(self.path.name) <= 25 else self.path.name[:19] + "…png")
        self.remove.pack(side="left", padx=(3, 0))

    def clear(self):
        self.path = None
        self.pick.configure(text="Attach PNG…")
        self.remove.pack_forget()

    def set_enabled(self, enabled):
        for button in (self.pick, self.remove):
            button.configure(state="normal" if enabled else "disabled")
