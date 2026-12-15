"""Drive the native Memory page through one registered oven conversion and capture its actual X11 window."""

import argparse
import ctypes as C
from ctypes.util import find_library
from hashlib import sha256
import json
from pathlib import Path
from struct import pack
import time
import tkinter as tk
import zlib

from moc_curriculum import write_durable
from path_desktop import Desktop, enable_wslg_fonts

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/experiments/2026-12-07-context-composition"


def capture(window, dest):
    """Read this Tk window (including child windows) from the WSLg X server."""

    class XImage(C.Structure):
        _fields_ = (
            [(n, C.c_int) for n in ("width", "height", "xoffset", "format")]
            + [("data", C.c_void_p)]
            + [
                (n, C.c_int)
                for n in (
                    "byte_order",
                    "bitmap_unit",
                    "bitmap_bit_order",
                    "bitmap_pad",
                    "depth",
                    "bytes_per_line",
                    "bits_per_pixel",
                )
            ]
        )

    x = C.CDLL(find_library("X11"))
    for name, result, args in [
        ("XOpenDisplay", C.c_void_p, [C.c_char_p]),
        (
            "XGetImage",
            C.POINTER(XImage),
            [C.c_void_p, C.c_ulong, C.c_int, C.c_int, C.c_uint, C.c_uint, C.c_ulong, C.c_int],
        ),
        ("XDestroyImage", C.c_int, [C.POINTER(XImage)]),
        ("XCloseDisplay", C.c_int, [C.c_void_p]),
    ]:
        f = getattr(x, name)
        f.restype, f.argtypes = result, args
    window.update()
    w, h = window.winfo_width(), window.winfo_height()
    display = x.XOpenDisplay(None)
    if not display:
        raise RuntimeError("WSLg X display unavailable")
    data = x.XGetImage(display, window.winfo_id(), 0, 0, w, h, 0xFFFFFFFF, 2)
    try:
        if not data or data.contents.bits_per_pixel != 32 or data.contents.byte_order != 0:
            raise RuntimeError("Unsupported native window pixel format")
        stride = data.contents.bytes_per_line
        raw = C.string_at(data.contents.data, h * stride)
    finally:
        if data:
            x.XDestroyImage(data)
        x.XCloseDisplay(display)
    output = bytearray()
    for y in range(h):
        row = raw[y * stride : y * stride + w * 4]
        rgb = bytearray(w * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = row[2::4], row[1::4], row[0::4]
        output.extend(b"\x00" + rgb)

    def chunk(kind, payload):
        return pack(">I", len(payload)) + kind + payload + pack(">I", zlib.crc32(kind + payload))

    dest.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", pack(">2I5B", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(output))
        + chunk(b"IEND", b"")
    )


