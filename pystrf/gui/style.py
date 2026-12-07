"""Dark PGPLOT-like theme shared by all GUI tabs (matches strf's rfplot/rffit
look: black background, white axes/text, red fit curve, green/yellow tracks)."""
import matplotlib
import matplotlib.pyplot as plt
from tkinter import ttk

BG = "#000000"
FG = "#FFFFFF"
GRID = "#333333"
RED = "#FF3B30"
GREEN = "#30D030"
YELLOW = "#E8E82A"
GRAY = "#808080"
PANEL_BG = "#0a0a0a"

FONT = ("DejaVu Sans Mono", 10)


def apply_mpl_dark_style():
    plt.rcParams.update({
        "figure.facecolor": BG,
        "axes.facecolor": BG,
        "axes.edgecolor": FG,
        "axes.labelcolor": FG,
        "text.color": FG,
        "xtick.color": FG,
        "ytick.color": FG,
        "axes.grid": False,
        "font.family": "monospace",
        "font.size": 9,
        "savefig.facecolor": BG,
    })


def apply_ttk_dark_style(root) -> ttk.Style:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    root.configure(bg=BG)
    style.configure(".", background=BG, foreground=FG, fieldbackground="#111111")
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=FG, font=FONT)
    style.configure("Header.TLabel", background=BG, foreground=FG, font=("DejaVu Sans Mono", 11, "bold"))
    style.configure("TButton", background="#1c1c1c", foreground=FG, font=FONT)
    style.map("TButton", background=[("active", "#333333")])
    style.configure("TCheckbutton", background=BG, foreground=FG, font=FONT)
    style.map("TCheckbutton", background=[("active", BG)], foreground=[("active", FG)])
    style.configure("TEntry", fieldbackground="#111111", foreground=FG, insertcolor=FG)
    style.configure("TNotebook", background=BG, borderwidth=0)
    style.configure("TNotebook.Tab", background="#1c1c1c", foreground=FG, padding=(12, 4))
    style.map("TNotebook.Tab", background=[("selected", "#333333")])
    style.configure("TCombobox", fieldbackground="#111111", foreground=FG, background="#111111")
    style.configure("TLabelframe", background=BG, foreground=FG)
    style.configure("TLabelframe.Label", background=BG, foreground=FG, font=FONT)
    style.configure("Vertical.TScrollbar", background="#1c1c1c")
    return style
