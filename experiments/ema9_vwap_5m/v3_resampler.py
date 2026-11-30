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


def compute_htf_structure_v3(
    df_5m: pd.DataFrame,
    htf_minutes: int,
    regime_cfg: V3RegimeConfig = V3RegimeConfig(),
) -> pd.DataFrame:
    """
    Resamples 5m -> `htf_minutes` (60 for 15m exec, 240 for 1H exec) and computes:
      - `htf_close_ts`: bar completion timestamp (T_open + htf_minutes)
      - `htf_close`, `htf_vwap`, `htf_ema9`, `htf_ema21`
      - `htf_trend`: BULL_HTF / BEAR_HTF / NEUTRAL_HTF (3-bar monotonic HTF VWAP slope + close side)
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
    rising = np.ones(n, dtype=bool) & (bsr_htf >= (k - 1))
    falling = np.ones(n, dtype=bool) & (bsr_htf >= (k - 1))
    for step in range(1, k):
        prev_v = np.roll(htf_vwap, step)
        cur_v = np.roll(htf_vwap, step - 1) if step > 1 else htf_vwap
        rising &= cur_v > prev_v
        falling &= cur_v < prev_v

    is_bull = rising & (htf_close > htf_vwap)
    is_bear = falling & (htf_close < htf_vwap)
    trend = np.where(is_bull, HTF_BULL, np.where(is_bear, HTF_BEAR, HTF_NEUTRAL))

    return pd.DataFrame(
        {
            "htf_close_ts": df_htf["close_ts"].astype("int64"),
            "htf_close": htf_close,
            "htf_vwap": htf_vwap,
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
