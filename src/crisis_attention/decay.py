"""Peak detection and exponential-decay half-life estimation.

Single responsibility: given one crisis's daily coverage series, find the
coverage peak, fit ``V(t') = V0 * exp(-lambda * t')`` to the post-peak slice, and
return both a fitted and an empirical half-life with a quality flag
(CLAUDE.md §6 ``decay.py``).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from scipy.optimize import curve_fit
from scipy.signal import find_peaks

from crisis_attention.halflife_config import (
    EMPIRICAL_HALF_CONSECUTIVE_DAYS,
    MIN_FIT_R2,
    SMOOTH_WINDOW_DAYS,
)

LN2 = math.log(2.0)


@dataclass(frozen=True)
class DecayResult:
    peak_date: pd.Timestamp | None
    peak_day_index: int | None
    peak_value: float
    decay_lambda: float
    half_life_fit: float
    r2: float
    half_life_emp: float
    n_local_peaks: int
    n_points: int
    fit_ok: bool

    def as_dict(self) -> dict:
        return asdict(self)


def _exp_model(t: np.ndarray, v0: float, lam: float) -> np.ndarray:
    return v0 * np.exp(-lam * t)


def _continuous_daily(frame: pd.DataFrame, value_col: str) -> pd.DataFrame:
    """Reindex to a gap-free daily series, filling missing days with 0."""
    series = frame[["date", value_col]].copy()
    series["date"] = pd.to_datetime(series["date"])
    series = series.dropna(subset=["date"]).sort_values("date")
    series = series.groupby("date", as_index=False)[value_col].sum()
    full_index = pd.date_range(series["date"].min(), series["date"].max(), freq="D")
    series = (
        series.set_index("date")
        .reindex(full_index)
        .fillna(0.0)
        .rename_axis("date")
        .reset_index()
    )
    return series


def _smooth(values: np.ndarray, window: int = SMOOTH_WINDOW_DAYS) -> np.ndarray:
    return (
        pd.Series(values)
        .rolling(window=window, center=True, min_periods=1)
        .mean()
        .to_numpy()
    )


def fit_exponential(t: np.ndarray, v: np.ndarray, peak_value: float) -> tuple[float, float, float]:
    """Fit V0*exp(-lambda*t); return (V0, lambda, R^2). R^2 is NaN on failure."""
    if len(t) < 3 or np.allclose(v, v[0]):
        return (float("nan"), float("nan"), float("nan"))
    try:
        popt, _ = curve_fit(
            _exp_model,
            t,
            v,
            p0=[max(peak_value, 1.0), 0.1],
            bounds=([0.0, 0.0], [np.inf, np.inf]),
            maxfev=10000,
        )
    except (RuntimeError, ValueError):
        return (float("nan"), float("nan"), float("nan"))
    v0, lam = float(popt[0]), float(popt[1])
    predicted = _exp_model(t, v0, lam)
    ss_res = float(np.sum((v - predicted) ** 2))
    ss_tot = float(np.sum((v - np.mean(v)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else float("nan")
    return (v0, lam, r2)


def empirical_half_life(
    t: np.ndarray,
    v: np.ndarray,
    peak_value: float,
    consecutive: int = EMPIRICAL_HALF_CONSECUTIVE_DAYS,
) -> float:
    """Smallest t' where volume first stays < 0.5*peak for >= ``consecutive`` days."""
    if peak_value <= 0:
        return float("nan")
    threshold = 0.5 * peak_value
    below = v < threshold
    for i in range(len(v) - consecutive + 1):
        if below[i : i + consecutive].all():
            return float(t[i])
    return float("nan")


def analyze_decay(frame: pd.DataFrame, value_col: str = "count") -> DecayResult:
    """Run peak detection + exponential fit + empirical half-life on one series."""
    if frame.empty or value_col not in frame.columns:
        return DecayResult(None, None, 0.0, float("nan"), float("nan"),
                           float("nan"), float("nan"), 0, 0, False)

    daily = _continuous_daily(frame, value_col)
    values = daily[value_col].to_numpy(dtype=float)
    dates = daily["date"].to_numpy()
    n_points = len(values)

    if n_points == 0 or values.max() <= 0:
        return DecayResult(None, None, 0.0, float("nan"), float("nan"),
                           float("nan"), float("nan"), 0, n_points, False)

    smoothed = _smooth(values)
    peak_idx = int(np.argmax(smoothed))
    peak_value = float(values[peak_idx])
    peak_date = pd.Timestamp(dates[peak_idx])

    # Multi-peak flag: local maxima in the smoothed series above 50% of the peak.
    global_peak = float(smoothed.max())
    peaks, _ = find_peaks(smoothed, height=0.5 * global_peak)
    n_local_peaks = int(len(peaks)) if len(peaks) else 1

    # Post-peak slice, re-indexed so the peak is t' = 0.
    t = np.arange(peak_idx, n_points, dtype=float) - peak_idx
    v = values[peak_idx:]

    v0, lam, r2 = fit_exponential(t, v, peak_value)
    half_life_fit = LN2 / lam if (np.isfinite(lam) and lam > 0) else float("nan")
    half_life_emp = empirical_half_life(t, v, peak_value)

    fit_ok = bool(np.isfinite(r2) and r2 >= MIN_FIT_R2 and np.isfinite(half_life_fit))

    return DecayResult(
        peak_date=peak_date,
        peak_day_index=peak_idx,
        peak_value=peak_value,
        decay_lambda=lam,
        half_life_fit=half_life_fit,
        r2=r2,
        half_life_emp=half_life_emp,
        n_local_peaks=n_local_peaks,
        n_points=n_points,
        fit_ok=fit_ok,
    )
