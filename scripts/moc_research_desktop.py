"""Native study browser shared by the desktop's Benchmarks and Experiments pages."""

from datetime import datetime, timezone
import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path
import re
import tkinter as tk
from tkinter import ttk

from desktop_sizes import format_size, measured_sizes
from desktop_style import ANPM, BG, DARK, EDGE, FONT, INK, MUTED, NEURAL, PANEL, card, flat_button, label
from moc_assets_desktop import AssetComparison
from moc_experiment_assets import asset_files
from moc_evidence import DEFAULT_ARCHIVE, case_status, human, load_studies, manifest
from moc_execution_routes import route_groups, route_label, timing_scope
from moc_study_catalog import FACET_NAMES, ITERATIONS

PAIR_SCRIPT = Path(__file__).resolve().with_name("bench-skill-pairs.py")
RUN_ROOT = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "anpm/experiments"
ARCHIVED_RUN = "Published study"


GROUNDED_MODES = {
    "Empty ANPM, then repeat": ("paired", "grounded-pairs"),
    "Inkling only (bypass ANPM)": ("inkling-only", "grounded-inkling"),
    "Growing study store": ("persistent", "grounded-persistent"),
    "Background learning and bypass": ("background", "grounded-background"),
}


GROUNDED_CASE_NAMES = {
    "fresh-01": "Price eight bags of oats", "fresh-05": "Read an oven dial",
    "fresh-06": "Convert 175 °C", "fresh-09": "Build museum exhibit tabs",
    "fresh-11": "Create a Seoul weekday ticket", "fresh-13": "Log the radio frequency difference",
}


def experiment_family(key):
    if key == "six-pairs":
        return key
    if any(key == rerun for _, rerun in GROUNDED_MODES.values()):
        return "grounded-six"
    return None


def historical_environment(run_root):
    """Legacy study reruns have their own persistent store, log and queue."""
    base = Path(run_root).resolve() / "_historical"
    env = dict(os.environ, XDG_STATE_HOME=str(base),
               ANPM_CHECKPOINT_DIR=str(base / "anpm" / "pathways"),
               ANPM_MOC_HISTORY=str(base / "anpm" / "moc-runs.jsonl"),
               ANPM_AUTO_SLEEP="off", ANPM_ROUTER_TEACHING="off",
               ANPM_SEMANTIC_TEACHING="off", ANPM_SEMANTIC_MODE="off")
    env.pop("ANPM_MOC_ADMISSIONS", None)
    return env


def experiment_command(mode, out):
    if mode == "legacy-pairs":
        return [sys.executable, "-u", str(PAIR_SCRIPT), "--output", str(out)]
    if mode not in {item[0] for item in GROUNDED_MODES.values()}:
        raise ValueError("Unknown six-request experiment mode")
    scripts = PAIR_SCRIPT.parent
    interpreter = Path.home() / ".cache/anpm/viewer-browser-test/bin/python"
    script = "bench-grounded-background.py" if mode == "background" else "bench-grounded-pairs.py"
    return ["env", "ANPM_VISION_AUTO_FIT=1", "bash", str(scripts / "with-article-vision.sh"),
            str(interpreter), "-u", str(scripts / script),
            "--mode", mode, "--output", str(out),
            "--replay-quote", str(DEFAULT_ARCHIVE / "2026-12-07-six-supported/quote.json")]


def named_tasks(value):
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return ", ".join(FACET_NAMES.get(v, v) for v in value) or "No supported task"
    return value


def repeat_route_fields(details):
    """Explain the recorded serving decision separately from the answer-grade evidence."""
    gate = details.get("second_admission") or {}
    decision = gate.get("decision")
    if not decision:
        return []
    if decision == "hit":
        program = details.get("executed_program") or []
        steps = " → ".join(s.replace("_", " ") for s in program)
        fields = [("Why ANPM answered", "The bound request matched a previously validated procedure.")]
        if steps:
            fields.append(("Steps executed", steps))
        return fields
    if decision == "unrecognized":
        if (details.get("first_admission") or {}).get("decision") == "unrecognized":
            text = "Neither pass matched a complete procedure. The first encounter added no program for this request."
        else:
            text = "The matcher could not bind a supported procedure for the whole request."
    elif decision in ("miss", "admitted", "rejected"):
        text = "An admitted procedure was unavailable when this request was served."
        if decision == "admitted":
            text += " Validation succeeded after Inkling answered."
    else:
        text = "The execution trace records an unavailable procedure."
    fields = [("Why Inkling answered", text)]
    grade = details.get("second_grade") or {}
    if grade.get("label") == "Missing input" and grade.get("rule"):
        fields.append(("Input missing in this experiment", grade["rule"]))
    if (details.get("second_native_checks") or {}).get("finish_reason") == "limit":
        fields.append(("After fallback", "Inkling reached its output-token limit."))
    if gate.get("reason"):
        fields.append(("Recorded gate reason", gate["reason"]))
    return fields


def case_title(row):
    if row.get("title"):
        return row["title"]
    details = row.get("details")
    if isinstance(details, dict) and details.get("prompt"):
        return str(details["prompt"]).replace("\n", " ")
    return row["name"]


def timing(arm):
    ms = arm.get("elapsed_ms")
    if ms is None:
        return "Unavailable"
    if ms < 10:
        return f"{ms:.3f} ms"
    return f"{ms:,.1f} ms" if ms < 1000 else f"{ms / 1000:,.2f} s"



def display(value):
    if value is None:
        return "Unmeasured"
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return ", ".join(value) if value else "No facets"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, indent=2)
    # The X11 core fonts shipped with this WSLg/Tk build give U+2192 zero width.
    return str(value).replace(" → ", " -> ").replace("∅ (abstain)", "Abstain")


def compared_score(value):
    """Paired exact-match counts share an interpretable zero-to-total axis."""
    match = re.fullmatch(r"(\d+)\s*/\s*(\d+)\s*→\s*(\d+)\s*/\s*(\d+)", str(value).strip())
    if not match:
        return None
    before, n, after, other = map(int, match.groups())
    return (before, after, n) if n == other and 0 < n and max(before, after) <= n else None


