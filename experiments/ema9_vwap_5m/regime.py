"""
Pure VWAP-Only Market Regime Classifier (zero external trend indicators).
Labels every 5m bar strictly at bar close into one of:
  - UPTREND
  - DOWNTREND
  - CHOP
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import RegimeConfig

REGIME_UPTREND = "UPTREND"
REGIME_DOWNTREND = "DOWNTREND"
REGIME_CHOP = "CHOP"


def classify_vwap_regime(df: pd.DataFrame, cfg: RegimeConfig = RegimeConfig()) -> pd.DataFrame:
    """
    Requires `compute_indicators` columns (`close`, `vwap`, `ema9`, `bars_since_reset`, `utc_session`).
    Computes strictly causal, session-aware VWAP metrics over rolling window `cfg.window`:
      - vwap_slope_bps: bps change in VWAP over min(window, bars_since_reset) within the same UTC day
      - pct_above_vwap: fraction of last W closes (within session) strictly > VWAP
      - pct_below_vwap: fraction of last W closes (within session) strictly < VWAP
      - whipsaw_count: count of 9 EMA / VWAP crossovers over last W bars (within session)
      - regime: UPTREND | DOWNTREND | CHOP (mutually exclusive)
    """
    if df.empty:
        return df.copy()

    out = df.copy()
    w = int(cfg.window)
    n = len(out)

    vwap = out["vwap"].to_numpy(dtype=np.float64)
    close = out["close"].to_numpy(dtype=np.float64)
    ema9 = out["ema9"].to_numpy(dtype=np.float64)
    bsr = out["bars_since_reset"].to_numpy(dtype=np.int32)

    # 1. Within-session VWAP slope in bps (avoids false trend spikes across the 00:00 UTC VWAP reset)
    lookback = np.minimum(bsr, w)
    idx = np.arange(n, dtype=np.int64)
    ref_idx = idx - lookback
    vwap_ref = vwap[ref_idx]
    with np.errstate(divide="ignore", invalid="ignore"):
        vwap_slope_bps = np.where(
            (lookback > 0) & (vwap_ref > 0.0),
            ((vwap - vwap_ref) / vwap_ref) * 10000.0,
            0.0,
        )

    # 2. Within-session rolling VWAP alignment (using O(N) prefix sums per session)
    above = (close > vwap).astype(np.int32)
    below = (close < vwap).astype(np.int32)

    # 3. Within-session 9 EMA / VWAP crossover whipsaw count
    # Sign of (ema9 - vwap): +1 above, -1 below, 0 exact touch
    diff = ema9 - vwap
    sign = np.where(diff > 0.0, 1, np.where(diff < 0.0, -1, 0)).astype(np.int8)
    cross = np.zeros(n, dtype=np.int32)
    if n > 1:
        # Cross occurs only within the same UTC session (bsr > 0) when sign flips across VWAP
        prev_sign = sign[:-1]
        cur_sign = sign[1:]
        same_session = bsr[1:] > 0
        cross[1:] = (same_session & (cur_sign != 0) & (prev_sign != 0) & (cur_sign != prev_sign)).astype(np.int32)

    # Compute exact rolling sums capped to current UTC session via prefix sums
    cs_above = np.concatenate(([0], np.cumsum(above, dtype=np.int64)))
    cs_below = np.concatenate(([0], np.cumsum(below, dtype=np.int64)))
    cs_cross = np.concatenate(([0], np.cumsum(cross, dtype=np.int64)))

    win_len = np.minimum(bsr + 1, w).astype(np.int64)
    start_idx = idx + 1 - win_len  # inclusive start in 0-based -> index into prefix array
    end_idx = idx + 1

    above_sum = cs_above[end_idx] - cs_above[start_idx]
    below_sum = cs_below[end_idx] - cs_below[start_idx]
    whipsaw_count = (cs_cross[end_idx] - cs_cross[start_idx]).astype(np.int32)

    pct_above = above_sum / win_len.astype(np.float64)
    pct_below = below_sum / win_len.astype(np.float64)

    # 4. Mutually exclusive VWAP-only regime labels
    is_post_reset = bsr < int(cfg.post_reset_skip_bars)
    is_flat_or_whipsaw = (np.abs(vwap_slope_bps) <= float(cfg.slope_threshold_bps)) | (
        whipsaw_count >= int(cfg.whipsaw_max)
    )
    base_chop = is_post_reset | is_flat_or_whipsaw

    is_uptrend = (~base_chop) & (vwap_slope_bps > float(cfg.slope_threshold_bps)) & (pct_above >= float(cfg.alignment_min))
    is_downtrend = (~base_chop) & (vwap_slope_bps < -float(cfg.slope_threshold_bps)) & (pct_below >= float(cfg.alignment_min))

    regime = np.where(
        is_uptrend,
        REGIME_UPTREND,
        np.where(is_downtrend, REGIME_DOWNTREND, REGIME_CHOP),
    )

    out["vwap_slope_bps"] = vwap_slope_bps
    out["pct_above_vwap"] = pct_above
    out["pct_below_vwap"] = pct_below
    out["whipsaw_count"] = whipsaw_count
    out["regime"] = regime
    return out
