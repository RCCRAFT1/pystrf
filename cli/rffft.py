#!/usr/bin/env python3
"""Command-line equivalent of strf's `rffft`: turn an IQ recording (or
stdin/fifo stream) into a timestamped .bin waterfall file.

Examples
--------
Read a raw float32 Gqrx recording:
    rffft.py -i gqrx_20200326_094500_437368000_2000000_fc.raw \\
             -f 437368000 -s 2000000 -F float -o pass.bin

Autodetect frequency/samplerate/format/timestamp from a Gqrx/SatDump filename:
    rffft.py -P -i gqrx_20200326_094500_437368000_2000000_fc.raw -o pass.bin

Pipe from rtl_sdr (stdin):
    rtl_sdr -g 29 -f 97400000 -s 2048000 - | rffft.py -f 97400000 -s 2048000 -F char -o out.bin
"""
import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pystrf import iqsource as iq
from pystrf.spectrogram import FftConfig, run_rffft


def main():
    p = argparse.ArgumentParser(description="rffft: IQ -> timestamped FFT waterfall (.bin)")
    p.add_argument("-i", dest="input", help="Input IQ file (omit to read stdin, for fifo/live SDR piping)")
    p.add_argument("-o", dest="output", required=True, help="Output .bin waterfall file")
    p.add_argument("-f", dest="freq", type=float, help="Center frequency [Hz]")
    p.add_argument("-s", dest="rate", type=float, help="Sample rate [S/s]")
    p.add_argument("-c", dest="nchan", type=int, default=1000, help="Number of spectral channels (default 1000)")
    p.add_argument("-t", dest="tint", type=float, default=1.0, help="Integration time [s] (default 1.0)")
    p.add_argument("-F", dest="fmt", default="float", choices=["char", "int", "float", "wav"],
                    help="Input sample format (default float)")
    p.add_argument("-T", dest="utc_start", help="UTC start timestamp, 'YYYY-MM-DDTHH:MM:SS'")
    p.add_argument("-P", dest="autodetect", action="store_true",
                    help="Parse frequency/samplerate/format/timestamp from a Gqrx/SatDump filename")
    args = p.parse_args()

    freq_hz, rate_hz, fmt, utc_start = args.freq, args.rate, args.fmt, None
    if args.utc_start:
        utc_start = dt.datetime.strptime(args.utc_start, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc)

    if args.autodetect:
        if not args.input:
            p.error("-P requires -i <file>")
        params = iq.parse_filename(args.input)
        if params is None:
            p.error("Could not parse filename for -P")
        freq_hz = freq_hz or params.freq_hz
        rate_hz = rate_hz or params.samp_rate_hz
        fmt = params.fmt
        utc_start = utc_start or params.utc_start

    if freq_hz is None or rate_hz is None:
        p.error("Center frequency (-f) and sample rate (-s) are required (or use -P)")

    cfg = FftConfig(freq_hz=freq_hz, samp_rate_hz=rate_hz, nchan=args.nchan, tint_s=args.tint,
                     fmt=fmt, utc_start=utc_start)

    def progress(n):
        print(f"\r{n} spectra written", end="", file=sys.stderr)

    run_rffft(args.input, args.output, cfg, progress=progress)
    print(file=sys.stderr)


if __name__ == "__main__":
    main()
