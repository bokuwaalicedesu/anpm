"""Native input and event-driven presentation of real admissions and executions."""
from collections import deque
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import queue
import tempfile
import threading
import time
import tkinter as tk
from weakref import WeakValueDictionary
from tkinter import ttk

from desktop_style import DARK, FONT, INK, MUTED, PANEL, flat_button, label
from inkling import save_report
from moc_attachment import PngAttachment
from moc_admission import RamAdmissions, canonical
from moc_ram import ensure_dir, fsync_dir
from moc_sessions import run_directories


from moc_numeric_desktop import AMOUNT_EXAMPLE, EXAMPLE as PAIRED_PERCENTAGES

PROMPTS = (
    "A tank held 200 litres and increased by 10 percent. What is the new volume?",
    "A container started with 60 kg and grew by 17.5 percent. Give the new weight.",
    PAIRED_PERCENTAGES,
    AMOUNT_EXAMPLE,
)
FRAME_MS = 235


def route_label(run):
    if run.get("execution_route"):
        return run["execution_route"]
    if run["route"] == "moc":
        return "ANPM only"
    if run["route"] == "inkling":
        if run.get("admission", {}).get("decision") == "admitted":
            return "ANPM miss → Inkling + pathway learning"
        return "ANPM → Inkling fallback"
    return "Inference error"


def contract_key(contract):
    return hashlib.sha256(canonical(contract).encode()).hexdigest()


