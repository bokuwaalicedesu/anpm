"""Native inspection of observed finishing positions and the stage of an event."""

import tkinter as tk
from tkinter import ttk

from desktop_style import ANPM, INK, MUTED, NEURAL, PANEL, FONT, duration, label


SCOPE = {"final": "Final", "qualifying": "Qualifying", "event": "Overall event"}
BASIS = {"official": "Official placing", "crossing": "Finish-line order", "time": "Time order"}
RANK = {1: "First place", 2: "Second place"}
OUTCOMES = {
    "answer": "Requested result",
    "scope_only": "Qualifying only",
    "basis_only": "Limited evidence",
    "defer": "Deferred",
    "other": "Other local response",
}


def span_text(prompt, span):
    if isinstance(span, (list, tuple)) and len(span) == 2:
        a, b = span
        if type(a) is int and type(b) is int and 0 <= a < b <= len(prompt):
            return prompt[a:b]
    return ""


def describe_facts(evidence, prompt=""):
    fields = []
    for fact in evidence.get("facts", []):
        if not isinstance(fact, dict):
            continue
        rank = RANK.get(fact.get("rank"))
        person = fact.get("actor")
        scope = SCOPE.get(fact.get("scope")) or SCOPE.get(
            evidence.get("observed_scope")
        )
        start = fact.get("span")
        if not rank or not isinstance(person, str) or not person or not scope:
            continue
        if prompt and span_text(prompt, start) != person:
            continue
        quote = span_text(prompt, fact.get("evidence_span"))
        line = rank + " · " + scope
        if fact.get("basis") in BASIS:
            line += " · " + BASIS[fact["basis"]]
        if quote:
            line += "\n“" + quote + "”"
        fields.append((person, line))
    return fields


def group_evidence(evidence, prompt):
    lines = []
    for group in evidence.get("event_groups", ()):
        stage = SCOPE.get(group.get("stage"))
        names = [span_text(prompt, s) for s in group.get("members", [])]
        if stage and names and all(names):
            lines.append(
                stage
                + " · "
                + ", ".join(names)
                + "\n"
                + group.get("evidence", "").capitalize()
            )
    return "\n".join(lines)


def explain(evidence, prompt=""):
    if evidence.get("outcome") not in ("answer", "scope_only", "basis_only"):
        return []
    requested = SCOPE.get(evidence.get("requested_scope"), "Unspecified stage")
    observed = SCOPE.get(evidence.get("observed_scope"), "Unspecified stage")
    fields = [
        ("Question", evidence.get("question", "")),
        ("Requested stage", requested),
        ("Stage supported by the evidence", observed),
    ]
    if evidence.get("requested_basis") in BASIS:
        fields.append(("Requested measure", BASIS[evidence["requested_basis"]]))
    if evidence.get("observed_basis") in BASIS:
        fields.append(("Measure supplied by the passage", BASIS[evidence["observed_basis"]]))
    used = [word for banks in evidence.get("used_language_forms", {}).values()
            for words in banks.values() for word in words]
    if used:
        fields.append(("Learned wording used", " · ".join(dict.fromkeys(used))))
    fields.extend(describe_facts(evidence, prompt))
    groups = group_evidence(evidence, prompt)
    if groups:
        fields.append(("How the placings connect", groups))
    fields.append(("ANPM response", evidence.get("answer", "")))
    return fields


