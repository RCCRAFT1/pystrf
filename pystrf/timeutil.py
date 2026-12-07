"""Time conversions matching strf's rftime.c / rffit.c conventions (UTC, MJD)."""
from __future__ import annotations

import datetime as _dt

MJD_UNIX_EPOCH = 40587.0  # MJD of 1970-01-01T00:00:00


def modulo(x: float, y: float) -> float:
    r = x % y
    if r < 0.0:
        r += y
    return r


def date2mjd(year: int, month: int, day: float) -> float:
    """day may carry a fractional part (matches strf's date2mjd)."""
    if month <= 2:
        year -= 1
        month += 12
    a = year // 100
    b = 2 - a + a // 4
    jd = int(365.25 * (year + 4716)) + int(30.6001 * (month + 1)) + day + b - 1524.5
    return jd - 2400000.5


def datetime2mjd(dt: _dt.datetime) -> float:
    if dt.tzinfo is not None:
        dt = dt.astimezone(_dt.timezone.utc).replace(tzinfo=None)
    day = dt.day + (dt.hour + (dt.minute + (dt.second + dt.microsecond * 1e-6) / 60.0) / 60.0) / 24.0
    return date2mjd(dt.year, dt.month, day)


def mjd2datetime(mjd: float) -> _dt.datetime:
    epoch = _dt.datetime(1858, 11, 17, tzinfo=_dt.timezone.utc)
    return epoch + _dt.timedelta(days=mjd)


def mjd2nfd(mjd: float) -> str:
    """strf-style timestamp: YYYY-MM-DDTHH:MM:SS.sss"""
    dt = mjd2datetime(mjd)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}"


def nfd2mjd(nfd: str) -> float:
    """Parse 'YYYY-MM-DDTHH:MM:SS[.sss]' into an MJD."""
    nfd = nfd.strip()
    fmt = "%Y-%m-%dT%H:%M:%S.%f" if "." in nfd else "%Y-%m-%dT%H:%M:%S"
    dt = _dt.datetime.strptime(nfd, fmt).replace(tzinfo=_dt.timezone.utc)
    return datetime2mjd(dt)


def gmst(mjd: float) -> float:
    """Greenwich Mean Sidereal Time in degrees (identical formula to rffit.c gmst())."""
    t = (mjd - 51544.5) / 36525.0
    g = 280.46061837 + 360.98564736629 * (mjd - 51544.5) + t * t * (0.000387933 - t / 38710000.0)
    return modulo(g, 360.0)


def dgmst(mjd: float) -> float:
    """Rate of change of GMST, degrees/day (rffit.c dgmst())."""
    t = (mjd - 51544.5) / 36525.0
    return 360.98564736629 + t * (0.000387933 - t / 38710000.0)


def mjd2doy(mjd: float):
    dt = mjd2datetime(mjd)
    yr = dt.year
    jan1 = _dt.datetime(yr, 1, 1, tzinfo=_dt.timezone.utc)
    doy = (dt - jan1).total_seconds() / 86400.0 + 1.0
    return doy, yr


def doy2mjd(year: int, doy: float) -> float:
    return date2mjd(year, 1, doy)
