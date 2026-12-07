"""TLE catalog loading and space-track.org retrieval (tleupdate equivalent)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, List, Optional

import requests

from .orbit import Elements, elements_from_tle

SPACETRACK_LOGIN_URL = "https://www.space-track.org/ajaxauth/login"
SPACETRACK_QUERY_URL = (
    "https://www.space-track.org/basicspacedata/query/class/gp/EPOCH/>now-30/"
    "orderby/NORAD_CAT_ID,EPOCH/format/3le"
)


@dataclass
class TleEntry:
    name: str
    line1: str
    line2: str

    @property
    def satno(self) -> int:
        return int(self.line1[2:7])

    def elements(self) -> Elements:
        return elements_from_tle(self.line1, self.line2, self.name)


def parse_tle_text(text: str) -> List[TleEntry]:
    lines = [l.rstrip("\n").rstrip("\r") for l in text.splitlines() if l.strip()]
    entries: List[TleEntry] = []
    i = 0
    while i < len(lines):
        if lines[i].startswith("1 ") and i + 1 < len(lines) and lines[i + 1].startswith("2 "):
            entries.append(TleEntry(name=f"OBJECT {lines[i][2:7].strip()}", line1=lines[i], line2=lines[i + 1]))
            i += 2
        elif i + 2 < len(lines) and lines[i + 1].startswith("1 ") and lines[i + 2].startswith("2 "):
            name = lines[i].lstrip("0").strip() if lines[i].startswith("0 ") else lines[i].strip()
            entries.append(TleEntry(name=name, line1=lines[i + 1], line2=lines[i + 2]))
            i += 3
        else:
            i += 1
    return entries


def load_catalog(path: str) -> List[TleEntry]:
    with open(path, "r") as f:
        return parse_tle_text(f.read())


def save_catalog(path: str, entries: List[TleEntry]) -> None:
    with open(path, "w") as f:
        for e in entries:
            f.write(f"0 {e.name}\n{e.line1}\n{e.line2}\n")


def index_by_satno(entries: List[TleEntry]) -> Dict[int, TleEntry]:
    return {e.satno: e for e in entries}


def default_tle_dir() -> str:
    return os.environ.get("ST_TLEDIR", ".")


def spacetrack_credentials_from_env() -> Optional[Dict[str, str]]:
    """Parse ST_LOGIN="identity=user&password=pass" the same way tleupdate does."""
    login = os.environ.get("ST_LOGIN")
    if not login:
        return None
    creds = {}
    for pair in login.split("&"):
        if "=" in pair:
            k, v = pair.split("=", 1)
            creds[k] = v
    return creds if "identity" in creds and "password" in creds else None


def download_spacetrack_catalog(identity: str, password: str, out_path: Optional[str] = None,
                                 timeout: float = 60.0) -> List[TleEntry]:
    """Log in to space-track.org and fetch the full current GP catalog as 3LE,
    equivalent to the wget login+query sequence in `tleupdate`."""
    session = requests.Session()
    resp = session.post(SPACETRACK_LOGIN_URL, data={"identity": identity, "password": password}, timeout=timeout)
    resp.raise_for_status()
    resp = session.get(SPACETRACK_QUERY_URL, timeout=timeout)
    resp.raise_for_status()
    entries = parse_tle_text(resp.text)
    if out_path:
        save_catalog(out_path, entries)
    return entries
