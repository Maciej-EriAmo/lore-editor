"""Wspólny motyw UI — standalone i panel lore."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

BG = "#1e1e1e"
BG_PANEL = "#252526"
BG_INPUT = "#2d2d2d"
FG = "#d4d4d4"
FG_DIM = "#9d9d9d"
ACCENT = "#4a9eff"
BORDER = "#3c3c3c"
FONT_UI = ("Segoe UI", 11)
FONT_HEAD = ("Segoe UI", 13, "bold")
FONT_MONO = ("Consolas", 11)
FONT_SMALL = ("Segoe UI", 10)
FONT_LIST = ("Segoe UI", 11)


def apply_theme(root: tk.Misc) -> ttk.Style:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    root.configure(bg=BG)
    root.option_add("*Menu.font", FONT_UI)
    root.option_add("*Dialog.msg.font", FONT_UI)

    style.configure(".", background=BG_PANEL, foreground=FG, font=FONT_UI, borderwidth=0)
    style.configure("TFrame", background=BG_PANEL)
    style.configure("TLabelframe", background=BG_PANEL, foreground=FG_DIM, bordercolor=BORDER)
    style.configure("TLabelframe.Label", background=BG_PANEL, foreground=FG_DIM, font=FONT_UI)
    style.configure("TLabel", background=BG_PANEL, foreground=FG)
    style.configure("Dim.TLabel", background=BG_PANEL, foreground=FG_DIM, font=FONT_SMALL)
    style.configure("Head.TLabel", background=BG_PANEL, foreground=FG, font=FONT_HEAD)
    style.configure("TButton", padding=(10, 5), background=BG_INPUT, foreground=FG, font=FONT_UI)
    style.map("TButton", background=[("active", BORDER)])
    style.configure("Accent.TButton", padding=(10, 5))
    style.configure("TEntry", fieldbackground=BG_INPUT, foreground=FG, insertcolor=FG, font=FONT_UI)
    # Combobox: clam domyślnie daje jasne pole (zwłaszcza readonly) — jasny tekst
    # motywu był na nim nieczytelny. Ciemne pole we wszystkich stanach.
    style.configure(
        "TCombobox",
        fieldbackground=BG_INPUT,
        background=BG_INPUT,
        foreground=FG,
        arrowcolor=FG,
        insertcolor=FG,
        bordercolor=BORDER,
        lightcolor=BG_INPUT,
        darkcolor=BG_INPUT,
        selectbackground=ACCENT,
        selectforeground="#111",
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", BG_INPUT), ("disabled", BG_PANEL)],
        foreground=[("readonly", FG), ("disabled", FG_DIM)],
        background=[("active", BORDER), ("readonly", BG_INPUT)],
        selectbackground=[("readonly", BG_INPUT)],
        selectforeground=[("readonly", FG)],
    )
    # Rozwijana lista Comboboxa to zwykły tk.Listbox — kolory przez option db.
    root.option_add("*TCombobox*Listbox.background", BG_INPUT)
    root.option_add("*TCombobox*Listbox.foreground", FG)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "#111")
    root.option_add("*TCombobox*Listbox.font", FONT_UI)
    style.configure("TNotebook", background=BG_PANEL, borderwidth=0)
    style.configure("TNotebook.Tab", background=BG_INPUT, foreground=FG_DIM, padding=(12, 6), font=FONT_UI)
    style.map("TNotebook.Tab", background=[("selected", BG_PANEL)], foreground=[("selected", FG)])
    style.configure("TPanedwindow", background=BORDER)
    style.configure("Vertical.TScrollbar", background=BG_INPUT, troughcolor=BG_PANEL)
    style.configure("TMenubutton", font=FONT_UI)

    return style


def style_listbox(lb: tk.Listbox, *, font: tuple[str, int] | None = None) -> None:
    lb.configure(
        bg=BG_INPUT,
        fg=FG,
        selectbackground=ACCENT,
        selectforeground="#111",
        highlightthickness=0,
        borderwidth=0,
        activestyle="none",
        font=font or FONT_LIST,
    )


def style_text(widget: tk.Text, *, height: int = 6, mono: bool = False) -> None:
    widget.configure(
        height=height,
        font=FONT_MONO if mono else FONT_UI,
        wrap="word",
        bg=BG_INPUT,
        fg=FG,
        insertbackground=FG,
        highlightthickness=1,
        highlightbackground=BORDER,
        highlightcolor=ACCENT,
        borderwidth=0,
    )