#!/usr/bin/env python3
"""Command-line equivalent of strf's `tleupdate`: fetch the current catalog
from space-track.org using credentials from the ST_LOGIN environment
variable (same "identity=...&password=..." format), and write it into
ST_TLEDIR/catalog.tle.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pystrf.tleio import default_tle_dir, download_spacetrack_catalog, spacetrack_credentials_from_env


def main():
    p = argparse.ArgumentParser(description="tleupdate: fetch current TLE catalog from space-track.org")
    p.add_argument("--identity", help="space-track.org username (overrides ST_LOGIN)")
    p.add_argument("--password", help="space-track.org password (overrides ST_LOGIN)")
    p.add_argument("-o", dest="output", help="Output path (default: $ST_TLEDIR/catalog.tle)")
    args = p.parse_args()

    identity, password = args.identity, args.password
    if not (identity and password):
        creds = spacetrack_credentials_from_env()
        if not creds:
            p.error("No credentials: set ST_LOGIN=\"identity=user&password=pass\" or pass --identity/--password")
        identity, password = creds["identity"], creds["password"]

    out_path = args.output or os.path.join(default_tle_dir(), "catalog.tle")
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)

    entries = download_spacetrack_catalog(identity, password, out_path=out_path)
    print(f"Wrote {len(entries)} TLEs to {out_path}")


if __name__ == "__main__":
    main()
