"""GCC-PHAT delay on synthetic signals. No microphones, no network."""

import numpy as np
import pytest

from bwr_server.doa import gcc_phat


def _delay(x: np.ndarray, samples: float) -> np.ndarray:
    """Circular fractional delay. Positive samples make the result later."""
    n = len(x)
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(n)
    spec = spec * np.exp(-2j * np.pi * freqs * samples)
    return np.fft.irfft(spec, n)


def test_integer_delays_are_exact():
    rng = np.random.default_rng(1)
    fs = 16000
    x = rng.standard_normal(4096)
    for delay in (0, 1, 4, 11, -3, -8):
        y = np.roll(x, delay)
        peak = gcc_phat(x, y, fs, interp=8, f_lo=0.0, f_hi=fs / 2)
        # Parabolic interpolation can nudge an integer bin by about a thousandth
        # of a sample. The recovered lag is still that integer sample.
        assert round(peak.delay_samples) == delay
        assert peak.delay_samples == pytest.approx(delay, abs=0.02)


def test_fractional_delay_within_a_tenth_of_a_sample():
    rng = np.random.default_rng(2)
    fs = 16000
    x = rng.standard_normal(4096)
    y = _delay(x, 2.35)
    peak = gcc_phat(x, y, fs, interp=16, f_lo=0.0, f_hi=fs / 2)
    assert peak.delay_samples == pytest.approx(2.35, abs=0.1)


def test_swapping_channels_flips_the_sign():
    rng = np.random.default_rng(3)
    fs = 16000
    x = rng.standard_normal(4096)
    y = np.roll(x, 5)
    forward = gcc_phat(x, y, fs, interp=8, f_lo=0.0, f_hi=fs / 2).delay_samples
    backward = gcc_phat(y, x, fs, interp=8, f_lo=0.0, f_hi=fs / 2).delay_samples
    assert forward == pytest.approx(5, abs=1e-3)
    assert backward == pytest.approx(-forward, abs=1e-3)


def test_pure_tone_is_ambiguous():
    fs = 16000
    n = 4096
    t = np.arange(n) / fs
    x = np.sin(2 * np.pi * 3000 * t)
    y = _delay(x, 2.5)
    # The physical window is only a few periods wide, so several peaks compete.
    peak = gcc_phat(x, y, fs, interp=8, max_lag_s=0.001, f_lo=1000, f_hi=7500)
    assert peak.peak_ratio < 1.35