def tree(parent, headings):
    container = tk.Frame(parent, bg=PANEL)
    container.columnconfigure(0, weight=1)
    container.rowconfigure(0, weight=1)
    names = [name for name, _ in headings]
    widget = ttk.Treeview(container, columns=names, show="headings", selectmode="browse",
                          style="Research.Treeview")
    for name, size in headings:
        widget.heading(name, text=name, anchor="w")
        widget.column(name, minwidth=min(50, size), width=size, stretch=True, anchor="w")
    widget.grid(row=0, column=0, sticky="nsew")
    scroll = ttk.Scrollbar(container, orient="vertical", command=widget.yview)
    scroll.grid(row=0, column=1, sticky="ns")
    widget.configure(yscrollcommand=scroll.set)
    widget.tag_configure("even", background="#f1f6f2")
    return container, widget


def text_panel(parent):
    frame = tk.Frame(parent, bg=PANEL)
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(0, weight=1)
    body = tk.Text(frame, wrap="word", bg=PANEL, fg=INK, width=10, height=4,
                   font=(FONT, 11), padx=14, pady=10, borderwidth=0, highlightthickness=0)
    body.tag_configure("heading", font=(FONT, 11, "bold"), foreground=ANPM, spacing1=5, spacing3=2)
    body.grid(row=0, column=0, sticky="nsew")
    scroll = ttk.Scrollbar(frame, orient="vertical", command=body.yview)
    scroll.grid(row=0, column=1, sticky="ns")
    body.configure(yscrollcommand=scroll.set, state="disabled")
    return frame, body


def write_fields(widget, rows):
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    for name, value in rows:
        widget.insert("end", str(name) + "\n", "heading")
        text = display(value)
        if re.search(r"\b(bytes?|size|ram|ssd|memory|footprint|storage|packed|arrays|native cost|heap|pss|accounting)\b",
                     str(name), re.IGNORECASE):
            text = measured_sizes(text, str(name), exact=True)
        widget.insert("end", text + "\n\n")
    widget.configure(state="disabled")
    widget.yview_moveto(0)


def row_tags(index):
    return ("even",) if index % 2 == 0 else ()


