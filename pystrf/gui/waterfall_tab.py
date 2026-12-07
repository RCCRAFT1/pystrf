"""Waterfall / spectrogram viewer tab: GUI equivalent of rfplot."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from typing import Dict, List, Optional

import matplotlib.patheffects as pe
import numpy as np
from astropy.visualization import ZScaleInterval
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

from .. import timeutil as tu
from ..binfile import Waterfall
from ..datafile import Measurement, save_datfile
from ..freqlist import load_freqlist
from ..orbit import C_KMS
from ..sites import Site, load_sites
from ..tleio import TleEntry, load_catalog
from ..tracks import Track, find_tracks
from . import style


CMAPS = ["magma", "inferno", "plasma", "viridis", "cividis", "turbo", "gray", "bone", "Blues_r"]
TRACK_COLORS = ["cyan", "lime", "white", "magenta", "orange", "red", "yellow", "black"]
_OUTLINE = [pe.withStroke(linewidth=2.6, foreground="black")]


class WaterfallTab(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.waterfall: Optional[Waterfall] = None
        self.tle_entries: List[TleEntry] = []
        self.freqlist: Dict[int, List[float]] = {}
        self.sites_by_id: Dict[int, Site] = {}
        self.site_id: Optional[int] = None
        self.tracks: List[Track] = []
        self.selected_idx: Optional[int] = None
        self.span_khz: Optional[float] = None   # None = show the full band
        self.markers: List[Measurement] = []
        self._build_widgets()

    # ------------------------------------------------------------------ UI
    def _build_widgets(self):
        bar1 = ttk.Frame(self)
        bar1.pack(side=tk.TOP, fill=tk.X, padx=6, pady=(4, 0))
        ttk.Button(bar1, text="Open waterfall (.bin)...", command=self.on_open_bin).pack(side=tk.LEFT, padx=2)
        ttk.Button(bar1, text="Load TLE catalog...", command=self.on_load_tle).pack(side=tk.LEFT, padx=2)
        ttk.Button(bar1, text="Load sites.txt...", command=self.on_load_sites).pack(side=tk.LEFT, padx=2)
        ttk.Button(bar1, text="Load frequency list...", command=self.on_load_freqlist).pack(side=tk.LEFT, padx=2)
        ttk.Label(bar1, text="Site:").pack(side=tk.LEFT, padx=(16, 2))
        self.site_var = tk.StringVar()
        self.site_combo = ttk.Combobox(bar1, textvariable=self.site_var, width=24, state="readonly")
        self.site_combo.pack(side=tk.LEFT)
        self.site_combo.bind("<<ComboboxSelected>>", lambda e: self.on_select_site())

        bar2 = ttk.Frame(self)
        bar2.pack(side=tk.TOP, fill=tk.X, padx=6, pady=(2, 4))
        self.assumed_var = tk.StringVar(value="")
        self.minel_var = tk.StringVar(value="0")
        self.span_var = tk.StringVar(value="")
        self.draw_all_var = tk.BooleanVar(value=False)
        ttk.Label(bar2, text="Assumed downlink [MHz]:").pack(side=tk.LEFT, padx=(2, 2))
        ttk.Entry(bar2, textvariable=self.assumed_var, width=10).pack(side=tk.LEFT)
        ttk.Label(bar2, text="Min elev [deg]:").pack(side=tk.LEFT, padx=(10, 2))
        ttk.Entry(bar2, textvariable=self.minel_var, width=4).pack(side=tk.LEFT)
        ttk.Checkbutton(bar2, text="Draw all tracks", variable=self.draw_all_var,
                        command=self._redraw).pack(side=tk.LEFT, padx=10)
        ttk.Button(bar2, text="Refresh candidates", command=self.on_refresh).pack(side=tk.LEFT, padx=2)
        ttk.Label(bar2, text="Zoom +/- [kHz]:").pack(side=tk.LEFT, padx=(14, 2))
        ttk.Entry(bar2, textvariable=self.span_var, width=7).pack(side=tk.LEFT)
        ttk.Button(bar2, text="Apply", command=self.on_apply_zoom).pack(side=tk.LEFT, padx=2)
        ttk.Button(bar2, text="Full band", command=self.on_full_band).pack(side=tk.LEFT, padx=2)
        ttk.Button(bar2, text="Undo marker (u)", command=self.on_undo).pack(side=tk.LEFT, padx=(14, 2))
        ttk.Button(bar2, text="Save markers (.dat)...", command=self.on_save_markers).pack(side=tk.LEFT, padx=2)

        # Display options: pick colors so tracks stand out against the signal.
        bar3 = ttk.Frame(self)
        bar3.pack(side=tk.TOP, fill=tk.X, padx=6, pady=(0, 4))
        self.cmap_var = tk.StringVar(value="magma")
        self.track_color_var = tk.StringVar(value="cyan")
        self.sel_color_var = tk.StringVar(value="lime")
        self.dashed_var = tk.BooleanVar(value=True)
        ttk.Label(bar3, text="Palette:").pack(side=tk.LEFT, padx=(2, 2))
        for label, var, values, width in (
                (None, self.cmap_var, CMAPS, 9),
                ("Tracks:", self.track_color_var, TRACK_COLORS, 8),
                ("Selected:", self.sel_color_var, TRACK_COLORS, 8)):
            if label:
                ttk.Label(bar3, text=label).pack(side=tk.LEFT, padx=(10, 2))
            cb = ttk.Combobox(bar3, textvariable=var, values=values, width=width, state="readonly")
            cb.pack(side=tk.LEFT)
            cb.bind("<<ComboboxSelected>>", lambda e: self._redraw())
        ttk.Checkbutton(bar3, text="Dashed tracks (signal shows through)", variable=self.dashed_var,
                        command=self._redraw).pack(side=tk.LEFT, padx=12)

        body = ttk.Frame(self)
        body.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        fig_frame = ttk.Frame(body)
        fig_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=6, pady=4)

        style.apply_mpl_dark_style()
        self.fig = Figure(figsize=(10, 6), dpi=100, layout="constrained")
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.fig, master=fig_frame)
        self.canvas.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        # Standard matplotlib zoom/pan toolbar; also sets canvas.toolbar, which
        # on_plot_click uses to ignore clicks while zoom/pan is active.
        self.nav = NavigationToolbar2Tk(self.canvas, fig_frame, pack_toolbar=False)
        self.nav.pack(side=tk.BOTTOM, fill=tk.X)
        self.canvas.mpl_connect("button_press_event", self.on_plot_click)
        self.canvas.get_tk_widget().bind("<Key>", self.on_key)
        self.canvas.get_tk_widget().focus_set()

        side = ttk.Frame(body, width=300)
        side.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 6), pady=4)
        ttk.Label(side, text="Candidate satellites", style="Header.TLabel").pack(anchor="w")
        ttk.Label(side, text="NORAD name  peak-el  downlink MHz", foreground=style.GRAY).pack(anchor="w")
        self.cand_list = tk.Listbox(side, bg="#0a0a0a", fg=style.FG, selectbackground="#333333",
                                     highlightthickness=0, font=style.FONT, width=42, height=20,
                                     exportselection=False)
        self.cand_list.pack(fill=tk.Y, expand=True, pady=4)
        self.cand_list.bind("<<ListboxSelect>>", lambda e: self.on_select_candidate())
        self.status_var = tk.StringVar(value="No waterfall loaded.")
        ttk.Label(side, textvariable=self.status_var, wraplength=290).pack(anchor="w", pady=6)

        self._redraw()

    # ------------------------------------------------------------- helpers
    @staticmethod
    def _float(var: tk.StringVar, default: Optional[float]) -> Optional[float]:
        try:
            return float(var.get())
        except ValueError:
            return default

    def _zoom_center_khz(self, center_hz: float) -> float:
        """Where the +/- zoom window is centered: the selected satellite's
        downlink, else the median downlink of the tracks shown, else the
        waterfall center."""
        if self.selected_idx is not None and self.selected_idx < len(self.tracks):
            return (self.tracks[self.selected_idx].nominal_hz - center_hz) / 1e3
        if self.tracks and self.draw_all_var.get():
            return (float(np.median([t.nominal_hz for t in self.tracks])) - center_hz) / 1e3
        return 0.0

    def _current_site(self) -> Optional[Site]:
        return self.sites_by_id.get(self.site_id) if self.site_id is not None else None

    # ------------------------------------------------------------- actions
    def on_open_bin(self):
        path = filedialog.askopenfilename(title="Open waterfall .bin",
                                           filetypes=[("strf waterfall", "*.bin"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.waterfall = Waterfall.from_file(path)
        except Exception as exc:
            messagebox.showerror("Open waterfall", str(exc))
            return
        self.markers.clear()
        self.on_refresh()

    def on_load_tle(self):
        path = filedialog.askopenfilename(title="Load TLE catalog",
                                           filetypes=[("TLE files", "*.txt *.tle *.dat"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.tle_entries = load_catalog(path)
        except Exception as exc:
            messagebox.showerror("Load TLE", str(exc))
            return
        self.on_refresh()

    def on_load_sites(self):
        path = filedialog.askopenfilename(title="Load sites.txt", filetypes=[("All files", "*.*")])
        if not path:
            return
        try:
            sites = load_sites(path)
        except Exception as exc:
            messagebox.showerror("Load sites", str(exc))
            return
        self.sites_by_id.update(sites)
        self.site_combo["values"] = [f"{sid:04d}  {s.observer}" for sid, s in sorted(self.sites_by_id.items())]
        if self.sites_by_id and self.site_id is None:
            self.site_id = sorted(self.sites_by_id)[0]
            self.site_combo.current(0)
        self.on_refresh()

    def on_load_freqlist(self):
        path = filedialog.askopenfilename(title="Load frequency list (NORAD_ID  MHz per line)",
                                           filetypes=[("Text", "*.txt"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.freqlist = load_freqlist(path)
        except Exception as exc:
            messagebox.showerror("Load frequency list", str(exc))
            return
        self.draw_all_var.set(True)
        self.on_refresh()

    def on_select_site(self):
        idx = self.site_combo.current()
        ids = sorted(self.sites_by_id)
        if 0 <= idx < len(ids):
            self.site_id = ids[idx]
            self.on_refresh()

    def on_refresh(self):
        self._refresh_candidates()
        self._redraw()

    def on_apply_zoom(self):
        v = self._float(self.span_var, None)
        self.span_khz = abs(v) if v else None
        self._redraw()

    def on_full_band(self):
        self.span_var.set("")
        self.span_khz = None
        self._redraw()

    def on_select_candidate(self):
        sel = self.cand_list.curselection()
        if sel:
            self.selected_idx = sel[0]
            self._redraw()

    def on_plot_click(self, event):
        if event.inaxes != self.ax or self.waterfall is None:
            return
        toolbar = getattr(self.canvas, "toolbar", None)
        if toolbar is not None and toolbar.mode:
            return  # zoom/pan tool active
        if event.xdata is None or event.ydata is None or self.site_id is None:
            return
        mjd = self.waterfall.times_mjd[0] + event.xdata / 1440.0
        freq_hz = self.waterfall.freq_hz + event.ydata * 1e3   # y axis is kHz
        self.markers.append(Measurement(mjd=mjd, freq_hz=freq_hz, flux=1.0, site_id=self.site_id))
        self._redraw()

    def on_key(self, event):
        if event.keysym == "u":
            self.on_undo()
        elif event.keysym == "f":
            self.on_save_markers()

    def on_undo(self):
        if self.markers:
            self.markers.pop()
            self._redraw()

    def on_save_markers(self):
        if not self.markers:
            messagebox.showinfo("Save markers", "No markers to save.")
            return
        path = filedialog.asksaveasfilename(title="Save markers", defaultextension=".dat",
                                             filetypes=[("Data files", "*.dat"), ("All files", "*.*")])
        if path:
            save_datfile(path, self.markers)

    # ---------------------------------------------------------- candidates
    def _refresh_candidates(self):
        self.cand_list.delete(0, tk.END)
        self.tracks = []
        self.selected_idx = None
        wf = self.waterfall
        if wf is None:
            return
        info = (f"{wf.data.shape[0]} spectra x {wf.nchan} chan | center {wf.freq_hz/1e6:.4f} MHz, "
                f"bw {wf.bw_hz/1e3:.1f} kHz\n")
        if not self.tle_entries:
            self.status_var.set(info + "Load a TLE catalog to see predicted tracks.")
            return
        site = self._current_site()
        if site is None:
            self.status_var.set(info + "Load sites.txt and choose a site to see predicted tracks.")
            return

        self.status_var.set(info + "Computing tracks...")
        self.update_idletasks()
        min_el = self._float(self.minel_var, 0.0) or 0.0

        if self.freqlist:
            # strf behaviour: only satellites whose known downlink lies inside the
            # band (plus the largest plausible Doppler shift) are traced.
            dfreq = 20.0 / C_KMS * wf.freq_hz
            lo, hi = wf.freq_hz - wf.bw_hz / 2 - dfreq, wf.freq_hz + wf.bw_hz / 2 + dfreq
            by_satno = {e.satno: e for e in self.tle_entries}
            pairs = [(by_satno[s], f) for s, fs in self.freqlist.items() if s in by_satno
                     for f in fs if lo <= f <= hi]
            n_in_band = sum(1 for fs in self.freqlist.values() for f in fs if lo <= f <= hi)
            mode = (f"Frequency list: {n_in_band} downlink(s) in band, "
                    f"{len(pairs)} have a TLE.")
        else:
            assumed_mhz = self._float(self.assumed_var, None)
            f_nom = (assumed_mhz if assumed_mhz else wf.freq_hz / 1e6) * 1e6
            pairs = [(e, f_nom) for e in self.tle_entries]
            mode = (f"No frequency list: assuming EVERY satellite transmits at {f_nom/1e6:.4f} MHz. "
                    "Load a frequency list, or enter the downlink of the satellite you expect.")

        self.tracks = find_tracks(pairs, site, wf.times_mjd[0], wf.times_mjd[-1], min_el)
        for tr in self.tracks:
            self.cand_list.insert(tk.END, f"{tr.satno:05d} {tr.name[:16]:<16s} {tr.max_el:4.0f}d {tr.nominal_hz/1e6:9.4f}")
        self.status_var.set(info + mode + f"\n{len(self.tracks)} above {min_el:.0f} deg during the recording.")

    # -------------------------------------------------------------- drawing
    def _redraw(self):
        self.ax.clear()
        if self.waterfall is None:
            self.ax.text(0.5, 0.5, "Open a waterfall .bin file to begin",
                          ha="center", va="center", color=style.GRAY, transform=self.ax.transAxes)
            self.canvas.draw_idle()
            return

        wf = self.waterfall
        t0 = wf.times_mjd[0]
        t_min = (wf.times_mjd - t0) * 1440.0           # minutes since start
        f_khz = (wf.freqs_hz() - wf.freq_hz) / 1e3     # kHz offset from center

        db = 10.0 * np.log10(np.clip(wf.data, 1e-12, None))
        finite = np.isfinite(db)
        if not finite.any():
            db = np.zeros_like(db)
            vmin, vmax = 0.0, 1.0
            self.status_var.set("Warning: waterfall data is all NaN/Inf -- check the "
                                 "input format on the Capture tab (raw vs WAV, char/int/float).")
        else:
            db = np.where(finite, db, np.nanmedian(db[finite]))
            vmin, vmax = ZScaleInterval().get_limits(db)
        # wf.data is (time, freq); imshow wants rows=vertical, so transpose to
        # put frequency on the y-axis and time on the x-axis.
        self.ax.imshow(db.T, aspect="auto", origin="lower", cmap=self.cmap_var.get(), vmin=vmin, vmax=vmax,
                        extent=[t_min[0], t_min[-1], f_khz[0], f_khz[-1]])

        if self.span_khz:
            c = self._zoom_center_khz(wf.freq_hz)
            ylim = (c - self.span_khz, c + self.span_khz)
        else:
            ylim = (f_khz[0], f_khz[-1])

        draw_all = self.draw_all_var.get()
        for idx, tr in enumerate(self.tracks):
            is_sel = (idx == self.selected_idx)
            if not (draw_all or is_sel):
                continue
            x = (tr.mjds - t0) * 1440.0
            y = (tr.freq_hz - wf.freq_hz) / 1e3
            color = self.sel_color_var.get() if is_sel else self.track_color_var.get()
            line, = self.ax.plot(x, y, color=color, lw=1.8 if is_sel else 1.0,
                                 linestyle=(0, (5, 4)) if self.dashed_var.get() else "-",
                                 zorder=3 if is_sel else 2)
            line.set_path_effects(_OUTLINE)   # black halo keeps it visible on any palette
            inside = np.where(np.isfinite(y) & (y >= ylim[0]) & (y <= ylim[1])
                              & (x >= t_min[0]) & (x <= t_min[-1]))[0]
            if inside.size:
                i = inside[0]
                lbl = self.ax.text(x[i], y[i], f" {tr.satno}", color=color, fontsize=8,
                                   va="bottom", clip_on=True)
                lbl.set_path_effects(_OUTLINE)

        if self.markers:
            mx = [(m.mjd - t0) * 1440.0 for m in self.markers]
            my = [(m.freq_hz - wf.freq_hz) / 1e3 for m in self.markers]
            self.ax.plot(mx, my, "o-", color=style.RED, markersize=4, lw=1, zorder=4)

        self.ax.set_xlim(t_min[0], t_min[-1])
        self.ax.set_ylim(*ylim)
        self.ax.set_xlabel(f"Minutes since {tu.mjd2nfd(t0)} UTC")
        self.ax.set_ylabel(f"Frequency - {wf.freq_hz/1e6:.4f} MHz [kHz]")
        self.ax.tick_params(colors=style.FG)
        for spine in self.ax.spines.values():
            spine.set_color(style.FG)
        self.canvas.draw_idle()
