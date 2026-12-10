"""A simple energy detector. ANIMAL-SPOT can replace it later.

Band-limit to 1–7.5 kHz, measure RMS in 50 ms frames, and compare with a
rolling 2 second median. A run has to stay above the floor for 100 ms.
Gaps shorter than 200 ms are joined. These numbers are starting points.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Event:
    start_frame: int
    end_frame: int
    snr_db: float


def detect_events(
    samples: np.ndarray,
    fs: float,
    *,
    f_lo: float = 1000.0,
    f_hi: float = 7500.0,
    frame_s: float = 0.05,
    ratio: float = 4.0,
    min_event_s: float = 0.1,
    merge_gap_s: float = 0.2,
) -> list[Event]:
    audio = np.asarray(samples, dtype=np.float64)
    if audio.ndim == 2:
        channel_rms = np.sqrt(np.mean(audio * audio, axis=0))
        mono = audio[:, int(np.argmax(channel_rms))]
    else:
        mono = audio
    band = _band_limit(mono, fs, f_lo, f_hi)
    frame = max(1, int(round(frame_s * fs)))
    n_frames = len(band) // frame
    if n_frames == 0:
        return []
    shaped = band[: n_frames * frame].reshape(n_frames, frame)
    energy = np.sqrt(np.mean(shaped * shaped, axis=1))
    window = max(3, int(round(2.0 / frame_s)))
    floor = np.empty(n_frames, dtype=float)
    for index in range(n_frames):
        start = max(0, index - window // 2)
        stop = min(n_frames, index + window // 2 + 1)
        floor[index] = max(float(np.median(energy[start:stop])), 1e-6)
    hot = energy > (ratio * floor)
    min_frames = max(1, int(round(min_event_s / frame_s)))
    gap_frames = max(0, int(round(merge_gap_s / frame_s)))
    runs = _true_runs(hot)
    if not runs:
        return []
    merged = [list(runs[0])]
    for start, stop in runs[1:]:
        if start - merged[-1][1] <= gap_frames:
            merged[-1][1] = stop
        else:
            merged.append([start, stop])
    events = []
    for start, stop in merged:
        if stop - start < min_frames:
            continue
        signal = float(np.mean(energy[start:stop]))
        noise = float(np.median(floor[start:stop]))
        snr = 20.0 * np.log10(max(signal, 1e-9) / max(noise, 1e-9))
        events.append(Event(start * frame, min(len(mono), stop * frame), float(snr)))
    return events


def _band_limit(samples: np.ndarray, fs: float, f_lo: float, f_hi: float) -> np.ndarray:
    spec = np.fft.rfft(samples)
    freqs = np.fft.rfftfreq(len(samples), d=1.0 / fs)
    spec[(freqs < f_lo) | (freqs > f_hi)] = 0
    return np.fft.irfft(spec, len(samples))


def _true_runs(mask: np.ndarray) -> list[tuple[int, int]]:
    runs = []
    start = None
    for index, value in enumerate(mask):
        if value and start is None:
            start = index
        elif not value and start is not None:
            runs.append((start, index))
            start = None
    if start is not None:
        runs.append((start, len(mask)))
    return runs
