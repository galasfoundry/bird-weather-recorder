"""Four-mic azimuth on a synthetic square array."""

import math

import numpy as np
import pytest

from bwr_server.doa import estimate_azimuth, speed_of_sound, square_positions


def _frac_delay(x: np.ndarray, samples: float) -> np.ndarray:
    n = len(x)
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(n)
    spec = spec * np.exp(-2j * np.pi * freqs * samples)
    return np.fft.irfft(spec, n)


def _plane_wave(azimuth_deg: float, fs: int, n: int, spacing: float, snr_db: float, rng) -> np.ndarray:
    c = 343.2
    positions = square_positions(spacing)
    az = math.radians(azimuth_deg)
    direction = np.array([math.sin(az), math.cos(az)])
    pad = 64
    source = rng.standard_normal(n + 2 * pad)
    channels = []
    for mic in range(4):
        delay_s = -float(positions[mic] @ direction) / c
        delayed = _frac_delay(source, delay_s * fs)
        channels.append(delayed[pad : pad + n])
    audio = np.stack(channels, axis=1)
    signal_rms = np.sqrt(np.mean(audio**2))
    noise_rms = signal_rms / (10 ** (snr_db / 20.0))
    audio = audio + rng.standard_normal(audio.shape) * noise_rms
    return audio


def test_speed_of_sound_at_20c():
    assert speed_of_sound(20.0) == pytest.approx(343.2, abs=0.05)
    assert speed_of_sound(0.0) == pytest.approx(331.3, abs=1e-9)


def test_square_bearings_within_five_degrees():
    rng = np.random.default_rng(4)
    fs = 16000
    spacing = 0.18
    positions = square_positions(spacing)
    for azimuth in (30, 120, 200, 300):
        audio = _plane_wave(azimuth, fs, int(0.2 * fs), spacing, snr_db=20, rng=rng)
        fix = estimate_azimuth(audio, fs, positions, temperature_c=20.0, window_s=0.1)
        assert fix.refused is False, fix.reason
        err = (fix.azimuth_deg - azimuth + 180) % 360 - 180
        assert abs(err) <= 5.0, f"azimuth {azimuth} -> {fix.azimuth_deg} ({fix.reason})"


def test_tone_is_refused():
    fs = 16000
    n = int(0.2 * fs)
    # A 3 kHz tone from 30 degrees east of north. Several correlation peaks
    # fit in the physical lag window, and the worst pair's ratio collapses.
    tone_n = 8192
    tone = np.sin(2 * np.pi * 3000 * np.arange(tone_n) / fs)
    positions = square_positions(0.18)
    c = 343.2
    direction = np.array([math.sin(math.radians(30)), math.cos(math.radians(30))])
    channels = []
    for mic in range(4):
        delay = -float(positions[mic] @ direction) / c * fs
        spec = np.fft.rfft(tone)
        freqs = np.fft.rfftfreq(tone_n)
        delayed = np.fft.irfft(spec * np.exp(-2j * np.pi * freqs * delay), tone_n)
        channels.append(delayed[2000 : 2000 + n])
    audio = np.stack(channels, axis=1)
    fix = estimate_azimuth(audio, fs, positions, temperature_c=20.0, window_s=0.1)
    assert fix.refused is True
    assert fix.azimuth_deg is None
    assert fix.peak_ratio < 3.0


def test_heading_offset_rotates_the_answer():
    rng = np.random.default_rng(5)
    positions = square_positions(0.18)
    audio = _plane_wave(30, 16000, 3200, 0.18, 30, rng)
    plain = estimate_azimuth(audio, 16000, positions, temperature_c=20.0)
    turned = estimate_azimuth(audio, 16000, positions, temperature_c=20.0, heading_offset_deg=90)
    assert plain.azimuth_deg is not None and turned.azimuth_deg is not None
    delta = (turned.azimuth_deg - plain.azimuth_deg) % 360
    assert delta == pytest.approx(90, abs=2)
