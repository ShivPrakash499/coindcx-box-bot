"""
Isolated Experiment Module: MTF Supertrend, KAMA, HMA & 15m CHoCH Liquidity-Sweep Variants.
Leaves proven `mtf_ema50_1d_4h_1h` strategy logic in `strategies.py` / `coindcx_engine.py` untouched.

Strict Causal Guarantees:
  - All indicators (`EMA`, `ATR`, `ADX`, `Supertrend`, `KAMA`, `HMA`) are strictly backward-looking.
  - Higher-timeframe bars are aligned exclusively via `np.searchsorted(close_ts_htf, close_ts_ltf, side="right") - 1`.
  - Incomplete trailing resampled buckets are dropped before indicator computation.
  - Pessimistic intra-bar exit order: Isolated Liquidation (MMR=0.015 + accrued funding) -> SL -> Scale-Out -> Runner Exit.
"""
from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd

REALISM_ENTRY_FEE = 0.0005 * 1.18   # 0.0590% Taker incl. 18% GST
REALISM_EXIT_FEE = 0.0005 * 1.18    # 0.0590% Taker incl. 18% GST
REALISM_SLIP_SIDE = 0.0005          # 0.05% slippage per side
REALISM_FUNDING_8H = 0.0001         # 0.01% per 8h held on remaining notional
COINDCX_TIER1_MMR = 0.015           # Conservative 1.5% maintenance margin rate


def dynamic_leverage(sl_dist_pct: float, max_leverage: int = 5) -> tuple[int, float]:
    """Same dynamic leverage step-down as MTF v2 (<=7% -> 5x, <=10% -> 3x, <=12% -> 2x, >12% reject)."""
    if sl_dist_pct <= 0 or sl_dist_pct > 12.0:
        return 0, 0.0
    if sl_dist_pct <= 7.0:
        lev = min(5, max_leverage)
    elif sl_dist_pct <= 10.0:
        lev = min(3, max_leverage)
    else:
        lev = min(2, max_leverage)
    est_liq_dist_pct = (1.0 / lev - COINDCX_TIER1_MMR) * 100.0
    if sl_dist_pct > 0.50 * est_liq_dist_pct:
        return 0, est_liq_dist_pct
    return lev, est_liq_dist_pct