class EventResults:
    """Browse actual offline decisions, including abstentions, in the experiment overview."""

    def __init__(self, panel, study):
        from moc_research_desktop import tree, text_panel

        self.study = study
        body = tk.Frame(panel, bg=PANEL, padx=14, pady=8)
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1, uniform="thirds")
        body.columnconfigure(1, weight=2, uniform="thirds")
        body.rowconfigure(2, weight=1)
        summary = label(body, study.overview["result"], bold=True, color=INK)
        summary.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        summary.bind(
            "<Configure>",
            lambda e: summary.configure(wraplength=max(220, e.width - 15)),
        )
        bar = tk.Frame(body, bg=PANEL)
        bar.grid(row=1, column=0, sticky="ew", padx=(0, 12), pady=(0, 6))
        label(bar, "Show", size=10).pack(side="left", padx=(0, 5))
        self.filter = ttk.Combobox(
            bar, values=["All outcomes", *OUTCOMES.values()], state="readonly", width=18
        )
        self.filter.current(0)
        self.filter.pack(side="left")
        self.filter.bind("<<ComboboxSelected>>", self.refresh)
        box, self.table = tree(
            body, [("Case", 84), ("Observed outcome", 122), ("Time", 73)]
        )
        box.grid(row=2, column=0, sticky="nsew", padx=(0, 12))
        self.table.bind("<<TreeviewSelect>>", self.select)
        self.title = label(body, size=12, bold=True, color=ANPM)
        self.title.grid(row=1, column=1, sticky="ew", pady=(0, 3))
        frame, self.text = text_panel(body)
        frame.grid(row=2, column=1, sticky="nsew")
        self.text.tag_configure("actor", font=(FONT, 11, "bold"), foreground=ANPM)
        self.text.tag_configure("evidence", background="#eaf3ed")
        self.text.tag_configure("stage", foreground=NEURAL, underline=True)
        self.refresh()

    def refresh(self, _event=None):
        self.table.delete(*self.table.get_children())
        option = self.filter.get()
        for i, row in enumerate(self.study.cases):
            d = row["details"]
            label_ = OUTCOMES[d["observed"]]
            if option in ("All outcomes", label_):
                self.table.insert(
                    "",
                    "end",
                    iid=str(i),
                    values=(d["case_id"], label_, duration(d["elapsed_ms"])),
                    tags=("even",) if i % 2 == 0 else (),
                )
        visible = self.table.get_children()
        if visible:
            self.table.selection_set(visible[0])
        self.select()

    def select(self, _event=None):
        box = self.text
        box.configure(state="normal")
        box.delete("1.0", "end")
        chosen = self.table.selection()
        if not chosen:
            self.title.configure(text="No recorded cases with this outcome", fg=MUTED)
            box.configure(state="disabled")
            return
        row = self.study.cases[int(chosen[0])]
        d = row["details"]
        outcome = d["observed"]
        self.title.configure(
            text=OUTCOMES[outcome], fg=ANPM if outcome == "answer" else NEURAL
        )
        evidence = d["event_evidence"]
        prompt = d["prompt"]

        def field(heading, value):
            box.insert("end", heading + "\n", "heading")
            box.insert("end", value + "\n\n")

        for k, v in (("Request", prompt), ("ANPM response", row["predicted"])):
            field(k, v)
        base = "2.0"
        for fact in evidence.get("facts", ()):
            for name, key in (("evidence", "evidence_span"), ("actor", "span")):
                span = fact.get(key)
                if span_text(prompt, span):
                    a, b = span
                    box.tag_add(name, f"{base}+{a}c", f"{base}+{b}c")
        for marker in evidence.get("scope_markers", ()):
            span = marker.get("span") if isinstance(marker, dict) else marker
            if span_text(prompt, span):
                a, b = span
                box.tag_add("stage", f"{base}+{a}c", f"{base}+{b}c")
        if evidence:
            fields = describe_facts(evidence, prompt)
            if fields:
                field(
                    "Recorded placings",
                    "\n".join(
                        f"{actor}    {line.splitlines()[0]}" for actor, line in fields
                    ),
                )
            if evidence.get("requested_basis") in BASIS:
                field("Requested measure", BASIS[evidence["requested_basis"]])
            if evidence.get("observed_basis") in BASIS:
                field("Measure supplied by the passage", BASIS[evidence["observed_basis"]])
            words = [word for forms in evidence.get("used_language_forms", {}).values()
                     for bank in forms.values() for word in bank]
            if words:
                field("Learned wording used", " · ".join(dict.fromkeys(words)))
            group = group_evidence(evidence, prompt)
            if group:
                field("How the placings connect", group)
            field("Event evidence", d["explanation"])
        else:
            field("Route", d["explanation"])
        field(
            "Offline comparison",
            f"Before teaching   {duration(d['before_ms'])}   ·   {d['before_route']}\n"
            f"After teaching      {duration(d['elapsed_ms'])}   ·   {OUTCOMES[outcome]}",
        )
        online = d.get("online_fallback")
        if online:
            field("Original online fallback",
                  f"Inkling answered in {duration(online['wall_ms'])}. "
                  f"{online['prompt_positions']} prompt and {online['decode_positions']} decode positions.")
        field("Evaluation", row["outcome"] + "   ·   " + row["expected"])
        if d.get("grading_note"):
            field("Original benchmark key", d["grading_note"])
        box.configure(state="disabled")
        box.yview_moveto(0)
