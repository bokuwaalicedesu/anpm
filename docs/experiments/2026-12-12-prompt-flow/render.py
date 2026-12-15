"""Render the shared ANPM atlas to standalone SVG and PNG in WSL."""
import argparse
import ctypes as C
from ctypes.util import find_library
from functools import lru_cache
import json
from pathlib import Path
import struct
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
SVG = "http://www.w3.org/2000/svg"
XLINK = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG)
ET.register_namespace("xlink", XLINK)
FONT = "DejaVu Sans"
# Text, border, background, legend name for each component.
PALETTE = {
    "io": ("#283c47", "#617984", "#edf1f3", "Request and result"),
    "anpm": ("#123f34", "#24715b", "#e6f4ed", "ANPM"),
    "engine": ("#163e69", "#396b9d", "#eaf2fc", "Inkling"),
    "learn": ("#5e3c08", "#a46818", "#fff3dd", "Learning"),
    "storage": ("#4e365f", "#7d5a93", "#f3eef8", "Storage"),
}
ROUTE_COLOR = {"control": "#315e91", "hybrid": "#93611d", "hit": "#1e7258", "defer": "#66516d"}
MARGIN = 18


def element(parent, tag, **attrs):
    attrs = {k.replace("_", "-"): str(v) for k, v in attrs.items() if v is not None}
    return ET.SubElement(parent, f"{{{SVG}}}{tag}", attrs)


def label(parent, x, y, content, size, color, *, bold=False, anchor="start"):
    item = element(parent, "text", x=x, y=y, font_family=FONT, font_size=size,
                   fill=color, font_weight="bold" if bold else "normal", text_anchor=anchor)
    item.text = content
    return item


def bind(lib, symbol, result, *args):
    method = getattr(lib, symbol)
    method.restype, method.argtypes = result, args
    return method


class Metrics(C.Structure):
    _fields_ = [(field, C.c_double) for field in ("x", "y", "w", "h", "advance_x", "advance_y")]


class Graphics:
    """Use the local WSL Cairo font metrics and librsvg's own rasterizer."""
    def __init__(self):
        cairo = C.CDLL(find_library("cairo"))
        rsvg = C.CDLL(find_library("rsvg-2"))
        gobject = C.CDLL(find_library("gobject-2.0"))
        ptr, n, text = C.c_void_p, C.c_int, C.c_char_p
        self.surface = bind(cairo, "cairo_image_surface_create", ptr, n, n, n)
        self.context = bind(cairo, "cairo_create", ptr, ptr)
        self.end_context = bind(cairo, "cairo_destroy", None, ptr)
        self.end_surface = bind(cairo, "cairo_surface_destroy", None, ptr)
        self.set_face = bind(cairo, "cairo_select_font_face", None, ptr, text, n, n)
        self.set_size = bind(cairo, "cairo_set_font_size", None, ptr, C.c_double)
        self.extents = bind(cairo, "cairo_text_extents", None, ptr, text, C.POINTER(Metrics))
        self.png = bind(cairo, "cairo_surface_write_to_png", n, ptr, text)
        self.open_svg = bind(rsvg, "rsvg_handle_new_from_file", ptr, text, ptr)
        self.paint_svg = bind(rsvg, "rsvg_handle_render_cairo", n, ptr, ptr)
        self.unref = bind(gobject, "g_object_unref", None, ptr)
        self.measure_surface = self.surface(0, 1, 1)
        self.measure_ctx = self.context(self.measure_surface)

    @lru_cache(maxsize=8192)
    def width(self, content, size, bold=False):
        self.set_face(self.measure_ctx, FONT.encode(), 0, int(bold))
        self.set_size(self.measure_ctx, size)
        extents = Metrics()
        self.extents(self.measure_ctx, content.encode(), C.byref(extents))
        return extents.advance_x

    def rasterize(self, svg, width, height):
        image = self.open_svg(bytes(svg), None)
        if not image:
            raise ValueError(f"Could not open {svg}")
        surface = self.surface(0, width, height)  # ARGB32
        ctx = self.context(surface)
        png = svg.with_suffix(".png")
        try:
            if not self.paint_svg(image, ctx) or self.png(surface, bytes(png)):
                raise RuntimeError(f"Failed to rasterize {svg}")
        finally:
            self.end_context(ctx)
            self.end_surface(surface)
            self.unref(image)
        with png.open("rb") as file:
            header = file.read(24)
        if header[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">II", header[16:24]) != (width, height):
            raise RuntimeError(f"Unexpected raster dimensions in {png}")

    def close(self):
        self.end_context(self.measure_ctx)
        self.end_surface(self.measure_surface)


