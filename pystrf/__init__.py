"""pystrf: a Python toolkit for satellite tracking from radio (Doppler) observations.

A from-scratch reimplementation of the ideas in cbassa/strf
(https://github.com/cbassa/strf), mapping each C tool onto the closest
equivalent Python library:

  rffft  (IQ -> FFT waterfall)        -> numpy.fft + pystrf.spectrogram
  rfio   (.bin waterfall file I/O)    -> pystrf.binfile
  rfplot (waterfall viewer)           -> matplotlib + astropy ZScaleInterval + Tkinter GUI
  sgdp4  (SGP4/SDP4 propagator)       -> the `sgp4` package (same Vallado source lineage)
  rftles/rfsites (site geometry)      -> pystrf.sites / pystrf.orbit (ported from rffit.c)
  rffit  (Doppler orbit fitting)      -> scipy.optimize.least_squares + pystrf.fitting
  tleupdate (space-track.org fetch)   -> requests + pystrf.tleio
"""

__version__ = "0.1.0"
