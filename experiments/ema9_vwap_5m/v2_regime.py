"""
v2 VWAP-Band + 1H HTF Structure + Kaufman Efficiency Ratio Hard-CHOP Regime Classifier.
Strictly causal and VWAP-centric (no higher-TF EMAs, RSI, ADX, or external trend filters).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .v2_config import V2RegimeConfig, V2StrategyConfig
from .v2_resampler import HTF_BEAR, HTF_BULL, HTF_NEUTRAL

REGIME_UPTREND = "UPTREND"
REGIME_DOWNTREND = "DOWNTREND"
REGIME_CHOP = "CHOP"


def compute_v2_indicators_and_regime(
    df_exec: pd.DataFrame,
    regime_cfg: V2RegimeConfig = V2RegimeConfig(),
    strat_cfg: V2StrategyConfig = V2StrategyConfig(),
) -> pd.DataFrame:
    """
    Expects output of `build_execution_frame_with_htf` (must include OHLCV + `exec_minutes` + `htf_1h_trend`).
    Computes strictly bar-by-bar:
      - Daily 00:00 UTC anchored `vwap` & cumulative volume-weighted `vwap_std` (±0.5σ / ±1.0σ bands)
      - `ema9`, `atr14`, `sma_vol_20`
      - 2-hour within-session `vwap_slope_pct` & `vwap_cross_count_2h`
      - 20-bar Kaufman Efficiency Ratio `er_20`
      - Strict mutually exclusive 3-state `regime` (`UPTREND`, `DOWNTREND`, `CHOP`)
    """
    if df_exec.empty:
        return df_exec.copy()

    out = df_exec.copy().reset_index(drop=True)
    n = len(out)
    exec_min = int(out["exec_minutes"].iloc[0]) if "exec_minutes" in out.columns else 5

    utc_dt = pd.to_datetime(out["timestamp"], unit="ms", utc=True)
    utc_session = utc_dt.dt.floor("D")
    out["utc_dt"] = utc_dt
    out["utc_session"] = utc_session
    out["utc_minute"] = (utc_dt.dt.hour * 60 + utc_dt.dt.minute).astype("int32")
    bsr = out.groupby(utc_session, sort=False).cumcount().to_numpy(dtype=np.int32)
    out["bars_since_reset"] = bsr

    high = out["high"].to_numpy(dtype=np.float64)
    low = out["low"].to_numpy(dtype=np.float64)
    close = out["close"].to_numpy(dtype=np.float64)
    vol = np.maximum(out["volume"].to_numpy(dtype=np.float64), 0.0)

    # 1. Daily 00:00 UTC anchored VWAP and cumulative volume-weighted standard deviation
    tp = (high + low + close) / 3.0
    tmp = pd.DataFrame({"sess": utc_session, "pv": tp * vol, "pv2": (tp * tp) * vol, "v": vol})
    cum_pv = tmp.groupby("sess", sort=False)["pv"].cumsum().to_numpy(dtype=np.float64)
    cum_pv2 = tmp.groupby("sess", sort=False)["pv2"].cumsum().to_numpy(dtype=np.float64)
    cum_v = tmp.groupby("sess", sort=False)["v"].cumsum().to_numpy(dtype=np.float64)

    safe_v = np.where(cum_v > 0.0, cum_v, 1.0)
    vwap = np.where(cum_v > 0.0, cum_pv / safe_v, tp)
    var = np.where(cum_v > 0.0, np.maximum(0.0, (cum_pv2 / safe_v) - (vwap * vwap)), 0.0)
    vwap_std = np.sqrt(var)

    out["vwap"] = vwap
    out["vwap_std"] = vwap_std
    out["vwap_upper_05"] = vwap + regime_cfg.balance_band_sigma * vwap_std
    out["vwap_lower_05"] = vwap - regime_cfg.balance_band_sigma * vwap_std
    out["vwap_upper_10"] = vwap + regime_cfg.expansion_band_sigma * vwap_std
    out["vwap_lower_10"] = vwap - regime_cfg.expansion_band_sigma * vwap_std

    # 2. Execution-TF 9 EMA, 14 ATR (SL buffer & overextension only), 20-bar Volume SMA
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

    # 3. 2-hour within-session VWAP slope (%)
    w_slope = max(1, int(regime_cfg.slope_window_minutes // exec_min))
    idx = np.arange(n, dtype=np.int64)
    lb_slope = np.minimum(bsr, w_slope)
    ref_vwap = vwap[idx - lb_slope]
    with np.errstate(divide="ignore", invalid="ignore"):
        vwap_slope_pct = np.where((lb_slope > 0) & (ref_vwap > 0.0), (vwap - ref_vwap) / ref_vwap, 0.0)
    out["vwap_slope_pct"] = vwap_slope_pct

    # 4. 2-hour within-session close-vs-VWAP cross count
    w_cross = max(1, int(regime_cfg.cross_window_minutes // exec_min))
    c_diff = close - vwap
    c_sign = np.where(c_diff > 0.0, 1, np.where(c_diff < 0.0, -1, 0)).astype(np.int8)
    c_cross = np.zeros(n, dtype=np.int32)
    if n > 1:
        same_sess = bsr[1:] > 0
        c_cross[1:] = (same_sess & (c_sign[1:] != 0) & (c_sign[:-1] != 0) & (c_sign[1:] != c_sign[:-1])).astype(np.int32)
    cs_cross = np.concatenate(([0], np.cumsum(c_cross, dtype=np.int64)))
    win_cross = np.minimum(bsr + 1, w_cross).astype(np.int64)
    vwap_cross_count_2h = (cs_cross[idx + 1] - cs_cross[idx + 1 - win_cross]).astype(np.int32)
    out["vwap_cross_count_2h"] = vwap_cross_count_2h

    # 5. Kaufman Efficiency Ratio over 20 bars: |close - close[20]| / sum(|diff(close)|, 20)
    er_p = int(regime_cfg.er_period)
    abs_dc = np.abs(np.diff(close, prepend=close[0]))
    cs_dc = np.concatenate(([0.0], np.cumsum(abs_dc, dtype=np.float64)))
    er_20 = np.zeros(n, dtype=np.float64)
    if n > er_p:
        net_chg = np.abs(close[er_p:] - close[:-er_p])
        path_len = cs_dc[er_p + 1 :] - cs_dc[1 : n - er_p + 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            er_20[er_p:] = np.where(path_len > 0.0, net_chg / path_len, 0.0)
    out["er_20"] = er_20

    # 6. Hard-CHOP 3-State Regime Classification (mutually exclusive)
    utc_min = out["utc_minute"].to_numpy(dtype=np.int32)
    htf_trend = out["htf_1h_trend"].to_numpy()
    dist_from_vwap = np.abs(close - vwap)

    is_chop = (
        (utc_min < int(regime_cfg.post_reset_skip_minutes))
        | (htf_trend == HTF_NEUTRAL)
        | (dist_from_vwap < float(regime_cfg.balance_band_sigma) * vwap_std)
        | (np.abs(vwap_slope_pct) < float(regime_cfg.slope_min_pct))
        | (vwap_cross_count_2h >= int(regime_cfg.max_cross_count_2h))
        | (er_20 < float(regime_cfg.er_min))
    )

    is_uptrend = (
        (~is_chop)
        & (htf_trend == HTF_BULL)
        & (vwap_slope_pct >= float(regime_cfg.slope_min_pct))
        & (close > vwap + float(regime_cfg.balance_band_sigma) * vwap_std)
        & (ema9 > vwap)
    )
    is_downtrend = (
        (~is_chop)
        & (htf_trend == HTF_BEAR)
        & (vwap_slope_pct <= -float(regime_cfg.slope_min_pct))
        & (close < vwap - float(regime_cfg.balance_band_sigma) * vwap_std)
        & (ema9 < vwap)
    )

    out["regime"] = np.where(is_uptrend, REGIME_UPTREND, np.where(is_downtrend, REGIME_DOWNTREND, REGIME_CHOP))
    return out
