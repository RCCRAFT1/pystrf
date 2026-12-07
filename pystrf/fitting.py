"""Doppler-curve orbit fitting: Python equivalent of rffit.c's chisq() /
fit_curve() / versafit() combination.

strf minimizes chisq(a) over up to 7 classical elements
(inclination, RAAN, eccentricity, arg. of perigee, mean anomaly,
mean motion, Bstar) using a custom Levenberg-Marquardt-like routine
(versafit.c). scipy.optimize.least_squares with method='lm' (or
'trf' when bounds are needed) is the direct, well-tested Python
equivalent of that routine.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import numpy as np
from scipy.optimize import least_squares, brentq

from .datafile import Measurement
from .orbit import Elements, C_KMS, build_satrec, velocity
from .sites import Site
from . import timeutil as tu

ELEMENT_NAMES = ["Inclination", "Ascending Node", "Eccentricity",
                  "Arg. of Perigee", "Mean Anomaly", "Mean Motion", "B*"]


@dataclass
class FitResult:
    elements: Elements
    freq0_hz: float           # fitted (or fixed) transmit frequency
    rms_khz: float
    n_used: int
    residuals_khz: np.ndarray
    mjd_tca: Optional[float]


def _velocities(elements: Elements, mjds: np.ndarray, sites_by_id, site_ids,
                 rsite_ids=None):
    satrec = build_satrec(elements)
    v = np.empty(len(mjds))
    for i, (mjd, sid) in enumerate(zip(mjds, site_ids)):
        site = sites_by_id[sid]
        v[i], _azi, _alt = velocity(satrec, mjd, site)
    v1 = None
    if rsite_ids is not None:
        v1 = np.empty(len(mjds))
        for i, (mjd, rid) in enumerate(zip(mjds, rsite_ids)):
            if rid is None:
                v1[i] = np.nan
                continue
            site = sites_by_id[rid]
            v1[i], _azi, _alt = velocity(satrec, mjd, site)
    return satrec, v, v1


def predict_freq_curve(elements: Elements, mjds: Sequence[float], site: Site,
                        freq0_hz: float) -> np.ndarray:
    """Convenience helper: predicted downlink frequency (Hz) at each mjd for
    a single monostatic site, given a fixed transmit frequency."""
    satrec = build_satrec(elements)
    mjds = np.asarray(mjds, dtype=float)
    freq = np.empty_like(mjds)
    for i, mjd in enumerate(mjds):
        v, _azi, _alt = velocity(satrec, mjd, site)
        freq[i] = (1.0 - v / C_KMS) * freq0_hz
    return freq


def fit_curve(initial: Elements, measurements: List[Measurement], sites_by_id,
              free_mask: Sequence[bool], fit_freq: bool = True,
              fixed_freq_hz: Optional[float] = None,
              only_selected: bool = True) -> FitResult:
    """Fit the classical elements flagged True in `free_mask`
    (order: inc, raan, ecc, argp, ma, mm, bstar) to the measured Doppler
    curve. Mirrors chisq()/fit_curve() in rffit.c, including the analytic
    (linear) solve for the transmit frequency when fit_freq is True."""
    pts = [m for m in measurements if (m.selected or not only_selected)]
    if not pts:
        raise ValueError("No measurements to fit")

    mjds = np.array([m.mjd for m in pts])
    freq_khz = np.array([m.freq_hz * 1e-3 for m in pts])
    site_ids = [m.site_id for m in pts]
    rsite_ids = [m.rsite_id for m in pts]
    bistatic = any(r is not None for r in rsite_ids)

    x0 = np.array(initial.as_tuple7())
    free_idx = [i for i, f in enumerate(free_mask) if f]
    fixed_idx = [i for i in range(7) if i not in free_idx]

    def full_params(x_free):
        a = x0.copy()
        for i, val in zip(free_idx, x_free):
            a[i] = val
        return a

    state = {"ffit_hz": fixed_freq_hz or 0.0}

    def residuals(x_free):
        a = full_params(x_free)
        els = initial.with_tuple7(tuple(a))
        satrec, v, v1 = _velocities(els, mjds, sites_by_id, site_ids,
                                     rsite_ids if bistatic else None)
        if bistatic:
            fac = np.array([
                (1.0 - v[i] / C_KMS) * (1.0 - v1[i] / C_KMS) if rsite_ids[i] is not None
                else (1.0 - v[i] / C_KMS)
                for i in range(len(v))
            ])
        else:
            fac = 1.0 - v / C_KMS

        if fit_freq:
            ffit_khz = np.sum(fac * freq_khz) / np.sum(fac * fac)
        else:
            ffit_khz = (fixed_freq_hz or 0.0) * 1e-3
        state["ffit_hz"] = ffit_khz * 1e3

        f_model = fac * ffit_khz
        return freq_khz - f_model

    if free_idx:
        result = least_squares(residuals, x0[free_idx], method="lm", max_nfev=2000)
        best_free = result.x
    else:
        best_free = np.array([])

    a_best = full_params(best_free)
    resid = residuals(best_free)  # also refreshes state["ffit_hz"] at best-fit
    fitted_elements = initial.with_tuple7(tuple(a_best))

    rms_khz = float(np.sqrt(np.mean(resid ** 2))) if len(resid) else 0.0

    mjd_tca = _find_tca(fitted_elements, mjds.min(), mjds.max(), sites_by_id,
                         site_ids[len(site_ids) // 2])

    return FitResult(elements=fitted_elements, freq0_hz=state["ffit_hz"],
                      rms_khz=rms_khz, n_used=len(pts), residuals_khz=resid,
                      mjd_tca=mjd_tca)


def _find_tca(elements: Elements, mjd_min: float, mjd_max: float, sites_by_id,
              site_id: int, n: int = 400) -> Optional[float]:
    """Time of closest approach: the zero-crossing of range-rate (v goes
    from negative/approaching to positive/receding) within [mjd_min, mjd_max],
    matching the mjdtca search in rffit.c's main plotting loop."""
    if site_id not in sites_by_id:
        return None
    satrec = build_satrec(elements)
    site = sites_by_id[site_id]
    ts = np.linspace(mjd_min, mjd_max, n)
    vs = np.empty(n)
    alts = np.empty(n)
    for i, t in enumerate(ts):
        vs[i], _azi, alts[i] = velocity(satrec, t, site)

    for i in range(1, n):
        if alts[i] <= 0:
            continue
        if vs[i - 1] < 0.0 and vs[i] >= 0.0:
            try:
                def f(mjd):
                    v, _a, _al = velocity(satrec, mjd, site)
                    return v
                return brentq(f, ts[i - 1], ts[i])
            except ValueError:
                return float(ts[i])
    return None


def compute_rms(elements: Elements, measurements: List[Measurement], sites_by_id,
                 freq0_hz: float, only_selected: bool = True) -> float:
    pts = [m for m in measurements if (m.selected or not only_selected)]
    if not pts:
        return 0.0
    mjds = np.array([m.mjd for m in pts])
    freq_khz = np.array([m.freq_hz * 1e-3 for m in pts])
    site_ids = [m.site_id for m in pts]
    satrec, v, _ = _velocities(elements, mjds, sites_by_id, site_ids)
    f_model = (1.0 - v / C_KMS) * (freq0_hz * 1e-3)
    return float(np.sqrt(np.mean((freq_khz - f_model) ** 2)))
