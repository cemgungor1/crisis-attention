from __future__ import annotations

import math

import numpy as np
import pandas as pd

from crisis_attention.decay import analyze_decay, empirical_half_life, fit_exponential


def _exp_series(half_life_days: float, peak: float = 1000.0, n: int = 60) -> pd.DataFrame:
    lam = math.log(2) / half_life_days
    t = np.arange(n)
    counts = peak * np.exp(-lam * t)
    dates = pd.date_range("2023-01-01", periods=n, freq="D")
    return pd.DataFrame({"date": dates, "count": counts, "ratio": counts / peak})


def test_fit_exponential_recovers_known_half_life() -> None:
    frame = _exp_series(7.0)
    t = np.arange(len(frame))
    v = frame["count"].to_numpy()
    _, lam, r2 = fit_exponential(t, v, peak_value=1000.0)
    assert math.isclose(math.log(2) / lam, 7.0, rel_tol=1e-3)
    assert r2 > 0.99


def test_analyze_decay_clean_exponential_is_fit_ok() -> None:
    result = analyze_decay(_exp_series(10.0))
    assert result.fit_ok is True
    assert abs(result.half_life_fit - 10.0) < 0.5
    assert result.r2 > 0.95
    assert result.peak_day_index == 0


def test_analyze_decay_finds_peak_after_a_ramp() -> None:
    # ramp up for 5 days, sharp peak, then exponential decay
    ramp = np.array([10, 40, 120, 300, 600], dtype=float)
    decay = _exp_series(3.0, peak=900.0, n=40)["count"].to_numpy()
    counts = np.concatenate([ramp, decay])
    dates = pd.date_range("2023-02-01", periods=len(counts), freq="D")
    frame = pd.DataFrame({"date": dates, "count": counts})
    result = analyze_decay(frame)
    assert result.peak_day_index == 5  # the 900-peak day, not the ramp
    assert result.fit_ok is True


def test_empirical_half_life_requires_consecutive_days_below() -> None:
    # one single-day dip below 0.5*peak should NOT count; need 2 consecutive
    t = np.arange(8, dtype=float)
    v = np.array([100, 90, 40, 95, 30, 25, 20, 15], dtype=float)  # dip at idx2, sustained at idx4
    hl = empirical_half_life(t, v, peak_value=100.0, consecutive=2)
    assert hl == 4.0


def test_analyze_decay_flat_series_is_not_fit_ok() -> None:
    frame = pd.DataFrame({
        "date": pd.date_range("2023-01-01", periods=20, freq="D"),
        "count": np.zeros(20),
    })
    result = analyze_decay(frame)
    assert result.fit_ok is False
    assert math.isnan(result.half_life_fit)
