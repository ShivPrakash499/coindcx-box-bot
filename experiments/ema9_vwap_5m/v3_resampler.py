"""
Strictly causal 5m -> 15m / 1H / 4H resampling with Daily (00:00 UTC) and
Weekly (Monday 00:00 UTC) VWAP anchors and completed-bar HTF alignment.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .v2_resampler import HTF_BEAR, HTF_BULL, HTF_NEUTRAL, resample_ohlcv
from .v3_config import V3RegimeConfig


def anchor_session_key(utc_dt: pd.Series, anchor: str) -> pd.Series:
    """
    Returns session start timestamp (UTC) for VWAP reset:
      - `daily_vwap`: 00:00:00 UTC every calendar day
      - `weekly_vwap`: Monday 00:00:00 UTC every ISO week
    """
    day_floor = utc_dt.dt.floor("D")
    if anchor == "weekly_vwap":
        return day_floor - pd.to_timedelta(utc_dt.dt.day_of_week, unit="D")
    if anchor == "daily_vwap":
        return day_floor
    raise ValueError(f"Unsupported VWAP anchor: {anchor}")


def compute_anchored_vwap_and_std(df: pd.DataFrame, anchor: str) -> tuple[np.ndarray, np.ndarray, pd.Series, np.ndarray]:
    """
    Returns (vwap, vwap_std, session_key_series, bars_since_reset) strictly causally.
    """
    utc_dt = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    sess = anchor_session_key(utc_dt, anchor)
    bsr = df.groupby(sess, sort=False).cumcount().to_numpy(dtype=np.int32)

    high = df["high"].to_numpy(dtype=np.float64)
    low = df["low"].to_numpy(dtype=np.float64)
    close = df["close"].to_numpy(dtype=np.float64)
    vol = np.maximum(df["volume"].to_numpy(dtype=np.float64), 0.0)

    tp = (high + low + close) / 3.0
    tmp = pd.DataFrame({"sess": sess, "pv": tp * vol, "pv2": (tp * tp) * vol, "v": vol})
    cum_pv = tmp.groupby("sess", sort=False)["pv"].cumsum().to_numpy(dtype=np.float64)
    cum_pv2 = tmp.groupby("sess", sort=False)["pv2"].cumsum().to_numpy(dtype=np.float64)
    cum_v = tmp.groupby("sess", sort=False)["v"].cumsum().to_numpy(dtype=np.float64)

    safe_v = np.where(cum_v > 0.0, cum_v, 1.0)
    vwap = np.where(cum_v > 0.0, cum_pv / safe_v, tp)
    var = np.where(cum_v > 0.0, np.maximum(0.0, (cum_pv2 / safe_v) - (vwap * vwap)), 0.0)
    vwap_std = np.sqrt(var)
    return vwap, vwap_std, sess, bsr


def compute_rolling_vwap(df: pd.DataFrame, window_bars: int) -> np.ndarray:
    """
    Strictly causal rolling VWAP over `window_bars` completed bars (e.g., 24h rolling VWAP:
    96 bars on 15m, 24 bars on 1H, 6 bars on 4H).
    """
    high = df["high"].to_numpy(dtype=np.float64)
    low = df["low"].to_numpy(dtype=np.float64)
    close = df["close"].to_numpy(dtype=np.float64)
    vol = np.maximum(df["volume"].to_numpy(dtype=np.float64), 0.0)

    tp = (high + low + close) / 3.0
    w = max(1, int(window_bars))
    roll_pv = pd.Series(tp * vol).rolling(w, min_periods=1).sum().to_numpy(dtype=np.float64)
    roll_v = pd.Series(vol).rolling(w, min_periods=1).sum().to_numpy(dtype=np.float64)
    safe_v = np.where(roll_v > 0.0, roll_v, 1.0)
    return np.where(roll_v > 0.0, roll_pv / safe_v, tp)


def compute_htf_structure_v3(
    df_5m: pd.DataFrame,
    htf_minutes: int,
    regime_cfg: V3RegimeConfig = V3RegimeConfig(),
) -> pd.DataFrame:
    """
    Resamples 5m -> `htf_minutes` (60 for 15m exec, 240 for 1H exec) and computes:
      - `htf_close_ts`: bar completion timestamp (T_open + htf_minutes)
      - `htf_close`, `htf_vwap`, `htf_ema9`, `htf_ema21`
      - `htf_trend`: BULL_HTF / BEAR_HTF / NEUTRAL_HTF
        v3.1 Fix 2:
          * Uses net directional slope over last k=3 completed HTF bars (`v[t] > v[t-2]`)
            instead of strict bar-by-bar monotonicity.
          * On `daily_vwap` + 4H HTF (`htf_minutes == 240`), uses 6x4H (24h) rolling VWAP
            so `00:00-12:00 UTC` is no longer blacked out every morning.
    """
    df_htf = resample_ohlcv(df_5m, target_minutes=htf_minutes)
    if df_htf.empty:
        return pd.DataFrame(
            columns=["htf_close_ts", "htf_close", "htf_vwap", "htf_ema9", "htf_ema21", "htf_trend"]
        )

    htf_vwap, _, _, bsr_htf = compute_anchored_vwap_and_std(df_htf, anchor=regime_cfg.anchor)
    htf_close = df_htf["close"].to_numpy(dtype=np.float64)
    htf_ema9 = df_htf["close"].ewm(span=9, adjust=False).mean().to_numpy(dtype=np.float64)
    htf_ema21 = df_htf["close"].ewm(span=21, adjust=False).mean().to_numpy(dtype=np.float64)

    n = len(df_htf)
    k = max(2, int(regime_cfg.htf_rising_bars))
    use_rolling_htf = (
        regime_cfg.anchor == "daily_vwap"
        and int(htf_minutes) == 240
        and bool(regime_cfg.htf_use_rvwap24h_for_daily_4h)
    )
    if use_rolling_htf:
        htf_ref_vwap = compute_rolling_vwap(df_htf, window_bars=6)  # 6 x 4H = 24h rolling VWAP
        valid_mask = np.arange(n, dtype=np.int32) >= (k - 1)
    else:
        htf_ref_vwap = htf_vwap
        valid_mask = bsr_htf >= (k - 1)

    if regime_cfg.htf_strict_monotonic:
        rising = valid_mask.copy()
        falling = valid_mask.copy()
        for step in range(1, k):
            prev_v = np.roll(htf_ref_vwap, step)
            cur_v = np.roll(htf_ref_vwap, step - 1) if step > 1 else htf_ref_vwap
            rising &= cur_v > prev_v
            falling &= cur_v < prev_v
    else:
        prev_k = np.roll(htf_ref_vwap, k - 1)
        rising = valid_mask & (htf_ref_vwap > prev_k)
        falling = valid_mask & (htf_ref_vwap < prev_k)

    is_bull = rising & (htf_close > htf_ref_vwap)
    is_bear = falling & (htf_close < htf_ref_vwap)
    trend = np.where(is_bull, HTF_BULL, np.where(is_bear, HTF_BEAR, HTF_NEUTRAL))

    return pd.DataFrame(
        {
            "htf_close_ts": df_htf["close_ts"].astype("int64"),
            "htf_close": htf_close,
            "htf_vwap": htf_ref_vwap,
            "htf_ema9": htf_ema9,
            "htf_ema21": htf_ema21,
            "htf_trend": trend,
        }
    )


def build_v3_execution_frame(
    df_5m: pd.DataFrame,
    exec_minutes: int = 15,
    regime_cfg: V3RegimeConfig = V3RegimeConfig(),
) -> pd.DataFrame:
    """
    Builds causal 15m (paired with completed 1H HTF) or 1H (paired with completed 4H HTF) frame.
    Strict zero-lookahead invariant: only HTF bars with `htf_close_ts <= exec_close_ts` are joined.
    """
    if exec_minutes not in (15, 60):
        raise ValueError(f"v3 supports only 15m or 1H (60m) execution, got {exec_minutes}m")

    htf_minutes = 60 if exec_minutes == 15 else 240
    df_exec = resample_ohlcv(df_5m, target_minutes=exec_minutes)
    if df_exec.empty:
        return df_exec

    df_exec = df_exec.sort_values("close_ts", kind="mergesort").reset_index(drop=True)
    htf_df = compute_htf_structure_v3(df_5m, htf_minutes=htf_minutes, regime_cfg=regime_cfg).sort_values(
        "htf_close_ts", kind="mergesort"
    )

    merged = pd.merge_asof(
        df_exec,
        htf_df,
        left_on="close_ts",
        right_on="htf_close_ts",
        direction="backward",
    )
    merged["htf_trend"] = merged["htf_trend"].fillna(HTF_NEUTRAL)
    merged["exec_minutes"] = int(exec_minutes)
    merged["htf_minutes"] = int(htf_minutes)
    merged["anchor"] = regime_cfg.anchor
    return merged
