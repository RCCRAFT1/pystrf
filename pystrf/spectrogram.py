"""FFT waterfall generation: Python equivalent of rffft.c / rffft_internal.c.

Performs `nchan`-point FFTs on complex baseband IQ samples and averages
consecutive spectra to reach the requested integration time, writing
strf-compatible .bin waterfall files (see binfile.py).
"""
from __future__ import annotations

import datetime as _dt
import sys
from dataclasses import dataclass
from typing import BinaryIO, Iterator, Optional

import numpy as np

from . import iqsource as iq
from .binfile import WaterfallHeader, write_block
from . import timeutil as tu


@dataclass
class FftConfig:
    freq_hz: float
    samp_rate_hz: float
    nchan: int = 1000
    tint_s: float = 1.0
    fmt: str = "float"          # 'char' | 'int' | 'float' | 'wav'
    utc_start: Optional[_dt.datetime] = None
    window: Optional[str] = None  # None (rectangular, matches rffft default), 'hann', ...


def _iq_chunks(input_path: Optional[str], cfg: FftConfig) -> Iterator[np.ndarray]:
    if cfg.fmt == "wav":
        yield from iq.read_wav_chunks(input_path, cfg.nchan)
        return
    f: BinaryIO = open(input_path, "rb") if input_path else sys.stdin.buffer
    try:
        yield from iq.read_raw_chunks(f, cfg.fmt, cfg.nchan)
    finally:
        if input_path:
            f.close()


def _window(cfg: FftConfig) -> Optional[np.ndarray]:
    if not cfg.window or cfg.window == "rectangular":
        return None
    return {
        "hann": np.hanning,
        "hamming": np.hamming,
        "blackman": np.blackman,
    }[cfg.window](cfg.nchan).astype(np.float32)


def generate_spectra(input_path: Optional[str], cfg: FftConfig):
    """Yield (utc_start: datetime, length_s: float, power: np.ndarray[nchan])
    rows, each an average of enough consecutive nchan-point FFTs to cover
    cfg.tint_s seconds -- the same accumulate/average behaviour as rffft's
    -c/-t options."""
    n_avg = max(1, int(round(cfg.tint_s * cfg.samp_rate_hz / cfg.nchan)))
    win = _window(cfg)
    win_power = float(np.sum(win ** 2)) if win is not None else float(cfg.nchan)

    t = cfg.utc_start or _dt.datetime.now(_dt.timezone.utc)
    dt_per_chunk = cfg.nchan / cfg.samp_rate_hz

    accum = np.zeros(cfg.nchan, dtype=np.float64)
    count = 0
    block_start_t = t
    checked_first_chunk = False

    def _format_mismatch_error():
        return RuntimeError(
            f"IQ data looks corrupt (format='{cfg.fmt}'). This almost always means the "
            "sample format doesn't match how the file was recorded: a WAV file read with "
            "-F char/int/float instead of -F wav, or a raw file read with the wrong bit "
            "width (char=int8, int=int16, float=float32). Double check the format setting."
        )

    for chunk in _iq_chunks(input_path, cfg):
        if not checked_first_chunk:
            if not np.all(np.isfinite(chunk)) or np.max(np.abs(chunk)) > 1e6:
                raise _format_mismatch_error()
            with np.errstate(over="raise", invalid="raise"):
                try:
                    x = chunk if win is None else chunk * win
                    spec = np.fft.fftshift(np.fft.fft(x))
                    power = (spec.real ** 2 + spec.imag ** 2) / win_power
                except FloatingPointError:
                    raise _format_mismatch_error()
            if not np.all(np.isfinite(power)):
                raise _format_mismatch_error()
            checked_first_chunk = True
        else:
            x = chunk if win is None else chunk * win
            spec = np.fft.fftshift(np.fft.fft(x))
            power = (spec.real ** 2 + spec.imag ** 2) / win_power
        if count == 0:
            block_start_t = t
        accum += power
        count += 1
        t = t + _dt.timedelta(seconds=dt_per_chunk)

        if count >= n_avg:
            yield block_start_t, count * dt_per_chunk, (accum / count).astype(np.float32)
            accum[:] = 0.0
            count = 0

    if count > 0:
        yield block_start_t, count * dt_per_chunk, (accum / count).astype(np.float32)


def run_rffft(input_path: Optional[str], output_path: str, cfg: FftConfig,
              max_subints_per_file: int = 3600, progress=None) -> None:
    """Batch-mode equivalent of running `rffft -i <input> -f <freq> -s <rate>
    -c <nchan> -t <tint>`, writing one or more strf .bin waterfall files."""
    out = None
    nsub_in_block = 0
    rows = []
    header_meta = None
    file_index = 0

    def flush():
        nonlocal out, nsub_in_block, rows, header_meta, file_index
        if not rows:
            return
        utc0, length_s = header_meta
        path = output_path if file_index == 0 else _indexed_path(output_path, file_index)
        with open(path, "wb") as f:
            header = WaterfallHeader(
                utc_start=tu.mjd2nfd(tu.datetime2mjd(utc0)),
                freq_hz=cfg.freq_hz, bw_hz=cfg.samp_rate_hz,
                length_s=length_s, nchan=cfg.nchan, nsub=len(rows),
            )
            write_block(f, header, np.stack(rows))
        rows = []
        nsub_in_block = 0
        file_index += 1

    n_written = 0
    for utc0, length_s, power in generate_spectra(input_path, cfg):
        if header_meta is None:
            header_meta = (utc0, length_s)
        rows.append(power)
        nsub_in_block += 1
        n_written += 1
        if progress:
            progress(n_written)
        if nsub_in_block >= max_subints_per_file:
            flush()
            header_meta = None
    flush()


def _indexed_path(path: str, index: int) -> str:
    if path.endswith(".bin"):
        return f"{path[:-4]}_{index:04d}.bin"
    return f"{path}_{index:04d}"