class MemoryLesson:
    def __init__(self, view, parent, bar, *, client=None):
        self.view = view
        self.client = client
        self.parent = view.store.path.with_name(view.store.path.name + "-experiments")
        self.previous = view.store.path.with_name(view.store.path.name + "-sessions")
        self.sessions = {}
        self.open_stores = WeakValueDictionary()
        self.events = queue.Queue()
        self.busy = False
        self.last_source = None
        self.frame_ms = FRAME_MS
        self.last_run = None
        self.clear_trace()
        self.new_button = flat_button(bar, "New isolated experiment", self.new_experiment)
        self.new_button.grid(row=0, column=5, padx=(8, 0))
        panel = self.panel = tk.Frame(parent, bg=PANEL, padx=10, pady=5)
        panel.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 7))
        panel.columnconfigure(1, weight=1)
        label(panel, "Question", bold=True, color=INK).grid(row=0, column=0, padx=(0, 8))
        self.prompt = ttk.Combobox(panel, values=PROMPTS, font=(FONT, 11))
        self.prompt.set(PROMPTS[0])
        self.prompt.grid(row=0, column=1, sticky="ew")
        self.prompt.bind("<Return>", lambda _: self.submit())
        self.attachment = PngAttachment(panel)
        self.attachment.grid(row=0, column=2, padx=(6, 0))
        self.ask = flat_button(panel, "Ask", self.submit, True)
        self.ask.grid(row=0, column=3, padx=(8, 0))
        self.status = label(panel, "", size=10, color=MUTED)
        self.status.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(3, 0))
        self.panel.grid_remove()

    def clear_trace(self):
        self.gate = {}
        self.key = None
        self.frames = deque()
        self.frames_shown = []
        self.trace_values = {}
        self.transfers = {}
        self.component_links = {}
        self.pending_transfers = {}
        self.policy_calls = {}
        self.pending_policy = {}
        self.validation = {}
        self.hidden = set()
        self.lit = set()
        self.active_key = None
        self.before_nodes = set()
        self.answer = None
        self.engine = None
        self.route = None
        self.message = ""
        self.elapsed = None
        self.finished = False
        self.next_frame = 0
        self.export_note = ""
        self.export_ms = None
        self.question = None

    def list_sources(self):
        self.sessions = {}
        for parent, label in ((self.parent, "Experiment"), (self.previous, "Prior session")):
            for path, instant in reversed(list(run_directories(parent))):
                title = f"{label} · {instant.astimezone():%m-%d %H:%M:%S} · {path.name[17:]}"
                self.sessions[title] = path
        return list(self.sessions)

    def get_store(self, source, live):
        if source == live:
            return self.view.store
        path = self.sessions.get(source)
        if path is None:
            return None
        store = self.open_stores.get(path)
        if store is None:
            main = self.view.store
            options = ({key: getattr(main, key) for key in
                        ("budget_bytes", "sync_policy", "batch_size", "root_policies", "operation_policies")}
                       if isinstance(main, RamAdmissions) else {})
            store = RamAdmissions(path, **options)
            self.open_stores[path] = store
        return store

    def new_experiment(self):
        if self.busy:
            return
        ensure_dir(self.parent)
        prefix = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-")
        path = Path(tempfile.mkdtemp(prefix=prefix, dir=self.parent))
        fsync_dir(self.parent)
        self.list_sources()
        self.view.source.set(next(k for k, p in self.sessions.items() if p == path))
        self.view.set_mode("3D")
        self.view.show()
        self.view.inspector.select(self.view.request_fields.master)
        self.prompt.focus_set()

    def source_changed(self, name, active):
        if self.last_source != name and not self.busy:
            self.clear_trace()
            self.last_run = None
            self.attachment.clear()
            self.prompt.set(PROMPTS[0])
            self.last_source = name
            self.status.configure(text="Ask a question to watch the inference route and its executed nodes.")
            self.update_inspector()
        tab = self.view.request_fields.master
        if isinstance(active, RamAdmissions) and active.path.parent != self.previous:
            self.panel.grid()
            self.view.inspector.add(tab, text="Live request")
        else:
            self.panel.grid_remove()
            self.view.inspector.hide(tab)

    def set_status(self, text):
        self.status.configure(text=text)

    def submit(self):
        if self.busy:
            return
        prompt = self.prompt.get().strip()
        if not prompt or len(prompt) > 4096:
            self.set_status("Enter a question of 1 to 4,096 characters.")
            return
        store = self.view.active_store
        if not isinstance(store, RamAdmissions) or store.path.parent == self.previous:
            return
        self.clear_trace()
        self.question = prompt
        self.before_nodes = set(self.view.full_projection.nodes)
        self.busy = True
        self.attachment.set_enabled(False)
        self.last_run = None
        self.set_status("Binding the question to a concept…")
        self.update_inspector()
        self.view.inspector.select(self.view.request_fields.master)
        for button in (self.ask, self.new_button, self.view.refresh, self.view.source, self.prompt, self.view.focus_path, self.view.layer_picker):
            button.configure(state="disabled")
        self.view.draw()
        self.view.inspect()
        threading.Thread(target=self._worker, args=(prompt, store, self.attachment.path), daemon=True).start()
        self.view.page.after(16, self._tick)

    def _worker(self, prompt, store, image):
        try:
            from moc_client import ask_moc
            start = time.perf_counter()
            evidence = {"image": image} if image else {}
            run = (self.client or ask_moc)(prompt, admissions_path=store, on_event=self._observe, save=False, **evidence)
            elapsed = (time.perf_counter()-start)*1000
            self.events.put(("result", (run, elapsed)))
        except Exception as exc:
            self.events.put(("error", str(exc)))
            return
        export_start = time.perf_counter()
        try:
            save_report(store.path / "requests" / (run["id"] + ".json"),
                        {"schema": "anpm.memory-request.v1", "route_label": route_label(run),
                         "request_wall_ms": elapsed, "timing_scope": "ask_moc with observation, before trace export and display pacing",
                         "trace": run})
        except (OSError, ValueError, TypeError) as exc:
            self.events.put(("saved", (None, f"Could not write request trace: {exc}")))
        else:
            self.events.put(("saved", ((time.perf_counter()-export_start)*1000, "")))

    def show_inference_result(self,run):
        """Inspect the actual completed Inference request in the same persistent store."""
        self.clear_trace()
        self.last_run = run
        self.question = run.get("prompt")
        if self.question:
            display = self.question
            if run.get("variant") in ("actor_projection", "event_scope"):
                # Keep offsets stable when flattening one character in a single-line control.
                display = display.replace("\n", " ")
            self.prompt.set(display)
        self.route = route_label(run)
        self.answer = run.get("answer")
        if (run.get("accepted") and run.get("route") == "moc") or run.get("route_kind") == "hybrid_subtasks":
            for stage in run.get("stages",[]):
                d = stage.get("details",{})
                if "dendrite" in d or stage.get("name")=="context_call":
                    self._stage(stage)
                elif stage.get("status")=="ok" and d.get("node_id") and not d.get("candidate_only"):
                    self.trace_values[d["node_id"]]=d
                    self.lit.add(d["node_id"])
            self.confirm_policy_transfers()
            for receiver,(key,transfer) in self.pending_transfers.items():
                dendrite=self.view.full_projection.dendrites[key]
                if receiver in self.lit and dendrite.sender in self.lit:
                    self.transfers[key]=transfer
        self.record_numeric_transfers(run)
        self.record_planner_transfer(run)
        self.record_goods_build(run)
        self.record_discrete_execution(run)
        if self.transfers:
            self.view.focus_connection(next(iter(self.transfers)))
        self.set_status("Latest Inference request · "+self.route)
        self.view.draw()
        self.view.inspect()
        self.update_inspector()

    def record_discrete_execution(self, run):
        if run.get("route") == "moc" and run.get("accepted"):
            for item in run.get("stages", ()):
                if item.get("name") == "event_scope" and item.get("status") == "ok":
                    from moc_event_graph_view import mark_execution as mark_event
                    mark_event(self, run.get("prompt", ""), item.get("details") or {})
                if item.get("name") == "role_projection" and item.get("status") == "ok":
                    from moc_role_graph_view import mark_execution
                    mark_execution(self, item.get("details") or {})
        if (run.get("route") == "moc" and run.get("accepted")
                and run.get("variant") in ("learned_interval", "learned_integer_relation", "learned_port_binding", "learned_fixed_factor", "three_port_expression")):
            from moc_numeric_graph_view import mark_execution
            mark_execution(self, run)

    def record_goods_build(self, run):
        """Identify components used to construct an app from a completed linker trace."""
        trace = run.get("goods_app")
        if not (trace and run.get("accepted") and run.get("route") == "moc" and trace.get("links")):
            return
        names = {}
        for root in trace.get("roots", ()):
            key = root.get("graph_id")
            node = self.view.full_projection.nodes.get(key)
            decoded = node.record.decoded if node and node.record else None
            if not (decoded and decoded.get("source_id") == root.get("source_id")
                    and decoded.get("kind") == root.get("root")):
                return
            names[key] = node.title
        if len(names) != 3:
            return
        parameters = {"input:unit_price_cents": "Unit price from the app input",
                      "input:quantity": "Quantity from the app input",
                      "input:rate_bps": "Tax rate from the app input", "spec:fixed_rate": "Fixed tax rate from the brief"}
        for wire in trace["links"]:
            source, target, port = wire.get("source"), wire.get("target"), wire.get("port")
            if target not in names or not isinstance(port, str):
                continue
            sender = names.get(source) or parameters.get(source)
            if sender is None:
                continue
            detail = f"{sender} → {names[target]} ({port})"
            self.component_links.setdefault(target, []).append(detail)
            if source in names:
                self.component_links.setdefault(source, []).append(detail)
        self.lit.update(self.component_links)

    def record_planner_transfer(self, run):
        from moc_context_links import contract_id
        plan = run.get("planner") or {}
        if not (run.get("accepted") and run.get("route") == "moc" and plan.get("kind") == "conditional"):
            return
        steps = {step["op"]: step for step in plan["steps"]}
        call, result = steps.get("resolve_subtotal", {}), steps.get("multiply_price", {})
        if call.get("method") != "dendrite" or result.get("status") != "executed":
            return
        for key, d in self.view.full_projection.dendrites.items():
            if (d.planner and call.get("source_contract") and call.get("target_contract")
                    and call.get("node_id") == d.receiver == result.get("node_id")
                    and (contract_id(call["source_contract"]), contract_id(call["target_contract"]), call.get("role"),
                         call.get("input_type"), call.get("output_type")) ==
                        (d.link.parent,d.link.target,d.link.role,d.link.input_type,d.link.output_type)):
                price, count = result["inputs"]
                self.transfers[key] = dict(value=f"{count} bags at USD {price} each",
                                           adapter="Selected branch count and explicit user price")
                self.lit.update((d.sender,d.receiver))

    def record_numeric_transfers(self,run):
        trace=run.get("context_trace")
        if not (run.get("accepted") and run.get("route")=="moc" and isinstance(trace,dict)):
            return
        for row in trace.get("numeric_transfers",[]):
            if not isinstance(row,dict) or row.get("value") is None:
                continue
            for key,d in self.view.full_projection.dendrites.items():
                if not d.expression:
                    continue
                if (row.get("role"),row.get("parent"),row.get("target"),row.get("source_id"),row.get("target_id"))!=(
                        d.link.role,d.link.parent,d.link.target,d.sender,d.receiver):
                    continue
                value=str(row["value"])
                if row.get("unit"):
                    value+=" "+str(row["unit"])
                self.transfers[key]=dict(value=value,adapter="Observed common expression result delivered to the linked operation")
                self.lit.update((d.sender,d.receiver))

    def confirm_policy_transfers(self):
        from fractions import Fraction
        for key,(d,inputs) in list(self.pending_policy.items()):
            if not all(port in self.trace_values for port in d.input_ports):
                continue
            try:
                same=all(Fraction(str(self.trace_values[port]["output_value"]))==Fraction(str(inputs[name]))
                         for port,name in zip(d.input_ports,("base","rate"),strict=True))
            except (ValueError,TypeError,KeyError,ZeroDivisionError):
                same=False
            if same:
                base=f"{inputs['base']} {inputs['unit']}"
                rate=f"{inputs['rate']}%"
                self.transfers[key]=dict(value=f"{base}, {rate}",ports=dict(zip(d.input_ports,(base,rate),strict=True)))
                self.policy_calls[d.link]=self.transfers[key]["value"]
            del self.pending_policy[key]

    def _observe(self, event):
        # The native token journal can issue thousands of events. The graph needs only these stages.
        if event.get("kind") == "stage":
            s = event["stage"]
            if s["name"] in ("native", "admission","context_call") or "node" in s["details"] or "dendrite" in s["details"]:
                self.events.put(("stage", s))

    def _stage(self, stage):
        name, details = stage["name"], stage["details"]
        if name=="context_call" and stage["status"]=="ok":
            inputs = details.get("inputs",{})
            for key,d in self.view.full_projection.dendrites.items():
                if d.policy and d.link.__dict__ in details.get("calls",[]) and {"base","unit","rate"} <= inputs.keys():
                    self.pending_policy[key]=(d,inputs)
        elif name == "plan" and "dendrite" in details:
            edge_status = details["dendrite"]
            if stage["status"] == "ok" and edge_status.get("registered") and edge_status.get("used"):
                binding = details.get("bindings",{})
                for edge in details.get("edges",[]):
                    if edge.get("role")!=edge_status.get("role") or binding.get("number") is None:
                        continue
                    for d in self.view.full_projection.dendrites.values():
                        if (d.link.role,d.sender,d.receiver) == (edge["role"],edge["from"],edge["to"]):
                            self.pending_transfers[d.receiver] = (d.key,{
                                "value":f"{binding['number']} °{binding['source_unit']}",
                                "adapter":edge.get("adapter","Typed pathway binding")})
        elif name == "admission":
            self.gate = details
            decision = details["decision"]
            if "contract" in details:
                self.key = contract_key(details["contract"])
            if decision == "hit":
                self.engine = "ANPM"
                self.route = details.get("execution_route", "ANPM clarification" if
                                         details.get("contract",{}).get("domain") == "clarification" else "ANPM only")
                if self.key not in self.view.projection.nodes:
                    self.view.show(reveal_key=self.key)
                self.set_status("ANPM found an admitted pathway.")
            elif decision in ("miss", "unrecognized", "unavailable"):
                self.engine = "Inkling"
                self.route = "ANPM miss → Inkling" if decision == "miss" else "ANPM → Inkling fallback"
                self.set_status(self.route + " · " + stage["label"])
            elif decision == "admitted":
                self.engine = "Inkling"
                self.route = "ANPM miss → Inkling + pathway learning"
                # The write has succeeded. Hide new items until displayed in dependency order.
                record = self.view.active_store.lookup_execution(details["contract"])
                if record and record.get("graph"):
                    root = "domain:" + details["contract"]["domain"]
                    ids = [root, self.key, *(f"{self.key}/{i}" for i in range(len(record["graph"]["nodes"])))]
                    self.hidden = set(ids) - self.before_nodes
                    self.frames.extend(("form", k, self.validation.get(k, {})) for k in ids if k in self.hidden)
                self.view.show(reveal_key=self.key)
                self.next_frame = time.monotonic() + self.frame_ms/1000
                self.set_status(self.route + " · forming the admitted graph.")
            elif decision == "rejected":
                self.route = "ANPM → Inkling fallback"
                self.message = details.get("reason", "The candidate did not pass validation.")
            self.update_inspector()
        elif name == "native" and stage["status"] == "executed":
            self.answer = details.get("output")
            self.engine = "Inkling"
            self.set_status("Inkling answered · validating a candidate." if details.get("qualifying_pathway", True)
                            else "Inkling answered after ANPM deferred.")
            self.update_inspector()
        elif "node" in details and self.key:
            key = details.get("node_id") or f"{self.key}/{details['node']}"
            if details.get("candidate_only"):
                self.validation[key] = details
            elif stage["status"] == "ok":
                if key in self.pending_transfers:
                    link_key, transfer = self.pending_transfers.pop(key)
                    self.frames.append(("transfer",link_key,transfer))
                self.frames.append(("execute", key, details))

    def _tick(self):
        while True:
            try:
                kind, data = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "stage":
                self._stage(data)
            elif kind == "result":
                run, self.elapsed = data
                self.last_run = run
                if (run.get("planner") or {}).get("dendrite_publication") == "qualified":
                    self.view.show()
                self.record_numeric_transfers(run)
                self.record_planner_transfer(run)
                self.record_goods_build(run)
                self.record_discrete_execution(run)
                self.route = route_label(run)
                self.answer = run.get("answer")
                self.engine = {"moc":"ANPM", "inkling":"Inkling", "hybrid":"ANPM + Inkling", "error":"Inference error"}.get(run["route"], run["route"])
                if run["route"] == "error":
                    self.message = next((s["details"]["error"] for s in reversed(run["stages"])
                                         if "error" in s["details"]), "Inference failed.")
                if self.transfers or self.component_links:
                    self.view.draw()
                    self.view.inspect()
                self.update_inspector()
            elif kind == "saved":
                self.export_ms, self.export_note = data
                self.finished = True
            elif kind == "error":
                self.finished = True
                self.message = data
                self.engine = "Inference error"
        now = time.monotonic()
        if self.frames and now >= self.next_frame:
            action, key, details = self.frames.popleft()
            self.hidden.discard(key)
            if action=="transfer":
                self.transfers[key] = details
                self.set_status("Dendrite carried "+details["value"])
            else:
                self.lit.add(key)
                self.active_key = key
            self.frames_shown.append((action, key))
            if action == "execute":
                self.trace_values[key] = details
                self.confirm_policy_transfers()
            node = self.view.full_projection.nodes.get(key)
            if node:
                text = ("Admitting " if action == "form" else "Executed ") + node.title
                if "output_value" in details:
                    text += " = " + str(details["output_value"])
                self.set_status(f"{self.route} · {text} · paced trace")
            self.view.draw()
            if self.view.selected_link is not None:
                self.view.inspect()
            self.update_inspector()
            self.next_frame = now + self.frame_ms/1000
        if self.finished and not self.frames:
            self.finish()
        else:
            self.view.page.after(16, self._tick)

    def finish(self):
        self.busy = False
        self.attachment.set_enabled(True)
        self.view.source.configure(state="readonly")
        self.view.focus_path.configure(state="readonly")
        self.view.layer_picker.configure(state="readonly")
        for button in (self.ask, self.new_button, self.view.refresh, self.prompt):
            button.configure(state="normal")
        if self.gate.get("decision") == "admitted" and self.question == PROMPTS[0]:
            self.prompt.set(PROMPTS[1])
        summary = self.route or self.engine or "Request ended"
        if self.elapsed is not None:
            summary += f" · {self.elapsed:,.2f} ms"
        if self.trace_values:
            summary += f" · {len(self.trace_values)} nodes executed"
        if self.message or self.export_note:
            summary += " · " + (self.message or self.export_note)
        self.set_status(summary)
        self.update_inspector()

    def update_inspector(self):
        rows = []
        if self.question:
            rows.append(("Question", self.question))
        if self.policy_calls:
            rows.append(("Incoming policy connection","\n".join(f"{link.role} · {value}" for link,value in self.policy_calls.items())))
        if self.transfers:
            rows.append(("Dendrites used","\n".join(f"{self.view.full_projection.dendrites[k].title}  ·  {v['value']}"
                       for k,v in self.transfers.items() if k in self.view.full_projection.dendrites)))
        if self.component_links:
            wires = dict.fromkeys(wire for group in self.component_links.values() for wire in group)
            rows.append(("Connections used to build this app", "\n".join(wires)))
        if self.route:
            rows.append(("Request route", self.route))
        if self.answer:
            rows.append(("Answer", self.answer))
        if self.trace_values:
            values = [f"{d['node']}  {d['operation']}   →   {d['output_value']}" for d in self.trace_values.values()]
            rows.append(("Executed nodes · in order", "\n".join(values)))
        if self.elapsed is not None:
            rows.append(("Measured request", f"{self.elapsed:,.3f} ms before trace export and display pacing"))
        if self.export_ms is not None:
            rows.append(("Request trace export", f"{self.export_ms:,.3f} ms to write and sync the observation file"))
        if self.last_run and {"prompt_rows","decode_rows"} <= self.last_run.keys():
            rows.append(("Inkling positions", f"{self.last_run['prompt_rows']} prompt · {self.last_run['decode_rows']} decode"))
        if self.gate:
            rows.append(("Admission", self.gate["decision"]))
        if self.message:
            rows.append(("Details", self.message))
        if self.export_note:
            rows.append(("Request trace", self.export_note))
        self.view.write(self.view.request_fields, rows or [("Current session", "Submit a question to see its answer and execution trace.")])