def lines_for(g, content, size, max_width, bold=False):
    lines = []
    for paragraph in content.splitlines():
        current = ""
        for word in paragraph.split():
            candidate = f"{current} {word}" if current else word
            if current and g.width(candidate, size, bold) > max_width:
                lines.append(current)
                current = word
            else:
                current = candidate
        lines.append(current)
    return lines


def node_text(g, node):
    for size in (15, 14, 13, 12, 11, 10):
        lines = lines_for(g, node["label"], size, node["w"] - 16, True)
        if (len(lines) * (size + 3) <= node["h"] - 6 and
                all(g.width(line, size, True) <= node["w"] - 12 for line in lines)):
            return size, lines
    raise ValueError(f"Label does not fit node {node['id']}")


def validate(atlas):
    scenes = {scene["id"] for scene in atlas["scenes"]}
    if len(scenes) != len(atlas["scenes"]) or atlas["schema"] != 1:
        raise ValueError("Invalid atlas identifiers or version")
    for scene in atlas["scenes"]:
        nodes = {node["id"]: node for node in scene["nodes"]}
        if len(nodes) != len(scene["nodes"]):
            raise ValueError(f"Duplicate node in {scene['id']}")
        for node in nodes.values():
            if (node["kind"] not in PALETTE or (node.get("drill") and node["drill"] not in scenes)
                    or not node.get("detail")):
                raise ValueError(f"Invalid node {node}")
            if node["w"] <= 0 or node["h"] <= 0 or not (
                0 <= node["x"] <= scene["width"] - node["w"] and
                0 <= node["y"] <= scene["height"] - node["h"]):
                raise ValueError(f"Node outside {scene['id']}: {node['id']}")
        for edge in scene["edges"]:
            if edge["from"] not in nodes or edge["to"] not in nodes or len(edge["points"]) < 2:
                raise ValueError(f"Invalid edge in {scene['id']}: {edge}")
        for item in (*nodes.values(), *scene["edges"]):
            if set(item.get("routes", ())) - scene.get("route_labels", atlas["routes"]).keys():
                raise ValueError(f"Unknown route in {scene['id']}")


def is_active(item, route):
    return route == "all" or route in item["routes"]