class ResearchView:
    def __init__(self, page, archive=DEFAULT_ARCHIVE, run_root=RUN_ROOT):
        self._poll_id = None
        page.bind("<Destroy>", self._stop_poll, add="+")
        self.page = page
        self.archive = Path(archive)
        self.run_root = Path(run_root)
        self.studies = []
        self.scoped = []
        self.runs = {}
        self.pending = None
        self.messages = queue.Queue()
        self.run_status = ""
        self.run_mode = tk.StringVar(page, value=next(iter(GROUNDED_MODES)))
        self.pending_family = None
        self.published = None
        self.mode = "Benchmarks"
        self.section = "Overview"
        self.current = None
        self.loaded = False
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)
        style = ttk.Style(page)
        style.configure("Research.Treeview", font=(FONT, 11), rowheight=30, background=PANEL,
                        foreground=INK, fieldbackground=PANEL)
        style.configure("Research.Treeview.Heading", font=(FONT, 10, "bold"))
        style.map("Research.Treeview", background=[("selected", "#c8e6d6")],
                  foreground=[("selected", INK)])

        bar = tk.Frame(page, bg=BG)
        bar.grid(row=0, column=0, sticky="ew", padx=18, pady=(12, 8))
        bar.columnconfigure(0, weight=2, minsize=170)
        bar.columnconfigure(2, weight=2)
        bar.columnconfigure(4, weight=3)
        self.heading = label(bar, size=20, bg=BG, bold=True)
        self.heading.grid(row=0, column=0, sticky="w")
        label(bar, "Architecture", bg=BG, color=MUTED, bold=True).grid(row=0, column=1, padx=(8, 5))
        self.iteration = ttk.Combobox(bar, state="readonly", width=22, font=(FONT, 11))
        self.iteration.grid(row=0, column=2, sticky="ew")
        self.iteration.bind("<<ComboboxSelected>>", self.choose_iteration)
        label(bar, "Experiment", bg=BG, color=MUTED, bold=True).grid(row=0, column=3, padx=(12, 5))
        self.chooser = ttk.Combobox(bar, state="readonly", width=28, font=(FONT, 11))
        self.chooser.grid(row=0, column=4, sticky="ew")
        self.chooser.bind("<<ComboboxSelected>>", self.choose)
        flat_button(bar, "Refresh", self.refresh).grid(row=0, column=5, padx=(8, 0))

        intro = tk.Frame(page, bg=DARK, padx=18, pady=14)
        intro.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 11))
        intro.columnconfigure(0, weight=1)
        self.study_title = label(intro, size=16, bold=True, bg=DARK, color="white")
        self.study_title.grid(row=0, column=0, sticky="ew")
        self.desc = label(intro, size=11, bg=DARK, color="#d7e7da", wraplength=900)
        self.desc.grid(row=1, column=0, sticky="ew", pady=(3, 0))
        intro.bind("<Configure>", lambda e: self.desc.configure(wraplength=max(300, e.width-40)))

        self.content = tk.Frame(page, bg=BG)
        self.content.grid(row=2, column=0, sticky="nsew", padx=18)
        self.content.columnconfigure(0, weight=1)
        self.content.rowconfigure(0, weight=1)
        self.footer = label(page, bg=BG, color=MUTED, size=10)
        self.footer.grid(row=3, column=0, sticky="ew", padx=19, pady=(4, 8))

    def show(self, mode):
        if mode == "Experiments" and mode != self.mode:
            self.section = "Overview"
        self.mode = mode
        self.heading.configure(text=mode)
        if not self.loaded:
            self.refresh()
        else:
            self.render()

    def refresh(self):
        previous = self.published.title if self.published else None
        self.studies, errors = load_studies(self.archive)
        self.loaded = True
        keys = list(dict.fromkeys(s.iteration for s in self.studies))
        self.iteration_ids = [k for k in ITERATIONS if k in keys] + [k for k in keys if k not in ITERATIONS]
        self.iteration.configure(values=[ITERATIONS.get(k, human(k)) for k in self.iteration_ids])
        if self.studies:
            found = next((study for study in self.studies if study.title == previous), None)
            group = found.iteration if found else self.iteration_ids[0]
            self.iteration.current(self.iteration_ids.index(group))
        self.footer.configure(text=" | ".join(errors), wraplength=1000)
        self.choose_iteration(preferred=previous)

    def choose_iteration(self, _event=None, preferred=None):
        idx = self.iteration.current()
        self.scoped = [s for s in self.studies if idx >= 0 and s.iteration == self.iteration_ids[idx]]
        self.scoped.sort(key=lambda s: (s.overview.get("layout") != "coverage",
                                     s.rerun_key != "grounded-pairs", not bool(s.rerun_key)))
        self.chooser.configure(values=[s.title for s in self.scoped])
        if self.scoped:
            self.chooser.current(next((i for i,s in enumerate(self.scoped) if s.title == preferred), 0))
        else:
            self.chooser.set("")
        self.choose()

    def choose(self, _event=None):
        index = self.chooser.current()
        previous = self.published
        self.published = self.scoped[index] if index >= 0 else None
        if not hasattr(self, "saved_run") or not previous or not self.published or (
                previous.folder, previous.title) != (self.published.folder, self.published.title):
            self.saved_run = ARCHIVED_RUN
            if self.published:
                for text, (_, key) in GROUNDED_MODES.items():
                    if key == self.published.rerun_key:
                        self.run_mode.set(text)
                        break
        self.current = self.published
        self.runs = {}
        family = experiment_family(self.published.rerun_key) if self.published else None
        if family:
            self.runs[ARCHIVED_RUN] = self.published
            for path in sorted(self.run_root.glob(f"{family}-*/desktop-study.json"), reverse=True):
                try:
                    study = manifest(path)
                except (OSError, ValueError, KeyError, TypeError):
                    continue
                if experiment_family(study.rerun_key) == family:
                    self.runs[path.parent.name.removeprefix(family + "-")] = study
            self.current = self.runs.get(self.saved_run, self.published)
        self.section = "Overview"
        self.render()

    def select_run(self, _event=None):
        self.saved_run = self.run_choice.get()
        self.current = self.runs[self.saved_run]
        self.render()

    def render(self):
        for widget in self.content.winfo_children():
            widget.destroy()
        if not self.current:
            self.study_title.configure(text="No study selected")
            self.desc.configure(text="Add a study record under docs/experiments and choose Refresh.")
            return
        self.study_title.configure(text=self.current.title)
        self.desc.configure(text=self.current.overview.get("purpose") or display(self.current.description))
        if self.mode == "Benchmarks":
            if self.current.inspection:
                self.inspection(self.content)
            elif self.current.route_samples and self.section not in ("Measurements", "Paired timings"):
                self.execution_routes(self.content)
            elif self.current.pairs and self.section != "Measurements":
                self.timings(self.content)
            else:
                self.benchmarks()
        else:
            self.experiments()

    def benchmarks(self, parent=None):
        panel = card(self.content if parent is None else parent)
        panel.grid(row=0, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        heading = tk.Frame(panel, bg=PANEL)
        heading.grid(row=0, column=0, sticky="ew", padx=13, pady=8)
        label(heading, "Recorded measurements", size=14, bold=True).pack(side="left")
        label(heading, "   ·   " + "   /   ".join(self.current.arm_names), color=MUTED).pack(side="left")
        label(heading, f"  {len(self.current.metrics)}", color=MUTED).pack(side="left")
        if self.mode == "Benchmarks":
            self.benchmark_navigation(heading, "Measurements")
        box, self.metrics = tree(panel, [("Measure", 275), ("Result", 215), ("Measurement scope", 505)])
        box.grid(row=1, column=0, sticky="nsew", padx=10)
        for i, row in enumerate(self.current.metrics):
            values = [display(row["label"]), measured_sizes(display(row["value"]), row["label"]),
                      measured_sizes(display(row["scope"]))]
            self.metrics.insert("", "end", iid=str(i), values=values, tags=row_tags(i))
        foot = tk.Frame(panel, bg="#e9f1eb")
        foot.grid(row=2, column=0, sticky="ew", padx=10, pady=9)
        foot.columnconfigure(0, weight=1)
        self.measure_detail = label(foot, bg="#e9f1eb", size=11, padx=12, pady=10, wraplength=780)
        self.measure_detail.grid(row=0, column=0, sticky="ew")
        self.plot = tk.Canvas(foot, width=315, height=79, bg="#e9f1eb", highlightthickness=0)
        self.plot.grid(row=0, column=1, padx=10)
        self.measure_detail.bind("<Configure>", lambda e: self.measure_detail.configure(wraplength=max(250, e.width-28)))
        self.metrics.bind("<<TreeviewSelect>>", self.select_metric)
        if self.current.metrics:
            self.metrics.selection_set("0")
            self.select_metric()

    def benchmark_navigation(self, parent, active):
        choices = (("Measurements", self.current.metrics), ("Paired timings", self.current.pairs),
                   ("Execution routes", self.current.route_samples))
        for title, rows in choices:
            if rows and title != active:
                flat_button(parent, title, lambda name=title: self.select_section(name)).pack(side="right", padx=3)

    def execution_routes(self, parent):
        panel = card(parent)
        panel.grid(row=0, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(5, weight=1)
        heading = tk.Frame(panel, bg=PANEL)
        heading.grid(row=0, column=0, sticky="ew", padx=13, pady=(10, 4))
        label(heading, "Elapsed time by execution route", size=14, bold=True).pack(side="left")
        if self.mode == "Benchmarks":
            self.benchmark_navigation(heading, "Execution routes")
        label(panel, "Each row covers one arm, route and timer. Matched Inkling times cover the same requests in the reference arm.",
              color=MUTED).grid(row=1, column=0, sticky="ew", padx=15, pady=(0, 6))
        self.route_groups = route_groups(self.current.route_samples)
        box, self.route_table = tree(panel, [("Arm", 198), ("Execution route", 207), ("Runs", 54),
                                             ("Total", 101), ("Median", 96), ("Matched Inkling total", 140),
                                             ("Matched Inkling median", 155)])
        self.route_table.configure(height=min(7, len(self.route_groups)))
        box.grid(row=2, column=0, sticky="ew", padx=10)
        for index, group in enumerate(self.route_groups):
            time = lambda key: timing({"elapsed_ms": group[key]}) if group[key] is not None else "—"
            self.route_table.insert("", "end", iid=str(index), tags=row_tags(index),
                                    values=(group["series"], display(group["route"]), group["count"], time("total_ms"),
                                            time("median_ms"), time("ref_total_ms"), time("ref_median_ms")))
        self.route_scope = label(panel, bg="#e9f1eb", size=11, padx=12, pady=9, wraplength=950)
        self.route_scope.grid(row=3, column=0, sticky="ew", padx=10, pady=(8, 6))
        self.route_scope.bind("<Configure>", lambda e: self.route_scope.configure(wraplength=max(260, e.width-25)))
        label(panel, "Individual observations", bold=True).grid(row=4, column=0, sticky="w", padx=14, pady=(3, 5))
        box, self.route_cases = tree(panel, [("Case / repeat", 140), ("Prompt", 615), ("Elapsed", 105),
                                             ("Matched Inkling", 135)])
        box.grid(row=5, column=0, sticky="nsew", padx=10, pady=(0, 8))
        self.route_prompt = label(panel, color=MUTED, padx=6, pady=5, wraplength=950)
        self.route_prompt.grid(row=6, column=0, sticky="ew", padx=10)
        self.route_prompt.bind("<Configure>", lambda e: self.route_prompt.configure(wraplength=max(260, e.width-18)))
        if experiment_family(self.current.rerun_key):
            controls = tk.Frame(panel, bg=PANEL)
            controls.grid(row=7, column=0, sticky="ew", padx=10, pady=6)
            self.run_controls(controls)
        self.route_table.bind("<<TreeviewSelect>>", self.select_route)
        self.route_cases.bind("<<TreeviewSelect>>", self.select_observation)
        if self.route_groups:
            index = next((i for i,g in enumerate(self.route_groups) if g["route"] == "ANPM only" and g["matched"]), 0)
            self.route_table.selection_set(str(index))
            self.select_route()

    def select_route(self, _event=None):
        ids = self.route_table.selection()
        if not ids:
            return
        group = self.route_groups[int(ids[0])]
        reference = (f"{group['matched']} matched ordinary measurements · {group['reference_scope']}"
                     if group["matched"] else "No separate ordinary comparison for this row")
        descriptions = {
            "Inkling only": "The ordinary inference path handled the request.",
            "ANPM only": "The admitted pathway computed the answer with zero Inkling forward passes.",
            "ANPM → Inkling fallback": "ANPM deferred the request to Inkling. Select the paired timing to inspect any visible answer.",
            "Inkling + pathway learning": "Inkling answered first. ANPM validated the result and admitted a pathway.",
            "Inkling + tools": "Inkling used the supplied tools to complete the request.",
            "Inkling + vision": "Inkling processed the supplied image to complete the request.",
        }
        explanation = descriptions.get(group["route"], "")
        self.route_scope.configure(text=display(f"{group['series']}  ·  {group['route']}  ·  {group['scope']}\n"
                                               f"{explanation}  {reference}"))
        self.route_cases.delete(*self.route_cases.get_children())
        for index, row in enumerate(group["rows"]):
            ref = timing({"elapsed_ms": row["reference_ms"]}) if row["reference_ms"] is not None else "—"
            self.route_cases.insert("", "end", iid=str(index), tags=row_tags(index),
                                    values=(row["id"], " ".join(row["prompt"].split()), timing(row), ref))
        self.route_cases.selection_set("0")
        self.select_observation()

    def select_observation(self, _event=None):
        groups, rows = self.route_table.selection(), self.route_cases.selection()
        if groups and rows:
            sample = self.route_groups[int(groups[0])]["rows"][int(rows[0])]
            self.route_prompt.configure(text=sample["prompt"])

    def select_metric(self, _event=None):
        selected = self.metrics.selection()
        if selected:
            row = self.current.metrics[int(selected[0])]
            value = measured_sizes(display(row["value"]), row["label"], exact=True)
            scope = measured_sizes(display(row["scope"]), exact=True)
            self.measure_detail.configure(text=f"{row['label']}   ·   {value}\n{scope}")
            self.plot.delete("all")
            pair = compared_score(row["value"])
            if pair is None:
                self.plot.grid_remove()
                return
            self.plot.grid()
            before, after, n = pair
            a, b = self.current.arm_names
            self.plot.configure(width=370)
            for y, name, value, color in ((26, a, before, NEURAL), (54, b, after, ANPM)):
                self.plot.create_text(2, y, text=name, anchor="w", fill=INK, font=(FONT, 10))
                self.plot.create_rectangle(160, y-5, 300, y+5, fill="#d0ddd3", outline="")
                if value:
                    self.plot.create_rectangle(160, y-5, 160+140*value/n, y+5, fill=color, outline="")
                self.plot.create_text(310, y, text=f"{value}/{n}", anchor="w", fill=INK, font=(FONT, 10, "bold"))

    def experiments(self):
        panel = card(self.content)
        panel.grid(row=0, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        tabs = tk.Frame(panel, bg=PANEL)
        tabs.grid(row=0, column=0, sticky="ew", padx=9, pady=7)
        sections = [("Overview", None)]
        if self.current.inspection:
            sections.append((self.current.inspection["title"], len(self.current.inspection["rows"])))
        if self.current.route_samples:
            sections.append(("Execution routes", None))
        if self.current.pairs:
            sections.append(("Paired timings", len(self.current.pairs)))
        if self.current.metrics:
            sections.append(("Measurements", len(self.current.metrics)))
        if self.current.cases or not self.current.inspection:
            sections.append((self.current.cases_title, len(self.current.cases)))
        sections.extend([("Method", len(self.current.method)), ("Source files", len(self.current.sources))])
        files = asset_files(self.current.folder)
        sections.append(("Assets", len(files)))
        for name, count in sections:
            title = name if count is None else f"{name}  {count}"
            btn = flat_button(tabs, title, lambda n=name: self.select_section(n), self.section == name)
            btn.pack(side="left", padx=2)
        if self.section == "Overview":
            self.overview(panel)
        elif self.section in ("Paired timings", "Measurements", "Execution routes"):
            body = tk.Frame(panel, bg=PANEL)
            body.grid(row=1, column=0, sticky="nsew")
            body.columnconfigure(0, weight=1)
            body.rowconfigure(0, weight=1)
            if self.section == "Execution routes":
                self.execution_routes(body)
            elif self.section == "Paired timings":
                self.timings(body)
            else:
                self.benchmarks(body)
        elif self.current.inspection and self.section == self.current.inspection["title"]:
            self.inspection(panel, row=1)
        elif self.section == "Assets":
            self.asset_comparison = AssetComparison(panel, self.current.folder, files)
            self.asset_comparison.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        elif self.section == self.current.cases_title:
            self.case_view(panel)
        elif self.section == "Method":
            box, self.method_text = text_panel(panel)
            box.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
            write_fields(self.method_text, [(x["label"], x["value"]) for x in self.current.method])
        else:
            self.sources_view(panel)

    def inspection(self, parent, row=0):
        report = self.current.inspection
        body = card(parent)
        body.grid(row=row, column=0, sticky="nsew", padx=8, pady=(0, 8))
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=2)
        body.rowconfigure(2, weight=3)
        summary = label(body, measured_sizes(self.current.overview["result"]), bold=True, color=ANPM, wraplength=1050,
                        padx=9, pady=6)
        summary.grid(row=0, column=0, sticky="ew")
        summary.bind("<Configure>", lambda e: summary.configure(wraplength=max(240,e.width-26)))
        headings = [(name.removesuffix(" (B)").removesuffix(" (bytes)"), width)
                    for name, width in report["headings"]]
        box, self.inspection_table = tree(body, headings)
        box.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 6))
        self.inspection_table.configure(height=5)
        for index, item in enumerate(report["rows"]):
            values = [measured_sizes(value, name) if name.endswith((" (B)", " (bytes)")) else value
                      for value, (name, _) in zip(item["values"], report["headings"])]
            self.inspection_table.insert("", "end", iid=str(index), values=values, tags=row_tags(index))
        self.inspection_detail = tk.Frame(body, bg=PANEL)
        self.inspection_detail.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self.inspection_detail.columnconfigure(0, weight=1)
        self.inspection_detail.rowconfigure(0, weight=1)
        self.inspection_table.bind("<<TreeviewSelect>>", self.select_inspection)
        if report["rows"]:
            self.inspection_table.selection_set("0")
            self.select_inspection()

    def select_inspection(self, _event=None):
        chosen = self.inspection_table.selection()
        if not chosen:
            return
        item = self.current.inspection["rows"][int(chosen[0])]
        body = self.inspection_detail
        for child in body.winfo_children():
            child.destroy()
        if "layout_graph" in item or "receipt_graph" in item:
            if "receipt_graph" in item:
                from moc_receipt_view import graph_view
                layouts = item["receipt_graph"]
            else:
                from moc_consolidation_view import graph_view
                layouts = item["layout_graph"]
            notebook = ttk.Notebook(body)
            notebook.grid(row=0, column=0, sticky="nsew")
            notebook.add(graph_view(notebook, layouts), text="Before and after")
            detail, self.inspection_text = text_panel(notebook)
            notebook.add(detail, text="Measurements and decision")
            write_fields(self.inspection_text, item["details"])
            return
        panes = tk.PanedWindow(body, orient="horizontal", bg=EDGE, bd=0, sashwidth=5)
        panes.grid(row=0, column=0, sticky="nsew")
        summary, self.inspection_text = text_panel(panes)
        steps = item.get("steps", [])
        if steps:
            trace, step_table = tree(panes, [("Plan step", 136), ("State", 84), ("Recorded result", 245)])
            panes.add(trace, minsize=280, stretch="always")
            for idx, (op, status, value, _fields) in enumerate(steps):
                step_table.insert("", "end", iid=str(idx), values=(human(op), human(status), value), tags=row_tags(idx))
            def select_step(_event):
                selected = step_table.selection()
                if selected:
                    fields = steps[int(selected[0])][3]
                    write_fields(self.inspection_text, fields + item["details"])
            step_table.bind("<<TreeviewSelect>>", select_step)
        panes.add(summary, minsize=220, stretch="always", width=510)
        write_fields(self.inspection_text, item["details"])

    def coverage(self, panel):
        """Show each separately scored panel and open its evidence in the same iteration."""
        body = tk.Frame(panel, bg=PANEL, padx=15, pady=8)
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(2, weight=1)
        architecture = label(body, self.current.overview["architecture"], size=12, wraplength=1050,
                             bold=True, color=ANPM, padx=4)
        architecture.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(2, 6))
        note = label(body, self.current.overview["method"], color=MUTED, padx=4, wraplength=1050)
        note.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 9))
        for row in (architecture, note):
            row.bind("<Configure>", lambda e, field=row: field.configure(wraplength=max(240, e.width-15)))
        headers = [("Test", 244), ("What changed", 246), ("Before", 96), ("After", 96),
                   ("Controls deferred", 126)]
        frame, table = tree(body, headers)
        frame.grid(row=2, column=0, columnspan=2, sticky="nsew")
        table.configure(height=8)
        rows = self.current.cases
        self.coverage_table = table
        for i, case in enumerate(rows):
            details = case["details"]
            values = (case["name"], case["group"], details["before"], details["after"], details["protected"])
            table.insert("", "end", iid=str(i), values=values, tags=("even",) if i%2 else ())
        explain = label(body, "", padx=4, pady=6, wraplength=850)
        explain.grid(row=3, column=0, sticky="ew")
        explain.bind("<Configure>", lambda e: explain.configure(wraplength=max(250,e.width-12)))
        targets = {s.title:n for n,s in enumerate(self.scoped)}
        def open_study(_event=None):
            if not table.selection():
                return
            target = rows[int(table.selection()[0])]["details"].get("study")
            if target in targets:
                self.chooser.current(targets[target])
                self.choose()
        self.coverage_open = flat_button(body, "Open selected study", open_study)
        self.coverage_open.grid(row=3, column=1, sticky="e", padx=8, pady=6)
        def show_selected(_event=None):
            if table.selection():
                case = rows[int(table.selection()[0])]
                explain.configure(text=case["route_explanation"])
                linked = case["details"].get("study") in targets
                self.coverage_open.configure(state="normal" if linked else "disabled")
        table.bind("<<TreeviewSelect>>", show_selected)
        table.bind("<Double-Button-1>", open_study)
        table.bind("<Return>", open_study)
        if rows:
            table.selection_set("0")
            show_selected()

    def overview(self, panel):
        if self.current.overview.get("layout") == "event_scope":
            from moc_event_scope_view import EventResults
            self.event_results = EventResults(panel, self.current)
            return
        if self.current.overview.get("layout") == "coverage" and all(
                "route_explanation" in row and isinstance(row.get("details"), dict)
                and {"before", "after", "protected"} <= row["details"].keys()
                for row in self.current.cases):
            self.coverage(panel)
            return
        info = {name: measured_sizes(value) if isinstance(value, str) else value
                for name, value in self.current.overview.items()}
        body = tk.Frame(panel, bg=PANEL, padx=15, pady=9)
        body.grid(row=1, column=0, sticky="nsew")
        for column in range(2):
            body.columnconfigure(column, weight=1, uniform="arms")
        body.rowconfigure(2, weight=1)
        design = label(body, info.get("architecture", self.current.description), color=INK, size=12,
                       padx=10, pady=8, wraplength=1000)
        design.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 9))
        design.bind("<Configure>", lambda e: design.configure(wraplength=max(300, e.width-25)))
        for column, (key, color, tint) in enumerate((("baseline", NEURAL, "#edf3f9"),
                                                     ("candidate", ANPM, "#e9f3ec"))):
            side = tk.Frame(body, bg=tint, padx=14, pady=10)
            side.grid(row=1, column=column, sticky="nsew", padx=(0, 5) if column == 0 else (5, 0))
            side.columnconfigure(0, weight=1)
            label(side, self.current.arm_names[column], bg=tint, color=color, size=13,
                  bold=True).grid(sticky="ew")
            desc = label(side, info.get(key, "See the study method."), bg=tint, wraplength=480)
            desc.grid(sticky="ew", pady=(5, 0))
            desc.bind("<Configure>", lambda e, d=desc: d.configure(wraplength=max(150, e.width-9)))
        box, self.overview_text = text_panel(body)
        box.grid(row=2, column=0, columnspan=2, sticky="nsew", pady=(13, 0))
        write_fields(self.overview_text, [
            ("How the experiment was run", info.get("method", self.current.description)),
            ("What happened", info.get("result", "See the recorded measurements.")),
            ("What this result can tell us", info.get("limits", "See the study method and source files.")),
        ])
        if experiment_family(self.current.rerun_key):
            footer = tk.Frame(body, bg=PANEL)
            footer.grid(row=3, column=0, columnspan=2, sticky="ew")
            self.run_controls(footer)

    def run_controls(self, parent):
        grounded = experiment_family(self.current.rerun_key) == "grounded-six"
        if grounded:
            label(parent, "Mode", bold=True).pack(side="left", padx=4)
            chooser = ttk.Combobox(parent, state="readonly", width=26,
                                   textvariable=self.run_mode, values=list(GROUNDED_MODES))
            chooser.pack(side="left", padx=(0, 8))
        self.start_button = flat_button(parent, "Rerun six · legacy Python", self.start_pairs, True)
        self.start_button.pack(side="right", padx=4)
        if self.pending:
            self.start_button.configure(state="disabled")
        self.progress = label(parent, self.run_status, color=MUTED, size=10, wraplength=510)
        self.progress.pack(side="right", padx=8)
        label(parent, "Run", bold=True).pack(side="left", padx=(5, 5))
        self.run_choice = ttk.Combobox(parent, state="readonly", values=list(self.runs), width=29)
        self.run_choice.set(self.saved_run)
        self.run_choice.pack(side="left")
        self.run_choice.bind("<<ComboboxSelected>>", self.select_run)

    def start_pairs(self):
        family = experiment_family(self.current.rerun_key) if self.current else None
        if self.pending or not family:
            return
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H.%M.%S.%f UTC")
        mode, expected_key = ("legacy-pairs", "six-pairs")
        if family == "grounded-six":
            mode, expected_key = GROUNDED_MODES[self.run_mode.get()]
            stamp = f"{mode} {stamp}"
        out = self.run_root / (family + "-" + stamp)
        self.pending_family = family
        self.pending = out
        self.run_status = "Running the historical Python study in a separate store…"
        self.progress.configure(text=self.run_status)
        self.start_button.configure(state="disabled")
        threading.Thread(target=self.run_pairs, args=(out, mode, expected_key), daemon=True).start()
        self._poll_id = self.page.after(100, self.poll_pairs)

    def run_pairs(self, out, mode="legacy-pairs", expected_key="six-pairs"):
        last_line = ""
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            cmd = experiment_command(mode, out)
            with subprocess.Popen(cmd, cwd=PAIR_SCRIPT.parents[1], env=historical_environment(out.parent),
                                  stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace") as child:
                for line in child.stdout:
                    line = line.strip()
                    if not line:
                        continue
                    last_line = line
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(msg, dict) and msg.get("event") == "case":
                        phase = f"Pass {msg['pass']} of 2" if mode == "legacy-pairs" else str(msg.get("pass", "Request"))
                        self.messages.put(("progress", f"{phase}  ·  {msg['index']}/{msg['total']}  ·  {msg['name']}"))
                code = child.wait()
            if code:
                raise RuntimeError(last_line or f"Benchmark exited with status {code}.")
            result = manifest(out / "desktop-study.json")
            if result.rerun_key != expected_key or (len(result.pairs) != 6 and len(result.cases) != 6):
                raise ValueError("The runner did not produce a complete six-pair record.")
        except (OSError, RuntimeError, ValueError, KeyError) as exc:
            self.messages.put(("error", str(exc)))
        else:
            self.messages.put(("done", out.name.removeprefix(experiment_family(expected_key) + "-")))

    def _stop_poll(self, event=None):
        if self._poll_id is not None and (event is None or event.widget is self.page):
            self.page.after_cancel(self._poll_id)
            self._poll_id = None

    def poll_pairs(self):
        self._stop_poll()
        done = False
        while not self.messages.empty():
            state, value = self.messages.get_nowait()
            if state == "progress":
                self.run_status = value
            else:
                self.pending = None
                done = True
                if state == "done":
                    self.run_status = "Six-request experiment complete."
                    if self.published and experiment_family(self.published.rerun_key) == self.pending_family:
                        self.saved_run = value
                        self.choose()
                        if self.mode == "Experiments":
                            self.select_section("Paired timings" if self.current.pairs else self.current.cases_title)
                else:
                    self.run_status = "Run failed. " + value
                self.footer.configure(text=self.run_status)
        if hasattr(self, "progress") and self.progress.winfo_exists():
            self.progress.configure(text=self.run_status)
            if done:
                self.start_button.configure(state="normal")
        if not done:
            self._poll_id = self.page.after(150, self.poll_pairs)

    def timings(self, parent):
        panel = card(parent)
        panel.grid(row=0, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(4, weight=1)
        controls = tk.Frame(panel, bg=PANEL)
        controls.grid(row=0, column=0, sticky="ew", padx=10, pady=8)
        if experiment_family(self.current.rerun_key):
            self.run_controls(controls)
        else:
            label(controls, "Published run", bold=True).pack(side="left", padx=7)
        if self.mode == "Benchmarks":
            self.benchmark_navigation(controls, "Paired timings")
        arms = self.current.arm_names
        caption = label(panel, f"{arms[0]}     /     {arms[1]}",
                        size=13, bold=True, padx=7)
        caption.grid(row=1, column=0, sticky="ew", padx=10, pady=(4, 0))
        single = self.current.rerun_key in ("grounded-inkling", "grounded-persistent")
        explanation = ("One timed request per prompt. Select a row for its answer and execution route." if single else
                       "Each column uses the same prompt. Select a request to see what it learned and why it took that route.")
        label(panel, explanation,
              color=MUTED, padx=7).grid(row=2, column=0, sticky="ew", padx=10, pady=(1, 6))
        has_control = any(row.get("inkling_control_ms") is not None for row in self.current.pairs)
        columns = [
            ("Request", 211 if has_control else 245), ("1 · Route", 139), ("1 · Time", 90), ("1 · Grade", 105),
            ("2 · Route", 176), ("2 · Time", 90), ("2 · Grade", 105), ("Positions  1 / 2", 115),
        ]
        if has_control:
            columns = [("Request", 229), ("Inkling bypass", 105), ("First route", 170), ("First time", 79),
                       ("Repeat route", 165), ("Repeat time", 95), ("Checks 1 / 2", 102), ("Inkling positions 1 / 2", 145)]
        elif single:
            columns = [("Request", 235), ("Route", 185), ("Time", 100), ("Grade", 90), ("Inkling positions", 120)]
        box, self.pair_table = tree(panel, columns)
        self.pair_table.configure(height=min(len(self.current.pairs), 7))
        box.grid(row=3, column=0, sticky="nsew", padx=10)
        for i, row in enumerate(self.current.pairs):
            a, b = row["baseline"], row["candidate"]
            positions = " / ".join(str(arm["positions"]) if arm.get("positions") is not None else "?" for arm in (a, b))
            values = [row["name"], display(route_label(a)), timing(a), a.get("grade") or "Ungraded",
                      display(route_label(b)), timing(b), b.get("grade") or "Ungraded", positions]
            title = GROUNDED_CASE_NAMES.get(row["id"], row["name"])
            if has_control:
                values = [title, timing({"elapsed_ms": row.get("inkling_control_ms")}), display(route_label(a)), timing(a),
                          display(route_label(b)), timing(b), f"{a.get('grade')} / {b.get('grade')}", positions]
            elif single:
                values = [title, display(route_label(a)), timing(a), a.get("grade"), a.get("positions")]
            self.pair_table.insert("", "end", iid=str(i), tags=row_tags(i), values=values)
        detail = tk.Frame(panel, bg=PANEL)
        detail.grid(row=4, column=0, sticky="nsew", padx=10, pady=6)
        detail.rowconfigure(1, weight=1)
        for column in range(2):
            detail.columnconfigure(column, weight=1, uniform="pair")
        self.pair_prompt = label(detail, size=11, bold=True, wraplength=1100)
        self.pair_prompt.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=5)
        self.pair_prompt.bind("<Configure>", lambda e: self.pair_prompt.configure(wraplength=max(240, e.width-10)))
        self.pair_answers = []
        for col in range(2):
            box, field = text_panel(detail)
            box.grid(row=1, column=col, sticky="nsew", padx=(0, 3))
            self.pair_answers.append(field)
        self.pair_table.bind("<<TreeviewSelect>>", self.select_pair)
        if self.current.pairs:
            self.pair_table.selection_set("0")
            self.select_pair()

    def select_pair(self, _event=None):
        ids = self.pair_table.selection()
        if not ids:
            return
        row = self.current.pairs[int(ids[0])]
        record = next((c for c in self.current.cases if row["id"] == c.get("name") or
                       row["id"] == (c.get("details") or {}).get("case_id")), {})
        details = record.get("details", {})
        self.pair_prompt.configure(text=row.get("prompt") or details.get("prompt") or row["name"])
        for key, name, field in zip(("baseline", "candidate"), self.current.arm_names, self.pair_answers):
            arm = row[key]
            info = f'{timing(arm)}  ·  {route_label(arm)}  ·  {arm.get("grade") or "Ungraded"}'
            answer = (details.get("first_answer" if key == "baseline" else "second_answer") or
                      details.get("ordinary_answer" if key == "baseline" else "hybrid_answer") or arm.get("answer"))
            scope = timing_scope(arm, inside_first_encounter=key == "baseline" and
                                 details.get("first_encounter_total_ms") is not None)
            if key == "baseline" and details.get("first_encounter_total_ms") is not None:
                total = timing({"elapsed_ms": details["first_encounter_total_ms"]})
                info += f"   ·   {total} for the whole first encounter"
            if arm.get("elapsed_ms") is None and arm.get("grade") == "Not run":
                write_fields(field, [("Single-pass experiment", "The selected mode ran each request once.")])
                continue
            fields = [(name, info)]
            reason = (row.get("diagnosis") if key == "candidate" else None) or arm.get("reason")
            if reason:
                fields.append(("Why this route", reason))
            if key == "baseline" and details.get("learned"):
                ops = details.get("proposed_and_admitted_steps") or []
                text = " → ".join(op.replace("_", " ") for op in ops) if ops else details["learned"]
                fields.append(("What ANPM learned", text))
            if key == "baseline" and details.get("teacher_compiler_ms") is not None:
                for title, metric in (("Inkling answer call", "teacher_request_ms"),
                                      ("Inkling graph proposal", "teacher_compiler_ms"),
                                      ("Local validation and storage", "learning_and_checkpoint_ms")):
                    if details.get(metric) is not None:
                        fields.append((title, timing({"elapsed_ms": details[metric]})))
            if key == "baseline" and "after_ram" in details:
                fields.append(("Retained ANPM RAM", f"{details['before_ram']:,} B to {details['after_ram']:,} B"))

            if key == "candidate" and row.get("inkling_control_ms") is not None:
                fields.append(("Inkling with ANPM bypassed", timing({"elapsed_ms": row["inkling_control_ms"]})))
            fields.append(("Timer scope", scope))
            if arm.get("elapsed_ms") is not None:
                output = ("Answer", answer if str(answer or "").strip() else "No visible answer was returned.")
                if self.current.overview.get("answer_order") == "answer_first":
                    fields.insert(1, output)
                else:
                    fields.append(output)
            if key == "candidate":
                fields.extend(repeat_route_fields(details))
            write_fields(field, fields)

    def select_section(self, name):
        self.section = name
        self.render()

    def case_view(self, panel):
        body = tk.Frame(panel, bg=PANEL)
        body.grid(row=1, column=0, sticky="nsew", padx=9, pady=(0, 8))
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)
        if not self.current.cases:
            label(body, "This study reports aggregate measurements. Source files contains the recorded trials.",
                  color=MUTED).grid(row=0, column=0, sticky="w", padx=4, pady=12)
            return
        filters = tk.Frame(body, bg=PANEL)
        filters.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        label(filters, "Group", bold=True).pack(side="left", padx=(3, 6))
        groups = list(dict.fromkeys(c["group"] for c in self.current.cases))
        self.group = ttk.Combobox(filters, values=["All groups"]+groups, state="readonly", width=36)
        self.group.current(0)
        self.group.pack(side="left")
        self.group.bind("<<ComboboxSelected>>", self.filter_cases)
        label(filters, "Outcome", bold=True).pack(side="left", padx=(15, 6))
        statuses = sorted({case_status(c) for c in self.current.cases})
        self.outcome = ttk.Combobox(filters, values=["All outcomes"]+statuses, state="readonly", width=17)
        self.outcome.current(0)
        self.outcome.pack(side="left")
        self.outcome.bind("<<ComboboxSelected>>", self.filter_cases)
        self.count = label(filters, color=MUTED)
        self.count.pack(side="right", padx=6)
        panes = tk.PanedWindow(body, orient="horizontal", bg=EDGE, bd=0, sashwidth=5,
                               sashrelief="flat", showhandle=False)
        panes.grid(row=1, column=0, sticky="nsew")
        box, self.cases = tree(panes, [("Prompt or case", 355), ("Outcome", 97)])
        panes.add(box, minsize=280, stretch="always")
        box, self.case_text = text_panel(panes)
        panes.add(box, minsize=280, stretch="always", width=505)
        self.cases.bind("<<TreeviewSelect>>", self.select_case)
        self.filter_cases()

    def filter_cases(self, _event=None):
        self.cases.delete(*self.cases.get_children())
        for i, row in enumerate(self.current.cases):
            status = case_status(row)
            if self.group.current() and self.group.get() != row["group"]:
                continue
            if self.outcome.current() and self.outcome.get() != status:
                continue
            self.cases.insert("", "end", iid=str(i), values=(case_title(row), status),
                              tags=row_tags(i))
        ids = self.cases.get_children()
        self.count.configure(text=f"{len(ids)} / {len(self.current.cases)} cases")
        if ids:
            self.cases.selection_set(ids[0])
        self.select_case()

    def select_case(self, _event=None):
        selected = self.cases.selection()
        if not selected:
            write_fields(self.case_text, [("No matching cases", "Choose another group or outcome.")])
            return
        row = self.current.cases[int(selected[0])]
        details = row.get("details") or {}
        fields = []
        if isinstance(details, dict) and details.get("prompt"):
            fields.append(("Prompt", details["prompt"]))
        if row.get("route_explanation"):
            fields.append(("Why this route", row["route_explanation"]))
        pair = next((p for p in self.current.pairs if p["id"] in (row["name"], details.get("case_id")
                     if isinstance(details, dict) else None)), None)
        if pair:
            fields.extend((name, route_label(pair[arm]) + "  ·  " + timing(pair[arm]))
                          for name, arm in zip(self.current.arm_names, ("baseline", "candidate")))
        if row.get("expected") is not None:
            fields.append(("Expected", named_tasks(row["expected"])))
        fields += [("Observed", named_tasks(row["predicted"])),
                   ("Outcome", case_status(row)), ("Case ID", row["name"]), ("Group", row["group"])]
        if isinstance(details, dict):
            for k, v in details.items():
                if k == "prompt":
                    continue
                if k == "previous" and isinstance(v, str):
                    v = named_tasks(v.split(", ")) if v != "∅ (abstain)" else "No supported task"
                if k in ("missing", "extra"):
                    v = named_tasks(v) if v else "None"
                if k in ("before_ram", "after_ram") and isinstance(v, int):
                    v = f"{v:,} B"
                fields.append((human(k), v))
        elif details:
            fields.append(("Details", details))
        write_fields(self.case_text, fields)

    def sources_view(self, panel):
        body = tk.Frame(panel, bg=PANEL)
        body.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 8))
        body.columnconfigure(1, weight=1)
        body.rowconfigure(1, weight=1)
        label(body, "Recorded files", bold=True).grid(row=0, column=0, sticky="w", pady=4)
        self.source_name = label(body, color=MUTED)
        self.source_name.grid(row=0, column=1, sticky="w", padx=8)
        self.sources = tk.Listbox(body, width=31, bg=PANEL, fg=INK, bd=0, font=(FONT, 11),
                                  selectbackground="#c8e6d6", selectforeground=INK,
                                  activestyle="none", exportselection=False)
        self.sources.grid(row=1, column=0, sticky="nsew")
        for name in self.current.sources:
            self.sources.insert("end", name)
        box, self.source_text = text_panel(body)
        box.grid(row=1, column=1, sticky="nsew", padx=(5, 0))
        self.sources.bind("<<ListboxSelect>>", self.select_source)
        if self.current.sources:
            self.sources.selection_set(0)
            self.select_source()

    def select_source(self, _event=None):
        selected = self.sources.curselection()
        if not selected:
            return
        relative = self.current.sources[selected[0]]
        try:
            path = (self.current.folder / relative).resolve()
            path.relative_to(self.current.folder.resolve())
            with path.open(encoding="utf-8") as f:
                content = f.read(96001)
            full = len(content) <= 96000
            info = f"{relative}  ·  {format_size(path.stat().st_size, exact=True)}" + ("" if full else "  ·  first 96,000 characters")
            value = content[:96000]
        except (ValueError, OSError) as exc:
            info, value = relative, f"Source unavailable. {exc}"
        self.source_name.configure(text=info)
        self.source_text.configure(state="normal")
        self.source_text.delete("1.0", "end")
        self.source_text.insert("1.0", value)
        self.source_text.configure(state="disabled")
        self.source_text.yview_moveto(0)
