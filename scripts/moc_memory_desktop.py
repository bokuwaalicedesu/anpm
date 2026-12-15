"""Native admission-memory explorer. Inspection uses read-only sources."""
import json
import math
from collections import Counter
from pathlib import Path
import sqlite3
import tkinter as tk
from tkinter import ttk

from desktop_sizes import format_size
from moc_packed_index import PackedIndex
from desktop_style import ANPM, BG, DARK, EDGE, FONT, INK, MONO, MUTED, NEURAL, PANEL, card, flat_button, label
from moc_admission import RamAdmissions, admission_store
from moc_memory_live import MemoryLesson
from moc_index_benchmark_desktop import IndexBenchmark
from moc_context_layers import COLORS, IMAGE_GENERATION, definition
from moc_scene_memory import from_store_row
from moc_scene_memory_view import SceneNavigation, inspect_scene
from moc_context_links import inventory
from moc_graph_codec import layout as graph_layout, pack_graph
from moc_ram import HDR, evidence_fields
from moc_spatial_layout import Camera, DEFAULT_PITCH, DEFAULT_YAW, layout, scene_rows
from moc_spatial_render import SCENE_BG, draw_spatial
from moc_memory import Projection, Record, verified_retail_policy, calendar_records, export_records, live_records, op_types, paired_records

LIVE = "Persistent ANPM"
COMPILED = "Published · compiled percentage pathways"
PAIRED = "Published · six compound requests"
GROUNDED = "Published · six learned compound pathways"
CALENDAR = "Published · calendar admission"
PERCENTAGE = "Published · percentage change"
ARCHIVES = {
    GROUNDED: ("2026-12-07-grounded-pairs/learned-graph.json", export_records,
               "Checkpoint snapshot after the second pass. Select any node to inspect its ordered inputs."),
    COMPILED: ("2026-12-07-ram-pathways/learned-graph.json", export_records,
               "Three compiled Inkling equations. Each arrow between numerical nodes supplies an operand."),
    PAIRED: ("2026-12-07-skill-pairs/paired.json", paired_records, "Reconstructed from the saved admissions and executions in the twelve requests."),
    PERCENTAGE: ("2026-12-07-percentage/admissions.json", export_records, "SQLite rows exported after the percentage experiment's three teaching requests."),
    CALENDAR: ("2026-12-07-admission/desktop-live-pair.json", calendar_records, "Reconstructed from the two recorded calendar requests."),
}
KINDS = {"Concept": ("#176750", "#dcf0e5"), "Procedure": ("#315e91", "#e4edf7"),
         "Operation": ("#866123", "#f9eed6")}


def pretty(value):
    return json.dumps(value, ensure_ascii=False, indent=2)


def procedure_storage(rec, store):
    """Show current packed fields or explicitly reconstruct a layout from a published graph."""
    packed = None
    evidence = rec.provenance
    fields = []
    if isinstance(store, RamAdmissions):
        try:
            packed = store.inspect_packed(rec.contract)
            evidence = evidence_fields(packed.provenance) if packed is not None else None
        except (OSError, ValueError) as exc:
            evidence = None
            fields.append(("Unable to read packed record", str(exc)))

    if rec.decoded:
        if packed is not None:
            fields.append(("Stored program field", f"{format_size(len(packed.program), exact=True)} in the selected pathway record."))
        fields.append(("Decoded representation", rec.decoded.get("summary", rec.title)))
        if "source_id" in rec.decoded:
            fields.append(("Teacher evidence fingerprint (SHA-256)", rec.decoded["source_id"]))
        if "code_bytes" in rec.decoded:
            fields.append(("Instruction bytes", f"{format_size(rec.decoded['code_bytes'], exact=True)}    " +
                           bytes.fromhex(rec.program[1]).hex(" ")))
        for reference in rec.decoded.get("references", ()):
            fields.append((reference["label"] + " · contract ID", reference["target"]))
    elif rec.graph:
        if packed is not None:
            codes, operands = packed.nodes, packed.edges
            source = "Measured from the selected pathway record."
        else:
            codes, operands = pack_graph(rec.graph, rec.program)
            source = "Re-encoded from the displayed graph using the current codec."
        width, count, references = graph_layout(codes, operands)
        offset = 1 + width
        fields.extend([
            ("Packed graph", f"{format_size(len(codes) + len(operands), exact=True)}   ·   {count} nodes   ·   {references} operand references\n{source}"),
            (f"Graph header · {offset} B", f"{codes[:offset].hex(' ')}   ·   output node {rec.graph['output']}"),
            (f"Node opcodes · {count} B", codes[offset:].hex(" ")),
            (f"Ordered operands · {format_size(len(operands), exact=True)}", f"{operands.hex(' ') or 'No operands'}   ·   {width} B per index"),
            ("Decoded instructions", "\n".join(
                f"#{i}  {node['op']}" + "".join(f"  #{j}" for j in node["inputs"])
                + (f"  {node['value']}" if "value" in node else "")
                for i, node in enumerate(rec.graph["nodes"]))),
        ])
    else:
        source = (f"{format_size(len(packed.program), exact=True)} of JSON for the legacy executable program" if packed is not None
                  else "Decoded steps from the selected source")
        fields.append(("Legacy operation list", source + "\n" + "\n".join(rec.program)))

    if packed is not None:
        evidence_codec = "zlib-compressed JSON" if packed.provenance.startswith(b"\x00") else "JSON"
        payload_size = sum(len(part) for part in packed)
        pending = store.metadata_residency(rec.contract) == "pending"
        fields.insert(1, ("Contract ID · 32 B", rec.key + "\nSHA-256 of the canonical contract"))
        fields.extend([
            ("Metadata location", "Pending in RAM until the next checkpoint." if pending else
             "Checkpoint on SSD. The inspector reads this pathway’s receipt on demand."),
            ("Pathway metadata · stored once per pathway",
             f"Contract   {format_size(len(packed.contract), exact=True)} of JSON\nEvidence   {format_size(len(packed.provenance), exact=True)} of {evidence_codec}"),
            ("Current checkpoint encoding",
             f"{format_size(payload_size + HDR.size + 32, exact=True)} when serialized   ·   {format_size(payload_size, exact=True)} of payload + "
             f"{HDR.size} B header + 32 B SHA-256"),
        ])
    fields.append(("Contract · decoded for display", pretty(rec.contract)))
    if evidence is not None:
        fields.append(("Pathway evidence · decoded for display", pretty(evidence)))
    return fields, evidence or {}


