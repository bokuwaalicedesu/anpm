"""Compare the decoded tax-output dependencies in archived receipt layouts."""
import json
from pathlib import Path


def focus(graph):
    """Project actual arithmetic instructions, output ports and the wires between them."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    shown = {i for i,n in nodes.items() if n["kind"] in ("operation", "output")}
    incoming = {key: [] for key in nodes}
    for edge in graph["edges"]:
        incoming[edge["target"]].append(edge)
    ports = graph["output_ports"]
    if set(ports) != {"tax", "total"}:
        raise ValueError("Missing tax or total output in the receipt graph")

    def ancestors(i):
        return {i}.union(*(ancestors(edge["source"]) for edge in incoming[i] if edge["source"] in shown))

    def rank(i):
        deps = [e["source"] for e in incoming[i] if e["source"] in shown]
        return 1 + max((rank(j) for j in deps), default=-1)

    tax = ancestors(ports["tax"])
    points = []
    for i in sorted(shown):
        node = nodes[i]
        other = [nodes[e["source"]] for e in incoming[i] if e["source"] not in shown]
        literals = [str(n["value"]) for n in other if n["kind"] == "constant"]
        inputs = [n["port"] for n in other if n["kind"] == "input"]
        label = node["label"]
        if node["op"] == "multiply" and inputs == ["subtotal", "rate"]:
            label = "Subtotal × rate"
        elif node["op"] == "add" and literals:
            label = "Add " + " and ".join(literals)
        elif node["op"] == "floor_divide" and literals:
            label = "Divide by " + " and ".join(literals)
        elif node["op"] == "add" and inputs:
            label = "Add " + " and ".join(inputs)
        note = f"byte {node['offset']}" if "offset" in node else node["kind"]
        points.append(dict(id=i, label=label, note=note, x=0.25 if i in tax else 0.75, row=rank(i)))
    edges = [e for e in graph["edges"] if e["source"] in shown and e["target"] in shown]
    shared = [e for e in edges if e["kind"] == "shared"]
    return dict(nodes=points, edges=edges, shared=bool(shared), code_bytes=graph["code_bytes"],
                shared_operations=[p["label"] for p in points if any(e["source"] == p["id"] for e in shared)],
                nodes_total=len(nodes), expression=graph["output_expressions"]["tax"])



def load_comparison(study):
    report = json.loads((study.folder / "receipt-comparison.json").read_text())
    def layout(arm):
        relative = Path(arm["graph"])
        path = (study.folder / relative).resolve()
        path.relative_to(study.folder.resolve())
        return focus(json.loads(path.read_text()))
    before = report["before"]
    left = layout(before)
    rows = []
    for arm in report["arms"]:
        right = layout(arm)
        rows.append(dict(
            values=(arm["label"], f"{left['code_bytes']} to {right['code_bytes']}",
                    f"{arm['median_us']:.1f}", f"{arm['p95_us']:.1f}", arm["checks"]),
            details=arm["details"],
            receipt_graph=((before["label"], left), (arm["label"], right))))
    study.inspection = dict(title="Compare layouts", rows=rows,
                            headings=[("Compared with before sleep", 210), ("Instructions (bytes)", 128),
                                      ("Median (µs)", 94), ("p95 (µs)", 90), ("Original receipt checks", 147)])


def graph_view(parent, pair):
    import tkinter as tk
    from tkinter import ttk
    from desktop_style import FONT, INK, MUTED

    frame = ttk.Frame(parent)
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(0, weight=1)
    canvas = tk.Canvas(frame, bg="#f7f9f6", highlightthickness=0)
    canvas.grid(sticky="nsew")
    bar = ttk.Scrollbar(frame, command=canvas.xview, orient="horizontal")
    bar.grid(row=1, column=0, sticky="ew")
    vertical = ttk.Scrollbar(frame, command=canvas.yview)
    vertical.grid(row=0, column=1, sticky="ns")
    canvas.configure(xscrollcommand=bar.set, yscrollcommand=vertical.set)

    def draw(event):
        canvas.delete("all")
        width = max(970, event.width)
        half = width / 2
        top = 60
        gap = 40
        box_h = 32
        canvas.create_line(half, 10, half, 268, fill="#bfc8c1")
        for index, (title, graph) in enumerate(pair):
            start = half * index
            canvas.create_text(start+14, 12, anchor="nw", text=title, fill=INK, font=(FONT, 11, "bold"))
            reference = "Shared operand  ·  " + ", ".join(graph["shared_operations"]) if graph["shared"] else "Each output has its own tax calculation"
            canvas.create_text(start+14, 33, anchor="w", text=reference, fill=MUTED, font=(FONT, 9))
            points = {n["id"]: (start + n["x"] * half, top + gap * n["row"]) for n in graph["nodes"]}
            for edge in graph["edges"]:
                x1, y1 = points[edge["source"]]
                x2, y2 = points[edge["target"]]
                shared = edge["kind"] == "shared"
                canvas.create_line(x1, y1+box_h/2, x2, y2-box_h/2, arrow="last",
                                   fill="#703d9e" if shared else "#546d69", width=3 if shared else 1.5,
                                   tags=("shared_operand",) if shared else ("operand",))
            for node in graph["nodes"]:
                x, y = points[node["id"]]
                output = node["note"] == "output"
                box_w = min(140, half * 0.27)
                canvas.create_rectangle(x-box_w/2, y-box_h/2, x+box_w/2, y+box_h/2,
                                        fill="#daece1" if output else "#edf2f7",
                                        outline="#7a9c88" if output else "#9baebe")
                canvas.create_text(x, y-6, text=node["label"], font=(FONT, 10, "bold"), fill=INK)
                canvas.create_text(x, y+7, text=node["note"], font=(FONT, 9), fill=MUTED)
            canvas.create_text(start+14, 252, anchor="w",
                               text=f"{graph['code_bytes']} instruction bytes  ·  {graph['nodes_total']} graph nodes including ports",
                               font=(FONT, 9), fill=INK)
        canvas.configure(scrollregion=(0, 0, width, 266))
    canvas.bind("<Configure>", draw)
    return frame
