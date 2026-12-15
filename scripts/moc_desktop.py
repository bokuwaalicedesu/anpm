"""Native request, route and pathway inspector for ANPM in WSLg."""

import datetime as dt
import json
import queue
from pathlib import Path
import threading
import tkinter as tk
from tkinter import ttk

import os
from uuid import uuid4
from moc_study_view import study_rows
from moc_attachment import PngAttachment
from moc_nomination_view import comparison_name
from moc_phrase_view import phrase_fields
from moc_plan_inspector import OVEN_EXAMPLE, OVEN_PHOTO, planner_step_fields, step_result
from desktop_sizes import format_size
from desktop_style import ANPM, BG, DARK, EDGE, FONT, INK, MONO, MUTED, NEURAL, PANEL
from desktop_style import card, duration, flat_button, label
from desktop_throughput import ThroughputMeter


class NativeConversation:
    """UI owner of opaque C++ state and of the current render dialog's parent."""
    def __init__(self):
        self.lock = threading.RLock()
        self.reset()

    def reset(self):
        with self.lock:
            self.state = {"id": uuid4().hex}

    @property
    def turn(self):
        return self.state.get("turn", 0)

    def scene_context(self):
        with self.lock:
            return self.state["id"], self.state.get("scene_run")

    def remember_render(self, context, folder):
        with self.lock:
            if self.scene_context() != context:
                return False
            self.state["scene_run"] = str(folder) if folder else None
            return True


def native_desktop_request(prompt, *, instant=None, default_zone="Asia/Tokyo", on_event=None,
                           save=True, admissions_path=None, desktop_clock=None, grounded=False,
                           image=None, general_max_tokens=None, scene_spec=None, conversation=None,
                           semantic_mode=None, semantic_model=None, offline=False, read_only=False,
                           history_path=None):
    """Marshal one desktop turn. All inference and history writes belong to libanpm_engine."""
    import ctypes as C
    import moc_native_engine as ffi
    from moc_admission import Admissions

    location = getattr(admissions_path, "path", admissions_path)
    if isinstance(prompt, str) and "\x00" in prompt:
        raise ValueError("A request cannot contain a NUL character")
    if not isinstance(prompt, str):
        raise TypeError("A text prompt is required")
    options = dict(default_zone=default_zone, save=save, grounded=grounded, offline=offline,
                   read_only=read_only, general_max_tokens=general_max_tokens, scene_spec=scene_spec,
                   image=str(image) if isinstance(image, os.PathLike) else image)
    for key, value in (("instant", instant), ("desktop_clock", desktop_clock),
                       ("semantic_mode", semantic_mode), ("semantic_model", semantic_model),
                       ("history_path", history_path)):
        if value is not None:
            options[key] = value.isoformat() if isinstance(value, dt.datetime) else str(value)
    if isinstance(admissions_path, Admissions):
        options["sqlite_path"] = str(location)
        location = None
    if conversation is not None:
        with conversation.lock:
            before = conversation.scene_context()
            options["conversation"] = conversation.state.copy()
    errors = []
    def emit(_ctx, raw):
        if not errors:
            try:
                on_event(json.loads(raw))
            except Exception as exc:
                errors.append(exc)  # ctypes callbacks cannot propagate exceptions through C++.

    callback = ffi.EVENT_CB_TYPE(emit) if on_event is not None else ffi.NULL_EVENT_CB
    result = C.c_void_p()
    rc = ffi.lib().anpm_engine_ask(os.fsencode(location) if location else None,
                                   prompt.encode("utf-8"), ffi.to_json_bytes(options),
                                   ffi.NULL_TEACHER_CB, None, callback, None, C.byref(result))
    if rc != 1:
        ffi.raise_engine()
    run = ffi.take_json(result)
    if conversation is not None and "conversation_state" in run:
        with conversation.lock:
            current = conversation.scene_context()
            if current[0] == before[0]:
                conversation.state = run["conversation_state"].copy()
                if current != before:
                    conversation.state["scene_run"] = current[1]
    if errors:
        raise errors[0]
    return run




FIXTURE = "2026-12-31T15:30:00+00:00"
CITIES = ("Tokyo", "Los Angeles")
FIXTURE_PROMPTS = tuple(f"Give me tomorrow’s weekday and ISO date in {city}." for city in CITIES)
REFERENCE_CAPTURE = (
    Path(__file__).resolve().parents[1] / "docs/experiments/2026-12-07-moc/transformer-reference.json"
)
EVIDENCE = ("Current request", "Reference capture · prefill", "Reference capture · decode")
from moc_numeric_desktop import AMOUNT_EXAMPLE, EXAMPLE as PAIRED_PERCENTAGES

PROMPT_EXAMPLES = {
    "Explain sky color": "Why is the sky blue?",
    "Compare sky color at noon and sunset": (
        "Explain why the sky looks blue at midday and why sunsets look red. "
        "Describe how the path of sunlight through the atmosphere changes."
    ),
    "Convert a temperature and explain": (
        "The dial reads 175 Celsius. Give the Fahrenheit equivalent and explain how you converted it."
    ),
    "Find the remaining volume": (
        "A tank held 125 litres and then lost 38 percent. Give the remaining volume and justify your arithmetic."
    ),
    "Build a matching interface": (
        "Build a small Plant Therapy page that matches a plant to a therapist. "
        "Include a form, the matching logic and a result view in a single HTML file."
    ),
    "Check a RAM upgrade": (
        "I have 64 GB of installed RAM. My total peak working set is 20 GB. Would adding RAM help?"
    ),
    "Build a goods-tax receipt app": (
        "Build a Python CLI for candle sales with a fictional 8.25% add-on tax. "
        "The user enters a unit price in cents and a quantity. Print tax then total. "
        "Round tax once on the line to the nearest cent, half up."
    ),
    "Trace starch digestion": "Explain how the starch in rice is digested and where the products are absorbed.",
    "Two independent percentage calculations": PAIRED_PERCENTAGES,
    "Share the change amount between two questions": AMOUNT_EXAMPLE,
}
from moc_request_map import GUIDE, draw_explanation, draw_map, observed, update_live_explanation

GOLD = "#955518"
WARN = "#913c28"
PRIMITIVES = {
    "local_date": "Local date",
    "explicit_date": "Explicit date",
    "shift_days": "Shift calendar days",
    "weekday_iso": "Weekday + ISO",
    "iso": "ISO date",
    "scale_to_fahrenheit": "Scale by 9/5",
    "add_fahrenheit_offset": "Add 32",
    "remove_fahrenheit_offset": "Subtract 32",
    "scale_to_celsius": "Scale by 5/9",
    "render_conversion_work": "Explain the result",
    "render_temperature": "Format the result",
    "percent_to_fraction": "Rate as a fraction",
    "multiply_base": "Calculate change",
    "subtract_change": "Subtract the loss",
    "add_change": "Add the gain",
    "render_quantity_work": "Explain the result",
}
PHASES = {
    "normalize": "Normalize prompt",
    "route": "Recognize context",
    "bind": "Bind arguments",
    "plan": "Compose pathways",
    "finish": "Return answer",
    "abstain": "Abstain",
    "phrase_learning": "Learned comparison phrase",
}
ROUTES = {"moc": "ANPM composition", "inkling": "Inkling 2 Mini", "error": "Request error", "hybrid": "ANPM + Inkling"}
ADMISSION_LABELS = {
    "subtasks": "Per-clause decision",
    "hit": "Pathway already admitted",
    "admitted": "Pathway admitted for future requests",
    "rejected": "Procedure withheld",
    "unrecognized": "No eligible procedure",
    "unavailable": "Admission unavailable",
}



def shown(value):
    if value is None:
        return "Unavailable"
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, indent=2)
    if isinstance(value, list):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def learning_status(run):
    """Explain the recorded admission separately from the teacher's visible result."""
    decision = run.get("admission") or {}
    outcome = decision.get("decision")
    native = run.get("native") or {}
    reason = decision.get("reason") or run.get("reason")
    if outcome == "rejected":
        return "Lesson withheld · " + (reason or "Verification did not pass.")
    if outcome == "unrecognized" and run.get("route") == "inkling":
        if native.get("finish_reason") == "limit" and not native.get("answer"):
            return "No lesson · Inkling reached its token limit before returning a visible answer. The router also found no eligible procedure."
        return "No lesson · The router found no eligible procedure to validate from this answer." + (" " + reason if reason else "")
    if outcome == "admitted":
        return "Learned · The validated pathway is available to later requests."
    return "Procedure check · " + reason if reason else ""


def stage_label(stage):
    name = stage.get("name", "")
    return stage.get("label") or PHASES.get(name, PRIMITIVES.get(name, name))


def duration_us(value):
    return "—" if value is None else duration(value / 1000)


def plan_details(run):
    for stage in run.get("stages", []):
        if stage.get("name") == "plan":
            return stage.get("details", {})
    return {}


def skill_label(run):
    domain = run.get("skill") or ((run.get("admission") or {}).get("contract") or {}).get("domain")
    return {"temperature_conversion": "temperature skill", "percentage_change": "percentage-change skill"}.get(
        domain, "supplied skill")


def normalized_junctions(raw):
    return {(a, b) for a, b in raw if isinstance(a, str) and isinstance(b, str)}


def answer_text(run, live):
    if not run:
        return ""
    if run.get("answer"):
        return str(run["answer"])
    if live:
        return "Processing…"
    if (run.get("native") or {}).get("finish_reason") == "limit":
        return "Inkling reached the token limit before producing visible text."
    if run.get("route") == "error":
        return "The fallback request failed."
    return "No visible answer returned."


