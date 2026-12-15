"""Native WSLg console for ANPM pathway composition and its Inkling teacher."""
from functools import partial
import tkinter as tk

from desktop_style import BG, DARK, FONT, INK, label
from moc_research_desktop import ResearchView, RUN_ROOT
from moc_training_desktop import TrainingView
from moc_learning_cycle_view import LearningCycleView
from moc_evidence import DEFAULT_ARCHIVE, SUBTASK_REPORT, WARM_CONTROL_REPORT
from moc_plan_inspector import PLANNER_REPORT, SLEEP_REPORT
from moc_phrase_memory import receipt as phrase_receipt
from moc_phrase_view import PHRASE_REPORT
from moc_consolidation_view import REPORT as DIRECT_REPORT
from moc_nomination_view import NOMINATION_REPORT
from moc_desktop import CompositionView
from moc_memory_desktop import LIVE, MemoryView
from moc_pipeline_desktop import PipelineView
from moc_admission import admission_store
from moc_desktop import native_desktop_request as ask_moc
from moc_desktop_maintenance import Maintenance


class Desktop:
    def __init__(self, root, *, client=None, history=None, archive=DEFAULT_ARCHIVE):
        self.root = root
        root.title("ANPM · Composition console")
        root.geometry("1280x825")
        root.minsize(910, 700)
        root.configure(bg=BG)
        self._apply_window_icon(root)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)

        head = tk.Frame(root, bg=DARK, padx=21, pady=9)
        head.grid(row=0, column=0, sticky="ew")
        mark = tk.Canvas(head, width=34, height=30, bg=DARK, highlightthickness=0)
        mark.pack(side="left", padx=(0, 10))
        mark.create_line(5, 23, 17, 6, 29, 23, 5, 23, fill="#c5df84", width=2)
        for x, y in ((5, 23), (17, 6), (29, 23)):
            mark.create_oval(x-3, y-3, x+3, y+3, fill=DARK, outline="#c5df84", width=2)
        label(head, "ANPM", bg=DARK, color="white", size=17, bold=True).pack(side="left")
        subtitle = label(head, "   /   Composition console", bg=DARK, color="#cce0d4", size=13)
        subtitle.pack(side="left")
        head.bind("<Configure>", lambda event: subtitle.configure(
            text="" if event.width < 1060 else "   /   Composition console"))

        nav = tk.Frame(head, bg=DARK)
        nav.pack(side="right")
        self.nav = {}
        for title in ("Inference", "Pipeline", "Memory", "Learning", "Training", "Benchmarks", "Experiments"):
            button = tk.Button(nav, text=title, command=lambda name=title: self.open_page(name),
                               font=(FONT, 11, "bold"), bd=0, padx=8, pady=5, relief="flat",
                               cursor="hand2", activebackground="#c9e2d2", activeforeground=INK)
            button.pack(side="left", padx=2)
            self.nav[title] = button
        self.live_page = tk.Frame(root, bg=BG)
        self.study_page = tk.Frame(root, bg=BG)
        self.pipeline_page = tk.Frame(root, bg=BG)
        self.memory_page = tk.Frame(root, bg=BG)
        self.training_page = tk.Frame(root, bg=BG)
        self.learning_page = tk.Frame(root, bg=BG)
        for page in (self.live_page, self.pipeline_page, self.study_page, self.memory_page, self.training_page, self.learning_page):
            page.grid(row=1, column=0, sticky="nsew")
        self.store = admission_store(native_owner=True)
        self.maintenance = Maintenance(self.store) if hasattr(self.store, "_handle") else None
        root.bind("<Destroy>", self._stop_maintenance, add="+")
        self.composition = CompositionView(
            self.live_page, client=client or partial(ask_moc, admissions_path=self.store, grounded=True), history=history,
            scene_store=self.store, open_scene_graph=self.open_scene_graph,
            read_phrase_receipt=partial(phrase_receipt, self.store.path))
        self.training = TrainingView(self.training_page, archive, RUN_ROOT, self.store)
        self.training.router_teaching.maintenance = self.maintenance
        self.learning = LearningCycleView(
            self.learning_page, self.store.path,
            open_sleep=lambda: self._show_training(self.training.consolidation),
            open_queue=lambda: self._show_training(self.training.router_teaching))
        self.research = ResearchView(self.study_page, archive)
        self.pipeline = PipelineView(self.pipeline_page, archive, open_warm_comparison=self.open_warm_comparison,
                                     open_subtask_study=lambda: self.open_study("Experiments", SUBTASK_REPORT),
                                     open_phrase_study=lambda: self.open_study("Experiments", PHRASE_REPORT))
        self.memory = MemoryView(self.memory_page, archive, database=self.store, client=client or partial(ask_moc, grounded=True))
        self.open_page("Inference")

    def _show_training(self, tab):
        self.open_page("Training")
        self.training.tabs.select(tab)

    def open_page(self, name):
        previous = getattr(self, "current_page", None)
        self.current_page = name
        if name != "Learning":
            self.learning.hide()
        self.training.consolidation.page_visible = name == "Training"
        if name != "Training":
            self.training.consolidation.stop_polling()
        for title, button in self.nav.items():
            active = name == title
            button.configure(bg="#d5ead5" if active else DARK, fg=INK if active else "#e2eee5")
        if name == "Inference":
            self.live_page.tkraise()
        elif name == "Pipeline":
            self.pipeline_page.tkraise()
            self.pipeline.open()
        elif name == "Learning":
            self.learning_page.tkraise()
            self.learning.show()
        elif name == "Training":
            self.training.show()
            self.training_page.tkraise()
        elif name == "Memory":
            if previous == "Inference" and not self.memory.lesson.busy:
                self.memory.source.set(LIVE)
            self.memory.show()
            latest = getattr(self.composition, "latest_live_result", None)
            if (previous == "Inference" and latest is not None and not self.memory.lesson.busy and
                    latest["id"] != getattr(self, "_memory_inference_id", None)):
                self.memory.lesson.show_inference_result(latest)
                self._memory_inference_id = latest["id"]
            self.memory_page.tkraise()
        else:
            self.research.show(name)
            self.study_page.tkraise()

    def open_scene_graph(self, graph_id):
        if self.memory.lesson.busy:
            return False
        self.memory.source.set(LIVE)
        self.open_page("Memory")
        return self.memory.open_scene_graph(graph_id)

    def open_warm_comparison(self):
        self.open_study("Benchmarks", WARM_CONTROL_REPORT)

    def open_study(self, page, report):
        self.open_page(page)
        view = self.research
        view.refresh()
        folder = (view.archive / report).parent
        study = next((s for s in view.studies if s.folder == folder), None)
        if study:
            view.iteration.current(view.iteration_ids.index(study.iteration))
            view.choose_iteration(preferred=study.title)

    def _apply_window_icon(self, root):
        from pathlib import Path
        assets = Path(__file__).resolve().parents[1] / "web" / "assets"
        icons = []
        for size in (64, 32, 16):
            png = assets / f"anpm-icon-{size}.png"
            if png.is_file():
                try:
                    icons.append(tk.PhotoImage(master=root, file=str(png)))
                except tk.TclError:
                    pass
        if icons:
            self._window_icons = icons
            try:
                root.iconphoto(True, *icons)
            except tk.TclError:
                pass

    def _stop_maintenance(self, event=None):
        if (event is None or event.widget is self.root) and self.maintenance:
            self.maintenance.close()

    def close(self):
        self.composition.close()
        self._stop_maintenance()
        self.root.destroy()


