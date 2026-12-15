"""Native, read-only explorer for the recorded ANPM and Inkling request pipeline."""
import json
from pathlib import Path
import tkinter as tk
from tkinter import font as tkfont, ttk

from moc_phrase_view import PHRASE_REPORT
from moc_evidence import WARM_CONTROL_REPORT, SUBTASK_REPORT
from desktop_style import BG, PANEL, INK, MUTED, EDGE, DARK, FONT, duration, label


STUDY = "2026-12-12-prompt-flow"
SCENE_LABELS = {
    "text-relations": "People & events",
    "conditional-router": "Conditional router", "phrase-learning": "Fallback learning", "consolidation": "Consolidation",
    "teaching": "Teaching loop", "teaching-examples": "House & RAM",
    "conversation": "Transfer turns", "images": "Image generation", "overview": "Overview", "anpm": "ANPM", "engine": "Inkling engine", "weights": "Weights",
    "layer": "Transformer block", "reply": "One reply", "schedule": "Layer visits", "learning": "Arithmetic lesson", "worked": "Worked example",
}
COLORS = {
    "io": ("#edf1f3", "#617984", "#283c47"),
    "anpm": ("#e6f4ed", "#24715b", "#123f34"),
    "engine": ("#eaf2fc", "#396b9d", "#163e69"),
    "learn": ("#fff3dd", "#a46818", "#5e3c08"),
    "storage": ("#f3eef8", "#7d5a93", "#4e365f"),
}