class MemoryView:
    def __init__(self, page, archive, *, database=None, client=None):
        self.page = page
        self.archive = Path(archive)
        self.store = admission_store(database)
        self.active_store = self.store
        self.database = self.store.path
        self.packed_measurement = None
        self.packed_revision = None
        self.packed_error = ""
        self.footprint = None
        self.projection = Projection([])
        self.full_projection = self.projection
        self.selected = None
        self.selected_link = None
        self.selected_edge = None
        self.mode = tk.StringVar(page, value="3D")
        self.world = {}
        self.lanes = {}
        self.coords = {}
        self.flat_bounds = (1, 1)
        self.flat_origin = 0.0
        self.reset_camera(redraw=False)
        self.scope = None
        self.context = None
        page.columnconfigure(0, weight=1)
        page.rowconfigure(3, weight=1)

        bar = tk.Frame(page, bg=BG)
        bar.grid(row=0, column=0, sticky="ew", padx=18, pady=(13, 8))
        bar.columnconfigure(0, weight=1)
        label(bar, "Pathway memory", size=20, bold=True, bg=BG).grid(row=0, column=0, sticky="w")
        label(bar, "Source", color=MUTED, bg=BG, bold=True).grid(row=0, column=1, padx=(6, 6))
        self.source = ttk.Combobox(bar, width=34, state="readonly", font=(FONT, 11))
        self.source.grid(row=0, column=2)
        self.source.set(LIVE)
        self.source.bind("<<ComboboxSelected>>", self.show)
        self.refresh = flat_button(bar, "Refresh", self.show)
        self.refresh.grid(row=0, column=3, padx=(8, 0))

        self.flush_button = flat_button(bar, "Save pending", self.flush)
        self.flush_button.grid(row=0, column=4, padx=(8, 0))
        self.flush_button.grid_remove()

        header = tk.Frame(page, bg=DARK, padx=16, pady=10)
        header.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 9))
        header.columnconfigure(0, weight=1)
        self.source_label = label(header, bg=DARK, color="white", size=14, bold=True)
        self.source_label.grid(row=0, column=0, sticky="w")
        self.counts = label(header, bg=DARK, color="#cde4d3", size=11, bold=True)
        self.counts.configure(justify="right")
        self.counts.grid(row=0, column=1, sticky="e")
        self.subtitle = label(header, bg=DARK, color="#dfede0", size=10)
        self.subtitle.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))

        self.lesson = MemoryLesson(self, page, bar, client=client)
        body = tk.Frame(page, bg=BG)
        body.grid(row=3, column=0, sticky="nsew", padx=18)
        body.columnconfigure(0, weight=3, uniform="memory")
        body.columnconfigure(1, weight=2, uniform="memory")
        body.rowconfigure(0, weight=1)
        left = card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=1)
        graph_bar = tk.Frame(left, bg=PANEL)
        graph_bar.grid(row=0, column=0, sticky="ew", padx=12, pady=9)
        graph_bar.columnconfigure(0, weight=1)
        self.graph_title = label(graph_bar, "Pathway graph", size=13, bold=True)
        self.graph_title.grid(row=0, column=0, sticky="w")
        self.mode_buttons = {}
        modes = tk.Frame(graph_bar, bg=PANEL)
        modes.grid(row=0, column=1, padx=(4, 10))
        for col, choice in enumerate(("2D", "3D")):
            button = tk.Button(modes, text=choice, command=lambda value=choice: self.set_mode(value),
                               relief="flat", borderwidth=0, font=(FONT, 10, "bold"), cursor="hand2",
                               padx=9, pady=3, activebackground="#c9ddd2", takefocus=True)
            button.grid(row=0, column=col)
            self.mode_buttons[choice] = button
        self.focus_path = ttk.Combobox(graph_bar, width=22, state="readonly", font=(FONT, 10))
        self.focus_path.grid(row=0, column=2, sticky="e")
        self.focus_path.bind("<<ComboboxSelected>>", self.show)
        self.focus_path.grid_remove()
        self.context_bar = tk.Frame(graph_bar, bg=PANEL)
        self.context_bar.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(6,0))
        label(self.context_bar, "Context layer", bg=PANEL, color=MUTED, size=10).pack(side="left", padx=(0,7))
        self.layer_picker = ttk.Combobox(self.context_bar, state="readonly", width=22, font=(FONT,10))
        self.layer_picker.pack(side="left")
        self.layer_picker.bind("<<ComboboxSelected>>", self.change_layer)
        self.context_hint = label(self.context_bar, "Grouped by domain and operation", bg=PANEL, color=MUTED, size=9)
        self.context_hint.pack(side="left", padx=8)
        self.scene_shortcut = flat_button(self.context_bar, "Image graphs", lambda: self.pick_layer(IMAGE_GENERATION))
        self.scene_controls = SceneNavigation(self,graph_bar)
        self.context_bar.grid_remove()
        self.link_legend = tk.Frame(graph_bar,bg=PANEL)
        self.link_legend.grid(row=2,column=0,columnspan=3,sticky="ew",pady=(5,0))
        label(self.link_legend,"Dendrites",bold=True,bg=PANEL,size=10).pack(side="left",padx=(0,9))
        self.link_keys = {}
        for text,color,dash in (("Registered","#9347af",(5,3)),("Used this request","#167149",()),
                                ("Shared operand","#80369d",())):
            entry = tk.Frame(self.link_legend,bg=PANEL)
            self.link_keys[text] = entry
            sample = tk.Canvas(entry,width=31,height=15,bg=PANEL,highlightthickness=0)
            sample.pack(side="left")
            sample.create_line(1,8,29,8,fill=color,width=2,arrow="last",dash=dash)
            label(entry,text,color=MUTED,bg=PANEL,size=9).pack(side="left",padx=(3,9))
        self.link_legend.grid_remove()
        self.canvas = tk.Canvas(left, bg="#f8faf6", highlightthickness=0, width=180, height=150,
                                takefocus=True)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.horizontal = ttk.Scrollbar(left, command=self.canvas.xview, orient="horizontal")
        self.horizontal.grid(row=2, column=0, sticky="ew")
        self.vertical = ttk.Scrollbar(left, command=self.canvas.yview, orient="vertical")
        self.vertical.grid(row=1, column=1, sticky="ns")
        self.canvas.configure(xscrollcommand=self.horizontal.set, yscrollcommand=self.vertical.set)
        self.tools = tk.Frame(left, bg=PANEL)
        self.tools.grid(row=3, column=0, columnspan=2, sticky="ew", padx=10, pady=6)
        self.tools.columnconfigure(0, weight=1)
        self.gesture_hint = label(self.tools, size=9, color=MUTED)
        self.gesture_hint.grid(row=0, column=0, sticky="w")
        for col, (text, command) in enumerate((("−", lambda: self.zoom_by(1/1.2)),
                                               ("+", lambda: self.zoom_by(1.2)), ("Fit view", self.reset_camera)), 1):
            button = flat_button(self.tools, text, command)
            button.configure(padx=6, pady=2)
            button.grid(row=0, column=col, padx=(3, 0))
        self.canvas.tag_bind("dependency", "<Button-1>", self.pick_flat_edge)
        self.canvas.tag_bind("context-title", "<Button-1>", self.select_context_title)
        self.canvas.tag_bind("flat-node", "<Button-1>", self.select_flat)
        self.canvas.tag_bind("context-call","<Button-1>",self.pick_flat_link)
        self.canvas.tag_bind("context-call","<Enter>",lambda _e:self.canvas.configure(cursor="hand2"))
        self.canvas.tag_bind("context-call","<Leave>",lambda _e:self.canvas.configure(cursor=""))
        self.canvas.tag_bind("flat-node", "<Enter>", lambda _e: self.canvas.configure(cursor="hand2"))
        self.canvas.tag_bind("flat-node", "<Leave>", lambda _e: self.canvas.configure(cursor=""))
        self.canvas.bind("<Configure>", self.draw)
        self.canvas.bind("<ButtonPress-1>", lambda e: self.press(e, "pan" if e.state & 1 else "orbit"))
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<ButtonPress-3>", lambda e: self.press(e, "pan"))
        self.canvas.bind("<B3-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-3>", self.release)
        self.canvas.bind("<Button-4>", lambda e: self.wheel(e, 1))
        self.canvas.bind("<Button-5>", lambda e: self.wheel(e, -1))
        self.canvas.bind("<MouseWheel>", lambda e: self.wheel(e, 1 if e.delta > 0 else -1))
        self.canvas.bind("<Key-plus>", lambda _e: self.zoom_by(1.2))
        self.canvas.bind("<Key-equal>", lambda _e: self.zoom_by(1.2))
        self.canvas.bind("<Key-minus>", lambda _e: self.zoom_by(1/1.2))
        self.canvas.bind("<Home>", lambda _e: self.reset_camera())
        for key, delta in (("Down", 1), ("Right", 1), ("Up", -1), ("Left", -1)):
            self.canvas.bind(f"<{key}>", lambda e, direction=delta: self.advance(direction))

        self.browse = flat_button(left, "Inspect the six-request study", self.open_published, True)
        self.browse_concepts = flat_button(left, "Inspect the percentage-change study",
                                           lambda: self.open_published(PERCENTAGE))

        right = card(body)
        right.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        self.node_title = label(right, "Node inspector", size=13, bold=True)
        self.node_title.grid(row=0, column=0, sticky="w", padx=12, pady=9)
        self.inspector = ttk.Notebook(right)
        self.inspector.grid(row=1, column=0, sticky="nsew", padx=5, pady=(0, 6))
        self.details = self.text_page("Node details")
        self.fields = self.text_page("Storage fields")
        self.memory_fields = self.text_page("Memory use")
        self.request_fields = self.text_page("Live request")
        self.index_benchmark = IndexBenchmark(self.inspector, self.archive)
        self.inspector.add(self.index_benchmark, text="Index benchmark")
        self.path_label = label(page, bg=BG, size=10, color=MUTED)
        self.path_label.grid(row=4, column=0, sticky="ew", padx=18, pady=(5, 8))
        self.last_source = None
        self.empty = ""
        self.style_mode()

    def text_page(self, title):
        frame = tk.Frame(self.inspector, bg=PANEL)
        self.inspector.add(frame, text=title)
        text = tk.Text(frame, bg=PANEL, fg=INK, wrap="word", width=15, height=5, borderwidth=0,
                       font=(FONT, 11), padx=10, pady=7, highlightthickness=0)
        scroll = ttk.Scrollbar(frame, command=text.yview)
        scroll.pack(side="right", fill="y")
        text.configure(yscrollcommand=scroll.set, state="disabled")
        text.pack(fill="both", expand=True)
        text.tag_configure("heading", foreground=ANPM, font=(FONT, 11, "bold"), spacing1=6)
        text.tag_configure("json", font=(MONO, 10))
        return text

    def open_published(self, name=PAIRED):
        if self.lesson.busy:
            return
        self.source.set(name)
        self.show()

    def open_scene_graph(self, graph_id):
        """Reveal a specific admission by its stored scene digest in the current source."""
        if not graph_id or self.lesson.busy:
            return False
        self.show(scene_id=graph_id)
        chosen = self.projection.records
        if len(chosen) != 1 or (chosen[0].scene or {}).get("id") != graph_id:
            return False
        self.select(chosen[0].key)
        self.inspector.select(0)
        return True

    def change_layer(self, _event=None):
        if self.lesson.busy:
            return
        self.focus_path.set("All pathways")
        self.show()

    def pick_layer(self, name):
        if not self.lesson.busy and name in self.layer_picker.cget("values"):
            self.layer_picker.set(name)
            self.change_layer()

    def show(self, _event=None, *, reveal_key=None, scene_id=None):
        if self.lesson.busy and self.source.get() != self.lesson.last_source:
            self.source.set(self.lesson.last_source)
        options = [LIVE, *self.lesson.list_sources(), *(k for k, (file, _, _) in ARCHIVES.items() if (self.archive / file).is_file())]
        self.source.configure(values=options)
        name = self.source.get()
        if name not in options:
            self.source.set(LIVE)
            name = LIVE
        changed = self.last_source != name
        self.last_source = name
        self.empty = ""
        self.footprint = None
        self.context = None
        self.context_bar.grid_remove()
        self.flush_button.grid_remove()
        path = self.database
        note = "Read-only view of the selected SQLite experiment."
        try:
            self.active_store = self.lesson.get_store(name, LIVE)
            if self.active_store is not None:
                path = self.active_store.path
                if isinstance(self.active_store, RamAdmissions):
                    rows, self.footprint = self.active_store.snapshot(include_evidence=False, scene_disk=True)
                    records = [from_store_row(self.active_store,row) for row in rows]
                    if self.active_store is self.store:
                        note = "Inference and Memory share these pathways. Each new admission carries forward across launches."
                    elif path.parent == self.lesson.previous:
                        note = "Earlier desktop session. Its compatible checkpoints are also available in Persistent ANPM."
                    else:
                        note = "Isolated experiment. Questions here read and teach only this experiment’s memory."
                    if self.footprint["pending_records"]:
                        self.flush_button.grid()
                else:
                    records = live_records(path)
            else:
                file, loader, note = ARCHIVES[name]
                path = self.archive / file
                records = loader(path)
                if name in (COMPILED, GROUNDED):
                    self.footprint = json.loads(path.read_bytes()).get("memory")
            links, issues = inventory(path) if isinstance(self.active_store, RamAdmissions) else ([], [])
            if issues:
                note += f"  {len(issues)} context reference(s) could not be verified."
            policy = verified_retail_policy(path) if links else None
            all_records = Projection(records, links,policy,compact_scenes=True)
            scenes = [r for r in all_records.records if r.scene]
            target_scene = next((r for r in scenes if r.scene["id"]==scene_id),None)
            self.scene_shortcut.pack_forget()
            if scenes:
                self.scene_shortcut.configure(text=f"Image graphs ({len(scenes)})")
                self.scene_shortcut.pack(side="right",padx=2)
            available = list(all_records.contexts.primary_groups())
            available.extend(k for k in all_records.contexts.members if k not in available)
            self.layer_picker.configure(values=["All contexts", *available])
            if changed or self.layer_picker.get() not in available:
                self.layer_picker.set("All contexts")
            if target_scene:
                self.layer_picker.set(IMAGE_GENERATION)
            if len(available) > 1 or scenes:
                self.context_bar.grid()
            self.context = self.layer_picker.get() if self.layer_picker.get() in available else None
            visible = all_records.contexts.members[self.context] if self.context else all_records.records
            if reveal_key in all_records.nodes and self.context and not any(r.key == reveal_key for r in visible):
                self.layer_picker.set("All contexts")
                self.context, visible = None, all_records.records
            self.projection = (all_records if self.context is None and len(visible)>1 else
                               Projection(visible,links,policy,compact_scenes=len(visible)>1))
            self.focus_path.grid_remove()
            if len(visible) > 1 or self.projection.dendrites:
                choices = {"All pathways": None}
                for record in visible:
                    title = record.title
                    if title in choices:
                        title += " · " + record.key[:8]
                    choices[title] = record
                for d in self.projection.dendrites.values():
                    choices["Dendrite · "+d.title] = d
                self.focus_path.configure(values=list(choices))
                if changed or self.focus_path.get() not in choices:
                    self.focus_path.set("All pathways")
                if target_scene:
                    self.focus_path.set(next(title for title,item in choices.items() if item is target_scene))
                focused = choices[self.focus_path.get()]
                if reveal_key is not None and focused is not None and reveal_key not in (
                    (focused.link.parent, focused.link.target) if hasattr(focused,"link") else (focused.key,)
                ):
                    self.focus_path.set(next((k for k, r in choices.items() if r and r.key == reveal_key), "All pathways"))
                    focused = choices[self.focus_path.get()]
                self.focus_path.grid()
                if hasattr(focused,"link"):
                    self.projection = Projection([r for r in visible if r.key in
                                                (focused.link.parent,focused.link.target)],[focused.link],policy)
                    self.selected_link = focused.key
                elif focused is not None:
                    self.projection = Projection([focused], links,policy)
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError) as exc:
            self.projection = all_records = Projection([])
            self.focus_path.grid_remove()
            self.empty = f"Could not read this source\n{exc}"
        if changed or self.selected_link not in self.projection.dendrites:
            self.selected_link = None
        if changed or self.selected_edge not in self.projection.edges:
            self.selected_edge = None
        has_shared = any(wire.get("kind") == "shared" for wire in self.projection.decoded_edges.values())
        for text,entry in self.link_keys.items():
            visible = has_shared if text == "Shared operand" else bool(self.projection.dendrites)
            if visible:
                entry.pack(side="left")
            else:
                entry.pack_forget()
        if self.projection.dendrites or has_shared:
            self.link_legend.grid()
        else:
            self.link_legend.grid_remove()
        self.lesson.source_changed(name, self.active_store)
        self.source_label.configure(text=name)
        self.subtitle.configure(text=note)
        self.path_label.configure(text=str(path))
        g = self.projection
        total = self.footprint
        counts = f"Layers  {len(all_records.contexts.layers)}     Concepts  {len(all_records.groups)}     Pathways  {len(all_records.records)}"
        if all_records.context_links:
            counts += f"     Dendrites  {len(all_records.context_links)}"
        if total and total.get("checkpoint_errors"):
            self.subtitle.configure(text=f"{len(total['checkpoint_errors'])} checkpoint recovery issue(s). See Memory use for details.")
        self.measure_packed()
        if total:
            amounts = ("Pathway RAM (C++)  " if isinstance(self.active_store, RamAdmissions) else "Archived pathway RAM  ") + format_size(total["resident_bytes"])
            if self.packed_measurement:
                packed = self.packed_measurement["native_requested_bytes"]
                life = "resident" if self.packed_measurement.get("live_store") else "snapshot"
                amounts = f"Packed C++ index ({life})  {format_size(packed)}     {amounts}"
            counts += "\n" + amounts
        self.counts.configure(text=counts)
        self.full_projection = all_records
        self.show_footprint()
        if self.index_benchmark.winfo_ismapped():
            self.index_benchmark.refresh()
        scope = (name, self.context, self.focus_path.get() if len(all_records.records) > 1 else None)
        if scope != self.scope:
            self.reset_camera(redraw=False)
            self.scope = scope
        self.lanes = {record.key: i for i, record in enumerate(all_records.records)}
        self.world = layout(g, self.context) if self.mode.get() == "3D" else {}
        if changed or self.selected not in g.nodes:
            self.selected = ("domain:" + next(iter(g.contexts.primary_groups(self.context).values()))[0].contract["domain"]
                             if len(g.records) > 1 and self.mode.get() == "3D" else
                             g.records[0].key if g.records else None)
            self.canvas.xview_moveto(0)
            self.canvas.yview_moveto(0)
        focused_scene = (g.records[0] if len(g.records)==1 and g.records[0].scene and
                         not g.records[0].scene.get("error") else None)
        node = g.nodes.get(self.selected)
        self.scene_controls.sync(focused_scene,node.index if node else None)
        if focused_scene and not self.lesson.busy:
            self.lesson.panel.grid_remove()
        has_decoded = any(record.decoded for record in self.projection.records)
        self.focus_path.configure(width=38 if self.context == IMAGE_GENERATION or focused_scene or has_decoded else 22)
        self.layer_picker.configure(width=27 if self.context and len(self.context) > 22 else 22)
        self.graph_title.configure(text="Scene graph" if focused_scene else "Pathway graph")
        self.context_hint.configure(text=(f"{len(focused_scene.scene['nodes'])} nodes · {len(focused_scene.scene['edges'])} connections · {focused_scene.scene['id'][:8]}"
                                         if focused_scene else "Choose a scene to inspect its nodes" if self.context==IMAGE_GENERATION
                                         else "Grouped by domain and operation"))
        self.draw()
        self.inspect()

    def flush(self):
        if self.active_store is not None:
            self.active_store.flush()
        self.show()

    def measure_packed(self):
        """Measure the committed C++ representation on Memory refresh only."""
        self.packed_error = ""
        if self.footprint and isinstance(self.active_store, RamAdmissions):
            from moc_race_native_store import measure_resident
            resident = measure_resident(self.active_store)
            if resident and resident["builds"]:
                directory = resident["index_bytes"] - resident["payload_bytes"] - 8
                self.packed_measurement = dict(native_requested_bytes=resident["index_bytes"],
                                               records=resident["records"], payload_bytes=resident["payload_bytes"],
                                               directory_bytes=directory, header_bytes=8, live_store=resident)
                self.packed_revision = None
                return
            path = self.active_store.path
            try:
                # Published .apm files are immutable. Cache just the counts
                # across navigation, and release the measurement snapshot.
                revision = (path, path.stat().st_mtime_ns if path.exists() else None,
                            self.footprint["checkpoint_records"], self.footprint["checkpoint_bytes"])
                if self.footprint.get("checkpoint_errors"):
                    self.packed_error = "See checkpoint integrity below."
                else:
                    if self.packed_revision != revision:
                        self.packed_measurement = PackedIndex(self.active_store).measure()
                        self.packed_revision = revision
                    return
            except (OSError, ValueError, RuntimeError, MemoryError) as error:
                self.packed_error = str(error)
        self.packed_measurement = None
        self.packed_revision = None

    def show_footprint(self):
        m = self.footprint
        if not m:
            self.write(self.memory_fields, [("Pathway RAM", "This source has no recorded resident-memory measurement.")])
            return
        scope = ("Live measurement" if self.active_store is not None else "Measurement saved by the experiment")
        names = {"contract": "Contract keys", "program": "Legacy program lists",
                 "provenance": "Teacher and validation evidence", "nodes": "Packed opcodes and output IDs",
                 "edges": "Ordered operand edges", "index_and_bookkeeping": "RAM index and bookkeeping",
                 "shared_opcodes": "Shared opcode dictionary", "scene_payloads": "Packed scene programs and bindings",
                 "scene_directory": "Scene checkpoint directory IDs"}
        native_fields = []
        if isinstance(self.active_store, RamAdmissions):
            names.update(contract="Pending contract text", contract_ids="Contract IDs",
                         provenance="Pending teacher evidence", qualification="Qualification for execution")
            if m.get("scene_checkpoint_files"):
                packed = m.get("auxiliary_payload_bytes", {}).get("scene_payloads", 0)
                native_fields.append(("Scene programs and bindings",
                    f"{format_size(packed, exact=True)} packed in this process. {format_size(m['scene_checkpoint_bytes'], exact=True)} "
                    f"in {m['scene_checkpoint_files']} durable scene files on SSD."))
            if "entry_budget_used_bytes" in m:
                native_fields.append(("Shared resident entry budget",
                    f"{format_size(m['entry_budget_used_bytes'], exact=True)} of {format_size(m['budget_bytes'])} for pathway records and cached operands. "
                    "The RAM total also includes index and bookkeeping overhead."))
            native_fields.append(("Pathway metadata", "Each contract ID is a 32 B SHA-256 digest. "
                                  "Committed contracts and teacher receipts live in SSD checkpoints. "
                                  "Pending admissions keep their metadata in RAM until a successful save."))
            if self.source.get() == LIVE:
                study = self.archive / "2026-12-12-cold-evidence/results.json"
                try:
                    sample = json.loads(study.read_bytes())
                    before = sample["before"]["index_bytes"]
                    after = sample["after"]["index_bytes"]
                    count = len(sample["after"]["entries"])
                    saved = before - after
                    native_fields.append((f"Published comparison · {count} saved pathways",
                        f"{format_size(before, exact=True)} before to {format_size(after, exact=True)} after\n"
                        f"{format_size(saved, exact=True)} saved ({100 * saved / before:.1f}%) in the resident pathway index."))
                except FileNotFoundError:
                    pass
                except (OSError, KeyError, ValueError, TypeError, ZeroDivisionError) as exc:
                    native_fields.append(("Published comparison unavailable", str(exc)))
            from moc_native_arena import resident_stats
            native = resident_stats(self.active_store)
            if native:
                native_fields.append(("C++ execution memory in this process",
                    f"{native['nodes']} nodes · {format_size(native['arena_used'], exact=True)} used / {format_size(native['arena_reserved'], exact=True)} reserved in the arena\n"
                    f"{native['plans']} prepared plans · {format_size(native['plan_used'], exact=True)} used / {format_size(native['plan_reserved'], exact=True)} reserved"))
        sizes = []
        image = self.packed_measurement
        if image:
            live_store = image.get("live_store")
            note = (f"The race service is retaining this C++ allocation in RAM. It has handled {live_store['requests']} requests across "
                    f"{live_store['builds']} loaded generations. Decoded reader structures use additional memory." if live_store else
                    "The viewer built this comparison snapshot in RAM, measured it, then released it.")
            sizes.append(("Packed C++ index · " + ("resident" if live_store else "comparison snapshot"),
                          f"{format_size(image['native_requested_bytes'], exact=True)} · {image['records']} records\n"
                          f"Payload {format_size(image['payload_bytes'])}   /   Directory {format_size(image['directory_bytes'])}"
                          f"   /   Header {format_size(image['header_bytes'])}\n"
                          "One native allocation contains the header, a 40 B directory entry per contract and a contiguous executable payload. "
                          "Its lookup key is a 32 B contract digest. The other 8 B encode its offset, node length and qualification flag. "
                          + note))
        elif self.packed_error:
            sizes.append(("Packed C++ index unavailable", self.packed_error))
        self.write(self.memory_fields, [
            *sizes,
            ("Pathway RAM · C++ store" if isinstance(self.active_store, RamAdmissions) else "Archived pathway RAM", f"{format_size(m['resident_bytes'], exact=True)} · {m['resident_records']} resident records\n"
             "Counts resident programs, nodes, edges, digest keys, containers and indexes. "
             "Pending records and any cached operands count while resident. See the breakdown below."),
            ("SSD checkpoints", f"{format_size(m['checkpoint_bytes'], exact=True)} · {m['checkpoint_records']} files"
             f" · {m['pending_records']} pending\nPathway files include contract and validation evidence."),
            ("Reading the sizes", "1 KiB = 1,024 B. Each larger unit is 1,024 times the previous one. "
             "The growing native store and the packed index use separate RAM allocations and can contain the same payloads. "
             "Both allocations contribute to desktop process RAM while the race service is loaded. Their sum excludes the compiled reader, UI, allocator overhead and other process memory. A comparison snapshot exists only during measurement."),
            *native_fields,
            (scope, m["measured_at_utc"]),
            ("Dendrite checkpoints in this source", f"{format_size(sum(len(link.pack()) for link in self.full_projection.context_links), exact=True)}"
             if self.full_projection.context_links else "No recorded links"),
            ("Last admission in this process", m.get("last_learning_at_utc") or "No new admissions"),
            ("RAM breakdown", "\n".join(f"{names.get(k, k)}    {format_size(v, exact=True)}" for k, v in m["breakdown"].items())),
            ("Packed graph in RAM", f"{m['graph_nodes']} nodes · {m['graph_edges']} operand edges"),
            ("Checkpoint policy", f"{m['sync_policy']} · batch size {m['batch_size']} · resident record budget {format_size(m['budget_bytes'], exact=True)}"),
            ("Checkpoint integrity", "\n".join(m.get("checkpoint_errors", {}).values())
             or "No errors observed in records read so far."),
            ("Policy overrides", pretty({"roots": m.get("root_policies", {}),
                                         "operations": m.get("operation_policies", {})})),
            ("Shared opcode table", (f"{format_size(m['shared_opcode_table_bytes'], exact=True)} of shared constants, reported separately."
                                     if "shared_opcode_table_bytes" in m else "Outside the recorded pathway measurement.")),
            ("Process RSS", f"{format_size(m['process_rss_bytes'], exact=True)} for the measuring process"),
            ("Measurement scope", "Retained pathway payloads, indexes and their containers. Router parameters, interpreter, GUI, "
             "temporary decoded objects, configuration and the separate Inkling process fall outside this count. SSD and RSS are separate readings.")])

    def style_mode(self):
        is_3d = self.mode.get() == "3D"
        for name, button in self.mode_buttons.items():
            active = name == self.mode.get()
            button.configure(bg=DARK if active else "#e8eee9", fg="white" if active else MUTED)
        self.gesture_hint.configure(text="Drag to orbit · Shift-drag to pan · Scroll to zoom" if is_3d else
                                    "Scroll to zoom · Use scrollbars to pan")
        if is_3d:
            self.horizontal.grid_remove()
            self.vertical.grid_remove()
        else:
            self.horizontal.grid()
            self.vertical.grid()
        self.canvas.configure(bg=SCENE_BG if is_3d and self.projection.records else "#f8faf6", cursor="")

    def set_mode(self, mode):
        if mode not in ("2D", "3D") or self.mode.get() == mode:
            return
        self.mode.set(mode)
        self.gesture = None
        self.world = layout(self.projection, self.context) if mode == "3D" else {}
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.style_mode()
        self.draw()

    def reset_camera(self, redraw=True):
        if redraw and self.mode.get() == "2D":
            if self.projection.nodes:
                bw, bh = self.flat_bounds
                self.flat_zoom = min(4.0, self.canvas.winfo_width()/bw, self.canvas.winfo_height()/bh)
                self.draw()
                self.canvas.xview_moveto(0)
                self.canvas.yview_moveto(0)
            return
        if not redraw:
            self.flat_zoom = 1.0
        self.camera_yaw, self.camera_pitch = DEFAULT_YAW, DEFAULT_PITCH
        self.camera_zoom = 1.0
        self.camera_pan = (0.0, 0.0)
        self.gesture = None
        if redraw and self.mode.get() == "3D":
            self.draw()

    def zoom_by(self, factor, anchor=None):
        if self.mode.get() == "2D":
            if not self.projection.nodes:
                return
            c = self.canvas
            ax, ay = anchor if anchor is not None else (c.winfo_width()/2, c.winfo_height()/2)
            world_x = c.canvasx(ax)/self.flat_zoom - self.flat_origin
            world_y = c.canvasy(ay)/self.flat_zoom
            minimum = min(0.1, self.flat_zoom)
            self.flat_zoom = min(4.0, max(minimum, self.flat_zoom * factor))
            self.draw()
            _, _, right, bottom = map(float, c.cget("scrollregion").split())
            c.xview_moveto(((world_x + self.flat_origin)*self.flat_zoom - ax) / right)
            c.yview_moveto((world_y*self.flat_zoom - ay) / bottom)
            return "break"
        if not self.world:
            return
        zoom = max(0.3, min(6.0, self.camera_zoom * factor))
        if anchor:
            ratio = zoom / self.camera_zoom
            px, py = self.camera_pan
            ax = anchor[0] - self.canvas.winfo_width()/2
            ay = anchor[1] - self.canvas.winfo_height()/2
            self.camera_pan = (ax + (px-ax)*ratio, ay + (py-ay)*ratio)
        self.camera_zoom = zoom
        self.draw()
        return "break"

    def wheel(self, event, direction):
        if self.mode.get() == "2D" and event.state & 1:
            self.canvas.xview_scroll(-2 * direction, "units")
        else:
            self.zoom_by(1.16 ** direction, (event.x, event.y))
        return "break"

    def select_context_title(self, _event):
        for tag in self.canvas.gettags("current"):
            if tag.startswith("context:"):
                self.pick_layer(tag.removeprefix("context:"))
                return "break"

    def focus_connection(self,key):
        d = self.full_projection.dendrites.get(key)
        if d is not None:
            self.layer_picker.set("All contexts")
            self.focus_path.set("Dendrite · "+d.title)
            self.show()
            self.select_link(key)

    def pick_flat_link(self, _event):
        if self.mode.get()=="2D":
            for tag in self.canvas.gettags("current"):
                if tag.startswith("link:"):
                    self.select_link(tag[5:])
                    return "break"

    def pick_flat_edge(self, _event):
        if self.mode.get() == "2D" and self.pick_edge(self.canvas.gettags("current")):
            return "break"

    def pick_edge(self, tags):
        handle = next((tag for tag in tags if tag.startswith("edge:")), None)
        if handle is None:
            return False
        self.selected_edge = self.projection.edges[int(handle[5:])]
        self.selected = self.selected_link = None
        self.canvas.focus_set()
        self.inspector.select(0)
        self.draw()
        self.inspect()
        return True

    def select_link(self,key):
        if key not in self.projection.dendrites:
            return
        self.selected_edge = None
        self.selected_link = key
        self.selected = None
        self.canvas.focus_set()
        self.inspector.select(0)
        self.draw()
        self.inspect()

    def select_flat(self, _event):
        for tag in self.canvas.gettags("current"):
            if tag.startswith("flat-key:"):
                self.select(tag[9:])
                return "break"

    def press(self, event, action):
        if self.mode.get() == "3D" and self.world:
            self.canvas.focus_set()
            self.gesture = (action, (event.x, event.y), (event.x, event.y), False)

    def motion(self, event):
        if not self.gesture:
            return
        action, start, previous, moved = self.gesture
        if not moved and math.hypot(event.x-start[0], event.y-start[1]) < 4:
            return
        dx, dy = event.x-previous[0], event.y-previous[1]
        self.gesture = (action, start, (event.x, event.y), True)
        if action == "pan":
            px, py = self.camera_pan
            self.camera_pan = (px+dx, py+dy)
        else:
            self.camera_yaw = (self.camera_yaw + dx*0.45) % 360
            self.camera_pitch = max(-80, min(80, self.camera_pitch + dy*0.4))
        self.canvas.configure(cursor="fleur")
        self.draw()

    def release(self, event):
        gesture, self.gesture = self.gesture, None
        if gesture is None:
            return
        self.canvas.configure(cursor="")
        if (gesture[3] or gesture[0] != "orbit" or
                math.hypot(event.x - gesture[1][0], event.y - gesture[1][1]) >= 4):
            return
        x, y = event.x, event.y
        for item in reversed(self.canvas.find_overlapping(x-2, y-2, x+2, y+2)):
            tags = self.canvas.gettags(item)
            link = next((t[5:] for t in tags if t.startswith("link:")),None)
            if link:
                self.select_link(link)
                return "break"
            if self.pick_edge(tags):
                return "break"
            key = next((tag[5:] for tag in tags if tag.startswith("node:")), None)
            if key in self.projection.nodes:
                self.select(key)
                if self.inspector.select() in (str(self.memory_fields.master), str(self.request_fields.master),
                                                str(self.index_benchmark)):
                    self.inspector.select(0)
                break

    def advance(self, delta):
        keys = list(self.projection.nodes)
        if keys:
            i = keys.index(self.selected) if self.selected in keys else 0
            self.select(keys[(i + delta) % len(keys)], reveal=True)
        return "break"

    def select(self, key, reveal=False):
        node = self.projection.nodes.get(key)
        if node and node.kind=="Procedure" and node.record.scene and len(self.projection.records)>1:
            return self.open_scene_graph(node.record.scene["id"])
        policy = next((d for d in self.projection.dendrites.values() if d.input_ports and d.sender==key),None)
        if policy:
            return self.select_link(policy.key)
        self.selected_link = self.selected_edge = None
        self.selected = key
        if self.scene_controls.record:
            self.scene_controls.sync(self.scene_controls.record,node.index if node else None)
            self.inspector.select(0)
        self.canvas.focus_set()
        self.draw()
        if reveal and self.mode.get() == "3D" and key in self.coords:
            x, y = self.coords[key]
            w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
            if not (24 < x < w-24 and 24 < y < h-24):
                px, py = self.camera_pan
                self.camera_pan = (px + w/2-x, py + h/2-y)
                self.draw()
        elif reveal and key in self.coords:
            x, y = self.coords[key]
            c = self.canvas
            area = list(map(float, c.cget("scrollregion").split()))
            if not c.canvasx(8) < x < c.canvasx(c.winfo_width()-8):
                c.xview_moveto(max(0, (x - c.winfo_width()/2) / area[2]))
            if not c.canvasy(8) < y < c.canvasy(c.winfo_height()-8):
                c.yview_moveto(max(0, (y - c.winfo_height()/2) / area[3]))
        self.inspect()

    def draw(self, _event=None):
        c, g = self.canvas, self.projection
        c.delete("all")
        self.browse.place_forget()
        self.browse_concepts.place_forget()
        width = max(240, c.winfo_width())
        is_3d = self.mode.get() == "3D"
        if g.records:
            self.tools.grid()
        else:
            self.tools.grid_remove()
        if not g.records:
            c.configure(bg="#f8faf6")
            self.coords = {}
            c.configure(scrollregion=(0, 0, width, c.winfo_height()))
            empty_text = ("Empty ANPM\nYour first question goes to Inkling." if isinstance(self.active_store, RamAdmissions)
                          else "No admitted procedures in this source")
            c.create_text(width / 2, 70, text=self.empty or empty_text,
                          font=(FONT, 13, "bold"), fill=INK, width=max(150, width-36), justify="center")
            if not self.empty and self.last_source == LIVE and PAIRED in self.source.cget("values"):
                self.browse.place(in_=c, relx=.5, y=120, anchor="center")
            if not self.empty and self.last_source == LIVE and PERCENTAGE in self.source.cget("values"):
                self.browse_concepts.place(in_=c, relx=.5, y=164, anchor="center")
            return
        neighborhood = self.scene_controls.visible(g)
        hidden = self.lesson.hidden | (set(g.nodes)-neighborhood if neighborhood is not None else set())
        if is_3d:
            width, height = max(1, c.winfo_width()), max(1, c.winfo_height())
            c.configure(bg=SCENE_BG, scrollregion=(0, 0, width, height))
            c.xview_moveto(0)
            c.yview_moveto(0)
            view_world = self.world if neighborhood is None else {k:v for k,v in self.world.items() if k in neighborhood}
            camera = Camera(view_world, width, height, yaw=self.camera_yaw, pitch=self.camera_pitch,
                            zoom=self.camera_zoom, pan=self.camera_pan)
            self.coords = draw_spatial(c, g, self.world, camera, self.selected, lanes=self.lanes,
                                       hidden=hidden, lit=self.lesson.lit, active_key=self.lesson.active_key, context=self.context,
                                       selected_link=self.selected_link, selected_edge=self.selected_edge, transfers=self.lesson.transfers)
            return
        # Place compiled nodes by actual dependency depth, allowing independent inputs side-by-side.
        layers = {}
        for record in g.records:
            levels = []
            if record.scene:
                ids = [i for i in range(len(record.program)) if f"{record.key}/{i}" in g.nodes and
                       (neighborhood is None or f"{record.key}/{i}" in neighborhood)]
                layers[record.key] = scene_rows(record.scene,ids) if ids else []
                continue
            for i in range(record.step_count):
                levels.append(1 + max((levels[j] for j in record.parents(i)), default=-1))
            layers[record.key] = [[i for i, d in enumerate(levels) if d == level]
                                  for level in range(max(levels,default=-1) + 1)]
        lane = 205
        widths = {r.key: max(lane, 151 * max(map(len, layers[r.key]),default=0)) for r in g.records}
        groups = g.contexts.primary_groups(self.context)
        grouped = len(groups) > 1
        scale = self.flat_zoom
        small = (FONT, max(1, round(9*scale)))
        bold = (FONT, max(1, round(10*scale)), "bold")
        arrow = tuple(max(1, round(base*scale)) for base in (8,10,3))
        content_width = 110 + max(sum(widths[r.key] for r in records) +
                                  12*len({r.contract["domain"] for r in records}) for records in groups.values())
        width = max(1, c.winfo_width()) / scale
        total_width = max(width, content_width)
        self.flat_origin = max(0, (width-content_width)/2)
        self.coords = {}
        top = 0
        for name, records in groups.items():
            x = 86 + self.flat_origin
            start = top + (26 if grouped else 0)
            if grouped:
                color = COLORS.get(name,"#83d7ad")
                c.create_rectangle(10,top+3,content_width-12,top+29, fill="#ebf0ec",outline="")
                c.create_rectangle(10,top+3,15,top+29,fill=color,outline="")
                c.create_text(23,top+16,text=name,anchor="w",font=bold,fill=DARK,
                              tags=("context-title","context:"+name))
            domains = {}
            for record in records:
                domains.setdefault("domain:" + record.contract["domain"], []).append(record)
            bottom = start
            for root, domain_records in domains.items():
                self.coords[root] = (x + sum(widths[r.key] for r in domain_records)/2, start+50)
                for record in domain_records:
                    span = widths[record.key]
                    self.coords[record.key] = (x + span/2, start+148)
                    for depth, ids in enumerate(layers[record.key]):
                        y = start+252+depth*86
                        bottom = max(bottom,y)
                        for column, i in enumerate(ids):
                            self.coords[f"{record.key}/{i}"] = (x + span*(column+.5)/len(ids), y)
                    x += span
                x += 12
            for title, dy in (("Concept",50),("Procedure",148),("Operations",252)):
                c.create_text(10,start+dy,text=title,anchor="w",fill=MUTED,font=small+("bold",))
            top = bottom + 58
        for d in g.dendrites.values():
            if d.input_ports:
                x,y=self.coords[d.input_ports[0]]
                self.coords[d.sender]=(x,y-62)
        limit = top
        self.flat_bounds = (content_width, limit)
        c.configure(scrollregion=(0, 0, total_width * scale, max(limit * scale, c.winfo_height())))
        multiplicity = Counter((a, b) for a, b, _ in g.edges)
        remaining = multiplicity.copy()
        for ordinal, (a, b, relation) in enumerate(g.edges):
            if a in hidden or b in hidden:
                continue
            x1, y1 = self.coords[a]
            x2, y2 = self.coords[b]
            top, bottom = y1+28, y2-31
            edge = (a, b, relation)
            chosen = edge == self.selected_edge
            kind = g.decoded_edges.get(edge, {}).get("kind")
            paint = {"control":"#897583", "shared":"#80369d"}.get(kind,"#557b75")
            if chosen:
                paint = "#007b68"
            line = dict(fill=paint, dash=(4, 3) if kind == "control" else (), width=max(1, (3 if chosen else 2)*scale),
                        arrow="last", arrowshape=arrow, tags=("dependency", f"edge:{ordinal}") + (("shared-operand",) if kind == "shared" else ()))
            if edge in g.edge_links:
                dendrite = g.edge_links[(a,b,relation)]
                used = dendrite.key in self.lesson.transfers
                c.create_line(x1, y1-29, x1, y1-47, x2, y2-47, x2, y2-29, fill="#167149" if used else "#9347af",
                              width=max(1, (3 if used or self.selected_link == dendrite.key else 2)*scale),
                              dash=() if used else (5,3), arrow="last", arrowshape=arrow,
                              tags=("context-call","link:"+dendrite.key,"link-used" if used else "link-registered"))
            elif multiplicity[a, b] > 1:
                remaining[a, b] -= 1
                lane_offset = (remaining[a, b] - (multiplicity[a, b]-1)/2)*32
                c.create_line(x1 + lane_offset, top, (x1+x2)/2 + lane_offset,
                              (top+bottom)/2, x2 + lane_offset, bottom, smooth=True, **line)
            elif relation.startswith("Operand") or kind:
                # A long diagonal through an intermediate level would obscure unrelated nodes.
                side = -1 if x1 < x2 or (x1 == x2 and relation == "Operand 1") else 1
                dest = x2 + side * 22
                if bottom - top > 105:
                    span = widths[g.nodes[b].record.key]
                    center = self.coords[g.nodes[b].record.key][0]
                    outer = center + side * (span/2 - 5)
                    c.create_line(x1, top, x1, top+9, outer, top+9, outer, bottom-11, dest, bottom-11,
                                  dest, bottom, **line)
                else:
                    c.create_line(x1, top, dest, bottom, **line)
            elif x1 == x2:
                c.create_line(x1, top, x2, bottom, **line)
            else:
                h = (top+bottom)/2
                c.create_line(x1, top, x1, h, x2, h, x2, bottom, **line)
        related = ()
        active = g.nodes.get(self.selected)
        if active and active.kind == "Operation":
            record = active.record
            op = record.step_name(active.index)
            sig = definition(record, active.index)
            related = g.contexts.occurrences[sig] if sig else g.by_op[(active.domain, record.contract.get("bank"), op)]
        for node in g.nodes.values():
            if node.key in hidden:
                continue
            x, y = self.coords[node.key]
            tag = ("flat-node", "flat-key:" + node.key)
            if node.kind in ("Planner", "Policy"):
                d=next(d for d in g.dendrites.values() if d.sender==node.key)
                color="#167149" if d.key in self.lesson.transfers else "#9347af"
                c.create_polygon(x-16,y,x,y-13,x+16,y,x,y+13,fill="#f2e3f7",outline=color,width=2,tags=tag)
                c.create_text(x+22,y,text="Conditional planner" if d.planner else "Retail policy",anchor="w",font=small,fill=color,tags=tag)
                continue
            ink, tint = KINDS[node.kind]
            if node.key in self.lesson.lit:
                ink, tint = "#176945", "#bbefd7"
            selected = node.key in (self.selected, self.lesson.active_key)
            w = 70 if node.kind == "Operation" and (node.record.graph or node.record.scene or node.record.decoded) else min(147, lane/2-9)
            if node.kind == "Procedure" and node.record.decoded:
                w = min(159, widths[node.record.key]/2-7)
            c.create_rectangle(x-w, y-26, x+w, y+26, fill=tint,
                               outline=ink if selected or node.key in related else "#a7b7af",
                               width=max(1, scale*(3 if selected else 2 if node.key in related else 1)),
                               dash=(4, 2) if not selected and node.key in related else (), tags=tag)
            caption = {"Concept": "Domain group", "Procedure": "Admission contract",
                       "Operation": f"Program step {(node.index or 0)+1}"}[node.kind]
            if node.kind == "Operation" and node.record.graph:
                caption = f"Node {node.index}" + (" · result" if node.record.graph["output"] == node.index else "")
            if node.kind == "Operation" and node.record.decoded:
                item = node.record.decoded["nodes"][node.index]
                caption = item["kind"].replace("_", " ").capitalize()
            if node.kind=="Operation" and node.record.scene:
                item=node.record.scene["nodes"][node.index]
                caption=f"#{node.index} · {item['kind']}"
            c.create_text(x, y-16, text=caption, fill=ink, font=small, tags=tag)
            # A second line for long operation names stays inside narrow multi-contract lanes.
            c.create_text(x, y-5, text=node.title, anchor="n", width=max(1, (2*w-8)*scale), justify="center", fill=INK,
                          font=bold, tags=tag)
        c.scale("all", 0, 0, scale, scale)
        self.coords = {key: (px*scale, py*scale) for key, (px, py) in self.coords.items()}

    @staticmethod
    def write(widget, fields, tag=None):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        for title, value in fields:
            widget.insert("end", title + "\n", "heading")
            widget.insert("end", str(value) + "\n\n", tag or "")
        widget.configure(state="disabled")
        widget.yview_moveto(0)

    def inspect_link(self,dendrite):
        g=self.projection
        link=dendrite.link
        transfer=self.lesson.transfers.get(dendrite.key)
        binary = link.pack()
        storage = [
            ("Packed dendrite certificate", f"{len(binary)} B in ACL1 format   ·   two 32 B contract IDs"),
            ("Role and types", f"{link.role}\n{link.input_type} → {link.output_type}   ·   UTF-8"),
            ("Endpoint IDs (hex)", f"{link.parent}\n{link.target}"),
            ("Certificate checksum (CRC32 bytes)", binary[-4:].hex(" ")),
            ("Certificate SHA-256", dendrite.key),
        ]
        def endpoint(key):
            node=g.nodes[key]
            return f"{node.record.title}  /  {node.title}  (node {node.index})" if node.index is not None else node.title
        self.node_title.configure(text="Dendrite · "+dendrite.title)
        if dendrite.policy:
            self.node_title.configure(text="Dendrite · retail discount")
            self.write(self.details,[
                ("Sending policy","Retail offer scope · validated serialized policy"),
                ("Receiving pathway",g.nodes[dendrite.receiver].title),
                ("Bound inputs","\n".join(f"{endpoint(port)}   {transfer['ports'][port] if transfer else '· idle'}"
                                         for port in dendrite.input_ports)),
                ("Connection status","Used by the latest accepted request" if transfer else "Registered · idle for this request"),
                ("Latest answer", self.lesson.answer) if transfer and self.lesson.answer else ("Output","Discounted item price"),
                ("Policy identity",dendrite.policy["checkpoint_sha256"])])
            self.write(self.fields, storage + [("Resolved receiving ports", "\n".join(dendrite.input_ports))])
            return
        details=[
            ("Sending port" if dendrite.at_ports else "Sending pathway",endpoint(dendrite.sender)),
            ("Receiving port" if dendrite.at_ports else "Receiving pathway",endpoint(dendrite.receiver)),
            ("Connection status","Used by the latest accepted request" if transfer else "Registered · idle for this request"),
            ("Carried value",transfer["value"] if transfer else "No accepted transfer observed on this connection for this request."),
        ]
        if dendrite.planner:
            steps = (self.lesson.last_run or {}).get("planner", {}).get("steps", [])
            discovery = any(s["op"] == "resolve_subtotal" and s.get("method") == "root_lookup"
                            and s.get("node_id") == dendrite.receiver for s in steps)
            details.insert(0, ("Source of this connection", "The request planner selects an oat bag count. "
                                "It supplies that count and the bound unit price to the internal retail multiplication node."))
            if discovery:
                details.insert(1, ("First discovery", "The request located this port by root lookup. "
                                    "Its certificate can serve later requests."))
        if dendrite.expression:
            details.insert(2,("Shared calculation",f"{dendrite.expression} · recovered from matching typed operations and operand structure in both admitted graphs."))
        if transfer:
            details.append(("Value binding",transfer["adapter"]))
        description = {
            ("role,orientation", "span"): "Uses the requested role and event direction to select the original name.",
            ("a,b,c", "quantity"): "Calculates a quantity from three ordered inputs.",
        }.get((link.input_type,link.output_type), f"Consumes {link.input_type} and returns {link.output_type}.")
        details += [("Child contract", description),
                    ("Connection registration","Recovered from a validated reference in the selected ANPM store.")]
        self.write(self.details,details)
        self.write(self.fields, storage + [("Resolved sending endpoint", dendrite.sender),
                                           ("Resolved receiving endpoint", dendrite.receiver)])

    def inspect(self):
        g = self.projection
        if self.selected_edge is not None:
            a, b, role = self.selected_edge
            source, target = g.nodes[a], g.nodes[b]
            rec = target.record
            wire = g.decoded_edges.get(self.selected_edge, {})
            self.node_title.configure(text=role)
            fields = [("From", source.title), ("To", target.title),
                      ("Connection", role), ("Relationship type", wire.get("kind", role).replace("_", " "))]
            if wire.get("kind") == "shared":
                fields.extend([("Local shared operand", "Read this earlier result for a second use in the same arithmetic program."),
                               ("Reference in bytecode", f"Byte {wire['offset']} points to the producer at byte {wire['producer_offset']}.")])
            self.write(self.details, fields)
            self.write(self.fields, [("Owning pathway", rec.title if rec else target.title),
                       ("Representation", "Connection decoded from the stored pathway." if wire else
                        "Relationship shown by the selected graph projection.")])
            return
        if self.selected_link in g.dendrites:
            return self.inspect_link(g.dendrites[self.selected_link])
        node = g.nodes.get(self.selected)
        if not node:
            self.node_title.configure(text="Node inspector")
            self.write(self.details, [
                ("Admission memory", "A successful first encounter can store a program after the teacher answer "
                 "and checks on changed inputs agree. Refresh after a live admission."),
                ("Live storage", "The active index holds packed pathway records in RAM. Each admission commits to a local checkpoint by default."),
                ("Graph layout", "Each domain groups its procedure contracts. Arrows below a contract follow "
                 "the stored operands of an equation or the step order of an earlier program.")])
            self.write(self.fields, [("Source", self.empty or "Select a node or arrow to inspect its record.")])
            return
        self.node_title.configure(text=node.title)
        if node.record and node.record.decoded:
            return self.inspect_decoded(node)
        if node.record and node.record.scene:
            return inspect_scene(self,node)
        index = self.full_projection.contexts
        domain_records = self.full_projection.groups["domain:" + node.domain]
        tags = index.tags[node.record.key] if node.record else {
            name: reason for record in domain_records for name,reason in index.tags[record.key].items()}
        details = [("Context layers · viewer grouping", "\n".join(f"{name}    {reason}" for name,reason in tags.items()))]
        keys = {rec.key for rec in domain_records} if node.kind == "Concept" else {node.record.key}
        calls = []
        for link in self.full_projection.context_links:
            if not keys.intersection((link.parent, link.target)):
                continue
            by_id = self.full_projection.nodes
            def endpoint(key):
                if "planner:"+key in by_id:
                    return by_id["planner:"+key].title
                return by_id[key].title if key in by_id else "Policy " + key[:12]
            from moc_retail_subcall import ROLE, INPUT, OUTPUT, TARGET
            from moc_context_links import contract_id
            if (link.role,link.input_type,link.output_type,link.target) == (ROLE,INPUT,OUTPUT,contract_id(TARGET)):
                if not any(d.policy and d.link==link for d in self.full_projection.dendrites.values()):
                    calls.append("Incoming retail policy reference · missing or unverified active checkpoint.")
                    continue
                observed = self.lesson.policy_calls.get(link)
                calls.append("Retail offer scope → "+endpoint(link.target)+
                             "\nIncoming policy connection · The parent is a serialized router, shown as a diamond."+
                             "\nSupplies the eligible item's price to Base and its discount percentage to Rate."+
                             ("\nLatest accepted input: "+observed if observed else "\nRegistered · idle for this request."))
                continue
            calls.append(f"{endpoint(link.parent)} → {endpoint(link.target)}"
                         f"\n{link.role.replace('_', ' ')} · {link.input_type} → {link.output_type}")
        if calls:
            details.append(("Dendrites · validated pathway inputs", "\n\n".join(calls)))
        raw = []
        rec = node.record
        if node.kind == "Concept":
            records = g.groups[node.key]
            details.extend([("Domain group", f"{len(self.full_projection.groups[node.key])} admitted procedure(s) have contract.domain = {node.domain}."),
                            ("How this node is drawn", "The viewer groups contracts with the same domain. Each contract owns its computation and validation evidence.")])
            for layer in tags:
                adjacent = sorted({r.contract["domain"] for r in index.members[layer]} - {node.domain})
                if adjacent:
                    details.append((f"Other concepts in {layer}", ", ".join(name.replace("_"," ") for name in adjacent)))
            overlaps = list(index.overlaps(node.domain))
            if overlaps:
                details.append(("Shared compiled operations across domains", "\n".join(overlaps)))
            paths = []
            for record in records:
                if record.decoded:
                    paths.append(f"{record.title}   ·   {record.step_count} nodes, {len(record.decoded['edges'])} connections")
                elif record.graph:
                    edges = sum(len(entry["inputs"]) for entry in record.graph["nodes"])
                    paths.append(f"{record.title}   ·   {len(record.program)} nodes, {edges} operand edges")
                else:
                    paths.append(f"{record.title}   ·   {len(record.program)} steps")
            details.append(("Pathways in view", "\n".join(paths)))
            raw.append(("Shared contract field", pretty({"domain": node.domain})))
        elif node.kind == "Procedure":
            details.extend([("Stored pathway", "This contract owns the compiled graph, ordered operand edges and validation evidence." if rec.graph else
                             "This record holds the contract key, ordered program and validation evidence."),
                            ("Contract", self.contract_summary(rec.contract)),
                            ("Program order", "\n".join(f"{i+1}. {op}" for i, op in enumerate(rec.program)))])
            if rec.graph:
                details.append(("Result", f"Node {rec.graph['output']}"))
            storage, ev = procedure_storage(rec, self.active_store)
            raw.extend(storage)
            if "teacher_equation" in ev:
                details.append(("Equation observed from Inkling", ev["teacher_equation"]))
            if "oracle" in ev:
                details.append(("Validation evidence", str(ev["oracle"]) + "\n"
                                + str(ev.get("request_check", "")) + f" · {len(ev.get('changed_inputs', []))} changed-input checks"))
            if "teacher_request_id" in ev:
                details.append(("Teacher request ID", ev["teacher_request_id"]))
        else:
            i = node.index
            op = rec.program[i]
            current = self.lesson.trace_values.get(node.key)
            if current is not None:
                details.append(("Latest execution in this session", f"Inputs    {current['input_value']}\nOutput    {current['output_value']}"))
            details.append(("Operation", f"Node {i}    {op}"))
            details.append(("Node identity in this graph",
                            f"{rec.title} · step {i+1}\nEach position in a contract’s program has its own node."))

            if rec.graph:
                entry = rec.graph["nodes"][i]
                from moc_ram import node_encoding
                encoding = node_encoding(rec.graph, i)
                raw.extend([
                    ("Current binary encoding", f"{encoding['storage_bytes']} bytes for node {i} and its operand references.\nRe-encoded from the displayed graph."),
                    ("Operation code", f"0x{encoding['opcode']:02x}   {op}"),
                    ("Ordered operand bytes", encoding["edge_bytes_hex"] or "No operands"),
                    ("Index width", f"{encoding['operand_width_bytes']} B per producer index"),
                    ("Graph-wide fields", "The format tag and output node index are stored once per graph."),
                ])
                operands = ", ".join(f"#{x} {rec.program[x]}" for x in entry["inputs"])
                details.append(("Ordered inputs", operands or entry.get("value", f"Bind {op} from the request")))
                if i == rec.graph["output"]:
                    details.append(("Graph result", "This node supplies the result of the pathway."))
            opcode = definition(rec, i)
            if opcode:
                peer_domains = sorted({self.full_projection.nodes[key].domain for key in index.occurrences[opcode]} - {node.domain})
                if peer_domains:
                    details.append(("Matching compiled operation in other domains", ", ".join(d.replace("_"," ") for d in peer_domains)
                                    + ". Each occurrence has its own operands and result."))
            sig = op_types(rec, op)
            if sig:
                details.append((sig[2], f"Input    {sig[0]}\nOutput    {sig[1]}"))
            observed = rec.observed.get("operations", {}).get(op, {})
            if "input_value" in observed:
                execution = "Executed" if rec.observed["decision"] == "hit" else "Validated candidate"
                details.append((execution + " in the published request",
                                f"Input    {observed['input_value']}\nOutput    {observed.get('output_value', '—')}"))
                details.append(("Trace request ID", rec.observed["request_id"]))
            signature = (node.domain, rec.contract.get("bank"), op)
            matching = (index.occurrences[opcode] if opcode else self.full_projection.by_op[signature])
            others = {self.full_projection.nodes[k].record.key for k in matching}
            shown = sum(k in g.nodes for k in matching)
            details.append(("Programs using this operation",
                            f"{len(others)} admitted procedure{'s' if len(others) != 1 else ''} use{'s' if len(others) == 1 else ''} "
                            f"the same operation definition." +
                            (" Other occurrences have a dashed outline." if shown > 1 else "")))
            if not rec.graph:
                raw.append((f"Program step {i} (decoded)", op))
            raw.append(("Owning contract (shared by this pathway)", self.contract_summary(rec.contract)))
        details.append(("Displayed connections", "\n".join(
            f"{relation}    {a} to {b}" for relation, a, b in g.neighbors(node.key))))
        self.write(self.details, details)
        self.write(self.fields, raw, "json")

    def inspect_decoded(self, node):
        rec = node.record
        decoded = rec.decoded
        details = []
        if node.index is None:
            details.append(("Pathway", decoded["summary"]))
            used_links = getattr(self.lesson, "component_links", {}).get(rec.key)
            if used_links:
                details.append(("Connections used to build this app", "\n".join(used_links)))
            if decoded.get("error"):
                details.append(("Could not decode record", decoded["error"]))
            else:
                details.append(("Decoded structure", f"{rec.step_count} nodes · {len(decoded['edges'])} connections"))
            for reference in decoded.get("references", ()):
                target = self.full_projection.nodes.get(reference["target"])
                details.append((reference["label"], target.title if target else
                                "The referenced pathway is unavailable in this source."))
        else:
            item = decoded["nodes"][node.index]
            details.extend([("Role", item["kind"].replace("_", " ").capitalize()),
                            ("Meaning", item.get("description") or node.title)])
            if item.get("port"):
                details.append(("Port type", item["port"]))
            details.append(("Pathway", rec.title))
        for heading, index, other in (("Receives from", 1, 0), ("Supplies to", 0, 1)):
            connections = [
                f"{self.projection.nodes[edge[other]].title}    ·    {edge[2]}"
                for edge in self.projection.edges if edge[index] == node.key
            ]
            if connections:
                details.append((heading, "\n".join(connections)))
        self.write(self.details, details)
        storage = [("Decoded pathway", rec.title)]
        if node.index is not None:
            storage.append(("Node identifier", str(item["id"])))
            if item.get("offset") is not None:
                storage.append(("Byte offset", str(item["offset"])))
            storage.append(("Operation or record field", item.get("op", item["kind"])))
        fields, _ = procedure_storage(rec, self.active_store)
        self.write(self.fields, storage + fields)

    @staticmethod
    def contract_summary(c):
        keys = ("domain", "reference", "offset_days", "source_unit", "target_unit", "operation", "format", "arguments", "policy")
        return "\n".join(f"{k.replace('_', ' ').capitalize()}    " +
                         (", ".join(map(str, c[k])) if isinstance(c[k], list) else str(c[k])) for k in keys if k in c)