def enable_wslg_fonts():
    """Expose distro fonts when XWayland advertises only its built-in bitmap font."""
    import ctypes as c
    import os
    from pathlib import Path

    if not os.environ.get("DISPLAY") or not Path("/mnt/wslg/distro").is_dir():
        return
    x11 = c.CDLL("libX11.so.6")
    x11.XOpenDisplay.argtypes = [c.c_char_p]
    x11.XOpenDisplay.restype = c.c_void_p
    x11.XCloseDisplay.argtypes = [c.c_void_p]
    strings = c.POINTER(c.c_char_p)
    x11.XGetFontPath.argtypes = [c.c_void_p, c.POINTER(c.c_int)]
    x11.XGetFontPath.restype = strings
    x11.XFreeFontPath.argtypes = [strings]
    x11.XSetFontPath.argtypes = [c.c_void_p, strings, c.c_int]
    display = x11.XOpenDisplay(None)
    if not display:
        return
    try:
        count = c.c_int()
        result = x11.XGetFontPath(display, c.byref(count))
        existing = list(result[:count.value])
        x11.XFreeFontPath(result)
        if existing != [b"built-ins"]:
            return
        folder = Path(os.getenv("XDG_CACHE_HOME", Path.home() / ".cache")) / "anpm/desktop-fonts"
        root = Path("/usr/share/fonts/truetype")
        mappings = [
            ("ubuntu/Ubuntu-R.ttf", "ubuntu", "medium", "p"),
            ("ubuntu/Ubuntu-B.ttf", "ubuntu", "bold", "p"),
            ("dejavu/DejaVuSansMono.ttf", "dejavu sans mono", "medium", "m"),
            ("dejavu/DejaVuSansMono-Bold.ttf", "dejavu sans mono", "bold", "m"),
        ]
        if not all((root / name).is_file() for name, *_ in mappings):
            return
        folder.mkdir(parents=True, exist_ok=True)
        rows = []
        for name, family, weight, spacing in mappings:
            source = root / name
            link = folder / source.name
            if not link.exists():
                link.symlink_to(os.path.relpath(source, folder))
            rows.append(f"{source.name} -misc-{family}-{weight}-r-normal--0-0-0-0-{spacing}-0-iso10646-1")
        (folder / "fonts.dir").write_text(str(len(rows)) + "\n" + "\n".join(rows) + "\n")
        # The WSLg compositor sees the user distro mounted beneath /mnt/wslg/distro.
        directory = f"/mnt/wslg/distro{folder.resolve()}".encode()
        paths = (c.c_char_p * 2)(existing[0], directory)
        x11.XSetFontPath(display, paths, len(paths))
    finally:
        x11.XCloseDisplay(display)


