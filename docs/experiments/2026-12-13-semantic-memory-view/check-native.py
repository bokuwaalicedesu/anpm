"""Inspect actual Tk drawables from the personal admission store, using ordinary controls."""
import importlib.util
import json
import re
import sys
import tkinter as tk
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from path_desktop import Desktop


def capture(window, name):
    spec = importlib.util.spec_from_file_location("scene_capture", HERE.parent /
             "2026-12-12-scene-router-transfer/verify-native-memory.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.capture(window, HERE / name)


def main():
    root = tk.Tk()
    root.geometry("1280x825+10+10")
    errors = []
    root.report_callback_exception = lambda typ, value, trace: errors.append(str(value))
    app = Desktop(root, history=lambda: [])
    def settle():
        ready = tk.BooleanVar(root)
        root.after(40, ready.set, True)
        root.wait_variable(ready)
        root.update_idletasks()
        assert not errors, errors
    def pick(box, value):
        box.set(value)
        box.event_generate("<<ComboboxSelected>>")
        settle()
    def click(x, y):
        x, y = round(x), round(y)
        for name in ("<Motion>", "<ButtonPress-1>", "<ButtonRelease-1>"):
            view.canvas.event_generate(name, x=x, y=y)
        settle()
    result = {}
    try:
        app.open_page("Memory")
        settle()
        view = app.memory
        canvas = view.canvas
        overview_text = [item for item in canvas.find_all() if canvas.type(item) == "text"]
        for pos, first in enumerate(overview_text):
            for second in overview_text[pos+1:]:
                a, b, x, y = canvas.bbox(first)
                c, d, u, v = canvas.bbox(second)
                assert x <= c or u <= a or y <= d or v <= b
        result["overview"] = {"window_pixels": capture(root, "overview.png"),
                              "visible_labels": len(overview_text), "overlapping_label_pairs": 0}
        goods = {r.decoded["kind"]: r for r in view.full_projection.records if
                 r.decoded and r.decoded.get("kind") in ("math", "python", "economics")}
        assert len(goods) == 3
        study = "Goods-tax app components"
        if study in view.layer_picker["values"]:
            pick(view.layer_picker, study)
        for kind, mode in (("math", "3D"), ("math", "2D"), ("economics", "3D"), ("python", "3D")):
            rec = goods[kind]
            pick(view.focus_path, rec.title)
            view.set_mode(mode)
            view.reset_camera()
            settle()
            graph = view.projection
            assert graph.records == [rec]
            nodes = {n.index: n for n in graph.nodes.values() if n.index is not None}
            assert len(nodes) == rec.step_count
            expected = {(nodes[e["source"]].key, nodes[e["target"]].key, e["label"])
                        for e in rec.decoded["edges"]}
            decoded_edges = {edge for edge in graph.edges if graph.nodes[edge[0]].index is not None}
            assert decoded_edges == expected
            target = next(e for e in rec.decoded["edges"] if
                          e["label"] == ("Left operand" if kind != "python" else "Callable"))
            edge = nodes[target["source"]].key, nodes[target["target"]].key, target["label"]
            canvas_tag = f"edge:{graph.edges.index(edge)}"
            wire, = [item for item in canvas.find_withtag(canvas_tag) if canvas.type(item) == "line"]
            coords = canvas.coords(wire)
            pts = [coords[n:n+2] for n in range(0, len(coords), 2)]
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                for fraction in (.5, .25, .75):
                    x = x1 + (x2-x1) * fraction
                    y = y1 + (y2-y1) * fraction
                    click(x - canvas.canvasx(0), y - canvas.canvasy(0))
                    if view.selected_edge == edge:
                        break
                if view.selected_edge == edge:
                    break
            assert view.selected_edge == edge, (mode, target, view.selected)
            details = view.details.get("1.0", "end-1c")
            assert nodes[target["source"]].title in details and nodes[target["target"]].title in details
            assert target["kind"] in details
            texts = [canvas.itemcget(item, "text") for item in canvas.find_all() if canvas.type(item) == "text"]
            assert not any(re.search(r"\b[0-9a-f]{64}\b", t) for t in texts)
            label_boxes = [canvas.bbox(item) for item in canvas.find_withtag("spatial-node")
                           if canvas.type(item) == "text"]
            for index, a in enumerate(label_boxes):
                for b in label_boxes[index + 1:]:
                    assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], (a, b)
            basename = f"{kind}-{mode.lower()}"
            if mode == "2D":
                for key in graph.nodes:
                    title, caption = [canvas.bbox(item) for item in canvas.find_withtag("flat-key:"+key)
                                      if canvas.type(item) == "text"]
                    assert title[3] <= caption[1], (key, title, caption)
            if mode == "3D":
                assert all(node.title in texts for node in nodes.values()), (basename, texts)
            result[basename] = {
                "window_pixels": capture(root, basename + ".png"), "checkpoint_title": rec.title,
                "decoded_nodes": rec.step_count, "decoded_edges": len(expected),
                "edge_clicked": target["label"], "inspector": details, "visible_labels": texts,
            }
            view.select(rec.key)
            raw = view.fields.get("1.0", "end-1c")
            assert rec.program[0] in raw and bytes.fromhex(rec.program[1]).hex(" ") in raw
            assert rec.program[0] not in view.details.get("1.0", "end-1c")
        (HERE / "native-check.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        print({k: (v["decoded_nodes"], v["decoded_edges"], v["edge_clicked"])
               for k, v in result.items() if "decoded_nodes" in v})
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
