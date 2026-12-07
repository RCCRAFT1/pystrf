"""Observing site handling: strf's data/sites.txt format (rfsites.c equivalent)."""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

from . import timeutil as tu

XKMPER = 6378.137  # km, Earth equatorial radius
FLAT = 1.0 / 298.257  # Earth flattening


@dataclass
class Site:
    id: int
    abbrev: str = "AB"
    lat: float = 0.0   # degrees
    lon: float = 0.0   # degrees
    alt_km: float = 0.0
    observer: str = ""

    def format_line(self) -> str:
        alt_m = self.alt_km * 1000.0
        # Observer name starts at column 38, where strf's C parser expects it.
        return f"{self.id:04d} {self.abbrev:<2s} {self.lat:9.4f} {self.lon:9.4f} {alt_m:7.0f}   {self.observer}"


def default_sites_path() -> str:
    env_sites = os.environ.get("ST_SITES_TXT")
    if env_sites:
        return env_sites
    datadir = os.environ.get("ST_DATADIR", ".")
    return os.path.join(datadir, "data", "sites.txt")


def load_sites(path: Optional[str] = None) -> Dict[int, Site]:
    path = path or default_sites_path()
    sites: Dict[int, Site] = {}
    if not os.path.exists(path):
        return sites
    with open(path, "r") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line.strip() or line.strip().startswith("#"):
                continue
            # Whitespace-separated like strf's sscanf("%4d %2s %lf %lf %f"),
            # so negative longitudes etc. never get clipped by column slicing.
            parts = line.split(None, 5)
            try:
                sid = int(parts[0])
                abbrev = parts[1]
                lat = float(parts[2])
                lon = float(parts[3])
                alt_m = float(parts[4])
                observer = parts[5].strip() if len(parts) > 5 else ""
            except (ValueError, IndexError):
                continue
            sites[sid] = Site(id=sid, abbrev=abbrev, lat=lat, lon=lon, alt_km=alt_m / 1000.0, observer=observer)
    return sites


def save_sites(sites: Dict[int, Site], path: Optional[str] = None) -> None:
    path = path or default_sites_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as f:
        f.write("# No ID   Latitude Longitude   Elev   Observer\n")
        for sid in sorted(sites):
            f.write(sites[sid].format_line() + "\n")


def get_site(sites: Dict[int, Site], site_id: int) -> Site:
    return sites.get(site_id, Site(id=site_id))


def obspos_xyz(mjd: float, site: Site) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    """Site position/velocity (km, km/s) in the TEME-equivalent inertial frame,
    matching rffit.c's obspos_xyz(): oblate-Earth site location rotated by GMST.
    """
    d2r = math.pi / 180.0
    sl = math.sin(site.lat * d2r)
    ff = math.sqrt(1.0 - FLAT * (2.0 - FLAT) * sl * sl)
    gc = 1.0 / ff + site.alt_km / XKMPER
    gs = (1.0 - FLAT) ** 2 / ff + site.alt_km / XKMPER

    theta = tu.gmst(mjd) + site.lon
    dtheta = tu.dgmst(mjd) * d2r / 86400.0

    cl = math.cos(site.lat * d2r)
    ct = math.cos(theta * d2r)
    st = math.sin(theta * d2r)

    pos = (
        gc * cl * ct * XKMPER,
        gc * cl * st * XKMPER,
        gs * sl * XKMPER,
    )
    vel = (
        -gc * cl * st * XKMPER * dtheta,
        gc * cl * ct * XKMPER * dtheta,
        0.0,
    )
    return pos, vel
