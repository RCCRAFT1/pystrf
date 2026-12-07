"""Doppler curve orbit-fit tab: GUI equivalent of rffit."""
from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from typing import Dict, List, Optional

import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from .. import timeutil as tu
from ..datafile import Measurement, load_datfile, save_datfile
from ..fitting import FitResult, ELEMENT_NAMES, fit_curve, predict_freq_curve
from ..orbit import Elements, C_KMS, build_satrec, velocity, format_tle
from ..sites import Site, load_sites
from ..tleio import TleEntry, load_catalog
from . import style


class FitTab(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.measurements: List[Measurement] = []
        self.sites_by_id: Dict[int, Site] = {}
        self.tle_entries: List[TleEntry] = []
        self.elements: Optional[Elements] = None
        self.fit_result: Optional[FitResult] = None
        self.freq0_hz: float = 0.0
        self.satname = ""

        self._build_widgets()

    # ------------------------------------------------------------------ UI
    def _build_widgets(self):
        toolbar = ttk.Frame(self)
        toolbar.pack(side=tk.TOP, fill=tk.X, padx=6, pady=4)
        ttk.Button(toolbar, text="Load data (.dat)...", command=self.on_load_data).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Load TLE catalog...", command=self.on_load_tle).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Load sites.txt...", command=self.on_load_sites).pack(side=tk.LEFT, padx=2)
        ttk.Label(toolbar, text="NORAD ID:").pack(side=tk.LEFT, padx=(16, 2))
        self.satno_var = tk.StringVar()
        self.satno_combo = ttk.Combobox(toolbar, textvariable=self.satno_var, width=28, state="readonly")
        self.satno_combo.pack(side=tk.LEFT)
        self.satno_combo.bind("<<ComboboxSelected>>", lambda e: self.on_select_satellite())
        ttk.Button(toolbar, text="Save fitted TLE...", command=self.on_save_tle).pack(side=tk.RIGHT, padx=2)

        # TLE line display
        tle_frame = ttk.Frame(self)
        tle_frame.pack(side=tk.TOP, fill=tk.X, padx=10)
        self.tle_line1_var = tk.StringVar(value="1 00000U 00000A   00000.00000000  .00000000  00000-0  00000-0 0    00")
        self.tle_line2_var = tk.StringVar(value="2 00000  00.0000   0.0000 0000000   0.0000   0.0000 00.00000000    00")
        ttk.Label(tle_frame, textvariable=self.tle_line1_var, style="Header.TLabel").pack(anchor="w")
        ttk.Label(tle_frame, textvariable=self.tle_line2_var, style="Header.TLabel").pack(anchor="w")

        # Main figure: doppler plot (left) + velocity inset & info (right)
        fig_frame = ttk.Frame(self)
        fig_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=6, pady=4)

        style.apply_mpl_dark_style()
        self.fig = Figure(figsize=(11, 6), dpi=100, layout="constrained")
        gs = self.fig.add_gridspec(1, 3, width_ratios=[3, 1, 1], wspace=0.35)
        self.ax_main = self.fig.add_subplot(gs[0, 0])
        self.ax_inset = self.fig.add_subplot(gs[0, 1])
        self.ax_inset.set_aspect("equal")
        self.ax_info = self.fig.add_subplot(gs[0, 2])
        self.ax_info.axis("off")

        self.canvas = FigureCanvasTkAgg(self.fig, master=fig_frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        self.canvas.mpl_connect("button_press_event", self.on_plot_click)

        # Element checkboxes + fit controls
        ctrl = ttk.Frame(self)
        ctrl.pack(side=tk.TOP, fill=tk.X, padx=10, pady=6)
        self.free_vars = [tk.BooleanVar(value=False) for _ in ELEMENT_NAMES]
        grid = ttk.Frame(ctrl)
        grid.pack(side=tk.LEFT)
        cols = 4
        for i, name in enumerate(ELEMENT_NAMES):
            r, c = divmod(i, cols)
            ttk.Checkbutton(grid, text=name, variable=self.free_vars[i]).grid(row=r, column=c, sticky="w", padx=8, pady=2)

        self.fit_freq_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(ctrl, text="Fit frequency", variable=self.fit_freq_var).pack(side=tk.LEFT, padx=(20, 4))
        ttk.Button(ctrl, text="Fit", command=self.on_fit).pack(side=tk.RIGHT, padx=4)
        ttk.Button(ctrl, text="Set epoch = TCA", command=self.on_set_epoch_tca).pack(side=tk.RIGHT, padx=4)

        self._redraw()

    # ------------------------------------------------------------- actions
    def on_load_data(self):
        path = filedialog.askopenfilename(title="Load Doppler data file",
                                           filetypes=[("Data files", "*.dat *.txt"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.measurements = load_datfile(path)
        except Exception as exc:
            messagebox.showerror("Load data", str(exc))
            return
        if not self.measurements:
            messagebox.showwarning("Load data", "No measurements found in file.")
            return
        # Ensure every referenced site exists (fall back to a stub so plotting works)
        for m in self.measurements:
            self.sites_by_id.setdefault(m.site_id, Site(id=m.site_id))
            if m.rsite_id is not None:
                self.sites_by_id.setdefault(m.rsite_id, Site(id=m.rsite_id))
        if self.elements is None:
            mjd_mid = float(np.median([m.mjd for m in self.measurements]))
            self.freq0_hz = float(np.median([m.freq_hz for m in self.measurements]))
        self._redraw()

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
        self.satno_combo["values"] = [f"{e.satno:05d}  {e.name}" for e in self.tle_entries]
        if self.tle_entries:
            self.satno_combo.current(0)
            self.on_select_satellite()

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
        self._redraw()

    def on_select_satellite(self):
        idx = self.satno_combo.current()
        if idx < 0 or idx >= len(self.tle_entries):
            return
        entry = self.tle_entries[idx]
        self.elements = entry.elements()
        self.satname = entry.name
        self.fit_result = None
        self._redraw()

    def on_fit(self):
        if self.elements is None:
            messagebox.showwarning("Fit", "Load a TLE first.")
            return
        if not self.measurements:
            messagebox.showwarning("Fit", "Load a data file first.")
            return
        free_mask = [v.get() for v in self.free_vars]
        try:
            result = fit_curve(self.elements, self.measurements, self.sites_by_id,
                                free_mask, fit_freq=self.fit_freq_var.get(),
                                fixed_freq_hz=self.freq0_hz)
        except Exception as exc:
            messagebox.showerror("Fit failed", str(exc))
            return
        self.fit_result = result
        self.elements = result.elements
        self.freq0_hz = result.freq0_hz
        self._redraw()

    def on_set_epoch_tca(self):
        if self.fit_result is None or self.fit_result.mjd_tca is None or self.elements is None:
            messagebox.showinfo("Set epoch", "Run a fit with a valid TCA first.")
            return
        mjd = self.fit_result.mjd_tca
        delta_days = mjd - self.elements.epoch_mjd()
        # Re-epoching must preserve the physical orbit: advance the mean
        # anomaly by the same amount the satellite actually moves over
        # delta_days, or sgp4init would (mis)interpret the old mean anomaly
        # as applying at the new epoch and the orbit would jump.
        new_ma = tu.modulo(self.elements.ma_deg + 360.0 * self.elements.mm_revday * delta_days, 360.0)
        jd_new = mjd + 2400000.5
        self.elements.epoch_jd = float(int(jd_new))
        self.elements.epoch_jdF = jd_new - self.elements.epoch_jd
        self.elements.ma_deg = new_ma
        self._redraw()

    def on_save_tle(self):
        if self.elements is None:
            messagebox.showwarning("Save TLE", "Nothing to save yet.")
            return
        path = filedialog.asksaveasfilename(title="Save fitted TLE", defaultextension=".txt",
                                             filetypes=[("TLE files", "*.txt"), ("All files", "*.*")])
        if not path:
            return
        line1, line2 = format_tle(self.elements)
        with open(path, "w") as f:
            if self.satname:
                f.write(f"0 {self.satname}\n")
            f.write(line1 + "\n" + line2 + "\n")

    def on_plot_click(self, event):
        if event.inaxes != self.ax_main or not self.measurements:
            return
        # Toggle selection on the nearest measurement (deselect_nearest equivalent)
        mjd0 = self._mjd0()
        xs = np.array([(m.mjd - mjd0) * 1440.0 for m in self.measurements])  # minutes
        ys = np.array([m.freq_hz * 1e-3 - self.freq0_hz * 1e-3 for m in self.measurements])
        if event.xdata is None or event.ydata is None:
            return
        d2 = (xs - event.xdata) ** 2 + (ys - event.ydata) ** 2
        i = int(np.argmin(d2))
        self.measurements[i].selected = not self.measurements[i].selected
        self._redraw()

    # -------------------------------------------------------------- drawing
    def _mjd0(self) -> float:
        if self.measurements:
            return math.floor(min(m.mjd for m in self.measurements))
        if self.elements:
            return math.floor(self.elements.epoch_mjd())
        return 0.0

    def _redraw(self):
        self.ax_main.clear()
        self.ax_inset.clear()
        self.ax_inset.set_aspect("equal")
        self.ax_info.clear()
        self.ax_info.axis("off")

        if self.elements is not None:
            l1, l2 = format_tle(self.elements)
            self.tle_line1_var.set(l1)
            self.tle_line2_var.set(l2)

        mjd0 = self._mjd0()
        self.ax_main.set_xlabel(f"Minutes since MJD {mjd0:.0f}")
        self.ax_main.set_ylabel(f"Frequency - {self.freq0_hz/1000.0:.0f} kHz" if self.freq0_hz else "Frequency [kHz]")

        if self.measurements:
            mjds = np.array([m.mjd for m in self.measurements])
            freqs_khz = np.array([m.freq_hz * 1e-3 for m in self.measurements])
            sel = np.array([m.selected for m in self.measurements])
            x = (mjds - mjd0) * 1440.0
            y = freqs_khz - self.freq0_hz * 1e-3
            self.ax_main.scatter(x[sel], y[sel], c=style.RED, s=22, zorder=5)
            self.ax_main.scatter(x[~sel], y[~sel], facecolors="none", edgecolors=style.GRAY, s=22, zorder=5)

            if self.elements is not None and self.sites_by_id:
                site_id = self.measurements[len(self.measurements) // 2].site_id
                site = self.sites_by_id.get(site_id)
                if site is not None:
                    span = mjds.max() - mjds.min()
                    pad = max(span * 0.5, 1.0 / 1440.0)
                    t_wide = np.linspace(mjds.min() - pad, mjds.max() + pad, 300)
                    f_wide = predict_freq_curve(self.elements, t_wide, site, self.freq0_hz) * 1e-3 - self.freq0_hz * 1e-3
                    self.ax_main.plot((t_wide - mjd0) * 1440.0, f_wide, color=style.GRAY, lw=1)
                    t_fit = np.linspace(mjds.min(), mjds.max(), 200)
                    f_fit = predict_freq_curve(self.elements, t_fit, site, self.freq0_hz) * 1e-3 - self.freq0_hz * 1e-3
                    self.ax_main.plot((t_fit - mjd0) * 1440.0, f_fit, color=style.RED, lw=1.5)

                    self._draw_velocity_inset(site, mjds.min() - pad, mjds.max() + pad)

        self.ax_main.axhline(0, color=style.GRID, lw=0.5, zorder=0)
        self.ax_main.tick_params(colors=style.FG)
        for spine in self.ax_main.spines.values():
            spine.set_color(style.FG)

        self._draw_info_panel()
        self.canvas.draw_idle()

    def _draw_velocity_inset(self, site: Site, mjd_start: float, mjd_end: float):
        if self.elements is None:
            return
        satrec = build_satrec(self.elements)
        n = 200
        ts = np.linspace(mjd_start, mjd_end, n)
        vrad = np.empty(n)
        vtrans = np.empty(n)
        for i, t in enumerate(ts):
            v, azi, alt = velocity(satrec, t, site)
            vrad[i] = v
            # Approximate transverse (plane-of-sky) speed component from orbital speed
            _pos, satvel = None, None
            vtrans[i] = math.sqrt(max(0.0, self._orbit_speed(satrec, t) ** 2 - v * v))

        vmax = float(np.nanmax(np.hypot(vrad, vtrans))) if n else 1.0
        vmax = max(vmax, 1.0)
        theta = np.linspace(0, 2 * math.pi, 200)
        self.ax_inset.plot(vmax * np.cos(theta), vmax * np.sin(theta), color=style.FG, lw=1)
        self.ax_inset.plot(vtrans, vrad, color=style.RED, lw=1)
        self.ax_inset.scatter(vtrans[::8], vrad[::8], color=style.RED, s=10)
        self.ax_inset.plot([0], [0], marker="+", color=style.FG, markersize=10)
        self.ax_inset.set_xlim(-vmax * 1.1, vmax * 1.1)
        self.ax_inset.set_ylim(-vmax * 1.1, vmax * 1.1)
        self.ax_inset.set_ylabel("Velocity (km/s)")
        self.ax_inset.tick_params(colors=style.FG, labelsize=7)
        for spine in self.ax_inset.spines.values():
            spine.set_color(style.FG)

    @staticmethod
    def _orbit_speed(satrec, mjd: float) -> float:
        from ..orbit import satpos_xyz
        _pos, vel = satpos_xyz(satrec, mjd)
        return math.sqrt(vel[0] ** 2 + vel[1] ** 2 + vel[2] ** 2)

    def _draw_info_panel(self):
        lines = []
        n_sel = sum(1 for m in self.measurements if m.selected)
        lines.append(f"Measurements: {n_sel}")
        if self.freq0_hz:
            lines.append(f"Frequency: {self.freq0_hz/1e6:.6f} MHz")
        if self.fit_result is not None:
            lines.append(f"rms: {self.fit_result.rms_khz:.3f} kHz")
            if self.fit_result.mjd_tca:
                lines.append(f"TCA: {tu.mjd2nfd(self.fit_result.mjd_tca)}")
        if self.satname:
            lines.append("")
            lines.append(self.satname)
        if self.measurements:
            site_id = self.measurements[len(self.measurements) // 2].site_id
            site = self.sites_by_id.get(site_id)
            if site is not None and site.observer:
                lines.append(f"{site.observer} ({site.id})")
            lines.append("")
            self.ax_info.text(0.0, 1.0, "\n".join(lines), transform=self.ax_info.transAxes,
                               va="top", ha="left", color=style.FG, fontsize=10, family="monospace")
            self.ax_info.text(0.0, 0.15, f"{site_id}", transform=self.ax_info.transAxes,
                               color=style.RED, fontsize=10, family="monospace")
        else:
            self.ax_info.text(0.0, 1.0, "\n".join(lines), transform=self.ax_info.transAxes,
                               va="top", ha="left", color=style.FG, fontsize=10, family="monospace")
