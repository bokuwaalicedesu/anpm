"""Native controls and operation-level inspection for the persistent training experiment."""
from datetime import datetime
import json
from pathlib import Path
import subprocess
import tkinter as tk
from tkinter import ttk

from moc_assets_desktop import AssetComparison
from moc_sleep_controls import SleepControls
from moc_router_training_view import RouterTrainingView
from moc_experiment_assets import asset_files
from desktop_sizes import format_size
from desktop_style import ANPM, BG, DARK, EDGE, INK, MUTED, NEURAL, PANEL, card, flat_button, label

STUDY = "2026-12-07-continual-composition"
ORDER_STUDY = "2026-12-07-learned-order"
SCOPE_STUDY = "2026-12-07-order-scope-transfer"
ORDER_TOPIC = "Learn execution order"
LEAF_TOPIC = "Learn fee and discount"
CURRICULA = Path(__file__).resolve().parents[1] / "benchmarks" / "curriculum"
DEFAULT_PROMPT = "A purchase starts at USD 120. Add a fixed handling fee of USD 8, then apply a 25% discount. What is the final total?"


def timing(ms):
    return "Unmeasured" if ms is None else f"{ms / 1000:.3f} s" if ms >= 1000 else f"{ms:.3f} ms"


def traces_in(folder):
    return [p for p in [folder / "composition-trace.json", *sorted(folder.glob("trace-*.json"))] if p.is_file()]


def read(path):
    return json.loads(path.read_bytes())


