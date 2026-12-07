"""Read/write strf's tabulated Doppler measurement (.dat) files.

Format (one measurement per line), matching decode_line() in rffit.c:

    <mjd> <freq_Hz> <flux> <site_id> [<rsite_id>]

`freq_Hz` is the measured frequency in Hz; internally strf (and this
package) works in kHz once loaded.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional


@dataclass
class Measurement:
    mjd: float
    freq_hz: float
    flux: float = 1.0
    site_id: int = 0
    rsite_id: Optional[int] = None  # bistatic transmitter site, if any
    selected: bool = True           # flag==2 (highlighted) vs flag==1 in strf


def load_datfile(path: str) -> List[Measurement]:
    out: List[Measurement] = []
    with open(path, "r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) < 4:
                continue
            mjd = float(parts[0])
            freq_hz = float(parts[1])
            flux = float(parts[2])
            site_id = int(float(parts[3]))
            rsite_id = int(float(parts[4])) if len(parts) > 4 else None
            out.append(Measurement(mjd=mjd, freq_hz=freq_hz, flux=flux,
                                    site_id=site_id, rsite_id=rsite_id))
    return out


def save_datfile(path: str, measurements: List[Measurement], only_selected: bool = False) -> None:
    with open(path, "w") as f:
        for m in measurements:
            if only_selected and not m.selected:
                continue
            if m.rsite_id is not None:
                f.write(f"{m.mjd:.6f} {m.freq_hz:.2f} {m.flux:.2f} {m.site_id} {m.rsite_id}\n")
            else:
                f.write(f"{m.mjd:.6f} {m.freq_hz:.2f} {m.flux:.2f} {m.site_id}\n")
