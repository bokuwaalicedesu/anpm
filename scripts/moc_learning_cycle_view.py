"""Read-only live view of the native V2 learning coordinator."""
from datetime import datetime
import queue
import threading
import tkinter as tk
from tkinter import font, ttk

from desktop_sizes import format_size
from desktop_style import ANPM, BG, DARK, FONT, INK, MONO, MUTED, NEURAL, PANEL
from desktop_style import card, duration, flat_button, label
import moc_desktop_maintenance as native


def _caption(value):
    return str(value).replace("_", " ").strip().capitalize() if value else "—"


def _time(value, short=False):
    if not value:
        return "—"
    try:
        when = (datetime.fromisoformat(value.replace("Z", "+00:00"))
                if isinstance(value, str) else datetime.fromtimestamp(value))
        return when.astimezone().strftime("%H:%M:%S" if short else "%Y-%m-%d  %H:%M:%S %Z")
    except (TypeError, ValueError, OSError, OverflowError):
        return str(value)


def _number(value):
    return f"{value:,}" if isinstance(value, (int, float)) else "—"


def _elapsed(ms):
    if not isinstance(ms, (int, float)):
        return "—"
    return f"{ms/1000:,.2f} s" if ms >= 1000 else duration(ms)


def _cost(row):
    return (f'{_number(row.get("calls"))} calls    ·    {_number(row.get("prompt_positions"))} prompt'
            f'    ·    {_number(row.get("decode_positions"))} decode')


def _read_snapshot(service, path, mailbox):
    # Keep all three file-backed reads off the Tk thread. Independent failures
    # must stay visible and must not be displayed as a zero training cost.
    values = {}
    errors = []
    for name, method in (("Learning", "learning_status"), ("Queue", "router_status"), ("Sleep", "status")):
        try:
            result = getattr(service, method)(path)
            if not isinstance(result, dict):
                raise ValueError("No snapshot")
            values[name] = result
        except Exception as exc:
            errors.append(f"{name} · {exc}")
    mailbox.put((values, errors))


