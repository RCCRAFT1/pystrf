"""TLE / SGP4 propagation and Doppler geometry.

Python equivalent of strf's sgdp4.c (SGP4/SDP4 propagator) + the geometry
helpers in rffit.c (velocity(), altitude(), equatorial2horizontal()).

The satellite propagator itself is delegated to the `sgp4` package
(https://pypi.org/project/sgp4/), which is a direct port of the same
Vallado SGP4/SDP4 code strf's sgdp4.c is derived from -- the most exact
available Python equivalent. Site geometry is hand-ported from rffit.c so
that both sides of the range-rate calculation live in the same simplified
TEME + GMST-rotation frame that strf uses (no polar motion/nutation --
irrelevant at radio-Doppler precision).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Optional, Tuple

from sgp4.api import Satrec, WGS72, jday

from . import timeutil as tu
from .sites import Site, obspos_xyz

C_KMS = 299792.458  # speed of light, km/s
D2R = math.pi / 180.0
R2D = 180.0 / math.pi


@dataclass
class Elements:
    """Classical orbital elements, TLE-text units (degrees, rev/day)."""
    satno: int
    inc_deg: float
    raan_deg: float
    ecc: float
    argp_deg: float
    ma_deg: float
    mm_revday: float
    bstar: float
    epoch_jd: float       # jdsatepoch
    epoch_jdF: float      # jdsatepochF
    ndot: float = 0.0
    nddot: float = 0.0
    intldesg: str = "25001A"
    classification: str = "U"
    elnum: int = 1
    revnum: int = 1
    name: str = ""

    def as_tuple7(self) -> Tuple[float, float, float, float, float, float, float]:
        return (self.inc_deg, self.raan_deg, self.ecc, self.argp_deg,
                self.ma_deg, self.mm_revday, self.bstar)

    def with_tuple7(self, a) -> "Elements":
        inc, raan, ecc, argp, ma, mm, bstar = a
        ecc = min(max(ecc, 0.0), 0.999)
        mm = max(mm, 0.05)
        return replace(self, inc_deg=inc, raan_deg=tu.modulo(raan, 360.0), ecc=ecc,
                        argp_deg=tu.modulo(argp, 360.0), ma_deg=tu.modulo(ma, 360.0),
                        mm_revday=mm, bstar=bstar)

    def epoch_mjd(self) -> float:
        return self.epoch_jd + self.epoch_jdF - 2400000.5


def elements_from_tle(line1: str, line2: str, name: str = "") -> Elements:
    s = Satrec.twoline2rv(line1, line2)
    return Elements(
        satno=s.satnum,
        inc_deg=s.inclo * R2D,
        raan_deg=s.nodeo * R2D,
        ecc=s.ecco,
        argp_deg=s.argpo * R2D,
        ma_deg=s.mo * R2D,
        mm_revday=s.no_kozai * 1440.0 / (2.0 * math.pi),
        bstar=s.bstar,
        epoch_jd=s.jdsatepoch,
        epoch_jdF=s.jdsatepochF,
        ndot=s.ndot,
        nddot=s.nddot,
        intldesg=s.intldesg,
        classification=s.classification,
        elnum=s.elnum,
        revnum=s.revnum,
        name=name.strip(),
    )


def build_satrec(el: Elements) -> Satrec:
    s = Satrec()
    epoch = el.epoch_jd + el.epoch_jdF - 2433281.5  # days since 1949-12-31 00:00 UT
    no_kozai = el.mm_revday * 2.0 * math.pi / 1440.0
    s.sgp4init(
        WGS72, "i", el.satno, epoch,
        el.bstar, el.ndot, el.nddot,
        el.ecc, el.argp_deg * D2R, el.inc_deg * D2R,
        el.ma_deg * D2R, no_kozai, el.raan_deg * D2R,
    )
    return s


def satpos_xyz(satrec: Satrec, mjd: float) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    jd_whole, jd_frac = jday(*_mjd_to_ymdhms(mjd))
    err, r, v = satrec.sgp4(jd_whole, jd_frac)
    if err != 0:
        raise RuntimeError(f"sgp4 propagation error code {err}")
    return r, v


def _mjd_to_ymdhms(mjd: float):
    dt = tu.mjd2datetime(mjd)
    sec = dt.second + dt.microsecond * 1e-6
    return dt.year, dt.month, dt.day, dt.hour, dt.minute, sec


def velocity(satrec: Satrec, mjd: float, site: Site) -> Tuple[float, float, float]:
    """Range-rate (km/s, +ve = receding), azimuth, altitude (deg) of the
    satellite as seen from `site` at epoch `mjd`. Direct port of velocity()
    in rffit.c."""
    obspos, obsvel = obspos_xyz(mjd, site)
    satpos, satvel = satpos_xyz(satrec, mjd)

    dx = satpos[0] - obspos[0]
    dy = satpos[1] - obspos[1]
    dz = satpos[2] - obspos[2]
    dvx = satvel[0] - obsvel[0]
    dvy = satvel[1] - obsvel[1]
    dvz = satvel[2] - obsvel[2]
    r = math.sqrt(dx * dx + dy * dy + dz * dz)
    v = (dvx * dx + dvy * dy + dvz * dz) / r

    ra = tu.modulo(math.atan2(dy, dx) * R2D, 360.0)
    de = math.asin(dz / r) * R2D
    azi, alt = equatorial2horizontal(mjd, site, ra, de)
    return v, azi, alt


def altitude(satrec: Satrec, mjd: float, site: Site) -> float:
    return velocity(satrec, mjd, site)[2]


def equatorial2horizontal(mjd: float, site: Site, ra_deg: float, de_deg: float) -> Tuple[float, float]:
    h = tu.gmst(mjd) + site.lon - ra_deg
    h_r = h * D2R
    lat_r = site.lat * D2R
    de_r = de_deg * D2R
    azi = tu.modulo(math.atan2(math.sin(h_r), math.cos(h_r) * math.sin(lat_r) - math.tan(de_r) * math.cos(lat_r)) * R2D, 360.0)
    alt = math.asin(math.sin(lat_r) * math.sin(de_r) + math.cos(lat_r) * math.cos(de_r) * math.cos(h_r)) * R2D
    return azi, alt


def _format_tle_exponential(value: float) -> str:
    """Format a value in TLE assumed-decimal-point notation: sign + 5 digit
    mantissa + signed 1 digit exponent, representing sign*0.mmmmm*10^exp
    (8 characters total, e.g. ' 33666-4')."""
    if abs(value) < 1e-9:
        return " 00000-0"
    sign = "-" if value < 0 else " "
    mag = abs(value)
    exp = math.floor(math.log10(mag)) + 1
    mantissa = round(mag / (10.0 ** exp) * 1e5)
    if mantissa >= 100000:
        mantissa //= 10
        exp += 1
    exp_sign = "-" if exp < 0 else "+"
    return f"{sign}{mantissa:05d}{exp_sign}{abs(exp)}"


def format_tle(el: Elements) -> Tuple[str, str]:
    """Render Elements back to a checksum-valid two-line element set,
    matching format_tle() in rffit.c. Column widths follow the fixed-width
    TLE spec exactly (verified against a real 3LE, see orbit.py tests)."""
    sbstar = _format_tle_exponential(el.bstar)

    day_of_year, epoch_year = tu.mjd2doy(el.epoch_mjd())
    yr2 = epoch_year % 100

    satstr = f"{el.satno:05d}"
    # cols: 1 'L' | 2 ' ' | 3-7 satnum | 8 class | 9 ' ' | 10-17 intldesg |
    # 18 ' ' | 19-20 yr | 21-32 day | 33-43 ndot | 44 ' ' | 45-52 nddot |
    # 53 ' ' | 54-61 bstar | 62 ' ' | 63 ephtype | 64 ' ' | 65-68 elnum | 69 checksum
    line1 = (
        f"1 {satstr}{el.classification} {el.intldesg[:8]:<8s} "
        f"{yr2:02d}{day_of_year:012.8f}  .00000000 "
        f" 00000-0 {sbstar} 0 {el.elnum:4d}"
    )
    # cols: 1 'L' | 2 ' ' | 3-7 satnum | 8 ' ' | 9-16 inc | 17 ' ' | 18-25 raan |
    # 26 ' ' | 27-33 ecc(no dp) | 34 ' ' | 35-42 argp | 43 ' ' | 44-51 ma |
    # 52 ' ' | 53-63 mm | 64-68 revnum | 69 checksum
    line2 = (
        f"2 {satstr} {el.inc_deg:8.4f} {el.raan_deg:8.4f} {int(round(el.ecc * 1e7)):07d} "
        f"{el.argp_deg:8.4f} {el.ma_deg:8.4f} {el.mm_revday:11.8f}{el.revnum:5d}"
    )

    def checksum(line: str) -> str:
        total = 0
        for ch in line:
            if ch.isdigit():
                total += int(ch)
            elif ch == "-":
                total += 1
        return str(total % 10)

    line1 = line1 + checksum(line1)
    line2 = line2 + checksum(line2)
    return line1, line2
