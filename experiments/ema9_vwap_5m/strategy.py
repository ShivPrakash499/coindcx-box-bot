"""
Pure 9 EMA + Session VWAP Crossover Signal Generator (zero external indicators).
Signals are evaluated strictly at bar `t` close and intended for execution at bar `t+1` open.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import StrategyConfig
from .regime import REGIME_DOWNTREND, REGIME_UPTREND


def generate_signals(df: pd.DataFrame, cfg: StrategyConfig = StrategyConfig()) -> pd.DataFrame:
    """
    Appends `signal_dir` (1 = LONG, -1 = SHORT, 0 = NONE) and `signal_type`
    using ONLY 9 EMA, Session VWAP, ATR(14) overextension filter, and VWAP-only regime.
    """
    if df.empty:
        return df.copy()

    out = df.copy()
    n = len(out)

    close = out["close"].to_numpy(dtype=np.float64)
    high = out["high"].to_numpy(dtype=np.float64)
    low = out["low"].to_numpy(dtype=np.float64)
    ema9 = out["ema9"].to_numpy(dtype=np.float64)
    vwap = out["vwap"].to_numpy(dtype=np.float64)
    atr14 = out["atr14"].to_numpy(dtype=np.float64)
    bsr = out["bars_since_reset"].to_numpy(dtype=np.int32)
    utc_min = out["utc_minute"].to_numpy(dtype=np.int32)
    regime = out["regime"].to_numpy()

    # Raw 9 EMA / VWAP crossovers within the same UTC session (bar t vs bar t-1)
    prev_ema9 = np.empty(n, dtype=np.float64)
    prev_vwap = np.empty(n, dtype=np.float64)
    prev_ema9[0] = ema9[0]
    prev_vwap[0] = vwap[0]
    prev_ema9[1:] = ema9[:-1]
    prev_vwap[1:] = vwap[:-1]

    same_session = bsr > 0
    cross_up = same_session & (prev_ema9 <= prev_vwap) & (ema9 > vwap)
    cross_dn = same_session & (prev_ema9 >= prev_vwap) & (ema9 < vwap)

    raw_long = cross_up & (close > ema9) & (close > vwap)
    raw_short = cross_dn & (close < ema9) & (close < vwap)

    if cfg.entry_mode == "pullback_retest":
        # Wait up to `pullback_max_bars` after a cross for a pullback touch of EMA9/VWAP
        # followed by a confirming close back above/below both.
        sig = np.zeros(n, dtype=np.int8)
        pending_dir = 0
        pending_age = 0
        max_wait = int(cfg.pullback_max_bars)

        for i in range(1, n):
            if bsr[i] == 0:
                pending_dir = 0
                pending_age = 0
                continue
            if cross_up[i]:
                pending_dir = 1
                pending_age = 0
                continue
            if cross_dn[i]:
                pending_dir = -1
                pending_age = 0
                continue
            if pending_dir != 0:
                pending_age += 1
                if pending_age > max_wait:
                    pending_dir = 0
                    continue
                if pending_dir == 1:
                    if ema9[i] <= vwap[i]:
                        pending_dir = 0
                        continue
                    touched = low[i] <= max(ema9[i], vwap[i])
                    if touched and close[i] > ema9[i] and close[i] > vwap[i]:
                        sig[i] = 1
                        pending_dir = 0
                else:
                    if ema9[i] >= vwap[i]:
                        pending_dir = 0
                        continue
                    touched = high[i] >= min(ema9[i], vwap[i])
                    if touched and close[i] < ema9[i] and close[i] < vwap[i]:
                        sig[i] = -1
                        pending_dir = 0
    else:
        sig = np.where(raw_long, 1, np.where(raw_short, -1, 0)).astype(np.int8)

    # Apply configurable no-trade filters (Mode 2 = True; Mode 1 Unfiltered Baseline = False)
    if cfg.enable_filters:
        cutoff_min = (23 * 60 + 55) - int(cfg.pre_reset_entry_cutoff_min)
        time_ok = (bsr >= int(cfg.skip_reset_bars)) & (utc_min < cutoff_min)
        overext_ok = np.where(
            atr14 > 0.0,
            np.abs(close - vwap) <= float(cfg.overextension_atr_mult) * atr14,
            True,
        )
        long_ok = time_ok & overext_ok & (regime == REGIME_UPTREND)
        short_ok = time_ok & overext_ok & (regime == REGIME_DOWNTREND)
        sig = np.where(
            (sig == 1) & long_ok,
            1,
            np.where((sig == -1) & short_ok, -1, 0),
        ).astype(np.int8)
    else:
        # Even in Mode 1 baseline, never open on the exact 23:55 UTC hard-flatten bar
        sig = np.where(utc_min < (23 * 60 + 55), sig, 0).astype(np.int8)

    out["signal_dir"] = sig
    out["signal_type"] = np.where(sig == 1, "LONG", np.where(sig == -1, "SHORT", ""))
    return out
