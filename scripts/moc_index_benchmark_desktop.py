"""Native inspector for the published packed-index measurements."""
import json
import tkinter as tk
from tkinter import ttk

from desktop_sizes import format_size
from desktop_style import DARK, FONT, INK, MUTED, PANEL, label


STUDY = "2026-12-12-packed-index/results.json"


class IndexBenchmark(tk.Frame):
    def __init__(self, parent, archive):
        super().__init__(parent, bg=PANEL)
        self.path = archive / STUDY
        self.revision = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        self.title = label(self, "Packed index benchmark", size=12, bold=True)
        self.title.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))

        self.table = ttk.Treeview(self, columns=("measure", "python", "python_frozen", "cpp"), show="headings",
                                  height=5, selectmode="none", takefocus=False)
        for key, title, width in (("measure", "Measure", 105), ("python", "Python live", 82),
                                  ("python_frozen", "Python frozen", 92), ("cpp", "C++ frozen", 86)):
            self.table.column(key, width=width, minwidth=60, anchor="w")
            self.table.heading(key, text=title, anchor="w")
        self.table.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 4))
        body = tk.Frame(self, bg=PANEL)
        body.grid(row=2, column=0, sticky="nsew")
        self.notes = tk.Text(body, bg=PANEL, fg=INK, font=(FONT, 11), padx=10, pady=3,
                             borderwidth=0, wrap="word", width=1, height=4, state="disabled")
        scroll = ttk.Scrollbar(body, command=self.notes.yview)
        scroll.pack(side="right", fill="y")
        self.notes.configure(yscrollcommand=scroll.set)
        self.notes.pack(fill="both", expand=True)
        self.notes.tag_configure("heading", foreground=DARK, font=(FONT, 11, "bold"), spacing1=7)
        self.notes.tag_configure("body", foreground=INK, spacing3=4)
        self.notes.tag_configure("status", foreground=MUTED)
        self.bind("<Map>", self.refresh)

    def refresh(self, _event=None):
        """Only read the archived result when the panel is used and its file has changed."""
        try:
            stat = self.path.stat()
            revision = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
            if self.revision == revision:
                return
            sample = json.loads(self.path.read_bytes())
            if sample["schema"] != "anpm.packed-index-study.v1":
                raise ValueError("Unrecognized study format")
            count = sample["count"]
            arms = [sample["rows"][key] for key in ("python", "python_frozen", "cpp")]
            rows = [("Resident RAM", *(format_size(a['ram_bytes']) for a in arms))]
            for name, metric in (("Contract median", "lookup_p50_ns"), ("Contract p95", "lookup_p95_ns"),
                                 ("ID median", "id_p50_ns"), ("ID p95", "id_p95_ns")):
                rows.append((name, *(f"{a[metric] / 1000:.2f} µs" for a in arms)))
            oven = sample["oven"]
            total = oven["entry_bytes"]
            key, graph = oven["contract_id_bytes"], oven["graph_bytes"]
            notes = [
                (f"Oven · {total:,} B in the Python index",
                 f"{key:,} B contract ID   +   {graph:,} B graph   +   {total-key-graph:,} B object overhead"),
                ("What the overhead holds",
                 f"{oven['resident_tuple_bytes']:,} B   Record tuple and its field references\n"
                 f"{oven['key_header_bytes']:,} B   Contract ID bytes-object overhead\n"
                 f"{oven['nodes_header_bytes']:,} B   Opcode buffer bytes-object overhead\n"
                 f"{oven['edges_header_bytes']:,} B   Operand buffer bytes-object overhead"),
                ("Python storage", "Each bytes object has a header and trailing zero byte. "
                 "The tuple holds references to the program, opcodes, operands and shared qualification flag."),
                ("Warm hit latency", "Contract lookups hash the supplied contract. ID lookups start with its full hexadecimal digest. "
                 "Both return decoded execution records. C++ includes the Python bridge. P95 is the 95th percentile."),
                ("Resident RAM", "\n".join(
                    f"{name}   {format_size(arm['ram_bytes'], exact=True)}"
                    for name, arm in zip(("Python live", "Python frozen", "C++ frozen"), arms))),
                ("Measurement scope", "The live Python index supports admissions and eviction. Both frozen indexes serve "
                 "the same committed pathways. The C++ figure includes native capacity and its Python adapter."),
            ]
        except FileNotFoundError:
            self.status("The published index measurements are unavailable in this archive.")
            return
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.status(f"Could not read the published measurements.\n{exc}")
            return
        self.revision = revision
        self.title.configure(text=f"Index benchmark · {count} frozen pathways")
        self.table.grid()
        self.table.delete(*self.table.get_children())
        for row in rows:
            self.table.insert("", "end", values=row)
        self.notes.configure(state="normal")
        self.notes.delete("1.0", "end")
        for heading, body in notes:
            self.notes.insert("end", heading + "\n", "heading")
            self.notes.insert("end", body + "\n", "body")
        self.notes.configure(state="disabled")

    def status(self, message):
        self.revision = None
        self.title.configure(text="Packed index benchmark")
        self.table.grid_remove()
        self.notes.configure(state="normal")
        self.notes.delete("1.0", "end")
        self.notes.insert("end", message, "status")
        self.notes.configure(state="disabled")
