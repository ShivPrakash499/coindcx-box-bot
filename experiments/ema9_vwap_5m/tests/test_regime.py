"""Unit tests for the Pure VWAP-Only Regime Classifier and zero lookahead."""
from __future__ import annotations

import numpy as np
import pandas as pd

from experiments.ema9_vwap_5m.config import RegimeConfig
from experiments.ema9_vwap_5m.indicators import compute_indicators
from experiments.ema9_vwap_5m.regime import (
    REGIME_CHOP,
    REGIME_DOWNTREND,
    REGIME_UPTREND,
    classify_vwap_regime,
)


def _build_series(closes: list[float], start_utc: str = "2025-03-01 00:00:00", vol: float = 100.0) -> pd.DataFrame:
    ts0 = int(pd.Timestamp(start_utc, tz="UTC").value // 10**6)
    recs = []
    for i, c in enumerate(closes):
        recs.append(
            {
                "timestamp": ts0 + i * 300_000,
                "open": c,
                "high": c * 1.0005,
                "low": c * 0.9995,
                "close": c,
                "volume": vol,
            }
        )
    return pd.DataFrame(recs)


def test_flat_vwap_classified_as_chop():
    closes = [100.0 + (0.002 if i % 2 == 0 else -0.002) for i in range(40)]
    df = classify_vwap_regime(compute_indicators(_build_series(closes)), RegimeConfig())
    assert (df["regime"] == REGIME_CHOP).all(), "Flat/horizontal VWAP must always be labeled CHOP"


def test_rapid_crossovers_whipsaw_classified_as_chop():
    # Rising bias overall, but oscillating sharply across VWAP every 2 bars -> whipsaw_count >= 2
    closes = []
    for i in range(40):
        base = 100.0 + i * 0.05
        osc = 2.0 if (i % 4 in (0, 1)) else -2.0
        closes.append(base + osc)
    df = classify_vwap_regime(compute_indicators(_build_series(closes)), RegimeConfig(whipsaw_max=2))
    assert (df.loc[15:, "whipsaw_count"] >= 2).any()
    chop_mask = df["whipsaw_count"] >= 2
    assert (df.loc[chop_mask, "regime"] == REGIME_CHOP).all(), "Bars with whipsaw_count >= 2 must be CHOP"


def test_clean_rising_vwap_classified_as_uptrend():
    # Steady upward climb -> rising VWAP (> 15 bps/hr), price > VWAP 100% of bars, 0 whipsaws
    closes = [100.0 * (1.0015 ** i) for i in range(40)]
    df = classify_vwap_regime(compute_indicators(_build_series(closes)), RegimeConfig())
    # First 3 bars post-reset must still be CHOP
    assert (df.loc[:2, "regime"] == REGIME_CHOP).all()
    # Steady rising section must be UPTREND
    assert (df.loc[15:, "regime"] == REGIME_UPTREND).all(), df.loc[15:, ["vwap_slope_bps", "pct_above_vwap", "whipsaw_count", "regime"]]


def test_clean_falling_vwap_classified_as_downtrend():
    closes = [100.0 * (0.9985 ** i) for i in range(40)]
    df = classify_vwap_regime(compute_indicators(_build_series(closes)), RegimeConfig())
    assert (df.loc[:2, "regime"] == REGIME_CHOP).all()
    assert (df.loc[15:, "regime"] == REGIME_DOWNTREND).all(), df.loc[15:, ["vwap_slope_bps", "pct_below_vwap", "whipsaw_count", "regime"]]


def test_zero_lookahead_regime_classification():
    rng = np.random.default_rng(7)
    closes = list(100.0 + np.cumsum(rng.normal(0.05, 0.35, size=80)))
    df_a = _build_series(closes)
    cut = 40
    df_b = df_a.copy()
    df_b.loc[cut + 1 :, ["open", "high", "low", "close"]] = 50.0  # Massive future crash

    reg_a = classify_vwap_regime(compute_indicators(df_a))
    reg_b = classify_vwap_regime(compute_indicators(df_b))

    assert list(reg_a.loc[:cut, "regime"]) == list(reg_b.loc[:cut, "regime"]), "Future mutation changed historical regime!"
    np.testing.assert_allclose(
        reg_a.loc[:cut, "vwap_slope_bps"].to_numpy(),
        reg_b.loc[:cut, "vwap_slope_bps"].to_numpy(),
        atol=1e-12,
    )