class PipelineView:
    def __init__(self, page, archive, *, open_warm_comparison=None, open_subtask_study=None, open_phrase_study=None):
        self.page = page
        self.folder = Path(archive) / STUDY
        self.scenes = {}
        self.routes = {}
        self.atlas_routes = {}
        self.scene_buttons = {}
        self.scene_id = None
        self.route = "all"
        self.selected = None
        self.zoom = None
        self.fit_entire = False
        self.fonts = {}
        self.examples = None
        self.revision = None
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)

        titlebar = tk.Frame(page, bg=BG)
        titlebar.grid(row=0, column=0, sticky="ew", padx=15, pady=(9, 5))
        titlebar.columnconfigure(1, weight=1)
        label(titlebar, "Request pipeline", size=18, bold=True, bg=BG).grid(row=0, column=0, sticky="w")
        label(titlebar, "Route", color=MUTED, bg=BG, bold=True).grid(row=0, column=2, padx=(4, 7))
        studies = tk.Frame(titlebar, bg=BG)
        studies.grid(row=0, column=1, sticky="e", padx=5)
        self.subtask_button = None
        if open_subtask_study:
            self.subtask_button = ttk.Button(studies, text="Subtask study", command=open_subtask_study)
            self.subtask_button.pack(side="left", padx=(0, 3))
        self.warm_button = None
        if open_warm_comparison:
            self.warm_button = ttk.Button(studies, text="Warmed comparison", command=open_warm_comparison)
            self.warm_button.pack(side="left")
        self.route_box = ttk.Combobox(titlebar, width=27, state="readonly", font=(FONT, 11))
        self.route_box.grid(row=0, column=3)
        self.route_box.bind("<<ComboboxSelected>>", self._select_route)
        for i, (text, action) in enumerate((("−", lambda: self.adjust_zoom(1/1.25)),
                                             ("+", lambda: self.adjust_zoom(1.25)), ("Fit", self.fit))):
            ttk.Button(titlebar, text=text, command=action, width=4).grid(row=0, column=4+i, padx=(5, 0))

        self.tabs = tk.Frame(page, bg=BG)
        self.tabs.grid(row=1, column=0, sticky="ew", padx=15, pady=(0, 5))
        self.tabs.bind("<Configure>", self._arrange_tabs)
        diagram = tk.Frame(page, bg=EDGE, padx=1, pady=1)
        diagram.grid(row=2, column=0, sticky="nsew", padx=14)
        diagram.rowconfigure(0, weight=1)
        diagram.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(diagram, width=1, height=1, bg=PANEL, borderwidth=0, highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        sx = ttk.Scrollbar(diagram, orient="horizontal", command=self.canvas.xview)
        sy = ttk.Scrollbar(diagram, orient="vertical", command=self.canvas.yview)
        sx.grid(row=1, column=0, sticky="ew")
        sy.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(xscrollcommand=sx.set, yscrollcommand=sy.set)
        self.canvas.bind("<Configure>", lambda _e: self.draw())
        self.canvas.tag_bind("component", "<Button-1>", self._click)
        self.canvas.tag_bind("component", "<Enter>", lambda _e: self.canvas.configure(cursor="hand2"))
        self.canvas.tag_bind("component", "<Leave>", lambda _e: self.canvas.configure(cursor=""))
        for sequence, step in (("<Button-4>", 1), ("<Button-5>", -1)):
            self.canvas.bind(sequence, lambda event, step=step: self._wheel(event, step))
        self.canvas.bind("<MouseWheel>", lambda event: self._wheel(event, 1 if event.delta > 0 else -1))
        self.canvas.bind("<ButtonPress-2>", lambda e: self.canvas.scan_mark(e.x, e.y))
        self.canvas.bind("<B2-Motion>", lambda e: self.canvas.scan_dragto(e.x, e.y, gain=1))

        footer = tk.Frame(page, bg=PANEL, highlightthickness=1, highlightbackground=EDGE)
        footer.grid(row=3, column=0, sticky="ew", padx=14, pady=7)
        footer.columnconfigure(0, weight=3, uniform="detail")
        footer.columnconfigure(2, weight=2, uniform="detail")
        self.detail_heading, self.detail_text, self.detail_bar = self._inspector(footer, 0, "Component")
        ttk.Separator(footer, orient="vertical").grid(row=0, column=1, rowspan=2, sticky="ns")
        self.example_heading, self.example_text, example_bar = self._inspector(footer, 2, "Measured request")
        self.phrase_button = (ttk.Button(example_bar, text="Open experiment", command=open_phrase_study)
                              if open_phrase_study else None)
        self.drill = ttk.Button(self.detail_bar, text="Open detail", command=self.drill_down)
        self.drill.pack(side="right")
        self.drill.pack_forget()

    @staticmethod
    def _inspector(parent, column, title):
        bar = tk.Frame(parent, bg=PANEL)
        bar.grid(row=0, column=column, sticky="ew", padx=10, pady=(6, 0))
        heading = label(bar, title, size=11, bold=True)
        heading.pack(side="left")
        body = tk.Frame(parent, bg=PANEL)
        body.grid(row=1, column=column, sticky="nsew", padx=(10, 4), pady=(2, 6))
        scroll = ttk.Scrollbar(body, orient="vertical")
        text = tk.Text(body, font=(FONT, 10), width=1, height=4, wrap="word", borderwidth=0,
                       highlightthickness=0, bg=PANEL, fg=INK, yscrollcommand=scroll.set, state="disabled")
        scroll.configure(command=text.yview)
        scroll.pack(side="right", fill="y")
        text.pack(fill="both", expand=True)
        return heading, text, bar

    @staticmethod
    def _text(widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def open(self):
        if self.subtask_button:
            available = (self.folder.parent / SUBTASK_REPORT).is_file()
            self.subtask_button.state(["!disabled"] if available else ["disabled"])
        if self.warm_button:
            available = (self.folder.parent / WARM_CONTROL_REPORT).is_file()
            self.warm_button.state(["!disabled"] if available else ["disabled"])
        path = self.folder / "atlas.json"
        samples = self.folder / "examples.json"
        try:
            revision = (path.stat().st_mtime_ns, samples.stat().st_mtime_ns if samples.exists() else None)
            if revision == self.revision:
                return
            atlas = json.loads(path.read_text())
            if atlas.get("schema") != 1:
                raise ValueError("Unsupported pipeline atlas")
            self.atlas_routes = atlas["routes"]
            self.scenes = {scene["id"]: scene for scene in atlas["scenes"]}
            if "overview" not in self.scenes or "all" not in self.atlas_routes:
                raise ValueError("Incomplete pipeline atlas")
            self.revision = revision
        except (OSError, KeyError, ValueError, TypeError) as exc:
            self.revision = None
            self.scenes = {}
            self.scene_id = None
            self.routes = {}
            self.route_box.configure(values=())
            self.route_box.set("")
            self.drill.pack_forget()
            self.detail_heading.configure(text="Component")
            self._text(self.example_text, "")
            for button in self.scene_buttons.values():
                button.destroy()
            self.scene_buttons.clear()
            self.canvas.delete("all")
            self.canvas.create_text(18, 22, anchor="nw", text="Pipeline atlas unavailable", fill=MUTED)
            self._text(self.detail_text, str(exc))
            return
        try:
            evidence = json.loads(samples.read_text())
            self.examples = evidence if isinstance(evidence, dict) else None
        except (OSError, ValueError):
            self.examples = None
        for button in self.scene_buttons.values():
            button.destroy()
        self.scene_buttons.clear()
        for scene in self.scenes.values():
            key = scene["id"]
            button = tk.Button(self.tabs, text=SCENE_LABELS.get(key, scene["title"]),
                               command=lambda k=key: self.choose_scene(k),
                               font=(FONT, 10, "bold"), bd=0, relief="flat", padx=9, pady=4, cursor="hand2")
            self.scene_buttons[key] = button
        self._arrange_tabs()
        self.choose_scene(self.scene_id if self.scene_id in self.scenes else "overview")

    def _arrange_tabs(self, _event=None):
        width = self.tabs.winfo_width()
        if width <= 1:
            return
        x = y = height = 0
        for button in self.scene_buttons.values():
            w, h = button.winfo_reqwidth(), button.winfo_reqheight()
            if x and x+w > width:
                x, y = 0, y+height+3
                height = 0
            button.place(x=x, y=y)
            height = max(height, h)
            x += w+4
        self.tabs.configure(height=max(1, y+height))

    def choose_scene(self, scene_id):
        self.scene_id = scene_id
        self.routes = self.scenes[scene_id].get("route_labels", self.atlas_routes)
        if self.route not in self.routes:
            self.route = "all"
        self.route_box.configure(values=list(self.routes.values()))
        self.route_box.set(self.routes[self.route])
        self.selected = None
        self.zoom = None
        self.fit_entire = False
        for key, button in self.scene_buttons.items():
            button.configure(bg=DARK if key == scene_id else "#e0e9e2", fg=PANEL if key == scene_id else INK,
                             activebackground="#c5decc")
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.draw()
        self._inspect()

    def _select_route(self, _event=None):
        index = self.route_box.current()
        if 0 <= index < len(self.routes):
            self.choose_route(list(self.routes)[index])

    def choose_route(self, route):
        self.route = route
        self.route_box.set(self.routes[route])
        self.selected = None
        self.draw()
        self._inspect()

    def _fit_scale(self, scene):
        return max(0.05, min((self.canvas.winfo_width()-12)/scene["width"],
                             (self.canvas.winfo_height()-12)/scene["height"]))

    def _scale(self, scene):
        if self.zoom is not None:
            return self.zoom
        fit_scale = self._fit_scale(scene)
        # Opening a dense scene should preserve readable labels on a smaller window.
        return fit_scale if self.fit_entire else max(0.84, fit_scale)

    def _layout(self, scene):
        c = self.canvas
        z = self._scale(scene)
        w, h = scene["width"]*z, scene["height"]*z
        ox, oy = max(6, (c.winfo_width()-w)/2), max(6, (c.winfo_height()-h)/2)
        return z, ox, oy

    def adjust_zoom(self, factor, anchor=None):
        if not self.scene_id:
            return
        scene = self.scenes[self.scene_id]
        c = self.canvas
        ax, ay = anchor or (c.winfo_width()/2, c.winfo_height()/2)
        z, ox, oy = self._layout(scene)
        world_x, world_y = (c.canvasx(ax)-ox)/z, (c.canvasy(ay)-oy)/z
        self.zoom = max(0.15, min(3.0, z*factor))
        self.draw()
        z, ox, oy = self._layout(scene)
        width, height = map(float, c.cget("scrollregion").split()[2:])
        c.xview_moveto((ox+world_x*z-ax)/width)
        c.yview_moveto((oy+world_y*z-ay)/height)

    def _wheel(self, event, step):
        if event.state & 0x0004:
            self.adjust_zoom(1.25**step, (event.x, event.y))
        elif event.state & 0x0001:
            self.canvas.xview_scroll(-step, "units")
        else:
            self.canvas.yview_scroll(-step, "units")
        return "break"

    def fit(self):
        self.zoom = None
        self.fit_entire = True
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.draw()

    def _font(self, size, bold=False):
        key = (max(6, round(size)), bold)
        if key not in self.fonts:
            self.fonts[key] = tkfont.Font(root=self.canvas, family=FONT, size=-key[0],
                                         weight="bold" if bold else "normal")
        return self.fonts[key]

    def draw(self):
        c = self.canvas
        if not self.scene_id or c.winfo_width() < 5 or c.winfo_height() < 5:
            return
        scene = self.scenes[self.scene_id]
        z, ox, oy = self._layout(scene)
        w, h = scene["width"]*z, scene["height"]*z
        def xy(x, y):
            return ox + x*z, oy + y*z
        def box(item):
            return *xy(item["x"], item["y"]), *xy(item["x"]+item["w"], item["y"]+item["h"])
        def active(item):
            return self.route == "all" or self.route in item["routes"]
        c.delete("all")
        c.configure(scrollregion=(0, 0, max(w+12, c.winfo_width()), max(h+12, c.winfo_height())))
        for lane in scene.get("lanes", ()):
            c.create_rectangle(*box(lane), fill=lane["color"], outline="#dae2dd")
        borders = {n["id"]: COLORS.get(n["kind"], COLORS["io"])[1] for n in scene["nodes"]}
        edges = sorted(scene["edges"], key=active)
        for e in edges:
            points = [value for point in e["points"] for value in xy(*point)]
            ink = borders[e["to"]] if active(e) else "#d6dfdb"
            c.create_line(*points, fill=ink, width=max(1, z*(1.8 if active(e) else 1)),
                          dash=(4, 3) if e.get("style") == "dashed" else None,
                          arrow=tk.LAST, arrowshape=(8*z, 10*z, 4*z))
        for lane in scene.get("lanes", ()):
            title = c.create_text(*xy(lane["x"]+12, lane["y"]+7), text=lane["label"],
                                  anchor="nw", fill=MUTED, font=self._font(13*z, True))
            backing = c.create_rectangle(*c.bbox(title), outline="", fill=lane["color"])
            c.tag_lower(backing, title)
        for e in edges:
            if e.get("label") and active(e):
                mid = len(e["points"]) // 2
                a, b = e["points"][mid-1:mid+1]
                x, y = xy(e.get("lx", (a[0]+b[0])/2), e.get("ly", (a[1]+b[1])/2))
                text = c.create_text(x, y, text=e["label"], fill="#334d44", font=self._font(12*z, True))
                bg = c.create_rectangle(*c.bbox(text), outline="", fill=PANEL)
                c.tag_lower(bg, text)
        for node in scene["nodes"]:
            tag = "node."+node["id"]
            lhs, top, rhs, bottom = box(node)
            fill, border, ink = COLORS.get(node["kind"], COLORS["io"])
            if not active(node):
                fill, border, ink = "#f4f6f5", "#d6dfda", "#829189"
            c.create_rectangle(lhs,top,rhs,bottom,fill=fill,
                               outline=DARK if self.selected==node["id"] else border,
                               width=max(1, z*(3 if self.selected==node["id"] else 1.5)),tags=("component", tag))
            size = max(6, round(15*z))
            while True:
                f = self._font(size, True)
                lines = []
                for paragraph in node["label"].splitlines():
                    words = []
                    for word in paragraph.split():
                        if words and f.measure(" ".join([*words, word])) > rhs-lhs-8:
                            lines.append(" ".join(words))
                            words = []
                        words.append(word)
                    lines.append(" ".join(words))
                if size == 6 or (len(lines)*f.metrics("linespace") <= bottom-top-3 and
                                 all(f.measure(line) <= rhs-lhs-6 for line in lines)):
                    break
                size -= 1
            c.create_text((lhs+rhs)/2,(top+bottom)/2, text="\n".join(lines), fill=ink,
                          font=f, justify="center", tags=("component", tag))

    def _click(self, _event):
        for tag in self.canvas.gettags("current"):
            if tag.startswith("node."):
                self.select(tag[5:])
                break

    def select(self, key):
        self.selected = key
        self.draw()
        self._inspect()

    def drill_down(self):
        node = self._selected()
        if node and node.get("drill") in self.scenes:
            self.choose_scene(node["drill"])

    def _selected(self):
        scene = self.scenes[self.scene_id]
        return next((n for n in scene["nodes"] if n["id"] == self.selected), None)

    def _inspect(self):
        scene = self.scenes[self.scene_id]
        node = self._selected()
        self.detail_heading.configure(text=node["label"].replace("\n", " ") if node else scene["title"])
        if node:
            detail = node["detail"]
            if self.route != "all" and self.route not in node["routes"]:
                detail = "Outside the selected route. " + detail
        else:
            uses_scene = self.route == "all" or any(self.route in n["routes"] for n in scene["nodes"])
            detail = scene["subtitle"] if uses_scene else scene.get("route_notes", {}).get(
                self.route, self.routes[self.route] + " skips every component in this view.")
            detail += "\nSelect a box for details. Scroll to pan or hold Ctrl and scroll to zoom."
        self._text(self.detail_text, detail)
        if node and node.get("drill") in self.scenes:
            self.drill.pack(side="right")
        else:
            self.drill.pack_forget()
        self._sample()

    def _sample(self):
        if self.phrase_button:
            if self.scene_id == "phrase-learning":
                self.phrase_button.pack(side="right")
                self.phrase_button.state(["!disabled"] if (self.folder.parent / PHRASE_REPORT).is_file() else ["disabled"])
            else:
                self.phrase_button.pack_forget()
        scene_readings = self.scenes[self.scene_id].get("examples_by_route", {})
        if self.route in scene_readings:
            self.example_heading.configure(text=self.scenes[self.scene_id].get("sample_heading", "Measured conditional requests"))
            self._text(self.example_text, scene_readings[self.route])
            return
        ids = {"control": "control", "hybrid": "hybrid_first", "hit": "anpm_only", "defer": "abstention"}
        readings = {}
        for route, key in ids.items():
            row = (self.examples or {}).get(key)
            if not row or route not in self.routes:
                continue
            native = row.get("native") or {}
            answer = row.get("answer") or native.get("answer")
            prompt_rows = row.get("prompt_rows", native.get("evaluated_prompt_positions"))
            decode_rows = row.get("decode_rows", native.get("evaluated_decode_positions"))
            if isinstance(answer, str) and answer.strip():
                readings[route] = (row, answer, prompt_rows, decode_rows)
        if self.route == "all":
            self.example_heading.configure(text="Recorded examples")
            message = "\n".join(f"{self.routes[key]}   ·   {p} prompt + {d} decode positions"
                                for key, (_, answer, p, d) in readings.items())
        else:
            self.example_heading.configure(text=self.routes[self.route]+" · recorded example")
            message = ""
            if self.route in readings:
                row, answer, p, d = readings[self.route]
                message = (f"{row['prompt']}\n{p} prompt + {d} decode positions   ·   {duration(row['wall_ms'])}\n"
                           f"{answer}")
        self._text(self.example_text, message or "No measured example is available in this archive.")
