"""GCC-PHAT direction of arrival for a square microphone array.

Delay convention
----------------
``tau_ij`` is the arrival time at microphone j minus the arrival time at
microphone i, in seconds. A positive value means the sound reached i first.

Far field, horizontal only (the mics are coplanar, so elevation is not
reported)::

    tau_ij = -(r_j - r_i) · u / c

``u`` points from the array toward the source. ``ux`` is east, ``uy`` is
north. Azimuth is degrees clockwise from true north: ``atan2(ux, uy)``.

The lag search is limited to the physical delay for that pair, plus a
2-sample margin. A low peak-to-second-peak ratio (typical of a pure tone
above the spatial-alias frequency) or a large residual across the six pairs
refuses the fix. The thresholds are starting points, not measured accuracy.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

# Starting points from the synthetic tests, not from field recordings.
# Broadband noise at 20 dB kept every pair's peak ratio above 12.
# A 3 kHz tone put at least one pair under 1.4, because a second peak
# sits inside the physical lag window. 3.0 sits in that gap.
# The decision uses the worst pair, not the median: one ambiguous pair is enough.
MIN_PEAK_RATIO = 3.0
MAX_RESIDUAL_SAMPLES = 1.5
DEFAULT_BAND = (1000.0, 7500.0)
DEFAULT_INTERP = 16

# Pairs among mics 0, 1, 2, 3.
PAIRS = ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))


def speed_of_sound(temp_c: float) -> float:
    """331.3 m/s at 0 °C, scaling with sqrt(1 + T/273.15). About 343.2 m/s at 20 °C."""
    return 331.3 * math.sqrt(1.0 + temp_c / 273.15)


def square_positions(spacing_m: float) -> np.ndarray:
    """Mic positions in metres, east-north.

    0 NW, 1 NE, 2 SE, 3 SW. North is +y, east is +x.
    """
    half = spacing_m / 2.0
    return np.array(
        [[-half, half], [half, half], [half, -half], [-half, -half]],
        dtype=float,
    )


@dataclass
class GccPeak:
    delay_samples: float
    peak_ratio: float


@dataclass
class DoaFix:
    azimuth_deg: float | None
    ux: float | None
    uy: float | None
    slowness: float | None
    residual_samples: float
    peak_ratio: float
    snr_db: float | None
    refused: bool
    reason: str | None


def gcc_phat(
    x: np.ndarray,
    y: np.ndarray,
    fs: float,
    *,
    interp: int = DEFAULT_INTERP,
    max_lag_s: float | None = None,
    f_lo: float = 0.0,
    f_hi: float | None = None,
    eps: float = 1e-12,
) -> GccPeak:
    """Delay of ``y`` relative to ``x``, in samples.

    Positive means ``y`` arrives later (the sound reached ``x`` first).
    """
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    if f_hi is None:
        f_hi = fs / 2.0
    n = 1
    while n < len(x) + len(y):
        n *= 2
    spec_x = np.fft.rfft(x, n)
    spec_y = np.fft.rfft(y, n)
    cross = spec_x * np.conj(spec_y)
    cross = cross / (np.abs(cross) + eps)
    freqs = np.fft.rfftfreq(n, d=1.0 / fs)
    cross[(freqs < f_lo) | (freqs > f_hi)] = 0.0
    cc = _interpolated_cc(cross, n, interp)
    n_up = n * interp
    if max_lag_s is None:
        max_lag = n / 2.0 - 1.0
    else:
        max_lag = max_lag_s * fs

    def lag_of(index: int) -> float:
        if index <= n_up // 2:
            return index / interp
        return (index - n_up) / interp

    best_i = 0
    best_v = -1e300
    for i in range(n_up):
        lag = lag_of(i)
        if abs(lag) <= max_lag and cc[i] > best_v:
            best_v = float(cc[i])
            best_i = i

    y0 = cc[(best_i - 1) % n_up]
    y1 = cc[best_i]
    y2 = cc[(best_i + 1) % n_up]
    denom = y0 - 2.0 * y1 + y2
    delta = 0.0
    if abs(denom) > 1e-18:
        delta = 0.5 * (y0 - y2) / denom
        delta = float(np.clip(delta, -0.5, 0.5))
    # Peak of ifft(X * conj(Y)) sits at a negative lag when y is delayed.
    lag = -(lag_of(best_i) + delta / interp)

    exclude = int(1.5 * interp)
    second = -1e300
    for i in range(n_up):
        if abs(lag_of(i)) > max_lag:
            continue
        dist = min(abs(i - best_i), n_up - abs(i - best_i))
        if dist <= exclude:
            continue
        if cc[i] > second:
            second = float(cc[i])
    if second <= 1e-9:
        ratio = 1e6
    else:
        ratio = best_v / second
    return GccPeak(delay_samples=float(lag), peak_ratio=float(ratio))


def _interpolated_cc(cross: np.ndarray, n: int, interp: int) -> np.ndarray:
    """Inverse FFT of ``cross`` with the spectrum zero-padded in the middle."""
    n_up = n * interp
    spec = np.zeros(n_up, dtype=np.complex128)
    half = n // 2
    spec[0] = cross[0]
    if half > 1:
        spec[1:half] = cross[1:half]
        spec[n_up - half + 1 :] = np.conj(cross[1:half][::-1])
    if n % 2 == 0:
        nyquist = cross[half]
        spec[half] = nyquist / 2.0
        spec[n_up - half] = nyquist / 2.0
    return np.fft.ifft(spec).real


def estimate_azimuth(
    samples: np.ndarray,
    fs: float,
    positions: np.ndarray,
    *,
    temperature_c: float = 20.0,
    f_lo: float = DEFAULT_BAND[0],
    f_hi: float = DEFAULT_BAND[1],
    interp: int = DEFAULT_INTERP,
    heading_offset_deg: float = 0.0,
    snr_db: float | None = None,
    window_s: float = 0.1,
) -> DoaFix:
    """Azimuth from a 4-channel clip. ``samples`` is (frames, 4).

    Windows of ``window_s`` (default 100 ms) are solved separately and the
    accepted azimuths are combined by the median.
    """
    audio = np.asarray(samples, dtype=np.float64)
    if audio.ndim != 2 or audio.shape[1] != 4:
        raise ValueError("samples must have shape (frames, 4)")
    c = speed_of_sound(temperature_c)
    win = max(1, int(round(window_s * fs)))
    hop = max(1, win // 2)
    if audio.shape[0] < win:
        starts = [0]
        win = audio.shape[0]
    else:
        starts = list(range(0, audio.shape[0] - win + 1, hop))
        if not starts:
            starts = [0]

    fixes: list[DoaFix] = []
    for start in starts:
        chunk = audio[start : start + win]
        fixes.append(
            _one_window(
                chunk,
                fs,
                positions,
                c,
                f_lo=f_lo,
                f_hi=f_hi,
                interp=interp,
                heading_offset_deg=heading_offset_deg,
                snr_db=snr_db,
            )
        )
    accepted = [fix for fix in fixes if not fix.refused and fix.azimuth_deg is not None]
    if not accepted:
        # Report the window with the strongest peak ratio so the refusal reason is visible.
        worst = max(fixes, key=lambda fix: fix.peak_ratio)
        return DoaFix(
            azimuth_deg=None,
            ux=worst.ux,
            uy=worst.uy,
            slowness=worst.slowness,
            residual_samples=worst.residual_samples,
            peak_ratio=worst.peak_ratio,
            snr_db=snr_db,
            refused=True,
            reason=worst.reason or "no window passed the confidence checks",
        )
    angles = np.array([fix.azimuth_deg for fix in accepted], dtype=float)
    # Circular median via the mean of unit vectors, then snapped to the median angle.
    azimuth = _circular_median(angles)
    residuals = np.array([fix.residual_samples for fix in accepted])
    ratios = np.array([fix.peak_ratio for fix in accepted])
    # Direction from the median azimuth, slowness from the median of the fits.
    slownesses = [fix.slowness for fix in accepted if fix.slowness is not None]
    slowness = float(np.median(slownesses)) if slownesses else None
    az_rad = math.radians(azimuth)
    ux = math.sin(az_rad) * (slowness if slowness is not None else 1.0)
    uy = math.cos(az_rad) * (slowness if slowness is not None else 1.0)
    return DoaFix(
        azimuth_deg=float(azimuth),
        ux=float(ux),
        uy=float(uy),
        slowness=slowness,
        residual_samples=float(np.median(residuals)),
        peak_ratio=float(np.median(ratios)),
        snr_db=snr_db,
        refused=False,
        reason=None,
    )


def _circular_median(degrees: np.ndarray) -> float:
    """Median on a circle. Fine for a tight cluster of bearings."""
    vals = np.mod(np.asarray(degrees, dtype=float), 360.0)
    if len(vals) == 1:
        return float(vals[0])
    # Shift so the smallest arc contains the samples, then take the ordinary median.
    vals = np.sort(vals)
    gaps = np.diff(np.concatenate([vals, vals[:1] + 360.0]))
    # The element after the largest gap is the start of the cluster.
    start = vals[(int(np.argmax(gaps)) + 1) % len(vals)]
    shifted = np.mod(vals - start, 360.0)
    med = float(np.median(shifted))
    return (med + start) % 360.0


def _one_window(
    audio: np.ndarray,
    fs: float,
    positions: np.ndarray,
    c: float,
    *,
    f_lo: float,
    f_hi: float,
    interp: int,
    heading_offset_deg: float,
    snr_db: float | None,
) -> DoaFix:
    delays = []
    ratios = []
    rows = []
    targets = []
    for i, j in PAIRS:
        dist = float(np.linalg.norm(positions[j] - positions[i]))
        max_lag_s = dist / c + 2.0 / fs
        peak = gcc_phat(
            audio[:, i],
            audio[:, j],
            fs,
            interp=interp,
            max_lag_s=max_lag_s,
            f_lo=f_lo,
            f_hi=f_hi,
        )
        tau = peak.delay_samples / fs
        delays.append(tau)
        ratios.append(peak.peak_ratio)
        diff = positions[j] - positions[i]
        rows.append(diff)
        targets.append(-tau * c)
    design = np.vstack(rows)
    target = np.asarray(targets, dtype=float)
    sol, _, _, _ = np.linalg.lstsq(design, target, rcond=None)
    predicted = design @ sol
    residual_m = target - predicted
    residual_samples = float(np.sqrt(np.mean((residual_m / c * fs) ** 2)))
    ux, uy = float(sol[0]), float(sol[1])
    slowness = math.hypot(ux, uy)
    azimuth = (math.degrees(math.atan2(ux, uy)) + heading_offset_deg) % 360.0
    peak_ratio = float(np.min(ratios))
    reason = None
    if peak_ratio < MIN_PEAK_RATIO:
        reason = f"peak ratio {peak_ratio:.2f} below {MIN_PEAK_RATIO} (ambiguous, often a tone)"
    elif residual_samples > MAX_RESIDUAL_SAMPLES:
        reason = f"residual {residual_samples:.2f} samples above {MAX_RESIDUAL_SAMPLES}"
    return DoaFix(
        azimuth_deg=None if reason else azimuth,
        ux=ux,
        uy=uy,
        slowness=slowness,
        residual_samples=residual_samples,
        peak_ratio=peak_ratio,
        snr_db=snr_db,
        refused=reason is not None,
        reason=reason,
    )
