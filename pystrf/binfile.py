"""Waterfall .bin file I/O: Python equivalent of rfio.c.

File layout (one or more concatenated blocks):
    256-byte human readable header, NUL-padded, e.g.:
        HEADER
        UTC_START    2018-01-12T15:59:13.524
        FREQ         2244000000.000000 Hz
        BW           4000000.000000 Hz
        LENGTH       0.998922 s
        NCHAN        40000
        NSUB         60
        END
    followed by NSUB * NCHAN float32 power values (row-major: NSUB rows of
    NCHAN channels each).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import BinaryIO, List, Tuple

import numpy as np

from . import timeutil as tu

HEADER_SIZE = 256

_HEADER_RE = re.compile(
    r"HEADER\nUTC_START\s+(?P<utc>\S+)\nFREQ\s+(?P<freq>[-0-9.eE+]+) Hz\n"
    r"BW\s+(?P<bw>[-0-9.eE+]+) Hz\nLENGTH\s+(?P<length>[-0-9.eE+]+) s\n"
    r"NCHAN\s+(?P<nchan>\d+)\nNSUB\s+(?P<nsub>\d+)\n"
)


@dataclass
class WaterfallHeader:
    utc_start: str
    freq_hz: float
    bw_hz: float
    length_s: float
    nchan: int
    nsub: int

    def mjd_start(self) -> float:
        return tu.nfd2mjd(self.utc_start)

    def to_bytes(self) -> bytes:
        text = (
            f"HEADER\nUTC_START    {self.utc_start}\nFREQ         {self.freq_hz:.6f} Hz\n"
            f"BW           {self.bw_hz:.6f} Hz\nLENGTH       {self.length_s:.6f} s\n"
            f"NCHAN        {self.nchan}\nNSUB         {self.nsub}\nEND\n"
        )
        raw = text.encode("ascii")
        if len(raw) > HEADER_SIZE:
            raise ValueError("header exceeds 256 bytes")
        return raw + b"\x00" * (HEADER_SIZE - len(raw))


@dataclass
class WaterfallBlock:
    header: WaterfallHeader
    data: np.ndarray  # shape (nsub, nchan), linear power

    def freqs_hz(self) -> np.ndarray:
        h = self.header
        return h.freq_hz + np.linspace(-0.5 * h.bw_hz, 0.5 * h.bw_hz, h.nchan, endpoint=False)

    def times_mjd(self) -> np.ndarray:
        h = self.header
        t0 = h.mjd_start()
        dt_days = h.length_s / 86400.0
        return t0 + dt_days * (np.arange(h.nsub) + 0.5)


def parse_header(raw: bytes) -> WaterfallHeader:
    text = raw.split(b"\x00", 1)[0].decode("ascii", errors="replace")
    m = _HEADER_RE.match(text)
    if not m:
        raise ValueError("Not a valid strf waterfall header")
    return WaterfallHeader(
        utc_start=m.group("utc"),
        freq_hz=float(m.group("freq")),
        bw_hz=float(m.group("bw")),
        length_s=float(m.group("length")),
        nchan=int(m.group("nchan")),
        nsub=int(m.group("nsub")),
    )


def read_blocks(path: str) -> List[WaterfallBlock]:
    blocks: List[WaterfallBlock] = []
    with open(path, "rb") as f:
        while True:
            raw = f.read(HEADER_SIZE)
            if len(raw) < HEADER_SIZE:
                break
            header = parse_header(raw)
            n = header.nsub * header.nchan
            data = np.fromfile(f, dtype=np.float32, count=n)
            if data.size < n:
                break
            blocks.append(WaterfallBlock(header=header, data=data.reshape(header.nsub, header.nchan)))
    return blocks


def write_block(f: BinaryIO, header: WaterfallHeader, data: np.ndarray) -> None:
    f.write(header.to_bytes())
    np.asarray(data, dtype=np.float32).tofile(f)


@dataclass
class Waterfall:
    """A full waterfall assembled from one or more concatenated blocks."""
    freq_hz: float
    bw_hz: float
    nchan: int
    data: np.ndarray       # shape (ntime, nchan), linear power
    times_mjd: np.ndarray  # shape (ntime,)

    def freqs_hz(self) -> np.ndarray:
        return self.freq_hz + np.linspace(-0.5 * self.bw_hz, 0.5 * self.bw_hz, self.nchan, endpoint=False)

    @classmethod
    def from_file(cls, path: str) -> "Waterfall":
        blocks = read_blocks(path)
        if not blocks:
            raise ValueError(f"No waterfall blocks found in {path}")
        h0 = blocks[0].header
        data = np.concatenate([b.data for b in blocks], axis=0)
        times = np.concatenate([b.times_mjd() for b in blocks])
        return cls(freq_hz=h0.freq_hz, bw_hz=h0.bw_hz, nchan=h0.nchan, data=data, times_mjd=times)
