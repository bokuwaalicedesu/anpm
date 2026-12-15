"""Inspect the persistent router teacher's queue and its most recent batch."""
from datetime import datetime
import tkinter as tk
from tkinter import ttk

from desktop_style import FONT, INK, MUTED, PANEL, flat_button, label


class RouterTrainingView(tk.Frame):
    def __init__(self, parent, store):
        super().__init__(parent, bg=PANEL, padx=15, pady=14)
        self.store = getattr(store, "path", store)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        label(self, "Automatic teaching", size=15, bold=True).grid(row=0, column=0, sticky="w")
        flat_button(self, "Refresh", self.refresh).grid(row=0, column=1)
        self.overview = label(self, "", bold=True)
        self.overview.grid(row=1, column=0, columnspan=2, sticky="w", pady=(9, 3))
        self.policy = label(self, "", color=MUTED)
        self.policy.grid(row=2, column=0, columnspan=2, sticky="w")
        self.detail = tk.Text(self, wrap="word", bg=PANEL, fg=INK, relief="flat", padx=4, pady=9,
                              font=(FONT, 11), state="disabled")
        self.detail.grid(row=3, column=0, sticky="nsew", pady=(8,0))
        scroll = ttk.Scrollbar(self, command=self.detail.yview)
        scroll.grid(row=3, column=1, sticky="nse")
        self.detail.configure(yscrollcommand=scroll.set)
        self.bind("<Map>", lambda e: self.refresh() if e.widget is self else None)

    def refresh(self):
        from moc_desktop_maintenance import router_status
        try:
            state = router_status(self.store)
            owner = getattr(self, 'maintenance', None)
            activity = owner.status() if owner else {}
            cfg = state["policy"]
        except (OSError, ValueError, TypeError) as exc:
            self.overview.configure(text="Router journal unavailable")
            self.policy.configure(text=str(exc))
            self.write("")
            return
        self.overview.configure(text=f'{state["pending"]} queued    {state["finished"]} reviewed    '
                               f'{state["unanswered"]} unanswered    {state["rules"]} active rules    Generation {state["generation"]}')
        self.policy.configure(text=f'Teaching {cfg["mode"]}   ·   Batch of {cfg["batch"]} or '
                              f'oldest lesson {cfg["max_wait"]:g} s   ·   RAM reserve {cfg["reserve"]:g}%')
        last = state.get("last_cycle") or {}
        lines = []
        if activity:
            lines.append("C++ maintenance · " + activity["decision"].replace("_", " "))
            if activity.get("error"):
                lines.append(str(activity["error"]))
            if "completed" in activity:
                lines.append(f'{activity["completed"]} reviewed during this session')
            lines.append("")
        if last.get("updated_at"):
            lines.append("Last batch  " + datetime.fromtimestamp(last["updated_at"]).astimezone().strftime("%H:%M:%S %Z"))
        from moc_teaching_loop import recent_claims
        from moc_desktop_maintenance import teaching_coverage
        try:
            topics = teaching_coverage(self.store)
            if topics:
                lines.append("Concept coverage")
                for subject, facets in sorted(topics.items()):
                    marks = [f"{w.title()} · {facets.get(w, 'open')}" for w in ("what", "why", "who", "when", "where")]
                    lines.extend([subject, "    ".join(marks), ""])
            claims = recent_claims(self.store)
            if claims:
                lines.append("Verified relationships and proposed transfers")
                for claim in claims:
                    label_text = claim["relation"]
                    if claim["domain"] == "explanation":
                        root, *parts = label_text.split("/")
                        label_text = " · ".join(["Concept " + root[:10]] + [p for p in parts if p])
                    lines.append(f'{claim["domain"]} · {label_text} · {claim["scope"]} · '
                                 f'{claim["active"]}/{claim["sources"]} verified sources')
                lines.append("")
        except (OSError, KeyError, TypeError, ValueError) as error:
            lines.append("Teaching records unavailable: " + str(error))
        for item in last.get("items", ()):
            outcome = item.get("decision", "reviewed").capitalize()
            domain = item.get("proposed_domain") or item.get("classification") or item.get("kind", "Observation")
            if item.get("five_w"):
                lines.append("Teacher proposal · awaiting independent verification")
                lines.extend(f'{key.title()} · {value}' for key,value in item["five_w"].items())
            lines.extend([f"{outcome} · {domain}", item.get("prompt",""), item.get("reason",""),
                          f'Offline teacher positions   {item.get("teacher_positions", 0)}', ""])
        for error in last.get("failed", ()):
            lines.append("Retry pending  " + error.get("reason",""))
        if state.get("bank_error"):
            lines.append("Serving generation unavailable  " + state["bank_error"])
        from moc_scene_teaching_view import scene_review, teaching_fields
        scene = scene_review(self.store)
        if scene:
            details = [f"{heading}   {value}" for heading, value in teaching_fields(scene)]
            lines[:0] = ["Latest scene edit review", *details, ""]
        if not lines:
            lines.append("Completed reviews will appear here. Each review records what Inkling proposed and whether ANPM could verify it.")
        self.write("\n".join(lines))

    def write(self, text):
        self.detail.configure(state="normal")
        self.detail.delete("1.0","end")
        self.detail.insert("end",text)
        self.detail.configure(state="disabled")
