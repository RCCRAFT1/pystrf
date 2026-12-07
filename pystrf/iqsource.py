"""IQ data ingestion: files, stdin/fifo, and WAV recordings.

Python equivalent of rffft's input handling (-F char/int/float/wav, -P
filename autodetection for Gqrx/SatDump recordings).
"""
from __future__ import annotations

import os
import re
import datetime as _dt
from dataclasses import dataclass
from typing import BinaryIO, Iterator, Optional

import numpy as np

DTYPE_MAP = {
    "char": np.int8,     # rtl_sdr, hackrf: interleaved I/Q int8
    "int": np.int16,     # Adalm Pluto etc: interleaved I/Q int16
    "float": np.float32, # gqrx raw recordings: interleaved I/Q float32
}

_SCALE = {
    "char": 128.0,
    "int": 32768.0,
    "float": 1.0,
}


@dataclass
class IQParams:
    freq_hz: float
    samp_rate_hz: float
    fmt: str                       # 'char' | 'int' | 'float' | 'wav'
    utc_start: Optional[_dt.datetime] = None


_GQRX_RE = re.compile(
    r"gqrx_(?P<date>\d{8})_(?P<time>\d{6})_(?P<freq>\d+)_(?P<sr>\d+)_fc")
_SATDUMP_RE = re.compile(
    r"(?P<date>\d{8})_(?P<time>\d{6})_(?P<freq>\d+)SPS_(?P<sr>\d+)SPS")


def parse_filename(path: str) -> Optional[IQParams]:
    """Best-effort filename parameter extraction, matching rffft's -P option
    for Gqrx- and SatDump-style filenames."""
    base = os.path.basename(path)
    ext = os.path.splitext(base)[1].lower()
    fmt = "wav" if ext == ".wav" else "float"

    m = _GQRX_RE.search(base)
    if m:
        dt = _dt.datetime.strptime(m.group("date") + m.group("time"), "%Y%m%d%H%M%S")
        return IQParams(freq_hz=float(m.group("freq")), samp_rate_hz=float(m.group("sr")),
                         fmt=fmt, utc_start=dt.replace(tzinfo=_dt.timezone.utc))
    m = _SATDUMP_RE.search(base)
    if m:
        dt = _dt.datetime.strptime(m.group("date") + m.group("time"), "%Y%m%d%H%M%S")
        return IQParams(freq_hz=float(m.group("freq")), samp_rate_hz=float(m.group("sr")),
                         fmt=fmt, utc_start=dt.replace(tzinfo=_dt.timezone.utc))
    return None


def read_raw_chunks(f: BinaryIO, fmt: str, chunk_samples: int) -> Iterator[np.ndarray]:
    """Yield complex64 IQ chunks of `chunk_samples` from a raw interleaved
    I/Q binary stream (int8/int16/float32), matching -F char/int/float."""
    if fmt not in DTYPE_MAP:
        raise ValueError(f"Unsupported raw IQ format: {fmt}")
    dtype = DTYPE_MAP[fmt]
    scale = _SCALE[fmt]
    itemsize = np.dtype(dtype).itemsize
    nbytes = chunk_samples * 2 * itemsize
    while True:
        raw = f.read(nbytes)
        if len(raw) < nbytes:
            return
        samples = np.frombuffer(raw, dtype=dtype).astype(np.float32)
        iq = (samples[0::2] + 1j * samples[1::2]) / scale
        yield iq.astype(np.complex64)


def read_wav_chunks(path: str, chunk_samples: int) -> Iterator[np.ndarray]:
    """Yield complex64 IQ chunks from a WAV recording (2-channel I/Q,
    16-bit int or 32-bit float, including RF64/WAV64)."""
    import soundfile as sf

    with sf.SoundFile(path, "r") as f:
        if f.channels != 2:
            raise ValueError("Expected a 2-channel (I/Q) WAV file")
        while True:
            block = f.read(frames=chunk_samples, dtype="float32", always_2d=True)
            if block.shape[0] < chunk_samples:
                return
            iq = (block[:, 0] + 1j * block[:, 1]).astype(np.complex64)
            yield iq


def wav_sample_rate(path: str) -> float:
    import soundfile as sf
    with sf.SoundFile(path, "r") as f:
        return float(f.samplerate)
