"""
Strictly causal 5m -> 15m and 5m -> 1H OHLCV resampling and completed-bar HTF alignment.
Guarantees ZERO lookahead: an incomplete 1H or 15m candle is NEVER visible to lower-TF bars.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .v2_config import V2RegimeConfig

HTF_BULL = "BULL_HTF"
HTF_BEAR = "BEAR_HTF"
HTF_NEUTRAL = "NEUTRAL_HTF"


def resample_ohlcv(df_5m: pd.DataFrame, target_minutes: int) -> pd.DataFrame:
    """
    Resamples 5m OHLCV bars (timestamp = bar open ms UTC) cleanly to `target_minutes` (5, 15, or 60).
    Returns columns: timestamp, open, high, low, close, volume, close_ts.
    """
    if df_5m.empty:
        return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume", "close_ts"])

    bar_ms = int(target_minutes) * 60 * 1000
    if target_minutes == 5:
        out = df_5m[["timestamp", "open", "high", "low", "close", "volume"]].copy().reset_index(drop=True)
        out["timestamp"] = out["timestamp"].astype("int64")
        out["close_ts"] = out["timestamp"] + bar_ms
        return out

    tmp = df_5m[["timestamp", "open", "high", "low", "close", "volume"]].copy()
    tmp["bucket_ts"] = (tmp["timestamp"].astype("int64") // bar_ms) * bar_ms
    agg = (
        tmp.groupby("bucket_ts", sort=True, as_index=False)
        .agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
            bar_count=("timestamp", "count"),
        )
        .rename(columns={"bucket_ts": "timestamp"})
    )
    # Drop trailing partial/incomplete resampled bar if the source 5m data ends mid-bucket
    expected_bars = target_minutes // 5
    if len(agg) > 0 and int(agg["bar_count"].iloc[-1]) < expected_bars:
        # Check if last 5m bar doesn't reach the end of that bucket
        last_5m_ts = int(df_5m["timestamp"].iloc[-1])
        last_bucket_ts = int(agg["timestamp"].iloc[-1])
        if last_5m_ts + 300_000 < last_bucket_ts + bar_ms:
            agg = agg.iloc[:-1].reset_index(drop=True)

    agg = agg.drop(columns=["bar_count"]).reset_index(drop=True)
    agg["timestamp"] = agg["timestamp"].astype("int64")
    agg["close_ts"] = agg["timestamp"] + bar_ms
    return agg


def _compute_daily_vwap(df: pd.DataFrame) -> np.ndarray:
    utc_dt = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    utc_session = utc_dt.dt.floor("D")
    tp = (
        df["high"].to_numpy(dtype=np.float64)
        + df["low"].to_numpy(dtype=np.float64)
        + df["close"].to_numpy(dtype=np.float64)
    ) / 3.0
    vol = np.maximum(df["volume"].to_numpy(dtype=np.float64), 0.0)
    tmp = pd.DataFrame({"sess": utc_session, "pv": tp * vol, "v": vol})
    cum_pv = tmp.groupby("sess", sort=False)["pv"].cumsum().to_numpy(dtype=np.float64)
    cum_v = tmp.groupby("sess", sort=False)["v"].cumsum().to_numpy(dtype=np.float64)
    return np.where(cum_v > 0.0, cum_pv / np.where(cum_v > 0.0, cum_v, 1.0), tp)


def compute_1h_htf_structure(df_5m: pd.DataFrame, cfg: V2RegimeConfig = V2RegimeConfig()) -> pd.DataFrame:
    """
    Resamples 5m -> 1H and computes strictly causal 1H VWAP trend on completed 1H bars:
      - BULL_HTF: 1H_close > 1H_vwap AND 1H_vwap rising over last `htf_rising_bars` completed 1H bars
      - BEAR_HTF: 1H_close < 1H_vwap AND 1H_vwap falling over last `htf_rising_bars` completed 1H bars
      - NEUTRAL_HTF: otherwise (including early session before 3 same-session 1H bars exist)
    """
    df_1h = resample_ohlcv(df_5m, target_minutes=60)
    if df_1h.empty:
        return pd.DataFrame(columns=["htf_close_ts", "htf_1h_close", "htf_1h_vwap", "htf_1h_trend"])

    utc_dt = pd.to_datetime(df_1h["timestamp"], unit="ms", utc=True)
    utc_sess = utc_dt.dt.floor("D")
    bsr_1h = df_1h.groupby(utc_sess, sort=False).cumcount().to_numpy(dtype=np.int32)
    vwap_1h = _compute_daily_vwap(df_1h)
    close_1h = df_1h["close"].to_numpy(dtype=np.float64)
    n = len(df_1h)

    k = max(2, int(cfg.htf_rising_bars))
    rising = np.ones(n, dtype=bool)
    falling = np.ones(n, dtype=bool)
    # Require `k` consecutive completed 1H bars in the same UTC session (k-1 monotonic steps)
    # e.g. for k=3: bsr_1h >= 2 AND vwap[t] > vwap[t-1] > vwap[t-2]
    rising &= bsr_1h >= (k - 1)
    falling &= bsr_1h >= (k - 1)
    for step in range(1, k):
        prev_v = np.roll(vwap_1h, step)
        cur_v = np.roll(vwap_1h, step - 1) if step > 1 else vwap_1h
        rising &= cur_v > prev_v
        falling &= cur_v < prev_v

    is_bull = rising & (close_1h > vwap_1h)
    is_bear = falling & (close_1h < vwap_1h)
    trend = np.where(is_bull, HTF_BULL, np.where(is_bear, HTF_BEAR, HTF_NEUTRAL))

    return pd.DataFrame(
        {
            "htf_close_ts": df_1h["close_ts"].astype("int64"),
            "htf_1h_close": close_1h,
            "htf_1h_vwap": vwap_1h,
            "htf_1h_trend": trend,
        }
    )


def compute_15m_trail_reference(df_5m: pd.DataFrame) -> pd.DataFrame:
    """Computes completed 15m 21 EMA and 15m Daily VWAP for the `partial_vwap_runner` exit profile."""
    df_15m = resample_ohlcv(df_5m, target_minutes=15)
    if df_15m.empty:
        return pd.DataFrame(columns=["m15_close_ts", "m15_close", "m15_ema21", "m15_vwap"])

    vwap_15m = _compute_daily_vwap(df_15m)
    ema21_15m = df_15m["close"].ewm(span=21, adjust=False).mean().to_numpy(dtype=np.float64)
    return pd.DataFrame(
        {
            "m15_close_ts": df_15m["close_ts"].astype("int64"),
            "m15_close": df_15m["close"].to_numpy(dtype=np.float64),
            "m15_ema21": ema21_15m,
            "m15_vwap": vwap_15m,
        }
    )


def build_execution_frame_with_htf(
    df_5m: pd.DataFrame,
    exec_minutes: int = 5,
    regime_cfg: V2RegimeConfig = V2RegimeConfig(),
) -> pd.DataFrame:
    """
    Constructs the execution-timeframe OHLCV frame (5m or 15m) and merges:
      - Last COMPLETED 1H candle's `htf_1h_trend`, `htf_1h_vwap`, `htf_1h_close`
      - Last COMPLETED 15m candle's `m15_close`, `m15_ema21`, `m15_vwap`
    Strict zero-lookahead invariant: only HTF bars with `htf_close_ts <= exec_close_ts` are joined.
    """
    df_exec = resample_ohlcv(df_5m, target_minutes=exec_minutes)
    if df_exec.empty:
        return df_exec

    df_exec = df_exec.sort_values("close_ts", kind="mergesort").reset_index(drop=True)
    htf_1h = compute_1h_htf_structure(df_5m, cfg=regime_cfg).sort_values("htf_close_ts", kind="mergesort")
    ref_15m = compute_15m_trail_reference(df_5m).sort_values("m15_close_ts", kind="mergesort")

    merged = pd.merge_asof(
        df_exec,
        htf_1h,
        left_on="close_ts",
        right_on="htf_close_ts",
        direction="backward",
    )
    merged["htf_1h_trend"] = merged["htf_1h_trend"].fillna(HTF_NEUTRAL)

    merged = pd.merge_asof(
        merged,
        ref_15m,
        left_on="close_ts",
        right_on="m15_close_ts",
        direction="backward",
    )
    merged["exec_minutes"] = int(exec_minutes)
    return merged
