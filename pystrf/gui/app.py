"""Main pystrf GUI application: a tabbed rffft / rfplot / rffit workbench."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..binfile import Waterfall
from . import style
from .capture_tab import CaptureTab
from .fit_tab import FitTab
from .waterfall_tab import WaterfallTab


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("pystrf - satellite tracking toolkit for radio observations")
        self.geometry("1280x820")
        style.apply_ttk_dark_style(self)

        notebook = ttk.Notebook(self)
        notebook.pack(fill=tk.BOTH, expand=True)

        self.capture_tab = CaptureTab(notebook, on_waterfall_ready=self._open_waterfall_file)
        self.waterfall_tab = WaterfallTab(notebook)
        self.fit_tab = FitTab(notebook)

        notebook.add(self.capture_tab, text="Capture / FFT  (rffft)")
        notebook.add(self.waterfall_tab, text="Waterfall  (rfplot)")
        notebook.add(self.fit_tab, text="Doppler Fit  (rffit)")
        self.notebook = notebook

    def _open_waterfall_file(self, path: str):
        self.waterfall_tab.waterfall = Waterfall.from_file(path)
        self.waterfall_tab._refresh_candidates()
        self.waterfall_tab._redraw()
        self.notebook.select(self.waterfall_tab)


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