class LearningCycleView(tk.Frame):
    """C++ owns discovery, evidence, fitting, promotion and sleep policies."""

    def __init__(self, page, path, *, open_sleep, open_queue, service=native):
        super().__init__(page, bg=BG, padx=15, pady=11)
        self.path, self.service = path, service
        self._timer = None
        self._visible = False
        self._ready = queue.Queue()
        self._busy = False
        self._rows = []
        self._snapshot = None
        self._errors = []
        self._selected = None
        self.pack(fill="both", expand=True)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        self.bind("<Destroy>", self._destroy, add="+")
        header = tk.Frame(self, bg=BG)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 9))
        label(header, "Learning cycle", size=19, bold=True, bg=BG).pack(side="left")
        self.updated = label(header, size=10, color=MUTED, bg=BG)
        self.updated.pack(side="left", padx=14)
        self.update_button = flat_button(header, "Refresh", self.refresh, True)
        self.update_button.pack(side="right")
        flat_button(header, "Sleep settings", open_sleep).pack(side="right", padx=7)
        flat_button(header, "Teaching queue", open_queue).pack(side="right")

        strip = tk.Frame(self, bg=DARK, padx=4, pady=11)
        strip.grid(row=1, column=0, sticky="ew")
        self.metrics = {}
        for i, title in enumerate(("Teaching queue", "Teacher work", "Semantic model", "Consolidation")):
            strip.columnconfigure(i, weight=1, uniform="metric")
            area = tk.Frame(strip, bg=DARK, padx=10)
            area.grid(row=0, column=i, sticky="nsew")
            if i:
                tk.Frame(strip, bg="#476659", width=1).grid(row=0, column=i, sticky="nsw")
            label(area, {"Teaching queue": "Teaching queue · all", "Teacher work": "Teacher work · V2",
                         "Semantic model": "Semantic model · LSM"}.get(title, title), color="#b4d9ca", bg=DARK, size=10, bold=True).pack(fill="x")
            val = label(area, "—", color="white", bg=DARK, size=15, bold=True)
            val.pack(fill="x", pady=(3, 2))
            note = label(area, "", color="#d7e5dd", bg=DARK, size=10)
            note.pack(fill="x")
            self.metrics[title] = (val, note)

        self.issue = label(self, "", bg=BG, size=10, color="#8d4b06", wraplength=842)
        self.issue.grid(row=2, column=0, sticky="ew", pady=(4, 0))
        self.issue.grid_remove()

        panels = tk.Frame(self, bg=BG)
        panels.grid(row=3, column=0, sticky="nsew", pady=(10, 6))
        panels.rowconfigure(0, weight=1)
        panels.columnconfigure(0, weight=57, uniform="panels")
        panels.columnconfigure(1, weight=43, uniform="panels")
        left = card(panels)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        left.rowconfigure(2, weight=1)
        left.columnconfigure(0, weight=1)

        bar = tk.Frame(left, bg=PANEL)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", padx=11, pady=(10, 4))
        self.count = label(bar, "Recent lessons", bold=True, size=13)
        self.count.pack(side="left")
        self.filter = ttk.Combobox(bar, state="readonly", values=("All decisions",), width=18)
        self.filter.current(0)
        self.filter.pack(side="right")
        self.filter.bind("<<ComboboxSelected>>", lambda _: self._fill())
        self.queue_note = label(left, color=MUTED, size=10, padx=11)
        self.queue_note.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 9))
        style = ttk.Style(self)
        style.configure("Cycle.Treeview", rowheight=31, font=(FONT, 10), background=PANEL,
                        fieldbackground=PANEL, foreground=INK, borderwidth=0)
        style.map("Cycle.Treeview", background=[("selected", "#cbe7da")], foreground=[("selected", INK)])
        self.table = ttk.Treeview(left, show="headings", columns=("time", "subject", "decision", "cost"),
                                  height=5, selectmode="browse", style="Cycle.Treeview")
        for key, heading, width, minimum in (("time", "Time", 81, 72), ("subject", "Subject or request", 185, 90),
                                             ("decision", "Decision", 120, 95), ("cost", "Elapsed", 85, 70)):
            self.table.heading(key, text=heading, anchor="w")
            self.table.column(key, width=width, minwidth=minimum, stretch=key in ("subject", "decision"))
        self.table.tag_configure("tint", background="#f1f6f2")
        self.table.tag_configure("plain", background=PANEL)
        self.table.grid(row=2, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.table.yview)
        scroll.grid(row=2, column=1, sticky="ns")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.bind("<<TreeviewSelect>>", self._on_select)
        self._body = font.Font(self, font=(FONT, 10))
        self.table.bind("<Configure>", self._resize_rows)
        self.table.bind("<ButtonRelease-1>", self._resize_rows)
        self.empty = label(left, "", color=MUTED, wraplength=330)
        self.empty.grid(row=2, column=0, padx=18)
        self.empty.grid_remove()

        right = card(panels)
        right.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        self.tabs = ttk.Notebook(right)
        self.tabs.pack(fill="both", expand=True, padx=8, pady=9)
        self.texts = []
        for name in ("Lesson details", "Model update", "Sleep"):
            frame = tk.Frame(self.tabs, bg=PANEL)
            self.tabs.add(frame, text=f"  {name}  ")
            t = tk.Text(frame, font=(FONT, 11), wrap="word", bg=PANEL, fg=INK, bd=0, highlightthickness=0,
                        width=10, height=5, state="disabled", padx=11, pady=8, spacing3=2, cursor="xterm")
            scroll = ttk.Scrollbar(frame, orient="vertical", command=t.yview)
            t.configure(yscrollcommand=scroll.set)
            t.tag_configure("heading", font=(FONT, 14, "bold"), foreground=INK, spacing3=3)
            t.tag_configure("key", font=(FONT, 10, "bold"), foreground=ANPM, spacing1=8)
            t.tag_configure("code", font=(MONO, 9), foreground=NEURAL, wrap="char")
            scroll.pack(side="right", fill="y")
            t.pack(side="left", fill="both", expand=True)
            self.texts.append(t)
        self.details, self.model, self.sleep = self.texts
        self.footer = label(self, str(path), bg=BG, color=MUTED, size=9)
        self.footer.grid(row=4, column=0, sticky="ew")

    def _destroy(self, event):
        if event.widget is self:
            self.hide()

    def show(self):
        self._visible = True
        self.refresh()

    def hide(self):
        self._visible = False
        self._cancel()

    def _cancel(self):
        if self._timer is not None:
            self.after_cancel(self._timer)
            self._timer = None

    def refresh(self):
        if not self._visible:
            return
        self._cancel()
        if not self._busy:
            self._busy = True
            self.update_button.configure(state="disabled")
            self.updated.configure(text="Reading activity…")
            threading.Thread(target=_read_snapshot, args=(self.service, self.path, self._ready), daemon=True).start()
        self._receive()

    def _receive(self):
        if not self._visible:
            return
        self._timer = None
        try:
            snapshot, errors = self._ready.get_nowait()
        except queue.Empty:
            self._timer = self.after(75, self._receive)
            return
        self.update_button.configure(state="normal")
        self._busy = False
        self.updated.configure(text="Updated " + datetime.now().strftime("%H:%M:%S"))
        if snapshot != self._snapshot or errors != self._errors:
            self._snapshot, self._errors = snapshot, errors
            self._render()
        self._timer = self.after(5000, self.refresh)

    def _stat(self, name, value, hint):
        big, small = self.metrics[name]
        big.configure(text=value)
        small.configure(text=hint)

    @staticmethod
    def _write(t, headline, fields):
        was = t.yview()[0] if t.get("1.0", "1.end") == headline else 0
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", headline + "\n", "heading")
        for key, value, *style in fields:
            if value is not None and value != "":
                t.insert("end", key + "\n", "key")
                t.insert("end", str(value) + "\n", style[0] if style else "")
        t.configure(state="disabled")
        t.yview_moveto(was)

    def _render(self):
        if self._errors:
            self.issue.configure(text="\n".join(self._errors))
            self.issue.grid()
        else:
            self.issue.grid_remove()
        learning = self._snapshot.get("Learning", {})
        router = self._snapshot.get("Queue", {})
        sleep = self._snapshot.get("Sleep", {})
        cost = learning.get("training_cost") or {}
        last = learning.get("last_update") or {}
        cfg = router.get("policy") or {}
        self._stat("Teaching queue", f'{_number(router.get("pending"))} pending',
                   f'{_number(router.get("finished"))} reviewed  ·  {_number(router.get("unanswered"))} unanswered')
        self._stat("Teacher work", f'{_number(cost.get("calls"))} calls',
                   f'{_number(cost.get("prompt_positions"))} prompt  ·  {_number(cost.get("decode_positions"))} decode')
        identity = learning.get("model_id")
        model_name = identity[:12] if identity else ("No model" if learning else "Unavailable")
        self._stat("Semantic model", model_name,
                   f'{_number(learning.get("examples"))} examples  ·  {format_size(learning.get("model_bytes"))}')
        phase = _caption(sleep.get("phase")) if sleep.get("enabled") else ("Disabled" if sleep else "Unavailable")
        self._stat("Consolidation", phase,
                   f'{_number(sleep.get("pending"))} pending  ·  {_number(sleep.get("completed_cycles"))} cycles')
        self.queue_note.configure(text="Teaching " + _caption(cfg.get("mode")).lower() +
                                  "    ·    Batch " + _number(cfg.get("batch")) +
                                  "    ·    RAM reserve " + _number(cfg.get("reserve")) + "%")
        self._write(self.model, _caption(last.get("decision")) if last else "No update recorded", [
            ("Language learning", "Enabled" if learning.get("enabled") else "Disabled" if learning else "Unavailable"),
            ("Reason", last.get("reason")), ("Update duration", _elapsed(last.get("elapsed_ms"))),
            ("Active model", identity, "code"), ("Previous version", last.get("previous"), "code"),
            ("Candidate version", last.get("candidate"), "code"),
            ("Model size", format_size(learning.get("model_bytes"), exact=True)),
            ("V2 training examples", _number(learning.get("examples"))), ("V2 teacher work", _cost(cost)),
            ("Counting scope", "V2 examples and teacher work come from recorded semantic lessons. "
                               "Queue counts include older and non-semantic work. The table shows up to 100 recent lessons.")])
        result = sleep.get("last_result") or {}
        self._write(self.sleep, phase, [
            ("Admitted changes waiting", _number(sleep.get("pending"))),
            ("Completed cycles", _number(sleep.get("completed_cycles"))),
            ("Manual request", "Queued" if sleep.get("manual_pending") else None),
            ("Last decision", _caption(result.get("status"))),
            ("Serving layout", result.get("selected")), ("Reason", result.get("reason")),
            ("Last error", sleep.get("last_error")), ("Next retry", _time(sleep["retry_at"]) if sleep.get("retry_at") else None),
            ("Controls", "Open Sleep settings to change the schedule, compare layouts or request a cycle.")])
        rows = learning.get("events") or []
        if self._rows != rows or not rows:
            self._rows = rows
            filters = ("All decisions", *sorted(set(_caption(r.get("decision")) for r in rows)))
            self.filter.configure(values=filters)
            if self.filter.get() not in filters:
                self.filter.current(0)
            self._fill()

    def _fill(self):
        self.table.delete(*self.table.get_children())
        self.empty.grid_remove()
        preferred = None
        for index, row in enumerate(self._rows):
            status = _caption(row.get("decision"))
            if self.filter.get() not in ("All decisions", status):
                continue
            values = (_time(row.get("time"), True), "",
                      status, _elapsed(row.get("elapsed_ms")))
            self.table.insert("", "end", iid=str(index), values=values, tags=("tint" if index % 2 else "plain",))
            if self._selected == row:
                preferred = str(index)
        self._resize_rows()
        ids = self.table.get_children()
        self.count.configure(text=f"Recent lessons  ·  {len(ids)}")
        if ids:
            target = preferred or ids[0]
            self.table.selection_set(target)
            self.table.see(target)
            self._on_select()
        else:
            self._selected = None
            available = "Learning" in self._snapshot
            self.empty.configure(text=("Reviewed lessons will appear here. Open the teaching queue to check pending work."
                                       if available else "Learning activity is unavailable."))
            self.empty.grid()
            self._write(self.details, "No lesson selected", [
                ("Lesson details", "Select a reviewed request to see what the teacher proposed and which checks passed."),
                ("Model update", "See the active model, candidate decision and training cost in the next tab.")])

    def _resize_rows(self, _event=None):
        width = self.table.column("subject", "width") - 14
        for iid in self.table.get_children():
            row = self._rows[int(iid)]
            subject = row.get("subject")
            if not subject or subject == "Request":
                subject = row.get("prompt") or "—"
            text = " ".join(subject.split())
            if self._body.measure(text) > width:
                low, high = 0, len(text)
                while high - low > 1:
                    mid = (high + low) // 2
                    if self._body.measure(text[:mid] + "…") > width:
                        high = mid
                    else:
                        low = mid
                text = text[:low].rstrip() + "…"
            self.table.set(iid, "subject", text)

    def _on_select(self, _event=None):
        selected = self.table.selection()
        if not selected:
            return
        row = self._rows[int(selected[0])]
        self._selected = row
        self._write(self.details, _caption(row.get("decision")), [
            ("Subject", row.get("subject") if row.get("subject") != "Request" else None),
            ("Observed request", row.get("prompt")),
            ("Knowledge gap", _caption(row.get("gap"))), ("Reason", row.get("reason")),
            ("Teacher positions", _cost(row)),
            ("New examples", _number(row.get("examples"))),
            ("Review time", f'{_time(row.get("time"))}   ·   {_elapsed(row.get("elapsed_ms"))}'),
            ("Pathway contract", row.get("contract_id"), "code"),
            ("Previous version", row.get("previous"), "code"),
            ("Candidate version", row.get("candidate"), "code"),
            ("Serving version", row.get("model_id"), "code"),
            ("Teacher request ID", row.get("teacher_id"), "code")])
