"""Predicted Doppler tracks for many satellites at once (rftrace.c equivalent).

Vectorized with sgp4's SatrecArray so a full catalog (~10k objects) can be
screened for visibility from a site in about a second, then only the
survivors are evaluated densely for plotting.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence, Tuple

import numpy as np
from sgp4.api import Satrec, SatrecArray

from . import timeutil as tu
from .orbit import C_KMS
from .sites import Site, obspos_xyz
from .tleio import TleEntry


@dataclass
class Track:
    satno: int
    name: str
    nominal_hz: float        # assumed/known transmit frequency
    mjds: np.ndarray         # sample times
    freq_hz: np.ndarray      # predicted received frequency; NaN while below min elevation
    alt_deg: np.ndarray
    max_el: float


def _geometry(satrecs: Sequence[Satrec], mjds: np.ndarray, site: Site) -> Tuple[np.ndarray, np.ndarray]:
    """Return (alt_deg, range_rate_km_s), each shaped (nsat, ntime); NaN where
    SGP4 failed."""
    whole = np.floor(mjds)
    jd = whole + 2400000.5       # exact x.5 value, keeps full precision in fr
    fr = mjds - whole
    e, r, v = SatrecArray(list(satrecs)).sgp4(jd, fr)

    obs = [obspos_xyz(m, site) for m in mjds]
    opos = np.array([o[0] for o in obs])      # (nt, 3)
    ovel = np.array([o[1] for o in obs])

    d = r - opos[None, :, :]
    dv = v - ovel[None, :, :]
    rng = np.linalg.norm(d, axis=2)
    rr = np.sum(d * dv, axis=2) / rng

    ra = np.degrees(np.arctan2(d[:, :, 1], d[:, :, 0]))
    de = np.arcsin(np.clip(d[:, :, 2] / rng, -1.0, 1.0))
    gm = np.array([tu.gmst(m) for m in mjds])
    h = np.radians(gm[None, :] + site.lon - ra)
    lat = np.radians(site.lat)
    alt = np.degrees(np.arcsin(np.clip(
        np.sin(lat) * np.sin(de) + np.cos(lat) * np.cos(de) * np.cos(h), -1.0, 1.0)))

    bad = e != 0
    alt = np.where(bad, np.nan, alt)
    rr = np.where(bad, np.nan, rr)
    return alt, rr


def find_tracks(pairs: List[Tuple[TleEntry, float]], site: Site, mjd_start: float,
                mjd_end: float, min_el_deg: float = 0.0, max_tracks: int = 400,
                n_screen: int = 40, n_dense: int = 300) -> List[Track]:
    """pairs: (TLE entry, nominal downlink Hz). Returns visible tracks sorted by
    peak elevation (best first)."""
    satrecs, kept = [], []
    for entry, f_nom in pairs:
        try:
            satrecs.append(Satrec.twoline2rv(entry.line1, entry.line2))
            kept.append((entry, f_nom))
        except Exception:
            continue
    if not satrecs:
        return []

    # Stage 1: coarse visibility screen over the whole catalog
    t_screen = np.linspace(mjd_start, mjd_end, n_screen)
    alt, _ = _geometry(satrecs, t_screen, site)
    with np.errstate(all="ignore"):
        peak = np.nanmax(np.where(np.isnan(alt), -np.inf, alt), axis=1)
    order = [i for i in np.argsort(-peak) if peak[i] >= min_el_deg][:max_tracks]
    if not order:
        return []

    # Stage 2: dense curves for the survivors only
    sub_recs = [satrecs[i] for i in order]
    t_dense = np.linspace(mjd_start, mjd_end, n_dense)
    alt_d, rr_d = _geometry(sub_recs, t_dense, site)

    tracks: List[Track] = []
    for row, i in enumerate(order):
        entry, f_nom = kept[i]
        freq = (1.0 - rr_d[row] / C_KMS) * f_nom
        freq = np.where(alt_d[row] >= min_el_deg, freq, np.nan)
        tracks.append(Track(satno=entry.satno, name=entry.name, nominal_hz=f_nom,
                            mjds=t_dense, freq_hz=freq, alt_deg=alt_d[row], max_el=float(peak[i])))
    return tracks
