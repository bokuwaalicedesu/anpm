"""Native Training panel for this store's consolidation policy and worker."""
from datetime import datetime
import tkinter as tk
from tkinter import ttk

from desktop_sizes import format_size
from desktop_style import ANPM, MUTED, card, duration, flat_button, label


class SleepControls(ttk.Frame):
    def __init__(self, parent, store_path, service=None):
        super().__init__(parent)
        self.path = store_path
        self.service = service
        self.timer = None
        self.page_visible = True
        self.vars = {k: tk.StringVar(self) for k in (
            "mode", "min_changes", "idle_seconds", "window_start", "window_end", "timezone")}
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        settings = card(self)
        settings.grid(row=0, column=0, sticky="nsew", padx=(9, 4), pady=8)
        settings.columnconfigure(1, weight=1)
        label(settings, "Consolidation policy", size=14, bold=True).grid(
            row=0, column=0, columnspan=2, sticky="ew", padx=13, pady=(9, 6))
        labels = ("Trigger", "Admitted changes", "Idle seconds", "Window start", "Window end", "Time zone")
        for row, (key, caption) in enumerate(zip(self.vars, labels), 1):
            label(settings, caption, color=MUTED).grid(row=row, column=0, sticky="w", padx=13, pady=2)
            if key == "mode":
                field = ttk.Combobox(settings, textvariable=self.vars[key], values=("automatic", "manual"), state="readonly")
            else:
                field = ttk.Entry(settings, textvariable=self.vars[key], width=16)
            field.grid(row=row, column=1, sticky="ew", padx=(0,13), pady=2)
        label(settings, "Use HH:MM for a daily window. An end before the start crosses midnight. Leave both blank for any time.",
              color=MUTED, size=10, wraplength=310).grid(row=7, column=0, columnspan=2, sticky="w", padx=13, pady=6)
        self.save = flat_button(settings, "Save policy", self.save_policy)
        self.save.grid(row=8, column=0, columnspan=2, sticky="w", padx=13, pady=(2,8))
        state = card(self)
        state.grid(row=0, column=1, sticky="nsew", padx=(4,9), pady=8)
        state.columnconfigure(0, weight=1)
        self.headline = label(state, "Sleep worker", size=14, bold=True)
        self.headline.grid(row=0, column=0, sticky="ew", padx=13, pady=(9, 4))
        self.counts = label(state, "", color=ANPM, bold=True)
        self.counts.grid(row=1, column=0, sticky="ew", padx=13)
        self.receipt = label(state, "", wraplength=350)
        self.receipt.grid(row=2, column=0, sticky="ew", padx=13, pady=8)
        self.now = flat_button(state, "Sleep now", self.request_sleep, True)
        self.now.grid(row=3, column=0, sticky="w", padx=13, pady=(2, 4))
        self.help = label(state, "Queues a background cycle for this store. Manual runs wait for active requests and the RAM reserve.",
                          wraplength=350, size=10, color=MUTED)
        self.help.grid(row=4, column=0, sticky="ew", padx=13, pady=4)
        self.feedback = label(state, "", wraplength=350, size=10)
        self.feedback.grid(row=5, column=0, sticky="ew", padx=13, pady=(4,8))
        self.bind("<Map>", self.on_map)
        self.bind("<Unmap>", self.stop_polling)
        self.bind("<Destroy>", self.stop_polling)
        self.bind("<Configure>", lambda e: self.reflow(e.width) if e.widget == self else None)

    def reflow(self, width):
        for widget in (self.receipt, self.help, self.feedback):
            widget.configure(wraplength=max(160, width//2-46))

    def backend(self):
        if self.service is None:
            import moc_desktop_maintenance
            self.service = moc_desktop_maintenance
        return self.service

    def on_map(self, event):
        if event.widget != self:
            return
        try:
            for k,v in self.backend().policy(self.path).items():
                if k in self.vars:
                    self.vars[k].set(v)
        except (OSError, ValueError, ImportError) as exc:
            self.feedback.configure(text=f"Unable to read sleep policy · {exc}")
        self.refresh()

    def stop_polling(self, event=None):
        if event is not None and event.widget != self:
            return
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None

    def save_policy(self):
        try:
            values = {k: v.get().strip() for k,v in self.vars.items()}
            values["min_changes"] = int(values["min_changes"])
            values["idle_seconds"] = float(values["idle_seconds"])
            self.backend().configure(self.path, **values)
        except (OSError, ValueError, ImportError, KeyError) as exc:
            self.feedback.configure(text=f"Unable to save policy · {exc}")
            return
        self.feedback.configure(text="Saved for this store.")
        self.refresh()

    def request_sleep(self):
        try:
            self.backend().request(self.path)
        except (OSError, ValueError, ImportError, RuntimeError) as exc:
            self.feedback.configure(text=f"Unable to queue sleep · {exc}")
            return
        self.feedback.configure(text="Manual sleep requested.")
        self.refresh()

    def refresh(self):
        self.stop_polling()
        try:
            state = self.backend().status(self.path)
            enabled = state["enabled"]
            phase = str(state["phase"]).replace("_", " ").capitalize() if enabled else "Disabled for this store"
            self.headline.configure(text=f"Sleep worker · {phase}")
            retry = state["phase"] == "retry scheduled"
            self.now.configure(text="Retry sleep now" if retry else "Sleep now",
                               state="normal" if enabled and (retry or not state["manual_pending"]) else "disabled")
            cycles = state["completed_cycles"]
            count = state["pending"]
            self.counts.configure(text=f"{count} pending {'change' if count == 1 else 'changes'}   ·   "
                                  f"{cycles} completed {'cycle' if cycles == 1 else 'cycles'}")
            last = state.get("last_result") or {}
            parts = []
            if state.get("manual_pending"):
                parts.append("Manual request queued.")
            if state.get("last_error"):
                parts.append(str(state["last_error"]))
            if state.get("retry_at"):
                when = datetime.fromtimestamp(state["retry_at"]).astimezone().strftime("%H:%M:%S %Z")
                parts.append(f"Retry at {when}.")
            if last:
                decision = str(last.get("status", "completed")).replace("_", " ").capitalize()
                comparison = last.get("graph_comparison")
                component = last.get("component_consolidation") or {}
                rows = component.get("candidates", ())
                selected = next((row for row in rows if row["layout"] == component.get("selected")), None)
                if selected:
                    old = rows[0]
                    parts.append(f"Receipt component · {old['code_bytes']} → {selected['code_bytes']} instruction bytes")
                    parts.append(f"Stored record · {format_size(old['record_bytes'], exact=True)} to {format_size(selected['record_bytes'], exact=True)}")
                    parts.append(f"App generation p95 · {old['p95_us']:.1f} → {selected['p95_us']:.1f} µs")
                elif comparison:
                    name = comparison["candidate_layout"].replace("_", " ").replace("+", " + ")
                    parts.append(f"Layout evaluated · {name} ({comparison['basis']})")
                    parts.append(f"Packed graph · {format_size(comparison['reference_bytes'], exact=True)} incumbent to "
                                 f"{format_size(comparison['candidate_bytes'], exact=True)} candidate")
                    before_ns, after_ns = comparison["reference_kernel_ns"], comparison["candidate_kernel_ns"]
                    if before_ns is not None and after_ns is not None:
                        parts.append(f"C++ arithmetic · {before_ns:.1f} → {after_ns:.1f} ns per root (median)")
                if last.get("selection_policy"):
                    selected = str(last.get("selected", "incumbent")).replace("_", " ").replace("+", " + ")
                    parts.append("Serving layout · " + selected)
                parts.append("Last cycle · " + decision + ("\n" + str(last["reason"]) if last.get("reason") else ""))
                if last.get("trigger"):
                    n = len(rows) if rows else last.get("candidate_count", 0)
                    parts.append(f"{last['trigger'].capitalize()} · {last.get('changes', 0)} changes · "
                                 f"{n} {'layout' if n == 1 else 'layouts'}")
                if last.get("elapsed_ms") is not None:
                    parts.append("Cycle time · " + duration(last["elapsed_ms"]))
            else:
                parts.append("No completed cycle recorded.")
            self.receipt.configure(text="\n".join(parts))
        except (OSError, ValueError, ImportError, KeyError) as exc:
            self.headline.configure(text="Sleep worker · unavailable")
            self.receipt.configure(text=str(exc))
            self.now.configure(state="disabled")
        if self.page_visible and self.winfo_ismapped():
            self.timer = self.after(1500, self.refresh)
