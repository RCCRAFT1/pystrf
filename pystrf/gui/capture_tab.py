"""IQ -> waterfall FFT tab: GUI equivalent of rffft."""
from __future__ import annotations

import datetime as _dt
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from typing import Optional

from .. import iqsource as iq
from ..spectrogram import FftConfig, run_rffft
from . import style


class CaptureTab(ttk.Frame):
    def __init__(self, master, on_waterfall_ready=None):
        super().__init__(master)
        self.on_waterfall_ready = on_waterfall_ready
        self._progress_queue: "queue.Queue" = queue.Queue()
        self._worker: Optional[threading.Thread] = None
        self.output_path: Optional[str] = None
        self._build_widgets()

    def _build_widgets(self):
        form = ttk.Frame(self)
        form.pack(side=tk.TOP, fill=tk.X, padx=16, pady=16)

        self.input_var = tk.StringVar()
        self.output_var = tk.StringVar()
        self.fmt_var = tk.StringVar(value="float")
        self.freq_var = tk.StringVar(value="100000000")
        self.rate_var = tk.StringVar(value="2000000")
        self.nchan_var = tk.StringVar(value="1000")
        self.tint_var = tk.StringVar(value="1.0")
        self.utc_var = tk.StringVar(value="")

        def row(label, widget_factory, r):
            ttk.Label(form, text=label).grid(row=r, column=0, sticky="w", pady=3)
            w = widget_factory()
            w.grid(row=r, column=1, sticky="we", pady=3, padx=6)
            return w

        r = 0
        in_frame = ttk.Frame(form)
        ttk.Entry(in_frame, textvariable=self.input_var, width=48).pack(side=tk.LEFT)
        ttk.Button(in_frame, text="Browse...", command=self.on_browse_input).pack(side=tk.LEFT, padx=4)
        ttk.Label(form, text="Input IQ file:").grid(row=r, column=0, sticky="w", pady=3)
        in_frame.grid(row=r, column=1, sticky="we", pady=3, padx=6)
        r += 1

        ttk.Label(form, text="(leave input blank + use the CLI to read from stdin/a fifo for live SDR capture)",
                  foreground=style.GRAY).grid(row=r, column=1, sticky="w")
        r += 1

        self.fmt_combo = row("Format:", lambda: ttk.Combobox(form, textvariable=self.fmt_var,
                              values=["char", "int", "float", "wav"], state="readonly", width=10), r); r += 1
        row("Center frequency [Hz]:", lambda: ttk.Entry(form, textvariable=self.freq_var), r); r += 1
        row("Sample rate [Hz/S/s]:", lambda: ttk.Entry(form, textvariable=self.rate_var), r); r += 1
        row("Channels (-c):", lambda: ttk.Entry(form, textvariable=self.nchan_var), r); r += 1
        row("Integration time [s] (-t):", lambda: ttk.Entry(form, textvariable=self.tint_var), r); r += 1
        row("UTC start (YYYY-MM-DDTHH:MM:SS):", lambda: ttk.Entry(form, textvariable=self.utc_var), r); r += 1

        # Live readout of what the channel/integration settings actually give you.
        self.hint_var = tk.StringVar()
        ttk.Label(form, textvariable=self.hint_var, foreground=style.YELLOW).grid(
            row=r, column=1, sticky="w", padx=6, pady=(0, 4))
        r += 1
        for v in (self.rate_var, self.nchan_var, self.tint_var):
            v.trace_add("write", self._update_hint)
        self._update_hint()

        out_frame = ttk.Frame(form)
        ttk.Entry(out_frame, textvariable=self.output_var, width=48).pack(side=tk.LEFT)
        ttk.Button(out_frame, text="Browse...", command=self.on_browse_output).pack(side=tk.LEFT, padx=4)
        ttk.Label(form, text="Output .bin:").grid(row=r, column=0, sticky="w", pady=3)
        out_frame.grid(row=r, column=1, sticky="we", pady=3, padx=6)
        r += 1

        btns = ttk.Frame(form)
        btns.grid(row=r, column=1, sticky="w", pady=10)
        ttk.Button(btns, text="Autodetect from filename", command=self.on_autodetect).pack(side=tk.LEFT, padx=4)
        self.run_btn = ttk.Button(btns, text="Run FFT (rffft)", command=self.on_run)
        self.run_btn.pack(side=tk.LEFT, padx=4)
        self.open_btn = ttk.Button(btns, text="Open in Waterfall tab", command=self.on_open_result, state="disabled")
        self.open_btn.pack(side=tk.LEFT, padx=4)

        self.status_var = tk.StringVar(value="Idle.")
        ttk.Label(self, textvariable=self.status_var).pack(side=tk.TOP, anchor="w", padx=16)
        self.progress = ttk.Progressbar(self, mode="indeterminate", length=300)
        self.progress.pack(side=tk.TOP, anchor="w", padx=16, pady=6)

    def _update_hint(self, *_):
        try:
            fs, n, t = float(self.rate_var.get()), int(self.nchan_var.get()), float(self.tint_var.get())
            if fs <= 0 or n <= 0 or t <= 0:
                raise ValueError
        except ValueError:
            self.hint_var.set("")
            return
        bin_hz = fs / n
        n_avg = max(1, round(t * fs / n))
        row_s = n_avg * n / fs
        bin_txt = f"{bin_hz/1e3:.2f} kHz" if bin_hz >= 1e3 else f"{bin_hz:.1f} Hz"
        self.hint_var.set(f"=> bin width {bin_txt} | each row = {row_s:.3g} s "
                          f"({n_avg} FFTs averaged) | {n * 4 / 1e3:.1f} kB per row")

    def on_browse_input(self):
        path = filedialog.askopenfilename(title="Select IQ recording")
        if path:
            self.input_var.set(path)
            ext_formats = {".s8": "char", ".cs8": "char", ".int8": "char",
                           ".s16": "int", ".cs16": "int", ".int16": "int",
                           ".cf32": "float", ".fc32": "float", ".cfile": "float", ".wav": "wav"}
            fmt = ext_formats.get(os.path.splitext(path)[1].lower())
            if fmt:
                self.fmt_var.set(fmt)
                self.status_var.set(f"Format set to '{fmt}' from the file extension.")

    def on_browse_output(self):
        path = filedialog.asksaveasfilename(title="Output waterfall .bin", defaultextension=".bin",
                                             filetypes=[("strf waterfall", "*.bin")])
        if path:
            self.output_var.set(path)

    def on_autodetect(self):
        path = self.input_var.get()
        if not path:
            messagebox.showinfo("Autodetect", "Choose an input file first.")
            return
        params = iq.parse_filename(path)
        if params is None:
            messagebox.showwarning("Autodetect", "Could not parse Gqrx/SatDump-style filename.")
            return
        self.freq_var.set(str(params.freq_hz))
        self.rate_var.set(str(params.samp_rate_hz))
        self.fmt_var.set(params.fmt)
        if params.utc_start:
            self.utc_var.set(params.utc_start.strftime("%Y-%m-%dT%H:%M:%S"))

    def on_run(self):
        if self._worker and self._worker.is_alive():
            return
        try:
            freq_hz = float(self.freq_var.get())
            rate_hz = float(self.rate_var.get())
            nchan = int(self.nchan_var.get())
            tint = float(self.tint_var.get())
        except ValueError:
            messagebox.showerror("Run FFT", "Frequency/rate/channels/integration time must be numeric.")
            return
        input_path = self.input_var.get() or None
        output_path = self.output_var.get()
        if not output_path:
            messagebox.showwarning("Run FFT", "Choose an output .bin path first.")
            return
        if input_path and input_path.lower().endswith(".wav") and self.fmt_var.get() != "wav":
            if not messagebox.askyesno(
                "Format mismatch",
                f"Input looks like a WAV file but format is set to '{self.fmt_var.get()}', not "
                "'wav'. Reading a WAV container as raw samples will produce garbage (its header "
                "bytes get decoded as IQ data). Switch format to 'wav' and continue?"):
                return
            self.fmt_var.set("wav")
        utc_start = None
        if self.utc_var.get().strip():
            try:
                utc_start = _dt.datetime.strptime(self.utc_var.get().strip(), "%Y-%m-%dT%H:%M:%S").replace(
                    tzinfo=_dt.timezone.utc)
            except ValueError:
                messagebox.showerror("Run FFT", "UTC start must look like YYYY-MM-DDTHH:MM:SS")
                return

        cfg = FftConfig(freq_hz=freq_hz, samp_rate_hz=rate_hz, nchan=nchan, tint_s=tint,
                         fmt=self.fmt_var.get(), utc_start=utc_start)
        self.output_path = output_path
        self.open_btn.config(state="disabled")
        self.run_btn.config(state="disabled")
        self.status_var.set("Running...")
        self.progress.start(10)

        def worker():
            try:
                run_rffft(input_path, output_path, cfg)
                self._progress_queue.put(("done", None))
            except Exception as exc:  # noqa: BLE001
                self._progress_queue.put(("error", str(exc)))

        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()
        self.after(100, self._poll_worker)

    def _poll_worker(self):
        try:
            kind, payload = self._progress_queue.get_nowait()
        except queue.Empty:
            self.after(100, self._poll_worker)
            return
        self.progress.stop()
        self.run_btn.config(state="normal")
        if kind == "done":
            self.status_var.set(f"Wrote {self.output_path}")
            self.open_btn.config(state="normal")
        else:
            self.status_var.set("Failed.")
            messagebox.showerror("Run FFT", payload)

    def on_open_result(self):
        if self.output_path and self.on_waterfall_ready:
            self.on_waterfall_ready(self.output_path)