def compute_atr_wilder(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(close)
    if n == 0:
        return np.array([], dtype=np.float64)
    prev_c = np.empty(n, dtype=np.float64)
    prev_c[0] = close[0]
    prev_c[1:] = close[:-1]
    tr = np.maximum(high - low, np.maximum(np.abs(high - prev_c), np.abs(low - prev_c)))
    return pd.Series(tr).ewm(alpha=1.0 / period, adjust=False).mean().to_numpy(dtype=np.float64)


def compute_adx_wilder(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(close)
    if n < 2:
        return np.zeros(n, dtype=np.float64)
    up_move = np.zeros(n, dtype=np.float64)
    dn_move = np.zeros(n, dtype=np.float64)
    up_move[1:] = high[1:] - high[:-1]
    dn_move[1:] = low[:-1] - low[1:]
    plus_dm = np.where((up_move > dn_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((dn_move > up_move) & (dn_move > 0), dn_move, 0.0)
    atr = compute_atr_wilder(high, low, close, period)
    alpha = 1.0 / period
    plus_s = pd.Series(plus_dm).ewm(alpha=alpha, adjust=False).mean().to_numpy(dtype=np.float64)
    minus_s = pd.Series(minus_dm).ewm(alpha=alpha, adjust=False).mean().to_numpy(dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        plus_di = np.where(atr > 0, 100.0 * plus_s / atr, 0.0)
        minus_di = np.where(atr > 0, 100.0 * minus_s / atr, 0.0)
        denom = plus_di + minus_di
        dx = np.where(denom > 0, 100.0 * np.abs(plus_di - minus_di) / denom, 0.0)
    return pd.Series(dx).ewm(alpha=alpha, adjust=False).mean().to_numpy(dtype=np.float64)


def compute_supertrend(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    period: int = 10,
    multiplier: float = 3.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Strictly causal Supertrend(period, multiplier). Returns `(direction (+1/-1), line)`."""
    n = len(close)
    if n == 0:
        return np.array([], dtype=np.int8), np.array([], dtype=np.float64)
    atr = compute_atr_wilder(high, low, close, period)
    hl2 = 0.5 * (high + low)
    basic_up = hl2 + multiplier * atr
    basic_dn = hl2 - multiplier * atr

    final_up = np.copy(basic_up)
    final_dn = np.copy(basic_dn)
    direction = np.ones(n, dtype=np.int8)
    st_line = np.copy(final_dn)

    for i in range(1, n):
        if basic_up[i] < final_up[i - 1] or close[i - 1] > final_up[i - 1]:
            final_up[i] = basic_up[i]
        else:
            final_up[i] = final_up[i - 1]

        if basic_dn[i] > final_dn[i - 1] or close[i - 1] < final_dn[i - 1]:
            final_dn[i] = basic_dn[i]
        else:
            final_dn[i] = final_dn[i - 1]

        prev_d = direction[i - 1]
        if prev_d == 1:
            if close[i] < final_dn[i]:
                direction[i] = -1
                st_line[i] = final_up[i]
            else:
                direction[i] = 1
                st_line[i] = final_dn[i]
        else:
            if close[i] > final_up[i]:
                direction[i] = 1
                st_line[i] = final_dn[i]
            else:
                direction[i] = -1
                st_line[i] = final_up[i]
    return direction, st_line


def compute_kama(close: np.ndarray, period: int = 20, fast: int = 2, slow: int = 30) -> np.ndarray:
    """Strictly causal Kaufman Adaptive Moving Average (KAMA)."""
    n = len(close)
    out = np.copy(close.astype(np.float64))
    if n <= period:
        return out
    fast_sc = 2.0 / (fast + 1.0)
    slow_sc = 2.0 / (slow + 1.0)
    for i in range(period, n):
        change = abs(close[i] - close[i - period])
        volatility = float(np.sum(np.abs(np.diff(close[i - period:i + 1]))))
        er = (change / volatility) if volatility > 1e-12 else 0.0
        sc = (er * (fast_sc - slow_sc) + slow_sc) ** 2
        out[i] = out[i - 1] + sc * (close[i] - out[i - 1])
    return out


def _wma(arr: np.ndarray, period: int) -> np.ndarray:
    weights = np.arange(1, period + 1, dtype=np.float64)
    w_sum = weights.sum()
    return pd.Series(arr).rolling(period, min_periods=period).apply(
        lambda x: float(np.dot(x, weights) / w_sum), raw=True
    ).to_numpy(dtype=np.float64)


def compute_hma(close: np.ndarray, period: int = 34) -> np.ndarray:
    """Strictly causal Hull Moving Average (HMA)."""
    c = close.astype(np.float64)
    half_p = max(1, period // 2)
    sqrt_p = max(1, int(round(np.sqrt(period))))
    raw = 2.0 * _wma(c, half_p) - _wma(c, period)
    hma = _wma(raw, sqrt_p)
    return np.where(np.isnan(hma), c, hma)


def resample_complete_ohlcv(df_15m: pd.DataFrame, rule: str, expected_bars: int, bar_ms: int) -> pd.DataFrame:
    """Resamples 15m OHLCV to complete HTF buckets only (drops partial trailing/gap buckets)."""
    tmp = df_15m.copy()
    tmp["dt"] = pd.to_datetime(tmp["timestamp"], unit="ms", utc=True)
    agg = tmp.set_index("dt").resample(rule, label="left", closed="left").agg(
        timestamp=("timestamp", "first"),
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        cnt=("close", "count"),
    )
    agg = agg[agg["cnt"] == expected_bars].drop(columns=["cnt"]).reset_index(drop=True)
    agg["timestamp"] = agg["timestamp"].astype(np.int64)
    agg["close_ts"] = agg["timestamp"] + bar_ms
    return agg


def prepare_coin_bundle(df1d_raw: pd.DataFrame, df15m_raw: pd.DataFrame) -> dict:
    """Precomputes all strictly causal 1D / 4H / 1H / 15m arrays once per coin."""
    d1 = df1d_raw.sort_values("timestamp").reset_index(drop=True).copy()
    d1["close_ts"] = d1["timestamp"].to_numpy(np.int64) + 86400_000
    d1_c = d1["close"].to_numpy(np.float64)
    d1_h = d1["high"].to_numpy(np.float64)
    d1_l = d1["low"].to_numpy(np.float64)
    d1_e50 = pd.Series(d1_c).ewm(span=50, adjust=False).mean().to_numpy(np.float64)
    d1_adx = compute_adx_wilder(d1_h, d1_l, d1_c, 14)
    d1_st_dir, d1_st_line = compute_supertrend(d1_h, d1_l, d1_c, 10, 3.0)
    d1_kama = compute_kama(d1_c, 20, 2, 30)
    d1_hma = compute_hma(d1_c, 34)

    d15 = df15m_raw.sort_values("timestamp").reset_index(drop=True).copy()
    d15["close_ts"] = d15["timestamp"].to_numpy(np.int64) + 900_000
    d15_o = d15["open"].to_numpy(np.float64)
    d15_h = d15["high"].to_numpy(np.float64)
    d15_l = d15["low"].to_numpy(np.float64)
    d15_c = d15["close"].to_numpy(np.float64)
    d15_atr = compute_atr_wilder(d15_h, d15_l, d15_c, 14)

    d4 = resample_complete_ohlcv(d15, "4h", 16, 14400_000)
    d4_h, d4_l, d4_c = d4["high"].to_numpy(np.float64), d4["low"].to_numpy(np.float64), d4["close"].to_numpy(np.float64)
    d4_e50 = pd.Series(d4_c).ewm(span=50, adjust=False).mean().to_numpy(np.float64)
    d4_atr = compute_atr_wilder(d4_h, d4_l, d4_c, 14)
    d4_adx = compute_adx_wilder(d4_h, d4_l, d4_c, 14)
    d4_st_dir, d4_st_line = compute_supertrend(d4_h, d4_l, d4_c, 10, 3.0)
    d4_kama = compute_kama(d4_c, 20, 2, 30)
    d4_hma = compute_hma(d4_c, 34)

    d1h = resample_complete_ohlcv(d15, "1h", 4, 3600_000)
    d1h_o, d1h_h, d1h_l, d1h_c = (
        d1h["open"].to_numpy(np.float64), d1h["high"].to_numpy(np.float64),
        d1h["low"].to_numpy(np.float64), d1h["close"].to_numpy(np.float64),
    )
    d1h_e50 = pd.Series(d1h_c).ewm(span=50, adjust=False).mean().to_numpy(np.float64)

    def _bias_series(close_a, ma_a, adx_a, adx_min, slope_lb=5, slope_min_pct=0.05, max_whip=2):
        n = len(close_a)
        bias = np.zeros(n, dtype=np.int8)
        above = close_a > ma_a
        for i in range(max(slope_lb, 12, 2), n):
            if adx_min > 0 and adx_a[i] < adx_min:
                continue
            prev_ma = ma_a[i - slope_lb]
            slope_pct = ((ma_a[i] - prev_ma) / prev_ma * 100.0) if prev_ma > 0 else 0.0
            w_slice = above[i - 10:i + 1]
            whips = int(np.sum(w_slice[1:] != w_slice[:-1]))
            if whips > max_whip:
                continue
            if close_a[i] > ma_a[i] and close_a[i - 1] > ma_a[i - 1] and slope_pct >= slope_min_pct:
                bias[i] = 1
            elif close_a[i] < ma_a[i] and close_a[i - 1] < ma_a[i - 1] and slope_pct <= -slope_min_pct:
                bias[i] = -1
        return bias

    return {
        "d1": {
            "close_ts": d1["close_ts"].to_numpy(np.int64), "c": d1_c,
            "e50": d1_e50, "kama": d1_kama, "hma": d1_hma, "adx": d1_adx, "st_dir": d1_st_dir, "st_line": d1_st_line,
            "bias_e50_18": _bias_series(d1_c, d1_e50, d1_adx, 18.0, 5, 0.0, 2),
            "bias_e50_20": _bias_series(d1_c, d1_e50, d1_adx, 20.0, 5, 0.0, 2),
            "bias_kama_18": _bias_series(d1_c, d1_kama, d1_adx, 18.0, 3, 0.05, 3),
            "bias_kama_20": _bias_series(d1_c, d1_kama, d1_adx, 20.0, 3, 0.05, 3),
            "bias_hma_20": _bias_series(d1_c, d1_hma, d1_adx, 20.0, 3, 0.05, 3),
        },
        "d4": {
            "close_ts": d4["close_ts"].to_numpy(np.int64), "h": d4_h, "l": d4_l, "c": d4_c,
            "e50": d4_e50, "kama": d4_kama, "hma": d4_hma, "atr": d4_atr, "adx": d4_adx,
            "st_dir": d4_st_dir, "st_line": d4_st_line,
        },
        "d1h": {
            "close_ts": d1h["close_ts"].to_numpy(np.int64), "o": d1h_o, "h": d1h_h, "l": d1h_l, "c": d1h_c, "e50": d1h_e50,
        },
        "d15": {
            "close_ts": d15["close_ts"].to_numpy(np.int64), "o": d15_o, "h": d15_h, "l": d15_l, "c": d15_c, "atr": d15_atr,
        },
    }


def _bar_entry_and_exit_events(bundle: dict, variant: str, start_ms: int, end_ms: int) -> tuple[list[dict], dict]:
    """
    Replays strictly closed simulation bars (`1H` for control/V1, `15m` for V2) and returns
    per-bar timeline state keyed by `close_ts` for synchronous portfolio simulation.
    """
    d1, d4, d1h, d15 = bundle["d1"], bundle["d4"], bundle["d1h"], bundle["d15"]
    is_15m = variant.startswith("v2")
    sim = d15 if is_15m else d1h
    sim_ct = sim["close_ts"]
    sim_o, sim_h, sim_l, sim_c = sim["o"], sim["h"], sim["l"], sim["c"]

    # Map every sim bar strictly to last COMPLETED HTF bar
    idx_1d_arr = np.searchsorted(d1["close_ts"], sim_ct, side="right") - 1
    idx_4h_arr = np.searchsorted(d4["close_ts"], sim_ct, side="right") - 1
    idx_1h_arr = np.searchsorted(d1h["close_ts"], sim_ct, side="right") - 1

    # Select variant rules
    if variant == "control":
        bias_arr, ma_1d, ma_4h = d1["bias_e50_18"], d1["e50"], d4["e50"]
        exit_mode = "ema_4h_1d"
        entry_mode = "ema_1h"
    elif variant == "v1a_st_exit_adx20":
        bias_arr, ma_1d, ma_4h = d1["bias_e50_20"], d1["e50"], d4["e50"]
        exit_mode = "st4h_scale_1d_ema"
        entry_mode = "ema_1h"
    elif variant == "v1b_st_full_adx20":
        bias_arr, ma_1d, ma_4h = d1["bias_e50_20"], d1["e50"], d4["e50"]
        exit_mode = "st4h_full"
        entry_mode = "ema_1h"
    elif variant == "v2a_kama_choch_st":
        bias_arr, ma_1d, ma_4h = d1["bias_kama_20"], d1["kama"], d4["kama"]
        exit_mode = "st4h_scale_1d_kama"
        entry_mode = "choch_15m"
    elif variant == "v2b_hma_choch_st":
        bias_arr, ma_1d, ma_4h = d1["bias_hma_20"], d1["hma"], d4["hma"]
        exit_mode = "st4h_scale_1d_hma"
        entry_mode = "choch_15m"
    elif variant == "v2c_kama_choch_ema1d":
        bias_arr, ma_1d, ma_4h = d1["bias_kama_18"], d1["e50"], d4["kama"]
        exit_mode = "st4h_scale_1d_ema"
        entry_mode = "choch_15m"
    else:
        raise ValueError(f"Unknown variant: {variant}")

    signals: dict[int, dict] = {}
    bars: dict[int, dict] = {}
    prev_i4 = -1
    prev_i1d = -1
    consec_4h_against_long = 0
    consec_4h_against_short = 0

    for i in range(25, len(sim_ct)):
        ct = int(sim_ct[i])
        if ct < start_ms or ct > end_ms:
            continue
        i1d = int(idx_1d_arr[i])
        i4 = int(idx_4h_arr[i])
        i1h = int(idx_1h_arr[i])
        if i1d < 20 or i4 < 20 or i1h < 10:
            continue

        new_4h_closed = i4 != prev_i4
        new_1d_closed = i1d != prev_i1d
        if new_4h_closed:
            prev_i4 = i4
            consec_4h_against_long = consec_4h_against_long + 1 if d4["c"][i4] < d4["e50"][i4] else 0
            consec_4h_against_short = consec_4h_against_short + 1 if d4["c"][i4] > d4["e50"][i4] else 0
        if new_1d_closed:
            prev_i1d = i1d

        # Exit triggers computed strictly from closed HTF bars at or before `ct`
        st4_dir = int(d4["st_dir"][i4])
        c1d_cur = float(d1["c"][i1d])
        ma1d_cur = float(ma_1d[i1d])
        if exit_mode == "ema_4h_1d":
            sc_l = new_4h_closed and consec_4h_against_long >= 2
            sc_s = new_4h_closed and consec_4h_against_short >= 2
            ex_l = new_1d_closed and (c1d_cur < ma1d_cur)
            ex_s = new_1d_closed and (c1d_cur > ma1d_cur)
        elif exit_mode == "st4h_full":
            sc_l = False
            sc_s = False
            ex_l = new_4h_closed and (st4_dir == -1)
            ex_s = new_4h_closed and (st4_dir == 1)
        else:  # st4h_scale_1d_*
            sc_l = new_4h_closed and (st4_dir == -1)
            sc_s = new_4h_closed and (st4_dir == 1)
            ex_l = new_1d_closed and (c1d_cur < ma1d_cur)
            ex_s = new_1d_closed and (c1d_cur > ma1d_cur)

        bars[ct] = {
            "h": float(sim_h[i]), "l": float(sim_l[i]), "c": float(sim_c[i]),
            "sc_l": bool(sc_l), "sc_s": bool(sc_s), "ex_l": bool(ex_l), "ex_s": bool(ex_s),
        }

        b_side = int(bias_arr[i1d])
        if b_side == 0:
            continue

        # Step 2: 4H Pullback Zone & Anti-Chase
        atr4 = float(d4["atr"][i4])
        ma4 = float(ma_4h[i4])
        if atr4 <= 0 or ma4 <= 0:
            continue
        touched_4h = False
        for k in range(max(0, i4 - 3), i4 + 1):
            mk = float(ma_4h[k])
            ak = float(d4["atr"][k])
            if b_side == 1 and d4["l"][k] <= mk + 0.50 * ak and d4["h"][k] >= mk - 1.5 * ak:
                touched_4h = True
                break
            if b_side == -1 and d4["h"][k] >= mk - 0.50 * ak and d4["l"][k] <= mk + 1.5 * ak:
                touched_4h = True
                break
        if not touched_4h:
            continue
        ext_atr = b_side * (float(sim_c[i]) - ma4) / atr4
        if ext_atr > 2.0 or ext_atr < -1.5:
            continue

        # Optional 4H ADX guard on V1 / V2 when trending filter desired? Keep strictly 1D ADX>=20 as specified!
        if entry_mode == "ema_1h":
            c_o, c_h, c_l, c_c = float(d1h["o"][i1h]), float(d1h["h"][i1h]), float(d1h["l"][i1h]), float(d1h["c"][i1h])
            p_c, p_e, e_cur = float(d1h["c"][i1h - 1]), float(d1h["e50"][i1h - 1]), float(d1h["e50"][i1h])
            ok = ((p_c <= p_e or c_l <= e_cur) and c_c > e_cur and c_c > c_o) if b_side == 1 else ((p_c >= p_e or c_h >= e_cur) and c_c < e_cur and c_c < c_o)
            if not ok:
                continue
            sw_4_hi = float(np.max(d4["h"][max(0, i4 - 4):i4 + 1]))
            sw_4_lo = float(np.min(d4["l"][max(0, i4 - 4):i4 + 1]))
            if b_side == 1:
                raw_sl = min(sw_4_lo, float(np.min(d1h["l"][max(0, i1h - 3):i1h + 1]))) - 0.50 * atr4
                sl_pct = (c_c - raw_sl) / c_c * 100.0
            else:
                raw_sl = max(sw_4_hi, float(np.max(d1h["h"][max(0, i1h - 3):i1h + 1]))) + 0.50 * atr4
                sl_pct = (raw_sl - c_c) / c_c * 100.0
            if sl_pct < 0.8 or sl_pct > 12.0:
                continue
            signals[ct] = {"direction": "LONG" if b_side == 1 else "SHORT", "entry": c_c, "sl": raw_sl, "sl_pct": sl_pct}
        else:
            # 15m CHoCH Liquidity Sweep entry (tighter structural SL -> ~2x margin deployed for same 2% risk!)
            c_o, c_h, c_l, c_c = float(d15["o"][i]), float(d15["h"][i]), float(d15["l"][i]), float(d15["c"][i])
            atr15 = float(d15["atr"][i])
            if atr15 <= 0:
                continue
            # Recent sweep window = last 8 bars (2h); prior structural base = bars [i-20 : i-8]
            prior_base_lo = float(np.min(d15["l"][i - 20:i - 4]))
            prior_base_hi = float(np.max(d15["h"][i - 20:i - 4]))
            rec_lo = float(np.min(d15["l"][i - 4:i + 1]))
            rec_hi = float(np.max(d15["h"][i - 4:i + 1]))
            minor_choch_hi = float(np.max(d15["h"][i - 6:i]))
            minor_choch_lo = float(np.min(d15["l"][i - 6:i]))
            if b_side == 1:
                swept = rec_lo < prior_base_lo
                choch = c_c > c_o and c_c > minor_choch_hi and float(d15["c"][i - 1]) <= minor_choch_hi
                if not (swept and choch):
                    continue
                raw_sl = rec_lo - 0.50 * atr15
                sl_pct = (c_c - raw_sl) / c_c * 100.0
            else:
                swept = rec_hi > prior_base_hi
                choch = c_c < c_o and c_c < minor_choch_lo and float(d15["c"][i - 1]) >= minor_choch_lo
                if not (swept and choch):
                    continue
                raw_sl = rec_hi + 0.50 * atr15
                sl_pct = (raw_sl - c_c) / c_c * 100.0
            # Bound SL distance [1.0%, 6.0%]: cuts noise micro-stops while ensuring tighter SL than 4H swing (~3.8%)
            if sl_pct < 1.0 or sl_pct > 6.0:
                continue
            signals[ct] = {"direction": "LONG" if b_side == 1 else "SHORT", "entry": c_c, "sl": raw_sl, "sl_pct": sl_pct}

    return signals, bars


def run_mtf_variant_backtest(
    bundles: dict[str, dict],
    variant: str,
    start_str: str = "2024-12-02",
    end_str: str = "2026-12-02",
    start_wallet: float = 30000.0,
    risk_pct: float = 2.0,
    max_slots: int = 3,
    max_same_dir_slots: int | None = 2,
    max_leverage: int = 5,
) -> dict:
    start_ms = int(pd.Timestamp(start_str, tz="UTC").timestamp() * 1000)
    end_ms = int(pd.Timestamp(end_str, tz="UTC").timestamp() * 1000)

    coin_sigs: dict[str, dict] = {}
    coin_bars: dict[str, dict] = {}
    all_ts = set()
    for pair, bdl in bundles.items():
        s, b = _bar_entry_and_exit_events(bdl, variant, start_ms, end_ms)
        coin_sigs[pair] = s
        coin_bars[pair] = b
        all_ts.update(b.keys())

    timeline = sorted(all_ts)
    wallet = float(start_wallet)
    peak_eq = wallet
    max_dd = 0.0
    open_pos: list[dict] = []
    trades: list[dict] = []
    total_friction = 0.0
    liquidations = 0
    util_samples = []
    step_ms = 900_000 if variant.startswith("v2") else 3600_000

    def _close_leg(pos: dict, exit_px: float, frac: float, reason: str, exit_ts: int, is_full: bool = True):
        nonlocal wallet, total_friction
        is_l = pos["direction"] == "LONG"
        e_px = pos["entry"]
        eff_exit = exit_px * (1.0 - REALISM_SLIP_SIDE if is_l else 1.0 + REALISM_SLIP_SIDE)
        notional_leg = pos["notional"] * frac
        raw_pnl = notional_leg * (((eff_exit - e_px) / e_px) if is_l else ((e_px - eff_exit) / e_px))
        # Slippage already baked into entry & exit fills; track exact exit fee
        exit_fee = notional_leg * (eff_exit / e_px) * REALISM_EXIT_FEE
        entry_fee_share = pos["entry_fee"] * frac
        slip_share = pos["entry_slip"] * frac + abs(exit_px - eff_exit) / e_px * notional_leg
        net_leg = raw_pnl - exit_fee - pos["funding_acc"] * (frac / pos["rem_frac"] if pos["rem_frac"] > 0 else 1.0)
        wallet += (raw_pnl - exit_fee)
        total_friction += exit_fee + abs(exit_px - eff_exit) / e_px * notional_leg
        pos["realized_net"] += (raw_pnl - exit_fee - entry_fee_share)
        pos["friction_tot"] += (exit_fee + entry_fee_share + slip_share)
        if is_full:
            trades.append({
                "pair": pos["pair"], "direction": pos["direction"],
                "entry_ts": pos["entry_ts"], "exit_ts": exit_ts,
                "hold_days": max(0.0, (exit_ts - pos["entry_ts"]) / 86400_000.0),
                "sl_pct": pos["sl_pct"], "lev": pos["lev"],
                "margin_inr": pos["margin"], "margin_pct_eq": pos["margin_pct_eq"],
                "pnl": pos["realized_net"] - pos["funding_tot"],
                "friction": pos["friction_tot"] + pos["funding_tot"],
                "reason": reason,
            })

    for ts in timeline:
        # 1. Accrue 8h funding & check exits in strict pessimistic order: Liq -> SL -> Scale-Out -> 1D Exit
        still_open = []
        for pos in open_pos:
            bar = coin_bars[pos["pair"]].get(ts)
            if bar is None:
                still_open.append(pos)
                continue
            pos["last_px"] = bar["c"]
            is_l = pos["direction"] == "LONG"

            # Accrue funding every 8h crossed
            hours_prev = (pos["last_fund_ts"] - pos["entry_ts"]) / 3600_000.0
            if (ts - pos["last_fund_ts"]) >= 8 * 3600_000:
                f_cost = pos["notional"] * pos["rem_frac"] * REALISM_FUNDING_8H
                wallet -= f_cost
                pos["funding_tot"] += f_cost
                pos["funding_acc"] += f_cost
                total_friction += f_cost
                pos["last_fund_ts"] = ts

            # (a) Isolated liquidation check
            liq_dist = max(0.01, (1.0 / pos["lev"]) - COINDCX_TIER1_MMR)
            liq_px = pos["entry"] * (1.0 - liq_dist if is_l else 1.0 + liq_dist)
            hit_liq = (bar["l"] <= liq_px) if is_l else (bar["h"] >= liq_px)
            if hit_liq:
                liquidations += 1
                _close_leg(pos, liq_px, pos["rem_frac"], "LIQ", ts, is_full=True)
                continue

            # (b) Initial / BE Stop-Loss check (gap-aware worst-case)
            hit_sl = (bar["l"] <= pos["sl"]) if is_l else (bar["h"] >= pos["sl"])
            if hit_sl:
                _close_leg(pos, pos["sl"], pos["rem_frac"], "BE_SL" if pos["scaled"] else "SL", ts, is_full=True)
                continue

            # (c) 4H Scale-Out (50%) + dynamic BE move
            if (not pos["scaled"]) and ((bar["sc_l"] and is_l) or (bar["sc_s"] and not is_l)):
                _close_leg(pos, bar["c"], 0.50, "SCALE_4H", ts, is_full=False)
                pos["rem_frac"] = 0.50
                pos["scaled"] = True
                pos["funding_acc"] = 0.0
                acc_f_pct = (pos["funding_tot"] / max(1.0, pos["notional"]))
                be_off = max(0.0025, REALISM_ENTRY_FEE + REALISM_EXIT_FEE + 2 * REALISM_SLIP_SIDE + acc_f_pct + 0.0005)
                pos["sl"] = pos["entry"] * (1.0 + be_off if is_l else 1.0 - be_off)

            # (d) Final Runner Exit (1D EMA/KAMA/HMA cross or 4H ST flip)
            if (bar["ex_l"] and is_l) or (bar["ex_s"] and not is_l):
                _close_leg(pos, bar["c"], pos["rem_frac"], "EXIT_RUNNER", ts, is_full=True)
                continue

            still_open.append(pos)
        open_pos = still_open

        # 2. Equity & margin utilization tracking
        unreal = sum(
            p["notional"] * p["rem_frac"] * (((p["last_px"] - p["entry"]) / p["entry"]) if p["direction"] == "LONG" else ((p["entry"] - p["last_px"]) / p["entry"]))
            for p in open_pos
        )
        eq = wallet + unreal
        peak_eq = max(peak_eq, eq)
        if peak_eq > 0:
            max_dd = max(max_dd, (peak_eq - eq) / peak_eq * 100.0)
        deployed_m = sum(p["margin"] * p["rem_frac"] for p in open_pos)
        util_samples.append((deployed_m / eq * 100.0) if eq > 0 else 0.0)

        # 3. Entries
        if len(open_pos) < max_slots:
            open_pairs = {p["pair"] for p in open_pos}
            for pair, sig_map in coin_sigs.items():
                if len(open_pos) >= max_slots:
                    break
                if pair in open_pairs:
                    continue
                sig = sig_map.get(ts)
                if not sig:
                    continue
                is_l = sig["direction"] == "LONG"
                if max_same_dir_slots is not None:
                    same_dir_cnt = sum(1 for p in open_pos if p["direction"] == sig["direction"])
                    if same_dir_cnt >= max_same_dir_slots:
                        continue
                lev, _ = dynamic_leverage(sig["sl_pct"], max_leverage=max_leverage)
                if lev <= 0:
                    continue
                eff_entry = sig["entry"] * (1.0 + REALISM_SLIP_SIDE if is_l else 1.0 - REALISM_SLIP_SIDE)
                sl_dist_f = abs(eff_entry - sig["sl"]) / eff_entry
                if (is_l and sig["sl"] >= eff_entry) or ((not is_l) and sig["sl"] <= eff_entry) or sl_dist_f <= 0:
                    continue
                rt_buf = REALISM_ENTRY_FEE + REALISM_EXIT_FEE + 2 * REALISM_SLIP_SIDE
                free_m = max(0.0, wallet - sum(p["margin"] * p["rem_frac"] for p in open_pos))
                notional = (wallet * (risk_pct / 100.0)) / (sl_dist_f + rt_buf)
                margin = min(free_m * 0.98, notional / lev)
                notional = margin * lev
                if notional < 2448.0:
                    continue
                entry_fee = notional * REALISM_ENTRY_FEE
                entry_slip = notional * REALISM_SLIP_SIDE
                wallet -= entry_fee
                total_friction += entry_fee + entry_slip
                open_pos.append({
                    "pair": pair, "direction": sig["direction"],
                    "entry": eff_entry, "sl": sig["sl"], "sl_pct": sl_dist_f * 100.0,
                    "lev": lev, "margin": margin, "notional": notional,
                    "margin_pct_eq": (margin / max(1.0, eq) * 100.0),
                    "rem_frac": 1.0, "scaled": False,
                    "entry_ts": ts, "last_fund_ts": ts, "last_px": eff_entry,
                    "entry_fee": entry_fee, "entry_slip": entry_slip,
                    "realized_net": -entry_fee, "friction_tot": entry_fee + entry_slip,
                    "funding_tot": 0.0, "funding_acc": 0.0,
                })
                open_pairs.add(pair)

    # Mark-to-market close open positions at end of window
    last_ts = timeline[-1] if timeline else end_ms
    for pos in open_pos:
        _close_leg(pos, pos["last_px"], pos["rem_frac"], "EOD_OPEN", last_ts, is_full=True)

    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [abs(t["pnl"]) for t in trades if t["pnl"] <= 0]
    gp, gl = sum(wins), sum(losses)
    pf = (gp / gl) if gl > 0 else (99.9 if gp > 0 else 0.0)
    wr = (len(wins) / len(trades) * 100.0) if trades else 0.0
    roi = (wallet - start_wallet) / start_wallet * 100.0
    ann_roi = ((wallet / start_wallet) ** (365.0 / 730.0) - 1.0) * 100.0 if wallet > 0 else -100.0
    calmar = (ann_roi / max_dd) if max_dd > 0 else 0.0
    avg_sl = float(np.mean([t["sl_pct"] for t in trades])) if trades else 0.0
    med_m_pct = float(np.median([t["margin_pct_eq"] for t in trades])) if trades else 0.0
    med_m_inr = float(np.median([t["margin_inr"] for t in trades])) if trades else 0.0
    avg_hold = float(np.mean([t["hold_days"] for t in trades])) if trades else 0.0
    avg_util = float(np.mean(util_samples)) if util_samples else 0.0
    return {
        "trades": len(trades), "wr": wr, "pf": pf, "end_eq": wallet, "roi": roi,
        "max_dd": max_dd, "calmar": calmar, "avg_hold": avg_hold, "avg_sl": avg_sl,
        "med_m_pct": med_m_pct, "med_m_inr": med_m_inr, "avg_util_pct": avg_util,
        "friction_inr": total_friction, "liquidations": liquidations,
        "trades_list": trades,
    }
