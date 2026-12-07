"""Satellite downlink frequency list: strf's data/frequencies.txt equivalent.

One entry per line:  <NORAD id> <downlink frequency in MHz>   (# comments ok)
A satellite may appear on several lines if it has several downlinks.
"""
from __future__ import annotations

import os
from typing import Dict, List


def default_freqlist_path() -> str:
    return os.path.join(os.environ.get("ST_DATADIR", "."), "data", "frequencies.txt")


def load_freqlist(path: str) -> Dict[int, List[float]]:
    """Return {norad_id: [downlink_Hz, ...]}. Unparsable lines are skipped,
    like strf does."""
    out: Dict[int, List[float]] = {}
    with open(path, "r") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            parts = line.split()
            try:
                satno = int(parts[0])
                freq_hz = float(parts[1]) * 1e6
            except (ValueError, IndexError):
                continue
            out.setdefault(satno, []).append(freq_hz)
    return out