class CompositionView:
    def __init__(
        self, page, *, client=None, history=None, layer_loader=None, reference_path=REFERENCE_CAPTURE, read_phrase_receipt=None,
        scene_store=None, scene_run_root=None, open_scene_graph=None
    ):
        if history is None:
            from moc_client import load_moc_runs
            history = load_moc_runs
        client = client or native_desktop_request
        self.native_client = getattr(client, "func", client) is native_desktop_request
        self.page = page
        self.client = client
        if self.native_client:
            self.conversation = NativeConversation()
        else:
            # Injected clients retain their own test and archive protocol.
            from moc_conversation import InventoryConversation
            self.conversation = InventoryConversation()
        self.conversation_on = tk.BooleanVar(page, value=True)
        self.history = history
        self.open_scene_graph = open_scene_graph
        self.scene_store = scene_store
        self.scene_run_root = scene_run_root
        self.scene_dialog = None
        self.read_phrase_receipt = read_phrase_receipt
        self.records = []
        self.active = None
        self.stages = []
        self.selected = None
        self.inspect_mode = "stages"
        self.layer_loader = layer_loader
        self.layer_map = None
        self.study_items = []
        self.study_index = 0
        self.visit_index = 0
        self.reference_path = Path(reference_path)
        self.reference = None
        self.reference_stamp = None
        self.reference_error = ""
        self.events = queue.Queue()
        self.busy = False
        self.timer = None
        self.raw = tk.BooleanVar(page, value=False)
        self.last_pair = {}
        self.follow_stages = True
        page.columnconfigure(0, weight=1)
        page.rowconfigure(5, weight=1)

        form = card(page)
        form.grid(row=0, column=0, sticky="ew", padx=15, pady=(11, 7))
        form.columnconfigure(1, weight=1)
        label(form, "Request", bold=True, size=12).grid(row=0, column=0, padx=(13, 10), pady=(12, 0), sticky="nw")
        self.entry = tk.Text(form, height=3, width=25, wrap="word", undo=True, bg="#f8faf7", fg=INK,
                             bd=0, highlightthickness=1, highlightbackground=EDGE, highlightcolor=ANPM,
                             padx=9, pady=5, font=(FONT, 12))
        self.entry.grid(row=0, column=1, sticky="nsew", pady=(9, 6))
        self.entry.bind("<Control-Return>", self.run_shortcut)
        self.entry.bind("<Control-KP_Enter>", self.run_shortcut)
        self.ask = flat_button(form, "Run prompt", lambda: self.submit(False), True)
        self.ask.grid(row=0, column=2, sticky="n", padx=(10, 12), pady=9)
        actions = tk.Frame(form, bg=PANEL)
        actions.grid(row=1, column=1, columnspan=2, sticky="ew", pady=(0, 8))
        self.examples = tk.Menubutton(actions, text="Examples  ▾", bg="#e6ede6", fg=INK, relief="flat",
                                      bd=0, font=(FONT, 10, "bold"), padx=9, pady=3, cursor="hand2")
        self.examples.pack(side="left")
        self.example_menu = tk.Menu(self.examples, tearoff=False)
        self.examples.configure(menu=self.example_menu)
        for title, text in PROMPT_EXAMPLES.items():
            self.example_menu.add_command(label=title, command=lambda value=text: self.new_request(value))
        self.example_menu.add_command(label="Oven photo and conditional oats subtotal", command=self.open_conditional)
        self.example_menu.add_command(label="Oven and oats with “falls below”", command=lambda: self.open_conditional(
            "Read the oven temperature in Fahrenheit. If the reading falls below 405 °F, I need 2 bags of oats. "
            "Otherwise I need 5. At $6.09 per bag, what is the temperature, bag count and subtotal?"))
        self.example_menu.add_separator()
        self.example_menu.add_command(label="Calendar comparison…", command=self.open_fixture)
        self.clear = tk.Button(actions, text="New request", command=self.new_request, relief="flat",
                               bg=PANEL, fg=MUTED, bd=0, font=(FONT, 10), padx=9, cursor="hand2")
        self.clear.pack(side="left", padx=(5,0))
        self.attachment = PngAttachment(actions)
        self.attachment.pack(side="left", padx=8)
        self.render_image = flat_button(actions, "Render image…", self.open_scene)
        self.render_image.pack(side="left")
        self.conversation_switch = tk.Checkbutton(actions, text="Conversation", variable=self.conversation_on,
            command=self.toggle_conversation, bg=PANEL, activebackground=PANEL, fg=INK, font=(FONT, 10))
        self.conversation_switch.pack(side="left", padx=(6,0))
        self.new_chat = flat_button(actions, "New conversation", self.reset_conversation)
        label(actions, "Ctrl+Enter to run", color=MUTED, size=9).pack(side="right", padx=12)

        history_bar = tk.Frame(page, bg=BG)
        history_bar.grid(row=1, column=0, sticky="ew", padx=16)
        history_bar.columnconfigure(1, weight=1)
        label(history_bar, "Trace", bg=BG, bold=True).grid(row=0, column=0, padx=(0, 8))
        self.traces = ttk.Combobox(history_bar, state="readonly", width=36, font=(FONT, 10))
        self.traces.grid(row=0, column=1, sticky="ew")
        self.traces.bind("<<ComboboxSelected>>", self.pick_run)
        mode = os.environ.get("ANPM_SEMANTIC_MODE", "assist")
        self.semantic_mode = tk.StringVar(page, value=mode)
        if self.native_client:
            label(history_bar, "V2 reader", bg=BG, color=MUTED, size=10).grid(
                row=0, column=3, padx=(12, 5))
            self.semantic_switch = ttk.Combobox(
                history_bar, textvariable=self.semantic_mode, values=("off", "shadow", "assist"),
                width=7, state="readonly", font=(FONT, 10))
            self.semantic_switch.grid(row=0, column=4)
            self.semantic_switch.bind("<<ComboboxSelected>>", self.explain_semantic_mode)
        self.fixture_tools = tk.Frame(history_bar, bg=BG)
        self.fixture_tools.grid(row=0, column=2, padx=(12, 0))
        label(self.fixture_tools, "Fixed-clock comparison", bg=BG, color=MUTED, size=10).grid(row=0, column=0)
        self.compare = flat_button(self.fixture_tools, "Run pair", lambda: self.submit(True))
        self.compare.grid(row=0, column=1, padx=5)
        self.fixture_tools.grid_remove()
        self.city_buttons = {}
        for idx, city in enumerate(CITIES):
            b = tk.Button(
                self.fixture_tools,
                text=city,
                relief="flat",
                font=(FONT, 10, "bold"),
                bg="#dce7da",
                fg=DARK,
                cursor="hand2",
                padx=8,
                pady=2,
                command=lambda key=city: self.pick_city(key),
            )
            b.grid(row=0, column=idx + 2, padx=(0, 3))
            self.city_buttons[city] = b

        self.throughput = ThroughputMeter(page)
        self.throughput.frame.grid(row=2, column=0, sticky="ew", padx=15, pady=(6, 5))

        self.summary = summary = tk.Frame(page, bg=DARK, padx=15, pady=8)
        summary.grid(row=3, column=0, sticky="ew", padx=15, pady=(0, 7))
        summary.columnconfigure(0, weight=1)
        self.route = label(summary, "Pathway composition", bg=DARK, color="#c5e0aa", bold=True, size=11)
        self.route.grid(row=0, column=0, sticky="w")
        self.latency = label(summary, "", bg=DARK, color="white", mono=True, bold=True, size=14)
        self.latency.grid(row=0, column=1, sticky="ne")
        label(summary, "Request latency", bg=DARK, color="#d1e3d9", size=9).grid(
            row=1, column=1, sticky="ne"
        )
        self.answer = tk.Text(
            summary,
            height=2,
            width=14,
            bg=DARK,
            fg="white",
            font=(FONT, 14, "bold"),
            relief="flat",
            wrap="word",
            insertwidth=0,
            highlightthickness=0,
        )
        self.answer.grid(row=1, column=0, sticky="ew", padx=(0, 10))
        self.answer.configure(state="disabled")
        self.expand = tk.Button(summary, text="Full response  ↗", command=self.show_full_response,
                                bg=DARK, fg="white", activebackground=DARK, activeforeground="white",
                                bd=0, font=(FONT, 10, "bold"), cursor="hand2", padx=3)
        self.expand.grid(row=2, column=1, sticky="e")
        self.metric = label(summary, "", bg=DARK, color="#d1e3d9", size=10)
        self.metric.grid(row=2, column=0, sticky="ew")

        graph = card(page)
        graph.grid(row=4, column=0, sticky="ew", padx=15, pady=(0, 7))
        graph.columnconfigure(0, weight=1)
        gh = tk.Frame(graph, bg=PANEL)
        gh.grid(row=0, column=0, sticky="ew", padx=12, pady=(5, 2))
        self.map_mode = tk.StringVar(page, value="Pipeline")
        self.map_switch = ttk.Combobox(gh, state="readonly", width=14, textvariable=self.map_mode,
                                       values=("Pipeline", "Trace detail"))
        self.map_switch.pack(side="right")
        self.map_switch.bind("<<ComboboxSelected>>", lambda _: self.draw())
        self.map_title = label(gh, "Request pipeline", bold=True, size=12)
        self.map_title.pack(side="left")
        self.map_key = label(gh, "", color=MUTED, size=10)
        self.map_key.pack(side="left", padx=10)
        self.graph_title = label(gh, "Trace detail", bold=True, size=12)
        self.junction = label(gh, "", color=GOLD, bold=True, size=10)
        self.flow = tk.Canvas(graph, height=200, bg="#f9fbf8", highlightthickness=0)
        self.flow.grid(row=1, column=0, sticky="ew")
        self.flow.bind("<Configure>", lambda _: self.draw_flow())
        self.graph = tk.Canvas(graph, height=100, bg="#f5f8f1", highlightthickness=0)
        self.graph.bind("<Configure>", lambda _e: self.draw())

        split = tk.PanedWindow(
            page, orient="horizontal", sashwidth=6, bg=BG, bd=0, relief="flat", showhandle=False
        )
        split.grid(row=5, column=0, sticky="nsew", padx=15)
        steps = card(split)
        steps.columnconfigure(0, weight=1)
        steps.rowconfigure(1, weight=1)
        split.add(steps, minsize=340, width=410, stretch="never")
        stage_tabs = tk.Frame(steps, bg=PANEL)
        stage_tabs.grid(row=0, column=0, columnspan=2, sticky="ew", padx=6, pady=5)
        self.inspect_buttons = {}
        for key, title in (
            ("stages", "Execution stages"),
            ("visits", "Transformer visits"),
            ("study", "Archived study"),
        ):
            button = tk.Button(
                stage_tabs,
                text=title,
                font=(FONT, 10, "bold"),
                cursor="hand2",
                padx=8,
                pady=3,
                relief="flat",
                bd=0,
                activebackground="#d3e7d2",
                command=lambda k=key: self.set_inspect_mode(k),
            )
            button.pack(side="left", padx=(0, 4))
            self.inspect_buttons[key] = button
        self.tree = ttk.Treeview(
            steps, columns=("status", "time"), show="tree headings", selectmode="browse", height=8
        )
        self.tree.heading("#0", text="Stage", anchor="w")
        self.tree.heading("status", text="Status", anchor="w")
        self.tree.heading("time", text="Time", anchor="e")
        self.tree.column("#0", width=166, minwidth=105, anchor="w")
        self.tree.column("status", width=76, minwidth=55, stretch=False)
        self.tree.column("time", width=80, minwidth=57, anchor="e", stretch=False)
        self.tree.grid(row=1, column=0, sticky="nsew", padx=(5, 0), pady=(0, 5))
        self.tree.tag_configure("unobserved", foreground=MUTED)
        self.tree.tag_configure("skipped", foreground=MUTED)
        self.tree.tag_configure("error", foreground=WARN)
        self.tree.tag_configure("new", foreground=GOLD)
        self.tree.bind("<<TreeviewSelect>>", self.pick_stage)
        rail = ttk.Scrollbar(steps, orient="vertical", command=self.tree.yview)
        rail.grid(row=1, column=1, sticky="ns", pady=(0, 5))
        self.tree.configure(yscrollcommand=rail.set)

        inspector = card(split)
        split.add(inspector, minsize=280, stretch="always")
        inspector.rowconfigure(2, weight=1)
        inspector.columnconfigure(0, weight=1)
        ih = tk.Frame(inspector, bg=PANEL)
        ih.grid(row=0, column=0, sticky="ew", padx=12, pady=4)
        self.inspector_title = label(ih, "Stage inspector", bold=True, size=13)
        self.inspector_title.pack(side="left")
        self.raw_toggle = tk.Checkbutton(
            ih,
            text="Raw fields",
            variable=self.raw,
            command=self.show_stage,
            bg=PANEL,
            fg=MUTED,
            activebackground=PANEL,
            font=(FONT, 10),
        )
        self.evidence = ttk.Combobox(ih, state="readonly", width=24, font=(FONT, 10), values=EVIDENCE)
        self.evidence.current(0)
        self.evidence.bind("<<ComboboxSelected>>", lambda _e: self.show_visit())
        self.signal = tk.Canvas(inspector, height=78, bg="#f2f6fa", bd=0, highlightthickness=0)
        self.signal.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10)
        self.signal.grid_remove()
        self.signal.bind("<Configure>", lambda _e: self.draw_signal())
        self.detail = tk.Text(
            inspector,
            bg=PANEL,
            fg=INK,
            relief="flat",
            width=20,
            height=6,
            padx=12,
            pady=5,
            wrap="word",
            highlightthickness=0,
            font=(FONT, 10),
        )
        self.detail.grid(row=2, column=0, sticky="nsew", pady=(0, 5))
        bar = ttk.Scrollbar(inspector, orient="vertical", command=self.detail.yview)
        bar.grid(row=2, column=1, sticky="ns", pady=(0, 5))
        self.detail.configure(yscrollcommand=bar.set, state="disabled")
        self.detail.tag_configure("key", foreground=MUTED, font=(FONT, 10, "bold"), spacing1=3)
        self.detail.tag_configure("value", foreground=INK, font=(MONO, 10), spacing3=3)
        self.detail.tag_configure("note", foreground=INK, font=(FONT, 11), spacing3=4)
        self.status = label(page, "", color=MUTED, bg=BG, size=10)
        self.status.grid(row=6, column=0, sticky="ew", padx=16, pady=(3, 5))
        try:
            self.records = list(self.history())
        except (OSError, ValueError) as exc:
            self.status.configure(text=f"Could not read saved composition traces · {exc}", fg=WARN)
        self.refresh_history()
        self.set_inspect_mode("stages")
        self.new_request()
        self.toggle_conversation()

    def explain_semantic_mode(self, _event=None):
        self.status.configure(fg=MUTED, text={
            "off": "Semantic reader off. Use the existing ANPM engine.",
            "shadow": "Shadow compares a semantic plan in the trace. The original engine answers.",
            "assist": "Assist can answer or ask for clarification when the semantic checks pass.",
        }[self.semantic_mode.get()])


    def set_prompt(self, text):
        self.entry.delete("1.0", "end")
        self.entry.insert("1.0", text)

    def toggle_conversation(self):
        active = self.conversation_on.get()
        self.clear.configure(text="Next turn" if active else "New request")
        if active:
            self.new_chat.pack(side="left", padx=4)
            self.status.configure(text="Conversation on. Follow-up turns can use verified item counts.", fg=MUTED)
        else:
            self.new_chat.pack_forget()
            self.status.configure(text="Single request mode.", fg=MUTED)

    def reset_conversation(self):
        if not self.busy:
            self.conversation.reset()
            self.new_request()
            self.status.configure(text="New conversation. ANPM can use all previously learned pathways.", fg=MUTED)

    def new_request(self, text=""):
        if self.busy:
            return
        self.set_prompt(text)
        self.attachment.clear()
        self.map_mode.set("Pipeline")
        self.traces.set("")
        self.fixture_tools.grid_remove()
        status = ("Next conversation turn. Earlier verified counts are available." if self.conversation_on.get() else
                  "New requests use the persistent ANPM. View its learned pathways in Memory.")
        self.status.configure(text=status, fg=MUTED)
        self.active = None
        self.set_inspect_mode("stages")
        self.entry.focus_set()

    def open_conditional(self, prompt=OVEN_EXAMPLE):
        if not self.busy:
            self.new_request(prompt)
            self.attachment.set_path(OVEN_PHOTO)

    def open_fixture(self):
        self.new_request(FIXTURE_PROMPTS[0])
        self.fixture_tools.grid()

    def run_shortcut(self, _event=None):
        self.submit(False)
        return "break"

    def show_full_response(self):
        text = (self.active or {}).get("answer")
        if not text:
            return
        top = tk.Toplevel(self.page)
        top.title("ANPM · Response")
        top.geometry("800x565")
        top.transient(self.page.winfo_toplevel())
        top.rowconfigure(0, weight=1)
        top.columnconfigure(0, weight=1)
        answer = tk.Text(top, font=(FONT, 12), wrap="word", padx=18, pady=14,
                         bg=PANEL, fg=INK, bd=0)
        answer.grid(row=0, column=0, sticky="nsew")
        answer.insert("1.0", str(text))
        answer.configure(state="disabled")
        scroll = ttk.Scrollbar(top, orient="vertical", command=answer.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        answer.configure(yscrollcommand=scroll.set)
        top.bind("<Escape>", lambda _e: top.destroy())
        app = self.active.get("goods_app") or {}
        if self.active.get("route") == "moc" and isinstance(app.get("source"), str):
            from tkinter import filedialog, messagebox
            def save_program():
                path = filedialog.asksaveasfilename(parent=top, title="Save generated Python app",
                    initialfile=Path(app.get("filename") or "receipt.py").name,
                    defaultextension=".py", filetypes=[("Python program","*.py")])
                if path:
                    try:
                        Path(path).write_text(app["source"],encoding="utf-8")
                    except OSError as exc:
                        messagebox.showerror("Could not save Python app",str(exc),parent=top)
            ttk.Button(top,text="Save Python app…",command=save_program).grid(row=1,column=0,sticky="w",padx=12,pady=6)
        return top

    def open_scene(self):
        from moc_scene_desktop import SceneDialog
        if self.scene_dialog is None or not self.scene_dialog.window.winfo_exists():
            self.scene_dialog = SceneDialog(self.page, self.entry.get("1.0", "end-1c"),
                                           store=self.scene_store, run_root=self.scene_run_root,
                                           open_graph=self.open_scene_graph,
                                           conversation=lambda: self.conversation if self.conversation_on.get() else None)
        else:
            self.scene_dialog.window.deiconify()
            self.scene_dialog.window.lift()
        return self.scene_dialog

    def close(self):
        if self.scene_dialog is not None and self.scene_dialog.window.winfo_exists():
            self.scene_dialog.close()
        self.throughput.close()
        if self.timer is not None:
            self.page.after_cancel(self.timer)
            self.timer = None

    def refresh_history(self):
        values = []
        for r in reversed(self.records):
            stamp = str(r.get("created_at") or "").replace("T", " ")[:19]
            values.append(
                f"{stamp}   {self.route_label(r)}   ·   {' '.join(r.get('prompt', '').split())[:110]}"
            )
        self.traces.configure(values=values)
        self.last_pair = {}
        # Recover only an actual consecutive comparison at the declared fixture instant.
        for first, second in zip(self.records, self.records[1:]):
            if (first.get("prompt"), second.get("prompt")) == FIXTURE_PROMPTS and all(
                self.is_fixture(r) and r.get("admission") for r in (first, second)
            ):
                self.last_pair = dict(zip(CITIES, (first, second)))
        for city, button in self.city_buttons.items():
            observed = self.last_pair.get(city)
            answer = str((observed or {}).get("answer") or "")
            date = answer.rsplit(" ", 1)[-1] if answer else ""
            text = f"{city}  ·  {date}" if len(date) == 10 else city
            button.configure(state="normal" if observed else "disabled", text=text)

    @staticmethod
    def is_fixture(run):
        stamp = run.get("instant")
        try:
            return dt.datetime.fromisoformat(
                str(stamp).replace("Z", "+00:00")
            ) == dt.datetime.fromisoformat(FIXTURE)
        except ValueError:
            return False

    def pick_run(self, _event=None):
        ix = self.traces.current()
        if 0 <= ix < len(self.records):
            self.inspect_saved(self.records[-ix - 1])

    def pick_city(self, city):
        if city in self.last_pair:
            self.inspect_saved(self.last_pair[city])

    def inspect_saved(self, run):
        if run and run.get("prompt"):
            self.set_prompt(run["prompt"])
        self.display(run)

    @staticmethod
    def route_label(run):
        provider = run.get("teacher_provider")
        if run.get("route") in ("inkling", "teacher", "hybrid") and provider and provider != "Inkling 2 Mini":
            return f"ANPM + {provider}" if run["route"]=="hybrid" else str(provider)
        if run.get("route") == "inkling" and run.get("negative_lesson"):
            return "Inkling · clarification " + run["negative_lesson"]["decision"]
        if run.get("execution_route"):
            return run["execution_route"].replace(" → ", " -> ")
        route = ROUTES.get(run.get("route"), "Routing request")
        if not run.get("admission") and not run.get("_running"):
            return "Archived · " + route
        return route

    def set_answer(self, value):
        self.answer.configure(state="normal")
        self.answer.delete("1.0", "end")
        self.answer.insert("1.0", value)
        self.answer.configure(state="disabled")

    def display(self, run, *, live=False):
        self.active = run
        self.throughput.present(run, live)
        stages = list((run or {}).get("stages") or [])
        old_selection = self.selected if live and not self.follow_stages else None
        self.stages = stages
        if run and not live:
            for i, known in enumerate(reversed(self.records)):
                if run.get("id") == known.get("id"):
                    self.traces.current(i)
                    break
        route_text = self.route_label(run) if run else "Pathway composition"
        decision = ((run or {}).get("admission") or {}).get("decision")
        if live and (run or {}).get("_verifying_transfer"):
            route_text = "Teacher answered · verifying transfer"
        elif live and (run or {}).get("_teacher_clause"):
            route_text = f"Clause {run['_teacher_clause']} · waiting for Inkling"
        elif live and (run or {}).get("route") == "inkling":
            route_text = "Waiting for Inkling 2 Mini"
        elif (run or {}).get("planner") and run.get("execution_route"):
            publication = run["planner"].get("dendrite_publication")
            if publication == "qualified":
                route_text += "    ·    Subtotal dendrite qualified"
            elif run["planner"].get("dendrite_hits"):
                route_text += "    ·    Reused subtotal dendrite"
        elif decision in ADMISSION_LABELS and not (run or {}).get("negative_lesson"):
            route_text += "    ·    " + ADMISSION_LABELS[decision]
        semantic = (run or {}).get("semantic") or {}
        if semantic:
            route_text += f"    ·    Semantic {semantic.get('mode')} · {semantic.get('decision')}"
        self.route.configure(text=route_text)
        self.set_answer(answer_text(run, live))
        elapsed = (run or {}).get("elapsed_ms")
        self.latency.configure(text=duration(elapsed) if elapsed is not None else "")
        if run:
            self.summary.grid()
            rows = [run.get(k) for k in ("prompt_rows", "decode_rows")]
            positions = "   ·   Inkling positions  %s prompt / %s decode" % tuple(rows) if None not in rows else ""
            qualification = run.get("qualification") or {}
            if qualification.get("teacher_calls"):
                positions += (f"   ·   Qualification  {qualification['prompt_positions']} prompt / "
                              f"{qualification['decode_positions']} decode")
            chat = run.get("conversation")
            context = f'   ·   Conversation turn {chat["turn"]}' if chat else ""
            if run.get("teacher_provider") and run["teacher_provider"] != "Inkling 2 Mini":
                positions = positions.replace("Inkling positions", str(run["teacher_provider"])+" positions")
            self.metric.configure(text=f"{len(stages)} recorded stages{positions}{context}")
            if run.get("answer"):
                self.expand.grid()
            else:
                self.expand.grid_remove()
            if not live:
                reason = run.get("reason")
                self.status.configure(text=learning_status(run),
                                      fg=WARN if run.get("route") == "error" else ANPM if reason and run.get("route") in ("moc", "hybrid") else MUTED)
        else:
            self.summary.grid_remove()
        if self.inspect_mode == "study":
            self.selected = None
            self.show_study()
            self.draw()
            return
        if self.inspect_mode == "visits":
            self.selected = None
            self.show_visit()
            self.draw()
            return
        self.tree.delete(*self.tree.get_children())
        self.tree.configure(displaycolumns=("status", "time") if run else ("status",))
        self.inspect_buttons["stages"].configure(text="Execution stages" if run else "Architecture")
        if not run:
            self.raw_toggle.pack_forget()
            self.tree.heading("#0", text="Component")
            self.tree.heading("status", text="Role")
            for key, (title, role, _, _) in GUIDE.items():
                self.tree.insert("", "end", iid="guide_" + key, text=" " + title, values=(role,))
            self.jump_name("admission")
            self.draw()
            return
        self.raw_toggle.pack(side="right")
        self.tree.heading("#0", text="Stage")
        self.tree.heading("status", text="Status")
        for i, stage in enumerate(stages):
            status = stage.get("status", "")
            self.tree.insert(
                "",
                "end",
                iid=str(i),
                text=" " + stage_label(stage),
                values=(
                    {"ok": "Executed", "abstain": "Abstained"}.get(status, str(status).capitalize()),
                    duration_us(stage.get("elapsed_us")),
                ),
                tags=(status,),
            )
        select = old_selection
        if select is None and stages:
            if live:
                select = len(stages) - 1
            else:
                primary = "task_facets" if decision == "unrecognized" and any(
                    s.get("name") == "task_facets" for s in stages) else "admission"
                if any(s.get("name") == "semantic" for s in stages):
                    primary = "semantic"
                select = next((i for i in reversed(range(len(stages))) if stages[i].get("name") == primary), None)
                if select is None:
                    select = next((i for i, s in enumerate(stages) if s.get("name") == "plan"), 0)
        self.selected = None
        if select is not None and 0 <= select < len(stages):
            self.go_stage(select, user=False)
        else:
            self.show_stage()
        self.draw()

    def go_stage(self, index, *, user=True):
        if not 0 <= index < len(self.stages):
            return
        if user:
            self.follow_stages = False
        self.selected = index
        self.tree.selection_set(str(index))
        self.tree.focus(str(index))
        self.tree.see(str(index))
        self.show_stage()
        self.draw()

    def set_inspect_mode(self, mode):
        self.inspect_mode = mode
        if mode != "stages":
            self.raw_toggle.pack(side="right")
        self.tree.configure(displaycolumns=("status", "time"))
        for key, b in self.inspect_buttons.items():
            b.configure(bg=DARK if key == mode else "#e6ede6", fg="white" if key == mode else INK)
        if mode == "study":
            self.evidence.pack_forget()
            self.signal.grid_remove()
            self.tree.heading("#0", text="Benchmark")
            self.tree.heading("status", text="Result")
            self.tree.heading("time", text="Cases")
            self.tree.delete(*self.tree.get_children())
            try:
                self.study_items = study_rows(REFERENCE_CAPTURE.parent)
                self.study_error = None
            except (OSError, KeyError, ValueError) as exc:
                self.study_items = []
                self.study_error = str(exc)
            for i, item in enumerate(self.study_items):
                self.tree.insert(
                    "", "end", iid=f"study{i}", text="  " + item["title"], values=(item["score"], item["n"])
                )
            if self.study_items:
                self.tree.selection_set(f"study{self.study_index}")
            self.show_study()
            return
        self.tree.heading("#0", text="Visit / block" if mode == "visits" else "Stage")
        self.tree.heading("status", text="Pass" if mode == "visits" else "Status")
        self.tree.heading("time", text="Attention" if mode == "visits" else "Time")
        if mode == "stages":
            self.evidence.pack_forget()
            self.signal.grid_remove()
            self.display(self.active, live=bool((self.active or {}).get("_running")))
            return
        self.evidence.pack(side="right", padx=6)
        if self.layer_map is None:
            try:
                if self.layer_loader is None:
                    from moc_model_layers import load_layer_map

                    self.layer_loader = load_layer_map
                self.layer_map = self.layer_loader()
            except (ImportError, OSError, ValueError, KeyError, RuntimeError) as exc:
                self.layer_map = {"visits": [], "error": str(exc)}
        self.tree.delete(*self.tree.get_children())
        visits = self.layer_map.get("visits", [])
        for i, visit in enumerate(visits):
            self.tree.insert(
                "",
                "end",
                iid=f"visit{i}",
                text=f"  Visit {visit['visit']}  /  block {visit['block']}",
                values=(visit.get("pass_name", "—"), str(visit.get("attention", "—")).split()[0]),
            )
        if visits:
            item = f"visit{self.visit_index}"
            self.tree.selection_set(item)
            self.tree.see(item)
        self.show_visit()

    def show_study(self):
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        if not self.study_items:
            self.inspector_title.configure(text="Study results")
            self.field("Evidence unavailable", self.study_error, prose=True)
        else:
            item = self.study_items[self.study_index]
            self.inspector_title.configure(text=item["title"])
            self.field("Archived experiment", f"2026-12-07  ·  {item['source']}", prose=True)
            if self.raw.get():
                self.detail.insert("end", shown(item["raw"]), "value")
            else:
                for key, value in item["fields"]:
                    self.field(key, value, prose=isinstance(value, str))
        self.detail.configure(state="disabled")
        self.detail.yview_moveto(0)

    def reference_phase(self):
        return {1: "prefill", 2: "decode"}.get(self.evidence.current())

    def read_reference(self):
        try:
            stamp = self.reference_path.stat().st_mtime_ns
            if self.reference_stamp != stamp:
                with self.reference_path.open(encoding="utf-8") as source:
                    self.reference = json.load(source)
                self.reference_stamp = stamp
            self.reference_error = ""
        except (ValueError, OSError) as exc:
            self.reference = None
            self.reference_error = str(exc)
        return self.reference or {}

    def choose_visit(self, index):
        visits = (self.layer_map or {}).get("visits", [])
        if 0 <= index < len(visits):
            item = f"visit{index}"
            self.visit_index = index
            self.tree.selection_set(item)
            self.tree.focus(item)
            self.tree.see(item)
            self.show_visit()

    def draw_signal(self):
        c = self.signal
        c.delete("all")
        phase = self.reference_phase()
        if not self.reference or not phase:
            return
        rows = (self.reference.get(phase) or {}).get("visits", [])
        visits = (self.layer_map or {}).get("visits", [])
        n = len(visits)
        values = {
            r["visit"]: r["activation"]["rms"]
            for r in rows
            if r.get("activation", {}).get("observed")
            and isinstance(r["activation"].get("rms"), (float, int))
        }
        width = c.winfo_width()
        if not n or not values or width < 30:
            return
        maximum = max(values.values()) or 1
        c.create_text(
            8,
            10,
            text=f"Reference activation RMS across visits   ·   {phase}   ·   max {maximum:.4g}",
            anchor="w",
            font=(FONT, 9, "bold"),
            fill=NEURAL,
        )
        for i in range(n):
            step = (width - 18) / n
            x = 9 + (i + 0.5) * step
            value = values.get(i)
            h = max(1, 35 * value / maximum) if value is not None else 1
            fill = DARK if i == self.visit_index else NEURAL if value is not None else EDGE
            tag = f"meter{i}"
            c.create_rectangle(
                x - step * 0.38, 57 - h, x + step * 0.38, 57, fill=fill, outline=fill, tags=tag
            )
            c.create_rectangle(x - step * 0.48, 19, x + step * 0.48, 57, fill="", outline="", tags=tag)
            c.tag_bind(tag, "<Button-1>", lambda _e, index=i: self.choose_visit(index))
            if i in (0, n - 1, self.visit_index):
                c.create_text(x, 68, text=str(visits[i]["visit"]), fill=fill, font=(MONO, 8, "bold"))

    def reference_fields(self, visit, phase):
        ref = self.read_reference()
        if not ref:
            self.field(
                "Capture unavailable",
                self.reference_error or "The reference capture has not been recorded.",
                prose=True,
            )
            self.signal.grid_remove()
            return
        capture = ref.get(phase) or {}
        ix = visit["visit"] - 1
        match = next(
            (
                r
                for r in capture.get("visits", [])
                if r.get("visit") == ix and r.get("physical_layer") == visit["block"]
            ),
            None,
        )
        if self.raw.get():
            self.field(
                "Independent Inkling reference",
                {
                    k: ref[k]
                    for k in ("label", "source_request_id", "source_prompt", "model_name", "engine_commit")
                    if k in ref
                },
            )
            self.field(phase, {k: v for k, v in capture.items() if k != "visits"})
            self.field("Captured visit", match)
        else:
            self.field(
                "Independent reference request",
                ref.get("source_prompt") or ref.get("label") or ref.get("source_request_id"),
                prose=True,
            )
            self.field(
                "Measurement scope",
                f"{phase.capitalize()} · token ID {capture.get('token_id', '—')} at position {capture.get('position', '—')}. This capture belongs to its own ordinary Inkling run.",
                prose=True,
            )
            if match is None:
                self.field(
                    "Visit unavailable",
                    "No matching physical block and logical visit for this capture.",
                    prose=True,
                )
            else:
                act, experts = match.get("activation") or {}, match.get("experts") or {}
                if act.get("observed"):
                    self.field(
                        "Observed activation",
                        f"{act.get('name', '—')}  {act.get('dtype', '—')}  {act.get('shape', '—')}",
                    )
                    self.field(
                        "Amplitude · captured token",
                        f"RMS {act.get('rms'):.6g}    min {act.get('min'):.6g}    max {act.get('max'):.6g}",
                    )
                else:
                    self.field("Activation", "Unavailable for this visit", prose=True)
                if experts.get("observed"):
                    self.field("Observed expert IDs", experts.get("ids"))
                    self.field(
                        "Expert tensor",
                        f"{experts.get('name', '—')}  {experts.get('dtype', '—')}  {experts.get('shape', '—')}",
                    )
                else:
                    self.field("Expert IDs", "Unavailable for this visit", prose=True)
            if ref.get("label"):
                self.field("Capture", ref["label"], prose=True)
            if ref.get("source_request_id"):
                self.field("Source request ID", ref["source_request_id"])
            if ref.get("notice"):
                self.field("Capture notes", ref["notice"], prose=True)
        self.signal.grid()
        self.draw_signal()

    def show_visit(self):
        visits = (self.layer_map or {}).get("visits", [])
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        phase = self.reference_phase()
        if not visits or not phase:
            self.signal.grid_remove()
        if not visits:
            self.inspector_title.configure(text="Transformer metadata")
            self.field(
                "Unavailable", (self.layer_map or {}).get("error", "No GGUF layer metadata available.")
            )
        else:
            visit = visits[self.visit_index]
            self.inspector_title.configure(
                text=f"Visit {visit['visit']}  /  physical block {visit['block']}"
            )
            if phase:
                self.reference_fields(visit, phase)
            elif self.raw.get():
                self.detail.insert("end", shown(visit), "value")
            else:
                run = self.active or {}
                if run.get("route") == "moc":
                    scope = "Bypassed on this request. The MoC graph supplied the answer."
                elif run.get("route") == "inkling" and run.get("_running"):
                    scope = "Inkling is processing this request. Position counts arrive with the response."
                elif run.get("route") in ("inkling", "hybrid"):
                    scope = (
                        f"Inkling processed {run.get('prompt_rows', '—')} prompt and "
                        f"{run.get('decode_rows', '—')} decode positions across the model. "
                        "Per-visit timing, activations and routed expert IDs were not collected."
                    )
                else:
                    scope = "Configured model visit. Per-visit measurements are unavailable."
                self.field("This request", scope, prose=True)
                self.field(
                    "Configured pass and attention",
                    f"{visit.get('pass_name', '—')}  ·  {visit.get('attention', '—')}",
                )
                if "heads" in visit:
                    self.field(
                        "Attention heads / KV heads", f"{visit['heads']} / {visit.get('kv_heads', '—')}"
                    )
                if "selected_experts" in visit:
                    self.field(
                        "Configured experts selected / available",
                        f"{visit['selected_experts']} / {visit.get('expert_count', '—')}",
                    )
                if "weight_bytes" in visit:
                    self.field(
                        "Stored physical block weights",
                        f"{format_size(visit['weight_bytes'], exact=True)}   ·   {visit.get('weight_tensors', '—')} tensors",
                    )
                if "cache_slot" in visit:
                    self.field("Configured cache slot", visit["cache_slot"])
                tensors = visit.get("example_shapes")
                if isinstance(tensors, list):
                    self.field(
                        f"GGUF tensors · first {min(6, len(tensors))} of {len(tensors)}",
                        "\n".join(
                            f"{t['name']}  {t['type']}  {t['shape']}  ·  {format_size(t['bytes'], exact=True)}"
                            for t in tensors[:6]
                        ),
                    )
                elif tensors:
                    self.field("GGUF tensor shapes", tensors)
                self.field(
                    "Metadata source",
                    self.layer_map.get("source", "Installed GGUF and pinned model configuration"),
                )
                if self.layer_map.get("weight_scope"):
                    self.field("Storage scope", self.layer_map["weight_scope"], prose=True)
        self.detail.configure(state="disabled")
        self.detail.yview_moveto(0)

    def pick_stage(self, _event=None):
        selected = self.tree.selection()
        if self.inspect_mode == "study":
            if selected and selected[0].startswith("study"):
                self.study_index = int(selected[0][5:])
                self.show_study()
            return
        if self.inspect_mode == "visits":
            if selected and selected[0].startswith("visit"):
                self.visit_index = int(selected[0][5:])
                self.show_visit()
            return
        if selected and selected[0].startswith("guide_"):
            self.show_guide(selected[0][6:])
        elif selected and selected[0].isdigit() and int(selected[0]) != self.selected:
            self.go_stage(int(selected[0]))

    def jump_name(self, name):
        if self.inspect_mode != "stages":
            self.set_inspect_mode("stages")
        if self.active is None and name in GUIDE:
            self.tree.selection_set("guide_" + name)
            self.show_guide(name)
            return
        target = "admission" if name == "validation" else name
        if name == "route" and any(s.get("name") == "task_facets" for s in self.stages):
            target = "task_facets"
        indices = range(len(self.stages))
        for idx in reversed(indices) if name == "validation" else indices:
            if self.stages[idx].get("name") == target:
                self.go_stage(idx)
                break

    def show_guide(self, key):
        title, role, description, evidence = GUIDE[key]
        self.inspector_title.configure(text=title)
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.field(role, description, prose=True)
        self.field("What to look for in a trace", evidence, prose=True)
        self.detail.configure(state="disabled")

    def show_stage(self, *, read_lesson=False):
        if self.inspect_mode == "study":
            self.show_study()
            return
        if self.inspect_mode == "visits":
            self.show_visit()
            return
        selection = self.tree.selection()
        if self.active is None and selection and selection[0].startswith("guide_"):
            self.show_guide(selection[0][6:])
            return
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        stage = (
            self.stages[self.selected]
            if self.selected is not None and self.selected < len(self.stages)
            else None
        )
        if stage is None:
            self.inspector_title.configure(text="Stage inspector")
            self.detail.insert("end", "Recorded stage inputs and outputs appear here.", "note")
        else:
            self.inspector_title.configure(text=stage_label(stage))
            if self.raw.get():
                self.detail.insert("end", shown(stage), "value")
            else:
                self.render_fields(stage)
                if stage.get("name") == "phrase_learning" and self.read_phrase_receipt:
                    binding = stage.get("details") or {}
                    if binding.get("context_key") and binding.get("cue"):
                        refresh = ttk.Button(self.detail, text="Read latest lesson from this store",
                                             command=lambda: self.show_stage(read_lesson=True))
                        self.detail.window_create("end", window=refresh)
                        self.detail.insert("end", "\n")
                        if read_lesson:
                            self.show_phrase_receipt(binding)
        self.detail.configure(state="disabled")
        self.detail.yview_moveto(0)

    def show_phrase_receipt(self, binding):
        try:
            lesson = self.read_phrase_receipt(binding["context_key"], binding["cue"])
        except (KeyError, TypeError, ValueError, OSError) as error:
            self.field("Current lesson receipt", f"Unable to read this receipt · {error}", prose=True)
            return
        if not lesson:
            self.field("Current lesson receipt", "No receipt in the current store for this wording and context.", prose=True)
            return
        self.field("Current lesson receipt", lesson["status"].replace("_", " ").capitalize(), prose=True)
        qualification = lesson.get("qualification")
        if qualification:
            if qualification.get("label"):
                self.field("Qualified comparison", comparison_name(qualification["label"]), prose=True)
            self.field("Qualification decision", qualification["reason"], prose=True)
            self.field("Additional Inkling work", f"{qualification['probe_positions']:,} background positions "
                       f"over {duration(qualification['qualification_ms'])}.", prose=True)

    def field(self, key, value, *, prose=False):
        self.detail.insert("end", key + "\n", "key")
        self.detail.insert("end", shown(value) + "\n", "note" if prose else "value")

    def show_choice_roles(self, binding):
        for key, label in (("choices", "Choices available per slot"), ("slots", "Slots to fill")):
            role = binding.get(key) or {}
            if role.get("value") is not None:
                self.field(label, f"{role['value']}  ←  “{role.get('source', '')}”", prose=True)
        choices, slots = binding.get("choices", {}), binding.get("slots", {})
        if choices.get("value") is not None and slots.get("value") is not None:
            self.field("Calculation", f"{choices['value']} raised to the power {slots['value']}", prose=True)
        clauses = binding.get("clauses") or []
        if clauses:
            functions = {"operands": "Supplies the two counts", "applicability": "Checks permitted assignments",
                         "requested result": "Names the requested output"}
            descriptions = []
            for clause in clauses:
                label = functions.get(clause["function"], clause["function"])
                wording = "teacher rewrite" if clause["variant"] else "source wording"
                descriptions.append(f"{clause['clause'] + 1}. {label} ({wording})")
            self.field("Verified clauses used", "\n".join(descriptions), prose=True)
        if binding.get("rule_id"):
            self.field("Verified wording record", binding["rule_id"])
        if binding.get("target_contract_id"):
            self.field("Counting pathway", binding["target_contract_id"])

    def render_fields(self, stage):
        name = stage.get("name")
        details = dict(stage.get("details") or {})
        if name == "semantic":
            graph = details.get("graph") or {}
            mode = details.get("mode", "unknown")
            self.field("Semantic reader", "Shadow · comparison only" if mode == "shadow"
                       else "Assist · native C++", prose=True)
            self.field("Decision", str(details.get("decision", "unknown")).replace("_", " "), prose=True)
            if details.get("reason"):
                self.field("Reason", details["reason"], prose=True)
            if details.get("answer"):
                self.field("Candidate answer" if mode == "shadow" else "Semantic answer",
                           details["answer"], prose=True)
            mentions = graph.get("mentions") or []
            if details.get("fast_path"):
                self.field("Evidence from the verified reader", "\n".join(
                    f"{fact.get('actor')} · {fact.get('predicate')} · {fact.get('scope')} · {fact.get('basis')}"
                    for fact in mentions), prose=True)
            elif mentions:
                self.field("Source evidence · UTF-8 byte offsets", "\n".join(
                    f"{i + 1}. {node['text']}   ·   {node['label']}   ·   "
                    f"{node['begin']}–{node['end']}   ·   {node['confidence']:.1%}"
                    for i, node in enumerate(mentions)))
            if graph.get("relations"):
                self.field("Learned relationships", "\n".join(
                    f"{link['from'] + 1} → {link['to'] + 1}   ·   "
                    f"{link['label'].replace('_', ' ')}   ·   {link['confidence']:.1%}"
                    for link in graph["relations"]))
            plan = details.get("plan") or {}
            for index, step in enumerate(plan.get("steps") or [], 1):
                self.field(f"Step {index} · {step.get('name', 'reader').replace('_', ' ')}",
                           step.get("result", step.get("outcome")))
            if plan.get("reused"):
                self.field("Reused results", ", ".join(plan["reused"]), prose=True)
            if details.get("checks"):
                self.field("Checks", " · ".join(details["checks"]).replace("_", " "), prose=True)
            if details.get("selected"):
                self.field("Selected pathway", details["selected"].get("contract_id", ""))
            if details.get("model_id"):
                self.field("Model generation", details["model_id"])
            self.field("Model work", f"{details.get('forwards', 0)} forwards · "
                       f"{details.get('loads', 0)} loads · {duration_us(details.get('elapsed_us'))}",
                       prose=True)
            return
        if name == "event_scope":
            from moc_event_scope_view import explain
            sections = explain(details, (self.active or {}).get("prompt", ""))
            if sections:
                for heading, value in sections:
                    self.field(heading, value, prose=True)
                return
        if name in ("role_projection", "three_port_expression"):
            from moc_numeric_graph_view import three_port_fields
            from moc_role_graph_view import explain
            sections = explain(details) if name == "role_projection" else three_port_fields(details)
            if sections:
                for heading, value in sections:
                    self.field(heading, value, prose=True)
                return
        if name == "purchase_roles" and details.get("items") and details.get("ports"):
            goods, amounts = details["items"], details["ports"]
            known, wanted = goods["known"], goods["unknown"]
            self.field("Item with a stated price",
                       f'{amounts["known_quantity"]["value"]} × {known["quantity"]["text"]} at '
                       f'${amounts["known_unit_price"]["value"]} each', prose=True)
            self.field("Item whose price was requested",
                       f'{amounts["unknown_quantity"]["value"]} × {wanted["quantity"]["text"]}. '
                       f'The request names “{wanted["goal"]["text"]}”.', prose=True)
            self.field("Calculation",
                       f'(${amounts["total"]["value"]} − {amounts["known_quantity"]["value"]} × '
                       f'${amounts["known_unit_price"]["value"]}) ÷ {amounts["unknown_quantity"]["value"]}'
                       f' = ${details["cents"] // 100}.{details["cents"] % 100:02d}', prose=True)
            self.field("Evidence in the prompt",
                       f'Price owner “{known["unit_price"]["text"]}” at characters '
                       f'{known["unit_price"]["start"]}–{known["unit_price"]["end"]}. '
                       f'Requested item “{wanted["goal"]["text"]}” at characters '
                       f'{wanted["goal"]["start"]}–{wanted["goal"]["end"]}. Offsets start at zero and exclude the endpoint.', prose=True)
            return
        if name == "learned_choice_roles":
            self.show_choice_roles(details)
            return
        if name == "capacity_examples":
            self.field("Learned connection", "Benefit explanation → available capacity and total requirement", prose=True)
            self.field("Source claim",details.get("source_claim"))
            self.field("Numerical pathway",details.get("target_contract"))
            for example in details.get("examples", []):
                self.field(example["question"],example["answer"],prose=True)
            return
        if name.startswith("food_science_") and details.get("relation"):
            self.field("Learned relationship",f'{details["start"]} → {details["relation"]} → {details["end"]}',prose=True)
            self.field("Subject",details["root"],prose=True)
            self.field("Verified claim",details["claim_id"])
            self.field("Teaching source",details["citation"])
            return
        if name.startswith("concept_") or (name == "admission" and details.get("root_id") and details.get("facet")):
            topic = (self.active or {}).get("concept_explanation") or {}
            info = {**topic, **details}
            for title, key in (("Concept", "subject"), ("Question", "facet"), ("Validated scope", "scope"),
                               ("Concept root","root_id"), ("Relationship","claim_id"), ("Explanation pathway","graph_id")):
                if info.get(key):
                    self.field(title, str(info[key]), prose=True)
            if info.get("node_ids"):
                self.field("Explanation nodes", ", ".join(str(n) for n in info["node_ids"]))
            for key in ("clause", "reason", "output"):
                if details.get(key):
                    self.field(key.capitalize(), details[key], prose=True)
            if (info.get("agenda") or {}).get("queued"):
                self.field("Background teaching", f'{info["agenda"]["queued"]} questions queued.', prose=True)
            return
        if name == "conversation":
            self.field("Conversation turn", details["turn"])
            for label, key in (("Previous holdings", "before"), ("Confirmed holdings", "after")):
                items = details.get(key, {})
                summary = ", ".join(f"{row['value']} {item} (turn {row['turn']})" for item, row in items.items())
                self.field(label, summary or "No holdings recorded.", prose=True)
            if details.get("clarification"):
                self.field("Missing input", details["clarification"], prose=True)
            for step in details.get("steps", []):
                title = f"Step {step.get('step', 1)} · {step.get('item', step['kind'])}"
                lines = [step.get("question"), step.get("source")]
                if "source_turn" in step:
                    lines.append(f"Starting value {step['previous']} from turn {step['source_turn']}, step {step['source_step']}.")
                if step.get("operation") and "operands" in step:
                    operands = ", ".join(map(str, step["operands"]))
                    lines.append(f"Execute {step['operation']} on {operands}.")
                if "value" in step:
                    lines.append(f"Result {step['value']}.")
                if step.get("verified") is False:
                    lines.append("Verification failed. The previous holdings were kept.")
                self.field(title, "\n".join(x for x in lines if x), prose=True)
            return
        if name == "plan" and details.get("origin") == "teacher_supported_explanation":
            self.field("Requested output nodes", details["requested_node_ids"])
            self.field("Decoded clauses", details["node_ids"])
            self.field("Stored links · source, destination, relation", details["typed_edges"])
            return
        if name.startswith("node_explanation_"):
            self.field("Node", details["node_id"])
            self.field("Clause from the teacher", details["teacher_supported_clause"], prose=True)
            self.field("Incoming typed links", details["incoming_links"])
            return
        if name == "phrase_learning":
            for caption, value in phrase_fields(details):
                self.field(caption, value, prose=True)
            return
        if name.startswith("planner_") and details.get("op"):
            for caption, value in planner_step_fields(details):
                self.field(caption, value, prose=True)
            return
        if name == "task_facets":
            facets = details.pop("facets", [])
            selection = ", ".join(f.replace("_", " ") for f in facets)
            if not selection:
                selection = "Unavailable" if stage.get("status") == "unavailable" else "Abstained"
            self.field("Predicted task facets", selection, prose=True)
            if "scope" in details:
                self.field("Role in this request", details.pop("scope"), prose=True)
            spans = details.pop("spans", [])
            if spans:
                intervals = []
                for span in spans:
                    names = ", ".join(v.replace("_", " ") for v in span["facets"]) or "Abstain"
                    intervals.append(f"{span['start']}–{span['end']}  ·  {names}\n{span['text']}")
                self.field("Task spans · character offsets", "\n\n".join(intervals), prose=True)
            if "threshold" in details:
                self.field("Acceptance threshold", details.pop("threshold"))
            scores = details.pop("scores", {})
            if scores:
                self.field("Router scores", "\n".join(
                    f"{label.replace('_', ' ')}    {score:.3f}" for label, score in
                    sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
                ))
            clues = details.pop("evidence", {})
            if clues:
                self.field("Features supporting each prediction", "\n".join(
                    f"{label.replace('_', ' ')}    {'  ·  '.join(words)}" for label, words in clues.items()
                ))
            details.pop("abstained", None)
        if name == "subtask":
            owner = str(details.pop("answered_by", "")).capitalize()
            self.field("Answered by", {"Anpm": "ANPM", "Inkling": "Inkling"}.get(owner, owner))
            self.field("Clause", details.pop("prompt"), prose=True)
            if details.get("answer"):
                self.field("Clause answer", details.pop("answer"), prose=True)
            decision = details.pop("decision", "")
            self.field("Pathway decision", ADMISSION_LABELS.get(decision, decision))
            self.field("Inkling positions", f"{details.pop('prompt_rows', 0)} prompt + {details.pop('decode_rows', 0)} decode")
        if name == "admission":
            decision = details.pop("decision", "")
            self.field("Admission decision", ADMISSION_LABELS.get(decision, decision), prose=True)
            if "reason" in details:
                self.field("Reason", details.pop("reason"), prose=True)
            contract = details.pop("contract", {}) or {}
            if contract:
                if contract.get("domain") == "temperature_conversion":
                    self.field("Procedure", f"Temperature conversion  ·  °{contract['source_unit']} to °{contract['target_unit']}")
                    self.field("Requested output", "Result and working" if contract["format"] == "worked" else "Result")
                elif contract.get("domain") == "clarification":
                    self.field("Procedure", "Request missing information")
                    self.field("Checked condition", contract["operation"].replace("_", " "))
                elif contract.get("domain") == "percentage_change":
                    self.field("Procedure", "Percentage change")
                    self.field("Requested quantity", str(contract.get("operation", "")).replace("_", " "))
                else:
                    self.field("Procedure", "  ·  ".join(
                        str(contract[key]) for key in ("domain", "reference", "format") if key in contract
                    ))
                if contract.get("arguments"):
                    self.field("Inputs bound on each request", ", ".join(contract["arguments"]))
            if "request_check" in details:
                self.field("Request check", details.pop("request_check"))
            if "oracle" in details:
                self.field("Independent check", details.pop("oracle"))
            checks = details.pop("changed_inputs", [])
            if checks:
                self.field("Changed-input checks", "\n".join(
                    "    ·    ".join(str(v) for v in row.values() if v is not None)
                    if isinstance(row, dict) else str(row) for row in checks
                ))
            if "teacher_request_id" in details:
                self.field("Inkling request ID", details.pop("teacher_request_id"))
        if name in PRIMITIVES:
            details.pop("candidate_only", None)
        if name == "route" and isinstance(details.get("winners"), dict):
            winners = details.pop("winners")
            margins = details.pop("margins", {}) or {}
            scores = details.pop("scores", {}) or {}
            if "score_kind" in details:
                self.field("Score definition", details.pop("score_kind"))
            for head, winner in winners.items():
                result = str(winner)
                if head in margins:
                    result += f"   ·   margin {margins[head]:.3f}"
                self.field(head.replace("_", " ").capitalize(), result)
                if isinstance(scores.get(head), dict):
                    ranked = sorted(scores[head].items(), key=lambda pair: pair[1], reverse=True)
                    self.detail.insert(
                        "end", "    " + "     ".join(f"{k} {v:.3f}" for k, v in ranked) + "\n", "value"
                    )
        if name == "plan":
            program = details.pop("program", [])
            if program:
                names = (PRIMITIVES.get(op, op) for op in program)
                self.field("Node evaluation order" if details.get("origin") in ("teacher_equation", "teacher_graph") else
                           "Candidate program" if details.get("candidate_only") else "Selected program",
                           (", " if details.get("origin") in ("teacher_equation", "teacher_graph") else " → ").join(names))
            fresh = normalized_junctions(details.pop("new_junctions", []))
            if details.get("origin") == "teacher_equation":
                self.field("How ANPM obtained these steps", "Inkling wrote a numerical equation. ANPM replaced quantities with input slots and proved the formula for variable inputs. Operand edges specify what each node reads.", prose=True)
            elif details.get("origin") == "teacher_graph":
                self.field("Where the edges came from",
                           "Inkling proposed each operation and its ordered operand indices. Validation checked the "
                           "operand types and tested the resulting computation against the request evidence.", prose=True)
            elif details.get("origin") == "supplied_skill":
                self.field("How ANPM obtained these steps",
                           f"These operations come from the {skill_label(self.active or {})}. ANPM checks the program using the teacher answer "
                           "and changed inputs before it can serve another request.", prose=True)
            elif program:
                for a, b in zip(program, program[1:]):
                    self.field(
                        "New junction" if (a, b) in fresh else "Junction seen in training", f"{a} → {b}"
                    )
        for prefix in ("input", "output"):
            value = prefix + "_value"
            typ = prefix + "_type"
            if value in details:
                dtype = details.pop(typ, "")
                self.field(
                    f"{prefix.capitalize()}  ·  {dtype}" if dtype else prefix.capitalize(),
                    details.pop(value),
                )
        for k, v in details.items():
            self.field(k.replace("_", " ").capitalize(), v, prose=isinstance(v, str))

    def draw_flow(self):
        draw_map(self.flow, self.active, self.inspect_component)

    def inspect_component(self, key):
        if self.active is None:
            self.jump_name(key)
            return
        if self.inspect_mode != "stages":
            self.set_inspect_mode("stages")
        self.tree.selection_remove(*self.tree.selection())
        self.selected = None
        self.follow_stages = False
        self.show_guide(key)
        self.detail.configure(state="normal")
        evidence = observed(self.active)
        self.field("Selected request", evidence.get(key, "This trace contains no observation for this component."), prose=True)
        binding = self.active.get("router_binding") or {}
        if key == "route" and isinstance(binding, dict) and binding.get("kind") in ("learned_choice_roles", "learned_choice_clauses"):
            self.show_choice_roles(binding)
        self.detail.configure(state="disabled")
        self.detail.yview_moveto(0)

    def draw(self):
        c = self.graph
        c.delete("all")
        w = c.winfo_width()
        run = self.active or {}
        if not run or self.map_mode.get() == "Pipeline":
            self.graph.grid_remove()
            self.graph_title.pack_forget()
            self.junction.pack_forget()
            self.map_title.pack(side="left")
            self.map_key.pack(side="left", padx=10)
            self.flow.grid()
            self.draw_flow()
            self.map_key.configure(text="Highlighted · recorded on this request" if run else "Architecture · select a component")
        else:
            self.flow.grid_remove()
            self.map_title.pack_forget()
            self.map_key.pack_forget()
            self.graph.grid(row=1, column=0, sticky="ew")
            self.graph_title.pack(side="left")
            self.junction.pack(side="left", padx=8)
        self.map_switch.configure(state="readonly" if run else "disabled")
        plan = plan_details(run)
        compiled = run.get("compiled_graph")
        planner = run.get("planner") or {}
        height = 146 if not run or planner or compiled and run.get("route") == "moc" else 85
        if run and not (planner or compiled or run.get("program") or run.get("subtasks") or run.get("negative_lesson")) and run.get("route") not in ("inkling", "error"):
            height = 200
        if int(c.cget("height")) != height:
            c.configure(height=height)
        route = run.get("route")
        decision = (run.get("admission") or {}).get("decision")
        candidate = run.get("candidate_program") or (plan.get("program") if plan.get("candidate_only") else [])
        self.junction.configure(text="")
        if explanation := run.get("explanation"):
            self.graph_title.configure(text="Explanation pathways")
            visited = explanation.get("node_ids", [])
            learned = explanation.get("learned") or {}
            if visited:
                group_count = len(explanation["groups"])
                graph_info = f"{len(visited)} clauses decoded · {group_count} output group" + ("s" if group_count != 1 else "")
            elif learned:
                graph_info = f"{len(learned['supported_node_ids'])} clauses validated"
            else:
                graph_info = "Teacher fallback"
            self.junction.configure(text=graph_info)
            draw_explanation(c, w, explanation, self.jump_name)
            return
        if planner.get("steps"):
            self.graph_title.configure(text="Conditional request plan" if planner.get("kind") == "conditional"
                                       else "Request plan")
            if "directory_lookups" in planner and "dendrite_hits" in planner:
                self.junction.configure(text=f"Root directory lookups  {planner['directory_lookups']}     "
                                        f"Existing dendrite hits  {planner['dendrite_hits']}")
            self.draw_request_plan(w, planner["steps"])
            return
        if run.get("subtasks"):
            self.graph_title.configure(text="Answering engine by clause")
            self.junction.configure(text="Select a clause to inspect its request and admission")
            self.draw_subtasks(w, run["subtasks"])
            return
        if run.get("negative_lesson"):
            lesson = run["negative_lesson"]
            local = route == "moc"
            nodes = [("Check input", MUTED, "bind")]
            if not local:
                nodes.append(("Inkling answers", NEURAL, "native"))
            if lesson.get("decision") == "admitted":
                nodes.append(("Save clarification", ANPM, "admission"))
            elif local:
                nodes.append(("Apply clarification", ANPM, "admission"))
            else:
                nodes.append(("Lesson withheld", WARN, "admission"))
            self.graph_title.configure(text="Clarification pathway")
            self.junction.configure(text=str(lesson.get("reason", "")).replace("_", " "))
            self.draw_route(w, nodes)
            return
        if route in ("inkling", "error") or candidate:
            self.graph_title.configure(text="Answer route")
            self.draw_teacher(w, candidate, decision)
            return
        # A plan may appear in the live feed before its admission check completes.
        # Describe it as proposed until the caller confirms the graph served.
        program = run.get("program") or plan.get("program")
        if not program or (run.get("_running") and route != "moc"):
            self.graph_title.configure(text="Request architecture" if not run else "Request flow")
            if program:
                self.junction.configure(text="Checking proposed composition")
            self.draw_decision(w)
            return
        if compiled:
            self.graph_title.configure(text="Executed typed graph" if compiled["schema"] == "anpm.grounded-dag.v1" else "Executed percentage graph")
            self.junction.configure(text="Select a node to inspect its actual inputs and value")
            self.draw_equation(w, compiled)
            return
        self.graph_title.configure(text="Executed composition")
        new = normalized_junctions(run.get("new_junctions") or plan.get("new_junctions") or [])
        supplied = plan.get("origin") == "supplied_skill"
        if supplied:
            summary = "Validated " + skill_label(run)
        elif new:
            summary = f"{len(new)} junction{'s' if len(new) != 1 else ''} unseen in training"
        else:
            summary = "All junctions seen in training"
        self.junction.configure(text=summary)
        if w < 30:
            return
        positions = [36 + (w - 72) * (i + 0.5) / len(program) for i in range(len(program))]
        half = min(103, (w - 90) / len(program) * 0.35)
        for i, (a, b) in enumerate(zip(program, program[1:])):
            novel = (a, b) in new
            x1, x2 = positions[i] + half, positions[i + 1] - half
            tag = f"link{i}"
            shade = GOLD if novel else "#6c8278"
            c.create_line(x1, 42, x2 - 2, 42, fill=shade, width=3 if novel else 2, arrow="last", tags=tag)
            c.create_text(
                (x1 + x2) / 2,
                24,
                text="Result" if supplied else "Unseen junction" if novel else "Seen",
                fill=shade,
                font=(FONT, 9, "bold" if novel else "normal"),
                tags=tag,
            )
            c.tag_bind(tag, "<Button-1>", lambda _e: self.jump_name("plan"))
        active_name = self.stages[self.selected].get("name") if self.selected is not None else ""
        for i, (name, x) in enumerate(zip(program, positions)):
            tag = f"fragment{i}"
            executed = next((s for s in self.stages if s.get("name") == name), None)
            selected = active_name == name
            fill, fg = (ANPM, "white") if selected else ("#e6f0e4", DARK) if executed else (PANEL, MUTED)
            c.create_rectangle(
                x - half,
                19,
                x + half,
                65,
                fill=fill,
                outline=ANPM if executed else EDGE,
                width=2 if selected else 1,
                tags=tag,
            )
            c.create_text(
                x, 33, text=PRIMITIVES.get(name, name), fill=fg, font=(FONT, 11, "bold"), tags=tag
            )
            detail = (executed or {}).get("details", {})
            value = str(detail.get("output_value", name))
            if len(value) > 26:
                value = value[:23] + "…"
            c.create_text(x, 51, text=value, fill=fg, font=(MONO, 9), tags=tag)
            c.tag_bind(tag, "<Button-1>", lambda _e, n=name: self.jump_name(n))

    def draw_equation(self, width, graph):
        if width < 80:
            return
        nodes = graph["nodes"]
        depths, columns, points = [], {}, {}
        for i, n in enumerate(nodes):
            depth = 1 + max((depths[j] for j in n["inputs"]), default=-1)
            depths.append(depth)
            columns.setdefault(depth, []).append(i)
        col_width = width / len(columns)
        half = min(65, col_width * 0.33)
        for depth, group in columns.items():
            for row, i in enumerate(group):
                points[i] = (col_width * (depth + 0.5), 12 + (row + 0.5) * 120 / len(group))
        c = self.graph
        for i, node in enumerate(nodes):
            x, y = points[i]
            for order, operand in enumerate(node["inputs"]):
                px, py = points[operand]
                c.create_line(px + half, py, x - half, y + (-4 if order == 0 else 4),
                              fill="#67877a", arrow="last", width=2)
        for i, node in enumerate(nodes):
            x, y = points[i]
            op = node["op"]
            name, tag = f"node_{i}_{op}", f"arith_{i}"
            color = ANPM if i == graph["output"] else MUTED
            c.create_rectangle(x-half, y-12, x+half, y+12, outline=color, fill=PANEL, tags=tag)
            caption = node.get("value", op.replace("_", " ").capitalize())
            c.create_text(x, y, text=f"{i}  {caption}", width=2*half-5, fill=color, font=(FONT, 10, "bold"), tags=tag)
            c.tag_bind(tag, "<Button-1>", lambda _, n=name: self.jump_name(n))

    def draw_decision(self, width):
        if self.active and self.map_mode.get() == "Trace detail":
            self.graph.configure(height=200)
            draw_map(self.graph, self.active, self.inspect_component)

    def draw_request_plan(self, width, steps):
        if width < 80:
            return
        # The two alternatives occupy one column in the control flow.
        columns = []
        for step in steps:
            if columns and (columns[-1][0]["op"], step["op"]) in (("branch_true", "branch_false"), ("oven_clause", "retail_clause")):
                columns[-1].append(step)
            else:
                columns.append([step])
        labels = {"bind": "Bind inputs", "read_oven": "Read oven", "compare_temperature": "Compare",
                  "branch_true": "If true", "branch_false": "Otherwise", "resolve_subtotal": "Find subtotal port",
                  "selected_count": "Bag count", "multiply_price": "Price × count", "gather": "Assemble answer", "oven_clause": "Oven",
                  "retail_clause": "Retail", "teacher_subtask": "Ask Inkling"}
        span = width / len(columns)
        half = min(92, span * .44)
        previous = []
        points = {}
        for index, group in enumerate(columns):
            x = (index + .5) * span
            current = []
            for j, step in enumerate(group):
                y = (37, 101)[j] if len(group) == 2 else 69
                op, state = step["op"], step["status"]
                disabled = state in ("skipped", "blocked", "unresolved")
                color = MUTED if state == "skipped" else WARN if disabled else NEURAL if op == "teacher_subtask" else ANPM
                tag = "plan_" + op
                if "depends_on" in step:
                    inputs = []
                    for name in step["depends_on"]:
                        port = name if name in points else "bind"
                        if port in points and port not in inputs:
                            inputs.append(port)
                else:
                    inputs = previous
                for port in inputs:
                    px, py, pstate, pi = points[port]
                    quiet = disabled or pstate in ("skipped", "blocked", "unresolved")
                    start, end = px + half, x - half
                    bends = []
                    if index - pi > 1:
                        # Long-lived values bypass intermediate nodes. Keep the direct
                        # readout-to-answer wire above the branch, other bypasses below.
                        track = 9 if port == "read_oven" else 136 if port == "bind" else 127
                        bends = [start + 4, py, start + 4, track, end - 4, track, end - 4, y]
                    self.graph.create_line(start, py, *bends, end, y, fill=EDGE if quiet else "#83a294",
                                           dash=(3, 2) if quiet else (), arrow="last", tags="plan_wire")
                self.graph.create_rectangle(x-half, y-22, x+half, y+22, outline=color,
                                            fill="#f3f4f1" if disabled else "#e4f3e9", tags=tag)
                self.graph.create_text(x, y-8, text=labels.get(op, op.replace("_", " ")),
                                       fill=INK, font=(FONT, 10, "bold"), width=2*half-4, tags=tag)
                value = step_result(step)
                caption = state.capitalize()
                if state == "executed" and op not in ("bind", "gather") and value:
                    caption = {"root_lookup": "Root lookup", "dendrite": "Saved dendrite"}.get(step.get("method"), value)
                self.graph.create_text(x, y+10, text=caption, fill=color, font=(FONT, 9),
                                       width=2*half-5, tags=tag)
                self.graph.tag_bind(tag, "<Button-1>", lambda _, name=op: self.jump_name("planner_" + name))
                points[op] = (x, y, state, index)
                current.append(op)
            previous = current
        self.graph.tag_lower("plan_wire")

    def draw_subtasks(self, width, subtasks):
        if width < 30:
            return
        c = self.graph
        span = width / len(subtasks)
        for col, row in enumerate(subtasks):
            x, number = span * (col + .5), row["question_number"]
            owner = row["answered_by"]
            name = {"anpm": "ANPM", "inkling": "Inkling", "error": "Error"}.get(owner, owner)
            color = {"anpm": ANPM, "inkling": NEURAL}.get(owner, WARN)
            tag = f"clause_{number}"
            half = min(125, span*.44)
            c.create_rectangle(x-half, 14, x+half, 66, outline=color, fill=PANEL, tags=tag)
            c.create_text(x, 30, text=f"Clause {number} · {name}", fill=color, font=(FONT, 11, "bold"), tags=tag)
            c.create_text(x, 50, text=row.get("decision", "").replace("_", " ").capitalize(), fill=INK,
                          font=(FONT, 10), tags=tag)
            for i, stage in enumerate(self.stages):
                if stage["name"] == "subtask" and stage["details"].get("question_number") == number:
                    c.tag_bind(tag, "<Button-1>", lambda _, index=i: self.go_stage(index))
                    break

    def draw_teacher(self, width, candidate, decision):
        reason = "First encounter" if candidate or decision == "miss" else "No eligible path"
        if decision == "unavailable":
            reason = "Admission unavailable"
        gate = "admission" if candidate or decision else "abstain"
        nodes = [("Context router", MUTED, "route"), (reason, GOLD, gate),
                 ("Inkling 2 Mini", NEURAL, "native")]
        if decision in ("admitted", "rejected"):
            nodes.append(("Pathway admitted" if decision == "admitted" else "Procedure withheld",
                          ANPM if decision == "admitted" else WARN, "validation"))
        self.draw_route(width, nodes, compact=bool(candidate))
        if candidate:
            if (self.active or {}).get("compiled_graph"):
                names = "Inkling equation compiled into " + str(len(candidate)) + " operand-linked nodes"
            else:
                names = " → ".join(PRIMITIVES.get(name, name) for name in candidate)
            self.graph.create_text(width / 2, 68, text="Candidate composition   ·   " + names,
                                   fill=MUTED, font=(FONT, 10), tags="candidate")
            self.graph.tag_bind("candidate", "<Button-1>", lambda _e: self.jump_name("plan"))

    def draw_route(self, width, nodes, *, compact=False):
        if width < 30:
            return
        c = self.graph
        y = 30 if compact else 41
        n = len(nodes)
        half = min(95, width / n * 0.40)
        for i, (caption, color, target) in enumerate(nodes):
            x = width * (i + 0.5) / n
            tag = f"route{i}"
            c.create_rectangle(x - half, y - 17, x + half, y + 17, outline=color, fill=PANEL, tags=tag)
            c.create_text(x, y, text=caption, fill=color, font=(FONT, 11, "bold"), tags=tag)
            if target:
                c.tag_bind(tag, "<Button-1>", lambda _e, stage=target: self.jump_name(stage))
            if i < n - 1:
                c.create_line(x + half, y, width * (i + 1.5) / n - half, y, fill=MUTED, width=2, arrow="last")

    def _render_prompt(self, prompt):
        if not self.conversation_on.get():
            return False
        import ctypes as C
        import moc_native_engine as ffi
        store = getattr(self.scene_store, "path", self.scene_store)
        function = ffi.lib().anpm_desktop_scene_requested
        function.argtypes = (C.c_char_p, C.c_char_p)
        function.restype = C.c_int
        return function(os.fsencode(store) if store else None, prompt.encode("utf-8")) == 1

    def submit(self, fixture):
        prompt = self.entry.get("1.0", "end-1c").strip()
        if self.busy or (not fixture and not prompt):
            return
        if not fixture and not self.attachment.path and self._render_prompt(prompt):
            dialog = self.open_scene()
            if dialog.process:
                self.status.configure(text="Current image is still rendering.", fg=MUTED)
                return
            dialog.set_prompt(prompt)
            dialog.start()
            return
        self.busy = True
        self.attachment.set_enabled(False)
        for control in (self.ask, self.compare, self.examples, self.clear, self.new_chat, self.conversation_switch):
            control.configure(state="disabled")
        if fixture:
            self.fixture_tools.grid()
        prompts = FIXTURE_PROMPTS if fixture else (prompt,)
        instant = FIXTURE if fixture else None
        evidence = {"image": self.attachment.path} if not fixture and self.attachment.path else {}
        if self.native_client:
            evidence["semantic_mode"] = self.semantic_mode.get()
            self.semantic_switch.configure(state="disabled")

        if self.conversation_on.get() and not fixture:
            evidence["conversation"] = self.conversation

        def worker():
            for text in prompts:
                self.events.put(("begin", (text, instant)))
                try:
                    run = self.client(
                        text, instant=instant, on_event=lambda e: self.events.put(("event", e)), **evidence
                    )
                except Exception as exc:
                    self.events.put(("failure", str(exc)))
                    break
                self.events.put(("result", run))
            self.events.put(("end", None))

        threading.Thread(target=worker, daemon=True, name="anpm-moc-request").start()
        self.poll()

    def poll(self):
        while True:
            try:
                kind, data = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "begin":
                prompt, instant = data
                self.throughput.reset()
                self.follow_stages = True
                self.running = {
                    "prompt": prompt,
                    "instant": instant,
                    "clock_source": "fixed" if instant else "live",
                    "stages": [],
                    "_running": True,
                }
                if instant:
                    self.set_prompt(prompt)
                self.status.configure(text=prompt, fg=MUTED)
                self.display(self.running, live=True)
            elif kind == "event":
                if data.get("kind") in ("route", "token"):
                    self.throughput.event(data, self.active is self.running)
                if data.get("kind") == "stage":
                    stage = data["stage"]
                    self.running["stages"].append(stage)
                    update_live_explanation(self.running, stage)
                    evidence = stage.get("details") or {}
                    if stage.get("name") == "bind":
                        self.running["_transfer"] = evidence.get("requested_result") == "speaker's current holding"
                    if self.running.get("_transfer") and stage.get("name") == "native" and evidence.get("output"):
                        self.running.update(answer=evidence["output"], teacher_provider=evidence.get("teacher_provider"),
                                            prompt_rows=evidence.get("prompt_rows"),
                                            decode_rows=evidence.get("decode_rows"), _verifying_transfer=True)
                        self.status.configure(text="Teacher answer received. Checking the transfer direction on fresh quantities.", fg=MUTED)
                    elif stage.get("name") == "transfer_probe" and self.running.get("_verifying_transfer"):
                        measured = self.running.setdefault("qualification", {"teacher_calls": 0, "prompt_positions": 0, "decode_positions": 0})
                        measured["teacher_calls"] += 1
                        for key in ("prompt_positions", "decode_positions"):
                            measured[key] += evidence.get(key) or 0
                    if stage.get("name", "").startswith("planner_") and stage.get("details", {}).get("op"):
                        details = stage["details"]
                        plan = self.running.setdefault("planner", {"steps": []})
                        plan["steps"].append(details)
                        if details["op"] in ("compare_temperature", "branch_true", "branch_false"):
                            plan["kind"] = "conditional"
                    if stage.get("name") == "subtask":
                        details = stage["details"]
                        self.running.setdefault("subtasks", []).append(details)
                        self.running["subtasks"].sort(key=lambda clause: clause["question_number"])
                        self.running.pop("_teacher_clause", None)
                        self.running["route"] = "hybrid"
                    if stage.get("name") == "bind" and stage.get("details", {}).get("skill"):
                        self.running["skill"] = stage["details"]["skill"]
                    if stage.get("name") == "admission":
                        details = stage.get("details", {})
                        self.running["admission"] = details
                        if details.get("decision") in ("miss", "unavailable", "unrecognized"):
                            if details.get("question_number"):
                                self.running["_teacher_clause"] = details["question_number"]
                            else:
                                self.running["route"] = "inkling"
                    if self.active is self.running:
                        self.display(self.running, live=True)
                elif (
                    data.get("kind") == "token"
                    and data.get("route") == "inkling"
                    and self.active is self.running
                ):
                    n = data.get("index")
                    if isinstance(n, int):
                        if not self.running.get("_observed_sample"):
                            self.running["_observed_sample"] = True
                            self.draw_flow()
                        prefix = f"Clause {data['question_number']} · " if data.get("question_number") else ""
                        self.status.configure(text=f"{prefix}Inkling sampled {n + 1} token(s) · waiting for the parsed response")
                elif data.get("kind") == "route" and data.get("route") == "inkling":
                    self.running["_native_request_id"] = data.get("request_id")
                    self.running["_observed_sample"] = False
                    if data.get("question_number"):
                        self.running["_teacher_clause"] = data["question_number"]
                    else:
                        self.running["route"] = "inkling"
                    if self.active is self.running:
                        self.display(self.running, live=True)
            elif kind == "result":
                self.latest_live_result = data
                self.records.append(data)
                self.refresh_history()
                self.display(data)
                self.follow_stages = True
            elif kind == "failure":
                self.display(self.records[-1] if self.records else None)
                self.status.configure(text=f"Request failed · {data}", fg=WARN)
            elif kind == "end":
                self.busy = False
                self.attachment.set_enabled(True)
                if self.native_client:
                    self.semantic_switch.configure(state="readonly")
                for control in (self.ask, self.compare, self.examples, self.clear, self.new_chat, self.conversation_switch):
                    control.configure(state="normal")
        self.timer = self.page.after(45, self.poll) if self.busy else None