def draw(g, atlas, scene, route, output):
    width = int(scene["width"] + 2 * MARGIN)
    subtitle = lines_for(g, scene["subtitle"], 14, width - 2 * MARGIN)
    header = 90 + 19 * len(subtitle)
    height = int(scene["height"] + header + MARGIN)
    root = ET.Element(f"{{{SVG}}}svg", {"width": str(width), "height": str(height),
                                       "viewBox": f"0 0 {width} {height}", "role": "img"})
    routes = scene.get("route_labels", atlas["routes"])
    accessible = scene["title"] + (f" · {routes[route]}" if route != "all" else "")
    element(root, "title").text = accessible
    element(root, "desc").text = scene["subtitle"]
    element(root, "rect", width=width, height=height, fill="#ffffff")
    defs = element(root, "defs")
    for name, color in [(k, v[1]) for k, v in PALETTE.items()] + [("muted", "#c7cfd3")]:
        marker = element(defs, "marker", id=f"end-{name}", markerWidth=8, markerHeight=8,
                         refX=7, refY=4, orient="auto", markerUnits="userSpaceOnUse")
        element(marker, "path", d="M 0 0 L 8 4 L 0 8 Z", fill=color)
    label(root, MARGIN, 35, accessible, 23, "#1d343d", bold=True)
    for i, line in enumerate(subtitle):
        label(root, MARGIN, 60 + i * 19, line, 14, "#4f646e")
    legend_y, cursor = header - 14, MARGIN
    for kind in PALETTE:
        if not any(node["kind"] == kind for node in scene["nodes"]):
            continue
        _, color, fill, title = PALETTE[kind]
        element(root, "rect", x=cursor, y=legend_y-10, width=11, height=11, rx=3, fill=fill, stroke=color)
        label(root, cursor+17, legend_y, title, 12, "#405864")
        cursor += g.width(title, 12) + 40
    if route != "all":
        label(root, width-MARGIN, legend_y, "Faded components are outside this example", 12, ROUTE_COLOR[route], anchor="end")
    canvas = element(root, "g", transform=f"translate({MARGIN} {header})")
    for lane in scene["lanes"]:
        color = lane["color"]
        fill = PALETTE[color][2] if color in PALETTE else color
        element(canvas, "rect", x=lane["x"], y=lane["y"], width=lane["w"], height=lane["h"],
                rx=12, fill=fill, stroke="#d2dde0", stroke_width=1)
    nodes = {node["id"]:node for node in scene["nodes"]}
    edges = sorted(scene["edges"], key=lambda edge: is_active(edge, route))
    for edge in edges:
        active = is_active(edge, route)
        kind = nodes[edge["to"]]["kind"]
        color = PALETTE[kind][1] if active else "#c7cfd3"
        line = element(canvas, "polyline", points=" ".join(f"{x},{y}" for x,y in edge["points"]),
                fill="none", stroke=color, stroke_width=2 if active else 1.2,
                stroke_linejoin="round", stroke_dasharray="6 4" if edge.get("style") == "dashed" else None,
                marker_end=f"url(#end-{kind if active else 'muted'})")
        start = nodes[edge["from"]]["label"].replace("\n", " ")
        end = nodes[edge["to"]]["label"].replace("\n", " ")
        element(line, "title").text = " → ".join((start, end)) + (" · " + edge["label"] if edge.get("label") else "")
    # Reserve a small background behind each caption where a hand-routed
    # connector runs across the top edge of its lane.
    for lane in scene["lanes"]:
        color = lane["color"]
        fill = PALETTE[color][2] if color in PALETTE else color
        x, y = lane["x"] + 12, lane["y"] + 19
        element(canvas, "rect", x=x-3, y=y-12, width=g.width(lane["label"], 13, True)+6,
                height=15, fill=fill)
        label(canvas, x, y, lane["label"], 13, "#344f5c", bold=True)
    for edge in edges:
        if not edge.get("label") or not is_active(edge, route):
            continue
        x, y = edge["lx"], edge["ly"]
        w = g.width(edge["label"], 11, True) + 10
        element(canvas, "rect", x=x-w/2, y=y-8, width=w, height=16, fill="#ffffff", rx=3)
        label(canvas, x, y+4, edge["label"], 11, "#314852", bold=True, anchor="middle")
    for node in nodes.values():
        x, y, w, h = (node[k] for k in ("x", "y", "w", "h"))
        pane = element(canvas, "g")
        element(pane, "title").text = node["label"].replace("\n"," ") + " — " + node["detail"]
        element(pane, "desc").text = node["detail"]
        if node.get("drill"):
            pane = element(pane, "a")
            pane.set(f"{{{XLINK}}}href", node["drill"] + ".svg")
        ink, color, fill, _ = PALETTE[node["kind"]]
        if not is_active(node, route):
            ink, color, fill = "#9aa8ad", "#c4cdd0", "#f5f7f7"
        element(pane, "rect", x=x, y=y, width=w, height=h, rx=8, fill=fill, stroke=color, stroke_width=1.6)
        size, text = node_text(g, node)
        start = y + h/2 - (len(text)-1)*(size+3)/2 + size * .34
        for i, line in enumerate(text):
            label(pane, x+w/2, start+i*(size+3), line, size, ink, bold=True, anchor="middle")
    name = scene["id"] + (f"-{route}" if route != "all" else "")
    svg = output / f"{name}.svg"
    if hasattr(ET, "indent"):
        ET.indent(root, space="  ")
    ET.ElementTree(root).write(svg, encoding="utf-8", xml_declaration=True)
    g.rasterize(svg, width, height)
    print(f"{name}: {width} × {height}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atlas", type=Path, default=HERE/"atlas.json")
    parser.add_argument("--out", type=Path, default=HERE)
    args = parser.parse_args()
    atlas = json.loads(args.atlas.read_text())
    validate(atlas)
    args.out.mkdir(parents=True, exist_ok=True)
    g = Graphics()
    try:
        for scene in atlas["scenes"]:
            routes = atlas["routes"] if scene["id"] == "overview" else ("all",)
            for route in routes:
                draw(g, atlas, scene, route, args.out)
    finally:
        g.close()


if __name__ == "__main__":
    main()