def main():
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--page", choices=("Inference", "Pipeline", "Memory", "Learning", "Training", "Benchmarks", "Experiments"), default="Inference")
    reports = {
        "conditional": PLANNER_REPORT,
        "consolidation": SLEEP_REPORT,
        "next-concept": NOMINATION_REPORT,
        "fallback-phrases": PHRASE_REPORT,
        "direct-consolidation": DIRECT_REPORT,
        "portable-teachers": "2026-12-13-portable-teachers/desktop-study.json",
        "example-induction": "2026-12-13-example-induction/desktop-study.json",
        "topic-distillation": "2026-12-13-topic-distillation/desktop-study.json",
        "phase3-first32": "2026-12-13-phase3-first32/desktop-study.json",
        "event-scope": "2026-12-14-event-scope/desktop-study.json",
        "race-wording": "2026-12-14-race-wording/desktop-study.json",
        "event-reader-update": "2026-12-14-event-reader-update/desktop-study.json",
        "text-relations": "2026-12-14-text-relations/overview/desktop-study.json",
        "purchase-transfer": "2026-12-14-purchase-transfer/desktop-study.json",
        "purchase-timing": "2026-12-14-purchase-transfer/timing/desktop-study.json",
        "public-lessons": "2026-12-14-phase3-resumed/desktop-study.json",
        "purchase-relations": "2026-12-14-purchase-relations/desktop-study.json",
        "purchase-roles": "2026-12-13-purchase-roles/desktop-study.json",
        "unit-price-transfer": "2026-12-13-count-meaning/phase3/unit-price/desktop-study.json",
        "count-meaning": "2026-12-13-count-meaning/desktop-study.json",
        "count-scope": "2026-12-13-count-scope/desktop-study.json",
        "choice-role-teaching": "2026-12-13-choice-role-teaching/desktop-study.json",
        "scope-teaching": "2026-12-13-scope-teaching/desktop-study.json",
        "quantity-teaching": "2026-12-13-quantity-teaching/desktop-study.json",
        "quantity-automatic": "2026-12-13-quantity-teaching/empty/desktop-study.json",
        "corpus-preparation": "2026-12-13-phase3-corpus/desktop-study.json",
        "source-qualification": "2026-12-13-topic-distillation/phase2/fix/desktop-study.json",
    }
    parser.add_argument("--study", choices=reports, help="Open a recorded ANPM experiment")
    options = parser.parse_args()
    try:
        enable_wslg_fonts()
    except OSError:
        pass  # Tk can still use the fonts supplied by the display.
    root = tk.Tk(className="anpm-desktop")
    app = Desktop(root)
    if options.study:
        report = reports[options.study]
        app.open_study("Experiments", report)
        if options.study in ("quantity-teaching", "quantity-automatic"):
            root.title("ANPM · Learning numerical relationships")
        elif options.study == "race-wording":
            root.geometry("1280x800")
            root.title("ANPM · Race wording and evidence")
            app.research.select_section("Paired timings")
        elif options.study == "event-reader-update":
            root.geometry("1280x800")
            root.title("ANPM · Teaching an existing race reader")
            app.research.select_section("Paired timings")
        elif options.study == "event-scope":
            root.geometry("1280x800")
            root.title("ANPM · Race results and qualifying")
        elif options.study == "text-relations":
            root.title("ANPM · People and events in text")
        elif options.study in ("purchase-transfer", "public-lessons", "purchase-timing"):
            root.title("ANPM · Transfer and public lessons")
            if options.study == "purchase-timing":
                app.research.select_section("Paired timings")
        elif options.study == "purchase-relations":
            root.title("ANPM · Connecting purchase facts")
        elif options.study == "purchase-roles":
            root.title("ANPM · Learning purchase roles")
        elif options.study == "unit-price-transfer":
            root.title("ANPM · Unit-price teaching follow-up")
        elif options.study == "count-meaning":
            root.title("ANPM · Understanding counting instructions")
        elif options.study == "count-scope":
            root.title("ANPM · Learning when ordered counting applies")
        elif options.study == "choice-role-teaching":
            root.title("ANPM · Learning choices and positions")
        elif options.study == "scope-teaching":
            root.title("ANPM · Learning what a fraction applies to")
        elif options.study == "phase3-first32":
            root.title("ANPM · Phase 3 teaching experiments")
        if (app.research.current and app.research.current.inspection
                and app.research.current.folder == (app.research.archive / report).parent):
            app.research.select_section(app.research.current.inspection["title"])
    else:
        app.open_page(options.page)
    root.mainloop()


if __name__ == "__main__":
    main()
