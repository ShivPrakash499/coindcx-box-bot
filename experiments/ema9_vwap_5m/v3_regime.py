"""
v3 Hard-CHOP VWAP-Centric Regime Classifier calibrated for 15m (1H HTF) & 1H (4H HTF)
supporting both `daily_vwap` (00:00 UTC) and `weekly_vwap` (Monday 00:00 UTC) anchors.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .v2_regime import REGIME_CHOP, REGIME_DOWNTREND, REGIME_UPTREND
from .v2_resampler import HTF_BEAR, HTF_BULL, HTF_NEUTRAL
from .v3_config import V3RegimeConfig, V3StrategyConfig
from .v3_resampler import compute_anchored_vwap_and_std, compute_rolling_vwap


def _kaufman_er(close: np.ndarray, period: int) -> np.ndarray:
    n = len(close)
    p = max(1, int(period))
    abs_dc = np.abs(np.diff(close, prepend=close[0]))
    cs_dc = np.concatenate(([0.0], np.cumsum(abs_dc, dtype=np.float64)))
    er = np.zeros(n, dtype=np.float64)
    if n > p:
        net_chg = np.abs(close[p:] - close[:-p])
        path_len = cs_dc[p + 1 :] - cs_dc[1 : n - p + 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            er[p:] = np.where(path_len > 0.0, net_chg / path_len, 0.0)
    return er


def compute_v3_indicators_and_regime(
    df_exec: pd.DataFrame,
    regime_cfg: V3RegimeConfig = V3RegimeConfig(),
    strat_cfg: V3StrategyConfig = V3StrategyConfig(),
) -> pd.DataFrame:
    if df_exec.empty:
        return df_exec.copy()

    out = df_exec.copy().reset_index(drop=True)
    n = len(out)
    exec_min = int(out["exec_minutes"].iloc[0])

    utc_dt = pd.to_datetime(out["timestamp"], unit="ms", utc=True)
    out["utc_dt"] = utc_dt
    out["utc_day"] = utc_dt.dt.floor("D")
    out["utc_minute"] = (utc_dt.dt.hour * 60 + utc_dt.dt.minute).astype("int32")
    out["utc_weekday"] = utc_dt.dt.day_of_week.astype("int32")  # 0=Mon .. 6=Sun

    vwap, vwap_std, sess, bsr = compute_anchored_vwap_and_std(out, anchor=regime_cfg.anchor)
    out["anchor_session"] = sess
    out["bars_since_reset"] = bsr
    out["vwap"] = vwap
    out["vwap_std"] = vwap_std
    out["vwap_upper_05"] = vwap + regime_cfg.balance_band_sigma * vwap_std
    out["vwap_lower_05"] = vwap - regime_cfg.balance_band_sigma * vwap_std

    high = out["high"].to_numpy(dtype=np.float64)
    low = out["low"].to_numpy(dtype=np.float64)
    close = out["close"].to_numpy(dtype=np.float64)
    vol = np.maximum(out["volume"].to_numpy(dtype=np.float64), 0.0)

    ema9 = out["close"].ewm(span=strat_cfg.ema_period, adjust=False).mean().to_numpy(dtype=np.float64)
    prev_close = np.empty_like(close)
    prev_close[0] = close[0]
    prev_close[1:] = close[:-1]
    tr = np.maximum(high - low, np.maximum(np.abs(high - prev_close), np.abs(low - prev_close)))
    atr14 = pd.Series(tr, index=out.index).ewm(alpha=1.0 / strat_cfg.atr_period, adjust=False).mean().to_numpy(dtype=np.float64)
    sma_vol_20 = pd.Series(vol, index=out.index).rolling(strat_cfg.vol_sma_period, min_periods=1).mean().to_numpy(dtype=np.float64)

    out["ema9"] = ema9
    out["atr14"] = atr14
    out["sma_vol_20"] = sma_vol_20

    # Lookback & slope threshold calibrated cleanly per execution TF
    w_lb = regime_cfg.lookback_bars_15m if exec_min == 15 else regime_cfg.lookback_bars_1h
    slope_min = regime_cfg.slope_min_15m if exec_min == 15 else regime_cfg.slope_min_1h

    idx = np.arange(n, dtype=np.int64)
    lb_eff = np.minimum(bsr, w_lb)
    ref_vwap = vwap[idx - lb_eff]
    with np.errstate(divide="ignore", invalid="ignore"):
        vwap_slope_pct = np.where((lb_eff > 0) & (ref_vwap > 0.0), (vwap - ref_vwap) / ref_vwap, 0.0)
    out["vwap_slope_pct"] = vwap_slope_pct

    # v3.1 Fix 1: Causal 24-hour rolling VWAP (96 bars on 15m, 24 bars on 1H) for time-invariant Weekly slope magnitude
    rvwap_win = 96 if exec_min == 15 else 24
    rvwap_24h = compute_rolling_vwap(out, window_bars=rvwap_win)
    out["rvwap_24h"] = rvwap_24h
    lb_roll = np.minimum(idx, w_lb)
    ref_rvwap = rvwap_24h[idx - lb_roll]
    with np.errstate(divide="ignore", invalid="ignore"):
        rvwap_24h_slope_pct = np.where((lb_roll > 0) & (ref_rvwap > 0.0), (rvwap_24h - ref_rvwap) / ref_rvwap, 0.0)
    out["rvwap_24h_slope_pct"] = rvwap_24h_slope_pct

    if regime_cfg.anchor == "weekly_vwap" and regime_cfg.use_rvwap24h_weekly_slope:
        bull_slope_ok = (lb_eff > 0) & (vwap > ref_vwap) & (rvwap_24h_slope_pct >= float(slope_min))
        bear_slope_ok = (lb_eff > 0) & (vwap < ref_vwap) & (rvwap_24h_slope_pct <= -float(slope_min))
    else:
        bull_slope_ok = vwap_slope_pct >= float(slope_min)
        bear_slope_ok = vwap_slope_pct <= -float(slope_min)
    flat_slope = ~(bull_slope_ok | bear_slope_ok)
    out["bull_slope_ok"] = bull_slope_ok
    out["bear_slope_ok"] = bear_slope_ok

    # Within-session close-vs-VWAP cross count over lookback window
    c_diff = close - vwap
    c_sign = np.where(c_diff > 0.0, 1, np.where(c_diff < 0.0, -1, 0)).astype(np.int8)
    c_cross = np.zeros(n, dtype=np.int32)
    if n > 1:
        same_sess = bsr[1:] > 0
        c_cross[1:] = (same_sess & (c_sign[1:] != 0) & (c_sign[:-1] != 0) & (c_sign[1:] != c_sign[:-1])).astype(np.int32)
    cs_cross = np.concatenate(([0], np.cumsum(c_cross, dtype=np.int64)))
    win_cross = np.minimum(bsr + 1, w_lb).astype(np.int64)
    vwap_cross_count = (cs_cross[idx + 1] - cs_cross[idx + 1 - win_cross]).astype(np.int32)
    out["vwap_cross_count"] = vwap_cross_count

    # Kaufman Efficiency Ratios: ER(20) for mature trends (Setup A) + ER(8) for fresh breakouts (Setup B)
    er_20 = _kaufman_er(close, int(regime_cfg.er_period))
    er_8 = _kaufman_er(close, int(regime_cfg.er_breakout_period))
    out["er_20"] = er_20
    out["er_8"] = er_8

    # Mutually exclusive Hard-CHOP classification
    htf_trend = out["htf_trend"].to_numpy()
    dist_vwap = np.abs(close - vwap)
    upper_05 = vwap + float(regime_cfg.balance_band_sigma) * vwap_std
    lower_05 = vwap - float(regime_cfg.balance_band_sigma) * vwap_std

    # Structural Hard-CHOP (NEVER bypassed by ANY setup: warmup, NEUTRAL_HTF, ±0.5σ balance, whipsaw >= 2)
    structural_chop = (
        (bsr < int(regime_cfg.post_reset_warmup_bars))
        | (htf_trend == HTF_NEUTRAL)
        | (dist_vwap < float(regime_cfg.balance_band_sigma) * vwap_std)
        | (vwap_cross_count >= int(regime_cfg.max_cross_count))
    )
    out["structural_chop"] = structural_chop

    is_chop = structural_chop | flat_slope | (er_20 < float(regime_cfg.er_min))
    is_uptrend = (~is_chop) & (htf_trend == HTF_BULL) & bull_slope_ok & (close > upper_05) & (ema9 > vwap)
    is_downtrend = (~is_chop) & (htf_trend == HTF_BEAR) & bear_slope_ok & (close < lower_05) & (ema9 < vwap)
    out["regime"] = np.where(is_uptrend, REGIME_UPTREND, np.where(is_downtrend, REGIME_DOWNTREND, REGIME_CHOP))

    # Breakout regime using short ER(8) window (still strictly blocks structural_chop + flat_slope)
    if regime_cfg.use_breakout_er8:
        is_chop_b = structural_chop | flat_slope | (er_8 < float(regime_cfg.er_min))
        is_up_b = (~is_chop_b) & (htf_trend == HTF_BULL) & bull_slope_ok & (close > upper_05) & (ema9 > vwap)
        is_dn_b = (~is_chop_b) & (htf_trend == HTF_BEAR) & bear_slope_ok & (close < lower_05) & (ema9 < vwap)
        out["regime_breakout"] = np.where(is_up_b, REGIME_UPTREND, np.where(is_dn_b, REGIME_DOWNTREND, REGIME_CHOP))
    else:
        out["regime_breakout"] = out["regime"]
    return out
