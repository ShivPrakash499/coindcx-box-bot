"""Unit tests for Session-Anchored 00:00 UTC VWAP, 9 EMA, 14 ATR & zero lookahead."""
from __future__ import annotations

import numpy as np
import pandas as pd

from experiments.ema9_vwap_5m.indicators import compute_indicators


def _make_bars(start_utc: str, rows: list[tuple[float, float, float, float, float]]) -> pd.DataFrame:
    ts0 = int(pd.Timestamp(start_utc, tz="UTC").value // 10**6)
    recs = []
    for i, (o, h, l, c, v) in enumerate(rows):
        recs.append(
            {
                "timestamp": ts0 + i * 300_000,
                "open": float(o),
                "high": float(h),
                "low": float(l),
                "close": float(c),
                "volume": float(v),
            }
        )
    return pd.DataFrame(recs)


def test_daily_0000_utc_vwap_reset_exact_math():
    # Two bars at end of Day 1 (23:50, 23:55 UTC) + two bars at start of Day 2 (00:00, 00:05 UTC)
    df = _make_bars(
        "2025-01-10 23:50:00",
        [
            (100, 103, 99, 101, 10),   # Day 1 bar 0: TP = 101.0, vol = 10 -> VWAP = 101.0
            (101, 107, 101, 104, 30),  # Day 1 bar 1: TP = 104.0, vol = 30 -> VWAP = (1010 + 3120)/40 = 103.25
            (200, 206, 197, 200, 20),  # Day 2 bar 0 (00:00 UTC RESET!): TP = 201.0 -> VWAP MUST reset to 201.0!
            (200, 212, 200, 209, 60),  # Day 2 bar 1 (00:05 UTC): TP = 207.0 -> VWAP = (201*20 + 207*60)/80 = 205.5
        ],
    )
    out = compute_indicators(df)

    assert abs(out.loc[0, "vwap"] - 101.0) < 1e-9
    assert abs(out.loc[1, "vwap"] - 103.25) < 1e-9
    assert out.loc[2, "bars_since_reset"] == 0
    assert abs(out.loc[2, "vwap"] - 201.0) < 1e-9, "VWAP did not reset cleanly at 00:00 UTC!"
    assert out.loc[3, "bars_since_reset"] == 1
    assert abs(out.loc[3, "vwap"] - 205.5) < 1e-9


def test_zero_lookahead_indicators():
    rng = np.random.default_rng(42)
    n = 120
    prices = 100.0 + np.cumsum(rng.normal(0.0, 0.5, size=n))
    rows = [(p, p + 0.4, p - 0.4, p + rng.normal(0, 0.1), float(rng.uniform(10, 500))) for p in prices]
    df_orig = _make_bars("2025-02-01 00:00:00", rows)

    cut = 60
    df_mut = df_orig.copy()
    # Violently mutate all future bars after `cut`
    df_mut.loc[cut + 1 :, ["open", "high", "low", "close"]] *= 3.7
    df_mut.loc[cut + 1 :, "volume"] *= 99.0

    ind_orig = compute_indicators(df_orig)
    ind_mut = compute_indicators(df_mut)

    for col in ("vwap", "ema9", "atr14", "bars_since_reset"):
        np.testing.assert_allclose(
            ind_orig.loc[:cut, col].to_numpy(),
            ind_mut.loc[:cut, col].to_numpy(),
            rtol=0.0,
            atol=1e-12,
            err_msg=f"Lookahead bias detected in indicator column '{col}'!",
        )
