"""Shared styling and units for the native WSLg experiment views."""

import tkinter as tk


BG = "#eff2ed"
PANEL = "#ffffff"
INK = "#182c26"
MUTED = "#52675d"
EDGE = "#cad6cd"
DARK = "#17382d"
ANPM = "#067052"
NEURAL = "#345fa1"
FONT = "Ubuntu"
MONO = "DejaVu Sans Mono"


def duration(ms):
    if ms is None:
        return "—"
    if ms < 1:
        return f"{ms * 1000:.0f} µs"
    return f"{ms:,.2f} ms" if ms < 100 else f"{ms:,.1f} ms"


def label(parent, text="", *, size=11, color=INK, bg=PANEL, bold=False, mono=False, **options):
    return tk.Label(
        parent,
        text=text,
        font=(MONO if mono else FONT, size, "bold" if bold else "normal"),
        fg=color,
        bg=bg,
        anchor="w",
        justify="left",
        **options,
    )


def card(parent):
    return tk.Frame(parent, bg=PANEL, highlightbackground=EDGE, highlightthickness=1)


def flat_button(parent, text, command, primary=False):
    return tk.Button(
        parent,
        text=text,
        command=command,
        bg=ANPM if primary else "#e5ece6",
        fg="white" if primary else INK,
        activebackground="#bcdacb",
        activeforeground=INK,
        disabledforeground="#86998c",
        font=(FONT, 10, "bold"),
        padx=13,
        pady=7,
        relief="flat",
        overrelief="raised",
        borderwidth=0,
        cursor="hand2",
        highlightthickness=1,
        highlightbackground=ANPM if primary else EDGE,
    )