class TrainingView:
    def __init__(self, page, archive, run_root, store):
        self._poll_id = None
        page.bind("<Destroy>", self._stop_poll, add="+")
        self.page, self.archive, self.run_root, self.store = page, Path(archive), Path(run_root), store
        self.process = self.log = self.native_report = None
        self.paths, self.trace, self.node_map = {}, {}, {}
        self.selected_id = None
        self.asset_folder = None
        self.loaded = False
        page.columnconfigure(0, weight=1)
        page.rowconfigure(4, weight=1)
        top = tk.Frame(page, bg=BG)
        top.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 5))
        label(top, "Continual training", bg=BG, size=20, bold=True).pack(side="left")
        self.train_button = flat_button(top, "Train / resume lessons", lambda: self.start("train"))
        self.train_button.pack(side="right")
        self.topic = ttk.Combobox(top, state="readonly", width=24, values=(ORDER_TOPIC, LEAF_TOPIC))
        self.topic.current(0)
        self.topic.pack(side="right", padx=7)
        self.topic.bind("<<ComboboxSelected>>", lambda _: self.refresh())
        self.curriculum_label = label(top, "Curriculum", bg=BG, color=MUTED)
        self.curriculum_label.pack(side="right")
        line = tk.Frame(page, bg=BG)
        line.grid(row=1, column=0, sticky="ew", padx=14)
        self.prompt = tk.StringVar(value=DEFAULT_PROMPT)
        label(line, "New prompt", bg=BG, bold=True).pack(side="left", padx=(0, 8))
        entry = ttk.Entry(line, textvariable=self.prompt, font=("Ubuntu", 11))
        entry.pack(side="left", fill="x", expand=True, padx=(0, 7))
        entry.bind("<Return>", lambda _: self.start("compare"))
        self.compare = flat_button(line, "Compare both", lambda: self.start("compare"), True)
        self.compare.pack(side="left")
        self.control = flat_button(line, "Inkling only", lambda: self.start("inkling-only"))
        self.control.pack(side="left", padx=(5, 0))
        bar = tk.Frame(page, bg=BG)
        bar.grid(row=2, column=0, sticky="ew", padx=14, pady=7)
        label(bar, "Recorded run", bg=BG).pack(side="left", padx=(0, 7))
        self.source = ttk.Combobox(bar, state="readonly", width=39)
        self.source.pack(side="left")
        self.source.bind("<<ComboboxSelected>>", lambda _: self.select())
        self.status = label(bar, "", bg=BG, color=MUTED, size=10)
        self.status.pack(side="left", padx=10)
        self.summary = label(page, "", bg=DARK, color="white", bold=True, size=12, padx=14, pady=9)
        self.summary.grid(row=3, column=0, padx=14, sticky="ew")
        self.tabs = ttk.Notebook(page)
        self.tabs.grid(row=4, column=0, sticky="nsew", padx=14, pady=(7, 12))
        graph = tk.Frame(self.tabs, bg=PANEL)
        self.tabs.add(graph, text="  Executed pathways  ")
        self.compare_row = tk.Frame(graph, bg=PANEL)
        self.compare_row.pack(fill="x")
        self.arm_labels = []
        for i, color in enumerate((NEURAL, ANPM)):
            self.compare_row.columnconfigure(i, weight=1, uniform="arms")
            frame = card(self.compare_row)
            frame.grid(row=0, column=i, sticky="nsew", padx=6, pady=7)
            title = label(frame, bg=PANEL, color=color, size=13, bold=True)
            title.pack(fill="x", padx=8, pady=(5, 0))
            answer = label(frame, bg=PANEL, size=11)
            answer.pack(fill="x", padx=8, pady=(3, 5))
            self.arm_labels.append((title, answer))
        self.previous_card = card(self.compare_row)
        self.previous_title = label(self.previous_card, size=13, color=MUTED, bold=True)
        self.previous_title.pack(fill="x", padx=8, pady=(5, 0))
        self.previous_answer = label(self.previous_card, size=11)
        self.previous_answer.pack(fill="x", padx=8, pady=(3, 5))
        self.control_detail = label(graph, color=NEURAL, bg=PANEL, size=10, padx=12)
        self.control_detail.pack(fill="x")
        self.bridge = label(graph, bg=PANEL, bold=True, padx=12, pady=5)
        self.bridge.pack(fill="x")
        self.canvas = tk.Canvas(graph, bg="#f4f7f4", height=260, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=8)
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.detail = label(graph, color=INK, bg=PANEL, padx=12, pady=6)
        self.detail.pack(fill="x")
        training = tk.Frame(self.tabs, bg=PANEL)
        self.tabs.add(training, text="  Teacher lessons and memory  ")
        self.lesson_note = label(training, padx=12, pady=12, size=12, bold=True)
        self.lesson_note.pack(fill="x")
        self.lessons = tk.Text(training, bg=PANEL, fg=INK, wrap="word", bd=0, padx=12, font=("Ubuntu", 12))
        self.lessons.pack(fill="both", expand=True)
        self.assets = tk.Frame(self.tabs, bg=PANEL)
        self.tabs.add(self.assets, text="  Saved outputs  ")
        self.consolidation = SleepControls(self.tabs, getattr(store, "path", store))
        self.tabs.add(self.consolidation, text="  Consolidation  ")
        self.router_teaching = RouterTrainingView(self.tabs, store)
        self.tabs.add(self.router_teaching, text="  Router teaching  ")
        self.order_page = tk.Frame(self.tabs, bg=PANEL)
        self.order_text = tk.Text(self.order_page, bg=PANEL, fg=INK, wrap="word", bd=0, padx=14, pady=9, font=("Ubuntu",12))
        self.order_text.pack(fill="both",expand=True)
        self.lesson_frames = (line, bar, self.summary)
        self.tabs.bind("<<NotebookTabChanged>>", self.change_tab)
        page.bind("<Configure>", lambda e: self.summary.configure(wraplength=max(520, e.width-64)) if e.widget == page else None)

    def change_tab(self, event):
        sleep = self.tabs.select() in (str(self.consolidation), str(self.router_teaching))
        for frame in self.lesson_frames:
            if sleep:
                frame.grid_remove()
            else:
                frame.grid()
        for control in (self.train_button, self.topic, self.curriculum_label):
            if sleep:
                control.pack_forget()
            elif not control.winfo_manager():
                control.pack(side="right", padx=7 if control == self.topic else 0)
        self.show_assets(event)

    def show(self):
        if self.tabs.select() == str(self.consolidation):
            self.consolidation.refresh()
        if not self.loaded:
            self.refresh()
            self.loaded = True

    def refresh(self, preferred=None):
        self.paths = {}
        order_mode = self.topic.get() == ORDER_TOPIC
        published = self.archive / (ORDER_STUDY if order_mode else STUDY)
        self.compare.configure(text="Compare routes" if order_mode else "Compare both")
        self.asset_folder = None
        if order_mode:
            for path in traces_in(self.archive / SCOPE_STUDY):
                self.paths["Scope test / " + read(path)["id"]] = path
        for path in traces_in(published):
            key = "Initial order study / " if order_mode else "Published / "
            self.paths[key + read(path)["id"]] = path
        if order_mode and (published/"training.json").exists():
            self.paths["Published / teacher lessons"] = published/"training.json"
        prefix = "order-" if order_mode else "curriculum-"
        for folder in sorted(self.run_root.glob(prefix+"*"), reverse=True):
            if not folder.is_dir():
                continue
            title = folder.name.removeprefix(prefix)
            traces = traces_in(folder)
            for path in traces:
                self.paths[title + " / " + read(path)["id"]] = path
            run = folder / "run.json"
            if order_mode and (folder/"training.json").exists():
                self.paths[title + " / teacher lessons"] = folder/"training.json"
            elif not order_mode and (folder/"native-curriculum.json").is_file():
                self.paths[title + " / teacher lessons"] = folder/"native-curriculum.json"
            elif not traces and run.exists():
                info = read(run)
                if info.get("mode") == "train" and info.get("status") == "complete":
                    self.paths[title + " / teacher lessons"] = run
        self.source.configure(values=list(self.paths))
        selected = next((k for k,v in self.paths.items() if preferred and v == preferred), None)
        if self.paths:
            # Open an executed pathway when the archive contains one. Deferred cases stay in the same selector.
            example = next((k for k in self.paths if k == "Scope test / leading-fee"), None)
            self.source.set(selected or example or next(iter(self.paths)))
            self.select()
            if not preferred and self.trace.get("prompt"):
                self.prompt.set(self.trace["prompt"])
        else:
            self.source.set("")
            self.trace = {}
            self.draw()
            self.previous_card.grid_remove()
            for title, answer in self.arm_labels:
                title.configure(text="")
                answer.configure(text="")
            self.summary.configure(text="Train the lessons, then compare a new prompt.")
            for field in (self.control_detail, self.bridge, self.detail):
                field.configure(text="")
            self.load_lessons(published)

    def load_lessons(self, folder):
        native_path = folder / "native-curriculum.json"
        if native_path.is_file():
            data = read(native_path)
            prompts = {row["id"]: row.get("prompt") for row in read(CURRICULA / "money-v1.json")["examples"]}
            jobs = {row["id"]: row for row in data["qualifications"]}
            budget = data.get("budget", {})
            self.lesson_note.configure(text=f'{len(data["answers"])} lessons   ·   {budget.get("taught", 0)} new   ·   '
                                      f'{budget.get("reused", 0)} recovered   ·   {budget.get("teacher_positions", 0):,} teacher positions')
            chunks = []
            for row in data["answers"]:
                job = jobs.get(row["id"], {})
                chunks.append(f"{row['id']}   /   {job.get('status', 'Pending')}\n{prompts.get(row['id'], '')}\n{row['answer']}\n"
                              f"Inkling {timing(row.get('teacher_ms'))}    Handoff {timing(row.get('durable_handoff_ms'))}    "
                              f"Qualification {timing(job.get('training_ms'))}\n{job.get('reason') or ''}")
            self.set_lesson_text(chunks)
            return
        order_report = folder / "training.json"
        linked_lessons = False
        if self.topic.get() == ORDER_TOPIC and not order_report.exists():
            original = self.archive / ORDER_STUDY / "training.json"
            decision = (self.trace.get("order_comparison") or {}).get("decision") or {}
            if original.exists() and decision.get("model") == read(original).get("version"):
                order_report = original
                linked_lessons = True
        if self.topic.get() == ORDER_TOPIC and order_report.is_file():
            data = read(order_report)
            info = data["training"]
            scope = "at acquisition" if linked_lessons else "in this run"
            self.lesson_note.configure(text=f"{len(data['lessons'])} Inkling examples    |    {info['new_teacher_calls']} new calls {scope}    |    "
                                       f"{format_size(data['model_bytes'])} router checkpoint")
            memory_file = order_report.parent / "router-memory.json"
            router_bytes = data.get("router_object_bytes")
            if router_bytes is None and memory_file.exists():
                router_bytes = read(memory_file)["decoded_router_bytes"]
            graph_bytes = data.get("final_memory",{}).get("resident_bytes")
            chunks = []
            if router_bytes is not None and graph_bytes is not None:
                chunks.append(f"Retained component sizes    Graph store {format_size(graph_bytes, exact=True)}    Loaded router {format_size(router_bytes, exact=True)}\n"
                              f"Combined estimate {format_size(graph_bytes+router_bytes, exact=True)}, excluding the interpreter, caches and teacher model.")
            for row in data["lessons"]:
                chunks.append(f"{row['id']}    {row.get('label') or 'Unresolved'}\n{row['prompt']}\n"
                              f"Inkling: {row['answer']}     {timing(row.get('elapsed_ms'))}    {row.get('positions',0)} positions")
            self.set_lesson_text(chunks)
            return
        path = folder / "run.json"
        data = read(path) if path.exists() else {}
        prefix = "Recorded lessons"
        before, after = data.get("initial_memory", {}), data.get("final_memory", {})
        rows = data.get("training", {}).get("lessons", [])
        mem = (f"{before['resident_records']} to {after['resident_records']} resident pathways   |   "
               f"{format_size(before['resident_bytes'])} to {format_size(after['resident_bytes'])} retained RAM") if before and after else ""
        self.lesson_note.configure(text=f"{prefix}   ·   {len(rows)}   {mem}" if rows else
                                   "This run measured serving only. Select a training run to inspect its teacher lessons.")
        chunks = []
        for row in rows:
            receipt, job = row["receipt"], row["completion"]
            source = "Recovered teacher answer" if receipt["reused_job"] else "New teacher answer"
            chunks.append(f"{row['id']}   /   {job['status']}\n{row['prompt']}\n{receipt['answer']['answer']}\n"
                          f"{source}    Current Inkling call {timing(receipt['teacher_wall_ms'])}    Current handoff {timing(receipt['enqueue_ms'])}\n"
                          f"Last recorded qualification {timing(job['training_ms'])}    Completed {job.get('finished_at','')}")
        self.set_lesson_text(chunks)

    def set_lesson_text(self, chunks):
        self.lessons.configure(state="normal")
        self.lessons.delete("1.0","end")
        self.lessons.insert("1.0","\n\n".join(chunks))
        self.lessons.configure(state="disabled")

    def show_assets(self, _event=None):
        if self.tabs.select() != str(self.assets) or self.asset_folder is None:
            return
        for widget in self.assets.winfo_children():
            widget.destroy()
        files = asset_files(self.asset_folder)
        if self.trace:
            recorded = {self.asset_folder / f for arm in ("anpm","inkling") for f in self.trace[arm].get("assets", [])}
            files = {key:pair for key,pair in files.items() if recorded.intersection(pair.values())}
        label(self.assets, str(self.asset_folder / "assets"), color=MUTED, size=10).pack(side="bottom", anchor="w", padx=8, pady=5)
        AssetComparison(self.assets, self.asset_folder, files).pack(fill="both", expand=True, padx=8, pady=5)

    def select(self):
        path = self.paths[self.source.get()]
        self.asset_folder = path.parent
        self.selected_id = None
        if str(self.order_page) in self.tabs.tabs():
            self.tabs.forget(self.order_page)
        self.previous_card.grid_remove()
        self.compare_row.columnconfigure(2,weight=0, minsize=0, uniform="")
        self.arm_labels[1][0].master.grid_configure(column=1)
        if path.name in ("run.json","training.json", "native-curriculum.json"):
            self.trace = {}
            self.summary.configure(text="Teacher lessons in the growing ANPM")
            for title,answer in self.arm_labels:
                title.configure(text="")
                answer.configure(text="")
            self.control_detail.configure(text="")
            self.bridge.configure(text="Select a compared prompt to inspect its executed pathways.")
            self.detail.configure(text="")
            self.draw()
            self.load_lessons(path.parent)
            self.tabs.select(1)
            return
        self.trace = read(path)
        self.prompt.set(self.trace["prompt"])
        self.tabs.select(0)
        self.summary.configure(text=self.trace["prompt"])
        for arm,(title,answer) in zip(("inkling","anpm"),self.arm_labels):
            row = self.trace[arm]
            measured = row["elapsed_ms"] is not None
            title.configure(text=f"{row['route']}    {timing(row['elapsed_ms'])}" if measured else "ANPM bypassed")
            answer.configure(text=(str(row.get("answer") or "").split("\n")[0][:95] +
                             f"    |    {row['positions']} Inkling positions") if measured else "Control run")
        control_path = path.parent / "amount-only-control.json"
        control = read(control_path) if control_path.exists() else {}
        self.control_detail.configure(text="")
        if control.get("prompt") == self.trace["prompt"] and control.get("text_matches_graph"):
            title, answer = self.arm_labels[0]
            worked = self.trace["inkling"]
            title.configure(text=f"Inkling only    {timing(control['elapsed_ms'])}")
            answer.configure(text=f"{control['answer']}    |    {control['positions']} Inkling positions")
            self.control_detail.configure(text=f"Same one-line answer in both arms. Asking Inkling for its equation took {timing(worked['elapsed_ms'])} ({worked['positions']} positions).")
        ordering = self.trace.get("order_comparison") or {}
        if ordering.get("previous_ms") is not None:
            self.previous_card.grid(row=0,column=1,sticky="nsew",padx=6,pady=7)
            self.arm_labels[1][0].master.grid_configure(column=2)
            self.compare_row.columnconfigure(2,weight=1,uniform="arms")
            self.tabs.add(self.order_page, text="  Routing evidence  ")
            self.describe_order(ordering)
            self.previous_title.configure(text=f"Earlier router    {timing(ordering['previous_ms'])}")
            self.previous_answer.configure(text=ordering["previous_route"].replace("→", "to"))
            self.arm_labels[1][0].configure(text=f"Learned router    {timing(self.trace['anpm']['elapsed_ms'])}")
            self.arm_labels[1][1].configure(text=f"{self.trace['anpm']['route'].replace('→', 'to')}  |  {self.trace['anpm']['positions']} Inkling positions")
            response = str(self.trace["anpm"].get("answer") or "").splitlines()
            grade = ordering.get("final_answer_grade") or ""
            self.control_detail.configure(text=f"Final answer   {response[0] if response else ''}    {grade}", wraplength=max(700,self.page.winfo_width()-80))
        paths = self.trace["pathways"]
        if paths and not self.trace["anpm"]["accepted"]:
            self.bridge.configure(text=f"{len(self.trace['nodes'])} graph nodes ran before fallback. " + self.trace["anpm"]["reason"],
                                  wraplength=max(600,self.page.winfo_width()-80))
        elif len(paths) >= 2:
            self.bridge.configure(text=f"{len(paths)} admitted pathways    ·    {len(self.trace['nodes'])} nodes executed    ·    "
                                       f"USD {paths[0]['output_value']} passes from {paths[0]['name']} to {paths[1]['name']}")
        elif paths:
            self.bridge.configure(text=f"{paths[0]['name']}    ·    {len(self.trace['nodes'])} nodes executed    ·    USD {paths[0]['output_value']}")
        else:
            self.bridge.configure(text=self.trace["anpm"]["reason"], wraplength=max(600,self.page.winfo_width()-80))
        self.detail.configure(text="Select a node to inspect its operands and stored contract." if paths else "No graph nodes executed on this request.")
        self.load_lessons(path.parent)
        self.draw()

    def describe_order(self, comparison):
        verdict = comparison.get("decision") or {}
        names = {"flat_fee":"fee","discount":"discount"}
        path_order = " then ".join(p["name"].lower() for p in self.trace["pathways"]) or "Deferred to Inkling"
        mentions = " then ".join(names.get(x,x) for x in verdict.get("mention_order", []))
        lines = [f"Selected execution   {path_order}",comparison.get("reason") or "",
                 f"Task grade   {comparison.get('grade') or 'Unscored'}",
                 f"Final answer grade   {comparison.get('final_answer_grade') or 'Unscored'}",
                 "",f"Earlier router   {comparison.get('previous_route')}    {timing(comparison.get('previous_ms'))}",
                 comparison.get("previous_reason") or "",
                 f"Earlier router decision time   {timing(comparison.get('previous_graph_ms'))}",
                 f"Learned router and graph time   {timing(comparison.get('learned_graph_ms'))}"]
        if mentions:
            lines.extend(["", f"Actions mentioned in the prompt   {mentions}"])
        for feature,vote in verdict.get("votes",{}).items():
            position, _, word = feature.partition(":")
            direction = "keep" if vote["direction"]=="forward" else "reverse"
            lines.append(f"“{word}” ({position})    {vote['support']} teacher examples    {direction} the mention order")
        if verdict.get("model"):
            lines.extend(["",f"Router checkpoint   {verdict['model']}"])
        self.order_text.configure(state="normal")
        self.order_text.delete("1.0","end")
        self.order_text.insert("1.0","\n".join(lines))
        self.order_text.configure(state="disabled")

    def draw(self):
        c = self.canvas
        c.delete("all")
        paths = self.trace.get("pathways", [])
        if not paths:
            return
        w,h = c.winfo_width(),c.winfo_height()
        if w < 120 or h < 80:
            return
        entries, positions = [], {}
        self.node_map = {n["id"]:n for n in self.trace["nodes"]}
        for i,p in enumerate(paths):
            x0,x1 = 6+i*w/len(paths), (i+1)*w/len(paths)-6
            c.create_rectangle(x0,6,x1,h-6,fill=PANEL,outline=EDGE)
            c.create_text(x0+12,23,text=f"Pathway {i+1}   {p['name']}",anchor="w",fill=DARK,font=("Ubuntu",12,"bold"))
            c.create_text(x0+12,46,text=f"USD {p['input_value']} in   /   USD {p['output_value']} out",anchor="w",fill=MUTED)
            ranks = {}
            for node in p["nodes"]:
                ranks[node["id"]] = max((ranks[src]+1 for src in node["inputs"] if src in ranks),default=0)
            groups = [[n for n in p["nodes"] if ranks[n["id"]]==d] for d in range(max(ranks.values())+1)]
            col = (x1-x0-22)/len(groups)
            half = min(51,(col-9)/2)
            for j,group in enumerate(groups):
                for k,n in enumerate(group):
                    x,y = x0+11+col*(j+.5), 62+(h-85)*(k+.5)/len(group)
                    positions[n["id"]] = (x,y,half)
                    entries.append((n,x,y,half,i))
        for e in self.trace["edges"]:
            if e["source"] not in positions or e["target"] not in positions:
                continue
            x,y,hw = positions[e["source"]]
            xx,yy,hh = positions[e["target"]]
            bridge = e["kind"]=="pathway"
            c.create_line(x+hw,y,xx-hh-2,yy,fill=ANPM if bridge else "#718d80",width=3 if bridge else 1.5,
                          dash=(5,3) if bridge else (),arrow="last",arrowshape=(7,8,3))
        for n,x,y,hw,i in entries:
            tag = "node"+str(i)+"_"+str(n["local_index"])
            active = n["id"] == self.selected_id
            c.create_rectangle(x-hw,y-22,x+hw,y+22,fill="#fff1d7" if active else "#daeee1",
                               outline="#975900" if active else ANPM,width=2.5 if active else 1.5,tags=tag)
            c.create_text(x,y-8,text=f"{n['local_index']}  {n['op']}",fill=INK,font=("Ubuntu",10,"bold"),tags=tag)
            c.create_text(x,y+9,text=n["value"],fill=ANPM,font=("Ubuntu",10),tags=tag)
            c.tag_bind(tag,"<Button-1>",lambda _,node=n: self.inspect(node))
            c.tag_bind(tag,"<Enter>",lambda _: c.configure(cursor="hand2"))
            c.tag_bind(tag,"<Leave>",lambda _: c.configure(cursor=""))

    def inspect(self, n):
        self.selected_id = n["id"]
        self.draw()
        upstream = [f"{self.node_map[s]['op']} [{s.rsplit('/',1)[-1]}] = {v}" for s,v in zip(n["inputs"],n["input_values"])]
        bridge = next((b for b in self.trace["bridges"] if b["target"]==n["id"]), None)
        if bridge:
            upstream = [item for src,item in zip(n["inputs"],upstream) if src != bridge["source"]]
            upstream.append("prior pathway output = "+self.node_map[bridge["source"]]["value"])
        self.detail.configure(text=f"Node {n['local_index']}   {n['op']} = {n['value']}    |    "
                                   +(", ".join(upstream) if upstream else "Bound input or stored constant")
                                   +f"\nContract {n['contract_id']}")

    def start(self, mode):
        if self.process:
            return
        prompt = self.prompt.get().strip()
        if mode != "train" and not 0 < len(prompt) <= 4096:
            self.status.configure(text="Enter a prompt of 1 to 4,096 characters.")
            return
        self.run_root.mkdir(parents=True, exist_ok=True)
        order_mode = self.topic.get() == ORDER_TOPIC
        prefix = "order-" if order_mode else "curriculum-"
        self.output = self.run_root / (prefix+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        from moc_native_workers import workers_library_path
        path = getattr(self.store, "path", self.store)
        if mode != "inkling-only" and path is None:
            self.status.configure(text="Please open a pathway store first.")
            return
        if mode == "train":
            binary = workers_library_path().with_name("anpm-order-training" if order_mode else "anpm-train")
            manifest = CURRICULA / ("money-order-teaching-v1.json" if order_mode else "money-v1.json")
            args = [str(binary), "--store", str(path), "--curriculum", str(manifest)]
            if order_mode:
                args += ["--output", str(self.output)]
            else:
                self.output.mkdir()
                self.native_report = (self.output / "native-curriculum.pending").open("w")
                args += ["--ram-guard"]
        else:
            binary = workers_library_path().with_name("anpm-order-training")
            args = [str(binary), "--mode", mode, "--panel", "order" if order_mode else "amount",
                    "--output", str(self.output), "--prompt", prompt]
            if mode != "inkling-only":
                args += ["--store", str(path)]
        self.log = (self.run_root / (self.output.name+".log")).open("w")
        try:
            self.process = subprocess.Popen(args, stdout=self.native_report or self.log,
                                            stderr=self.log if self.native_report else subprocess.STDOUT)
        except OSError as exc:
            if self.native_report:
                self.native_report.close()
                self.native_report = None
            self.log.close()
            self.status.configure(text=str(exc))
            return
        for button in (self.compare,self.control,self.train_button):
            button.configure(state="disabled")
        self.topic.configure(state="disabled")
        self.status.configure(text="Training / recovering lessons…" if mode=="train" else "Waiting for Inkling…")
        self._poll_id = self.page.after(150, self.poll)

    def _stop_poll(self, event=None):
        if self._poll_id is not None and (event is None or event.widget is self.page):
            self.page.after_cancel(self._poll_id)
            self._poll_id = None

    def poll(self):
        self._stop_poll()
        if self.process.poll() is None:
            self._poll_id = self.page.after(200, self.poll)
            return
        self.log.close()
        code = self.process.returncode
        self.process = None
        for button in (self.compare,self.control,self.train_button):
            button.configure(state="normal")
        self.topic.configure(state="readonly")
        run = self.output/"run.json"
        data = read(run) if run.exists() else {}
        training = self.output/"training.json"
        if self.native_report:
            self.native_report.close()
            report = Path(self.native_report.name)
            self.native_report = None
            if not code:
                try:
                    if read(report).get("event") != "curriculum":
                        raise ValueError("Unexpected training report format.")
                    training = self.output / "native-curriculum.json"
                    report.rename(training)
                except (OSError, ValueError, AttributeError) as exc:
                    self.status.configure(text="Unable to display the training report. " + str(exc))
                    return
        if code == 75:
            self.status.configure(text="Stopped at the RAM reserve. Completed lessons are saved.")
        elif code:
            error = data.get("error")
            if not error:
                with Path(self.log.name).open("rb") as stream:
                    stream.seek(max(0,stream.seek(0,2)-4096))
                    tail = stream.read().decode(errors="replace").strip().splitlines()
                error = tail[-1] if tail else "See "+self.log.name
            self.status.configure(text=str(error).removeprefix("RuntimeError: ")[:150])
        elif training.exists() or data.get("mode")=="train":
            self.refresh(training if training.exists() else run)
            self.status.configure(text="Training complete. The checkpoint is ready.")
        else:
            # Preview formatting is deliberately outside native comparison timing.
            from moc_curriculum_assets import save_assets
            trace = self.output / "composition-trace.json"
            preview_issue = ""
            for arm, result in ((k, v) for k,v in read(trace).items() if k in ("anpm", "inkling")):
                if result.get("answer"):
                    try:
                        save_assets(self.output, Path("assets") / arm, result["route"], result["answer"])
                    except (OSError, subprocess.SubprocessError):
                        preview_issue = " Receipt preview unavailable. Text saved."
            self.refresh(trace)
            self.tabs.select(0)
            self.status.configure(text="Warm-up excluded. " + (
                "Request timings recorded." if data["mode"]=="compare" else "Inkling control finished.") + preview_issue)
