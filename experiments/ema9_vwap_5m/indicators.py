"""
Strictly causal bar-by-bar indicators for Pure 9 EMA + Session VWAP (5m):
  1. Session-Anchored VWAP resetting daily at 00:00:00 UTC
  2. 9-period Exponential Moving Average (9 EMA)
  3. 14-period Average True Range (Wilder RMA) — strictly for SL buffer & overextension filter
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import StrategyConfig


def compute_indicators(df: pd.DataFrame, cfg: StrategyConfig = StrategyConfig()) -> pd.DataFrame:
    """
    Returns a copy of `df` enriched with strictly causal columns:
      - utc_dt: UTC datetime64[ns, UTC]
      - utc_session: UTC calendar date (00:00 UTC session key)
      - utc_minute: minute of UTC day (0..1435)
      - bars_since_reset: 0-indexed bar counter since 00:00 UTC session start
      - typical_price: (high + low + close) / 3
      - vwap: session-anchored cumulative sum(tp * vol) / sum(vol)
      - ema9: standard 9-period EMA on close
      - atr14: causal 14-period ATR (Wilder RMA)
    """
    if df.empty:
        return df.copy()

    out = df.copy().reset_index(drop=True)
    utc_dt = pd.to_datetime(out["timestamp"], unit="ms", utc=True)
    utc_session = utc_dt.dt.floor("D")
    out["utc_dt"] = utc_dt
    out["utc_session"] = utc_session
    out["utc_minute"] = (utc_dt.dt.hour * 60 + utc_dt.dt.minute).astype("int32")
    out["bars_since_reset"] = out.groupby(utc_session, sort=False).cumcount().astype("int32")

    high = out["high"].to_numpy(dtype=np.float64)
    low = out["low"].to_numpy(dtype=np.float64)
    close = out["close"].to_numpy(dtype=np.float64)
    vol = np.maximum(out["volume"].to_numpy(dtype=np.float64), 0.0)

    tp = (high + low + close) / 3.0
    out["typical_price"] = tp
    out["_pv"] = tp * vol
    out["_v"] = vol

    cum_pv = out.groupby(utc_session, sort=False)["_pv"].cumsum().to_numpy(dtype=np.float64)
    cum_v = out.groupby(utc_session, sort=False)["_v"].cumsum().to_numpy(dtype=np.float64)
    vwap = np.where(cum_v > 0.0, cum_pv / np.where(cum_v > 0.0, cum_v, 1.0), tp)
    out["vwap"] = vwap
    out = out.drop(columns=["_pv", "_v"])

    # 9 EMA (strictly causal)
    out["ema9"] = out["close"].ewm(span=cfg.ema_period, adjust=False).mean()

    # 14 ATR (strictly causal Wilder RMA — used ONLY for SL buffer & overextension filter)
    prev_close = np.empty_like(close)
    prev_close[0] = close[0]
    prev_close[1:] = close[:-1]
    tr = np.maximum(high - low, np.maximum(np.abs(high - prev_close), np.abs(low - prev_close)))
    out["atr14"] = pd.Series(tr, index=out.index).ewm(alpha=1.0 / cfg.atr_period, adjust=False).mean()

    return out
