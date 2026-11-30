"""
v2 Decoupled High-Quality Entry Setups (eliminates the v1 filter-entry paradox):
  - Setup A (`setup_a_pullback`): Trend Pullback Continuation in active UPTREND / DOWNTREND
  - Setup B (`setup_b_breakout`): Fresh Expansion Breakout out of the ±0.5σ VWAP Balance Band

HARD INVARIANT: Zero entries are ever permitted when `regime == CHOP`.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .v2_config import V2RegimeConfig, V2StrategyConfig
from .v2_regime import REGIME_CHOP, REGIME_DOWNTREND, REGIME_UPTREND
from .v2_resampler import HTF_BEAR, HTF_BULL


def generate_v2_signals(
    df: pd.DataFrame,
    strat_cfg: V2StrategyConfig = V2StrategyConfig(),
    regime_cfg: V2RegimeConfig = V2RegimeConfig(),
    hold_across_reset: bool = False,
) -> pd.DataFrame:
    """
    Appends `signal_dir` (1 = LONG, -1 = SHORT, 0 = NONE) and `signal_setup`.
    Strictly evaluated at bar `t` close -> executed at bar `t+1` open.
    """
    if df.empty:
        return df.copy()

    out = df.copy()
    n = len(out)

    opens = out["open"].to_numpy(dtype=np.float64)
    highs = out["high"].to_numpy(dtype=np.float64)
    lows = out["low"].to_numpy(dtype=np.float64)
    closes = out["close"].to_numpy(dtype=np.float64)
    vols = out["volume"].to_numpy(dtype=np.float64)
    sma_vol = out["sma_vol_20"].to_numpy(dtype=np.float64)
    vwap = out["vwap"].to_numpy(dtype=np.float64)
    vwap_std = out["vwap_std"].to_numpy(dtype=np.float64)
    ema9 = out["ema9"].to_numpy(dtype=np.float64)
    atr14 = out["atr14"].to_numpy(dtype=np.float64)
    bsr = out["bars_since_reset"].to_numpy(dtype=np.int32)
    utc_min = out["utc_minute"].to_numpy(dtype=np.int32)
    regime = out["regime"].to_numpy()
    htf = out["htf_1h_trend"].to_numpy()
    cross_2h = out["vwap_cross_count_2h"].to_numpy(dtype=np.int32)

    sig = np.zeros(n, dtype=np.int8)

    candle_range = np.maximum(highs - lows, 1e-12)
    bull_body_ok = (closes > opens) & (((closes - opens) / candle_range) > float(strat_cfg.min_body_ratio))
    bear_body_ok = (closes < opens) & (((opens - closes) / candle_range) > float(strat_cfg.min_body_ratio))

    if strat_cfg.setup == "setup_a_pullback":
        tol = float(strat_cfg.pullback_atr_tol)
        breach_tol = float(strat_cfg.pullback_vwap_breach_atr)
        lb = max(1, int(strat_cfg.pullback_lookback_bars))

        for i in range(2, n):
            reg_i = regime[i]
            if reg_i == REGIME_CHOP or bsr[i] < 2:
                continue

            if reg_i == REGIME_UPTREND:
                if not (closes[i] > ema9[i] and bull_body_ok[i]):
                    continue
                # Check recent 1..lb bars within same session for pullback touch of 9 EMA or VWAP
                # without closing below VWAP - 0.25 * ATR(14)
                j_start = max(0, i - lb)
                touched = False
                breached = False
                had_prior_up = False
                for j in range(i, j_start - 1, -1):
                    if bsr[j] > bsr[i]:
                        break  # crossed session boundary
                    if j < i and regime[j] == REGIME_UPTREND:
                        had_prior_up = True
                    if closes[j] < vwap[j] - breach_tol * atr14[j]:
                        breached = True
                        break
                    zone_top = max(ema9[j], vwap[j]) + tol * atr14[j]
                    if lows[j] <= zone_top:
                        touched = True
                if touched and (not breached) and (had_prior_up or reg_i == REGIME_UPTREND):
                    sig[i] = 1

            elif reg_i == REGIME_DOWNTREND:
                if not (closes[i] < ema9[i] and bear_body_ok[i]):
                    continue
                j_start = max(0, i - lb)
                touched = False
                breached = False
                had_prior_dn = False
                for j in range(i, j_start - 1, -1):
                    if bsr[j] > bsr[i]:
                        break
                    if j < i and regime[j] == REGIME_DOWNTREND:
                        had_prior_dn = True
                    if closes[j] > vwap[j] + breach_tol * atr14[j]:
                        breached = True
                        break
                    zone_bot = min(ema9[j], vwap[j]) - tol * atr14[j]
                    if highs[j] >= zone_bot:
                        touched = True
                if touched and (not breached) and (had_prior_dn or reg_i == REGIME_DOWNTREND):
                    sig[i] = -1

    elif strat_cfg.setup == "setup_b_breakout":
        # Fresh Expansion Breakout out of ±0.5σ VWAP Balance Band with volume >= 1.5x SMA20
        # AND 9 EMA crossing VWAP in the breakout leg, strictly outside CHOP.
        band_mult = float(regime_cfg.balance_band_sigma)
        vol_mult = float(strat_cfg.breakout_vol_mult)
        cross_lb = max(1, int(strat_cfg.breakout_cross_lookback))

        prev_ema9 = np.roll(ema9, 1)
        prev_vwap = np.roll(vwap, 1)
        prev_ema9[0] = ema9[0]
        prev_vwap[0] = vwap[0]
        same_sess = bsr > 0

        raw_cross_up = same_sess & (prev_ema9 <= prev_vwap) & (ema9 > vwap)
        raw_cross_dn = same_sess & (prev_ema9 >= prev_vwap) & (ema9 < vwap)

        # Rolling "crossed within last `cross_lb` bars" (strictly causal)
        recent_cross_up = pd.Series(raw_cross_up.astype(np.int32)).rolling(cross_lb, min_periods=1).max().to_numpy() > 0
        recent_cross_dn = pd.Series(raw_cross_dn.astype(np.int32)).rolling(cross_lb, min_periods=1).max().to_numpy() > 0

        upper_band = vwap + band_mult * vwap_std
        lower_band = vwap - band_mult * vwap_std
        prev_close = np.roll(closes, 1)
        prev_upper = np.roll(upper_band, 1)
        prev_lower = np.roll(lower_band, 1)
        prev_close[0] = closes[0]
        prev_upper[0] = upper_band[0]
        prev_lower[0] = lower_band[0]

        vol_ok = (sma_vol > 0.0) & (vols >= vol_mult * sma_vol)
        fresh_break_up = same_sess & (closes > upper_band) & (prev_close <= prev_upper)
        fresh_break_dn = same_sess & (closes < lower_band) & (prev_close >= prev_lower)

        long_b = (
            (regime == REGIME_UPTREND)
            & (htf == HTF_BULL)
            & (cross_2h <= 1)
            & recent_cross_up
            & fresh_break_up
            & vol_ok
        )
        short_b = (
            (regime == REGIME_DOWNTREND)
            & (htf == HTF_BEAR)
            & (cross_2h <= 1)
            & recent_cross_dn
            & fresh_break_dn
            & vol_ok
        )
        sig = np.where(long_b, 1, np.where(short_b, -1, 0)).astype(np.int8)
    else:
        raise ValueError(f"Unknown v2 setup: {strat_cfg.setup}")

    # Shared anti-noise & HARD CHOP zero-trade enforcement
    overext_ok = np.where(
        atr14 > 0.0,
        np.abs(closes - vwap) <= float(strat_cfg.overextension_atr_mult) * atr14,
        True,
    )
    if hold_across_reset:
        time_ok = np.ones(n, dtype=bool)
    else:
        cutoff_min = (23 * 60 + 55) - int(strat_cfg.pre_reset_entry_cutoff_min)
        time_ok = utc_min < cutoff_min

    hard_not_chop = regime != REGIME_CHOP
    sig = np.where(hard_not_chop & overext_ok & time_ok, sig, 0).astype(np.int8)

    out["signal_dir"] = sig
    out["signal_setup"] = np.where(sig != 0, strat_cfg.setup, "")
    return out
