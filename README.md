# pystrf

A Python reimplementation of the ideas in [cbassa/strf](https://github.com/cbassa/strf)
("satellite tracking toolkit for RF observations"): turn IQ recordings into
timestamped spectrogram waterfalls, identify satellites from their Doppler
signature, and fit/refine orbital elements against measured Doppler curves.
Ships with a Tkinter GUI in the same spirit as strf's `rfplot`/`rffit`
interactive tools, plus CLI scripts equivalent to `rffft`/`tleupdate`.

## Why a rewrite instead of a wrapper

strf is a set of C programs (built on PGPLOT, GSL, FFTW, libsox) tied to a
Linux SDR workflow. pystrf keeps the same *ideas* -- FFT waterfalls, SGP4
Doppler prediction, nonlinear least-squares orbit fitting -- but expresses
each one with the closest-fit, well-maintained Python library instead of
porting the C line by line:

| strf component | What it does | pystrf equivalent |
|---|---|---|
| `rffft.c` | IQ -> FFT -> timestamped `.bin` waterfall | `numpy.fft` in [`pystrf/spectrogram.py`](pystrf/spectrogram.py) |
| `rfio.c` | `.bin` waterfall file header/data I/O | [`pystrf/binfile.py`](pystrf/binfile.py) (byte-compatible with strf's format) |
| `sgdp4.c` | SGP4/SDP4 orbit propagator | the [`sgp4`](https://pypi.org/project/sgp4/) package -- same Vallado source lineage as strf's propagator |
| `rftles.c` / site geometry in `rffit.c` | GMST + oblate-Earth site position, topocentric range-rate | ported by hand into [`pystrf/sites.py`](pystrf/sites.py) / [`pystrf/orbit.py`](pystrf/orbit.py) (same formulas, numpy/math) |
| `rffit.c` (`chisq`, `versafit`) | Nonlinear least-squares fit of classical elements to a Doppler curve | `scipy.optimize.least_squares` in [`pystrf/fitting.py`](pystrf/fitting.py) |
| `zscale.c` | IRAF-style contrast stretch for the waterfall display | `astropy.visualization.ZScaleInterval` |
| `rfplot.c` (PGPLOT UI) | Interactive waterfall viewer + track picking | matplotlib-in-Tkinter, [`pystrf/gui/waterfall_tab.py`](pystrf/gui/waterfall_tab.py) |
| `rffit.c` (PGPLOT UI) | Interactive Doppler-curve fit UI | matplotlib-in-Tkinter, [`pystrf/gui/fit_tab.py`](pystrf/gui/fit_tab.py) |
| `tleupdate` | space-track.org login + bulk TLE download | `requests` in [`pystrf/tleio.py`](pystrf/tleio.py) |
| `rfsites.c` (`sites.txt`) | Observing site catalog | [`pystrf/sites.py`](pystrf/sites.py), same fixed-column text format |
| data `.dat` files | Tabulated Doppler measurements | [`pystrf/datafile.py`](pystrf/datafile.py), same `mjd freq_Hz flux site_id [rsite_id]` format |

Files are kept **format-compatible** with strf where practical (`.bin`
waterfalls, `sites.txt`, `.dat` measurement files, TLE catalogs), so you can
mix and match with a real strf install if you have one.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Tkinter ships with most Python installs; on Debian/Ubuntu if it's missing:
`sudo apt install python3-tk`.

## Run the GUI

```bash
python3 main.py
```

Three tabs:

1. **Capture / FFT (rffft)** -- point at a raw IQ file (int8/int16/float32,
   or WAV -- Gqrx/SatDump/SDR-Console recordings) or autodetect
   frequency/samplerate/timestamp from the filename, and generate a `.bin`
   waterfall.
2. **Waterfall (rfplot)** -- open a `.bin` waterfall, load a TLE catalog and
   `sites.txt`, see predicted Doppler tracks overlaid on the spectrogram for
   every satellite that could plausibly be in frame, click a candidate in
   the list to highlight its track, click on the plot to tabulate
   frequency/time points, and save them as a `.dat` file.
3. **Doppler Fit (rffit)** -- load a `.dat` file and a TLE, pick which
   classical elements are free (Inclination, Eccentricity, Mean Anomaly,
   B\*, Ascending Node, Argument of Perigee, Mean Motion), and run the fit.
   Shows the fitted curve, a velocity-space inset, measurement count/rms/TCA,
   and lets you export the refined two-line elements.

## CLI

```bash
# Equivalent of: rffft -i <file> -f <freq> -s <rate> -c <nchan> -t <tint>
python3 cli/rffft.py -i recording.raw -f 437368000 -s 2000000 -F float -o pass.bin

# Autodetect params from a Gqrx/SatDump filename
python3 cli/rffft.py -P -i gqrx_20200326_094500_437368000_2000000_fc.raw -o pass.bin

# Equivalent of: tleupdate (reads ST_LOGIN from the environment)
export ST_LOGIN="identity=you@example.com&password=secret"
python3 cli/tleupdate.py
```

## Data formats

- **Waterfall `.bin`**: 256-byte NUL-padded ASCII header (`HEADER` /
  `UTC_START` / `FREQ` / `BW` / `LENGTH` / `NCHAN` / `NSUB` / `END`) followed
  by `NSUB * NCHAN` little-endian float32 power values.
- **`sites.txt`**: `NNNN AB LAT.LATLAT LON.LONLON ELEV_M   Observer name`.
- **`.dat` measurements**: `mjd freq_Hz flux site_id [rsite_id]`, one per
  line (`rsite_id` only for bistatic/forward-scatter setups).
- **TLE catalogs**: standard 3-line (`0 NAME` / line 1 / line 2) or bare
  2-line groups.

## Notes / limitations

- Site geometry intentionally reproduces strf's simplified model (GMST
  rotation + oblate-Earth site position in the SGP4 TEME frame, no polar
  motion/nutation) -- this matches strf's own precision and is far beyond
  what matters at radio-Doppler accuracy.
- Fitting many classical elements at once from a single short pass is
  genuinely under-constrained (real orbit determination, not a bug) --
  strf's own workflow is to free only 1-3 elements at a time, same as here.
- Live SDR capture (rtl_sdr/hackrf/Pluto/gqrx piping into `rffft`) is
  supported via the CLI's stdin/fifo mode, same shell patterns as strf's
  README; the GUI's Capture tab is file-based.


Attention! You may need to update your version of Tkinter if the GUI doesn't show up right away, like on a MacOS System.