def click_edge(view, key):
    canvas = view.canvas
    segments = [
        (i, canvas.coords(i))
        for i in canvas.find_withtag("link:" + key)
        if "spatial-edge" in canvas.gettags(i)
    ]
    # Tk's smoothing uses its own spline parameterization. Pick an exposed pixel of
    # the painted primitive after selection and label placement have both settled.
    for item, (ax, ay, mx, my, bx, by) in segments:
        for step in range(30, 85):
            t = step / 100
            cx = round((1 - t) ** 2 * ax + 2 * (1 - t) * t * mx + t * t * bx)
            cy = round((1 - t) ** 2 * ay + 2 * (1 - t) * t * my + t * t * by)
            for delta in (0, -3, 3, -6, 6, -9, 9, -13, 13):
                px, py = (cx, cy + delta) if abs(bx - ax) > abs(by - ay) else (cx + delta, cy)
                hits = canvas.find_overlapping(px - 2, py - 2, px + 2, py + 2)
                if not hits or item not in hits:
                    continue
                top = next(
                    (
                        canvas.gettags(i)
                        for i in reversed(hits)
                        if any(t.startswith(("node:", "link:")) for t in canvas.gettags(i))
                    ),
                    (),
                )
                if "link:" + key not in top:
                    continue
                for event in ("<Motion>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                    canvas.event_generate(event, x=px, y=py)
                canvas.update()
                if view.selected_link == key and view.inspector.index("current") == 0:
                    return [px, py]
    raise AssertionError("Unable to select observed edge by native pointer events")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--keep-open", action="store_true")
    args = p.parse_args()
    enable_wslg_fonts()
    root = tk.Tk()
    app = Desktop(root)
    app.open_page("Memory")
    root.update()
    view = app.memory
    lesson = view.lesson
    store = view.active_store.path

    def saved():
        return {
            str(f.relative_to(store)): sha256(f.read_bytes()).hexdigest()
            for pattern in ("*.apm", "context-links/*.acl")
            for f in store.glob(pattern)
        }

    before = saved()
    dendrites = view.full_projection.dendrites
    retail_key, retail = next((k, d) for k, d in dendrites.items() if d.policy)
    view.focus_connection(retail_key)
    root.update()
    assert len(view.canvas.find_withtag("policy-endpoint")) == 1
    assert len(view.projection.records) == 1
    lesson.prompt.set(
        "A kettle costs $40. The shop offers a 15% discount on the kettle. How much do I pay for the kettle?"
    )
    lesson.submit()
    end = time.monotonic() + 60
    while lesson.busy and time.monotonic() < end:
        root.update()
        time.sleep(0.02)
    assert not lesson.busy and lesson.last_run, lesson.message
    retail_run = lesson.last_run
    assert retail_run["accepted"] and retail_run["route"] == "moc", retail_run
    assert set(lesson.transfers) == {retail_key}, lesson.transfers
    assert set(lesson.transfers[retail_key]["ports"].values()) == {"40 dollars", "15%"}
    view.select(retail.input_ports[0])
    retail_click = click_edge(view, retail_key)
    assert "40 dollars" in view.details.get("1.0", "end")
    assert len(view.canvas.find_withtag("link-used")) == 2
    capture(root, STUDY / "dendrite-retail.png")
    write_durable(
        STUDY / "dendrite-retail-verification.json",
        dict(
            question=lesson.question,
            route=lesson.route,
            elapsed_ms=lesson.elapsed,
            request_id=retail_run["id"],
            answer=retail_run["answer"],
            registered=retail.link.__dict__,
            policy=retail.policy,
            transferred=lesson.transfers[retail_key],
            ports=retail.input_ports,
            clicked=retail_click,
            inkling_positions=retail_run["prompt_rows"] + retail_run["decode_rows"],
            inspector=view.details.get("1.0", "end").strip(),
        ),
    )

    key, d = next((k, d) for k, d in dendrites.items() if d.link.role == "convert_oven_C_to_F")
    view.focus_connection(key)
    root.update()
    assert not view.canvas.find_withtag("link-used")
    assert len(view.projection.records) == 2 and d.at_ports
    # First select a real node so that the subsequent pointer click must change selection.
    view.select(d.sender)
    idle_click = click_edge(view, key)
    capture(root, STUDY / "dendrite-registered.png")
    img = STUDY / "oven/assets/qualification-c.png"
    lesson.attachment.path = img
    lesson.attachment.pick.configure(text=img.name)
    lesson.attachment.remove.pack(side="left", padx=(3, 0))
    lesson.prompt.set("What is the oven setting in Fahrenheit?")
    lesson.submit()
    end = time.monotonic() + 60
    while lesson.busy and time.monotonic() < end:
        root.update()
        time.sleep(0.02)
    assert not lesson.busy and lesson.last_run, lesson.message
    run = lesson.last_run
    assert run["accepted"] and run["route"] == "moc" and run["context_trace"]["result"] == "293", run
    assert set(lesson.transfers) == {key} and lesson.transfers[key]["value"] == "145 °C", lesson.transfers
    assert set(lesson.trace_values) == {i["id"] for i in run["context_trace"]["nodes"]}
    view.select(d.receiver)
    hit_click = click_edge(view, key)
    inspector = view.details.get("1.0", "end").strip()
    assert "145 °C" in inspector and "Registered · idle" not in inspector
    assert len(view.canvas.find_withtag("link-used")) == 1
    capture(root, STUDY / "dendrite-used.png")
    assert saved() == before
    report = dict(
        source=str(store),
        mode="Native WSLg Tk 3D, persistent ANPM",
        question=lesson.question,
        attachment=str(img.relative_to(ROOT)),
        attachment_sha256=sha256(img.read_bytes()).hexdigest(),
        actual_route=lesson.route,
        answer=run["answer"],
        request_id=run["id"],
        route_ms=lesson.elapsed,
        trace_export_ms=lesson.export_ms,
        trace_rows=run["context_trace"]["nodes"],
        measured_markers=lesson.frames_shown,
        registered_connections=len(view.full_projection.context_links),
        drawable_connections=len(dendrites),
        shown_direction=d.link.role,
        sender=d.sender,
        receiver=d.receiver,
        transferred=lesson.transfers[key],
        idle_click=idle_click,
        used_click=hit_click,
        inspector=inspector,
        unchanged_checkpoints=before,
    )
    write_durable(STUDY / "dendrite-view-verification.json", report)
    print(
        f"Verified {d.link.role}: {lesson.transfers[key]['value']}; {lesson.route} · {lesson.elapsed:.3f} ms",
        flush=True,
    )
    # The same question and natural entry point used in the Memory chooser.
    from moc_numeric_desktop import AMOUNT_EXAMPLE

    numeric_key, numeric = next(
        (k, d)
        for k, d in dendrites.items()
        if d.expression
        and view.full_projection.nodes[d.sender].record.contract["operation"] == "increased_final"
        and view.full_projection.nodes[d.receiver].record.contract["operation"] == "amount_lost"
    )
    view.focus_connection(numeric_key)
    root.update()
    lesson.attachment.clear()
    lesson.prompt.set(AMOUNT_EXAMPLE)
    lesson.submit()
    end = time.monotonic() + 60
    while lesson.busy and time.monotonic() < end:
        root.update()
        time.sleep(0.02)
    assert not lesson.busy and lesson.last_run, lesson.message
    numerical_run = lesson.last_run
    trace = numerical_run["context_trace"]
    assert numerical_run["route"] == "moc" and numerical_run["accepted"]
    assert list(trace["schedule"]) == [2, 1] and set(lesson.transfers) == {numeric_key}
    view.select(numeric.receiver)
    numeric_click = click_edge(view, numeric_key)
    assert "20 litres" in view.details.get("1.0", "end")
    folder = STUDY.parent / "2026-12-07-dendrite-discovery"
    capture(root, folder / "desktop-discovered-edge.png")
    write_durable(
        folder / "desktop-discovered-edge.json",
        dict(
            question=AMOUNT_EXAMPLE,
            route=lesson.route,
            elapsed_ms=lesson.elapsed,
            trace_export_ms=lesson.export_ms,
            request_id=numerical_run["id"],
            answer=numerical_run["answer"],
            inkling_positions=numerical_run["prompt_rows"] + numerical_run["decode_rows"],
            trace=trace,
            clicked=numeric_click,
            inspector=view.details.get("1.0", "end").strip(),
            source=str(store),
            checkpoint_digests=before,
        ),
    )
    assert saved() == before
    print(
        f"Verified learned {numeric.expression}: {lesson.transfers[numeric_key]['value']}; "
        f"{lesson.route} · {lesson.elapsed:.3f} ms",
        flush=True,
    )
    if args.keep_open:
        root.mainloop()
    else:
        app.close()


if __name__ == "__main__":
    main()
