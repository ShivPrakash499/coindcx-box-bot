"""
Pluggable strategy registry for the Crypto Trade Assistant.

Every strategy implements the same small interface, so the signal monitor, e-mail alerts, the
Key Levels / Trade Execution / Backtest tabs and the backtester can loop over STRATEGY_REGISTRY
without knowing anything strategy-specific.

Interface
  compute_levels(pair)                                   -> dict | None   (live reference levels)
  evaluate_signal(pair, levels, margin, lev, usd_inr)    -> dict | None   (last CLOSED candle)
  plan_setups(pair, levels, live_price, margin, lev, usd_inr)
                                                         -> {"BUY": setup|None, "SELL": setup|None, "note": str}
  chart_lines(levels, plan)  / chart_markers(df, levels, tf) / metric_badges(levels) / level_rows(levels, live)
  prepare_backtest(df_15m, df_daily) -> ctx ; backtest_has_context(candle, ctx) -> bool
  backtest_entry(idx, candle, ctx, records) -> {direction, entry, stop, tp1, tp2, tp1_label, tp2_label, reason} | None
"""
from __future__ import annotations

import contextvars
import time
from contextlib import contextmanager
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import coindcx_engine as eng

IST = eng.IST


# ----------------------------------------------------------------------------------------------
# Shared helpers
# ----------------------------------------------------------------------------------------------
def position_metrics(pair: str, entry: float, stop: float, tp1: float, tp2: float,
                     margin_inr: float, leverage: int, usd_inr: float,
                     entry2_sweep: float | None = 0.0) -> dict:
    """Quantity, ROE and INR projections for a Single-Entry (100% Slot) or 2-Entry + Runner setup."""
    margin_usd = margin_inr / usd_inr if usd_inr else 0.0
    position_usd = margin_usd * leverage
    qty = eng.format_order_quantity(pair, position_usd / entry) if entry > 0 else 0

    entry2_val = float(entry2_sweep or 0.0)
    has_entry2 = entry2_val > 0.0
    tranche_qty = (
        eng.format_order_quantity(pair, (position_usd * 0.5) / entry)
        if (entry > 0 and has_entry2)
        else qty
    )
    tranche_margin_inr = round(margin_inr * 0.5, 2) if has_entry2 else round(margin_inr, 2)
    avg_entry_2x = eng.round_asset_price((entry + entry2_val) / 2.0, entry) if has_entry2 else entry

    risk = abs(entry - stop) if stop > 0 else 0
    r1 = abs(entry - tp1)
    r2 = abs(entry - tp2)

    def roe(x):
        return round((x / entry) * leverage * 100, 2) if entry > 0 else 0

    # Blended Runner PnL if 50% exits at TP1 and 50% rides to TP2 / Trailing SL
    profit_tp1_full_inr = round(r1 * qty * usd_inr, 2)
    profit_tp2_full_inr = round(r2 * qty * usd_inr, 2)
    profit_blended_runner_inr = round(0.5 * profit_tp1_full_inr + 0.5 * profit_tp2_full_inr, 2)
    roe_blended_runner = round(0.5 * roe(r1) + 0.5 * roe(r2), 2)

    return {
        "crypto_qty": qty,
        "tranche_qty": tranche_qty,
        "tranche_margin_inr": tranche_margin_inr,
        "entry2_sweep": eng.round_asset_price(entry2_val, entry) if has_entry2 else 0.0,
        "avg_entry_2x": avg_entry_2x,
        "position_usd": round(position_usd, 2),
        "margin_inr": margin_inr,
        "leverage": leverage,
        "usd_inr": usd_inr,
        "roe_tp1": roe(r1),
        "roe_tp2": roe(r2),
        "roe_blended": roe_blended_runner,
        "roe_sl": roe(risk),
        "profit_tp1_inr": profit_tp1_full_inr,
        "profit_tp2_inr": profit_tp2_full_inr,
        "profit_blended_inr": profit_blended_runner_inr,
        "loss_sl_inr": round(risk * qty * usd_inr, 2),
        "target_roe_met": roe(r1) >= 3.0,
    }


def backtest_session_name(c_time) -> str:
    """Session bucket used in backtest reports."""
    h, m = c_time.hour, c_time.minute
    if (h == 7) or (h == 8 and m <= 30):
        return "🌅 Asia Open"
    if (h == 13) or (h == 14 and m <= 30):
        return "🏛️ London Open"
    if (h == 18 and m >= 45) or (h == 19) or (h == 20 and m <= 15):
        return "⚡ New York Open"
    return "🌐 Intraday Monitor"


def _closed_15m(pair: str, limit: int) -> pd.DataFrame:
    fetch_limit = max(int(limit) + 5, 705)
    df = eng.fetch_coindcx_candles(pair=pair, interval="15m", limit=fetch_limit, sync_live_price=False)
    if df.empty:
        return df
    now_ms = int(time.time() * 1000)
    closed = df[df["timestamp"] + 900000 <= now_ms].reset_index(drop=True)
    if closed.empty:
        closed = df.iloc[:-1].reset_index(drop=True)
    if not closed.empty:
        closed["EMA9"] = closed["close"].ewm(span=9, adjust=False).mean()
        closed["EMA21"] = closed["close"].ewm(span=21, adjust=False).mean()
        closed["EMA50"] = closed["close"].ewm(span=50, adjust=False).mean()
        closed["EMA200"] = closed["close"].ewm(span=200, adjust=False).mean()
        _prev_c = closed["close"].shift(1).fillna(closed["close"])
        _tr15 = pd.concat(
            [
                (closed["high"] - closed["low"]),
                (closed["high"] - _prev_c).abs(),
                (closed["low"] - _prev_c).abs(),
            ],
            axis=1,
        ).max(axis=1)
        closed["ATR14"] = _tr15.ewm(alpha=1.0 / 14.0, adjust=False).mean()
    return closed.iloc[-limit:].reset_index(drop=True) if len(closed) > limit else closed


def _resample_15m_to_30m(df_15m: pd.DataFrame) -> pd.DataFrame:
    """Resamples strictly closed 15m candles into complete UTC 30-minute buckets (2 x 15m bars)."""
    if df_15m is None or df_15m.empty:
        return pd.DataFrame()
    rows = []
    buckets: dict[int, list[dict]] = {}
    for rec in df_15m.to_dict("records"):
        ts = int(rec.get("timestamp", 0) or 0)
        b_ts = (ts // 1800000) * 1800000
        buckets.setdefault(b_ts, []).append(rec)
    for b_ts in sorted(buckets.keys()):
        grp = sorted(buckets[b_ts], key=lambda x: int(x.get("timestamp", 0) or 0))
        if len(grp) < 2:
            continue  # Skip partial 30m bucket
        rows.append({
            "timestamp": b_ts,
            "open": float(grp[0].get("open", grp[0]["close"])),
            "high": max(float(g["high"]) for g in grp),
            "low": min(float(g["low"]) for g in grp),
            "close": float(grp[-1]["close"]),
            "volume": sum(float(g.get("volume", 0.0) or 0.0) for g in grp),
        })
    return pd.DataFrame(rows)


def _closed_30m(pair: str, limit: int = 24, fallback_df_15m: pd.DataFrame | None = None) -> pd.DataFrame:
    """Fetches strictly closed 30m candles (with complete 2x15m UTC bucket resample fallback).
    If `fallback_df_15m` ends >6h in the past (e.g. deterministic unit tests), resamples it directly
    instead of mixing historical 15m bars with live exchange 30m bars."""
    now_ms = int(time.time() * 1000)
    if fallback_df_15m is not None and not fallback_df_15m.empty and "timestamp" in fallback_df_15m.columns:
        try:
            _last_ts = int(fallback_df_15m["timestamp"].iloc[-1])
            if _last_ts > 0 and abs(now_ms - _last_ts) > 6 * 3600 * 1000:
                res_hist = _resample_15m_to_30m(fallback_df_15m)
                if not res_hist.empty:
                    return res_hist.iloc[-limit:].reset_index(drop=True) if len(res_hist) > limit else res_hist
        except Exception:
            pass
    try:
        df = eng.fetch_coindcx_candles(pair=pair, interval="30m", limit=max(int(limit) + 3, 12), sync_live_price=False)
        if df is not None and not df.empty:
            closed = df[df["timestamp"] + 1800000 <= now_ms].reset_index(drop=True)
            if closed.empty and len(df) >= 2:
                closed = df.iloc[:-1].reset_index(drop=True)
            if not closed.empty:
                return closed.iloc[-limit:].reset_index(drop=True) if len(closed) > limit else closed
    except Exception:
        pass
    if fallback_df_15m is not None and not fallback_df_15m.empty:
        res = _resample_15m_to_30m(fallback_df_15m)
        if not res.empty:
            return res.iloc[-limit:].reset_index(drop=True) if len(res) > limit else res
    return pd.DataFrame()


def _closed_5m(pair: str, limit: int) -> pd.DataFrame:
    df = eng.fetch_coindcx_candles(pair=pair, interval="5m", limit=limit + 5, sync_live_price=False)
    if df.empty:
        return df
    now_ms = int(time.time() * 1000)
    closed = df[df["timestamp"] + 300000 <= now_ms].reset_index(drop=True)
    if closed.empty:
        closed = df.iloc[:-1].reset_index(drop=True)
    if not closed.empty:
        closed["EMA9"] = closed["close"].ewm(span=9, adjust=False).mean()
        closed["EMA21"] = closed["close"].ewm(span=21, adjust=False).mean()
        closed["EMA50"] = closed["close"].ewm(span=50, adjust=False).mean()
        closed["EMA200"] = closed["close"].ewm(span=200, adjust=False).mean()
        _prev_c = closed["close"].shift(1).fillna(closed["close"])
        _tr15 = pd.concat(
            [
                (closed["high"] - closed["low"]),
                (closed["high"] - _prev_c).abs(),
                (closed["low"] - _prev_c).abs(),
            ],
            axis=1,
        ).max(axis=1)
        closed["ATR14"] = _tr15.ewm(alpha=1.0 / 14.0, adjust=False).mean()
    return closed.iloc[-limit:].reset_index(drop=True) if len(closed) > limit else closed


def classify_daily_ema_bias(close_val: float, ema50_val: float, ema200_val: float) -> str:
    """
    Strict Daily Trend Bias Rule:
      - Daily Close < 50 EMA AND Daily Close < 200 EMA -> BEARISH (SHORT setups only in Box Strategy)
      - Daily Close > 50 EMA AND Daily Close > 200 EMA -> BULLISH (LONG setups only in Box Strategy)
      - Otherwise (price between 50 EMA and 200 EMA)   -> NEUTRAL (Both outer Box edges active)
    """
    if close_val < ema50_val and close_val < ema200_val:
        return "BEARISH"
    if close_val > ema50_val and close_val > ema200_val:
        return "BULLISH"
    return "NEUTRAL"


# Dynamic 2-Entry + Runner TP1/TP2 & Discipline Constants
DEFAULT_LEVERAGE = 10               # 10x leverage per trade
MAX_TP_ROE_PCT = 10.0               # TP1 (50% Early Book) = min(2.0% price move [10% total-margin ROE], nearer of MID / 15m 50 EMA)
MIN_TP_ROE_PCT = 3.0                # Skip trade if TP1 distance is < 0.6% price move
MAX_SL_ROE_PCT = 5.0                # Legacy constant (not enforced): Box catastrophe SL = 0.5% beyond Entry 2 (SH/SL),
                                    # i.e. typically 1.3%-5% from Entry 1 depending on how far the sweep level is
DAILY_WALLET_LOSS_STOP_PCT = 5.0    # STOP trading for the day if 5% of total futures wallet is lost including fees
MAX_TRADES_PER_DAY = 999            # Legacy trade-count cap removed per discipline update
DAILY_WIN_ROE_LOCK_PCT = 9999.0     # Legacy daily win-lock removed per discipline update


# ----------------------------------------------------------------------------------------------
# Opt-in Strategy Tuning Filters (all OFF by default = unchanged Daemon behaviour)
#   Live: read from autotrade_config.json["strategy_tuning"]; Backtest: passed explicitly via
#   strategy_tuning_override() so a backtest never changes (or depends on) the live daemon's settings.
# ----------------------------------------------------------------------------------------------
STRATEGY_TUNING_DEFAULTS: dict = {
    "box_max_sweep_atr15": 0.0,             # >0: skip Box sweeps deeper than X x 15m ATR14 beyond the swept level
    "box_disable_daily_ema50_touch": True,   # Rule 1 (v39/v40): Daily 50 EMA Pullback Reversal (2.2) permanently disabled for AutoTrade
    "box_breakout_buf_pct": 0.30,            # v40: min % displacement beyond SH/SL for 2x30m broken-box confirmation (0 = raw close)
    "box_broken_respect_daily_bias": True,   # v40: block counter-trend BROKEN_BOX_RETEST against Daily 50/200 EMA bias
    "box_broken_trail_be_enabled": True,     # v40: +1R->BE (+0.25%), +1.5R->+0.5R, +2R->+1R step-trail on broken-box trades
    "box_risk_pct": 2.0,                     # v40: fee-inclusive risk sizing % of wallet for Box AutoTrade w/ dynamic 5x/3x/2x lev (0 = fixed margin)
    "box_ext_atr_override": 2.5,             # v42 Rule A: |1D Close - 1D EMA50| / 1D ATR14 > X overrides extreme bias -> NEUTRAL (0 = off)
    "box_broken_vol_mult": 1.25,             # v42 Wyckoff vol filter: 30m break bar vol >= X * SMA20(vol) (0 = off)
    "box_sweep_vol_mult": 1.35,              # v46 Wyckoff 15m sweep vol filter: sweep/confirm bar vol >= X * SMA20(15m vol) (0 = off)
    "box_max_adx_for_fade": 22.0,            # v46 Ranging-Regime Gate: block intact-box fades when 1D ADX14 > X unless Rule A active (0 = off)
    "box_funding_filter_enabled": True,      # v46 Perpetual Funding Skew Filter: block intact-box fades into crowded > +/-0.03%/8h funding
    "box_sweep_candle_sl": False,            # True: SL just beyond the sweep candles' extreme instead of beyond SH/SL
    "box_min_tp1_r": 1.2,                    # v46 Asymmetric Payoff Floor: promote TP1 to >= 1.2R when TP2 >= 1.2R; reject if TP2 < 1.2R (0 = off)
    "box_max_sl_cap_pct": 3.5,               # v47 Far-SL Tightener for Box Sweep: cap overly wide SL distance to <= X% from entry (0 = off)
    "box_v23_manual_mode": False,            # True: exact v23 Manual Box Sweep rules (Setup 0 + 15m wick confirm, Single-Slot)
    "sr_break_or_bail_enabled": True,        # v47 45m-1h (3-4 x 15m) S/R Break-or-Bail Watchdog near PDH/RH/SH & PDL/RL/SL
    "pre_tp1_reversal_guard_enabled": True,  # v47/v49 Pre-TP1 Profit & Reversal Guard (+0.50R -> -0.55R; +0.85R -> -0.40R + 2x15m S/R exit; +1.25R -> BE)
    "pre_tp1_tier0_r": 0.50,                 # v49 REC B Tier-0 Risk-Cut trigger in R (+0.50R -> -0.55R SL; 0 = off)
    "pre_tp1_tier0_sl_r": 0.55,              # v49 REC B Tier-0 tightened SL distance in R from orig entry
    "pre_tp1_be_r": 1.25,                    # v49 REC B Earlier Pre-TP1 Fee-Protected Breakeven trigger in R (+1.25R -> +0.28% BE; 0 = off)
    "btc_1h_trend_gate": False,              # True: block trades against BTC 1H close/EMA50/EMA200 trend
    "ema50_200_htf_1h_trend": False,         # True: 15m 50/200 EMA entries need the same 1H EMA50/EMA200 trend
    "ema9_vwap_anchor": "W",                 # "W" = Weekly VWAP (Mon 00:00 UTC), "D" = Daily VWAP (00:00 UTC)
    "trade_window_utc": "",                  # "" = 24h; "0-7" = only enter when the 15m signal candle opens 00:00-06:59 UTC
    "mtf_entry_engine": "b1_1h200_e50slope", # v50 default: "b1_1h200_e50slope" (1H 200 Bounce + 1H 50 Slope) or "classic_1d_4h_1h"
    "mtf_1h_adx_min": 18.0,                  # B1 1H minimum ADX(14) trend filter (0 = off)
    "mtf_1h_e50_slope_pct": 0.05,            # B1 minimum 5-bar 1H 50 EMA slope % (+ for LONG, - for SHORT)
    "mtf_1h_e200_touch_atr": 0.50,           # B1 recent 3-bar touch proximity to 1H 200 EMA (x 1H ATR14)
    "mtf_1h_e200_reclaim_atr": 0.35,         # B1 trigger-bar pullback/reclaim proximity to 1H 200 EMA (x 1H ATR14)
    "mtf_1h_e200_max_ext_atr": 2.50,         # B1 maximum trigger close extension from 1H 200 EMA (x 1H ATR14)
    "mtf_adx_min": 20.0,                     # v42 V1a default: minimum 1D ADX(14) chop filter (0 = slope + whipsaw only)
    "mtf_ema200_filter": True,               # v46 Macro Alignment Filter: require 1D EMA50 > 1D EMA200 (LONG) / < (SHORT)
    "mtf_exit_mode": "split_4h_1d_be",       # MTF exit: "split_4h_1d_be" (50% 4H+BE / 50% 1D), "pure_1d", "split_4h_1d", "pure_4h"
    "mtf_scale_out_mode": "supertrend_4h",   # v42 V1a: "supertrend_4h" (4H ST(10,3.0) flip) or "ema50_4h" (2x 4H close across EMA50)
    "mtf_scale_out_profit_only": False,      # MTF v2 default: Exact Spec (Any 4H scale-out); toggle True for profit-only
    "mtf_risk_pct": 3.0,                     # v47/v50 Dedicated Wallet default: 3.0% wallet risk per trade
    "mtf_max_leverage": 7.0,                 # v50 Dynamic Max Leverage cap: 2x-7x liquidation-guarded (<=50% liq dist)
    "mtf_slot_margin_pct": 30.0,             # v50 Reverse-Leverage Slot Allocation: 30% wallet margin/slot via 2x-7x leverage (0 = off)
    "mtf_max_sl_cap_pct": 4.5,               # v49 REC B Far-SL Tightener for MTF: cap overly wide 4H Swing SL to <= 4.5% from entry (0 = off)
    "mtf_structural_reload_enabled": True,   # v47 Post-Scale-Out Structural Reload: reload freed 50% lot only when natural 4H Swing SL > new blended avg entry + fees
    "mtf_cost_mode": "realism",              # MTF backtest cost/funding model: "baseline", "realism", or "severe"
    "mtf_sl_atr_buf": 0.50,                  # MTF v2/v42 default: 0.50x 4H ATR14 swing SL buffer
    "mtf_ext_atr_cap": 2.5,                  # v42 Rule A: veto NEW entries when |1D Close - 1D EMA50| / 1D ATR14 > X (0 = off)
    "mtf_sl_cooldown_days": 5.0,             # v42 Rule B: pause coin+direction N days after 2 consecutive full SLs (0 = off)
    "mtf_max_same_dir_slots": 1.0,           # v50 All-12 BTC-correlation guard: max 1 LONG + 1 SHORT concurrent MTF position (0 = off)
    "mtf_autotrade_universe": "all_12",      # v50 default: All 12 High-Vol Watchlist Coins (24h Volatility Ranked)
}
MTF_ENTRY_ENGINE_CHOICES: dict = {
    "b1_1h200_e50slope": "B1: 1H 200 EMA Bounce + Rising/Declining 1H 50 EMA (v50 Default)",
    "classic_1d_4h_1h": "Classic: 1D 50/200 Bias -> 4H 50 EMA -> 1H 50 EMA Sniper (v49)",
}
MTF_AUTOTRADE_UNIVERSE_CHOICES: dict = {
    "eth_solo": "ETH Solo (B-ETH_USDT only — Recommended)",
    "top4_highbeta": "Top-4 High-Beta (ETH, SOL, DOGE, XRP)",
    "top5_majors": "Top-5 High-Vol Majors (BTC, ETH, SOL, XRP, DOGE)",
    "all_12": "All 12 High-Vol Watchlist Coins",
}
UI_AUTOTRADE_MODE = "mtf_ema50_1d_4h_1h"
UI_MANUAL_STRATEGY_ID = "box_theory"
DAEMON_VERSION: int = int(getattr(eng, "_REQUIRED_DAEMON_VERSION", 42))
MANUAL_BOX_VERSION: int = int(getattr(eng, "_MANUAL_BOX_VERSION", 40))


def active_autotrade_label() -> str:
    return f"v{int(getattr(eng, '_REQUIRED_DAEMON_VERSION', DAEMON_VERSION))} {getattr(eng, '_AUTOTRADE_SHORT_NAME', 'MTF V1a')}"


def active_manual_label() -> str:
    return f"v{int(getattr(eng, '_MANUAL_BOX_VERSION', MANUAL_BOX_VERSION))} {getattr(eng, '_MANUAL_SHORT_NAME', 'Box Sweep')}"


def active_autotrade_summary(tuning: dict | None = None) -> str:
    t = tuning if isinstance(tuning, dict) else get_strategy_tuning()
    eng_mode = str(t.get("mtf_entry_engine", STRATEGY_TUNING_DEFAULTS["mtf_entry_engine"]) or STRATEGY_TUNING_DEFAULTS["mtf_entry_engine"]).strip().lower()
    adx = float(t.get("mtf_adx_min", STRATEGY_TUNING_DEFAULTS["mtf_adx_min"]) or 0.0)
    adx_1h = float(t.get("mtf_1h_adx_min", STRATEGY_TUNING_DEFAULTS["mtf_1h_adx_min"]) or 0.0)
    use_e200 = bool(t.get("mtf_ema200_filter", STRATEGY_TUNING_DEFAULTS["mtf_ema200_filter"]))
    sc = "4H ST(10,3.0)" if str(t.get("mtf_scale_out_mode", STRATEGY_TUNING_DEFAULTS["mtf_scale_out_mode"])) == "supertrend_4h" else "2x 4H 50 EMA"
    ext = float(t.get("mtf_ext_atr_cap", STRATEGY_TUNING_DEFAULTS["mtf_ext_atr_cap"]) if t.get("mtf_ext_atr_cap") is not None else 0.0)
    cd = float(t.get("mtf_sl_cooldown_days", STRATEGY_TUNING_DEFAULTS["mtf_sl_cooldown_days"]) if t.get("mtf_sl_cooldown_days") is not None else 0.0)
    sl_cap = float(t.get("mtf_max_sl_cap_pct", STRATEGY_TUNING_DEFAULTS["mtf_max_sl_cap_pct"]) or 0.0)
    slot_pct = float(t.get("mtf_slot_margin_pct", STRATEGY_TUNING_DEFAULTS["mtf_slot_margin_pct"]) or 0.0)
    max_lv = int(round(float(t.get("mtf_max_leverage", STRATEGY_TUNING_DEFAULTS["mtf_max_leverage"]) or STRATEGY_TUNING_DEFAULTS["mtf_max_leverage"])))
    sd_cap = int(round(float(t.get("mtf_max_same_dir_slots", STRATEGY_TUNING_DEFAULTS["mtf_max_same_dir_slots"]) or 0.0)))
    if eng_mode == "b1_1h200_e50slope":
        head_lbl = f"1H 200 EMA Bounce + 1H 50 Slope (ADX≥{adx_1h:g})" if adx_1h > 0 else "1H 200 EMA Bounce + 1H 50 Slope"
        run_lbl = "4H→1D EMA50 Runner"
    else:
        bias_lbl = "1D EMA50/200" if use_e200 else "1D Bias"
        head_lbl = f"{bias_lbl} (ADX≥{adx:g})" if adx > 0 else bias_lbl
        run_lbl = "1D EMA50 Runner"
    parts = [head_lbl, f"{sc} Scale-Out", run_lbl]
    if sl_cap > 0:
        parts.append(f"SL≤{sl_cap:g}%")
    if slot_pct > 0:
        parts.append(f"{slot_pct:g}% Slot (≤{max_lv}x)")
    if sd_cap > 0:
        parts.append(f"Max {sd_cap} Same-Dir")
    if bool(t.get("sr_break_or_bail_enabled", STRATEGY_TUNING_DEFAULTS["sr_break_or_bail_enabled"])):
        parts.append("45m-1h S/R Guard")
    if bool(t.get("mtf_structural_reload_enabled", STRATEGY_TUNING_DEFAULTS["mtf_structural_reload_enabled"])):
        parts.append("1D-Gated Reload")
    if ext > 0:
        parts.append(f"Rule A ≤{ext:g}x ATR")
    if cd > 0:
        parts.append(f"Rule B {cd:g}d CD")
    return " • ".join(parts)


def active_autotrade_card_lines(tuning: dict | None = None) -> tuple[str, str]:
    """Single-source-of-truth `(entry_header_html, sizing_guards_html)` for UI cards — zero UI hardcoding."""
    t = tuning if isinstance(tuning, dict) else get_strategy_tuning()
    eng_mode = str(t.get("mtf_entry_engine", STRATEGY_TUNING_DEFAULTS["mtf_entry_engine"]) or STRATEGY_TUNING_DEFAULTS["mtf_entry_engine"]).strip().lower()
    sc = "4H ST(10,3)" if str(t.get("mtf_scale_out_mode", STRATEGY_TUNING_DEFAULTS["mtf_scale_out_mode"])) == "supertrend_4h" else "2x4H EMA50"
    if eng_mode == "b1_1h200_e50slope":
        adx_1h = float(t.get("mtf_1h_adx_min", STRATEGY_TUNING_DEFAULTS["mtf_1h_adx_min"]) or 0.0)
        adx_txt = f" • ADX&ge;{adx_1h:g}" if adx_1h > 0 else ""
        entry_hdr = f"1H 200 EMA + 1H 50 Slope{adx_txt} • {sc} • Taker"
    else:
        e200_lbl = "1D EMA50/200" if bool(t.get("mtf_ema200_filter", STRATEGY_TUNING_DEFAULTS["mtf_ema200_filter"])) else "1D EMA50"
        adx_1d = float(t.get("mtf_adx_min", STRATEGY_TUNING_DEFAULTS["mtf_adx_min"]) or 0.0)
        adx_txt = f" • ADX&ge;{adx_1d:g}" if adx_1d > 0 else ""
        entry_hdr = f"{sc} + {e200_lbl}{adx_txt} • Taker"
    risk = float(t.get("mtf_risk_pct", STRATEGY_TUNING_DEFAULTS["mtf_risk_pct"]) or STRATEGY_TUNING_DEFAULTS["mtf_risk_pct"])
    slot_pct = float(t.get("mtf_slot_margin_pct", STRATEGY_TUNING_DEFAULTS["mtf_slot_margin_pct"]) or 0.0)
    max_lv = int(round(float(t.get("mtf_max_leverage", STRATEGY_TUNING_DEFAULTS["mtf_max_leverage"]) or STRATEGY_TUNING_DEFAULTS["mtf_max_leverage"])))
    sd_cap = int(round(float(t.get("mtf_max_same_dir_slots", STRATEGY_TUNING_DEFAULTS["mtf_max_same_dir_slots"]) or 0.0)))
    sl_cap = float(t.get("mtf_max_sl_cap_pct", STRATEGY_TUNING_DEFAULTS["mtf_max_sl_cap_pct"]) or 0.0)
    g_parts = [f"<code>{risk:.1f}% risk</code>"]
    g_parts.append(f"<code>{slot_pct:g}% slot (2x–{max_lv}x)</code>" if slot_pct > 0 else f"<code>&le;{max_lv}x</code>")
    if sd_cap > 0:
        g_parts.append(f"<code>Max {sd_cap} Same-Dir</code>")
    if sl_cap > 0:
        g_parts.append(f"<code>SL&le;{sl_cap:g}%</code>")
    tail = []
    if bool(t.get("sr_break_or_bail_enabled", STRATEGY_TUNING_DEFAULTS["sr_break_or_bail_enabled"])):
        tail.append("45m-1h S/R")
    if bool(t.get("mtf_structural_reload_enabled", STRATEGY_TUNING_DEFAULTS["mtf_structural_reload_enabled"])):
        tail.append("1D Reload")
    if tail:
        g_parts.append(f"<code>{' + '.join(tail)}</code>")
    return entry_hdr, " • ".join(g_parts)


def active_manual_summary(tuning: dict | None = None) -> str:
    t = tuning if isinstance(tuning, dict) else get_strategy_tuning()
    ext = float(t.get("box_ext_atr_override", STRATEGY_TUNING_DEFAULTS["box_ext_atr_override"]) if t.get("box_ext_atr_override") is not None else 0.0)
    vol = float(t.get("box_broken_vol_mult", STRATEGY_TUNING_DEFAULTS["box_broken_vol_mult"]) if t.get("box_broken_vol_mult") is not None else 0.0)
    sw_vol = float(t.get("box_sweep_vol_mult", STRATEGY_TUNING_DEFAULTS["box_sweep_vol_mult"]) if t.get("box_sweep_vol_mult") is not None else 0.0)
    max_adx = float(t.get("box_max_adx_for_fade", STRATEGY_TUNING_DEFAULTS["box_max_adx_for_fade"]) if t.get("box_max_adx_for_fade") is not None else 0.0)
    min_r = float(t.get("box_min_tp1_r", STRATEGY_TUNING_DEFAULTS["box_min_tp1_r"]) if t.get("box_min_tp1_r") is not None else 0.0)
    parts = ["Daily 50/200 EMA Bias"]
    if ext > 0:
        parts.append(f"Rule A ±{ext:g}x ATR")
    if vol > 0:
        parts.append(f"Wyckoff Vol {vol:g}x")
    if sw_vol > 0:
        parts.append(f"15m Sweep Vol {sw_vol:g}x")
    if max_adx > 0:
        parts.append(f"Fade ADX≤{max_adx:g}")
    if min_r > 0:
        parts.append(f"TP1≥{min_r:g}R")
    parts.append("Manual Only")
    return " • ".join(parts)


UI_MTF_AUTOTRADE_UNIVERSE_CHOICES: dict = {
    "all_12": f"All-12 High-Vol Watchlist (24h Vol Ranked — {active_autotrade_label()} Default)",
    "top4_highbeta": "Top-4 High-Beta (ETH, SOL, DOGE, XRP)",
    "eth_solo": "ETH Solo (B-ETH_USDT — Conservative)",
}
UI_MTF_TUNING_KEYS: tuple[str, ...] = (
    "mtf_entry_engine",
    "mtf_risk_pct",
    "mtf_max_leverage",
    "mtf_slot_margin_pct",
    "mtf_max_sl_cap_pct",
    "mtf_sl_atr_buf",
    "mtf_adx_min",
    "mtf_ext_atr_cap",
    "mtf_sl_cooldown_days",
    "mtf_max_same_dir_slots",
    "mtf_scale_out_mode",
    "mtf_exit_mode",
    "mtf_ema200_filter",
    "sr_break_or_bail_enabled",
    "pre_tp1_reversal_guard_enabled",
    "pre_tp1_tier0_r",
    "pre_tp1_tier0_sl_r",
    "pre_tp1_be_r",
    "mtf_structural_reload_enabled",
    "mtf_scale_out_profit_only",
    "mtf_cost_mode",
)
UI_BACKTEST_MODE_CHOICES: list[tuple[str, str]] = [
    ("mtf_ema50_1d_4h_1h", f"{active_autotrade_label()} (4H ST(10,3) + 1D EMA50 + Rule A/B — AutoTrade)"),
    ("box_theory", f"{active_manual_label()} (+Rule A & Wyckoff Vol — Manual Only)"),
]
MTF_SCALE_OUT_MODE_CHOICES: dict = {
    "supertrend_4h": f"4H Supertrend(10, 3.0) Flip ({active_autotrade_label()})",
    "ema50_4h": "2x 4H Close Across 4H 50 EMA (Classic)",
}
MTF_EXIT_MODE_CHOICES: dict = {
    "split_4h_1d_be": "Split 4H+1D + BE Lock (50% on 2x4H Cross + 50% on 1D Cross)",
    "pure_1d": "Pure 1D 50 EMA Trail (100% Runner to 1D Cross)",
    "split_4h_1d": "Split 4H+1D (No BE Lock)",
    "pure_4h": "Pure 4H 50 EMA Exit (100% on 2x4H Cross)",
}
MTF_COST_MODE_CHOICES: dict = {
    "baseline": "Baseline (Maker 0.0236% / Taker 0.059%, 0% slip, 0% funding)",
    "realism": "Realism (Taker 0.059% x2 + 0.05%/side slip + 0.01%/8h funding)",
    "severe": "Severe (Taker 0.059% x2 + 0.05%/side slip + 0.015%/8h funding)",
}
MTF_COST_MODE_PARAMS: dict[str, dict[str, float]] = {
    "baseline": {"entry_fee": 0.0002 * 1.18, "exit_fee": 0.0005 * 1.18, "slip_per_side": 0.0, "funding_8h": 0.0},
    "realism": {"entry_fee": 0.0005 * 1.18, "exit_fee": 0.0005 * 1.18, "slip_per_side": 0.0005, "funding_8h": 0.0001},
    "severe": {"entry_fee": 0.0005 * 1.18, "exit_fee": 0.0005 * 1.18, "slip_per_side": 0.0005, "funding_8h": 0.00015},
}
TRADE_WINDOW_CHOICES: dict = {
    "": "24h (no window)",
    "0-7": "00-07 UTC (05:30-12:30 IST, Asia) - best on both years",
    "0-9": "00-09 UTC (05:30-14:30 IST, Asia + early EU)",
    "0-5": "00-05 UTC (05:30-10:30 IST)",
    "22-7": "22-07 UTC (03:30-12:30 IST)",
}
STRATEGY_TUNING_LABELS: dict = {
    "box_max_sweep_atr15": "Box: max sweep depth (x 15m ATR14, 0 = off)",
    "box_disable_daily_ema50_touch": "Box: disable Daily 50 EMA touch entries",
    "box_breakout_buf_pct": "Box: min 2x30m breakout buffer beyond SH/SL (%)",
    "box_broken_respect_daily_bias": "Box: enforce Daily 50/200 EMA bias on broken-box retests",
    "box_broken_trail_be_enabled": "Box: +1R BE / +1.5R / +2R step-trail on broken-box trades",
    "box_risk_pct": "Box: risk per trade (% of wallet, 0 = fixed margin)",
    "box_ext_atr_override": "Box: Rule A 1D ATR overextension -> NEUTRAL (0 = off)",
    "box_broken_vol_mult": "Box: Wyckoff volume multiplier on 2x30m break (0 = off)",
    "box_sweep_vol_mult": "Box: Wyckoff 15m sweep volume multiplier (0 = off)",
    "box_max_adx_for_fade": "Box: max 1D ADX(14) for intact-box fades (0 = off)",
    "box_funding_filter_enabled": "Box: block intact-box fades into crowded >±0.03%/8h funding",
    "box_sweep_candle_sl": "Box: SL beyond sweep candle (not SH/SL)",
    "box_min_tp1_r": "Box: min TP1 reward:risk floor (Smart TP1 Promotion, 0 = off)",
    "box_max_sl_cap_pct": "Box: Far-SL tightener max SL distance (%, 0 = off)",
    "sr_break_or_bail_enabled": "Active Manager: 45m-1h S/R Break-or-Bail Watchdog (PDH/PDL)",
    "pre_tp1_reversal_guard_enabled": "Active Manager: Pre-TP1 Profit & Reversal Guard (+0.50R/+0.85R/+1.25R BE)",
    "pre_tp1_tier0_r": "Active Manager: Tier-0 Risk-Cut trigger (+R, 0 = off)",
    "pre_tp1_tier0_sl_r": "Active Manager: Tier-0 tightened SL distance (-R)",
    "pre_tp1_be_r": "Active Manager: Pre-TP1 Breakeven trigger (+R, 0 = off)",
    "btc_1h_trend_gate": "BTC 1H EMA50/200 trend gate",
    "ema50_200_htf_1h_trend": "15m 50/200 EMA: require 1H 50/200 trend",
    "ema9_vwap_anchor": "21 EMA + VWAP anchor",
    "trade_window_utc": "AutoTrade entry window (UTC)",
    "mtf_entry_engine": "MTF: Entry Engine (B1 1H-200 Bounce vs Classic 1D/4H/1H)",
    "mtf_1h_adx_min": "MTF B1: min 1H ADX(14) trend filter (0 = off)",
    "mtf_1h_e50_slope_pct": "MTF B1: min 5-bar 1H 50 EMA slope (%)",
    "mtf_1h_e200_touch_atr": "MTF B1: 3-bar touch proximity to 1H 200 EMA (x 1H ATR14)",
    "mtf_1h_e200_reclaim_atr": "MTF B1: trigger reclaim proximity to 1H 200 EMA (x 1H ATR14)",
    "mtf_1h_e200_max_ext_atr": "MTF B1: max trigger extension from 1H 200 EMA (x 1H ATR14)",
    "mtf_adx_min": "MTF: min 1D ADX(14) chop filter (0 = off)",
    "mtf_ema200_filter": "MTF: require 1D EMA50 > EMA200 (LONG) / < EMA200 (SHORT)",
    "mtf_exit_mode": "MTF: Trailing Exit Mode",
    "mtf_scale_out_mode": "MTF: 4H 50% Scale-Out Trigger",
    "mtf_scale_out_profit_only": "MTF: 4H 50% scale-out in profit only",
    "mtf_risk_pct": "MTF: risk per trade (% of wallet, <=5%)",
    "mtf_max_leverage": "MTF: Dynamic Max Leverage Cap (2x-10x, liq-guarded)",
    "mtf_slot_margin_pct": "MTF: target wallet margin per slot (% via 2x-7x lev, 0 = off)",
    "mtf_max_sl_cap_pct": "MTF: Far-SL tightener max SL distance (%, 0 = off)",
    "mtf_structural_reload_enabled": "MTF: Post-Scale-Out 50% Reload (only when 4H SL > blended entry + fees)",
    "mtf_cost_mode": "MTF: Backtest Cost & Funding Model",
    "mtf_sl_atr_buf": "MTF: 4H swing SL buffer (x 4H ATR14)",
    "mtf_ext_atr_cap": "MTF: Rule A max 1D |Close-EMA50|/ATR14 (0 = off)",
    "mtf_sl_cooldown_days": "MTF: Rule B 2-SL same-dir cooldown days (0 = off)",
    "mtf_max_same_dir_slots": "MTF: max same-direction slots (0 = off)",
    "mtf_autotrade_universe": "MTF: AutoTrade Coin Scope",
}
_TUNING_OVERRIDE: contextvars.ContextVar = contextvars.ContextVar("strategy_tuning_override", default=None)


def _clean_tuning(raw: dict | None) -> dict:
    out = {}
    for k, v in (raw or {}).items():
        if k not in STRATEGY_TUNING_DEFAULTS:
            continue
        dv = STRATEGY_TUNING_DEFAULTS[k]
        try:
            if isinstance(dv, bool):
                out[k] = bool(v)
            elif isinstance(dv, float):
                val = max(0.0, float(v))
                if k == "mtf_risk_pct":
                    val = min(5.0, max(0.5, val))
                elif k in ("mtf_adx_min", "mtf_1h_adx_min"):
                    val = min(50.0, max(0.0, val))
                elif k == "mtf_1h_e50_slope_pct":
                    val = min(2.0, max(0.0, val))
                elif k in ("mtf_1h_e200_touch_atr", "mtf_1h_e200_reclaim_atr"):
                    val = min(3.0, max(0.0, val))
                elif k == "mtf_1h_e200_max_ext_atr":
                    val = min(10.0, max(0.1, val))
                elif k == "mtf_sl_atr_buf":
                    val = min(2.0, max(0.0, val))
                elif k == "box_breakout_buf_pct":
                    val = min(5.0, max(0.0, val))
                elif k == "box_risk_pct":
                    val = min(5.0, max(0.0, val))
                elif k in ("box_ext_atr_override", "mtf_ext_atr_cap"):
                    val = min(10.0, max(0.0, val))
                elif k in ("box_broken_vol_mult", "box_sweep_vol_mult", "box_min_tp1_r"):
                    val = min(5.0, max(0.0, val))
                elif k in ("mtf_max_sl_cap_pct", "box_max_sl_cap_pct"):
                    val = min(12.0, max(0.0, val))
                elif k in ("pre_tp1_tier0_r", "pre_tp1_be_r"):
                    val = min(5.0, max(0.0, val))
                elif k == "pre_tp1_tier0_sl_r":
                    val = min(1.0, max(0.10, val))
                elif k == "mtf_slot_margin_pct":
                    val = min(95.0, max(0.0, val))
                elif k == "mtf_max_leverage":
                    val = float(min(10, max(2, int(round(val)))))
                elif k == "box_max_adx_for_fade":
                    val = min(60.0, max(0.0, val))
                elif k == "mtf_sl_cooldown_days":
                    val = min(30.0, max(0.0, val))
                elif k == "mtf_max_same_dir_slots":
                    val = float(min(10, max(0, int(round(val)))))
                out[k] = val
            elif k == "trade_window_utc":
                out[k] = str(v or "").strip() if str(v or "").strip() in TRADE_WINDOW_CHOICES else ""
            elif k == "mtf_entry_engine":
                sv = str(v or "").strip().lower()
                out[k] = sv if sv in MTF_ENTRY_ENGINE_CHOICES else "b1_1h200_e50slope"
            elif k == "mtf_exit_mode":
                sv = str(v or "").strip()
                out[k] = sv if sv in MTF_EXIT_MODE_CHOICES else "split_4h_1d_be"
            elif k == "mtf_scale_out_mode":
                sv = str(v or "").strip().lower()
                out[k] = sv if sv in MTF_SCALE_OUT_MODE_CHOICES else "supertrend_4h"
            elif k == "mtf_cost_mode":
                sv = str(v or "").strip().lower()
                out[k] = sv if sv in MTF_COST_MODE_CHOICES else "realism"
            elif k == "mtf_autotrade_universe":
                sv = str(v or "").strip().lower()
                out[k] = sv if sv in MTF_AUTOTRADE_UNIVERSE_CHOICES else "all_12"
            else:
                out[k] = "D" if str(v).strip().upper().startswith("D") else "W"
        except (TypeError, ValueError):
            continue
    return out


def get_strategy_tuning() -> dict:
    """Effective tuning: backtest override if active, else the live AutoTrade config, else defaults (all off)."""
    tuning = dict(STRATEGY_TUNING_DEFAULTS)
    ov = _TUNING_OVERRIDE.get()
    if ov is not None:
        tuning.update(_clean_tuning(ov))
        return tuning
    try:
        tuning.update(_clean_tuning((eng.get_autotrade_config() or {}).get("strategy_tuning")))
    except Exception:
        pass
    return tuning


@contextmanager
def strategy_tuning_override(tuning: dict | None):
    """Applies `tuning` for the current thread/context only (the live daemon thread is never affected)."""
    token = _TUNING_OVERRIDE.set(dict(tuning or {}))
    try:
        yield
    finally:
        _TUNING_OVERRIDE.reset(token)


def in_trade_window(candle_open_ms: int, window: str | None = None) -> bool:
    """True when the 15m signal candle (open time, UTC) falls inside the opt-in AutoTrade entry window."""
    w = (get_strategy_tuning().get("trade_window_utc") if window is None else window) or ""
    if not w:
        return True
    try:
        lo, hi = (int(x) for x in w.split("-"))
    except ValueError:
        return True
    h = int((int(candle_open_ms) // 3600000) % 24)
    return (lo <= h < hi) if lo < hi else (h >= lo or h < hi)


def _apply_box_tuning(
    direction: str,
    entry: float,
    plan: dict | None,
    sweep_extreme: float,
    swept_level: float,
    atr15: float,
    tuning: dict,
) -> dict | None:
    """Applies opt-in Box filters to a confirmed setup plan (shared by live evaluate_signal & backtest_entry)."""
    if not plan:
        return None
    is_long = str(direction).upper() in ("LONG", "BUY")
    max_depth_mult = float(tuning.get("box_max_sweep_atr15") or 0.0)
    if max_depth_mult > 0 and atr15 > 0 and swept_level > 0 and sweep_extreme > 0:
        depth = (swept_level - sweep_extreme) if is_long else (sweep_extreme - swept_level)
        if depth > max_depth_mult * atr15:
            return None
    out = dict(plan)
    if tuning.get("box_sweep_candle_sl") and sweep_extreme > 0:
        out["stop"] = min(sweep_extreme * 0.999, entry * 0.996) if is_long else max(sweep_extreme * 1.001, entry * 1.004)
        out["sweep_candle_sl"] = True
    max_box_sl_pct = float(tuning.get("box_max_sl_cap_pct", 3.5) or 0.0)
    if max_box_sl_pct > 0 and entry > 0:
        cur_sl = float(out["stop"])
        cur_sl_pct = abs(cur_sl - entry) / entry * 100.0
        if cur_sl_pct > max_box_sl_pct:
            out["stop"] = entry * (1.0 - max_box_sl_pct / 100.0) if is_long else entry * (1.0 + max_box_sl_pct / 100.0)
            out["sl_tightened_cap"] = True
    min_r = float(tuning.get("box_min_tp1_r") or 0.0)
    if min_r > 0:
        sl_d = abs(float(out["stop"]) - entry)
        tp1_d = abs(float(out["tp1"]) - entry)
        tp2_d = abs(float(out.get("tp2", out["tp1"])) - entry)
        req_d = min_r * sl_d
        if sl_d <= 0 or tp2_d < req_d * 0.999:
            return None
        if tp1_d < req_d:
            prom_tp1 = (entry + req_d) if is_long else max(1e-8, entry - req_d)
            out["tp1"] = min(prom_tp1, float(out["tp2"])) if is_long else max(prom_tp1, float(out["tp2"]))
            out["tp1_promoted_min_r"] = True
            out["tp1_label"] = f"50% Book >= {min_r:g}R Floor (-> Profit-Lock SL)"
    return out


def _check_intact_box_sweep_filters(
    direction: str,
    recs_15m: list,
    idx: int,
    swept_prev: bool,
    swept_cur: bool,
    has_two_bar_confirm: bool,
    allow_one_bar_manual: bool,
    levels: dict | None,
    rule_a_override: bool,
    tuning: dict,
    pair: str | None = None,
) -> tuple[bool, str]:
    """
    v46 Institutional Intact-Box Sweep Filter Suite (shared by live evaluate_signal & backtest_entry):
      1. 2-Bar Sweep Confirmation OR High-Conviction 1-Bar SFP Pin-Bar (>=35% rejection wick + verified Wyckoff vol spike).
      2. Wyckoff Capitulation Volume Filter on 15m sweeps (`box_sweep_vol_mult`, default 1.35x 20-bar 15m Vol SMA).
      3. Ranging-Regime Gate (`box_max_adx_for_fade`, default 1D ADX14 <= 22.0 unless Rule A exhaustion override active).
      4. Perpetual Funding-Rate Skew Filter (`box_funding_filter_enabled`, blocks intact fades into crowded > +/-0.03%/8h).
    """
    if idx < 1 or idx >= len(recs_15m):
        return False, "insufficient_bars"
    is_long = str(direction).upper() in ("LONG", "BUY")
    cur = recs_15m[idx]
    prev = recs_15m[idx - 1]
    c_close = float(cur["close"])
    c_open = float(cur.get("open", c_close))
    c_high = float(cur["high"])
    c_low = float(cur["low"])
    c_rng = max(0.0, c_high - c_low)
    rej_wick_frac = (
        ((min(c_open, c_close) - c_low) / c_rng) if is_long else ((c_high - max(c_open, c_close)) / c_rng)
    ) if c_rng > 0 else 0.0
    dir_candle_ok = (c_close > c_open) if is_long else (c_close < c_open)

    win = recs_15m[max(0, idx - 20):idx + 1]
    vols = [float(x.get("volume", 0.0) or 0.0) for x in win if isinstance(x, dict) and "volume" in x]
    has_real_vol = len(vols) >= 5 and max(vols) > 0.0 and float(np.std(vols)) > 1e-9
    prior_vols = vols[:-1] if len(vols) >= 2 else vols
    vol_sma = float(np.mean(prior_vols[-20:])) if prior_vols else 0.0
    cur_vol = float(cur.get("volume", 0.0) or 0.0)
    prev_vol = float(prev.get("volume", 0.0) or 0.0)
    sweep_vm = max(0.0, float(tuning.get("box_sweep_vol_mult", 1.35) or 0.0))

    mode_tag = "2-bar"
    if allow_one_bar_manual:
        if not ((swept_prev or swept_cur) and (has_two_bar_confirm or (dir_candle_ok and rej_wick_frac >= 0.30))):
            return False, "no_manual_sweep_confirm"
        mode_tag = "manual-sfp" if (not swept_prev and swept_cur) else "2-bar"
    else:
        if swept_prev and has_two_bar_confirm:
            if sweep_vm > 0 and has_real_vol and vol_sma > 0:
                if max(cur_vol, prev_vol) < sweep_vm * vol_sma:
                    return False, f"low_sweep_vol ({max(cur_vol, prev_vol):.0f} < {sweep_vm:g}x SMA20 {vol_sma:.0f})"
            mode_tag = "2-bar"
        elif (not swept_prev) and swept_cur and dir_candle_ok and rej_wick_frac >= 0.35:
            sfp_vm = max(1.35, sweep_vm) if sweep_vm > 0 else 1.35
            if not (has_real_vol and vol_sma > 0 and cur_vol >= sfp_vm * vol_sma):
                return False, "one_bar_sfp_requires_verified_vol_spike"
            mode_tag = f"1-bar SFP ({rej_wick_frac * 100:.0f}% wick + {cur_vol / max(vol_sma, 1e-9):.2f}x vol)"
        else:
            return False, "no_sweep_confirm"

    max_adx = max(0.0, float(tuning.get("box_max_adx_for_fade", 22.0) or 0.0))
    adx_1d = float((levels or {}).get("ADX14_1D", 0.0) or 0.0)
    if max_adx > 0 and adx_1d > 0 and (not rule_a_override) and adx_1d > max_adx:
        return False, f"1D ADX {adx_1d:.1f} > {max_adx:g} (trending regime; intact-box fade blocked)"

    if bool(tuning.get("box_funding_filter_enabled", True)):
        fr_val = (levels or {}).get("funding_rate_8h")
        if fr_val is None and pair and hasattr(eng, "fetch_live_funding_rate"):
            c_ts = int(cur.get("timestamp", 0) or 0)
            if c_ts > 0 and abs(int(time.time() * 1000) - c_ts) <= 2 * 3600 * 1000:
                fr_val = eng.fetch_live_funding_rate(pair)
        if fr_val is not None:
            fr_f = float(fr_val)
            if is_long and fr_f > 0.0003:
                return False, f"crowded_long_funding ({fr_f * 100:+.4f}%/8h > +0.03%)"
            if (not is_long) and fr_f < -0.0003:
                return False, f"crowded_short_funding ({fr_f * 100:+.4f}%/8h < -0.03%)"

    return True, mode_tag


def _nearest_box_tp1(
    direction: str,
    entry: float,
    mid: float,
    ema50_15m: float,
    fallback_edge: float,
) -> tuple[float, str]:
    """
    Strategy 1 Rule: Keep TP1 at the Midpoint between `Entry 1` and `TP2` (`(entry + TP2) / 2`)
    or `15m 50 EMA`, whichever is NEARER to `entry` in the profitable direction (requiring at least
    the minimum valid distance so `15m 50 EMA` is never selected when sitting right next to a mid-box entry).
    """
    is_long = direction.upper() in ("LONG", "BUY")
    min_dist = entry * 0.0059
    if is_long:
        tp2_ref = fallback_edge if (fallback_edge > entry * 1.008) else (mid if mid > entry * 1.012 else entry * 1.024)
        tp_mid = (entry + tp2_ref) / 2.0
        mid_lbl = "MID" if (mid > 0 and abs(tp_mid - mid) / max(1e-9, entry) <= 0.002) else "Mid(Entry1,TP2)"
        min_ema_dist = max(entry * 0.008, abs(tp_mid - entry) * 0.50)

        valid_cands = []
        if tp_mid > entry and (tp_mid - entry) >= min_dist:
            valid_cands.append((tp_mid - entry, tp_mid, mid_lbl))
        if ema50_15m > entry and (ema50_15m - entry) >= max(min_dist, min_ema_dist):
            valid_cands.append((ema50_15m - entry, ema50_15m, "15m 50 EMA"))

        if valid_cands:
            _, best_px, best_lbl = min(valid_cands, key=lambda c: c[0])
            return best_px, best_lbl
        if tp_mid > entry:
            return tp_mid, mid_lbl
        if fallback_edge > entry and (fallback_edge - entry) >= min_dist:
            return (entry + fallback_edge) / 2.0, mid_lbl
        return entry * 1.012, mid_lbl
    else:
        tp2_ref = fallback_edge if (0 < fallback_edge < entry * 0.992) else (mid if 0 < mid < entry * 0.988 else entry * 0.976)
        tp_mid = (entry + tp2_ref) / 2.0
        mid_lbl = "MID" if (mid > 0 and abs(tp_mid - mid) / max(1e-9, entry) <= 0.002) else "Mid(Entry1,TP2)"
        min_ema_dist = max(entry * 0.008, abs(entry - tp_mid) * 0.50)

        valid_cands = []
        if 0 < tp_mid < entry and (entry - tp_mid) >= min_dist:
            valid_cands.append((entry - tp_mid, tp_mid, mid_lbl))
        if 0 < ema50_15m < entry and (entry - ema50_15m) >= max(min_dist, min_ema_dist):
            valid_cands.append((entry - ema50_15m, ema50_15m, "15m 50 EMA"))

        if valid_cands:
            _, best_px, best_lbl = min(valid_cands, key=lambda c: c[0])
            return best_px, best_lbl
        if 0 < tp_mid < entry:
            return tp_mid, mid_lbl
        if 0 < fallback_edge < entry and (entry - fallback_edge) >= min_dist:
            return (entry + fallback_edge) / 2.0, mid_lbl
        return entry * 0.988, mid_lbl


def build_two_entry_runner_plan(
    direction: str,
    entry: float,
    sweep_level: float,
    struct_tp1: float,
    struct_tp2: float,
    leverage: int = DEFAULT_LEVERAGE,
    max_tp1_roe: float = MAX_TP_ROE_PCT,
    min_tp1_roe: float = MIN_TP_ROE_PCT,
    enforce_min_tp: bool = True,
    tp1_ref_name: str = "MID",
    include_entry2: bool = False,
) -> dict | None:
    """
    100% Single-Slot Maker Limit Entry + Structural Runner Plan (10x Leverage for Box Strategy):
      - Entry 1 (100% Slot Margin): Confirmed 15m rejection close price (`entry`) placed as Maker Limit.
      - Entry 2 Removed (`entry2_sweep = 0.0` by default): Eliminates doubling into failed breakouts.
      - Emergency Catastrophe SL (`stop_price`): Placed 0.5% beyond the `SH` / `SL` / wick `sweep_level`
        so genuine liquidity sweeps inside `[RH, SH]` / `[SL, RL]` have structural room to reverse.
      - TP1 (Close 50% / Book Early Profit): Nearer of `MID` or `15m 50 EMA` (capped at 2.0% price move),
        ratcheting SL into guaranteed profit (`compute_tp1_profit_lock_sl`).
      - Remaining 50% Structural Runner: Holds with Profit-Locked SL -> Halfway Ratchet to TP1 -> Fixed `TP2`
        (no premature 5m 9 EMA cross choke).
    """
    if entry <= 0:
        return None
    lev = max(1, int(leverage))
    eff_lev = 5.0  # Preserves proven 0.6% min / 2.0% max TP1 structural distance geometry
    is_long = direction.upper() in ("LONG", "BUY")

    struct_tp1_dist = abs(struct_tp1 - entry)
    max_tp1_dist = entry * (max_tp1_roe / 100.0 / eff_lev)
    min_tp1_dist = entry * (min_tp1_roe / 100.0 / eff_lev)

    tp1_dist = min(struct_tp1_dist, max_tp1_dist)
    if enforce_min_tp and tp1_dist < (min_tp1_dist * 0.98):
        return None

    if is_long:
        sweep_anchor = min(sweep_level, entry * 0.992) if (0 < sweep_level < entry) else entry * 0.992
        stop_price = min(sweep_anchor * 0.995, sweep_level * 0.995 if sweep_level > 0 else sweep_anchor * 0.995)
        tp1_price = entry + tp1_dist
        raw_tp2_dist = (struct_tp2 - entry) if struct_tp2 > tp1_price else max(tp1_dist * 2.2, entry * (22.0 / 100.0 / eff_lev))
        tp2_dist = max(raw_tp2_dist, tp1_dist * 1.6)
        tp2_price = entry + tp2_dist
    else:
        sweep_anchor = max(sweep_level, entry * 1.008) if (sweep_level > entry) else entry * 1.008
        stop_price = max(sweep_anchor * 1.005, sweep_level * 1.005 if sweep_level > 0 else sweep_anchor * 1.005)
        tp1_price = entry - tp1_dist
        raw_tp2_dist = (entry - struct_tp2) if (0 < struct_tp2 < tp1_price) else max(tp1_dist * 2.2, entry * (22.0 / 100.0 / eff_lev))
        tp2_dist = max(raw_tp2_dist, tp1_dist * 1.6)
        tp2_price = entry - tp2_dist

    entry2 = sweep_anchor if include_entry2 else 0.0
    avg_entry = ((entry + entry2) / 2.0) if include_entry2 else entry

    tp1_roe = round((tp1_dist / entry) * lev * 100.0, 1)
    tp2_roe = round((tp2_dist / entry) * lev * 100.0, 1)
    tp1_label = (
        f"50% Book ({tp1_roe:.0f}% ROE -> Profit-Lock SL)"
        if tp1_dist < struct_tp1_dist
        else f"50% Book {tp1_ref_name} ({tp1_roe:.1f}% ROE -> Profit-Lock SL)"
    )
    tp2_label = f"50% Structural Runner (Halfway Ratchet -> TP2, ref {tp2_roe:.0f}% ROE)"

    return {
        "entry": entry,
        "entry2_sweep": entry2,
        "avg_entry_2x": avg_entry,
        "stop": stop_price,
        "tp1": tp1_price,
        "tp2": tp2_price,
        "tp1_label": tp1_label,
        "tp2_label": tp2_label,
    }


def build_single_entry_runner_plan(
    direction: str,
    entry: float,
    struct_stop: float,
    struct_tp1: float,
    struct_tp2: float,
    leverage: int = DEFAULT_LEVERAGE,
    max_tp1_roe: float = MAX_TP_ROE_PCT,
    min_tp1_roe: float = MIN_TP_ROE_PCT,
    enforce_min_tp: bool = True,
    tp1_ref_name: str = "50% Retrace",
) -> dict | None:
    """
    Single-Entry Plan (`entry2_sweep = 0.0`) used for Strategy 2 (1-Candle ATR Reversal) and Strategy 3 (9 EMA Retest),
    where Entry 2 scale-in is not used.
    """
    if entry <= 0:
        return None
    lev = max(1, int(leverage))
    eff_lev = 5.0
    is_long = direction.upper() in ("LONG", "BUY")

    struct_tp1_dist = abs(struct_tp1 - entry)
    max_tp1_dist = entry * (max_tp1_roe / 100.0 / eff_lev)
    min_tp1_dist = entry * (min_tp1_roe / 100.0 / eff_lev)

    tp1_dist = min(struct_tp1_dist, max_tp1_dist)
    if enforce_min_tp and tp1_dist < (min_tp1_dist * 0.98):
        return None

    if is_long:
        raw_stop = struct_stop if (0 < struct_stop < entry) else entry * 0.992
        stop_price = max(min(raw_stop, entry * 0.9965), entry * 0.985)
        tp1_price = entry + tp1_dist
        raw_tp2_dist = (struct_tp2 - entry) if struct_tp2 > tp1_price else max(tp1_dist * 2.2, entry * 0.044)
        tp2_dist = max(raw_tp2_dist, tp1_dist * 1.6)
        tp2_price = entry + tp2_dist
    else:
        raw_stop = struct_stop if (struct_stop > entry) else entry * 1.008
        stop_price = min(max(raw_stop, entry * 1.0035), entry * 1.015)
        tp1_price = entry - tp1_dist
        raw_tp2_dist = (entry - struct_tp2) if (0 < struct_tp2 < tp1_price) else max(tp1_dist * 2.2, entry * 0.044)
        tp2_dist = max(raw_tp2_dist, tp1_dist * 1.6)
        tp2_price = entry - tp2_dist

    tp1_roe = round((tp1_dist / entry) * lev * 100.0, 1)
    tp2_roe = round((tp2_dist / entry) * lev * 100.0, 1)
    tp1_label = f"50% Book {tp1_ref_name} ({tp1_roe:.1f}% ROE -> 15m Trail)"
    tp2_label = f"50% Runner (15m Trail + 9 EMA / 20% ATR Exit, ref {tp2_roe:.0f}% ROE)"

    return {
        "entry": entry,
        "entry2_sweep": 0.0,
        "avg_entry_2x": entry,
        "stop": stop_price,
        "tp1": tp1_price,
        "tp2": tp2_price,
        "tp1_label": tp1_label,
        "tp2_label": tp2_label,
    }


def apply_dynamic_roe_tp_sl(
    direction: str,
    entry: float,
    struct_stop: float,
    struct_tp1: float,
    leverage: int = DEFAULT_LEVERAGE,
    max_tp_roe: float = MAX_TP_ROE_PCT,
    max_sl_roe: float = MAX_SL_ROE_PCT,
    min_tp_roe: float = MIN_TP_ROE_PCT,
    enforce_min_tp: bool = True,
    struct_tp2: float = 0.0,
) -> tuple[float, float, str] | None:
    """Backwards-compatible wrapper returning (stop_price, tp1_price, tp1_label)."""
    plan = build_two_entry_runner_plan(
        direction=direction,
        entry=entry,
        sweep_level=struct_stop,
        struct_tp1=struct_tp1,
        struct_tp2=struct_tp2,
        leverage=leverage,
        max_tp1_roe=max_tp_roe,
        min_tp1_roe=min_tp_roe,
        enforce_min_tp=enforce_min_tp,
    )
    if not plan:
        return None
    return plan["stop"], plan["tp1"], plan["tp1_label"]


class Strategy:
    id = "base"
    name = "Base Strategy"
    short = "Base"
    timeframe = "15m"
    description = ""
    daily_warmup_days = 220   # extra daily candles fetched before backtest window for 200 EMA warmup
    tp1_name, tp2_name = "TP1", "TP2"
    uses_live_price = False
    chart_marker_hint = ""

    # ---- live ----
    def compute_levels(self, pair):
        raise NotImplementedError

    def evaluate_signal(
        self,
        pair,
        levels=None,
        margin_inr=100000,
        leverage=DEFAULT_LEVERAGE,
        usd_inr=85.0,
        allow_box_flip: bool = False,
    ):
        raise NotImplementedError

    def plan_setups(self, pair, levels, live_price, margin_inr, leverage, usd_inr) -> dict:
        return {"BUY": None, "SELL": None, "note": ""}

    # ---- generic UI hooks ----
    def chart_lines(self, levels, plan=None) -> list:
        return []

    def chart_markers(self, df, levels, tf) -> list:
        return []

    def metric_badges(self, levels) -> list:
        return []

    def level_rows(self, levels, live_price) -> list:
        return []

    # ---- backtest ----
    def prepare_backtest(self, df, df_daily):
        raise NotImplementedError

    def backtest_has_context(self, candle, ctx) -> bool:
        return True

    def backtest_entry(self, idx, candle, ctx, records):
        raise NotImplementedError

    def _stamp(self, d: dict | None) -> dict | None:
        if d is not None:
            d.setdefault("strategy_id", self.id)
            d.setdefault("strategy_name", self.name)
            if self.id in ("box_theory", "ema50_200") and d.get("signal") in ("LONG", "SHORT") and d.get("pair") and "quality_grade" not in d:
                _attach_signal_quality(self.id, d)
        return d


# ----------------------------------------------------------------------------------------------
# Strategy 1: Box Theory + 50/200 EMA Trend, 15m Rejection & Broken-Box Invalidation Guard
# ----------------------------------------------------------------------------------------------
def compute_broken_box_trail_sl(
    is_long: bool,
    entry: float,
    initial_sl: float,
    cur_sl: float,
    px: float,
    fee_be_pct: float = 0.0025,
) -> tuple[float, int]:
    """
    v40 Monotonic Step-Trail for Broken-Box Single-TP trades (`BOX_SINGLE_TP_ONLY`):
      - < +1.0R favorable move  -> no change (stage 0)
      - >= +1.0R favorable move -> Fee-Protected BE (`entry * (1 +/- fee_be_pct)`, stage 1)
      - >= +1.5R favorable move -> lock `+0.5R` (min BE, stage 2)
      - >= +2.0R favorable move -> lock `+1.0R` (min BE, stage 3)
    Never loosens an existing stop loss. Returns `(new_sl, stage)`.
    """
    e = float(entry or 0.0)
    isl = float(initial_sl or 0.0)
    csl = float(cur_sl or 0.0)
    p = float(px or 0.0)
    if e <= 0 or isl <= 0 or p <= 0:
        return csl, 0
    r_dist = abs(e - isl)
    if r_dist <= 1e-12:
        return csl, 0
    fav_r = ((p - e) / r_dist) if is_long else ((e - p) / r_dist)
    be_px = e * (1.0 + fee_be_pct) if is_long else max(1e-12, e * (1.0 - fee_be_pct))
    if fav_r >= 2.0:
        cand = max(be_px, e + 1.0 * r_dist) if is_long else min(be_px, max(1e-12, e - 1.0 * r_dist))
        stage = 3
    elif fav_r >= 1.5:
        cand = max(be_px, e + 0.5 * r_dist) if is_long else min(be_px, max(1e-12, e - 0.5 * r_dist))
        stage = 2
    elif fav_r >= 1.0:
        cand = be_px
        stage = 1
    else:
        return csl, 0
    cand = eng.round_asset_price(cand, e)
    if is_long:
        if csl > 0 and cand <= csl:
            return csl, 0
        return cand, stage
    if csl > 0 and cand >= csl:
        return csl, 0
    return cand, stage


def _check_30m_box_breakout(
    recs_30m: list,
    sh: float,
    sl: float,
    lookback: int = 8,
    buffer_pct: float = 0.0,
    vol_mult: float = 0.0,
) -> tuple[bool, bool, int, int]:
    """
    Rule 2 (v39/v40/v42 Box Sweep Broken-Box Rule):
    Two consecutive closed 30m candles closing beyond SH*(1+buffer_pct%) (upper broken)
    or SL*(1-buffer_pct%) (lower broken) qualifies a box as broken.
    When `vol_mult > 0` and `"volume"` is present (with >= 5 bars), the confirming breakout bar's
    volume must also be >= `vol_mult * mean(last 20 30m volumes)` (Wyckoff volume filter).
    Returns `(sh_broken_30m, sl_broken_30m, consec_above_sh, consec_below_sl)`.
    """
    all_recs = list(recs_30m or [])
    window = all_recs[-max(2, int(lookback)):]
    buf = max(0.0, float(buffer_pct or 0.0)) / 100.0
    up_thresh = sh * (1.0 + buf) if sh > 0 else 0.0
    dn_thresh = sl * (1.0 - buf) if sl > 0 else 0.0

    def _max_consec_with_vol(seq, pred):
        best = run = 0
        best_vol = 0.0
        for x in seq:
            if pred(x):
                run += 1
                if run >= best:
                    best = run
                    best_vol = float(x.get("volume", 0.0) or 0.0)
            else:
                run = 0
        return best, best_vol

    c_up, up_vol = _max_consec_with_vol(window, lambda x: up_thresh > 0 and float(x["close"]) > up_thresh)
    c_dn, dn_vol = _max_consec_with_vol(window, lambda x: dn_thresh > 0 and float(x["close"]) < dn_thresh)
    vm = max(0.0, float(vol_mult or 0.0))
    has_vol_data = vm > 0 and len(all_recs) >= 5 and any("volume" in x for x in all_recs[-20:])
    if has_vol_data:
        _vols = [float(x.get("volume", 0.0) or 0.0) for x in all_recs[-20:]]
        _v_avg = float(np.mean(_vols)) if _vols else 0.0
        if _v_avg > 0:
            up_ok = (up_thresh > 0 and c_up >= 2 and up_vol >= vm * _v_avg)
            dn_ok = (dn_thresh > 0 and c_dn >= 2 and dn_vol >= vm * _v_avg)
            return bool(up_ok), bool(dn_ok), int(c_up), int(c_dn)
    return bool(up_thresh > 0 and c_up >= 2), bool(dn_thresh > 0 and c_dn >= 2), int(c_up), int(c_dn)


def _check_box_breakout_state(
    recs_15m: list,
    idx: int,
    rh: float,
    rl: float,
    sh: float,
    sl: float,
    ema50_15m: float,
    lookback: int = 16,
    recs_30m: list | None = None,
    levels: dict | None = None,
    breakout_buf_pct: float | None = None,
) -> dict:
    """
    Inspects closed candles to detect broken-box state:
      - When `recs_30m` is provided (live v39 Box Sweep AutoTrade & UI):
        STRICTLY Rule 2 — box is broken ONLY when >= 2 consecutive closed 30m candles close
        above `SH` (upper broken / SHIFTED_UP) or below `SL` (lower broken / SHIFTED_DOWN).
        RH/RL acceptance, 0.8% extension, and EMA9/50 alignment are NOT used.
      - When `recs_30m is None` (legacy 15m-only unit test callers): retains prior 15m fallback.
    """
    cur = recs_15m[idx]
    prev = recs_15m[idx - 1] if idx >= 1 else cur
    prior = recs_15m[max(0, idx - lookback):idx]

    c_open = float(cur.get("open", cur["close"]))
    c_high = float(cur["high"])
    c_low = float(cur["low"])
    c_close = float(cur["close"])
    p_open = float(prev.get("open", prev["close"]))
    p_high = float(prev["high"])
    p_low = float(prev["low"])
    p_close = float(prev["close"])
    ema9_15m = float(cur.get("EMA9", c_close) or c_close)

    max_prior_high = max((float(x["high"]) for x in prior), default=c_high)
    min_prior_low = min((float(x["low"]) for x in prior), default=c_low)
    closes_above_sh = sum(1 for x in prior if sh > 0 and float(x["close"]) > sh)
    closes_below_sl = sum(1 for x in prior if sl > 0 and float(x["close"]) < sl)

    # Daemon v33 AutoTrade broken-box rule (outer SH/SL only, with >=0.8% extension & 15m EMA9/50 alignment)
    upper_box_broken = bool(
        sh > 0
        and closes_above_sh >= 3
        and max_prior_high >= sh * 1.008
        and ema9_15m > ema50_15m
    )
    lower_box_broken = bool(
        sl > 0
        and closes_below_sl >= 3
        and min_prior_low <= sl * 0.992
        and ema9_15m < ema50_15m
    )

    def _max_consec(seq, pred):
        best = run = 0
        for x in seq:
            if pred(x):
                run += 1
                if run > best:
                    best = run
            else:
                run = 0
        return best

    consec_above_sh = _max_consec(prior, lambda x: sh > 0 and float(x["close"]) > sh)
    consec_below_sl = _max_consec(prior, lambda x: sl > 0 and float(x["close"]) < sl)
    consec_above_rh = _max_consec(prior, lambda x: rh > 0 and float(x["close"]) > rh)
    consec_below_rl = _max_consec(prior, lambda x: rl > 0 and float(x["close"]) < rl)
    recent8 = prior[-8:] if len(prior) >= 8 else prior
    above_rh_8 = sum(1 for x in recent8 if rh > 0 and float(x["close"]) > rh)
    below_rl_8 = sum(1 for x in recent8 if rl > 0 and float(x["close"]) < rl)

    use_strict_30m = recs_30m is not None
    consec_30m_up, consec_30m_dn = 0, 0
    _eff_buf_pct = 0.0
    if use_strict_30m:
        _t_brk = get_strategy_tuning()
        _eff_buf_pct = float(
            _t_brk.get("box_breakout_buf_pct", 0.30)
            if breakout_buf_pct is None
            else breakout_buf_pct
        )
        _eff_buf_pct = max(0.0, _eff_buf_pct)
        _eff_vol_m = max(0.0, float(_t_brk.get("box_broken_vol_mult", 1.25) or 0.0))
        sh_broken, sl_broken, consec_30m_up, consec_30m_dn = _check_30m_box_breakout(
            recs_30m, sh, sl, lookback=8, buffer_pct=_eff_buf_pct, vol_mult=_eff_vol_m
        )
        upper_box_broken = sh_broken
        lower_box_broken = sl_broken
        rh_accepted = False
        rl_accepted = False
        manual_upper_broken = sh_broken
        manual_lower_broken = sl_broken
    else:
        sh_broken = bool(sh > 0 and (consec_above_sh >= 2 or closes_above_sh >= 3))
        sl_broken = bool(sl > 0 and (consec_below_sl >= 2 or closes_below_sl >= 3))
        rh_accepted = bool(rh > 0 and (consec_above_rh >= 4 or above_rh_8 >= 6))
        rl_accepted = bool(rl > 0 and (consec_below_rl >= 4 or below_rl_8 >= 6))
        manual_upper_broken = bool(sh_broken or rh_accepted)
        manual_lower_broken = bool(sl_broken or rl_accepted)

    # Hybrid Reconfigured Box Levels (Polarity Zone Flip + 30d Next Sweep/Rejection Single TP)
    reconfig = None
    if rh > 0 and rl > 0 and rh > rl:
        box_h = max(rh - rl, rh * 0.020)
        up_band = min(max((sh - rh) if sh > rh else rh * 0.012, rh * 0.008), rh * 0.020)
        dn_band = min(max((rl - sl) if rl > sl > 0 else rl * 0.012, rl * 0.008), rl * 0.020)
        _next_sh_lvl = float((levels or {}).get("NEXT_SH_30D", 0.0) or 0.0)
        _next_sl_lvl = float((levels or {}).get("NEXT_SL_30D", 0.0) or 0.0)
        if manual_upper_broken and not manual_lower_broken:
            new_rl = sh if sh_broken else rh
            new_sl = rh if sh_broken else max(rl, rh - up_band)
            new_rh = _next_sh_lvl if (use_strict_30m and _next_sh_lvl > sh) else (new_rl + box_h)
            new_mid = (new_rl + new_rh) / 2.0
            new_sh = new_rh + up_band
            reconfig = {
                "state": "SHIFTED_UP",
                "trigger": (f"2x 30m Closes > SH +{_eff_buf_pct:g}% ({consec_30m_up} bars)" if _eff_buf_pct > 0 else f"2x 30m Closes > SH ({consec_30m_up} bars)") if use_strict_30m else ("SH Broken" if sh_broken else f"RH Accepted ({max(consec_above_rh, above_rh_8)} bars > RH)"),
                "RL": eng.round_asset_price(new_rl, rh),
                "SL": eng.round_asset_price(new_sl, rh),
                "MID": eng.round_asset_price(new_mid, rh),
                "RH": eng.round_asset_price(new_rh, rh),
                "SH": eng.round_asset_price(new_sh, rh),
                "old_RH": rh,
                "old_SH": sh,
                "pre_shift_RH": rh,
                "pre_shift_SL_stop": eng.round_asset_price(rh * 0.995, rh),
                "single_tp_30d": eng.round_asset_price(_next_sh_lvl if _next_sh_lvl > sh else (sh + box_h), rh),
                "strict_30m": use_strict_30m,
            }
        elif manual_lower_broken and not manual_upper_broken:
            new_rh = sl if sl_broken else rl
            new_sh = rl if sl_broken else min(rh, rl + dn_band)
            new_rl = _next_sl_lvl if (use_strict_30m and 0 < _next_sl_lvl < sl) else max(new_rh * 0.50, new_rh - box_h)
            new_mid = (new_rl + new_rh) / 2.0
            new_sl = max(new_rl * 0.50, new_rl - dn_band)
            reconfig = {
                "state": "SHIFTED_DOWN",
                "trigger": (f"2x 30m Closes < SL -{_eff_buf_pct:g}% ({consec_30m_dn} bars)" if _eff_buf_pct > 0 else f"2x 30m Closes < SL ({consec_30m_dn} bars)") if use_strict_30m else ("SL Broken" if sl_broken else f"RL Accepted ({max(consec_below_rl, below_rl_8)} bars < RL)"),
                "RL": eng.round_asset_price(new_rl, rl),
                "SL": eng.round_asset_price(new_sl, rl),
                "MID": eng.round_asset_price(new_mid, rl),
                "RH": eng.round_asset_price(new_rh, rl),
                "SH": eng.round_asset_price(new_sh, rl),
                "old_RL": rl,
                "old_SL": sl,
                "pre_shift_RL": rl,
                "pre_shift_SL_stop": eng.round_asset_price(rl * 1.005, rl),
                "single_tp_30d": eng.round_asset_price(_next_sl_lvl if (0 < _next_sl_lvl < sl) else max(sl * 0.50, sl - box_h), rl),
                "strict_30m": use_strict_30m,
            }

    # Exact v23 Setup 0: Box Breakout & Retest Continuation (Manual Only — NEVER AutoTraded)
    c_range = c_high - c_low
    lower_wick = min(c_open, c_close) - c_low
    upper_wick = c_high - max(c_open, c_close)
    has_bull_confirm_v23 = (c_close > c_open and c_close > p_close) or (
        c_close > c_open and c_range > 0 and (lower_wick / c_range) >= 0.30
    )
    has_bear_confirm_v23 = (c_close < c_open and c_close < p_close) or (
        c_close < c_open and c_range > 0 and (upper_wick / c_range) >= 0.30
    )
    prior6 = recs_15m[max(0, idx - 6):idx]
    max_prior6_high = max((float(x["high"]) for x in prior6), default=c_high)
    min_prior6_low = min((float(x["low"]) for x in prior6), default=c_low)
    closes_below_sh_6 = sum(1 for x in prior6 if sh > 0 and float(x["close"]) < sh)
    closes_above_sl_6 = sum(1 for x in prior6 if sl > 0 and float(x["close"]) > sl)

    retest_low = min(c_low, p_low)
    pullback_tested_rh_sh = (
        rh > 0
        and sh > 0
        and retest_low >= rh * 0.998
        and retest_low <= sh * 1.002
        and c_close >= sh
        and p_close >= rh * 0.998
    )
    pullback_step = (p_close <= p_open) or (p_low <= sh * 1.002) or (c_low <= sh * 1.002)
    bull_breakout_retest = bool(
        upper_box_broken
        and max_prior6_high >= sh * 1.008
        and closes_below_sh_6 <= 1
        and c_close >= ema50_15m
        and c_close >= ema9_15m * 0.9985
        and c_close <= sh * 1.006
        and c_close <= max_prior6_high * 0.992
        and pullback_tested_rh_sh
        and pullback_step
        and has_bull_confirm_v23
    )

    retest_high = max(c_high, p_high)
    pullback_tested_rl_sl = (
        rl > 0
        and sl > 0
        and retest_high <= rl * 1.002
        and retest_high >= sl * 0.998
        and c_close <= sl
        and p_close <= rl * 1.002
    )
    pullback_step_s = (p_close >= p_open) or (p_high >= sl * 0.998) or (c_high >= sl * 0.998)
    bear_breakdown_retest = bool(
        lower_box_broken
        and min_prior6_low <= sl * 0.992
        and closes_above_sl_6 <= 1
        and c_close <= ema50_15m
        and c_close <= ema9_15m * 1.0015
        and c_close >= sl * 0.994
        and c_close >= min_prior6_low * 1.008
        and pullback_tested_rl_sl
        and pullback_step_s
        and has_bear_confirm_v23
    )

    return {
        "upper_box_broken": upper_box_broken,
        "lower_box_broken": lower_box_broken,
        "sh_broken": sh_broken,
        "sl_broken": sl_broken,
        "rh_accepted": rh_accepted,
        "rl_accepted": rl_accepted,
        "reconfig": reconfig,
        "bull_breakout_retest": bull_breakout_retest,
        "bear_breakdown_retest": bear_breakdown_retest,
        "max_prior_high": max_prior_high,
        "min_prior_low": min_prior_low,
        "retest_low": retest_low,
        "retest_high": retest_high,
        "consec_30m_above_sh": consec_30m_up,
        "consec_30m_below_sl": consec_30m_dn,
        "strict_30m": use_strict_30m,
    }


def get_live_shifted_box_state(pair: str, levels: dict | None = None) -> dict:
    """
    Canonical live broken-box / shifted-box state for Chart & Levels, Execute, and Signals tabs.
    Uses strictly two consecutive closed 30m candles beyond SH / SL (Rule 2, v39).
    """
    lv = levels or eng.calculate_daily_box_levels(pair)
    if not lv:
        return {"upper_box_broken": False, "lower_box_broken": False, "reconfig": None}
    try:
        df_15m = _closed_15m(pair, 40)
        if df_15m is None or df_15m.empty or len(df_15m) < 3:
            return {"upper_box_broken": False, "lower_box_broken": False, "reconfig": None}
        df_30m = _closed_30m(pair, 24, fallback_df_15m=df_15m)
        recs = df_15m.to_dict("records")
        recs_30m = df_30m.to_dict("records") if (df_30m is not None and not df_30m.empty) else []
        ema50_15m = float(recs[-1].get("EMA50", lv.get("MID", 0.0)) or lv.get("MID", 0.0))
        return _check_box_breakout_state(
            recs, len(recs) - 1,
            float(lv["RH"]), float(lv["RL"]), float(lv["SH"]), float(lv["SL"]),
            ema50_15m,
            recs_30m=recs_30m,
            levels=lv,
        )
    except Exception:
        return {"upper_box_broken": False, "lower_box_broken": False, "reconfig": None}


def _detect_box_flip_entry(
    reconfig: dict | None,
    c_open: float,
    c_high: float,
    c_low: float,
    c_close: float,
    p_high: float,
    p_low: float,
    p_close: float,
    ema50_15m: float,
    ref_px: float,
    leverage: int = DEFAULT_LEVERAGE,
) -> dict | None:
    """Box break continuation: retest of the flipped polarity zone (shared by live evaluate_signal & backtest).
      - SHIFTED_UP:   old RH/SH -> new support [New SL, New RL]; 15m bullish bounce -> LONG to shifted RH.
      - SHIFTED_DOWN: old RL/SL -> new resistance [New RH, New SH]; 15m bearish rejection -> SHORT to shifted RL.
    """
    if not isinstance(reconfig, dict):
        return None
    st_ = reconfig.get("state")
    r_rl, r_sl, r_mid = float(reconfig["RL"]), float(reconfig["SL"]), float(reconfig["MID"])
    r_rh, r_sh = float(reconfig["RH"]), float(reconfig["SH"])
    if st_ == "SHIFTED_UP":
        touched = (p_low <= r_rl * 1.003 or c_low <= r_rl * 1.003) and min(p_low, c_low) >= r_sl * 0.992
        held = (c_close > r_rl * 0.999) and (c_close > c_open) and (c_close > p_close)
        if not (touched and held):
            return None
        entry = eng.round_asset_price(c_close, ref_px)
        scale_in_lvl = min(r_sl, p_low, c_low, entry * 0.992)
        struct_tp1, tp1_ref = _nearest_box_tp1("LONG", entry, r_mid, ema50_15m, r_rh)
        struct_tp2 = r_rh if entry < r_rh * 0.988 else r_sh
        plan = build_two_entry_runner_plan("LONG", entry, scale_in_lvl, struct_tp1, struct_tp2, leverage, tp1_ref_name=tp1_ref)
        if not plan:
            return None
        stop, tp1, tp2 = (eng.round_asset_price(plan[k], ref_px) for k in ("stop", "tp1", "tp2"))
        if not (stop < entry < tp1 <= tp2):
            return None
        return {"direction": "LONG", "entry": entry, "stop": stop, "tp1": tp1, "tp2": tp2,
                "tp1_label": plan["tp1_label"], "tp2_label": plan["tp2_label"], "r_rl": r_rl, "r_sl": r_sl}
    if st_ == "SHIFTED_DOWN":
        touched = (p_high >= r_rh * 0.997 or c_high >= r_rh * 0.997) and max(p_high, c_high) <= r_sh * 1.008
        held = (c_close < r_rh * 1.001) and (c_close < c_open) and (c_close < p_close)
        if not (touched and held):
            return None
        entry = eng.round_asset_price(c_close, ref_px)
        scale_in_lvl = max(r_sh, p_high, c_high, entry * 1.008)
        struct_tp1, tp1_ref = _nearest_box_tp1("SHORT", entry, r_mid, ema50_15m, r_rl)
        struct_tp2 = r_rl if entry > r_rl * 1.012 else r_sl
        plan = build_two_entry_runner_plan("SHORT", entry, scale_in_lvl, struct_tp1, struct_tp2, leverage, tp1_ref_name=tp1_ref)
        if not plan:
            return None
        stop, tp1, tp2 = (eng.round_asset_price(plan[k], ref_px) for k in ("stop", "tp1", "tp2"))
        if not (stop > entry > tp1 >= tp2 > 0):
            return None
        return {"direction": "SHORT", "entry": entry, "stop": stop, "tp1": tp1, "tp2": tp2,
                "tp1_label": plan["tp1_label"], "tp2_label": plan["tp2_label"], "r_rh": r_rh, "r_sh": r_sh}
    return None


class BoxTheorySweep(Strategy):
    id = "box_theory"
    name = "Box Theory Sweep"
    short = "Box"
    timeframe = "Daily 50/200 EMA Bias -> Strictly 15m Zone or 50 EMA Rejection"
    description = (
        "Daily 50 EMA & 200 EMA trend-filtered Box strategy using strictly 15m candle confirmation "
        "and 100% Single-Slot Maker Limit sizing (Entry 2 removed): "
        "(A/C) Sweeps RH/SH (Short) or RL/SL (Long) and closes back inside on 15m candle; "
        "(B/D) Touches Daily 50 EMA and rejects on 15m candle (no 65% box-zone restriction). "
        "TP1 books 50% at Box Midpoint (MID) or 15m 50 EMA (whichever is nearer) and locks SL into profit; "
        "remaining 50% runner holds with Halfway-to-TP2 SL Ratchet toward full TP2 (no 5m 9 EMA cross choke)."
    )
    daily_warmup_days = 1000  # match live 1000-candle Daily EMA200
    tp1_name, tp2_name = "TP1 (50% Book Nearer of MID / 15m 50 EMA)", "50% Structural Runner (Profit-Lock SL -> Halfway Ratchet -> TP2)"
    uses_live_price = True

    def compute_levels(self, pair):
        return eng.calculate_daily_box_levels(pair)

    @staticmethod
    def _reason(sig: dict) -> str:
        return sig.get("trigger_reason", "")

    def evaluate_signal(
        self,
        pair,
        levels=None,
        margin_inr=100000,
        leverage=DEFAULT_LEVERAGE,
        usd_inr=85.0,
        allow_box_flip: bool = False,
    ):
        levels = levels or self.compute_levels(pair)
        if not levels:
            return None
        df_15m = _closed_15m(pair, 200)
        if df_15m.empty or len(df_15m) < 3:
            return None

        rh, rl = float(levels["RH"]), float(levels["RL"])
        sh, sl = float(levels["SH"]), float(levels["SL"])
        mid = float(levels["MID"])
        daily_ema50 = float(levels.get("EMA50", rh))
        daily_ema200 = float(levels.get("EMA200", rh))
        daily_close = float(levels.get("daily_close", mid))
        raw_trend_bias = levels.get("trend_bias") or classify_daily_ema_bias(daily_close, daily_ema50, daily_ema200)
        trend_bias = raw_trend_bias
        tuning = get_strategy_tuning()
        _ext_1d_atr = float(levels.get("EXT_1D_ATR", 0.0) or 0.0)
        if _ext_1d_atr == 0.0:
            _atr_1d_lv = float(levels.get("ATR14_1D") or levels.get("ATR") or 0.0)
            if _atr_1d_lv > 0:
                _ext_1d_atr = (daily_close - daily_ema50) / _atr_1d_lv
        _box_ext_cap = float(tuning.get("box_ext_atr_override", 2.5) or 0.0)
        _rule_a_box_override = False
        if _box_ext_cap > 0 and _ext_1d_atr != 0.0:
            if raw_trend_bias == "BEARISH" and _ext_1d_atr < -_box_ext_cap:
                trend_bias = "NEUTRAL"
                _rule_a_box_override = True
            elif raw_trend_bias == "BULLISH" and _ext_1d_atr > _box_ext_cap:
                trend_bias = "NEUTRAL"
                _rule_a_box_override = True

        session = eng.get_current_session_info(datetime.now(IST))

        recs_15m = df_15m.to_dict("records")
        c15 = recs_15m[-1]
        prev_c15 = recs_15m[-2]

        c15_close = float(c15["close"])
        c15_open = float(c15.get("open", c15_close))
        c15_high = float(c15["high"])
        c15_low = float(c15["low"])
        c15_range = c15_high - c15_low
        prev_c15_high = float(prev_c15["high"])
        prev_c15_low = float(prev_c15["low"])
        prev_c15_close = float(prev_c15["close"])
        ema50_15m = float(c15.get("EMA50", mid))
        atr15 = float(c15.get("ATR14", 0.0) or 0.0)

        candle_time = datetime.fromtimestamp(c15["timestamp"] / 1000, tz=IST).strftime("%H:%M IST")
        near_tp1, near_tp1_lbl = _nearest_box_tp1(
            "SHORT" if trend_bias == "BEARISH" else "LONG",
            c15_close, mid, ema50_15m,
            rl if trend_bias == "BEARISH" else rh,
        )

        out = {
            "timestamp": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            "candle_evaluated": f"Daily {trend_bias} Bias | 15m confirmation ({candle_time}) [{session['emoji']} {session['name']}]",
            "session": session, "session_name": f"{session['emoji']} {session['name']}",
            "is_prime_session": session["is_prime"], "is_us_open_candle": session["session_id"] == "NEW_YORK",
            "pair": pair, "levels": levels, "candle_ts": int(c15["timestamp"]),
            "signal": "NEUTRAL", "signal_kind": None, "trigger_zone": None, "trigger_reason": "",
            "setup": f"WAIT / NO TRADE (Daily Bias: {trend_bias} | 50 EMA: ${daily_ema50:,.2f}, 200 EMA: ${daily_ema200:,.2f})",
            "entry": c15_close, "stop_loss": 0.0, "tp1": near_tp1, "tp2": rl if trend_bias == "BEARISH" else rh,
        }
        out.update(position_metrics(pair, c15_close, 0.0, near_tp1, out["tp2"], margin_inr, leverage, usd_inr))

        if _rule_a_box_override:
            bias_label = f"Daily {raw_trend_bias.title()} Exhausted ({_ext_1d_atr:+.2f}x 1D ATR -> Rule A NEUTRAL)"
        else:
            bias_label = (
                f"Daily Bearish (<50 EMA ${daily_ema50:,.2f} & <200 EMA ${daily_ema200:,.2f})" if trend_bias == "BEARISH"
                else (
                    f"Daily Bullish (>50 EMA ${daily_ema50:,.2f} & >200 EMA ${daily_ema200:,.2f})" if trend_bias == "BULLISH"
                    else f"Daily Range (Between 50 EMA ${daily_ema50:,.2f} & 200 EMA ${daily_ema200:,.2f})"
                )
            )
        out["daily_trend_summary"] = bias_label
        out["raw_trend_bias"] = raw_trend_bias
        out["ext_1d_atr"] = round(_ext_1d_atr, 4)
        out["rule_a_bias_override"] = _rule_a_box_override

        df_30m = _closed_30m(pair, 24, fallback_df_15m=df_15m)
        recs_30m = df_30m.to_dict("records") if (df_30m is not None and not df_30m.empty) else []
        brk_state = _check_box_breakout_state(
            recs_15m, len(recs_15m) - 1, rh, rl, sh, sl, ema50_15m,
            recs_30m=recs_30m,
            levels=levels,
        )
        upper_box_broken = brk_state["upper_box_broken"]
        lower_box_broken = brk_state["lower_box_broken"]
        out["box_breakout_state"] = brk_state
        out["shifted_box"] = brk_state.get("reconfig")

        upper_wick_15m = c15_high - max(c15_open, c15_close)
        lower_wick_15m = min(c15_open, c15_close) - c15_low
        has_bear_confirm_15m = (c15_close < c15_open and c15_close < prev_c15_close) or (
            c15_close < c15_open and c15_range > 0 and (upper_wick_15m / c15_range) >= 0.30
        )
        has_bull_confirm_15m = (c15_close > c15_open and c15_close > prev_c15_close) or (
            c15_close > c15_open and c15_range > 0 and (lower_wick_15m / c15_range) >= 0.30
        )

        # ------------------------------------------------------------------
        # 0. v39 BROKEN-BOX EXECUTION (RULES 2 & 3 — AUTOTRADE ENABLED):
        #    Triggered STRICTLY when >= 2 consecutive closed 30m candles close beyond SH or SL.
        #      - Upper broken (> SH): New Buy Zone = [old_RH, old_SH]. On 15m bullish confirmation,
        #        enter LONG with:
        #          * Stop Loss = 0.5% below pre-shift RH (`old_RH * 0.995`)
        #          * Single 100% TP = Next 30-day sweep/rejection high above SH (`NEXT_SH_30D`)
        #      - Lower broken (< SL): New Sell Zone = [old_SL, old_RL]. On 15m bearish confirmation,
        #        enter SHORT with:
        #          * Stop Loss = 0.5% above pre-shift RL (`old_RL * 1.005`)
        #          * Single 100% TP = Next 30-day sweep/rejection low below SL (`NEXT_SL_30D`)
        # ------------------------------------------------------------------
        box_h_brk = max(rh - rl, rh * 0.015)
        respect_brk_bias = bool(tuning.get("box_broken_respect_daily_bias", True))
        _brk_long_bias_ok = (not respect_brk_bias) or (trend_bias in ("BULLISH", "NEUTRAL"))
        _brk_short_bias_ok = (not respect_brk_bias) or (trend_bias in ("BEARISH", "NEUTRAL"))
        if upper_box_broken and not lower_box_broken and _brk_long_bias_ok:
            new_rl = sh
            new_sl = rh
            retested_new_buy = (
                (prev_c15_low <= new_rl or c15_low <= new_rl)
                and min(prev_c15_low, c15_low) >= new_sl * 0.995
                and c15_close > new_rl
            )
            if retested_new_buy and has_bull_confirm_15m:
                entry = eng.round_asset_price(c15_close, rh)
                raw_stop_b = rh * 0.995
                _bx_sl_cap = float(tuning.get("box_max_sl_cap_pct", 3.5) or 0.0)
                if _bx_sl_cap > 0 and entry > 0 and ((entry - raw_stop_b) / entry * 100.0) > _bx_sl_cap:
                    raw_stop_b = entry * (1.0 - _bx_sl_cap / 100.0)
                stop = eng.round_asset_price(raw_stop_b, rh)
                raw_next_tp = float(levels.get("NEXT_SH_30D", 0.0) or 0.0)
                if raw_next_tp <= entry * 1.006:
                    raw_next_tp = max(sh + box_h_brk, entry * 1.012)
                single_tp = eng.round_asset_price(raw_next_tp, rh)
                if stop < entry < single_tp:
                    reason = (
                        f"Broken Box (2x 30m Close > SH ${sh:,.4f}) | New Buy Zone [${new_sl:,.4f}–${new_rl:,.4f}] "
                        f"15m confirmation | Pre-Shift RH -0.5% SL ${stop:,.4f} | Single 30d TP ${single_tp:,.4f}"
                    )
                    out.update({
                        "signal": "LONG", "signal_kind": "BROKEN_BOX_RETEST",
                        "single_tp_only": True, "is_box_flip": False, "manual_only": False,
                        "near_sr_level": new_rl,
                        "trigger_zone": f"Shifted Buy Zone (New RL ${new_rl:,.4f} / Pre-Shift RH ${new_sl:,.4f})",
                        "trigger_reason": reason,
                        "setup": f"BUY (Broken Box Long): New Buy Zone Confirmation -> Single 30d TP ({session['name']})",
                        "entry": entry, "entry2_sweep": 0.0, "stop_loss": stop, "tp1": single_tp, "tp2": single_tp,
                        "candle_ts": int(c15["timestamp"]),
                    })
                    out.update(position_metrics(pair, entry, stop, single_tp, single_tp, margin_inr, leverage, usd_inr, entry2_sweep=0.0))
                    return self._stamp(out)

        if lower_box_broken and not upper_box_broken and _brk_short_bias_ok:
            new_rh = sl
            new_sh = rl
            retested_new_sell = (
                (prev_c15_high >= new_rh or c15_high >= new_rh)
                and max(prev_c15_high, c15_high) <= new_sh * 1.005
                and c15_close < new_rh
            )
            if retested_new_sell and has_bear_confirm_15m:
                entry = eng.round_asset_price(c15_close, rl)
                raw_stop_b = rl * 1.005
                _bx_sl_cap = float(tuning.get("box_max_sl_cap_pct", 3.5) or 0.0)
                if _bx_sl_cap > 0 and entry > 0 and ((raw_stop_b - entry) / entry * 100.0) > _bx_sl_cap:
                    raw_stop_b = entry * (1.0 + _bx_sl_cap / 100.0)
                stop = eng.round_asset_price(raw_stop_b, rl)
                raw_next_tp = float(levels.get("NEXT_SL_30D", 0.0) or 0.0)
                if raw_next_tp <= 0 or raw_next_tp >= entry * 0.994:
                    raw_next_tp = max(sl * 0.50, min(sl - box_h_brk, entry * 0.988))
                single_tp = eng.round_asset_price(raw_next_tp, rl)
                if stop > entry > single_tp > 0:
                    reason = (
                        f"Broken Box (2x 30m Close < SL ${sl:,.4f}) | New Sell Zone [${new_rh:,.4f}–${new_sh:,.4f}] "
                        f"15m confirmation | Pre-Shift RL +0.5% SL ${stop:,.4f} | Single 30d TP ${single_tp:,.4f}"
                    )
                    out.update({
                        "signal": "SHORT", "signal_kind": "BROKEN_BOX_RETEST",
                        "single_tp_only": True, "is_box_flip": False, "manual_only": False,
                        "trigger_zone": f"Shifted Sell Zone (New RH ${new_rh:,.4f} / Pre-Shift RL ${new_sh:,.4f})",
                        "trigger_reason": reason,
                        "setup": f"SELL (Broken Box Short): New Sell Zone Confirmation -> Single 30d TP ({session['name']})",
                        "entry": entry, "entry2_sweep": 0.0, "stop_loss": stop, "tp1": single_tp, "tp2": single_tp,
                        "candle_ts": int(c15["timestamp"]),
                    })
                    out.update(position_metrics(pair, entry, stop, single_tp, single_tp, margin_inr, leverage, usd_inr, entry2_sweep=0.0))
                    return self._stamp(out)

        # ------------------------------------------------------------------
        # 1. INTACT-BOX SHORT SETUP (only when Upper Box is NOT broken by 2x 30m closes > SH):
        #    Rule 1 (v39): Daily 50 EMA Pullback Reversal (2.2) is DISABLED.
        # ------------------------------------------------------------------
        _two_bar_bear_15m = (c15_close < c15_open) and (c15_close < prev_c15_close)
        _rh_cap_ok = (not upper_box_broken) and (c15_close < rh) and (max(prev_c15_high, c15_high) <= sh * 1.005)
        _sh_cap_ok = (not upper_box_broken) and (c15_close < sh) and (c15_close <= rh * 1.001) and (max(prev_c15_high, c15_high) <= sh * 1.012)
        _rh_ok, _rh_mode = (
            _check_intact_box_sweep_filters(
                "SHORT", recs_15m, len(recs_15m) - 1,
                swept_prev=bool(_rh_cap_ok and prev_c15_high >= rh),
                swept_cur=bool(_rh_cap_ok and c15_high >= rh),
                has_two_bar_confirm=_two_bar_bear_15m,
                allow_one_bar_manual=bool(allow_box_flip),
                levels=levels, rule_a_override=_rule_a_box_override, tuning=tuning, pair=pair,
            )
            if (trend_bias in ("BEARISH", "NEUTRAL") and _rh_cap_ok)
            else (False, "")
        )
        _sh_ok, _sh_mode = (
            _check_intact_box_sweep_filters(
                "SHORT", recs_15m, len(recs_15m) - 1,
                swept_prev=bool(_sh_cap_ok and prev_c15_high >= sh),
                swept_cur=bool(_sh_cap_ok and c15_high >= sh),
                has_two_bar_confirm=_two_bar_bear_15m,
                allow_one_bar_manual=bool(allow_box_flip),
                levels=levels, rule_a_override=_rule_a_box_override, tuning=tuning, pair=pair,
            )
            if (trend_bias in ("BEARISH", "NEUTRAL") and _sh_cap_ok)
            else (False, "")
        )
        rejected_rh_15m = _rh_ok
        rejected_sh_15m = _sh_ok

        if rejected_rh_15m or rejected_sh_15m:
            entry = eng.round_asset_price(c15_close, rh)
            scale_in_lvl = max(sh, prev_c15_high, c15_high, entry * 1.008)
            struct_tp1, tp1_ref = _nearest_box_tp1("SHORT", entry, mid, ema50_15m, rl)
            struct_tp2 = rl if entry > rl * 1.012 else sl
            plan = build_two_entry_runner_plan(
                "SHORT", entry, scale_in_lvl, struct_tp1, struct_tp2, leverage, tp1_ref_name=tp1_ref
            )
            plan = _apply_box_tuning(
                "SHORT", entry, plan, max(prev_c15_high, c15_high), sh if rejected_sh_15m else rh, atr15, tuning
            )
            if plan:
                stop = eng.round_asset_price(plan["stop"], rh)
                tp1 = eng.round_asset_price(plan["tp1"], rh)
                tp2 = eng.round_asset_price(plan["tp2"], rh)
                lvl_tag = f"SH (${sh:,.2f})" if rejected_sh_15m else f"RH (${rh:,.2f})"
                _sw_tag = _sh_mode if rejected_sh_15m else _rh_mode
                reason = (
                    f"{bias_label} | Swept {lvl_tag} + 15m {_sw_tag} rejection "
                    f"(100% Maker Limit @ ${entry:,.2f} | SL ${stop:,.2f} | {plan['tp1_label']} & {plan['tp2_label']})"
                )
                out.update({
                    "signal": "SHORT", "signal_kind": "REVERSAL", "trigger_zone": "Sell Zone RH-SH",
                    "trigger_reason": reason,
                    "setup": f"SELL (Short): {lvl_tag} Sweep + 15m Rejection ({session['name']})",
                    "entry": entry, "entry2_sweep": 0.0, "stop_loss": stop, "tp1": tp1, "tp2": tp2,
                    "candle_ts": int(c15["timestamp"]), "sweep_candle_sl": bool(plan.get("sweep_candle_sl")),
                })
                out.update(position_metrics(pair, entry, stop, tp1, tp2, margin_inr, leverage, usd_inr, entry2_sweep=0.0))
                return self._stamp(out)

        # Rule 1 (v39): Daily 50 EMA Pullback Reversal (2.2) is disabled for trade execution.
        # ------------------------------------------------------------------
        # 2. INTACT-BOX LONG SETUP (only when Lower Box is NOT broken by 2x 30m closes < SL):
        # ------------------------------------------------------------------
        _two_bar_bull_15m = (c15_close > c15_open) and (c15_close > prev_c15_close)
        _rl_cap_ok = (not lower_box_broken) and (c15_close > rl) and (min(prev_c15_low, c15_low) >= sl * 0.995)
        _sl_cap_ok = (not lower_box_broken) and (c15_close > sl) and (c15_close >= rl * 0.999) and (min(prev_c15_low, c15_low) >= sl * 0.988)
        _rl_ok, _rl_mode = (
            _check_intact_box_sweep_filters(
                "LONG", recs_15m, len(recs_15m) - 1,
                swept_prev=bool(_rl_cap_ok and prev_c15_low <= rl),
                swept_cur=bool(_rl_cap_ok and c15_low <= rl),
                has_two_bar_confirm=_two_bar_bull_15m,
                allow_one_bar_manual=bool(allow_box_flip),
                levels=levels, rule_a_override=_rule_a_box_override, tuning=tuning, pair=pair,
            )
            if (trend_bias in ("BULLISH", "NEUTRAL") and _rl_cap_ok)
            else (False, "")
        )
        _sl_ok, _sl_mode = (
            _check_intact_box_sweep_filters(
                "LONG", recs_15m, len(recs_15m) - 1,
                swept_prev=bool(_sl_cap_ok and prev_c15_low <= sl),
                swept_cur=bool(_sl_cap_ok and c15_low <= sl),
                has_two_bar_confirm=_two_bar_bull_15m,
                allow_one_bar_manual=bool(allow_box_flip),
                levels=levels, rule_a_override=_rule_a_box_override, tuning=tuning, pair=pair,
            )
            if (trend_bias in ("BULLISH", "NEUTRAL") and _sl_cap_ok)
            else (False, "")
        )
        rejected_rl_15m = _rl_ok
        rejected_sl_15m = _sl_ok

        if rejected_rl_15m or rejected_sl_15m:
            entry = eng.round_asset_price(c15_close, rl)
            scale_in_lvl = min(sl, prev_c15_low, c15_low, entry * 0.992)
            struct_tp1, tp1_ref = _nearest_box_tp1("LONG", entry, mid, ema50_15m, rh)
            struct_tp2 = rh if entry < rh * 0.988 else sh
            plan = build_two_entry_runner_plan(
                "LONG", entry, scale_in_lvl, struct_tp1, struct_tp2, leverage, tp1_ref_name=tp1_ref
            )
            plan = _apply_box_tuning(
                "LONG", entry, plan, min(prev_c15_low, c15_low), sl if rejected_sl_15m else rl, atr15, tuning
            )
            if plan:
                stop = eng.round_asset_price(plan["stop"], rl)
                tp1 = eng.round_asset_price(plan["tp1"], rl)
                tp2 = eng.round_asset_price(plan["tp2"], rl)
                lvl_tag = f"SL (${sl:,.2f})" if rejected_sl_15m else f"RL (${rl:,.2f})"
                _sw_tag_l = _sl_mode if rejected_sl_15m else _rl_mode
                reason = (
                    f"{bias_label} | Swept {lvl_tag} + 15m {_sw_tag_l} rejection "
                    f"(100% Maker Limit @ ${entry:,.2f} | SL ${stop:,.2f} | {plan['tp1_label']} & {plan['tp2_label']})"
                )
                out.update({
                    "signal": "LONG", "signal_kind": "REVERSAL", "trigger_zone": "Buy Zone RL-SL",
                    "trigger_reason": reason,
                    "setup": f"BUY (Long): {lvl_tag} Sweep + 15m Rejection ({session['name']})",
                    "entry": entry, "entry2_sweep": 0.0, "stop_loss": stop, "tp1": tp1, "tp2": tp2,
                    "candle_ts": int(c15["timestamp"]), "sweep_candle_sl": bool(plan.get("sweep_candle_sl")),
                })
                out.update(position_metrics(pair, entry, stop, tp1, tp2, margin_inr, leverage, usd_inr, entry2_sweep=0.0))
                return self._stamp(out)

        # Rule 1 (v39): Daily 50 EMA Pullback Reversal (2.2) is disabled for trade execution.
        reconfig = brk_state.get("reconfig")
        if isinstance(reconfig, dict):
            if reconfig.get("state") == "SHIFTED_UP":
                _tp30 = float(reconfig.get("single_tp_30d") or levels.get("NEXT_SH_30D") or 0.0)
                _sl_pre = float(reconfig.get("pre_shift_SL_stop") or round(rh * 0.995, 6))
                out["setup"] = (
                    f"WAIT / UPPER BOX BROKEN — SHIFTED UP ({reconfig['trigger']}: waiting 15m confirm in New Buy Zone "
                    f"[${reconfig['SL']:,.4f}–${reconfig['RL']:,.4f}] | SL ${ _sl_pre:,.4f} | Single 30d TP ${_tp30:,.4f})"
                )
                out["trigger_reason"] = (
                    f"Upper Box Broken ({reconfig['trigger']}): Short fades blocked. "
                    f"New Buy Zone [${reconfig['SL']:,.4f}–${reconfig['RL']:,.4f}] -> Single 30d TP ${_tp30:,.4f} | SL ${_sl_pre:,.4f}"
                )
            else:
                _tp30 = float(reconfig.get("single_tp_30d") or levels.get("NEXT_SL_30D") or 0.0)
                _sl_pre = float(reconfig.get("pre_shift_SL_stop") or round(rl * 1.005, 6))
                out["setup"] = (
                    f"WAIT / LOWER BOX BROKEN — SHIFTED DOWN ({reconfig['trigger']}: waiting 15m confirm in New Sell Zone "
                    f"[${reconfig['RH']:,.4f}–${reconfig['SH']:,.4f}] | SL ${_sl_pre:,.4f} | Single 30d TP ${_tp30:,.4f})"
                )
                out["trigger_reason"] = (
                    f"Lower Box Broken ({reconfig['trigger']}): Long fades blocked. "
                    f"New Sell Zone [${reconfig['RH']:,.4f}–${reconfig['SH']:,.4f}] -> Single 30d TP ${_tp30:,.4f} | SL ${_sl_pre:,.4f}"
                )
            return self._stamp(out)

        out["setup"] = (
            f"WAIT / WATCHING ZONES ({bias_label} — "
            f"watching Buy Zone RL ${rl:,.2f} / SL ${sl:,.2f} & Sell Zone RH ${rh:,.2f} / SH ${sh:,.2f} on 15m)"
        )
        out["trigger_reason"] = f"{bias_label}: Watching RL/SL Buy Zone and RH/SH Sell Zone for 15m sweep + rejection"
        return self._stamp(out)

    def plan_setups(self, pair, levels, live_price, margin_inr, leverage, usd_inr):
        if not levels:
            return {"BUY": None, "SELL": None, "note": "Box levels unavailable."}
        sig = self.evaluate_signal(pair, levels, margin_inr, leverage, usd_inr, allow_box_flip=True)
        brk = (sig or {}).get("box_breakout_state") or get_live_shifted_box_state(pair, levels)
        reconfig = (brk or {}).get("reconfig")
        trend_bias = levels.get("trend_bias") or classify_daily_ema_bias(
            float(levels.get("daily_close", levels["MID"])),
            float(levels.get("EMA50", levels["MID"])),
            float(levels.get("EMA200", levels["MID"])),
        )
        b = eng.calculate_trade_setup_details("BUY", levels, live_price, margin_inr, leverage, usd_inr, pair=pair)
        s = eng.calculate_trade_setup_details("SELL", levels, live_price, margin_inr, leverage, usd_inr, pair=pair)
        if b:
            b["trigger_reason"] = f"Planned ({trend_bias}): 100% Maker Limit @ RL/SL | SL beyond SL (${levels.get('SL', 0):,.2f}) | TP1 Nearer of MID/15m EMA50 -> TP2 Runner"
        if s:
            s["trigger_reason"] = f"Planned ({trend_bias}): 100% Maker Limit @ RH/SH | SL beyond SH (${levels.get('SH', 0):,.2f}) | TP1 Nearer of MID/15m EMA50 -> TP2 Runner"

        if isinstance(reconfig, dict):
            shift_lv = {
                **levels,
                "RL": reconfig["RL"], "SL": reconfig["SL"],
                "MID": reconfig["MID"], "RH": reconfig["RH"], "SH": reconfig["SH"],
            }
            if reconfig.get("state") == "SHIFTED_UP":
                b_flip = eng.calculate_trade_setup_details("BUY", shift_lv, live_price, margin_inr, leverage, usd_inr, pair=pair)
                if b_flip:
                    b_flip["is_box_flip"] = True
                    b_flip["manual_only"] = True
                    b_flip["shifted_box"] = reconfig
                    b_flip["setup"] = "🔄 Shifted Box BUY (Old RH→New RL • Manual Only)"
                    b_flip["trigger_reason"] = (
                        f"Manual Shifted-Box Flip ({reconfig['trigger']}): Buy Zone shifted UP to "
                        f"New RL ${reconfig['RL']:,.4f} / SL ${reconfig['SL']:,.4f} -> MID ${reconfig['MID']:,.4f} / New RH ${reconfig['RH']:,.4f} (No AutoTrade)"
                    )
                    b = b_flip
                if s:
                    s["box_broken_warning"] = True
                    s["trigger_reason"] = (
                        f"⚠️ UPPER BOX BROKEN ({reconfig['trigger']}) — AutoTrade RH/SH short fade BLOCKED. "
                        f"Old Sell Zone (${levels.get('RH', 0):,.4f}-${levels.get('SH', 0):,.4f}) flipped to support; "
                        f"next structural resistance is Shifted RH ${reconfig['RH']:,.4f}."
                    )
            elif reconfig.get("state") == "SHIFTED_DOWN":
                s_flip = eng.calculate_trade_setup_details("SELL", shift_lv, live_price, margin_inr, leverage, usd_inr, pair=pair)
                if s_flip:
                    s_flip["is_box_flip"] = True
                    s_flip["manual_only"] = True
                    s_flip["shifted_box"] = reconfig
                    s_flip["setup"] = "🔄 Shifted Box SELL (Old RL→New RH • Manual Only)"
                    s_flip["trigger_reason"] = (
                        f"Manual Shifted-Box Flip ({reconfig['trigger']}): Sell Zone shifted DOWN to "
                        f"New RH ${reconfig['RH']:,.4f} / SH ${reconfig['SH']:,.4f} -> MID ${reconfig['MID']:,.4f} / New RL ${reconfig['RL']:,.4f} (No AutoTrade)"
                    )
                    s = s_flip
                if b:
                    b["box_broken_warning"] = True
                    b["trigger_reason"] = (
                        f"⚠️ LOWER BOX BROKEN ({reconfig['trigger']}) — AutoTrade RL/SL long fade BLOCKED. "
                        f"Old Buy Zone (${levels.get('SL', 0):,.4f}-${levels.get('RL', 0):,.4f}) flipped to resistance; "
                        f"next structural support is Shifted RL ${reconfig['RL']:,.4f}."
                    )

        if sig and sig.get("signal") == "LONG":
            return {"BUY": self._stamp({**sig, "direction": "BUY"}), "SELL": self._stamp(s),
                    "shifted_box": reconfig,
                    "note": f"⚡ Live confirmed 15m LONG signal: {sig.get('trigger_reason')}"}
        if sig and sig.get("signal") == "SHORT":
            return {"BUY": self._stamp(b), "SELL": self._stamp({**sig, "direction": "SELL"}),
                    "shifted_box": reconfig,
                    "note": f"⚡ Live confirmed 15m SHORT signal: {sig.get('trigger_reason')}"}

        if isinstance(reconfig, dict):
            if reconfig.get("state") == "SHIFTED_UP":
                note_txt = (
                    f"🔄 UPPER BOX BROKEN ({reconfig['trigger']}) — AutoTrade short fades BLOCKED. "
                    f"Manual Shifted Buy Zone: New RL ${reconfig['RL']:,.4f} / SL ${reconfig['SL']:,.4f} -> New RH ${reconfig['RH']:,.4f}."
                )
            else:
                note_txt = (
                    f"🔄 LOWER BOX BROKEN ({reconfig['trigger']}) — AutoTrade long fades BLOCKED. "
                    f"Manual Shifted Sell Zone: New RH ${reconfig['RH']:,.4f} / SH ${reconfig['SH']:,.4f} -> New RL ${reconfig['RL']:,.4f}."
                )
        elif trend_bias == "BEARISH":
            note_txt = f"🔴 Daily Trend Bias is BEARISH (< 50 EMA ${levels.get('EMA50', 0):,.2f} & 200 EMA ${levels.get('EMA200', 0):,.2f}) — Primary Short bias on 15m confirmation."
        elif trend_bias == "BULLISH":
            note_txt = f"🟢 Daily Trend Bias is BULLISH (> 50 EMA ${levels.get('EMA50', 0):,.2f} & 200 EMA ${levels.get('EMA200', 0):,.2f}) — Primary Long bias on 15m confirmation."
        else:
            note_txt = f"🟡 Daily Range Mode: Price (${levels.get('daily_close', 0):,.2f}) is between 50 EMA (${levels.get('EMA50', 0):,.2f}) and 200 EMA (${levels.get('EMA200', 0):,.2f}) — Both Box Edges Active on 15m."
        return {
            "BUY": self._stamp(b),
            "SELL": self._stamp(s),
            "shifted_box": reconfig,
            "note": note_txt,
        }

    def chart_lines(self, levels, plan=None):
        if not levels:
            return []
        lines = [
            {"label": "SH (Swing High / Short SL Anchor)", "price": levels["SH"], "color": "#ef4444", "dash": "dash"},
            {"label": "RH / PDH (Short Entry Zone)", "price": levels["RH"], "color": "#ea580c", "dash": "solid"},
            {"label": "MID (50% / TP1 Zone)", "price": levels["MID"], "color": "#0284c7", "dash": "dot"},
            {"label": "RL / PDL (Long Entry Zone)", "price": levels["RL"], "color": "#16a34a", "dash": "solid"},
            {"label": "SL (Swing Low / Long SL Anchor)", "price": levels["SL"], "color": "#10b981", "dash": "dash"},
        ]
        if "EMA50" in levels:
            lines.append({"label": "Daily 50 EMA", "price": levels["EMA50"], "color": "#8b5cf6", "dash": "dash"})
        if "EMA200" in levels:
            lines.append({"label": "Daily 200 EMA", "price": levels["EMA200"], "color": "#f59e0b", "dash": "dash"})
        if float(levels.get("NEXT_SH_30D", 0.0) or 0.0) > float(levels.get("SH", 0.0) or 0.0):
            lines.append({"label": "Next 30d High TP (Broken Up)", "price": levels["NEXT_SH_30D"], "color": "#f43f5e", "dash": "dot"})
        if 0 < float(levels.get("NEXT_SL_30D", 0.0) or 0.0) < float(levels.get("SL", 0.0) or 0.0):
            lines.append({"label": "Next 30d Low TP (Broken Down)", "price": levels["NEXT_SL_30D"], "color": "#22c55e", "dash": "dot"})
        return lines

    # ---- backtest: Daily 50 & 200 EMA Bias + 30m Broken-Box Retest + 15m Intact-Box Sweeps ----
    def prepare_backtest(self, df, df_daily):
        d = daily_sma_atr(df_daily.copy().reset_index(drop=True))
        adx_1d_arr = (
            mtf_calc_adx(d, 14)
            if (len(d) >= 3 and {"high", "low", "close"}.issubset(d.columns))
            else np.zeros(len(d), dtype=float)
        )
        daily_records = d.to_dict("records")

        ema50_15m_list = df["close"].ewm(span=50, adjust=False).mean().tolist()
        ema9_15m_list = df["close"].ewm(span=9, adjust=False).mean().tolist()

        daily_boxes = {}
        for i in range(1, len(daily_records)):
            curr_day_str = daily_records[i]["date_str"]
            prev_day = daily_records[i - 1]
            rh = float(prev_day["high"])
            rl = float(prev_day["low"])
            prev_close = float(prev_day["close"])
            ema50 = float(prev_day["EMA50"])
            ema200 = float(prev_day["EMA200"])
            atr_val = float(prev_day["ATR"]) if not pd.isna(prev_day.get("ATR")) else (rh - rl)
            adx_1d_val = float(adx_1d_arr[i - 1]) if (i - 1) < len(adx_1d_arr) else 0.0
            ext_1d_atr = ((prev_close - ema50) / atr_val) if atr_val > 0 else 0.0
            mid = (rh + rl) / 2.0
            bias = classify_daily_ema_bias(prev_close, ema50, ema200)

            # Same shared SH/SL + NEXT_SH_30D / NEXT_SL_30D formula as live calculate_daily_box_levels
            swing = eng.compute_box_swing_levels(d.iloc[max(0, i - 30):i])
            sh, sl = swing["SH"], swing["SL"]
            next_sh_30d = float(swing.get("NEXT_SH_30D", sh * 1.015) or (sh * 1.015))
            next_sl_30d = float(swing.get("NEXT_SL_30D", sl * 0.985) or (sl * 0.985))

            # Identical rounding to live calculate_daily_box_levels() so sweep checks see the exact same levels
            daily_boxes[curr_day_str] = {
                "RH": eng.round_asset_price(rh), "RL": eng.round_asset_price(rl),
                "MID": eng.round_asset_price(mid, rh),
                "SH": eng.round_asset_price(sh, rh), "SL": eng.round_asset_price(sl, rl),
                "NEXT_SH_30D": eng.round_asset_price(next_sh_30d, rh),
                "NEXT_SL_30D": eng.round_asset_price(next_sl_30d, rl),
                "EMA50": eng.round_asset_price(ema50, rh), "EMA200": eng.round_asset_price(ema200, rh),
                "ATR": atr_val, "ATR14_1D": atr_val,
                "EXT_1D_ATR": round(ext_1d_atr, 4),
                "ADX14_1D": round(adx_1d_val, 2),
                "daily_close": prev_close,
                "bias": bias, "trend_bias": bias,
            }
        atr14_15m_list = _compute_warmed_15m_ribbon_and_atr(df)[2] if {"high", "low"}.issubset(df.columns) else []
        ctx_out = {
            "boxes": daily_boxes,
            "ema50_15m": ema50_15m_list,
            "ema9_15m": ema9_15m_list,
            "atr14_15m": atr14_15m_list,
        }
        if "timestamp" in df.columns and len(df) >= 10 and {"high", "low", "close"}.issubset(df.columns):
            df_30m = _resample_15m_to_30m(df)
            if df_30m is not None and not df_30m.empty:
                close_ts_15m = df["timestamp"].astype("int64").to_numpy() + 900_000
                close_ts_30m = df_30m["timestamp"].astype("int64").to_numpy() + 1800_000
                ptr_30m = (np.searchsorted(close_ts_30m, close_ts_15m, side="right") - 1).tolist()
                ctx_out["recs_30m"] = df_30m.to_dict("records")
                ctx_out["ptr_30m"] = ptr_30m
        return ctx_out

    def backtest_has_context(self, candle, ctx):
        return bool(ctx["boxes"].get(candle["date_str"]))

    def backtest_entry(self, idx, candle, ctx, records):
        if idx < 1:
            return None
        box = ctx["boxes"][candle["date_str"]]
        raw_bias = box["bias"]
        bias = raw_bias

        rh, rl, mid = box["RH"], box["RL"], box["MID"]
        sh, sl = box["SH"], box["SL"]
        daily_ema50 = box["EMA50"]
        ema50_15m = float(ctx["ema50_15m"][idx]) if idx < len(ctx.get("ema50_15m", [])) else mid
        atr15 = float(ctx["atr14_15m"][idx]) if idx < len(ctx.get("atr14_15m") or []) else 0.0
        tuning = get_strategy_tuning()
        _v23_manual = bool(tuning.get("box_v23_manual_mode", False))

        # v42/v46 Rule A exhaustion override (parity with live evaluate_signal)
        _ext_1d_bt = float(box.get("EXT_1D_ATR", 0.0) or 0.0)
        if _ext_1d_bt == 0.0 and "daily_close" in box and float(box.get("ATR", 0.0) or 0.0) > 0:
            _ext_1d_bt = (float(box["daily_close"]) - float(daily_ema50)) / float(box["ATR"])
        _box_ext_cap_bt = float(tuning.get("box_ext_atr_override", 2.5) or 0.0)
        _rule_a_bt = False
        if _box_ext_cap_bt > 0 and _ext_1d_bt != 0.0 and not _v23_manual:
            if raw_bias == "BEARISH" and _ext_1d_bt < -_box_ext_cap_bt:
                bias = "NEUTRAL"
                _rule_a_bt = True
            elif raw_bias == "BULLISH" and _ext_1d_bt > _box_ext_cap_bt:
                bias = "NEUTRAL"
                _rule_a_bt = True

        prev = records[idx - 1]

        c_high = float(candle["high"])
        c_low = float(candle["low"])
        c_close = float(candle["close"])
        c_open = float(candle.get("open", c_close))
        candle_range = c_high - c_low

        p_high = float(prev["high"])
        p_low = float(prev["low"])
        p_close = float(prev["close"])

        tag = (
            f"Daily {raw_bias.title()} Exhausted (Rule A NEUTRAL)" if _rule_a_bt
            else (
                "Daily <50/200 EMA" if bias == "BEARISH"
                else ("Daily >50/200 EMA" if bias == "BULLISH" else "Daily Range (Between 50/200 EMA)")
            )
        )

        if "EMA9" not in candle and idx < len(ctx.get("ema9_15m", [])):
            candle["EMA9"] = float(ctx["ema9_15m"][idx])
        _bt_recs_30m = None
        if (not _v23_manual) and ("recs_30m" in ctx) and ("ptr_30m" in ctx) and idx < len(ctx["ptr_30m"]):
            _p30 = int(ctx["ptr_30m"][idx])
            _bt_recs_30m = ctx["recs_30m"][max(0, _p30 - 23):_p30 + 1] if _p30 >= 0 else []
        brk_bt = _check_box_breakout_state(
            records, idx, rh, rl, sh, sl, ema50_15m,
            recs_30m=_bt_recs_30m,
            levels=box,
        )
        upper_box_broken = brk_bt["upper_box_broken"]
        lower_box_broken = brk_bt["lower_box_broken"]

        # 0A. v39/v40/v46 BROKEN-BOX RETEST (Rules 2 & 3 — 2x 30m Close > SH / < SL + Wyckoff Vol, Single 30d TP)
        if (not _v23_manual) and brk_bt.get("strict_30m"):
            upper_wick_brk = c_high - max(c_open, c_close)
            lower_wick_brk = min(c_open, c_close) - c_low
            has_bear_brk = (c_close < c_open and c_close < p_close) or (
                c_close < c_open and candle_range > 0 and (upper_wick_brk / candle_range) >= 0.30
            )
            has_bull_brk = (c_close > c_open and c_close > p_close) or (
                c_close > c_open and candle_range > 0 and (lower_wick_brk / candle_range) >= 0.30
            )
            box_h_brk = max(rh - rl, rh * 0.015)
            respect_brk_bias = bool(tuning.get("box_broken_respect_daily_bias", True))
            _brk_long_ok = (not respect_brk_bias) or (bias in ("BULLISH", "NEUTRAL"))
            _brk_short_ok = (not respect_brk_bias) or (bias in ("BEARISH", "NEUTRAL"))
            if upper_box_broken and not lower_box_broken and _brk_long_ok:
                new_rl, new_sl = sh, rh
                retested_up = (
                    (p_low <= new_rl or c_low <= new_rl)
                    and min(p_low, c_low) >= new_sl * 0.995
                    and c_close > new_rl
                )
                if retested_up and has_bull_brk:
                    entry_b = eng.round_asset_price(c_close, rh)
                    raw_stop_b = rh * 0.995
                    _bx_sl_cap = float(tuning.get("box_max_sl_cap_pct", 3.5) or 0.0)
                    if _bx_sl_cap > 0 and entry_b > 0 and ((entry_b - raw_stop_b) / entry_b * 100.0) > _bx_sl_cap:
                        raw_stop_b = entry_b * (1.0 - _bx_sl_cap / 100.0)
                    stop_b = eng.round_asset_price(raw_stop_b, rh)
                    raw_next_tp = float(box.get("NEXT_SH_30D", 0.0) or 0.0)
                    if raw_next_tp <= entry_b * 1.006:
                        raw_next_tp = max(sh + box_h_brk, entry_b * 1.012)
                    single_tp = eng.round_asset_price(raw_next_tp, rh)
                    if stop_b < entry_b < single_tp:
                        return {
                            "direction": "LONG", "entry": entry_b, "entry2_sweep": 0.0,
                            "stop": stop_b, "tp1": single_tp, "tp2": single_tp,
                            "single_tp_only": True,
                            "tp1_label": "Single 30d Broken-Box TP", "tp2_label": "Single 30d Broken-Box TP",
                            "reason": f"Broken Box (2x 30m > SH ${sh:,.4f}) + New Buy Zone Retest",
                            "strategy_tag": "Strategy 1 (Box)",
                        }
            if lower_box_broken and not upper_box_broken and _brk_short_ok:
                new_rh, new_sh = sl, rl
                retested_dn = (
                    (p_high >= new_rh or c_high >= new_rh)
                    and max(p_high, c_high) <= new_sh * 1.005
                    and c_close < new_rh
                )
                if retested_dn and has_bear_brk:
                    entry_b = eng.round_asset_price(c_close, rl)
                    raw_stop_b = rl * 1.005
                    _bx_sl_cap = float(tuning.get("box_max_sl_cap_pct", 3.5) or 0.0)
                    if _bx_sl_cap > 0 and entry_b > 0 and ((raw_stop_b - entry_b) / entry_b * 100.0) > _bx_sl_cap:
                        raw_stop_b = entry_b * (1.0 + _bx_sl_cap / 100.0)
                    stop_b = eng.round_asset_price(raw_stop_b, rl)
                    raw_next_tp = float(box.get("NEXT_SL_30D", 0.0) or 0.0)
                    if raw_next_tp <= 0 or raw_next_tp >= entry_b * 0.994:
                        raw_next_tp = max(sl * 0.50, min(sl - box_h_brk, entry_b * 0.988))
                    single_tp = eng.round_asset_price(raw_next_tp, rl)
                    if stop_b > entry_b > single_tp > 0:
                        return {
                            "direction": "SHORT", "entry": entry_b, "entry2_sweep": 0.0,
                            "stop": stop_b, "tp1": single_tp, "tp2": single_tp,
                            "single_tp_only": True,
                            "tp1_label": "Single 30d Broken-Box TP", "tp2_label": "Single 30d Broken-Box TP",
                            "reason": f"Broken Box (2x 30m < SL ${sl:,.4f}) + New Sell Zone Retest",
                            "strategy_tag": "Strategy 1 (Box)",
                        }

        # 0. EXACT v23 Setup 0 (Breakout/Breakdown-Retest Continuation — Single-Slot, opt-in for v23 Manual Backtest)
        if _v23_manual and brk_bt.get("bull_breakout_retest"):
            scale_in_lvl = min(rh, float(brk_bt["retest_low"]), c_close * 0.992)
            struct_tp1 = max(float(brk_bt["max_prior_high"]), c_close * 1.010)
            box_exp_tp2 = rh + max(0.618 * (rh - rl), c_close * 0.025)
            struct_tp2 = daily_ema50 if (daily_ema50 > struct_tp1 * 1.008) else box_exp_tp2
            plan = build_two_entry_runner_plan(
                "LONG", c_close, scale_in_lvl, struct_tp1, struct_tp2,
                leverage=DEFAULT_LEVERAGE, tp1_ref_name="Breakout High",
            )
            if plan and plan["stop"] < c_close < plan["tp1"]:
                return {
                    "direction": "LONG", "entry": c_close, "entry2_sweep": 0.0,
                    "stop": plan["stop"], "tp1": plan["tp1"], "tp2": plan["tp2"],
                    "tp1_label": plan["tp1_label"], "tp2_label": plan["tp2_label"],
                    "reason": f"{active_manual_label()} Breakout & Retest Continuation (RH-SH Flip)",
                    "strategy_tag": f"{active_manual_label()} (Manual)",
                }
        if _v23_manual and brk_bt.get("bear_breakdown_retest"):
            scale_in_lvl = max(rl, float(brk_bt["retest_high"]), c_close * 1.008)
            struct_tp1 = min(float(brk_bt["min_prior_low"]), c_close * 0.990)
            box_exp_tp2 = rl - max(0.618 * (rh - rl), c_close * 0.025)
            struct_tp2 = daily_ema50 if (0 < daily_ema50 < struct_tp1 * 0.992) else box_exp_tp2
            plan = build_two_entry_runner_plan(
                "SHORT", c_close, scale_in_lvl, struct_tp1, struct_tp2,
                leverage=DEFAULT_LEVERAGE, tp1_ref_name="Breakdown Low",
            )
            if plan and plan["stop"] > c_close > plan["tp1"]:
                return {
                    "direction": "SHORT", "entry": c_close, "entry2_sweep": 0.0,
                    "stop": plan["stop"], "tp1": plan["tp1"], "tp2": plan["tp2"],
                    "tp1_label": plan["tp1_label"], "tp2_label": plan["tp2_label"],
                    "reason": f"{active_manual_label()} Breakdown & Retest Continuation (SL-RL Flip)",
                    "strategy_tag": f"{active_manual_label()} (Manual)",
                }

        # 1. SHORT SETUPS (only when Upper Box is NOT already broken):
        #    A: Outer Box RH or SH Liquidity Sweep + 15m Rejection (with v46 Wyckoff Vol, SFP & ADX Filters)
        _two_bar_bear_bt = (c_close < c_open) and (c_close < p_close)
        _rh_cap_bt = (not upper_box_broken) and (c_close < rh) and (max(p_high, c_high) <= sh * 1.005)
        _sh_cap_bt = (not upper_box_broken) and (c_close < sh) and (c_close <= rh * 1.001) and (max(p_high, c_high) <= sh * 1.012)
        swept_rh_rej, _ = (
            _check_intact_box_sweep_filters(
                "SHORT", records, idx,
                swept_prev=bool(_rh_cap_bt and p_high >= rh),
                swept_cur=bool(_rh_cap_bt and c_high >= rh),
                has_two_bar_confirm=_two_bar_bear_bt,
                allow_one_bar_manual=_v23_manual,
                levels=box, rule_a_override=_rule_a_bt, tuning=tuning,
            )
            if (bias in ("BEARISH", "NEUTRAL") and _rh_cap_bt)
            else (False, "")
        )
        swept_sh_rej, _ = (
            _check_intact_box_sweep_filters(
                "SHORT", records, idx,
                swept_prev=bool(_sh_cap_bt and p_high >= sh),
                swept_cur=bool(_sh_cap_bt and c_high >= sh),
                has_two_bar_confirm=_two_bar_bear_bt,
                allow_one_bar_manual=_v23_manual,
                levels=box, rule_a_override=_rule_a_bt, tuning=tuning,
            )
            if (bias in ("BEARISH", "NEUTRAL") and _sh_cap_bt)
            else (False, "")
        )

        if swept_rh_rej or swept_sh_rej:
            scale_in_lvl = max(sh, p_high, c_high)
            struct_tp1, tp1_ref = _nearest_box_tp1("SHORT", c_close, mid, ema50_15m, rl)
            struct_tp2 = rl if c_close > rl * 1.012 else sl
            plan = build_two_entry_runner_plan(
                "SHORT", c_close, scale_in_lvl, struct_tp1, struct_tp2,
                leverage=DEFAULT_LEVERAGE, tp1_ref_name=tp1_ref,
            )
            plan = _apply_box_tuning("SHORT", c_close, plan, max(p_high, c_high), sh if swept_sh_rej else rh, atr15, tuning)
            if plan:
                z_lbl = "Swept SH Swing High" if swept_sh_rej else "Swept RH Sell Zone"
                return {
                    "direction": "SHORT", "entry": c_close, "entry2_sweep": plan["entry2_sweep"],
                    "stop": plan["stop"], "tp1": plan["tp1"], "tp2": plan["tp2"],
                    "tp1_label": plan["tp1_label"], "tp2_label": plan["tp2_label"],
                    "reason": f"{tag} + {z_lbl} (TP1: {tp1_ref})",
                    "strategy_tag": "Strategy 1 (Box)",
                }

        #    B: Daily 50 EMA Touch + 15m Bearish Rejection (No 65% Box Filter)
        if bias == "BEARISH" and not tuning.get("box_disable_daily_ema50_touch"):
            touched_d_ema50 = (
                (p_high >= daily_ema50 * 0.9995 and p_low <= daily_ema50 * 1.005)
                or (c_high >= daily_ema50 * 0.9995 and c_low <= daily_ema50 * 1.005)
            )
            if touched_d_ema50 and (c_close < daily_ema50) and (c_close < c_open) and (c_close < p_close):
                sweep_hi = max(p_high, c_high, daily_ema50, sh if c_close >= rh * 0.985 else 0.0)
                struct_tp1, tp1_ref = _nearest_box_tp1("SHORT", c_close, mid, ema50_15m, rl)
                struct_tp2 = rl if c_close > rl * 1.012 else (sl if c_close > sl * 1.012 else c_close * 0.96)
                plan = build_two_entry_runner_plan(
                    "SHORT", c_close, sweep_hi, struct_tp1, struct_tp2,
                    leverage=DEFAULT_LEVERAGE, tp1_ref_name=tp1_ref,
                )
                plan = _apply_box_tuning("SHORT", c_close, plan, max(p_high, c_high), daily_ema50, atr15, tuning)
                if plan and plan["stop"] > c_close > plan["tp1"]:
                    return {
                        "direction": "SHORT", "entry": c_close, "entry2_sweep": plan["entry2_sweep"],
                        "stop": plan["stop"], "tp1": plan["tp1"], "tp2": plan["tp2"],
                        "tp1_label": plan["tp1_label"], "tp2_label": plan["tp2_label"],
                        "reason": f"Daily <50/200 EMA + 15m Daily 50 EMA Rejection (TP1: {tp1_ref})",
                        "strategy_tag": "Strategy 1 (Box)",
                    }

        # 2. LONG SETUPS (only when Lower Box is NOT already broken):
        #    C: Outer Box RL or SL Liquidity Sweep + 15m Rejection (with v46 Wyckoff Vol, SFP & ADX Filters)
        _two_bar_bull_bt = (c_close > c_open) and (c_close > p_close)
        _rl_cap_bt = (not lower_box_broken) and (c_close > rl) and (min(p_low, c_low) >= sl * 0.995)
        _sl_cap_bt = (not lower_box_broken) and (c_close > sl) and (c_close >= rl * 0.999) and (min(p_low, c_low) >= sl * 0.988)
        swept_rl_rej, _ = (
            _check_intact_box_sweep_filters(
                "LONG", records, idx,
                swept_prev=bool(_rl_cap_bt and p_low <= rl),
                swept_cur=bool(_rl_cap_bt and c_low <= rl),
                has_two_bar_confirm=_two_bar_bull_bt,
                allow_one_bar_manual=_v23_manual,
                levels=box, rule_a_override=_rule_a_bt, tuning=tuning,
            )
            if (bias in ("BULLISH", "NEUTRAL") and _rl_cap_bt)
            else (False, "")
        )
        swept_sl_rej, _ = (
            _check_intact_box_sweep_filters(
                "LONG", records, idx,
                swept_prev=bool(_sl_cap_bt and p_low <= sl),
                swept_cur=bool(_sl_cap_bt and c_low <= sl),
                has_two_bar_confirm=_two_bar_bull_bt,
                allow_one_bar_manual=_v23_manual,
                levels=box, rule_a_override=_rule_a_bt, tuning=tuning,
            )
            if (bias in ("BULLISH", "NEUTRAL") and _sl_cap_bt)
            else (False, "")
        )

        if swept_rl_rej or swept_sl_rej:
            scale_in_lvl = min(sl, p_low, c_low)
            struct_tp1, tp1_ref = _nearest_box_tp1("LONG", c_close, mid, ema50_15m, rh)
            struct_tp2 = rh if c_close < rh * 0.988 else sh
            plan = build_two_entry_runner_plan(
                "LONG", c_close, scale_in_lvl, struct_tp1, struct_tp2,
                leverage=DEFAULT_LEVERAGE, tp1_ref_name=tp1_ref,
            )
            plan = _apply_box_tuning("LONG", c_close, plan, min(p_low, c_low), sl if swept_sl_rej else rl, atr15, tuning)
            if plan:
                z_lbl = "Swept SL Swing Low" if swept_sl_rej else "Swept RL Buy Zone"
                return {
                    "direction": "LONG", "entry": c_close, "entry2_sweep": plan["entry2_sweep"],
                    "stop": plan["stop"], "tp1": plan["tp1"], "tp2": plan["tp2"],
                    "tp1_label": plan["tp1_label"], "tp2_label": plan["tp2_label"],
                    "reason": f"{tag} + {z_lbl} (TP1: {tp1_ref})",
                    "strategy_tag": "Strategy 1 (Box)",
                }

        #    D: Daily 50 EMA Touch + 15m Bullish Rejection (No 65% Box Filter)
        if bias == "BULLISH" and not tuning.get("box_disable_daily_ema50_touch"):
            touched_d_ema50 = (
                (p_low <= daily_ema50 * 1.0005 and p_high >= daily_ema50 * 0.995)
                or (c_low <= daily_ema50 * 1.0005 and c_high >= daily_ema50 * 0.995)
            )
            if touched_d_ema50 and (c_close > daily_ema50) and (c_close > c_open) and (c_close > p_close):
                sweep_lo = min(p_low, c_low, daily_ema50, sl if c_close <= rl * 1.015 else c_close)
                struct_tp1, tp1_ref = _nearest_box_tp1("LONG", c_close, mid, ema50_15m, rh)
                struct_tp2 = rh if c_close < rh * 0.988 else (sh if c_close < sh * 0.988 else c_close * 1.04)
                plan = build_two_entry_runner_plan(
                    "LONG", c_close, sweep_lo, struct_tp1, struct_tp2,
                    leverage=DEFAULT_LEVERAGE, tp1_ref_name=tp1_ref,
                )
                plan = _apply_box_tuning("LONG", c_close, plan, min(p_low, c_low), daily_ema50, atr15, tuning)
                if plan and plan["stop"] < c_close < plan["tp1"]:
                    return {
                        "direction": "LONG", "entry": c_close, "entry2_sweep": plan["entry2_sweep"],
                        "stop": plan["stop"], "tp1": plan["tp1"], "tp2": plan["tp2"],
                        "tp1_label": plan["tp1_label"], "tp2_label": plan["tp2_label"],
                        "reason": f"Daily >50/200 EMA + 15m Daily 50 EMA Rejection (TP1: {tp1_ref})",
                        "strategy_tag": "Strategy 1 (Box)",
                    }

        return None


# ----------------------------------------------------------------------------------------------
# Strategy 2: 1-Candle 25% ATR Reversal (Both LONG & SHORT, Single Entry / No Entry 2)
# ----------------------------------------------------------------------------------------------
ATR_PERIOD = 14
SMA_PERIOD = 50
ATR_FRACTION = 0.25
FLUSH_MAX_CANDLES = 3     # a flush/spike is 1 to 3 consecutive 15m candles
FLUSH_LOOKBACK = 8        # the crossover must come within 8 x 15m candles (2h) of the flush ending
SL_BUFFER = 0.0015        # LONG SL = flush_low x 0.9985 ; SHORT SL = spike_high x 1.0015


def daily_sma_atr(df_daily: pd.DataFrame) -> pd.DataFrame:
    """Adds EMA50, EMA200, SMA50 and Wilder ATR_14 columns to a daily OHLC frame (ascending)."""
    d = df_daily.copy()
    prev_close = d["close"].shift(1)
    tr = pd.concat([d["high"] - d["low"], (d["high"] - prev_close).abs(), (d["low"] - prev_close).abs()], axis=1).max(axis=1)
    d["ATR"] = tr.ewm(alpha=1.0 / ATR_PERIOD, adjust=False, min_periods=ATR_PERIOD).mean()
    d["SMA50"] = d["close"].rolling(SMA_PERIOD).mean()
    d["EMA50"] = d["close"].ewm(span=50, adjust=False).mean()
    d["EMA200"] = d["close"].ewm(span=200, adjust=False).mean()
    return d


def _is_red(r):
    return float(r["close"]) < float(r["open"])


def _is_green(r):
    return float(r["close"]) > float(r["open"])


def _crossover(records, m, direction) -> bool:
    """LONG: previous candle red and close > its high. SHORT: previous candle green and close < its low."""
    if m < 1:
        return False
    prev, cur = records[m - 1], records[m]
    if direction == "LONG":
        return _is_red(prev) and float(cur["close"]) > float(prev["high"])
    return _is_green(prev) and float(cur["close"]) < float(prev["low"])


def find_flush(records, end_idx: int, atr: float, direction: str, lookback: int = FLUSH_LOOKBACK):
    """
    Most recent 1-3 candle manipulation move ending in [end_idx - lookback + 1, end_idx] whose
    high-to-low range is >= 25% of Daily ATR.
      direction LONG  -> bearish flush (last close < first open)
      direction SHORT -> bullish spike (last close > first open)
    Returns {start, end, high, low, range, pct_atr} or None.
    """
    if atr is None or atr <= 0 or end_idx < 0:
        return None
    threshold = ATR_FRACTION * atr
    for k in range(end_idx, max(-1, end_idx - lookback), -1):
        best = None
        for size in range(1, FLUSH_MAX_CANDLES + 1):
            s = k - size + 1
            if s < 0:
                break
            win = records[s:k + 1]
            hi = max(float(r["high"]) for r in win)
            lo = min(float(r["low"]) for r in win)
            first_open, last_close = float(win[0]["open"]), float(win[-1]["close"])
            directional = last_close < first_open if direction == "LONG" else last_close > first_open
            if directional and (hi - lo) >= threshold and (best is None or (hi - lo) > best["range"]):
                best = {"start": s, "end": k, "high": hi, "low": lo, "range": hi - lo,
                        "pct_atr": round((hi - lo) / atr * 100, 1)}
        if best:
            return best
    return None


def detect_atr_reversal(records, j: int, atr: float, bias: str = None):
    """
    Evaluates candle j for the 1-candle crossover entry (works for BOTH LONG and SHORT on any day;
    Single Entry with entry2_sweep = 0.0).
    """
    if j < 2 or atr is None or atr <= 0:
        return None

    for direction in ("LONG", "SHORT"):
        if not _crossover(records, j, direction):
            continue
        flush = find_flush(records, j - 1, atr, direction)
        if not flush:
            continue
        if any(_crossover(records, m, direction) for m in range(flush["end"] + 1, j)):
            continue   # this flush already produced its crossover

        entry = float(records[j]["close"])
        seg = records[flush["start"]:j + 1]
        if direction == "LONG":
            origin = flush["high"]
            extreme = min(float(r["low"]) for r in seg)
            struct_stop = extreme * (1 - SL_BUFFER)
            struct_tp1 = extreme + 0.5 * (origin - extreme)
            if not (struct_stop < entry < struct_tp1):
                continue
            move = "Flush"
        else:
            origin = flush["low"]
            extreme = max(float(r["high"]) for r in seg)
            struct_stop = extreme * (1 + SL_BUFFER)
            struct_tp1 = extreme - 0.5 * (extreme - origin)
            if not (struct_tp1 < entry < struct_stop):
                continue
            move = "Spike"

        plan = build_single_entry_runner_plan(
            direction, entry, struct_stop, struct_tp1, origin,
            leverage=DEFAULT_LEVERAGE, tp1_ref_name="50% Retrace",
        )
        if not plan:
            continue
        return {
            "direction": direction, "entry": entry, "entry2_sweep": 0.0,
            "stop": plan["stop"], "tp1": plan["tp1"], "tp2": plan["tp2"],
            "tp1_label": plan["tp1_label"], "tp2_label": plan["tp2_label"],
            "flush": flush, "extreme": extreme,
            "reason": f"15m {move} = {flush['pct_atr']:.0f}% of Daily ATR (>25% threshold) -> 1-Candle {direction} Reversal",
            "strategy_tag": "Strategy 2 (ATR Reversal)",
        }
    return None


class AtrReversal(Strategy):
    id = "atr_reversal"
    name = "1-Candle 25% ATR Reversal"
    short = "ATR Rev"
    timeframe = "15m Flush/Spike -> Crossover (Long & Short, Single Entry)"
    description = (
        "14-day Daily ATR manipulation reversal strategy (works for BOTH Long and Short on any day, Single Entry): "
        "Detects a 1-3 candle 15m manipulation flush or spike >= 25% of Daily ATR and enters on the first "
        "1-candle reversal crossover (no Entry 2; SL beyond flush/spike extreme, TP1 at 50% retrace, Runner managed by 15m SL & 9 EMA)."
    )
    daily_warmup_days = 220
    tp1_name, tp2_name = "50% Retrace", "Origin / 9 EMA Trail"
    uses_live_price = False
    chart_marker_hint = "▲▼ markers = 15m candles whose high-low range is >= 25% of Daily ATR (shown on the 15m timeframe)."

    # ---- live ----
    def compute_levels(self, pair):
        d = eng.fetch_coindcx_candles(pair=pair, interval="1d", limit=1000, sync_live_price=False)
        if d.empty or len(d) < SMA_PERIOD + 2:
            return None
        d_comp = daily_sma_atr(d.iloc[:-1].reset_index(drop=True))
        last_comp = d_comp.iloc[-1]
        if pd.isna(last_comp["EMA50"]) or pd.isna(last_comp["ATR"]):
            return None
        close = float(last_comp["close"])
        ema50 = float(last_comp["EMA50"])
        ema200 = float(last_comp["EMA200"])
        atr = float(last_comp["ATR"])
        bias = classify_daily_ema_bias(close, ema50, ema200)
        return {
            "SMA50": eng.round_asset_price(ema50, close),
            "EMA50": eng.round_asset_price(ema50, close),
            "EMA200": eng.round_asset_price(ema200, close),
            "ATR": round(atr, 6), "ATR25": round(ATR_FRACTION * atr, 6),
            "daily_close": eng.round_asset_price(close, close), "bias": bias,
            "prev_day_date": datetime.fromtimestamp(last_comp["timestamp"] / 1000, tz=IST).strftime("%Y-%m-%d"),
        }

    def _context(self, pair, levels):
        levels = levels or self.compute_levels(pair)
        if not levels:
            return None, None, None
        df15 = _closed_15m(pair, 60)
        df5 = _closed_5m(pair, 60)
        recs15 = df15.to_dict("records") if not df15.empty else []
        recs5 = df5.to_dict("records") if not df5.empty else []
        return levels, recs15, recs5

    def evaluate_signal(
        self,
        pair,
        levels=None,
        margin_inr=100000,
        leverage=DEFAULT_LEVERAGE,
        usd_inr=85.0,
        allow_box_flip: bool = False,
    ):
        levels, recs15, recs5 = self._context(pair, levels)
        if not levels or not recs15:
            return None
        session = eng.get_current_session_info(datetime.now(IST))
        last_c5 = recs5[-1] if recs5 else recs15[-1]
        candle_time = datetime.fromtimestamp(last_c5["timestamp"] / 1000, tz=IST).strftime("%H:%M IST")

        out = {
            "timestamp": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            "candle_evaluated": f"15m trigger + 5m confirmation ({candle_time}) [{session['emoji']} {session['name']}]",
            "session": session, "session_name": f"{session['emoji']} {session['name']}",
            "is_prime_session": session["is_prime"], "is_us_open_candle": session["session_id"] == "NEW_YORK",
            "pair": pair, "levels": levels, "candle_ts": int(last_c5["timestamp"]),
            "signal": "NEUTRAL", "signal_kind": None, "trigger_zone": None, "trigger_reason": "",
            "setup": f"WAIT / NO TRADE (Watching 15m candles for >={levels['ATR25']:,.2f} Flush/Spike manipulation)",
            "entry": float(last_c5["close"]), "entry2_sweep": 0.0, "stop_loss": 0.0, "tp1": 0.0, "tp2": 0.0,
        }
        out.update(position_metrics(pair, out["entry"], 0.0, out["entry"], out["entry"], margin_inr, leverage, usd_inr, entry2_sweep=0.0))

        j15 = len(recs15) - 1
        active_flush_msg = None
        for direction in ("LONG", "SHORT"):
            move = "Flush" if direction == "LONG" else "Spike"
            flush = find_flush(recs15, j15, levels["ATR"], direction)
            if not flush:
                continue
            active_flush_msg = (direction, move, flush)
            if recs5 and len(recs5) >= 2:
                k5 = len(recs5) - 1
                if _crossover(recs5, k5, direction):
                    cur5 = recs5[k5]
                    prev5 = recs5[k5 - 1]
                    entry = float(cur5["close"])
                    if direction == "LONG":
                        extreme = flush["low"]
                        origin = flush["high"]
                        struct_stop = extreme * (1 - SL_BUFFER)
                        struct_tp1 = extreme + 0.5 * (origin - extreme)
                        valid_rr = struct_stop < entry < struct_tp1
                        crossover_info = f"close ${entry:,.2f} > prev 5m red high ${float(prev5['high']):,.2f}"
                    else:
                        extreme = flush["high"]
                        origin = flush["low"]
                        struct_stop = extreme * (1 + SL_BUFFER)
                        struct_tp1 = extreme - 0.5 * (extreme - origin)
                        valid_rr = struct_tp1 < entry < struct_stop
                        crossover_info = f"close ${entry:,.2f} < prev 5m green low ${float(prev5['low']):,.2f}"

                    plan = build_single_entry_runner_plan(
                        direction, entry, struct_stop, struct_tp1, origin, leverage, tp1_ref_name="50% Retrace"
                    ) if valid_rr else None
                    if plan:
                        stop, tp1, tp2 = plan["stop"], plan["tp1"], plan["tp2"]
                        word = "BUY (Long)" if direction == "LONG" else "SELL (Short)"
                        reason = (
                            f"15m {move} = {flush['pct_atr']:.0f}% ATR confirmed by 5m crossover "
                            f"({crossover_info} | Single Entry | {plan['tp1_label']} & {plan['tp2_label']})"
                        )
                        out.update({
                            "signal": direction, "signal_kind": "ATR_REVERSAL",
                            "trigger_zone": f"15m >=25% ATR {move} Reversal",
                            "trigger_reason": reason, "setup": f"{word}: 15m {move} + 5m Crossover (Single Entry) - {reason}",
                            "entry": eng.round_asset_price(entry, entry),
                            "entry2_sweep": 0.0,
                            "stop_loss": eng.round_asset_price(stop, entry),
                            "tp1": eng.round_asset_price(tp1, entry),
                            "tp2": eng.round_asset_price(tp2, entry),
                            "flush": flush,
                        })
                        out.update(position_metrics(pair, out["entry"], out["stop_loss"], out["tp1"], out["tp2"], margin_inr, leverage, usd_inr, entry2_sweep=0.0))
                        return self._stamp(out)

        if active_flush_msg:
            _, move, flush = active_flush_msg
            out["setup"] = f"WAIT / WATCHING 5m (15m {move} = {flush['pct_atr']:.0f}% ATR active — watching 5m timeframe for 1-candle crossover)"
            out["trigger_reason"] = f"15m {move} = {flush['pct_atr']:.0f}% ATR active — waiting for 5m crossover confirmation"
        return self._stamp(out)

    def armed_plan(self, pair, levels):
        """Latest qualifying flush/spike in either direction still waiting for its crossover (or None)."""
        levels, recs15, recs5 = self._context(pair, levels)
        if not levels or not recs15:
            return None
        j15 = len(recs15) - 1
        use_recs = recs5 if recs5 else recs15
        for direction in ("LONG", "SHORT"):
            flush = find_flush(recs15, j15, levels["ATR"], direction)
            if not flush:
                continue
            if any(_crossover(use_recs, m, direction) for m in range(max(1, len(use_recs) - 6), len(use_recs))):
                continue
            pick = _is_red if direction == "LONG" else _is_green
            ref = next((r for r in reversed(use_recs[-12:]) if pick(r)), use_recs[-1])
            if direction == "LONG":
                extreme = flush["low"]
                entry, struct_stop, tp2 = float(ref["high"]), extreme * (1 - SL_BUFFER), flush["high"]
                struct_tp1 = extreme + 0.5 * (tp2 - extreme)
            else:
                extreme = flush["high"]
                entry, struct_stop, tp2 = float(ref["low"]), extreme * (1 + SL_BUFFER), flush["low"]
                struct_tp1 = extreme - 0.5 * (extreme - tp2)
            plan = build_single_entry_runner_plan(direction, entry, struct_stop, struct_tp1, tp2, leverage=DEFAULT_LEVERAGE, enforce_min_tp=False)
            stop = plan["stop"] if plan else struct_stop
            tp1 = plan["tp1"] if plan else struct_tp1
            return {"direction": direction, "entry": entry, "entry2_sweep": 0.0, "stop": stop, "tp1": tp1, "tp2": tp2, "flush": flush, "levels": levels}
        return None

    def plan_setups(self, pair, levels, live_price, margin_inr, leverage, usd_inr):
        out = {"BUY": None, "SELL": None, "note": ""}
        sig = self.evaluate_signal(pair, levels, margin_inr, leverage, usd_inr)
        if sig and sig["signal"] in ("LONG", "SHORT"):
            key = "BUY" if sig["signal"] == "LONG" else "SELL"
            out[key] = self._stamp({**sig, "direction": key, "setup": sig["setup"]})
            out["note"] = f"⚡ Live crossover confirmed on 5m candle: {sig.get('trigger_reason')}"
            return out
        plan = self.armed_plan(pair, levels)
        if not plan:
            lv = (sig or {}).get("levels") or levels
            thr = f" of >= ${lv['ATR25']:,.4f}" if lv else ""
            out["note"] = f"Waiting for a 15m Flush (LONG) or Spike (SHORT){thr} — both directions active."
            return out
        ref = plan["entry"]
        e, sl, t1, t2 = (eng.round_asset_price(plan[k], ref) for k in ("entry", "stop", "tp1", "tp2"))
        key = "BUY" if plan["direction"] == "LONG" else "SELL"
        move = "Flush" if key == "BUY" else "Spike"
        reason = (f"Armed: 15m {move} = {plan['flush']['pct_atr']:.0f}% of Daily ATR — watching 5m timeframe for close "
                  f"{'above' if key == 'BUY' else 'below'} {e:,.4f} (Single Entry)")
        setup = {"direction": key, "setup": f"{'BUY (Long)' if key == 'BUY' else 'SELL (Short)'}: 1-Candle Crossover (Single Entry armed)",
                 "entry": e, "entry2_sweep": 0.0, "stop_loss": sl, "tp1": t1, "tp2": t2, "trigger_reason": reason, "flush": plan["flush"]}
        setup.update(position_metrics(pair, e, sl, t1, t2, margin_inr, leverage, usd_inr, entry2_sweep=0.0))
        out[key] = self._stamp(setup)
        out["note"] = reason
        return out

    # ---- UI hooks ----
    def chart_lines(self, levels, plan=None):
        lines = []
        if levels:
            lines.append({"label": "Daily 50 EMA", "price": levels["EMA50"], "color": "#8b5cf6", "dash": "dash"})
            if "EMA200" in levels:
                lines.append({"label": "Daily 200 EMA", "price": levels["EMA200"], "color": "#f59e0b", "dash": "dash"})
        if plan:
            fl = plan.get("flush") or {}
            if fl:
                lines.append({"label": "Flush High", "price": fl["high"], "color": "#f59e0b", "dash": "dot"})
                lines.append({"label": "Flush Low", "price": fl["low"], "color": "#f59e0b", "dash": "dot"})
            lines += [
                {"label": "Crossover Entry", "price": plan["entry"], "color": "#10b981" if plan["direction"] == "BUY" else "#f43f5e", "dash": "solid"},
                {"label": "Stop Loss", "price": plan["stop_loss"], "color": "#ef4444", "dash": "dash"},
                {"label": "TP1 (50% retrace)", "price": plan["tp1"], "color": "#06b6d4", "dash": "dot"},
                {"label": "TP2 (Origin)", "price": plan["tp2"], "color": "#16a34a", "dash": "dot"},
            ]
        return lines

    def chart_markers(self, df, levels, tf):
        if df is None or df.empty or not levels or tf != "15m":
            return []
        thr = levels["ATR25"]
        out = []
        for i, r in df.iterrows():
            rng = float(r["high"]) - float(r["low"])
            if rng >= thr:
                bear = float(r["close"]) < float(r["open"])
                out.append({"idx": i, "price": float(r["low"]) if bear else float(r["high"]),
                            "text": f"{rng / levels['ATR'] * 100:.0f}% ATR", "bear": bear})
        return out

    def metric_badges(self, levels):
        if not levels:
            return []
        return [
            ("Daily 50 EMA", f"${levels['EMA50']:,.4f}", f"Daily close ${levels['daily_close']:,.4f}"),
            ("Daily 200 EMA", f"${levels['EMA200']:,.4f}", None),
            ("25% ATR Threshold", f"${levels['ATR25']:,.4f}", f"Daily ATR ${levels['ATR']:,.4f}"),
            ("Mode", "🟢🔴 LONG & SHORT (Single Entry)", None),
        ]

    def level_rows(self, levels, live_price):
        if not levels:
            return []

        def dist(p):
            return f"{(p - live_price) / live_price * 100:.2f}%" if live_price else "N/A"
        return [
            {"Level Name": "Daily 50 EMA", "Price": f"${levels['EMA50']:,.4f}", "Role in Strategy": "Reference trend EMA (Both Long & Short active)", "Distance from Live": dist(levels["EMA50"])},
            {"Level Name": "Daily 200 EMA", "Price": f"${levels['EMA200']:,.4f}", "Role in Strategy": "Macro reference EMA", "Distance from Live": dist(levels["EMA200"])},
            {"Level Name": "Daily ATR (14)", "Price": f"${levels['ATR']:,.4f}", "Role in Strategy": "Average daily range used to size the manipulation move", "Distance from Live": "—"},
            {"Level Name": "25% ATR Threshold", "Price": f"${levels['ATR25']:,.4f}", "Role in Strategy": "Minimum 1-3 candle 15m flush / spike size to arm a setup", "Distance from Live": "—"},
        ]

    # ---- backtest ----
    def prepare_backtest(self, df, df_daily):
        d = daily_sma_atr(df_daily.reset_index(drop=True))
        stats = {}
        for i in range(1, len(d)):
            prev = d.iloc[i - 1]
            if pd.isna(prev["EMA50"]) or pd.isna(prev["ATR"]):
                continue
            bias = classify_daily_ema_bias(float(prev["close"]), float(prev["EMA50"]), float(prev["EMA200"]))
            stats[d.iloc[i]["date_str"]] = {"atr": float(prev["ATR"]), "bias": bias}
        return {"daily": stats}

    def backtest_has_context(self, candle, ctx):
        return candle["date_str"] in ctx["daily"]

    def backtest_entry(self, idx, candle, ctx, records):
        day = ctx["daily"][candle["date_str"]]
        return detect_atr_reversal(records, idx, day["atr"], day["bias"])


# ----------------------------------------------------------------------------------------------
# Strategy 3: 9 EMA Touch & Confirm Retest (Fallback when Strategies 1 & 2 have no setup)
# ----------------------------------------------------------------------------------------------
def _has_confirmed_ema9_cross(recs, k: int, direction: str, atr: float = 0.0, max_lookback: int = 12) -> int | None:
    """
    Checks whether a confirmed 9 EMA cross (2 consecutive closes on the new side of EMA9 after crossing
    from the opposite side, driven by or following a >=20% Daily ATR move in the recent window) occurred
    at some index `m` in `[k - max_lookback, k - 1]`, and price has stayed on that side of EMA9 until `k`.
    Never triggers on the cross candle `m` itself (`m <= k - 1`).
    """
    if k < 4 or not atr or atr <= 0:
        return None
    # Require a >=20% Daily ATR 1-to-3 candle move in the recent window [k - 18, k - 1]
    win_start = max(0, k - 18)
    has_atr20_move = False
    for idx_w in range(win_start, k):
        w_slice = recs[max(win_start, idx_w - 2):idx_w + 1]
        hi_w = max(float(x["high"]) for x in w_slice)
        lo_w = min(float(x["low"]) for x in w_slice)
        if (hi_w - lo_w) >= 0.20 * atr:
            has_atr20_move = True
            break
    if not has_atr20_move:
        return None

    start_m = max(2, k - max_lookback)
    for m in range(k - 1, start_m - 1, -1):
        c_m = float(recs[m]["close"])
        e_m = float(recs[m]["EMA9"])
        c_m1 = float(recs[m - 1]["close"])
        e_m1 = float(recs[m - 1]["EMA9"])
        c_m2 = float(recs[m - 2]["close"])
        e_m2 = float(recs[m - 2]["EMA9"])
        if direction == "LONG":
            crossed_up = (c_m2 <= e_m2) and (c_m1 > e_m1) and (c_m > e_m)
            if crossed_up:
                invalidated = False
                for t in range(m + 1, k):
                    if float(recs[t]["close"]) < float(recs[t]["EMA9"]) * 0.998:
                        invalidated = True
                        break
                if not invalidated:
                    return m
        else:
            crossed_dn = (c_m2 >= e_m2) and (c_m1 < e_m1) and (c_m < e_m)
            if crossed_dn:
                invalidated = False
                for t in range(m + 1, k):
                    if float(recs[t]["close"]) > float(recs[t]["EMA9"]) * 1.002:
                        invalidated = True
                        break
                if not invalidated:
                    return m
    return None


def _is_ema9_touch_and_confirm(recs, k: int, direction: str, atr: float) -> bool:
    """True if candle k (after an earlier confirmed 9 EMA cross) touches 9 EMA and confirms rejection."""
    if k < 2:
        return False
    cur = recs[k]
    prev = recs[k - 1]
    c_open = float(cur["open"])
    c_high = float(cur["high"])
    c_low = float(cur["low"])
    c_close = float(cur["close"])
    ema9 = float(cur["EMA9"])
    p_high = float(prev["high"])
    p_low = float(prev["low"])
    p_close = float(prev["close"])
    p_ema9 = float(prev["EMA9"])
    c_range = c_high - c_low

    # Do not enter on an overextended >=20% Daily ATR separator candle
    if atr and atr > 0:
        if c_range >= 0.20 * atr or abs(c_close - ema9) >= 0.20 * atr:
            return False

    if direction == "LONG":
        touched = (c_low <= ema9 * 1.0008 and c_high >= ema9) or (p_low <= p_ema9 * 1.0008 and p_close >= p_ema9 * 0.999)
        confirmed = (c_close > ema9) and (c_close > c_open) and (c_close > p_close)
        return bool(touched and confirmed)
    else:
        touched = (c_high >= ema9 * 0.9992 and c_low <= ema9) or (p_high >= p_ema9 * 0.9992 and p_close <= p_ema9 * 1.001)
        confirmed = (c_close < ema9) and (c_close < c_open) and (c_close < p_close)
        return bool(touched and confirmed)


def detect_ema9_retest_entry(recs, k: int, atr: float, box: dict | None = None, ema50_15m: float = 0.0):
    """
    Strategy 3 Fallback Entry (Upgraded with 4 Live-Trade Post-Mortem Protections):
      1. Earlier confirmed 9 EMA cross (2 consecutive closes across 9 EMA) — never enters on the cross itself.
      2. A subsequent candle `k` pulls back to touch the 9 EMA and confirms in the new direction.
      3. First retest since the confirmed cross (`one trade per confirmed cross`), within <=30% Daily ATR of cross origin.
      4. Daily 50 & 200 EMA Trend Bias Filter: BEARISH -> SHORT only; BULLISH -> LONG only; NEUTRAL -> both.
      5. Daily Box [RL, RH] Outer 20% Exhaustion Guard: no SHORT in bottom 20% of [RL, RH]; no LONG in top 20% of [RL, RH].
      6. Structural 1-Hour (12x5m) Swing + 5m 50 EMA SL Anchor (min 1.0% distance from entry).
      7. Cap TP1 inside opposing 15m 50 EMA, Box MID, or RL/RH/SL/SH support/resistance floor.
    """
    if k < 3 or not atr or atr <= 0:
        return None

    daily_bias = ""
    rh = rl = sh = sl_box = mid = 0.0
    if isinstance(box, dict) and box:
        raw_bias = str(box.get("trend_bias") or box.get("bias") or "").upper()
        if "BEARISH" in raw_bias:
            daily_bias = "BEARISH"
        elif "BULLISH" in raw_bias:
            daily_bias = "BULLISH"
        elif raw_bias:
            daily_bias = "NEUTRAL"
        rh = float(box.get("RH", 0.0) or 0.0)
        rl = float(box.get("RL", 0.0) or 0.0)
        sh = float(box.get("SH", 0.0) or 0.0)
        sl_box = float(box.get("SL", 0.0) or 0.0)
        mid = float(box.get("MID", 0.0) or 0.0)

    for direction in ("LONG", "SHORT"):
        # Improvement 2: Strict Daily 50 & 200 EMA Trend Bias Filter
        if daily_bias == "BEARISH" and direction != "SHORT":
            continue
        if daily_bias == "BULLISH" and direction != "LONG":
            continue

        cross_idx = _has_confirmed_ema9_cross(recs, k, direction, atr=atr)
        if cross_idx is None:
            continue
        if not _is_ema9_touch_and_confirm(recs, k, direction, atr):
            continue
        # Only take the FIRST touch-and-confirm after `cross_idx`
        if any(_is_ema9_touch_and_confirm(recs, m, direction, atr) for m in range(cross_idx + 1, k)):
            continue

        cur = recs[k]
        entry = float(cur["close"])
        ema9 = float(cur["EMA9"])

        # Improvement 3A: Overextended Cross-Origin Distance Guard (<= 30% Daily ATR from cross close)
        cross_close = float(recs[cross_idx].get("close", entry))
        if abs(entry - cross_close) > 0.30 * atr:
            continue

        # Improvement 3B: Daily Box [RL, RH] Outer 20% Exhaustion Guard
        if rh > rl > 0:
            box_span = rh - rl
            if direction == "SHORT" and entry <= (rl + 0.20 * box_span):
                continue
            if direction == "LONG" and entry >= (rh - 0.20 * box_span):
                continue

        # Improvement 1: 1-Hour (12x5m) Structural Swing + 5m 50 EMA Stop Loss Anchor (min 1.0% buffer)
        win12 = recs[max(0, k - 11):k + 1]
        ema50_5m = float(cur.get("EMA50") or ema9)
        tp1_move = max(min(0.35 * atr, entry * 0.015), entry * 0.0068)

        if direction == "LONG":
            swing_low_12 = min(float(x["low"]) for x in win12)
            near_ema50_low = ema50_5m if (0 < ema50_5m < entry and (entry - ema50_5m) <= entry * 0.012) else swing_low_12
            anchor_low = min(swing_low_12, near_ema50_low, ema9)
            struct_stop = min(anchor_low * (1 - SL_BUFFER), entry * 0.990)
            struct_tp1 = entry + tp1_move
            struct_tp2 = entry + max(0.80 * atr, tp1_move * 2.2)

            # Improvement 4 (LONG): Cap TP1 inside opposing 15m 50 EMA, Box MID, or RH/SH resistance ceiling
            if rh > entry:
                struct_tp1 = min(struct_tp1, rh * 0.9985)
            elif sh > entry >= rh > 0:
                struct_tp1 = min(struct_tp1, sh * 0.9975)
            for ceil_lvl in (float(ema50_15m or 0.0), mid):
                if ceil_lvl > 0 and (ceil_lvl * 0.999) >= (entry * 1.0062) and (ceil_lvl * 0.999) < struct_tp1:
                    struct_tp1 = ceil_lvl * 0.999
        else:
            swing_high_12 = max(float(x["high"]) for x in win12)
            near_ema50_high = ema50_5m if (ema50_5m > entry and (ema50_5m - entry) <= entry * 0.012) else swing_high_12
            anchor_high = max(swing_high_12, near_ema50_high, ema9)
            struct_stop = max(anchor_high * (1 + SL_BUFFER), entry * 1.010)
            struct_tp1 = entry - tp1_move
            struct_tp2 = entry - max(0.80 * atr, tp1_move * 2.2)

            # Improvement 4 (SHORT): Cap TP1 inside opposing 15m 50 EMA, Box MID, or RL/SL support floor
            if 0 < rl < entry:
                struct_tp1 = max(struct_tp1, rl * 1.0015)
            elif 0 < sl_box < entry <= rl:
                struct_tp1 = max(struct_tp1, sl_box * 1.0025)
            for floor_lvl in (float(ema50_15m or 0.0), mid):
                if floor_lvl > 0 and (floor_lvl * 1.001) <= (entry * 0.9938) and (floor_lvl * 1.001) > struct_tp1:
                    struct_tp1 = floor_lvl * 1.001

        plan = build_single_entry_runner_plan(
            direction, entry, struct_stop, struct_tp1, struct_tp2,
            leverage=DEFAULT_LEVERAGE, tp1_ref_name="9 EMA Pullback Target",
        )
        if not plan:
            continue
        return {
            "direction": direction,
            "entry": entry,
            "entry2_sweep": 0.0,
            "stop": plan["stop"],
            "tp1": plan["tp1"],
            "tp2": plan["tp2"],
            "tp1_label": plan["tp1_label"],
            "tp2_label": plan["tp2_label"],
            "reason": f"Confirmed 9 EMA Cross -> Subsequent 9 EMA Touch & {direction} Rejection",
            "strategy_tag": "Strategy 3 (9 EMA Retest)",
        }
    return None


class Ema9RetestStrategy(Strategy):
    id = "ema9_retest"
    name = "9 EMA Touch & Confirm (Fallback)"
    short = "9EMA Retest"
    timeframe = "5m Confirmed 9 EMA Cross -> Subsequent 5m 9 EMA Touch & Rejection"
    description = (
        "Strategy 3 Fallback Entry & Active Trade Exit Engine: "
        "Only takes a new trade when Strategies 1 & 2 have no setup. "
        "Does NOT enter immediately on a 9 EMA cross; waits for a confirmed 5m 9 EMA cross (2 consecutive closes) "
        "followed by a later 5m candle that touches the 9 EMA and confirms rejection (<20% Daily ATR), "
        "filtered by Daily 50/200 EMA Trend Bias, Daily Box outer-20% exhaustion guard, and 12-candle structural SL."
    )
    daily_warmup_days = 1000
    tp1_name, tp2_name = "TP1 (50% Book)", "50% Runner (15m Trail + 9 EMA / 20% ATR Exit)"
    uses_live_price = False

    def compute_levels(self, pair):
        box_lvls = eng.calculate_daily_box_levels(pair)
        d = eng.fetch_coindcx_candles(pair=pair, interval="1d", limit=1000, sync_live_price=False)
        if d.empty or len(d) < SMA_PERIOD + 2:
            return box_lvls
        d_comp = daily_sma_atr(d.iloc[:-1].reset_index(drop=True))
        last_comp = d_comp.iloc[-1]
        if pd.isna(last_comp["ATR"]):
            return box_lvls
        close = float(last_comp["close"])
        atr = float(last_comp["ATR"])
        ema50_d = float(last_comp["EMA50"])
        ema200_d = float(last_comp["EMA200"])
        trend_bias = classify_daily_ema_bias(close, ema50_d, ema200_d)
        df5 = _closed_5m(pair, 40)
        ema9_5m = float(df5["EMA9"].iloc[-1]) if (not df5.empty and "EMA9" in df5) else close
        df15 = _closed_15m(pair, 60)
        ema50_15m = float(df15["EMA50"].iloc[-1]) if (not df15.empty and "EMA50" in df15) else close
        base = dict(box_lvls) if isinstance(box_lvls, dict) else {}
        base.update({
            "EMA9_5M": eng.round_asset_price(ema9_5m, close),
            "EMA50_15M": eng.round_asset_price(ema50_15m, close),
            "ATR": round(atr, 6),
            "ATR20": round(0.20 * atr, 6),
            "daily_close": eng.round_asset_price(close, close),
            "trend_bias": base.get("trend_bias") or trend_bias,
            "bias": base.get("bias") or trend_bias,
            "prev_day_date": datetime.fromtimestamp(last_comp["timestamp"] / 1000, tz=IST).strftime("%Y-%m-%d"),
        })
        return base

    def evaluate_signal(
        self,
        pair,
        levels=None,
        margin_inr=100000,
        leverage=DEFAULT_LEVERAGE,
        usd_inr=85.0,
        allow_box_flip: bool = False,
    ):
        levels = levels or self.compute_levels(pair)
        if not levels:
            return None
        if "RH" not in levels or "trend_bias" not in levels:
            try:
                box_extra = eng.calculate_daily_box_levels(pair) or {}
                merged = dict(box_extra)
                merged.update(levels)
                levels = merged
            except Exception:
                pass
        df5 = _closed_5m(pair, 60)
        if df5.empty or len(df5) < 6:
            return None
        recs5 = df5.to_dict("records")
        last_c5 = recs5[-1]
        ema50_15m = float(levels.get("EMA50_15M", 0.0) or 0.0)
        if ema50_15m <= 0:
            df15 = _closed_15m(pair, 60)
            if not df15.empty and "EMA50" in df15:
                ema50_15m = float(df15["EMA50"].iloc[-1])
        session = eng.get_current_session_info(datetime.now(IST))
        candle_time = datetime.fromtimestamp(last_c5["timestamp"] / 1000, tz=IST).strftime("%H:%M IST")
        entry_px = float(last_c5["close"])

        out = {
            "timestamp": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            "candle_evaluated": f"5m 9 EMA Touch & Confirm ({candle_time}) [{session['emoji']} {session['name']}]",
            "session": session, "session_name": f"{session['emoji']} {session['name']}",
            "is_prime_session": session["is_prime"], "is_us_open_candle": session["session_id"] == "NEW_YORK",
            "pair": pair, "levels": levels, "candle_ts": int(last_c5["timestamp"]),
            "signal": "NEUTRAL", "signal_kind": None, "trigger_zone": None, "trigger_reason": "",
            "setup": f"WAIT / WATCHING 5m 9 EMA (${levels.get('EMA9_5M', entry_px):,.4f}) for post-cross touch & confirmation",
            "entry": entry_px, "entry2_sweep": 0.0, "stop_loss": 0.0, "tp1": entry_px, "tp2": entry_px,
        }
        out.update(position_metrics(pair, entry_px, 0.0, entry_px, entry_px, margin_inr, leverage, usd_inr, entry2_sweep=0.0))

        sig3 = detect_ema9_retest_entry(recs5, len(recs5) - 1, float(levels["ATR"]), box=levels, ema50_15m=ema50_15m)
        if sig3:
            direction = sig3["direction"]
            word = "BUY (Long)" if direction == "LONG" else "SELL (Short)"
            e = eng.round_asset_price(sig3["entry"], sig3["entry"])
            sl = eng.round_asset_price(sig3["stop"], e)
            tp1 = eng.round_asset_price(sig3["tp1"], e)
            tp2 = eng.round_asset_price(sig3["tp2"], e)
            out.update({
                "signal": direction,
                "signal_kind": "EMA9_RETEST",
                "trigger_zone": "5m 9 EMA Retest",
                "trigger_reason": sig3["reason"],
                "setup": f"{word}: 5m 9 EMA Touch & Confirm (Fallback) - {sig3['reason']}",
                "entry": e, "entry2_sweep": 0.0, "stop_loss": sl, "tp1": tp1, "tp2": tp2,
            })
            out.update(position_metrics(pair, e, sl, tp1, tp2, margin_inr, leverage, usd_inr, entry2_sweep=0.0))
        return self._stamp(out)

    def prepare_backtest(self, df, df_daily):
        d = daily_sma_atr(df_daily.reset_index(drop=True))
        ema50_15m_list = df["close"].ewm(span=50, adjust=False).mean().tolist() if (df is not None and not df.empty) else []
        stats = {}
        for i in range(1, len(d)):
            prev = d.iloc[i - 1]
            if pd.isna(prev["ATR"]):
                continue
            rh = float(prev["high"])
            rl = float(prev["low"])
            prev_close = float(prev["close"])
            ema50_d = float(prev["EMA50"])
            ema200_d = float(prev["EMA200"])
            mid = (rh + rl) / 2.0
            bias = classify_daily_ema_bias(prev_close, ema50_d, ema200_d)
            swing = eng.compute_box_swing_levels(d.iloc[max(0, i - 30):i])
            stats[d.iloc[i]["date_str"]] = {
                "atr": float(prev["ATR"]),
                "RH": eng.round_asset_price(rh),
                "RL": eng.round_asset_price(rl),
                "MID": eng.round_asset_price(mid, rh),
                "SH": eng.round_asset_price(swing["SH"], rh),
                "SL": eng.round_asset_price(swing["SL"], rl),
                "EMA50": eng.round_asset_price(ema50_d, rh),
                "EMA200": eng.round_asset_price(ema200_d, rh),
                "bias": bias,
                "trend_bias": bias,
            }

        # Use 5m candles attached to df.attrs["df_5m"] when available; otherwise compute EMA9/EMA50 on df
        df_5m = df.attrs.get("df_5m") if hasattr(df, "attrs") else None
        sub5_by_15m = {}
        recs5 = []
        if df_5m is not None and not df_5m.empty:
            c5 = df_5m.copy().reset_index(drop=True)
            if "EMA9" not in c5:
                c5["EMA9"] = c5["close"].ewm(span=9, adjust=False).mean()
            if "EMA50" not in c5:
                c5["EMA50"] = c5["close"].ewm(span=50, adjust=False).mean()
            recs5 = c5.to_dict("records")
            for idx5, r5 in enumerate(recs5):
                bucket = (int(r5["timestamp"]) // 900000) * 900000
                sub5_by_15m.setdefault(bucket, []).append(idx5)
        else:
            c15 = df.copy().reset_index(drop=True)
            c15["EMA9"] = c15["close"].ewm(span=9, adjust=False).mean()
            if "EMA50" not in c15:
                c15["EMA50"] = c15["close"].ewm(span=50, adjust=False).mean()
            recs5 = c15.to_dict("records")
            for idx15, r15 in enumerate(recs5):
                bucket = (int(r15["timestamp"]) // 900000) * 900000
                sub5_by_15m[bucket] = [idx15]

        return {"daily": stats, "recs5": recs5, "sub5_by_15m": sub5_by_15m, "ema50_15m": ema50_15m_list}

    def backtest_has_context(self, candle, ctx):
        return candle["date_str"] in ctx["daily"]

    def backtest_entry(self, idx, candle, ctx, records):
        day = ctx["daily"].get(candle["date_str"])
        if not day:
            return None
        atr = day["atr"]
        ema50_15m = float(ctx["ema50_15m"][idx]) if idx < len(ctx.get("ema50_15m", [])) else float(day.get("MID", 0.0) or 0.0)
        bucket = (int(candle["timestamp"]) // 900000) * 900000
        idx5_list = ctx.get("sub5_by_15m", {}).get(bucket, [])
        recs5 = ctx.get("recs5", [])
        for k5 in idx5_list:
            sig = detect_ema9_retest_entry(recs5, k5, atr, box=day, ema50_15m=ema50_15m)
            if sig:
                return sig
        return None


# ----------------------------------------------------------------------------------------------
# Combined Priority Strategy (Strategy 1 -> Strategy 2 -> Strategy 3 Fallback)
# ----------------------------------------------------------------------------------------------
class CombinedPriorityStrategy(Strategy):
    id = "combined"
    name = "Combined (1: Box -> 2: ATR Rev -> 3: 9 EMA Fallback)"
    short = "Combined 1->2->3"
    timeframe = "15m Box & ATR Reversal + 5m 9 EMA Touch-Retest Fallback"
    description = (
        "Evaluates Strategy 1 (15m Box Sweep / Daily 50 EMA Rejection) first, "
        "then Strategy 2 (1-Candle 25% ATR Reversal, Long & Short, Single Entry), "
        "and ONLY falls back to Strategy 3 (5m Confirmed 9 EMA Cross -> 9 EMA Touch & Confirm) "
        "when Strategies 1 & 2 yield no setup."
    )
    daily_warmup_days = 1000  # match live 1000-candle Daily EMA200
    tp1_name, tp2_name = "TP1 (50% Book Nearer of MID / 15m 50 EMA)", "50% Runner (15m Trail + 9 EMA / 20% ATR Exit)"
    uses_live_price = True

    def __init__(self, include_strategy3_entry: bool = True):
        self.s1 = BoxTheorySweep()
        self.s2 = AtrReversal()
        self.s3 = Ema9RetestStrategy()
        self.include_strategy3_entry = include_strategy3_entry

    def compute_levels(self, pair):
        return self.s1.compute_levels(pair)

    def evaluate_signal(
        self,
        pair,
        levels=None,
        margin_inr=100000,
        leverage=DEFAULT_LEVERAGE,
        usd_inr=85.0,
        allow_box_flip: bool = False,
    ):
        sig1 = self.s1.evaluate_signal(pair, levels, margin_inr, leverage, usd_inr)
        if sig1 and sig1.get("signal") in ("LONG", "SHORT"):
            return sig1
        sig2 = self.s2.evaluate_signal(pair, None, margin_inr, leverage, usd_inr)
        if sig2 and sig2.get("signal") in ("LONG", "SHORT"):
            return sig2
        if self.include_strategy3_entry:
            sig3 = self.s3.evaluate_signal(pair, None, margin_inr, leverage, usd_inr)
            if sig3 and sig3.get("signal") in ("LONG", "SHORT"):
                return sig3
        return sig1

    def prepare_backtest(self, df, df_daily):
        ctx1 = self.s1.prepare_backtest(df, df_daily)
        ctx2 = self.s2.prepare_backtest(df, df_daily)
        ctx3 = self.s3.prepare_backtest(df, df_daily)
        return {
            "ctx1": ctx1,
            "ctx2": ctx2,
            "ctx3": ctx3,
            "boxes": ctx1["boxes"],
            "s1_s2_days": set(),
            "s3_days": set(),
        }

    def backtest_has_context(self, candle, ctx):
        return self.s1.backtest_has_context(candle, ctx["ctx1"])

    def backtest_entry(self, idx, candle, ctx, records):
        day_str = candle["date_str"]
        # Priority 1: Strategy 1 (Box Theory 15m)
        e1 = self.s1.backtest_entry(idx, candle, ctx["ctx1"], records)
        if e1:
            ctx["s1_s2_days"].add(day_str)
            return e1
        # Priority 2: Strategy 2 (1-Candle 25% ATR Reversal, Long & Short, Single Entry)
        if self.s2.backtest_has_context(candle, ctx["ctx2"]):
            e2 = self.s2.backtest_entry(idx, candle, ctx["ctx2"], records)
            if e2:
                ctx["s1_s2_days"].add(day_str)
                return e2
        # Priority 3: Strategy 3 Fallback (ONLY if Strategies 1 & 2 have yielded no setup on this day, max 1 fallback per day)
        if (
            self.include_strategy3_entry
            and day_str not in ctx["s1_s2_days"]
            and day_str not in ctx["s3_days"]
            and self.s3.backtest_has_context(candle, ctx["ctx3"])
        ):
            e3 = self.s3.backtest_entry(idx, candle, ctx["ctx3"], records)
            if e3:
                ctx["s3_days"].add(day_str)
                return e3
        return None


# ----------------------------------------------------------------------------------------------
# Strategy 4: 15m 50/200 EMA Pullback Strategy (Trending Continuation -> RL / RH Target)
# ----------------------------------------------------------------------------------------------
def _compute_warmed_15m_emas(df_sub: pd.DataFrame) -> tuple[list[float], list[float]]:
    """Computes 15m EMA50 and EMA200 using extended pre-window history if attached in df_sub.attrs['df_full_15m']."""
    df_full = df_sub.attrs.get("df_full_15m") if hasattr(df_sub, "attrs") else None
    if df_full is not None and not df_full.empty and len(df_full) >= len(df_sub):
        e50 = df_full["close"].ewm(span=50, adjust=False).mean()
        e200 = df_full["close"].ewm(span=200, adjust=False).mean()
        tail_n = len(df_sub)
        return e50.iloc[-tail_n:].tolist(), e200.iloc[-tail_n:].tolist()
    return (
        df_sub["close"].ewm(span=50, adjust=False).mean().tolist(),
        df_sub["close"].ewm(span=200, adjust=False).mean().tolist(),
    )


def _compute_warmed_15m_ribbon_and_atr(df_sub: pd.DataFrame) -> tuple[list[float], list[float], list[float]]:
    """Computes warmed 15m EMA9, EMA21, and Wilder ATR14 with 100% live <-> backtest parity."""
    df_full = df_sub.attrs.get("df_full_15m") if hasattr(df_sub, "attrs") else None
    src = df_full if (df_full is not None and not df_full.empty and len(df_full) >= len(df_sub)) else df_sub
    cl = src["close"].astype(float)
    hi = src["high"].astype(float)
    lo = src["low"].astype(float)
    prev_cl = cl.shift(1).fillna(cl)
    tr = pd.concat([(hi - lo), (hi - prev_cl).abs(), (lo - prev_cl).abs()], axis=1).max(axis=1)
    e9 = cl.ewm(span=9, adjust=False).mean()
    e21 = cl.ewm(span=21, adjust=False).mean()
    atr14 = tr.ewm(alpha=1.0 / 14.0, adjust=False).mean()
    tail_n = len(df_sub)
    return e9.iloc[-tail_n:].tolist(), e21.iloc[-tail_n:].tolist(), atr14.iloc[-tail_n:].tolist()


def _htf_1h_ema_trend_series_from_15m(df_sub: pd.DataFrame) -> list[str]:
    """Causal 1H EMA50/EMA200 trend ("BULL" / "BEAR" / "FLAT") aligned to each 15m row (completed 1H bars only)."""
    df_full = df_sub.attrs.get("df_full_15m") if hasattr(df_sub, "attrs") else None
    src = df_full if (df_full is not None and not df_full.empty and len(df_full) >= len(df_sub)) else df_sub
    ts = pd.to_numeric(src["timestamp"], errors="coerce").fillna(0).astype("int64")
    h_start = (ts // 3600000) * 3600000
    grp = pd.DataFrame({"h": h_start, "close": src["close"].astype(float)}).groupby("h", sort=True)["close"]
    h = pd.DataFrame({"close": grp.last(), "n": grp.size()})
    h = h[h["n"] >= 4]
    if h.empty:
        return ["FLAT"] * len(df_sub)
    e50 = h["close"].ewm(span=50, adjust=False).mean().to_numpy()
    e200 = h["close"].ewm(span=200, adjust=False).mean().to_numpy()
    trend = np.where(e50 > e200, "BULL", np.where(e50 < e200, "BEAR", "FLAT"))
    h_close_ts = h.index.to_numpy(dtype=np.int64) + 3600000
    sub_close_ts = pd.to_numeric(df_sub["timestamp"], errors="coerce").fillna(0).astype("int64").to_numpy() + 900000
    pos = np.searchsorted(h_close_ts, sub_close_ts, side="right") - 1
    return [str(trend[i]) if i >= 0 else "FLAT" for i in pos]


def _live_1h_ema_trend(pair: str) -> str:
    """Live closed-1H EMA50/EMA200 trend ("BULL" / "BEAR" / "FLAT") for `pair`."""
    try:
        d1h = eng.fetch_coindcx_candles(pair=pair, interval="1h", limit=300, sync_live_price=False)
        if d1h is None or d1h.empty:
            return "FLAT"
        closed = d1h[d1h["timestamp"].astype("int64") + 3600000 <= int(time.time() * 1000)]
        if len(closed) < 50:
            return "FLAT"
        e50 = float(closed["close"].ewm(span=50, adjust=False).mean().iloc[-1])
        e200 = float(closed["close"].ewm(span=200, adjust=False).mean().iloc[-1])
        return "BULL" if e50 > e200 else ("BEAR" if e50 < e200 else "FLAT")
    except Exception:
        return "FLAT"


def _htf_trend_allows(direction: str, htf_trend: str) -> bool:
    d = str(direction or "").upper()
    return (d == "LONG" and htf_trend == "BULL") or (d == "SHORT" and htf_trend == "BEAR")


EMA50_200_MAX_SL_DIST_PCT = 5.0  # Option A: 5.0% disaster SL cap when 15m 200 EMA gap exceeds 5%
EMA50_200_MIN_RIBBON_ATR_MULT = 0.50  # P4 Anti-Tangle Guard: Ribbon(9,21,50) >= 0.50 x 15m ATR14


def _detect_ema50_200_setup(
    recs15: list[dict],
    idx: int,
    box: dict,
    ema50_val: float,
    ema200_val: float,
    prior_e50: list[float],
    prior_e200: list[float],
    allow_bear: bool = True,
    allow_bull: bool = True,
    ema9_val: float | None = None,
    ema21_val: float | None = None,
    atr14_val: float | None = None,
) -> dict | None:
    """
    Shared 15m 50/200 EMA Pullback detection (100% live <-> backtest parity):
      - P4 Anti-Tangle Guard: requires 15m EMA 9/21/50 ribbon width >= 0.50 x ATR14 so compressed/post-reversal
        coils (where 9/21/50 collapse together) are skipped.
      - Bearish Daily Bias -> SHORT when 15m EMA50 < EMA200, price pulls up from below into [50, 200] EMA,
        and 15m candle rejects back below EMA50. SL placed above max(15m EMA200, reach_high) (capped at 5.0%); TP2 = RL.
      - Bullish Daily Bias -> LONG (Mirror Replica) when 15m EMA50 > EMA200, price pulls down from above
        into [200, 50] EMA, and 15m candle rejects back above EMA50. SL placed below min(15m EMA200, reach_low) (capped at 5.0%); TP2 = RH.
    """
    if idx < 6 or not box or len(prior_e50) < 4 or len(prior_e200) < 4:
        return None
    bias = str(box.get("trend_bias") or box.get("bias") or "").upper()
    if bias not in ("BEARISH", "BULLISH"):
        return None

    rh = float(box.get("RH", 0.0) or 0.0)
    rl = float(box.get("RL", 0.0) or 0.0)
    e50 = float(ema50_val or 0.0)
    e200 = float(ema200_val or 0.0)
    if rh <= 0 or rl <= 0 or e50 <= 0 or e200 <= 0:
        return None

    candle = recs15[idx]
    prev = recs15[idx - 1]
    prior = recs15[idx - len(prior_e50):idx]

    # P4 Anti-Tangle Guard: skip compressed/coiled 9/21/50 EMA ribbons (< 0.50 x 15m ATR14)
    _e9_v = float(ema9_val) if ema9_val is not None else float(candle.get("EMA9", 0.0) or 0.0)
    _e21_v = float(ema21_val) if ema21_val is not None else float(candle.get("EMA21", 0.0) or 0.0)
    _atr_v = float(atr14_val) if atr14_val is not None else float(candle.get("ATR14", 0.0) or 0.0)
    _ribbon_atr_ratio = None
    if _e9_v > 0 and _e21_v > 0 and _atr_v > 0:
        _ribbon_w = max(_e9_v, _e21_v, e50) - min(_e9_v, _e21_v, e50)
        _ribbon_atr_ratio = round(_ribbon_w / _atr_v, 2)
        if _ribbon_w < (EMA50_200_MIN_RIBBON_ATR_MULT * _atr_v):
            return None

    c_open = float(candle.get("open", candle["close"]))
    c_high = float(candle["high"])
    c_low = float(candle["low"])
    c_close = float(candle["close"])
    c_rng = c_high - c_low
    p_high = float(prev["high"])
    p_low = float(prev["low"])
    p_close = float(prev["close"])

    if allow_bear and bias == "BEARISH" and e50 < e200:
        below_cnt = sum(1 for r, em in zip(prior, prior_e50) if float(r["close"]) < float(em))
        above_e200_cnt = sum(1 for r, em2 in zip(prior, prior_e200) if float(r["close"]) > float(em2))
        if below_cnt >= 3 and above_e200_cnt <= 1:
            reach_high = max(c_high, p_high)
            if reach_high >= e50 * 0.9995 and reach_high <= e200 * 1.004:
                u_wick = c_high - max(c_open, c_close)
                bear_rej = (
                    c_close < e50
                    and c_close < c_open
                    and ((c_close < p_close) or (c_rng > 0 and (u_wick / c_rng) >= 0.35))
                )
                if bear_rej and rl < c_close * 0.992:
                    lb = min(idx, 12)
                    loc_low_3h = min(float(recs15[k]["low"]) for k in range(idx - lb, idx))
                    room_3h = c_close - loc_low_3h
                    # 3h Structure Guard (v33): skip shorting directly into a 3h local double-bottom (<0.45% room)
                    if room_3h >= c_close * 0.0045:
                        stop_px = max(e200, reach_high) * 1.0025
                        max_short_sl = c_close * (1.0 + EMA50_200_MAX_SL_DIST_PCT / 100.0)
                        if stop_px > max_short_sl:
                            stop_px = max_short_sl
                        if ((stop_px - c_close) / c_close) * 100.0 < 0.30:
                            stop_px = c_close * 1.004
                        rew_dist = c_close - rl
                        tp1_dist = min(rew_dist * 0.50, c_close * 0.020)
                        tp1_src_lbl = "Mid(Entry,RL)"
                        # 3h Structure-Capped TP1: book 50% right above 3h local swing low before support bounces
                        if room_3h >= c_close * 0.008 and room_3h < tp1_dist:
                            tp1_dist = max(c_close * 0.008, room_3h * 0.94)
                            tp1_src_lbl = "3h-SwingLow"
                        if tp1_dist >= c_close * 0.006:
                            tp1_px = c_close - tp1_dist
                            tp1_roe = round((tp1_dist / c_close) * DEFAULT_LEVERAGE * 100.0, 1)
                            tp2_roe = round((rew_dist / c_close) * DEFAULT_LEVERAGE * 100.0, 1)
                            return {
                                "direction": "SHORT",
                                "entry": c_close,
                                "entry2_sweep": 0.0,
                                "stop": stop_px,
                                "tp1": tp1_px,
                                "tp2": rl,
                                "tp1_label": f"50% Book {tp1_src_lbl} ({tp1_roe:.1f}% ROE -> Profit-Lock SL)",
                                "tp2_label": f"50% Runner @ RL (Halfway Ratchet, ref {tp2_roe:.0f}% ROE)",
                                "reason": f"Bear 15m 50<200 EMA Pullback Rejection -> RL (TP1: {tp1_src_lbl})",
                                "trigger_zone": "15m 50/200 EMA CEILING",
                                "strategy_tag": "Strategy 4 (15m 50/200 EMA)",
                                "ema50_15m": e50,
                                "ema200_15m": e200,
                            }

    if allow_bull and bias == "BULLISH" and e50 > e200:
        above_cnt = sum(1 for r, em in zip(prior, prior_e50) if float(r["close"]) > float(em))
        below_e200_cnt = sum(1 for r, em2 in zip(prior, prior_e200) if float(r["close"]) < float(em2))
        if above_cnt >= 3 and below_e200_cnt <= 1:
            reach_low = min(c_low, p_low)
            if reach_low <= e50 * 1.0005 and reach_low >= e200 * 0.996:
                l_wick = min(c_open, c_close) - c_low
                bull_rej = (
                    c_close > e50
                    and c_close > c_open
                    and ((c_close > p_close) or (c_rng > 0 and (l_wick / c_rng) >= 0.35))
                )
                if bull_rej and rh > c_close * 1.008:
                    lb = min(idx, 12)
                    loc_high_3h = max(float(recs15[k]["high"]) for k in range(idx - lb, idx))
                    room_3h = loc_high_3h - c_close
                    # 3h Structure Guard (v33): skip longing directly into a 3h local double-top (<0.45% room)
                    if room_3h >= c_close * 0.0045:
                        stop_px = min(e200, reach_low) * 0.9975
                        min_long_sl = c_close * (1.0 - EMA50_200_MAX_SL_DIST_PCT / 100.0)
                        if stop_px < min_long_sl:
                            stop_px = min_long_sl
                        if ((c_close - stop_px) / c_close) * 100.0 < 0.30:
                            stop_px = c_close * 0.996
                        rew_dist = rh - c_close
                        tp1_dist = min(rew_dist * 0.50, c_close * 0.020)
                        tp1_src_lbl = "Mid(Entry,RH)"
                        # 3h Structure-Capped TP1: book 50% right below 3h local swing high before resistance stalls
                        if room_3h >= c_close * 0.008 and room_3h < tp1_dist:
                            tp1_dist = max(c_close * 0.008, room_3h * 0.94)
                            tp1_src_lbl = "3h-SwingHigh"
                        if tp1_dist >= c_close * 0.006:
                            tp1_px = c_close + tp1_dist
                            tp1_roe = round((tp1_dist / c_close) * DEFAULT_LEVERAGE * 100.0, 1)
                            tp2_roe = round((rew_dist / c_close) * DEFAULT_LEVERAGE * 100.0, 1)
                            return {
                                "direction": "LONG",
                                "entry": c_close,
                                "entry2_sweep": 0.0,
                                "stop": stop_px,
                                "tp1": tp1_px,
                                "tp2": rh,
                                "tp1_label": f"50% Book {tp1_src_lbl} ({tp1_roe:.1f}% ROE -> Profit-Lock SL)",
                                "tp2_label": f"50% Runner @ RH (Halfway Ratchet, ref {tp2_roe:.0f}% ROE)",
                                "reason": f"Bull 15m 50>200 EMA Pullback Bounce -> RH (TP1: {tp1_src_lbl})",
                                "trigger_zone": "15m 50/200 EMA FLOOR",
                                "strategy_tag": "Strategy 4 (15m 50/200 EMA)",
                                "ema50_15m": e50,
                                "ema200_15m": e200,
                            }

    return None


class Ema50200PullbackStrategy(Strategy):
    id = "ema50_200"
    name = "15m 50/200 EMA Pullback"
    short = "15m 50/200 EMA"
    timeframe = "15m 50/200 EMA Pullback Rejection -> RL/RH (Single Entry)"
    description = (
        "Trending-market pullback continuation strategy: in Bearish Daily Bias (15m 50 < 200 EMA), shorts a "
        "pullback up into the 50/200 EMA ceiling that rejects back below 50 EMA with SL above 15m 200 EMA and "
        "TP2 at Range Low (RL). Mirror Long replica in Bullish Daily Bias (15m 50 > 200 EMA) targeting RH."
    )
    daily_warmup_days = 1000
    tp1_name, tp2_name = "TP1 (50% Book Mid)", "TP2 (50% Runner @ RL/RH)"
    uses_live_price = True

    def __init__(self, allow_bear: bool = True, allow_bull: bool = True):
        self.allow_bear = allow_bear
        self.allow_bull = allow_bull

    def compute_levels(self, pair):
        lv = eng.calculate_daily_box_levels(pair)
        if not lv:
            return None
        df15 = _closed_15m(pair, 30)
        if df15 is not None and not df15.empty:
            e50 = float(df15["EMA50"].iloc[-1])
            e200 = float(df15["EMA200"].iloc[-1])
            ref_px = float(lv.get("RH") or lv.get("daily_close") or e50)
            lv["EMA50_15m"] = eng.round_asset_price(e50, ref_px)
            lv["EMA200_15m"] = eng.round_asset_price(e200, ref_px)
            lv["ema_15m_trend"] = "BEAR (50 < 200)" if e50 < e200 else ("BULL (50 > 200)" if e50 > e200 else "FLAT")
        return lv

    def evaluate_signal(
        self,
        pair,
        levels=None,
        margin_inr=100000,
        leverage=DEFAULT_LEVERAGE,
        usd_inr=85.0,
        allow_box_flip: bool = False,
    ):
        levels = levels or self.compute_levels(pair)
        if not levels:
            return None
        df15 = _closed_15m(pair, 40)
        if df15.empty or len(df15) < 8:
            return None

        recs15 = df15.to_dict("records")
        idx = len(recs15) - 1
        cur = recs15[idx]
        e50 = float(cur["EMA50"])
        e200 = float(cur["EMA200"])
        ref_px = float(cur["close"])
        levels["EMA50_15m"] = eng.round_asset_price(e50, ref_px)
        levels["EMA200_15m"] = eng.round_asset_price(e200, ref_px)
        levels["ema_15m_trend"] = "BEAR (50 < 200)" if e50 < e200 else ("BULL (50 > 200)" if e50 > e200 else "FLAT")

        session = eng.get_current_session_info(datetime.now(IST))
        candle_time = datetime.fromtimestamp(cur["timestamp"] / 1000, tz=IST).strftime("%H:%M IST")
        out = {
            "timestamp": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            "candle_evaluated": f"15m ({candle_time}) [{session['emoji']} {session['name']}]",
            "session": session, "session_name": f"{session['emoji']} {session['name']}",
            "is_prime_session": session["is_prime"], "is_us_open_candle": session["session_id"] == "NEW_YORK",
            "pair": pair, "levels": levels, "candle_ts": int(cur["timestamp"]),
            "signal": "NEUTRAL", "signal_kind": None, "trigger_zone": None, "trigger_reason": "",
            "setup": (
                f"WAIT / NO TRADE (Bias: {levels.get('trend_bias', 'RANGE')} • "
                f"15m 50/200 EMA: {eng.round_asset_price(e50, ref_px)} / {eng.round_asset_price(e200, ref_px)})"
            ),
            "entry": ref_px, "entry2_sweep": 0.0, "stop_loss": 0.0, "tp1": 0.0, "tp2": 0.0,
        }
        out.update(position_metrics(pair, out["entry"], 0.0, out["entry"], out["entry"], margin_inr, leverage, usd_inr, entry2_sweep=0.0))

        prior = recs15[idx - 6:idx]
        prior_e50 = [float(r["EMA50"]) for r in prior]
        prior_e200 = [float(r["EMA200"]) for r in prior]
        sig = _detect_ema50_200_setup(
            recs15, idx, levels, e50, e200, prior_e50, prior_e200,
            allow_bear=self.allow_bear, allow_bull=self.allow_bull,
            ema9_val=float(cur.get("EMA9", 0.0) or 0.0) or None,
            ema21_val=float(cur.get("EMA21", 0.0) or 0.0) or None,
            atr14_val=float(cur.get("ATR14", 0.0) or 0.0) or None,
        )
        if sig and get_strategy_tuning().get("ema50_200_htf_1h_trend"):
            _htf = _live_1h_ema_trend(pair)
            if not _htf_trend_allows(sig.get("direction"), _htf):
                out["setup"] = f"WAIT: 15m 50/200 EMA {sig.get('direction')} blocked by 1H 50/200 trend ({_htf})"
                sig = None
        if sig:
            e_px = eng.round_asset_price(sig["entry"], ref_px)
            sl_px = eng.round_asset_price(sig["stop"], ref_px)
            tp1_px = eng.round_asset_price(sig["tp1"], ref_px)
            tp2_px = eng.round_asset_price(sig["tp2"], ref_px)
            out.update({
                "signal": sig["direction"],
                "signal_kind": "EMA50_200",
                "trigger_zone": sig["trigger_zone"],
                "trigger_reason": sig["reason"],
                "setup": f"{sig['direction']} 15m 50/200 EMA -> {'RL' if sig['direction'] == 'SHORT' else 'RH'}",
                "entry": e_px,
                "entry2_sweep": 0.0,
                "stop_loss": sl_px,
                "tp1": tp1_px,
                "tp2": tp2_px,
                "tp1_label": sig["tp1_label"],
                "tp2_label": sig["tp2_label"],
            })
            out.update(position_metrics(pair, e_px, sl_px, tp1_px, tp2_px, margin_inr, leverage, usd_inr, entry2_sweep=0.0))
        return self._stamp(out)

    def plan_setups(self, pair, levels, live_price, margin_inr, leverage, usd_inr):
        if not levels:
            return {"BUY": None, "SELL": None, "note": ""}
        e50 = float(levels.get("EMA50_15m") or 0.0)
        e200 = float(levels.get("EMA200_15m") or 0.0)
        if e50 <= 0 or e200 <= 0:
            df15 = _closed_15m(pair, 10)
            if not df15.empty:
                e50 = float(df15["EMA50"].iloc[-1])
                e200 = float(df15["EMA200"].iloc[-1])
        px = float(live_price or e50 or levels["MID"])
        if e50 <= 0:
            e50 = px
        if e200 <= 0:
            e200 = e50 * (1.012 if e50 < px else 0.988)

        rh, rl = float(levels["RH"]), float(levels["RL"])

        # SELL Limit Plan: entry near min(e50, live) / e50 ceiling, SL > e200 (capped at 5.0%), TP2 = RL
        s_ent = eng.round_asset_price(e50, px)
        s_sl = eng.round_asset_price(
            min(max(e200 * 1.0025, s_ent * 1.004), s_ent * (1.0 + EMA50_200_MAX_SL_DIST_PCT / 100.0)), px
        )
        s_tp2 = eng.round_asset_price(rl if rl < s_ent * 0.992 else s_ent * 0.976, px)
        s_tp1_d = min(abs(s_ent - s_tp2) * 0.50, s_ent * 0.020)
        s_tp1 = eng.round_asset_price(s_ent - max(s_tp1_d, s_ent * 0.008), px)
        sell_setup = {
            "direction": "SELL", "setup": "SHORT at 15m 50 EMA -> RL",
            "entry": s_ent, "entry2_sweep": 0.0, "stop_loss": s_sl, "tp1": s_tp1, "tp2": s_tp2,
            **position_metrics(pair, s_ent, s_sl, s_tp1, s_tp2, margin_inr, leverage, usd_inr, entry2_sweep=0.0),
        }

        # BUY Limit Plan: entry near 15m 50 EMA floor, SL < 15m 200 EMA (capped at 5.0%), TP2 = RH
        b_ent = eng.round_asset_price(e50, px)
        b_sl = eng.round_asset_price(
            max(min(e200 * 0.9975, b_ent * 0.996), b_ent * (1.0 - EMA50_200_MAX_SL_DIST_PCT / 100.0)), px
        )
        b_tp2 = eng.round_asset_price(rh if rh > b_ent * 1.008 else b_ent * 1.024, px)
        b_tp1_d = min(abs(b_tp2 - b_ent) * 0.50, b_ent * 0.020)
        b_tp1 = eng.round_asset_price(b_ent + max(b_tp1_d, b_ent * 0.008), px)
        buy_setup = {
            "direction": "BUY", "setup": "LONG at 15m 50 EMA -> RH",
            "entry": b_ent, "entry2_sweep": 0.0, "stop_loss": b_sl, "tp1": b_tp1, "tp2": b_tp2,
            **position_metrics(pair, b_ent, b_sl, b_tp1, b_tp2, margin_inr, leverage, usd_inr, entry2_sweep=0.0),
        }

        note = (
            f"15m 50/200 EMA: ${eng.round_asset_price(e50, px)} / ${eng.round_asset_price(e200, px)} "
            f"({levels.get('ema_15m_trend', '')}) | RL=${eng.round_asset_price(rl, px)}, RH=${eng.round_asset_price(rh, px)}"
        )
        return {"BUY": self._stamp(buy_setup), "SELL": self._stamp(sell_setup), "note": note}

    def chart_lines(self, levels, plan=None):
        lines = list(BoxTheorySweep().chart_lines(levels, plan)) if levels else []
        if levels and levels.get("EMA50_15m"):
            lines.append({"label": "15m 50 EMA (Pullback Zone)", "price": levels["EMA50_15m"], "color": "#a855f7", "dash": "solid"})
        if levels and levels.get("EMA200_15m"):
            lines.append({"label": "15m 200 EMA (SL Anchor)", "price": levels["EMA200_15m"], "color": "#eab308", "dash": "dot"})
        return lines

    def metric_badges(self, levels):
        if not levels:
            return []
        badges = []
        if levels.get("EMA50_15m"):
            badges.append({"label": "15m 50 EMA", "value": levels["EMA50_15m"]})
        if levels.get("EMA200_15m"):
            badges.append({"label": "15m 200 EMA", "value": levels["EMA200_15m"]})
        if levels.get("RL"):
            badges.append({"label": "RL Target (Short)", "value": levels["RL"]})
        if levels.get("RH"):
            badges.append({"label": "RH Target (Long)", "value": levels["RH"]})
        return badges

    def level_rows(self, levels, live_price):
        if not levels:
            return []
        rows = []
        for k, lbl in (("EMA200_15m", "15m 200 EMA (SL Wall)"), ("EMA50_15m", "15m 50 EMA (Pullback)"), ("RH", "Range High (Long TP2)"), ("RL", "Range Low (Short TP2)")):
            val = float(levels.get(k, 0.0) or 0.0)
            if val > 0:
                rows.append({"Level": lbl, "Price": val, "Distance %": round(((val - live_price) / live_price) * 100.0, 2) if live_price > 0 else 0.0})
        return rows

    def prepare_backtest(self, df, df_daily):
        box_ctx = BoxTheorySweep().prepare_backtest(df, df_daily)
        e50, e200 = _compute_warmed_15m_emas(df)
        e9, e21, atr14 = _compute_warmed_15m_ribbon_and_atr(df)
        return {
            "boxes": box_ctx["boxes"],
            "ema9_15m": e9,
            "ema21_15m": e21,
            "ema50_15m": e50,
            "ema200_15m": e200,
            "atr14_15m": atr14,
            "htf_1h_trend": _htf_1h_ema_trend_series_from_15m(df),
        }

    def backtest_has_context(self, candle, ctx):
        return bool(ctx["boxes"].get(candle["date_str"]))

    def backtest_entry(self, idx, candle, ctx, records):
        if idx < 6:
            return None
        box = ctx["boxes"].get(candle["date_str"])
        if not box:
            return None
        e50 = float(ctx["ema50_15m"][idx])
        e200 = float(ctx["ema200_15m"][idx])
        prior_e50 = ctx["ema50_15m"][idx - 6:idx]
        prior_e200 = ctx["ema200_15m"][idx - 6:idx]
        e9_arr = ctx.get("ema9_15m")
        e21_arr = ctx.get("ema21_15m")
        atr_arr = ctx.get("atr14_15m")
        sig = _detect_ema50_200_setup(
            records, idx, box, e50, e200, prior_e50, prior_e200,
            allow_bear=self.allow_bear, allow_bull=self.allow_bull,
            ema9_val=float(e9_arr[idx]) if e9_arr else None,
            ema21_val=float(e21_arr[idx]) if e21_arr else None,
            atr14_val=float(atr_arr[idx]) if atr_arr else None,
        )
        if sig and get_strategy_tuning().get("ema50_200_htf_1h_trend"):
            htf_arr = ctx.get("htf_1h_trend") or []
            if not _htf_trend_allows(sig.get("direction"), htf_arr[idx] if idx < len(htf_arr) else "FLAT"):
                return None
        return sig


# ----------------------------------------------------------------------------------------------
# Strategy 5 (Manual Only): 15m 21 EMA x Weekly/Daily VWAP Strategy (v4: 9 EMA -> 21 EMA)
# ----------------------------------------------------------------------------------------------
EMA_VWAP_FAST_SPAN = 21  # fast EMA crossing the anchored VWAP (was 9 EMA up to v3.1)


def _price_precision(px: float) -> int:
    p = abs(float(px or 0.0))
    if p >= 1000.0:
        return 2
    if p >= 1.0:
        return 4
    if p >= 0.01:
        return 5
    return 6


def _compute_weekly_vwap_and_std(df: pd.DataFrame, anchor: str = "W") -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Causal anchored VWAP, rolling std, and bars_since_reset (anchor "W" = Monday 00:00 UTC, "D" = 00:00 UTC daily)."""
    ts_num = pd.to_numeric(df["timestamp"], errors="coerce").fillna(0).astype("int64")
    utc_dt = pd.to_datetime(ts_num, unit="ms", utc=True)
    sess = utc_dt.dt.floor("D")
    if str(anchor).upper() != "D":
        sess = sess - pd.to_timedelta(utc_dt.dt.day_of_week, unit="D")
    bsr = df.groupby(sess, sort=False).cumcount().to_numpy(dtype=np.int32)

    high = df["high"].to_numpy(dtype=np.float64)
    low = df["low"].to_numpy(dtype=np.float64)
    close = df["close"].to_numpy(dtype=np.float64)
    vol = (
        np.maximum(pd.to_numeric(df["volume"], errors="coerce").fillna(0.0).to_numpy(dtype=np.float64), 0.0)
        if "volume" in df.columns
        else np.ones(len(df), dtype=np.float64)
    )

    tp = (high + low + close) / 3.0
    tmp = pd.DataFrame({"sess": sess, "pv": tp * vol, "pv2": (tp * tp) * vol, "v": vol})
    cum_pv = tmp.groupby("sess", sort=False)["pv"].cumsum().to_numpy(dtype=np.float64)
    cum_pv2 = tmp.groupby("sess", sort=False)["pv2"].cumsum().to_numpy(dtype=np.float64)
    cum_v = tmp.groupby("sess", sort=False)["v"].cumsum().to_numpy(dtype=np.float64)

    safe_v = np.where(cum_v > 0.0, cum_v, 1.0)
    vwap = np.where(cum_v > 0.0, cum_pv / safe_v, tp)
    var = np.where(cum_v > 0.0, np.maximum(0.0, (cum_pv2 / safe_v) - (vwap * vwap)), 0.0)
    vwap_std = np.sqrt(var)
    return vwap, vwap_std, bsr


def _compute_rolling_vwap(df: pd.DataFrame, window_bars: int = 96) -> np.ndarray:
    """Strictly causal rolling VWAP (96 bars = 24h on 15m)."""
    high = df["high"].to_numpy(dtype=np.float64)
    low = df["low"].to_numpy(dtype=np.float64)
    close = df["close"].to_numpy(dtype=np.float64)
    vol = (
        np.maximum(pd.to_numeric(df["volume"], errors="coerce").fillna(0.0).to_numpy(dtype=np.float64), 0.0)
        if "volume" in df.columns
        else np.ones(len(df), dtype=np.float64)
    )
    tp = (high + low + close) / 3.0
    w = max(1, int(window_bars))
    roll_pv = pd.Series(tp * vol).rolling(w, min_periods=1).sum().to_numpy(dtype=np.float64)
    roll_v = pd.Series(vol).rolling(w, min_periods=1).sum().to_numpy(dtype=np.float64)
    safe_v = np.where(roll_v > 0.0, roll_v, 1.0)
    return np.where(roll_v > 0.0, roll_pv / safe_v, tp)


def _kaufman_er(close_arr: np.ndarray, period: int) -> np.ndarray:
    """Causal Kaufman Efficiency Ratio |net change| / sum(|bar changes|) over `period`."""
    n = len(close_arr)
    er = np.zeros(n, dtype=np.float64)
    if n <= period or period <= 0:
        return er
    diffs = np.abs(np.diff(close_arr, prepend=close_arr[0]))
    diffs[0] = 0.0
    vol = pd.Series(diffs).rolling(period, min_periods=period).sum().to_numpy(dtype=np.float64)
    net = np.abs(close_arr - np.roll(close_arr, period))
    valid = (np.arange(n) >= period) & (vol > 0.0)
    return np.where(valid, net / np.where(vol > 0.0, vol, 1.0), 0.0)


def _compute_1h_htf_from_15m(df_15m: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Resamples 15m -> completed 1H bars and aligns 1H VWAP trend & 21 EMA causally."""
    n = len(df_15m)
    neutral_out = (np.full(n, "NEUTRAL_HTF", dtype=object), np.zeros(n, dtype=np.float64))
    if n < 8:
        return neutral_out

    ts_arr = pd.to_numeric(df_15m["timestamp"], errors="coerce").fillna(0).astype("int64").to_numpy()
    exec_close_ts = ts_arr + 900_000
    h_open = (ts_arr // 3600_000) * 3600_000
    vol_arr = (
        np.maximum(pd.to_numeric(df_15m["volume"], errors="coerce").fillna(0.0).to_numpy(dtype=np.float64), 0.0)
        if "volume" in df_15m.columns
        else np.ones(n, dtype=np.float64)
    )
    tmp_15 = pd.DataFrame(
        {
            "h_open": h_open,
            "open": df_15m["open"].to_numpy(dtype=np.float64),
            "high": df_15m["high"].to_numpy(dtype=np.float64),
            "low": df_15m["low"].to_numpy(dtype=np.float64),
            "close": df_15m["close"].to_numpy(dtype=np.float64),
            "volume": vol_arr,
        }
    )
    df_htf = (
        tmp_15.groupby("h_open", as_index=False, sort=True)
        .agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
        )
        .rename(columns={"h_open": "timestamp"})
    )
    df_htf["htf_close_ts"] = df_htf["timestamp"].astype("int64") + 3600_000
    max_exec_close_ts = int(exec_close_ts[-1])
    df_htf = df_htf[df_htf["htf_close_ts"] <= max_exec_close_ts].reset_index(drop=True)
    if len(df_htf) < 3:
        return neutral_out

    htf_vwap, _, bsr_htf = _compute_weekly_vwap_and_std(df_htf)
    htf_close = df_htf["close"].to_numpy(dtype=np.float64)
    htf_ema21 = pd.Series(htf_close).ewm(span=21, adjust=False).mean().to_numpy(dtype=np.float64)

    # v3.1 Fix 2: Net 3-bar slope (v[t] > v[t-2]) on completed 1H VWAP
    valid = bsr_htf >= 2
    prev2_v = np.roll(htf_vwap, 2)
    rising = valid & (htf_vwap > prev2_v)
    falling = valid & (htf_vwap < prev2_v)
    htf_trend = np.where(
        rising & (htf_close > htf_vwap),
        "BULL_HTF",
        np.where(falling & (htf_close < htf_vwap), "BEAR_HTF", "NEUTRAL_HTF"),
    )

    htf_out = pd.DataFrame(
        {
            "htf_close_ts": df_htf["htf_close_ts"].astype("int64"),
            "htf_trend": htf_trend,
            "htf_ema21": htf_ema21,
        }
    ).sort_values("htf_close_ts", kind="mergesort")
    merged = pd.merge_asof(
        pd.DataFrame({"exec_close_ts": exec_close_ts}),
        htf_out,
        left_on="exec_close_ts",
        right_on="htf_close_ts",
        direction="backward",
    )
    return merged["htf_trend"].fillna("NEUTRAL_HTF").to_numpy(), merged["htf_ema21"].fillna(0.0).to_numpy(dtype=np.float64)


def compute_15m_9ema_vwap_plan(
    pair: str,
    levels: dict | None,
    live_price: float,
    margin_inr: float,
    leverage: int = DEFAULT_LEVERAGE,
    usd_inr: float = 85.0,
    df_15m: pd.DataFrame | None = None,
) -> dict:
    """
    Computes 15m 21 EMA + VWAP setup plans (BUY & SELL) and v3.1 Breakout / Pullback
    signals for manual execution on Signals, Execute, and Chart tabs (never AutoTraded).
    """
    df = df_15m if (df_15m is not None and not df_15m.empty) else _closed_15m(pair, limit=700)
    if df is None or df.empty or len(df) < 25:
        return {}

    d = df.sort_values("timestamp").reset_index(drop=True).copy()
    has_vol = "volume" in d.columns
    opens = d["open"].to_numpy(dtype=np.float64)
    highs = d["high"].to_numpy(dtype=np.float64)
    lows = d["low"].to_numpy(dtype=np.float64)
    closes = d["close"].to_numpy(dtype=np.float64)
    vols = (
        np.maximum(pd.to_numeric(d["volume"], errors="coerce").fillna(0.0).to_numpy(dtype=np.float64), 0.0)
        if has_vol
        else np.ones(len(d), dtype=np.float64)
    )

    ema9 = pd.Series(closes).ewm(span=EMA_VWAP_FAST_SPAN, adjust=False).mean().to_numpy(dtype=np.float64)
    vwap, vwap_std, bsr = _compute_weekly_vwap_and_std(d, anchor=get_strategy_tuning().get("ema9_vwap_anchor", "W"))
    upper_05 = vwap + 0.50 * vwap_std
    lower_05 = vwap - 0.50 * vwap_std
    rvwap_24h = _compute_rolling_vwap(d, window_bars=96)

    prev_close = np.empty_like(closes)
    prev_close[0] = closes[0]
    prev_close[1:] = closes[:-1]
    tr = np.maximum(highs - lows, np.maximum(np.abs(highs - prev_close), np.abs(lows - prev_close)))
    atr14 = pd.Series(tr).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy(dtype=np.float64)
    sma_vol_20 = pd.Series(vols).rolling(20, min_periods=1).mean().to_numpy(dtype=np.float64)

    n = len(d)
    idx = np.arange(n, dtype=np.int64)
    w_lb = 8
    slope_min = 0.0008
    lb_eff = np.minimum(bsr, w_lb)
    ref_vwap = vwap[idx - lb_eff]
    lb_roll = np.minimum(idx, w_lb)
    ref_rvwap = rvwap_24h[idx - lb_roll]
    with np.errstate(divide="ignore", invalid="ignore"):
        rvwap_24h_slope = np.where((lb_roll > 0) & (ref_rvwap > 0.0), (rvwap_24h - ref_rvwap) / ref_rvwap, 0.0)

    # v3.1 Fix 1: VWAP direction + 24h rolling VWAP magnitude
    bull_slope_ok = (lb_eff > 0) & (vwap > ref_vwap) & (rvwap_24h_slope >= slope_min)
    bear_slope_ok = (lb_eff > 0) & (vwap < ref_vwap) & (rvwap_24h_slope <= -slope_min)
    flat_slope = ~(bull_slope_ok | bear_slope_ok)

    # Within-session close-vs-VWAP cross count
    c_diff = closes - vwap
    c_sign = np.where(c_diff > 0.0, 1, np.where(c_diff < 0.0, -1, 0)).astype(np.int8)
    c_cross = np.zeros(n, dtype=np.int32)
    if n > 1:
        same_sess_s = bsr[1:] > 0
        c_cross[1:] = (same_sess_s & (c_sign[1:] != 0) & (c_sign[:-1] != 0) & (c_sign[1:] != c_sign[:-1])).astype(np.int32)
    cs_cross = np.concatenate(([0], np.cumsum(c_cross, dtype=np.int64)))
    win_cross = np.minimum(bsr + 1, w_lb).astype(np.int64)
    vwap_cross_count = (cs_cross[idx + 1] - cs_cross[idx + 1 - win_cross]).astype(np.int32)

    er_20 = _kaufman_er(closes, 20)
    er_8 = _kaufman_er(closes, 8)
    htf_trend, htf_ema21 = _compute_1h_htf_from_15m(d)

    # Structural Hard-CHOP (NEVER bypassed): warmup, NEUTRAL_HTF, inside ±0.5σ, whipsaw >= 2
    structural_chop = (
        (bsr < 2)
        | (htf_trend == "NEUTRAL_HTF")
        | (np.abs(closes - vwap) < 0.50 * vwap_std)
        | (vwap_cross_count >= 2)
    )

    is_chop = structural_chop | flat_slope | (er_20 < 0.30)
    is_up = (~is_chop) & (htf_trend == "BULL_HTF") & bull_slope_ok & (closes > upper_05) & (ema9 > vwap)
    is_dn = (~is_chop) & (htf_trend == "BEAR_HTF") & bear_slope_ok & (closes < lower_05) & (ema9 < vwap)
    regime = np.where(is_up, "UPTREND", np.where(is_dn, "DOWNTREND", "CHOP"))

    is_chop_b = structural_chop | flat_slope | (er_8 < 0.30)
    is_up_b = (~is_chop_b) & (htf_trend == "BULL_HTF") & bull_slope_ok & (closes > upper_05) & (ema9 > vwap)
    is_dn_b = (~is_chop_b) & (htf_trend == "BEAR_HTF") & bear_slope_ok & (closes < lower_05) & (ema9 < vwap)
    regime_b = np.where(is_up_b, "UPTREND", np.where(is_dn_b, "DOWNTREND", "CHOP"))

    # Setup B-Unblocked (Expansion Breakout out of ±0.5σ Balance Band)
    prev_ema9 = np.roll(ema9, 1)
    prev_vwap = np.roll(vwap, 1)
    prev_u05 = np.roll(upper_05, 1)
    prev_l05 = np.roll(lower_05, 1)
    prev_reg_b = np.roll(regime_b, 1)
    prev_ema9[0], prev_vwap[0], prev_u05[0], prev_l05[0], prev_reg_b[0] = ema9[0], vwap[0], upper_05[0], lower_05[0], "CHOP"
    same_sess = bsr > 0

    raw_cu = same_sess & (prev_ema9 <= prev_vwap) & (ema9 > vwap)
    raw_cd = same_sess & (prev_ema9 >= prev_vwap) & (ema9 < vwap)
    cross_up_idx = np.flatnonzero(raw_cu).tolist()
    cross_dn_idx = np.flatnonzero(raw_cd).tolist()

    recent_cu = pd.Series(raw_cu.astype(np.int32)).rolling(6, min_periods=1).max().to_numpy() > 0
    recent_cd = pd.Series(raw_cd.astype(np.int32)).rolling(6, min_periods=1).max().to_numpy() > 0
    in_bal = (lows <= upper_05) & (highs >= lower_05)
    prev_in_bal_any = pd.Series(in_bal.astype(np.int32)).shift(1, fill_value=0).rolling(6, min_periods=1).max().to_numpy() > 0

    break_up = same_sess & (closes > upper_05) & (closes > ema9) & (
        ((prev_close <= prev_u05) & prev_in_bal_any) | (recent_cu & (prev_reg_b != "UPTREND"))
    )
    break_dn = same_sess & (closes < lower_05) & (closes < ema9) & (
        ((prev_close >= prev_l05) & prev_in_bal_any) | (recent_cd & (prev_reg_b != "DOWNTREND"))
    )

    vol_ok = ((sma_vol_20 > 0.0) & (vols >= 1.30 * sma_vol_20)) if has_vol else np.ones(n, dtype=bool)
    overext_b = np.where(atr14 > 0.0, np.abs(closes - vwap) <= 3.00 * atr14, True)
    overext_a = np.where(atr14 > 0.0, np.abs(closes - vwap) <= 2.50 * atr14, True)

    sig_b_long = (~structural_chop) & (htf_trend == "BULL_HTF") & (ema9 > vwap) & break_up & vol_ok & overext_b
    sig_b_short = (~structural_chop) & (htf_trend == "BEAR_HTF") & (ema9 < vwap) & break_dn & vol_ok & overext_b
    sig_a_long = (regime == "UPTREND") & overext_a & (lows <= ema9 * 1.0015) & (closes > ema9) & (closes > opens)
    sig_a_short = (regime == "DOWNTREND") & overext_a & (highs >= ema9 * 0.9985) & (closes < ema9) & (closes < opens)

    d["EMA9"] = ema9
    d["VWAP"] = vwap
    d["VWAP_STD"] = vwap_std
    d["VWAP_U05"] = upper_05
    d["VWAP_L05"] = lower_05

    c_close = float(closes[-1])
    e9_val = float(ema9[-1])
    vwap_val = float(vwap[-1])
    u05_val = float(upper_05[-1])
    l05_val = float(lower_05[-1])
    atr_val = float(atr14[-1])
    htf_tr_val = str(htf_trend[-1])
    htf_e21_val = float(htf_ema21[-1])
    reg_val = str(regime_b[-1] if regime[-1] == "CHOP" else regime[-1])

    ref_px = float(live_price) if (live_price and float(live_price) > 0) else c_close
    if ref_px <= 0:
        return {}

    recent_low_8 = float(np.min(lows[-min(8, n):]))
    recent_high_8 = float(np.max(highs[-min(8, n):]))
    prec = _price_precision(ref_px)

    # BUY plan: SL = wider of 1.5x ATR(14) or 8-bar swing beyond VWAP, clamped [0.80%, 3.0%]
    buy_entry = round(ref_px, prec)
    raw_atr_dist = (1.5 * atr_val) if atr_val > 0 else (buy_entry * 0.008)
    raw_buy_sl = min(buy_entry - raw_atr_dist, min(vwap_val, recent_low_8) * 0.998)
    raw_buy_sl = min(raw_buy_sl, buy_entry * 0.992)   # >= 0.80% floor
    raw_buy_sl = max(raw_buy_sl, buy_entry * 0.970)   # <= 3.0% cap
    buy_sl = round(raw_buy_sl, prec)
    if buy_sl >= buy_entry:
        buy_sl = round(buy_entry * 0.992, prec)
    buy_r = max(buy_entry - buy_sl, buy_entry * 0.008)
    buy_tp1 = round(buy_entry + 1.5 * buy_r, prec)
    buy_tp2 = round(buy_entry + 3.0 * buy_r, prec)
    if buy_tp1 <= buy_entry:
        buy_tp1 = round(buy_entry * 1.012, prec)
    if buy_tp2 <= buy_tp1:
        buy_tp2 = round(buy_tp1 + buy_r, prec)
    buy_m = position_metrics(pair, buy_entry, buy_sl, buy_tp1, buy_tp2, margin_inr, leverage, usd_inr)

    # SELL plan: mirror SL / TP1 / TP2
    sell_entry = round(ref_px, prec)
    raw_sell_sl = max(sell_entry + raw_atr_dist, max(vwap_val, recent_high_8) * 1.002)
    raw_sell_sl = max(raw_sell_sl, sell_entry * 1.008)  # >= 0.80% floor
    raw_sell_sl = min(raw_sell_sl, sell_entry * 1.030)  # <= 3.0% cap
    sell_sl = round(raw_sell_sl, prec)
    if sell_sl <= sell_entry:
        sell_sl = round(sell_entry * 1.008, prec)
    sell_r = max(sell_sl - sell_entry, sell_entry * 0.008)
    sell_tp1 = round(sell_entry - 1.5 * sell_r, prec)
    sell_tp2 = round(sell_entry - 3.0 * sell_r, prec)
    if sell_tp1 >= sell_entry:
        sell_tp1 = round(sell_entry * 0.988, prec)
    if sell_tp2 >= sell_tp1:
        sell_tp2 = round(max(sell_entry * 0.96, sell_tp1 - sell_r), prec)
    sell_m = position_metrics(pair, sell_entry, sell_sl, sell_tp1, sell_tp2, margin_inr, leverage, usd_inr)

    buy_plan = {
        "direction": "BUY",
        "setup": "15m 21 EMA + VWAP Bullish Setup (Manual Only)",
        "entry": buy_entry,
        "entry2_sweep": 0.0,
        "stop_loss": buy_sl,
        "tp1": buy_tp1,
        "tp2": buy_tp2,
        **buy_m,
        "strategy_id": "ema9_vwap_15m",
        "strategy_name": "15m 21 EMA + VWAP (Manual)",
        "manual_only": True,
        "ema9": round(e9_val, prec),
        "vwap": round(vwap_val, prec),
        "vwap_upper_05": round(u05_val, prec),
        "vwap_lower_05": round(l05_val, prec),
        "htf_trend": htf_tr_val,
        "htf_ema21": round(htf_e21_val, prec) if htf_e21_val > 0 else 0.0,
        "regime": reg_val,
        "trigger_reason": (
            f"15m 21 EMA (${e9_val:.{prec}f}) > VWAP (${vwap_val:.{prec}f}) • "
            f"+0.5σ ${u05_val:.{prec}f} • {htf_tr_val} (Manual Only)"
        ),
    }
    sell_plan = {
        "direction": "SELL",
        "setup": "15m 21 EMA + VWAP Bearish Setup (Manual Only)",
        "entry": sell_entry,
        "entry2_sweep": 0.0,
        "stop_loss": sell_sl,
        "tp1": sell_tp1,
        "tp2": sell_tp2,
        **sell_m,
        "strategy_id": "ema9_vwap_15m",
        "strategy_name": "15m 21 EMA + VWAP (Manual)",
        "manual_only": True,
        "ema9": round(e9_val, prec),
        "vwap": round(vwap_val, prec),
        "vwap_upper_05": round(u05_val, prec),
        "vwap_lower_05": round(l05_val, prec),
        "htf_trend": htf_tr_val,
        "htf_ema21": round(htf_e21_val, prec) if htf_e21_val > 0 else 0.0,
        "regime": reg_val,
        "trigger_reason": (
            f"15m 21 EMA (${e9_val:.{prec}f}) < VWAP (${vwap_val:.{prec}f}) • "
            f"-0.5σ ${l05_val:.{prec}f} • {htf_tr_val} (Manual Only)"
        ),
    }

    return {
        "BUY": buy_plan,
        "SELL": sell_plan,
        "ema9": round(e9_val, prec),
        "vwap": round(vwap_val, prec),
        "vwap_upper_05": round(u05_val, prec),
        "vwap_lower_05": round(l05_val, prec),
        "htf_trend": htf_tr_val,
        "htf_ema21": round(htf_e21_val, prec) if htf_e21_val > 0 else 0.0,
        "regime": reg_val,
        "bias": "BULLISH" if e9_val > vwap_val else "BEARISH",
        "cross_up_idx": cross_up_idx,
        "cross_dn_idx": cross_dn_idx,
        "breakout_long": bool(sig_b_long[-1]),
        "breakout_short": bool(sig_b_short[-1]),
        "pullback_long": bool(sig_a_long[-1]),
        "pullback_short": bool(sig_a_short[-1]),
        "candle_ts": int(d["timestamp"].iloc[-1]) if "timestamp" in d.columns else 0,
        "df": d,
    }


class Ema9Vwap15mStrategy(Strategy):
    id = "ema9_vwap_15m"
    name = "15m 21 EMA + VWAP (Manual)"
    short = "21 EMA + VWAP (Manual)"
    timeframe = "15m 21 EMA x Weekly/Daily VWAP Breakout & Pullback (Manual Only)"
    description = (
        "Manual-Only 15m 21 EMA + VWAP strategy (v3.1). Emits live LONG/SHORT signals on "
        "±0.5σ VWAP expansion breakouts (Setup B) or 21 EMA pullbacks in aligned 1H HTF trends (Setup A), "
        "with Hard-CHOP filtering. Never AutoTraded."
    )
    tp1_name, tp2_name = "TP1 (50% Book @ 1.5R)", "TP2 (50% Runner @ 3R / 1H 21 EMA)"
    uses_live_price = True
    manual_only = True

    def compute_levels(self, pair):
        lv = eng.calculate_daily_box_levels(pair) or {}
        df = _closed_15m(pair, limit=700)
        if df is not None and not df.empty and len(df) >= 25:
            d = df.sort_values("timestamp").reset_index(drop=True)
            e9 = float(d["close"].ewm(span=EMA_VWAP_FAST_SPAN, adjust=False).mean().iloc[-1])
            vwap_arr, vstd_arr, _ = _compute_weekly_vwap_and_std(d, anchor=get_strategy_tuning().get("ema9_vwap_anchor", "W"))
            htf_tr_arr, htf_e21_arr = _compute_1h_htf_from_15m(d)
            vw = float(vwap_arr[-1])
            vs = float(vstd_arr[-1])
            prec = _price_precision(e9 or vw or 1.0)
            lv = {
                **lv,
                "EMA9_15M": round(e9, prec),
                "VWAP_WEEKLY": round(vw, prec),
                "VWAP_U05": round(vw + 0.50 * vs, prec),
                "VWAP_L05": round(vw - 0.50 * vs, prec),
                "HTF_1H_TREND": str(htf_tr_arr[-1]),
                "HTF_1H_EMA21": round(float(htf_e21_arr[-1]), prec) if float(htf_e21_arr[-1]) > 0 else 0.0,
                "ema9_vwap_regime": "BULLISH" if e9 > vw else "BEARISH",
            }
        return lv

    def evaluate_signal(self, pair, levels=None, margin_inr=100000, leverage=DEFAULT_LEVERAGE, usd_inr=85.0):
        levels = levels or self.compute_levels(pair)
        df = _closed_15m(pair, limit=700)
        if df is None or df.empty or len(df) < 25:
            return {"signal": "NEUTRAL", "strategy_id": self.id, "strategy_name": self.name, "manual_only": True}
        d_sorted = df.sort_values("timestamp").reset_index(drop=True)
        ref_close = float(d_sorted.iloc[-1]["close"])
        plan = compute_15m_9ema_vwap_plan(pair, levels, ref_close, margin_inr, leverage, usd_inr, df_15m=d_sorted)
        if not plan:
            return {"signal": "NEUTRAL", "strategy_id": self.id, "strategy_name": self.name, "manual_only": True}

        sig_dir = None
        sig_kind = None
        trig_reason = ""
        prec = _price_precision(ref_close)
        e9, vw = plan["ema9"], plan["vwap"]
        htf_tr = plan["htf_trend"]

        if plan["breakout_long"]:
            sig_dir, sig_kind = "LONG", "EMA9_VWAP_BREAKOUT"
            trig_reason = (
                f"15m ±0.5σ VWAP Expansion Breakout LONG: Close > +0.5σ (${plan['vwap_upper_05']:.{prec}f}) "
                f"& 21 EMA (${e9:.{prec}f}) > VWAP (${vw:.{prec}f}) [{htf_tr}] (Manual Only)"
            )
        elif plan["breakout_short"]:
            sig_dir, sig_kind = "SHORT", "EMA9_VWAP_BREAKOUT"
            trig_reason = (
                f"15m ±0.5σ VWAP Expansion Breakout SHORT: Close < -0.5σ (${plan['vwap_lower_05']:.{prec}f}) "
                f"& 21 EMA (${e9:.{prec}f}) < VWAP (${vw:.{prec}f}) [{htf_tr}] (Manual Only)"
            )
        elif plan["pullback_long"]:
            sig_dir, sig_kind = "LONG", "EMA9_VWAP_PULLBACK"
            trig_reason = (
                f"15m 21 EMA (${e9:.{prec}f}) Pullback Bounce above VWAP (${vw:.{prec}f}) "
                f"[{htf_tr}] (Manual Only)"
            )
        elif plan["pullback_short"]:
            sig_dir, sig_kind = "SHORT", "EMA9_VWAP_PULLBACK"
            trig_reason = (
                f"15m 21 EMA (${e9:.{prec}f}) Pullback Rejection below VWAP (${vw:.{prec}f}) "
                f"[{htf_tr}] (Manual Only)"
            )

        if not sig_dir:
            return {"signal": "NEUTRAL", "strategy_id": self.id, "strategy_name": self.name, "manual_only": True}

        p_side = plan["BUY"] if sig_dir == "LONG" else plan["SELL"]
        return {
            **p_side,
            "signal": sig_dir,
            "signal_kind": sig_kind,
            "trigger_zone": f"15m 21 EMA + VWAP ({'Bullish' if sig_dir == 'LONG' else 'Bearish'})",
            "trigger_reason": trig_reason,
            "candle_ts": plan["candle_ts"],
            "levels": levels,
            "strategy_id": self.id,
            "strategy_name": self.name,
            "manual_only": True,
        }

    def plan_setups(self, pair, levels, live_price, margin_inr, leverage, usd_inr):
        plan = compute_15m_9ema_vwap_plan(pair, levels, live_price, margin_inr, leverage, usd_inr)
        if not plan:
            return {}
        return {"BUY": plan["BUY"], "SELL": plan["SELL"]}

    def chart_lines(self, levels, plan=None):
        return BoxTheorySweep().chart_lines(levels, plan)

    def metric_badges(self, levels):
        if not levels:
            return []
        badges = []
        if levels.get("EMA9_15M"):
            badges.append(("15m 21 EMA", levels["EMA9_15M"]))
        if levels.get("VWAP_WEEKLY"):
            badges.append(("VWAP", levels["VWAP_WEEKLY"]))
        if levels.get("HTF_1H_EMA21"):
            badges.append(("1H 21 EMA", levels["HTF_1H_EMA21"]))
        return badges

    def level_rows(self, levels, live_price):
        return BoxTheorySweep().level_rows(levels, live_price)


# ----------------------------------------------------------------------------------------------
# Combo Strategy (Priority 1: Box Theory Sweep -> Priority 2: 15m 50/200 EMA Pullback)
# ----------------------------------------------------------------------------------------------
class BoxPlusEma50200Strategy(Strategy):
    daily_warmup_days = 1000
    tp1_name, tp2_name = "TP1 (50% Book)", "TP2 (50% Structural Runner)"
    uses_live_price = True

    def __init__(self, sid: str, name: str, short_lbl: str, allow_bull_ema: bool = False, regime_adaptive: bool = False):
        self.id = sid
        self.name = name
        self.short = short_lbl
        self.allow_bull_ema = allow_bull_ema
        self.regime_adaptive = regime_adaptive
        if regime_adaptive:
            self.timeframe = "Regime-Adaptive: Box Sweep (All Regimes) + Auto Bull/Bear 15m 50/200 EMA in Strong Trends"
            self.description = (
                "Regime-Adaptive Routing: always runs Strategy 1 (15m Box Theory Sweep L+S in all regimes); "
                "automatically activates Bull 15m 50/200 EMA Longs in STRONG UPTREND, Bear 15m 50/200 EMA Shorts "
                "in STRONG DOWNTREND, and pauses EMA trend entries during RANGING / CHOP markets."
            )
        else:
            self.timeframe = (
                "15m Box Sweep (Long & Short) + Bear 15m 50/200 EMA Pullback"
                if not allow_bull_ema
                else "15m Box Sweep (Long & Short) + Bull & Bear 15m 50/200 EMA Pullback"
            )
            self.description = (
                "Priority 1 runs Strategy 1 (15m Box Theory Sweep Long & Short). When price trends away from Box "
                f"edges, Priority 2 runs 15m 50/200 EMA Pullback ({'Bear Short only' if not allow_bull_ema else 'Bull & Bear'})."
            )
        self.s1 = BoxTheorySweep()
        self.s4 = Ema50200PullbackStrategy(allow_bear=True, allow_bull=(allow_bull_ema or regime_adaptive))

    def compute_levels(self, pair):
        return self.s4.compute_levels(pair)

    def evaluate_signal(
        self,
        pair,
        levels=None,
        margin_inr=100000,
        leverage=DEFAULT_LEVERAGE,
        usd_inr=85.0,
        allow_box_flip: bool = False,
    ):
        levels = levels or self.compute_levels(pair)
        sig1 = self.s1.evaluate_signal(pair, levels, margin_inr, leverage, usd_inr)
        if sig1 and sig1.get("signal") in ("LONG", "SHORT"):
            return sig1
        if self.regime_adaptive:
            reg = str(eng.compute_market_regime().get("regime", "RANGING_CHOP"))
            if reg == "RANGING_CHOP":
                return sig1
            sig4 = self.s4.evaluate_signal(pair, levels, margin_inr, leverage, usd_inr)
            if sig4 and (
                (reg == "STRONG_DOWNTREND" and sig4.get("signal") == "SHORT")
                or (reg == "STRONG_UPTREND" and sig4.get("signal") == "LONG")
            ):
                return sig4
            return sig1

        sig4 = self.s4.evaluate_signal(pair, levels, margin_inr, leverage, usd_inr)
        if sig4 and sig4.get("signal") in ("LONG", "SHORT"):
            return sig4
        return sig1

    def plan_setups(self, pair, levels, live_price, margin_inr, leverage, usd_inr):
        return self.s1.plan_setups(pair, levels, live_price, margin_inr, leverage, usd_inr)

    def chart_lines(self, levels, plan=None):
        return self.s4.chart_lines(levels, plan)

    def metric_badges(self, levels):
        return self.s1.metric_badges(levels) + self.s4.metric_badges(levels)

    def level_rows(self, levels, live_price):
        return self.s1.level_rows(levels, live_price)

    def prepare_backtest(self, df, df_daily):
        ctx1 = self.s1.prepare_backtest(df, df_daily)
        reg_map = {}
        if self.regime_adaptive:
            reg_map = dict(eng._PERSIST.get("backtest_regime_map") or {})
            if not reg_map and df_daily is not None and len(df_daily) >= 18:
                d = df_daily.copy().reset_index(drop=True)
                if "date_str" not in d.columns:
                    d["date_str"] = pd.to_datetime(d["timestamp"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")
                e50_s = d["close"].ewm(span=50, adjust=False).mean().tolist()
                e200_s = d["close"].ewm(span=200, adjust=False).mean().tolist()
                closes = d["close"].tolist()
                dates = d["date_str"].tolist()
                for i in range(16, len(closes)):
                    pc, pe50, pe200 = float(closes[i - 1]), float(e50_s[i - 1]), float(e200_s[i - 1])
                    bf = 1.0 if (pc > pe50 and pc > pe200) else 0.0
                    brf = 1.0 if (pc < pe50 and pc < pe200) else 0.0
                    r14 = (pc / float(closes[i - 15]) - 1.0) * 100.0
                    r5 = (pc / float(closes[i - 6]) - 1.0) * 100.0
                    r2 = (pc / float(closes[i - 3]) - 1.0) * 100.0
                    reg_map[dates[i]] = eng.classify_universe_regime_from_stats(bf, brf, r14, r5, r2)
        return {
            "ctx1": ctx1,
            "ctx4": self.s4.prepare_backtest(df, df_daily),
            "boxes": ctx1["boxes"],
            "regime_map": reg_map,
        }

    def backtest_has_context(self, candle, ctx):
        return self.s1.backtest_has_context(candle, ctx["ctx1"])

    def backtest_entry(self, idx, candle, ctx, records):
        e1 = self.s1.backtest_entry(idx, candle, ctx["ctx1"], records)
        if e1:
            return e1
        if self.regime_adaptive:
            day_reg = (ctx.get("regime_map") or {}).get(candle["date_str"], "RANGING_CHOP")
            if day_reg == "RANGING_CHOP":
                return None
            e4 = self.s4.backtest_entry(idx, candle, ctx["ctx4"], records)
            if e4 and (
                (day_reg == "STRONG_DOWNTREND" and e4.get("direction") == "SHORT")
                or (day_reg == "STRONG_UPTREND" and e4.get("direction") == "LONG")
            ):
                return e4
            return None
        return self.s4.backtest_entry(idx, candle, ctx["ctx4"], records)


# ----------------------------------------------------------------------------------------------
# Weekly Trend routing (7-day completed-daily-close trend) + Box RSI confirmation
#   Research (365d, 12 coins, risk-sized Daily Session): 15m 50/200 EMA only in the 7d trend direction was
#   the best AutoTrade setup; Box Sweep only paid with RSI confirmation in RANGE weeks.
# ----------------------------------------------------------------------------------------------
WEEKLY_TREND_LOOKBACK_DAYS = 7
WEEKLY_TREND_THRESHOLD_PCT = 4.0
BOX_RSI_SHORT_MIN = 55.0
BOX_RSI_LONG_MAX = 45.0
WEEKLY_MODES = ("weekly_trend_ema", "weekly_trend_router")


def classify_weekly_trend(completed_closes: list[float]) -> tuple[str, float]:
    """UP / DOWN / RANGE from the last completed daily close vs the close 7 days earlier (zero lookahead)."""
    n = WEEKLY_TREND_LOOKBACK_DAYS
    if len(completed_closes) < n + 1 or float(completed_closes[-1 - n]) <= 0:
        return "RANGE", 0.0
    ret = (float(completed_closes[-1]) / float(completed_closes[-1 - n]) - 1.0) * 100.0
    if ret >= WEEKLY_TREND_THRESHOLD_PCT:
        return "UP", ret
    if ret <= -WEEKLY_TREND_THRESHOLD_PCT:
        return "DOWN", ret
    return "RANGE", ret


def live_weekly_trend(pair: str) -> tuple[str, float]:
    """Live 7d trend for `pair` using completed daily candles (excludes today's forming candle)."""
    try:
        d = eng.fetch_coindcx_candles(pair=pair, interval="1d", limit=40, sync_live_price=False)
        if d is None or len(d) < WEEKLY_TREND_LOOKBACK_DAYS + 2:
            return "RANGE", 0.0
        return classify_weekly_trend(d["close"].astype(float).tolist()[:-1])
    except Exception:
        return "RANGE", 0.0


def weekly_trend_map_from_daily(df_daily: pd.DataFrame) -> dict:
    """Backtest: date_str -> (trend, ret%) using daily closes completed before that day."""
    out = {}
    if df_daily is None or df_daily.empty or "date_str" not in df_daily.columns:
        return out
    closes = df_daily["close"].astype(float).tolist()
    dates = df_daily["date_str"].tolist()
    for i in range(WEEKLY_TREND_LOOKBACK_DAYS + 1, len(closes)):
        out[dates[i]] = classify_weekly_trend(closes[:i])
    return out


def _rsi14(closes) -> np.ndarray:
    c = np.asarray(closes, dtype=np.float64)
    d = np.diff(c, prepend=c[0])
    up = pd.Series(np.maximum(d, 0.0)).ewm(alpha=1.0 / 14.0, adjust=False).mean()
    dn = pd.Series(np.maximum(-d, 0.0)).ewm(alpha=1.0 / 14.0, adjust=False).mean()
    return (100.0 - 100.0 / (1.0 + up / dn.replace(0.0, 1e-12))).to_numpy()


def live_rsi14_15m(pair: str) -> float:
    """RSI(14) of the last closed 15m candle (the Box confirmation candle)."""
    try:
        df = _closed_15m(pair, 300)
        return float(_rsi14(df["close"].to_numpy())[-1]) if df is not None and len(df) > 20 else 50.0
    except Exception:
        return 50.0


def box_rsi_confirms(direction: str, rsi_val: float) -> bool:
    d = str(direction or "").upper()
    return (d == "SHORT" and rsi_val >= BOX_RSI_SHORT_MIN) or (d == "LONG" and rsi_val <= BOX_RSI_LONG_MAX)


def weekly_mode_allows(mode: str, strategy_id: str, pair: str, direction: str) -> tuple[bool, str]:
    """Weekly Trend modes: EMA 50/200 only with the 7d trend; Router also allows Box Sweep in RANGE weeks with RSI."""
    trend, ret = live_weekly_trend(pair)
    d = str(direction or "").upper()
    lbl = f"7d trend {trend} ({ret:+.1f}%)"
    if strategy_id == "ema50_200":
        ok = (trend == "UP" and d == "LONG") or (trend == "DOWN" and d == "SHORT")
        return ok, f"{lbl}: EMA {d} {'with' if ok else 'against / no'} weekly trend"
    if strategy_id == "box_theory" and mode == "weekly_trend_router":
        if trend != "RANGE":
            return False, f"{lbl}: Box Sweep only trades RANGE weeks"
        r = live_rsi14_15m(pair)
        ok = box_rsi_confirms(d, r)
        return ok, f"{lbl}: Box {d} RSI {r:.0f} {'confirms' if ok else 'does not confirm'}"
    return False, f"{lbl}: {strategy_id} not used in {mode}"


def _attach_signal_quality(strategy_id: str, sig: dict) -> None:
    """Manual-trade context from the research: 7d trend alignment (+ RSI for Box) -> grade A-D on the signal."""
    try:
        pair, d = sig["pair"], str(sig["signal"]).upper()
        trend, ret = live_weekly_trend(pair)
        with_trend = (trend == "UP" and d == "LONG") or (trend == "DOWN" and d == "SHORT")
        if strategy_id == "ema50_200":
            grade, why = ("A", "with 7d trend") if with_trend else (("C", "7d range") if trend == "RANGE" else ("D", "against 7d trend"))
        else:
            rsi = live_rsi14_15m(pair)
            sig["rsi14"] = round(rsi, 1)
            ok = box_rsi_confirms(d, rsi)
            if trend == "RANGE":
                grade, why = ("A", f"7d range + RSI {rsi:.0f} confirms") if ok else ("B", f"7d range, RSI {rsi:.0f} not confirming")
            else:
                grade, why = ("C", f"trend week ({'with' if with_trend else 'against'} 7d trend), RSI {rsi:.0f}") if with_trend else ("D", f"against 7d trend, RSI {rsi:.0f}")
        sig["weekly_trend"] = f"{trend} ({ret:+.1f}%)"
        sig["quality_grade"] = grade
        sig["quality_note"] = why
        if sig.get("trigger_reason"):
            sig["trigger_reason"] = f"{sig['trigger_reason']} | Quality {grade}: {why} (7d {ret:+.1f}%)"
    except Exception:
        pass


class WeeklyTrendStrategy(Strategy):
    """AutoTrade/backtest router: 7d UP/DOWN -> 15m 50/200 EMA with the trend; RANGE -> Box Sweep + RSI (router only)."""
    daily_warmup_days = 1000
    tp1_name, tp2_name = "TP1 (50% Book)", "TP2 (50% Runner)"
    uses_live_price = True

    def __init__(self, sid: str, name: str, short_lbl: str, include_box: bool):
        self.id = sid
        self.name = name
        self.short = short_lbl
        self.include_box = include_box
        self.timeframe = "7d Trend -> 15m 50/200 EMA" + (" | RANGE -> Box Sweep + RSI" if include_box else "")
        self.description = (
            "Weekly Trend routing: trades the 15m 50/200 EMA Pullback only in the direction of the 7-day trend "
            f"(completed daily close vs 7 days earlier, +/-{WEEKLY_TREND_THRESHOLD_PCT:.0f}%)"
            + (f"; in RANGE weeks trades Box Sweep only when 15m RSI confirms (Short >= {BOX_RSI_SHORT_MIN:.0f}, Long <= {BOX_RSI_LONG_MAX:.0f})." if include_box else ".")
        )
        self.s1 = BoxTheorySweep()
        self.s4 = Ema50200PullbackStrategy(allow_bear=True, allow_bull=True)

    def compute_levels(self, pair):
        return self.s4.compute_levels(pair)

    def evaluate_signal(self, pair, levels=None, margin_inr=100000, leverage=DEFAULT_LEVERAGE, usd_inr=85.0, allow_box_flip: bool = False):
        levels = levels or self.compute_levels(pair)
        sig4 = self.s4.evaluate_signal(pair, levels, margin_inr, leverage, usd_inr)
        if sig4 and sig4.get("signal") in ("LONG", "SHORT") and weekly_mode_allows(self.id, "ema50_200", pair, sig4["signal"])[0]:
            return sig4
        if self.include_box:
            sig1 = self.s1.evaluate_signal(pair, levels, margin_inr, leverage, usd_inr)
            if sig1 and sig1.get("signal") in ("LONG", "SHORT") and weekly_mode_allows(self.id, "box_theory", pair, sig1["signal"])[0]:
                return sig1
            return sig1 if (sig1 and sig1.get("signal") == "NEUTRAL") else (sig4 or sig1)
        return sig4

    def plan_setups(self, pair, levels, live_price, margin_inr, leverage, usd_inr):
        return self.s1.plan_setups(pair, levels, live_price, margin_inr, leverage, usd_inr)

    def chart_lines(self, levels, plan=None):
        return self.s4.chart_lines(levels, plan)

    def metric_badges(self, levels):
        return self.s1.metric_badges(levels) + self.s4.metric_badges(levels)

    def level_rows(self, levels, live_price):
        return self.s1.level_rows(levels, live_price)

    def prepare_backtest(self, df, df_daily):
        ctx1 = self.s1.prepare_backtest(df, df_daily)
        df_full = df.attrs.get("df_full_15m") if hasattr(df, "attrs") else None
        src = df_full if (df_full is not None and not df_full.empty and len(df_full) >= len(df)) else df
        rsi = _rsi14(src["close"].to_numpy())[-len(df):].tolist()
        return {"ctx1": ctx1, "ctx4": self.s4.prepare_backtest(df, df_daily), "boxes": ctx1["boxes"],
                "weekly": weekly_trend_map_from_daily(df_daily), "rsi14": rsi}

    def backtest_has_context(self, candle, ctx):
        return self.s1.backtest_has_context(candle, ctx["ctx1"])

    def backtest_entry(self, idx, candle, ctx, records):
        trend = (ctx.get("weekly") or {}).get(candle["date_str"], ("RANGE", 0.0))[0]
        if trend in ("UP", "DOWN"):
            e4 = self.s4.backtest_entry(idx, candle, ctx["ctx4"], records)
            if e4 and ((trend == "UP" and e4.get("direction") == "LONG") or (trend == "DOWN" and e4.get("direction") == "SHORT")):
                return e4
            return None
        if self.include_box:
            e1 = self.s1.backtest_entry(idx, candle, ctx["ctx1"], records)
            rsi = ctx["rsi14"][idx] if idx < len(ctx.get("rsi14") or []) else 50.0
            if e1 and box_rsi_confirms(e1.get("direction"), rsi):
                return e1
        return None


class BoxFlipContinuationStrategy(Strategy):
    """Research/backtest: Box break continuation via the flipped polarity zone retest (same rules as the
    manual Shifted-Box Flip signal). `weekly_aligned=True` only takes flips in the 7d trend direction."""
    daily_warmup_days = 1000
    tp1_name, tp2_name = "TP1 (50% Book)", "TP2 (Shifted Box Edge)"
    uses_live_price = True
    manual_only = True

    def __init__(self, sid: str, name: str, weekly_aligned: bool = False):
        self.id, self.name, self.short = sid, name, "Box Flip"
        self.weekly_aligned = weekly_aligned
        self.timeframe = "Broken Box -> Flipped Zone Retest (15m)" + (" with 7d trend" if weekly_aligned else "")
        self.description = "Trades the continuation after a Box breaks: retest of old RH (now support) / old RL (now resistance)."
        self.s1 = BoxTheorySweep()

    def compute_levels(self, pair):
        return self.s1.compute_levels(pair)

    def evaluate_signal(self, pair, levels=None, margin_inr=100000, leverage=DEFAULT_LEVERAGE, usd_inr=85.0, allow_box_flip: bool = True):
        sig = self.s1.evaluate_signal(pair, levels, margin_inr, leverage, usd_inr, allow_box_flip=True)
        if sig and sig.get("signal_kind") == "BOX_FLIP":
            if self.weekly_aligned:
                trend = live_weekly_trend(pair)[0]
                if not ((trend == "UP" and sig["signal"] == "LONG") or (trend == "DOWN" and sig["signal"] == "SHORT")):
                    return None
            return sig
        return None

    def plan_setups(self, pair, levels, live_price, margin_inr, leverage, usd_inr):
        return self.s1.plan_setups(pair, levels, live_price, margin_inr, leverage, usd_inr)

    def prepare_backtest(self, df, df_daily):
        ctx = self.s1.prepare_backtest(df, df_daily)
        ctx["weekly"] = weekly_trend_map_from_daily(df_daily) if self.weekly_aligned else {}
        return ctx

    def backtest_has_context(self, candle, ctx):
        return bool(ctx["boxes"].get(candle["date_str"]))

    def backtest_entry(self, idx, candle, ctx, records):
        if idx < 1:
            return None
        box = ctx["boxes"][candle["date_str"]]
        ema50_15m = float(ctx["ema50_15m"][idx]) if idx < len(ctx.get("ema50_15m", [])) else box["MID"]
        if "EMA9" not in candle and idx < len(ctx.get("ema9_15m", [])):
            candle["EMA9"] = float(ctx["ema9_15m"][idx])
        brk = _check_box_breakout_state(records, idx, box["RH"], box["RL"], box["SH"], box["SL"], ema50_15m)
        rc = brk.get("reconfig")
        if not isinstance(rc, dict):
            return None
        prev = records[idx - 1]
        flip = _detect_box_flip_entry(
            rc, float(candle.get("open", candle["close"])), float(candle["high"]), float(candle["low"]), float(candle["close"]),
            float(prev["high"]), float(prev["low"]), float(prev["close"]), ema50_15m,
            box["RH"] if rc.get("state") == "SHIFTED_UP" else box["RL"], DEFAULT_LEVERAGE,
        )
        if not flip:
            return None
        if self.weekly_aligned:
            trend = (ctx.get("weekly") or {}).get(candle["date_str"], ("RANGE", 0.0))[0]
            if not ((trend == "UP" and flip["direction"] == "LONG") or (trend == "DOWN" and flip["direction"] == "SHORT")):
                return None
        return {
            "direction": flip["direction"], "entry": flip["entry"], "entry2_sweep": 0.0,
            "stop": flip["stop"], "tp1": flip["tp1"], "tp2": flip["tp2"],
            "tp1_label": flip["tp1_label"], "tp2_label": flip["tp2_label"],
            "reason": f"Box Flip Continuation ({rc.get('trigger')})", "strategy_tag": "Box Flip Continuation",
        }


# ----------------------------------------------------------------------------------------------
# EMA Cross Trend (AutoTrade): 15m 50/200 EMA crossover in the 7d trend direction, first touch & bounce of the
# 15m 50 EMA -> entry; SL 10 ticks beyond the 15m 200 EMA, trailed with the 200 EMA (no fixed TP).
#   Research (both years, 12 coins, 1 slot, 5% daily cap): PF 1.48 / 1.06 @ 1% risk, 1.52 / 1.10 @ 0.5% risk.
# ----------------------------------------------------------------------------------------------
EMA_CROSS_TRAIL_TICKS = 10
EMA_CROSS_MIN_SL_PCT = 0.15  # skip setups whose 200 EMA SL is closer than this to entry (same rule live & backtest)
EMA_CROSS_FAR_TP_PCT = 25.0  # exchange TP placeholder only; the trade exits on the trailing 200 EMA SL
TRAIL_EMA200_STRATEGIES = ("ema_cross_trend",)


def _ema_cross_scan(e50, e200, o, h, l, c, trend_ok) -> tuple[list[int], dict]:
    """Single pass of the EMA Cross Trend state machine: entry flags + final state (for live diagnostics)."""
    flags = [0] * len(c)
    armed, last_cross_i, last_cross_side, last_entry_i = 0, -1, 0, -1
    for i in range(1, len(c)):
        if e50[i - 1] <= e200[i - 1] and e50[i] > e200[i]:
            armed, last_cross_i, last_cross_side = 1, i, 1
        elif e50[i - 1] >= e200[i - 1] and e50[i] < e200[i]:
            armed, last_cross_i, last_cross_side = -1, i, -1
        if armed == 0 or not trend_ok(i, armed):
            continue
        if armed == 1 and l[i] <= e50[i] and c[i] > e50[i] and c[i] > o[i]:
            flags[i], armed, last_entry_i = 1, 0, i
        elif armed == -1 and h[i] >= e50[i] and c[i] < e50[i] and c[i] < o[i]:
            flags[i], armed, last_entry_i = -1, 0, i
    return flags, {"armed": armed, "last_cross_i": last_cross_i, "last_cross_side": last_cross_side, "last_entry_i": last_entry_i}


def ema_cross_entry_flags(e50, e200, o, h, l, c, trend_ok) -> list[int]:
    """+1 / -1 at bars that are the first 50 EMA touch & bounce after a 50/200 cross (trend_ok(i, side) gates)."""
    return _ema_cross_scan(e50, e200, o, h, l, c, trend_ok)[0]


def signal_trigger_diagnostics(pair: str) -> dict:
    """Live inputs behind every AutoTrade trigger for the Signals matrix (same data & rules as the strategies)."""
    out = {"pair": pair, "ok": False}
    try:
        df = _closed_15m(pair, 700)
        d1 = eng.fetch_coindcx_candles(pair=pair, interval="1d", limit=1000, sync_live_price=False)
        if df is None or len(df) < 210 or d1 is None or d1.empty:
            return out
        d1 = d1.copy()
        d1["date_str"] = pd.to_datetime(d1["timestamp"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")
        weekly, bias = weekly_trend_map_from_daily(d1), daily_bias_map_from_daily(d1)
        days = pd.to_datetime(df["timestamp"], unit="ms", utc=True).dt.strftime("%Y-%m-%d").tolist()
        e50, e200 = df["EMA50"].to_numpy(), df["EMA200"].to_numpy()
        flags, stt = _ema_cross_scan(
            e50, e200, df["open"].to_numpy(float), df["high"].to_numpy(float), df["low"].to_numpy(float),
            df["close"].to_numpy(float), ema_cross_gate(weekly, bias, days),
        )
        trend, ret = live_weekly_trend(pair)
        today_bias = bias.get(days[-1], "NEUTRAL")
        px = float(df["close"].iloc[-1])
        n = len(df) - 1
        side_trend = {"UP": 1, "DOWN": -1}.get(trend, 0)
        cross_side = stt["last_cross_side"]
        if flags[-1]:
            setup = "ENTRY NOW"
        elif side_trend == 0:
            setup = "OFF (7d range)"
        elif stt["armed"] and stt["armed"] == side_trend:
            setup = "ARMED: wait 50 EMA bounce"
        elif cross_side == side_trend and stt["last_entry_i"] > stt["last_cross_i"]:
            setup = "USED: wait next cross"
        elif cross_side and cross_side != side_trend:
            setup = "CHoCH (EMA): 15m vs 7d trend"
        else:
            setup = "WAIT: no cross yet"
        if setup.startswith(("ARMED", "ENTRY")) and ((today_bias == "BEARISH" and side_trend == 1) or (today_bias == "BULLISH" and side_trend == -1)):
            setup = "BLOCKED: Daily Bias"
        sl = ema_cross_trail_stop(pair, side_trend or (1 if e50[-1] > e200[-1] else -1), float(e200[-1]))
        out.update({
            "ok": True, "price": px, "weekly_trend": trend, "weekly_ret": ret, "daily_bias": today_bias,
            "ema50": float(e50[-1]), "ema200": float(e200[-1]),
            "ema_state": "50>200" if e50[-1] > e200[-1] else "50<200",
            "cross_side": cross_side, "cross_bars_ago": (n - stt["last_cross_i"]) if stt["last_cross_i"] >= 0 else None,
            "setup": setup, "dist50_pct": (px / float(e50[-1]) - 1.0) * 100.0,
            "sl_dist_pct": abs(px - sl) / px * 100.0 if px > 0 else 0.0,
            "rsi14": float(_rsi14(df["close"].to_numpy())[-1]),
        })
    except Exception as e:
        out["error"] = str(e)
    return out


def daily_bias_map_from_daily(df_daily: pd.DataFrame) -> dict:
    """date_str -> Daily 50/200 EMA bias locked to the previous completed daily close (same rule as live execution)."""
    out = {}
    if df_daily is None or df_daily.empty or "date_str" not in df_daily.columns:
        return out
    cl = df_daily["close"].astype(float)
    e50 = cl.ewm(span=50, adjust=False).mean().tolist()
    e200 = cl.ewm(span=200, adjust=False).mean().tolist()
    cl, dates = cl.tolist(), df_daily["date_str"].tolist()
    for i in range(1, len(cl)):
        out[dates[i]] = classify_daily_ema_bias(cl[i - 1], e50[i - 1], e200[i - 1])
    return out


def ema_cross_gate(weekly: dict, bias: dict, days: list):
    """trend_ok(i, side) for ema_cross_entry_flags: 7d trend must match and the Daily Bias must not oppose."""
    def _ok(i, side):
        d = days[i]
        if side != {"UP": 1, "DOWN": -1}.get((weekly.get(d) or ("RANGE", 0.0))[0], 0):
            return False
        b = bias.get(d, "NEUTRAL")
        return not ((b == "BEARISH" and side == 1) or (b == "BULLISH" and side == -1))
    return _ok


def ema_cross_trail_stop(pair: str, side: int, ema200: float) -> float:
    tick = float(eng.get_pair_lot_spec(pair).get("tick_size", 0.0001) or 0.0001)
    return float(ema200) - side * EMA_CROSS_TRAIL_TICKS * tick


def live_ema200_trail_sl(pair: str, is_long: bool) -> float:
    """Live trailing SL for open EMA Cross Trend trades: last closed 15m 200 EMA -/+ 10 ticks."""
    try:
        df = _closed_15m(pair, 300)
        if df is None or df.empty:
            return 0.0
        return ema_cross_trail_stop(pair, 1 if is_long else -1, float(df["EMA200"].iloc[-1]))
    except Exception:
        return 0.0


class EmaCrossTrendStrategy(Strategy):
    id = "ema_cross_trend"
    name = "EMA Cross Trend (50/200 Cross -> 50 EMA Bounce, 200 EMA Trail)"
    short = "EMA Cross Trend"
    timeframe = "7d Trend -> 15m 50/200 EMA Cross -> First 50 EMA Touch & Bounce"
    description = (
        "Trades only in the 7-day trend direction: after a 15m 50/200 EMA cross in that direction, enters on the first 15m "
        "candle that touches the 50 EMA and closes back on the trend side. Stop Loss starts 10 ticks beyond the 15m 200 EMA "
        "and trails with it after every 15m close (no fixed take-profit). Ranging weeks: no trades."
    )
    daily_warmup_days = 1000
    tp1_name, tp2_name = "Trailing 200 EMA SL", "Trailing 200 EMA SL"
    uses_live_price = True
    trail_ema200 = True

    def compute_levels(self, pair):
        return Ema50200PullbackStrategy().compute_levels(pair)

    def _far_targets(self, side, entry):
        tp = entry * (1.0 + side * EMA_CROSS_FAR_TP_PCT / 100.0)
        return tp, tp

    def evaluate_signal(self, pair, levels=None, margin_inr=100000, leverage=DEFAULT_LEVERAGE, usd_inr=85.0, allow_box_flip: bool = False):
        levels = levels or self.compute_levels(pair)
        df = _closed_15m(pair, 700)
        if df is None or len(df) < 210:
            return None
        trend, ret = live_weekly_trend(pair)
        d1 = eng.fetch_coindcx_candles(pair=pair, interval="1d", limit=1000, sync_live_price=False)
        if d1 is None or d1.empty:
            return None
        d1 = d1.copy()
        d1["date_str"] = pd.to_datetime(d1["timestamp"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")
        days = pd.to_datetime(df["timestamp"], unit="ms", utc=True).dt.strftime("%Y-%m-%d").tolist()
        cur = df.iloc[-1]
        out = {
            "timestamp": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"), "pair": pair, "levels": levels,
            "candle_ts": int(cur["timestamp"]), "signal": "NEUTRAL", "signal_kind": None, "trigger_zone": None,
            "trigger_reason": "", "entry": float(cur["close"]), "entry2_sweep": 0.0, "stop_loss": 0.0, "tp1": 0.0, "tp2": 0.0,
            "setup": f"WAIT: 7d trend {trend} ({ret:+.1f}%) - waiting for 50/200 cross + first 50 EMA bounce",
        }
        flags = ema_cross_entry_flags(
            df["EMA50"].to_numpy(), df["EMA200"].to_numpy(), df["open"].to_numpy(float), df["high"].to_numpy(float),
            df["low"].to_numpy(float), df["close"].to_numpy(float),
            ema_cross_gate(weekly_trend_map_from_daily(d1), daily_bias_map_from_daily(d1), days),
        )
        side = flags[-1]
        if side == 0:
            return self._stamp(out)
        entry = float(cur["close"])
        stop = eng.round_asset_price(ema_cross_trail_stop(pair, side, float(cur["EMA200"])), entry)
        if side * (entry - stop) < entry * EMA_CROSS_MIN_SL_PCT / 100.0:
            out["setup"] = f"SKIP: 200 EMA SL {abs(entry - stop) / entry * 100:.2f}% < {EMA_CROSS_MIN_SL_PCT:.2f}% minimum"
            return self._stamp(out)
        tp1, tp2 = (eng.round_asset_price(x, entry) for x in self._far_targets(side, entry))
        d = "LONG" if side == 1 else "SHORT"
        out.update({
            "signal": d, "signal_kind": "EMA_CROSS_TREND", "trigger_zone": f"15m 50 EMA bounce ({'Bull' if side == 1 else 'Bear'} cross)",
            "trigger_reason": (
                f"7d trend {trend} ({ret:+.1f}%) | 15m 50/200 EMA {'cross-up' if side == 1 else 'cross-down'} -> first 50 EMA "
                f"touch & bounce @ ${entry:,.4f} | SL ${stop:,.4f} (10 ticks beyond 200 EMA, trailing) | no fixed TP"
            ),
            "setup": f"{d}: EMA Cross Trend (first 50 EMA bounce, trailing 200 EMA SL)",
            "entry": eng.round_asset_price(entry, entry), "stop_loss": stop, "tp1": tp1, "tp2": tp2, "trail_ema200": True,
        })
        out.update(position_metrics(pair, entry, stop, tp1, tp2, margin_inr, leverage, usd_inr, entry2_sweep=0.0))
        return self._stamp(out)

    def plan_setups(self, pair, levels, live_price, margin_inr, leverage, usd_inr):
        return Ema50200PullbackStrategy().plan_setups(pair, levels, live_price, margin_inr, leverage, usd_inr)

    def prepare_backtest(self, df, df_daily):
        df_full = df.attrs.get("df_full_15m") if hasattr(df, "attrs") else None
        src = df_full if (df_full is not None and not df_full.empty and len(df_full) >= len(df)) else df
        n = len(df)
        e50 = src["close"].ewm(span=50, adjust=False).mean().to_numpy()[-n:]
        e200 = src["close"].ewm(span=200, adjust=False).mean().to_numpy()[-n:]
        flags = ema_cross_entry_flags(
            e50, e200, df["open"].to_numpy(float), df["high"].to_numpy(float), df["low"].to_numpy(float), df["close"].to_numpy(float),
            ema_cross_gate(weekly_trend_map_from_daily(df_daily), daily_bias_map_from_daily(df_daily), df["date_str"].tolist()),
        )
        return {"flags": flags, "ema200_15m": e200.tolist(), "pair": str(df.attrs.get("pair", ""))}

    def backtest_has_context(self, candle, ctx):
        return True

    def backtest_entry(self, idx, candle, ctx, records):
        side = ctx["flags"][idx] if idx < len(ctx["flags"]) else 0
        if side == 0:
            return None
        entry = float(candle["close"])
        stop = ema_cross_trail_stop(ctx.get("pair") or "", side, ctx["ema200_15m"][idx])
        if side * (entry - stop) < entry * EMA_CROSS_MIN_SL_PCT / 100.0:
            return None
        tp1, tp2 = self._far_targets(side, entry)
        return {"direction": "LONG" if side == 1 else "SHORT", "entry": entry, "entry2_sweep": 0.0, "stop": stop,
                "tp1": tp1, "tp2": tp2, "tp1_label": "Trailing 200 EMA SL", "tp2_label": "Trailing 200 EMA SL",
                "reason": "EMA Cross Trend: first 50 EMA bounce", "strategy_tag": "EMA Cross Trend", "trail_ema200": True}


# ----------------------------------------------------------------------------------------------
# Strategy #1 — Box Fixed 1:3 R:R (Main AutoTrade):
# Daily 50/200 EMA Bias + Pure 2-Candle RH/RL Box Sweep ->
# Fixed Structural SL (0.5% beyond Daily SH/SL & sweep candle extreme, NO breakeven trail,
# NO TP1 50% partial book, NO 6h time-stop) + Fixed 100% 1:3 R:R Take Profit +
# Risk-Sized Margin (3.0% default, hard capped <=5% of wallet) + Daily TP/SL Lock.
# ----------------------------------------------------------------------------------------------
BOX_FIXED_RR_MULT = 3.0  # 1:3 R:R (backtest: PF > 1 on both years vs 1:2 losing on Dec 2024-25)
BOX_FIXED_SL_BUFFER = 0.005        # 0.5% strictly beyond Daily SH/SL & sweep candle extreme
BOX_FIXED_MIN_SL_PCT = 0.002       # skip ultra-tight SL (< 0.2%)
BOX_FIXED_MAX_SL_PCT = 0.15        # skip blown-out SL (> 15%)
FIXED_SL_NO_TRAIL_STRATEGIES = ("box_fixed_rr",)


class BoxFixedRRStrategy(BoxTheorySweep):
    id = "box_fixed_rr"
    name = "Box Fixed 1:3 R:R (Daily 50/200 • Fixed SH/SL • No BE Trail • Daily Lock)"
    short = "Box 1:3 Fixed"
    timeframe = "Daily 50/200 Bias + 15m RH/RL Sweep -> Fixed SH/SL & 1:3 R:R TP"
    description = (
        "Pure 2-candle RH/RL Box Sweep gated by Daily 50/200 EMA bias (BULLISH -> Long, BEARISH -> Short, NEUTRAL -> Both). "
        "Places a fixed structural Stop Loss 0.5% beyond Daily SH/SL with ZERO breakeven trailing and ZERO TP1 partial booking, "
        "targets a fixed 100% 1:3 R:R Take Profit, sizes single-trade risk to <=5% of wallet (3.0% default), "
        "and locks AutoTrade for the rest of the Box day once either TP or SL hits."
    )
    tp1_name = "Fixed 1:3 R:R TP (100%)"
    tp2_name = "Fixed 1:3 R:R TP (100%)"
    fixed_sl_no_trail = True

    def _compute_fixed_rr_levels(
        self, direction: str, entry: float, sh: float, sl: float,
        prev_h: float, cur_h: float, prev_l: float, cur_l: float,
    ) -> tuple[float, float] | None:
        if entry <= 0:
            return None
        if direction == "SHORT":
            stop_px = max(sh, prev_h, cur_h) * (1.0 + BOX_FIXED_SL_BUFFER)
            if stop_px <= entry * 1.001:
                return None
            sl_dist = (stop_px - entry) / entry
            if sl_dist < BOX_FIXED_MIN_SL_PCT or sl_dist > BOX_FIXED_MAX_SL_PCT:
                return None
            tp_px = entry * (1.0 - BOX_FIXED_RR_MULT * sl_dist)
            if tp_px <= 0:
                return None
            return stop_px, tp_px
        stop_px = min(sl, prev_l, cur_l) * (1.0 - BOX_FIXED_SL_BUFFER)
        if stop_px >= entry * 0.999 or stop_px <= 0:
            return None
        sl_dist = (entry - stop_px) / entry
        if sl_dist < BOX_FIXED_MIN_SL_PCT or sl_dist > BOX_FIXED_MAX_SL_PCT:
            return None
        tp_px = entry * (1.0 + BOX_FIXED_RR_MULT * sl_dist)
        return stop_px, tp_px

    def evaluate_signal(
        self,
        pair,
        levels=None,
        margin_inr=100000,
        leverage=DEFAULT_LEVERAGE,
        usd_inr=85.0,
        allow_box_flip: bool = False,
    ):
        levels = levels or self.compute_levels(pair)
        if not levels:
            return None
        df_15m = _closed_15m(pair, 200)
        if df_15m.empty or len(df_15m) < 3:
            return None

        rh, rl = float(levels["RH"]), float(levels["RL"])
        sh, sl = float(levels["SH"]), float(levels["SL"])
        mid = float(levels["MID"])
        if rh <= rl:
            return None
        daily_ema50 = float(levels.get("EMA50", rh))
        daily_ema200 = float(levels.get("EMA200", rh))
        daily_close = float(levels.get("daily_close", mid))
        trend_bias = levels.get("trend_bias") or classify_daily_ema_bias(daily_close, daily_ema50, daily_ema200)
        session = eng.get_current_session_info(datetime.now(IST))

        recs_15m = df_15m.to_dict("records")
        c15 = recs_15m[-1]
        prev_c15 = recs_15m[-2]

        c15_close = float(c15["close"])
        c15_open = float(c15.get("open", c15_close))
        c15_high = float(c15["high"])
        c15_low = float(c15["low"])
        prev_c15_high = float(prev_c15["high"])
        prev_c15_low = float(prev_c15["low"])
        prev_c15_close = float(prev_c15["close"])

        candle_time = datetime.fromtimestamp(c15["timestamp"] / 1000, tz=IST).strftime("%H:%M IST")
        bias_label = (
            f"Daily Bearish (<50 EMA ${daily_ema50:,.2f} & <200 EMA ${daily_ema200:,.2f})" if trend_bias == "BEARISH"
            else (
                f"Daily Bullish (>50 EMA ${daily_ema50:,.2f} & >200 EMA ${daily_ema200:,.2f})" if trend_bias == "BULLISH"
                else f"Daily Range (Between 50 EMA ${daily_ema50:,.2f} & 200 EMA ${daily_ema200:,.2f})"
            )
        )

        out = {
            "timestamp": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            "candle_evaluated": f"Daily {trend_bias} Bias | 15m Fixed 1:3 R:R ({candle_time}) [{session['emoji']} {session['name']}]",
            "session": session, "session_name": f"{session['emoji']} {session['name']}",
            "is_prime_session": session["is_prime"], "is_us_open_candle": session["session_id"] == "NEW_YORK",
            "pair": pair, "levels": levels, "candle_ts": int(c15["timestamp"]),
            "signal": "NEUTRAL", "signal_kind": None, "trigger_zone": None,
            "trigger_reason": f"{bias_label}: Watching RH ${rh:,.2f} & RL ${rl:,.2f} for 2-candle sweep -> Fixed SH/SL 1:3 R:R",
            "setup": f"WAIT / WATCHING RH ${rh:,.2f} & RL ${rl:,.2f} ({bias_label} • Fixed SH/SL 1:3 R:R)",
            "entry": c15_close, "entry2_sweep": 0.0, "stop_loss": 0.0, "tp1": 0.0, "tp2": 0.0,
            "daily_trend_summary": bias_label, "fixed_sl_no_trail": True,
        }
        out.update(position_metrics(pair, c15_close, 0.0, 0.0, 0.0, margin_inr, leverage, usd_inr, entry2_sweep=0.0))

        bear_ok = (
            (trend_bias in ("BEARISH", "NEUTRAL"))
            and (prev_c15_high >= rh) and (c15_close < rh)
            and (c15_close < c15_open) and (c15_close < prev_c15_close)
        )
        bull_ok = (
            (trend_bias in ("BULLISH", "NEUTRAL"))
            and (prev_c15_low <= rl) and (c15_close > rl)
            and (c15_close > c15_open) and (c15_close > prev_c15_close)
        )

        if bear_ok or bull_ok:
            direction = "SHORT" if bear_ok else "LONG"
            ref_px = rh if direction == "SHORT" else rl
            entry = eng.round_asset_price(c15_close, ref_px)
            lvls = self._compute_fixed_rr_levels(
                direction, entry, sh, sl, prev_c15_high, c15_high, prev_c15_low, c15_low
            )
            if lvls is not None:
                stop_raw, tp_raw = lvls
                stop = eng.round_asset_price(stop_raw, ref_px)
                tp = eng.round_asset_price(tp_raw, ref_px)
                sl_pct = abs(stop - entry) / entry * 100.0
                z_lbl = f"RH (${rh:,.2f})" if direction == "SHORT" else f"RL (${rl:,.2f})"
                sl_anchor = f"SH (${sh:,.2f})" if direction == "SHORT" else f"SL (${sl:,.2f})"
                reason = (
                    f"{bias_label} | Swept {z_lbl} + 15m rejection | "
                    f"100% Maker Limit @ ${entry:,.4f} | Fixed Structural SL ${stop:,.4f} ({sl_pct:.2f}% beyond {sl_anchor}, no BE trail) | "
                    f"Fixed 1:3 R:R TP ${tp:,.4f} (100% Exit + Daily Lock)"
                )
                out.update({
                    "signal": direction,
                    "signal_kind": "BOX_FIXED_RR",
                    "trigger_zone": "Sell Zone RH-SH" if direction == "SHORT" else "Buy Zone RL-SL",
                    "trigger_reason": reason,
                    "setup": f"{'SELL (Short)' if direction == 'SHORT' else 'BUY (Long)'}: {z_lbl} Sweep -> Fixed 1:3 R:R ({session['name']})",
                    "entry": entry, "entry2_sweep": 0.0, "stop_loss": stop, "tp1": tp, "tp2": tp,
                    "candle_ts": int(c15["timestamp"]), "fixed_sl_no_trail": True,
                })
                out.update(position_metrics(pair, entry, stop, tp, tp, margin_inr, leverage, usd_inr, entry2_sweep=0.0))
                return self._stamp(out)

        return self._stamp(out)

    def plan_setups(self, pair, levels, live_price, margin_inr, leverage, usd_inr):
        if not levels:
            return {"BUY": None, "SELL": None, "note": "Box levels unavailable."}
        sig = self.evaluate_signal(pair, levels, margin_inr, leverage, usd_inr)
        rh, rl = float(levels["RH"]), float(levels["RL"])
        sh, sl = float(levels["SH"]), float(levels["SL"])
        trend_bias = levels.get("trend_bias") or classify_daily_ema_bias(
            float(levels.get("daily_close", levels["MID"])),
            float(levels.get("EMA50", levels["MID"])),
            float(levels.get("EMA200", levels["MID"])),
        )

        def _make_plan(direction: str):
            is_long = direction == "BUY"
            entry = eng.round_asset_price(rl if is_long else rh, rl if is_long else rh)
            lvls = self._compute_fixed_rr_levels(
                "LONG" if is_long else "SHORT", entry, sh, sl, rh, rh, rl, rl
            )
            if lvls is None:
                return None
            stop = eng.round_asset_price(lvls[0], entry)
            tp = eng.round_asset_price(lvls[1], entry)
            d = {
                "direction": direction,
                "entry": entry, "entry2_sweep": 0.0, "stop_loss": stop, "tp1": tp, "tp2": tp,
                "fixed_sl_no_trail": True,
                "setup": f"Planned Fixed 1:3 R:R {'BUY @ RL' if is_long else 'SELL @ RH'}",
                "trigger_reason": (
                    f"Planned ({trend_bias}): 100% Maker Limit @ {'RL' if is_long else 'RH'} ${entry:,.4f} | "
                    f"Fixed SL ${stop:,.4f} (beyond {'SL' if is_long else 'SH'}, no BE trail) | "
                    f"Fixed 1:3 R:R TP ${tp:,.4f} (Daily Lock on TP/SL)"
                ),
            }
            d.update(position_metrics(pair, entry, stop, tp, tp, margin_inr, leverage, usd_inr, entry2_sweep=0.0))
            return self._stamp(d)

        b = _make_plan("BUY")
        s = _make_plan("SELL")
        if sig and sig.get("signal") == "LONG":
            return {"BUY": self._stamp({**sig, "direction": "BUY"}), "SELL": s,
                    "note": f"⚡ Live confirmed 15m LONG (Fixed 1:3 R:R): {sig.get('trigger_reason')}"}
        if sig and sig.get("signal") == "SHORT":
            return {"BUY": b, "SELL": self._stamp({**sig, "direction": "SELL"}),
                    "note": f"⚡ Live confirmed 15m SHORT (Fixed 1:3 R:R): {sig.get('trigger_reason')}"}
        return {
            "BUY": b, "SELL": s,
            "note": f"Daily Bias: {trend_bias} | Fixed Structural SH/SL (no BE trail) + 100% 1:3 R:R TP + Daily TP/SL Lock.",
        }

    def backtest_entry(self, idx, candle, ctx, records):
        if idx < 1:
            return None
        box = ctx["boxes"][candle["date_str"]]
        rh, rl = float(box["RH"]), float(box["RL"])
        if rh <= rl:
            return None
        sh, sl = float(box["SH"]), float(box["SL"])
        bias = box["bias"]

        prev = records[idx - 1]
        c_open = float(candle.get("open", candle["close"]))
        c_high = float(candle["high"])
        c_low = float(candle["low"])
        c_close = float(candle["close"])
        p_high = float(prev["high"])
        p_low = float(prev["low"])
        p_close = float(prev["close"])

        bear_ok = (bias in ("BEARISH", "NEUTRAL")) and (p_high >= rh) and (c_close < rh) and (c_close < c_open) and (c_close < p_close)
        bull_ok = (bias in ("BULLISH", "NEUTRAL")) and (p_low <= rl) and (c_close > rl) and (c_close > c_open) and (c_close > p_close)
        if not (bear_ok or bull_ok):
            return None

        direction = "SHORT" if bear_ok else "LONG"
        lvls = self._compute_fixed_rr_levels(direction, c_close, sh, sl, p_high, c_high, p_low, c_low)
        if lvls is None:
            return None
        stop_px, tp_px = lvls
        tag = (
            "Daily <50/200 EMA" if bias == "BEARISH"
            else ("Daily >50/200 EMA" if bias == "BULLISH" else "Daily Range (Between 50/200 EMA)")
        )
        z_lbl = "Swept RH" if direction == "SHORT" else "Swept RL"
        return {
            "direction": direction,
            "entry": c_close,
            "entry2_sweep": 0.0,
            "stop": stop_px,
            "tp1": tp_px,
            "tp2": tp_px,
            "tp1_label": "Fixed 1:3 R:R TP (100%)",
            "tp2_label": "Fixed 1:3 R:R TP (100%)",
            "reason": f"{tag} + {z_lbl} (Fixed SH/SL • 1:3 R:R • No BE Trail)",
            "strategy_tag": "Box Fixed 1:3 R:R",
            "fixed_sl_no_trail": True,
        }


# ----------------------------------------------------------------------------------------------
# Weekly Auto Router (AutoTrade): 7d trend UP/DOWN -> EMA Cross Trend (trailing 200 EMA SL);
# 7d RANGE -> Box Fixed 1:3 R:R. Never both on the same day (1 resolved trade per day).
# ----------------------------------------------------------------------------------------------
ROUTER_MODE_ID = "weekly_auto_router"


def router_allows(strategy_id: str, pair: str) -> tuple[bool, str]:
    """Live routing rule shared by the scanner and execution guards."""
    trend, ret = live_weekly_trend(pair)
    lbl = f"7d trend {trend} ({ret:+.1f}%)"
    if strategy_id == "ema_cross_trend":
        return trend in ("UP", "DOWN"), f"{lbl}: EMA Cross Trend {'active' if trend != 'RANGE' else 'paused (range week)'}"
    if strategy_id == "box_fixed_rr":
        return trend == "RANGE", f"{lbl}: Box Fixed 1:3 {'active (range week)' if trend == 'RANGE' else 'paused (trend week)'}"
    return False, f"{lbl}: {strategy_id} not used by the Weekly Auto Router"


class WeeklyAutoRouterStrategy(Strategy):
    id = ROUTER_MODE_ID
    name = "Weekly Auto Router (Trend -> EMA Cross Trend | Range -> Box Fixed 1:3)"
    short = "Weekly Auto Router"
    timeframe = "7d Trend -> EMA Cross Trend | 7d Range -> Box Fixed 1:3 R:R"
    description = (
        "Routes by the 7-day trend: trending weeks trade EMA Cross Trend (first 50 EMA bounce after a 50/200 cross, "
        "trailing 200 EMA SL); ranging weeks trade Box Fixed 1:3 R:R (fixed SH/SL, 100% 1:3 TP). One resolved trade per day."
    )
    daily_warmup_days = 1000
    tp1_name, tp2_name = "Trend: trailing 200 EMA | Range: 1:3 TP", "Trend: trailing 200 EMA | Range: 1:3 TP"
    uses_live_price = True

    def __init__(self):
        self.ema = EmaCrossTrendStrategy()
        self.box = STRATEGY_REGISTRY.get("box_fixed_rr") if "STRATEGY_REGISTRY" in globals() else None

    def _box(self):
        return self.box or STRATEGY_REGISTRY["box_fixed_rr"]

    def compute_levels(self, pair):
        return self._box().compute_levels(pair)

    def evaluate_signal(self, pair, levels=None, margin_inr=100000, leverage=DEFAULT_LEVERAGE, usd_inr=85.0, allow_box_flip: bool = False):
        trend = live_weekly_trend(pair)[0]
        if trend in ("UP", "DOWN"):
            return self.ema.evaluate_signal(pair, None, margin_inr, leverage, usd_inr)
        return self._box().evaluate_signal(pair, levels, margin_inr, leverage, usd_inr)

    def plan_setups(self, pair, levels, live_price, margin_inr, leverage, usd_inr):
        return self._box().plan_setups(pair, levels, live_price, margin_inr, leverage, usd_inr)

    def prepare_backtest(self, df, df_daily):
        ema_ctx = self.ema.prepare_backtest(df, df_daily)
        # ema200_15m at the top level: the backtest exit engine trails EMA Cross Trend stops from strat_ctx["ema200_15m"]
        return {"ema": ema_ctx, "box": self._box().prepare_backtest(df, df_daily),
                "weekly": weekly_trend_map_from_daily(df_daily), "ema200_15m": ema_ctx["ema200_15m"]}

    def backtest_has_context(self, candle, ctx):
        return self._box().backtest_has_context(candle, ctx["box"])

    def backtest_entry(self, idx, candle, ctx, records):
        trend = (ctx.get("weekly") or {}).get(candle["date_str"], ("RANGE", 0.0))[0]
        if trend in ("UP", "DOWN"):
            return self.ema.backtest_entry(idx, candle, ctx["ema"], records)
        return self._box().backtest_entry(idx, candle, ctx["box"], records)


# ----------------------------------------------------------------------------------------------
# MTF 50 EMA Trend (Experiment): Multi-Timeframe 1D + 4H + 1H Strategy
#   Step 1 — 1D Macro Bias & Chop Filter: 2 consecutive completed 1D closes across rising/falling
#            1D 50 EMA + ADX(14) & recent-whipsaw chop guard -> permission only (LONG / SHORT / CASH).
#   Step 2 — 4H Pullback Zone & Tight Swing SL: requires recent 4H pullback into 4H 50 EMA zone
#            (anti-chase extension filter <= 2.0x 4H ATR14) & places initial SL behind nearest
#            4H swing high/low + 0.25x 4H ATR14 buffer.
#   Step 3 — 1H Sniper Entry Trigger: closed 1H bar crosses/reclaims back across 1H 50 EMA in the
#            aligned 1D/4H trend direction (optional liquidity wick sweep across 1H 50 EMA).
#   Step 4 — Split Trailing Exit (4H + 1D Combo): closes 50% after 2 consecutive closed 4H candles
#            cross 4H 50 EMA against the trade (and locks runner SL to breakeven if in profit);
#            trails remaining 50% runner until a completed 1D candle closes across 1D 50 EMA.
# ----------------------------------------------------------------------------------------------
MTF_EMA50_STRATEGIES = ("mtf_ema50_1d_4h_1h",)
MTF_SLOPE_BARS = 5
MTF_SLOPE_MIN_PCT = 0.25
MTF_MAX_WHIPSAWS = 2
MTF_WHIPSAW_LOOKBACK = 12
MTF_ZONE_ATR_MULT = 0.50
MTF_ZONE_LOOKBACK_4H = 3
MTF_MAX_EXT_ATR_4H = 2.0
MTF_SL_SWING_4H = 4
MTF_SL_ATR_BUF = 0.50
MTF_MIN_SL_PCT = 0.50
MTF_MAX_SL_PCT = 12.0
MTF_FAR_TP_PCT = 35.0
MTF_MAINT_MARGIN_BUF = 0.006  # 0.60% isolated maintenance margin buffer for CoinDCX/Binance futures
MTF_MIN_BE_OFFSET_FRAC = 0.0025  # +0.25% minimum Runner BE offset (covers fees + funding)


def mtf_allowed_autotrade_pairs(universe_key: str | None = None) -> tuple[str, ...]:
    """Returns allowed AutoTrade pairs for `mtf_ema50_1d_4h_1h` (v50 default: All-12 High-Vol Watchlist)."""
    uk = str(universe_key or get_strategy_tuning().get("mtf_autotrade_universe") or "all_12").strip().lower()
    if uk == "top4_highbeta":
        return ("B-ETH_USDT", "B-SOL_USDT", "B-DOGE_USDT", "B-XRP_USDT")
    if uk == "top5_majors":
        return ("B-BTC_USDT", "B-ETH_USDT", "B-SOL_USDT", "B-XRP_USDT", "B-DOGE_USDT")
    if uk == "all_12":
        return tuple(getattr(eng, "HIGH_VOL_FUTURES_UNIVERSE", ("B-ETH_USDT",)))
    return ("B-ETH_USDT",)


def mtf_dynamic_leverage(sl_dist_pct: float, max_leverage: int = 5) -> tuple[int, float]:
    """
    v2/v50 Dynamic Leverage Cap (Liquidation Protection) based on structural 4H/1H SL distance:
      - Steps through `(10, 7, 5, 4, 3, 2)` up to `max_leverage` (default 5x; v50 live default 7x)
        honoring tier ceilings (`<=7.0%` for >=5x, `<=10.0%` for 3x-4x, `<=12.0%` for 2x) AND
        strictly enforcing `sl_dist <= 0.50 * est_liq_dist` (at 7x, est_liq_dist = 13.686% -> SL <= 6.843%).
      - Rejects (returns 0) if sl_dist > 12.0%, sl_dist < MTF_MIN_SL_PCT, or no tier satisfies <= 50% est_liq_dist.
    Returns `(leverage_used, est_liq_dist_pct)`.
    """
    sl_p = float(sl_dist_pct or 0.0)
    if sl_p < MTF_MIN_SL_PCT or sl_p > MTF_MAX_SL_PCT:
        return 0, 0.0
    cap_lev = max(1, int(max_leverage or 5))
    if sl_p <= 7.0:
        tier_cap = max(5, cap_lev)
    elif sl_p <= 10.0:
        tier_cap = 3
    else:
        tier_cap = 2
    max_cand = min(tier_cap, cap_lev)
    last_liq = 0.0
    for cand in (10, 7, 5, 4, 3, 2, 1):
        if cand > max_cand:
            continue
        est_liq = max(0.0, ((1.0 / cand) - MTF_MAINT_MARGIN_BUF) * 100.0)
        last_liq = est_liq
        if sl_p <= 0.50 * est_liq:
            return cand, round(est_liq, 3)
    return 0, round(last_liq, 3)


def mtf_runner_be_offset_frac(rt_cost_frac: float = 0.00218, accrued_funding_frac: float = 0.0) -> float:
    """
    v2 Runner Breakeven offset: max(+0.25%, round_trip_cost + accrued_funding + 0.05%)
    so multi-week runners never close at a net loss after funding and slippage.
    """
    return max(MTF_MIN_BE_OFFSET_FRAC, float(rt_cost_frac or 0.0) + max(0.0, float(accrued_funding_frac or 0.0)) + 0.0005)


def mtf_resample_ohlcv(df_src: pd.DataFrame, bucket_ms: int) -> pd.DataFrame:
    """Resamples lower-timeframe OHLCV (e.g. 15m or 1h) into exact UTC-aligned closed 1H or 4H candles."""
    if df_src is None or df_src.empty:
        return pd.DataFrame()
    d = df_src.sort_values("timestamp").reset_index(drop=True).copy()
    ts_arr = d["timestamp"].astype("int64").to_numpy()
    src_step = int(np.median(np.diff(ts_arr))) if len(ts_arr) >= 2 else 0
    d["b_ts"] = (d["timestamp"].astype("int64") // int(bucket_ms)) * int(bucket_ms)
    g = (
        d.groupby("b_ts", as_index=False)
        .agg(
            timestamp=("b_ts", "first"),
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
            _n=("close", "count"),
        )
        .sort_values("timestamp")
        .reset_index(drop=True)
    )
    # Drop trailing partial bucket if source step is strictly smaller than target bucket (prevents developing-bar peek)
    if src_step > 0 and int(bucket_ms) > src_step and len(g) >= 2:
        expected_n = max(1, int(round(int(bucket_ms) / src_step)))
        if int(g["_n"].iloc[-1]) < expected_n:
            g = g.iloc[:-1].reset_index(drop=True)
    return g.drop(columns=["_n"])


def mtf_calc_atr(df: pd.DataFrame, period: int = 14) -> np.ndarray:
    """Wilder-smoothed ATR(period) as numpy float array."""
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    c = df["close"].to_numpy(float)
    prev_c = np.roll(c, 1)
    prev_c[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    return pd.Series(tr).ewm(alpha=1.0 / max(1, int(period)), adjust=False).mean().to_numpy(float)


def mtf_calc_adx(df: pd.DataFrame, period: int = 14) -> np.ndarray:
    """Wilder-smoothed ADX(period) as numpy float array for Daily chop filtering."""
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    c = df["close"].to_numpy(float)
    up_move = h - np.roll(h, 1)
    dn_move = np.roll(l, 1) - l
    up_move[0] = 0.0
    dn_move[0] = 0.0
    plus_dm = np.where((up_move > dn_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((dn_move > up_move) & (dn_move > 0), dn_move, 0.0)
    prev_c = np.roll(c, 1)
    prev_c[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    a = 1.0 / max(1, int(period))
    atr = pd.Series(tr).ewm(alpha=a, adjust=False).mean().to_numpy(float)
    plus_di = 100.0 * pd.Series(plus_dm).ewm(alpha=a, adjust=False).mean().to_numpy(float) / np.maximum(atr, 1e-12)
    minus_di = 100.0 * pd.Series(minus_dm).ewm(alpha=a, adjust=False).mean().to_numpy(float) / np.maximum(atr, 1e-12)
    dx = 100.0 * np.abs(plus_di - minus_di) / np.maximum(plus_di + minus_di, 1e-12)
    return pd.Series(dx).ewm(alpha=a, adjust=False).mean().to_numpy(float)


def mtf_calc_supertrend(
    df: pd.DataFrame,
    period: int = 10,
    multiplier: float = 3.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Strictly causal Supertrend(period, multiplier) using Wilder ATR. Returns `(direction [+1/-1], line)`."""
    if df is None or df.empty:
        return np.array([], dtype=np.int8), np.array([], dtype=np.float64)
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    c = df["close"].to_numpy(float)
    n = len(c)
    atr = mtf_calc_atr(df, period)
    hl2 = 0.5 * (h + l)
    basic_up = hl2 + multiplier * atr
    basic_dn = hl2 - multiplier * atr
    final_up = np.copy(basic_up)
    final_dn = np.copy(basic_dn)
    direction = np.ones(n, dtype=np.int8)
    st_line = np.copy(final_dn)
    for i in range(1, n):
        final_up[i] = basic_up[i] if (basic_up[i] < final_up[i - 1] or c[i - 1] > final_up[i - 1]) else final_up[i - 1]
        final_dn[i] = basic_dn[i] if (basic_dn[i] > final_dn[i - 1] or c[i - 1] < final_dn[i - 1]) else final_dn[i - 1]
        if direction[i - 1] == 1:
            if c[i] < final_dn[i]:
                direction[i], st_line[i] = -1, final_up[i]
            else:
                direction[i], st_line[i] = 1, final_dn[i]
        else:
            if c[i] > final_up[i]:
                direction[i], st_line[i] = 1, final_dn[i]
            else:
                direction[i], st_line[i] = -1, final_up[i]
    return direction, st_line


def mtf_daily_bias_series(
    df1d: pd.DataFrame,
    adx_min: float = 18.0,
    slope_bars: int = MTF_SLOPE_BARS,
    slope_min_pct: float = MTF_SLOPE_MIN_PCT,
    max_whipsaws: int = MTF_MAX_WHIPSAWS,
    whipsaw_lookback: int = MTF_WHIPSAW_LOOKBACK,
    require_ema200: bool | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Causal Step 1 Daily Bias & Chop Filter on completed 1D candles:
      - 2 consecutive 1D closes above rising / below falling 1D 50 EMA + ADX + whipsaw filter.
      - v46 Macro Alignment Filter (`require_ema200` / `mtf_ema200_filter`, default True):
        requires `1D EMA50 > 1D EMA200` for LONG (+1) and `1D EMA50 < 1D EMA200` for SHORT (-1).
      returns (bias_arr [+1/-1/0], ema50_arr, adx_arr, slope_pct_arr).
    """
    use_ema200 = (
        bool(get_strategy_tuning().get("mtf_ema200_filter", True))
        if require_ema200 is None
        else bool(require_ema200)
    )
    c = df1d["close"].to_numpy(float)
    e50 = df1d["close"].astype(float).ewm(span=50, adjust=False).mean().to_numpy(float)
    e200 = df1d["close"].astype(float).ewm(span=200, adjust=False).mean().to_numpy(float)
    adx = mtf_calc_adx(df1d, 14)
    n = len(c)
    bias = np.zeros(n, dtype=int)
    slope_arr = np.zeros(n, dtype=float)
    above = c > e50
    min_i = max(55, int(slope_bars), int(whipsaw_lookback))
    for i in range(min_i, n):
        slope_pct = (e50[i] - e50[i - slope_bars]) / max(e50[i - slope_bars], 1e-12) * 100.0
        slope_arr[i] = slope_pct
        bull_2 = (c[i] > e50[i]) and (c[i - 1] > e50[i - 1])
        bear_2 = (c[i] < e50[i]) and (c[i - 1] < e50[i - 1])
        if not (bull_2 or bear_2):
            continue
        if use_ema200:
            if bull_2 and not (e50[i] > e200[i]):
                continue
            if bear_2 and not (e50[i] < e200[i]):
                continue
        if bull_2 and slope_pct < slope_min_pct:
            continue
        if bear_2 and slope_pct > -slope_min_pct:
            continue
        if adx_min > 0 and adx[i] < adx_min:
            continue
        w_slice = above[i - whipsaw_lookback:i + 1]
        crosses = int(np.sum(w_slice[1:] != w_slice[:-1]))
        if crosses > max_whipsaws:
            continue
        bias[i] = 1 if bull_2 else -1
    return bias, e50, adx, slope_arr


def _closed_tf_candles(pair: str, interval: str, limit: int) -> pd.DataFrame:
    """Fetches strictly COMPLETED candles for 1h / 4h / 1d (drops any still-open developing candle)."""
    df = eng.fetch_coindcx_candles(pair=pair, interval=interval, limit=limit, sync_live_price=False)
    if df is None or df.empty:
        return pd.DataFrame()
    d = df.sort_values("timestamp").reset_index(drop=True)
    # Strictly drop any still-forming candle whose UTC close timestamp > wall-clock UTC now
    iv_ms = {"1h": 3600_000, "4h": 14400_000, "1d": 86400_000}.get(interval, 3600_000)
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    closed_d = d[(d["timestamp"].astype("int64") + iv_ms) <= now_ms].reset_index(drop=True)
    if len(closed_d) >= 2:
        d = closed_d
    elif len(d) >= 2:
        d = d.iloc[:-1].reset_index(drop=True)
    d["EMA50"] = d["close"].astype(float).ewm(span=50, adjust=False).mean()
    d["EMA200"] = d["close"].astype(float).ewm(span=200, adjust=False).mean()
    d["ATR14"] = mtf_calc_atr(d, 14)
    return d


def compute_reverse_leverage_slot_sizing(
    wallet_inr: float,
    avail_inr: float,
    sl_dist_frac: float,
    rt_cost_frac: float,
    risk_pct: float = 3.0,
    slot_margin_pct: float = 45.0,
    max_lev: int = 4,
) -> tuple[float, float, int]:
    """
    v47/v50 Dedicated-Wallet Capital Utilization ('Reverse-Leverage Slot Sizing'):
      1. Sizes total position notional strictly from `risk_pct`% of wallet divided by `(sl_dist_frac + rt_cost_frac)`.
      2. Steps leverage (`2x..max_lev`, up to `7x` in v50 with `30%` slot margin) so each trade locks `slot_margin_pct`%
         of wallet while preserving `3.0%` fixed SL risk and wide isolated liquidation buffer.
      Returns `(margin_inr, notional_inr, eff_leverage)`.
    """
    w = max(0.0, float(wallet_inr or 0.0))
    av = max(0.0, float(avail_inr or 0.0))
    sld = max(0.001, float(sl_dist_frac or 0.001))
    rtc = max(0.0, float(rt_cost_frac or 0.0))
    rp = min(5.0, max(0.5, float(risk_pct or 3.0)))
    cap_lev = min(10, max(2, int(max_lev or 4)))
    if w <= 0 or av <= 0:
        return 0.0, 0.0, cap_lev
    raw_notional = (w * (rp / 100.0)) / (sld + rtc)
    max_notional_avail = av * 0.96 * cap_lev
    notional = min(raw_notional, max_notional_avail)
    sm_pct = max(0.0, float(slot_margin_pct or 0.0))
    if sm_pct <= 0:
        eff_lev = cap_lev
    else:
        desired_m = min(av * 0.96, w * (sm_pct / 100.0))
        eff_lev = max(2, min(cap_lev, int(np.ceil(notional / max(desired_m, 1.0)))))
    margin_v = min(av * 0.96, notional / max(1, eff_lev))
    notional = margin_v * eff_lev
    return round(margin_v, 2), round(notional, 2), int(eff_lev)


def evaluate_active_structure_and_reversal_guard(
    pair: str,
    is_long: bool,
    entry_px: float,
    avg_entry_px: float,
    init_sl_px: float,
    cur_sl_px: float,
    opened_ts: float,
    near_sr_level: float = 0.0,
    sr_checked: bool = False,
    already_scaled_out: bool = False,
    strategy_id: str = "mtf_ema50_1d_4h_1h",
    single_tp_only: bool = False,
    live_px: float = 0.0,
    df_15m_override: pd.DataFrame | None = None,
    box_levels_override: dict | None = None,
) -> dict:
    """
    v47 Active Structure & Reversal Manager (shared by MTF V1a & Box Sweep, Live/Paper):
      1. 45m-1h (`3-4 x 15m` closed bars) S/R Break-or-Bail Watchdog near `PDH/RH/SH` or `PDL/RL/SL`:
           - Confirmed breakout beyond S/R -> locks Fee-Protected Breakeven SL (`avg_entry * (1 +/- 0.25%)`).
           - Rejection off S/R against trade -> exits early at market near scratch (`early_exit=True`).
      2. Pre-TP1 Profit & Reversal Guard:
           - `>= +1.40R` favorable excursion -> locks Fee-Protected Breakeven SL (`avg_entry * (1 +/- 0.28%)`).
           - `>= +0.85R` favorable excursion -> cuts SL risk by 60% (`-1.0R -> -0.40R`), AND if price touched
             an opposing S/R wall (`PDH/RH`, `PDL/RL`, `1D EMA50/200`) and printed `2` consecutive 15m reversal
             closes while still in net profit (`> +0.30%`), triggers early profit-protect exit (`early_exit=True`).
    """
    res = {
        "early_exit": False,
        "new_sl": 0.0,
        "be_locked": False,
        "ratchet_tier": "",
        "sr_checked": bool(sr_checked),
        "near_sr_level": float(near_sr_level or 0.0),
        "reason": "",
    }
    if already_scaled_out or entry_px <= 0:
        return res
    try:
        tuning = get_strategy_tuning()
        sr_on = bool(tuning.get("sr_break_or_bail_enabled", True))
        rev_on = bool(tuning.get("pre_tp1_reversal_guard_enabled", True))
        if not sr_on and not rev_on:
            return res

        side = 1 if is_long else -1
        avg_e = float(avg_entry_px or entry_px)
        init_sl = float(init_sl_px or cur_sl_px or 0.0)
        cur_sl = float(cur_sl_px or init_sl)
        r_dist = abs(entry_px - init_sl) if init_sl > 0 else 0.0
        opened_ms = int(float(opened_ts or 0.0) * 1000)

        df15 = df_15m_override if df_15m_override is not None else _closed_15m(pair, 24)
        post_15 = pd.DataFrame()
        if df15 is not None and not df15.empty and "timestamp" in df15.columns:
            post_15 = df15[(df15["timestamp"].astype("int64") + 900_000) > opened_ms].reset_index(drop=True)

        box_lv = box_levels_override
        if box_lv is None and (sr_on or rev_on):
            try:
                box_lv = eng.calculate_daily_box_levels(pair)
            except Exception:
                box_lv = None

        sr_lvl = float(near_sr_level or 0.0)
        if sr_lvl <= 0 and isinstance(box_lv, dict):
            rh_b, rl_b = float(box_lv.get("RH", 0.0) or 0.0), float(box_lv.get("RL", 0.0) or 0.0)
            sh_b, sl_b = float(box_lv.get("SH", 0.0) or 0.0), float(box_lv.get("SL", 0.0) or 0.0)
            if not is_long:
                for cand_sr in (rl_b, sl_b):
                    if cand_sr > 0 and -0.002 <= ((entry_px - cand_sr) / entry_px) <= 0.008:
                        sr_lvl = cand_sr
                        break
            else:
                for cand_sr in (rh_b, sh_b):
                    if cand_sr > 0 and -0.002 <= ((cand_sr - entry_px) / entry_px) <= 0.008:
                        sr_lvl = cand_sr
                        break
            res["near_sr_level"] = sr_lvl

        px_now = float(live_px or (float(post_15["close"].iloc[-1]) if not post_15.empty else entry_px))
        if (not post_15.empty) and live_px > 0 and abs(float(post_15["close"].iloc[-1]) - float(live_px)) / max(float(live_px), 1e-12) > 0.05:
            post_15 = pd.DataFrame()

        # 1. 45m-1h (3-4 closed 15m bars) S/R Break-or-Bail Watchdog
        if sr_on and (not sr_checked) and len(post_15) >= 3:
            res["sr_checked"] = True
            c_sub = post_15["close"].astype(float).to_numpy()
            o_sub = post_15["open"].astype(float).to_numpy()
            last_c15, last_o15 = float(c_sub[-1]), float(o_sub[-1])
            if strategy_id == "box_theory" and (not single_tp_only) and isinstance(box_lv, dict):
                # Intact-Box Fade Watchdog: after 45m-1h, if price failed to reject away from swept edge & accepted past RH/RL -> bail!
                # Guard against midnight daily-box rollovers shifting RH/RL >3% away from the original swept entry edge.
                edge_lvl = float(box_lv.get("RL" if is_long else "RH", 0.0) or 0.0)
                if edge_lvl > 0 and abs(edge_lvl - entry_px) / max(entry_px, 1e-12) <= 0.03:
                    stalled_outside = (last_c15 < edge_lvl * 0.999 and last_c15 < last_o15) if is_long else (last_c15 > edge_lvl * 1.001 and last_c15 > last_o15)
                    if stalled_outside:
                        res["early_exit"] = True
                        res["reason"] = f"45m-1h Box Edge Stall/Acceptance Bail @ ${last_c15:,.4f} (edge ${edge_lvl:,.4f})"
                        return res
            elif sr_lvl > 0:
                broke = (last_c15 > sr_lvl * 1.0015) if is_long else (last_c15 < sr_lvl * 0.9985)
                rejected = (not broke) and (
                    (last_c15 < last_o15 and last_c15 < avg_e * 0.998)
                    if is_long
                    else (last_c15 > last_o15 and last_c15 > avg_e * 1.002)
                )
                if rejected:
                    res["early_exit"] = True
                    res["reason"] = f"45m-1h Major S/R Rejection Bail @ ${last_c15:,.4f} (S/R ${sr_lvl:,.4f} held)"
                    return res
                if broke:
                    be_cand = eng.round_asset_price(avg_e * (1.0 + side * 0.0025), avg_e)
                    if (is_long and be_cand > cur_sl and be_cand < px_now * 0.999) or (
                        (not is_long) and (cur_sl <= 0 or be_cand < cur_sl) and be_cand > px_now * 1.001
                    ):
                        res["new_sl"] = be_cand
                        res["be_locked"] = True
                        res["ratchet_tier"] = "be"
                        res["reason"] = f"45m-1h S/R Breakout Confirmed (${sr_lvl:,.4f}) -> BE SL ${be_cand:,.4f}"
                        cur_sl = be_cand

        # 2. Pre-TP1 Profit & Reversal Guard (v49 REC B on MTF: Tier-0 +0.50R -> -0.55R, +0.85R -> -0.40R, +1.25R -> BE; non-MTF: +0.85R/+1.40R)
        if rev_on and r_dist > 0:
            max_hi = max(px_now, float(post_15["high"].max()) if not post_15.empty else px_now)
            min_lo = min(px_now, float(post_15["low"].min()) if not post_15.empty else px_now)
            fav_move = (max_hi - entry_px) if is_long else (entry_px - min_lo)
            _is_mtf_g = str(strategy_id or "") in MTF_EMA50_STRATEGIES
            tier0_r = float(tuning.get("pre_tp1_tier0_r", 0.50) if tuning.get("pre_tp1_tier0_r") is not None else 0.50) if _is_mtf_g else 0.0
            tier0_sl_r = float(tuning.get("pre_tp1_tier0_sl_r", 0.55) if tuning.get("pre_tp1_tier0_sl_r") is not None else 0.55)
            be_r_thr = float(tuning.get("pre_tp1_be_r", 1.25) if tuning.get("pre_tp1_be_r") is not None else 1.25) if _is_mtf_g else 1.40

            if be_r_thr > 0 and fav_move >= be_r_thr * r_dist:
                be_14 = eng.round_asset_price(avg_e * (1.0 + side * 0.28 / 100.0), avg_e)
                if (is_long and be_14 > cur_sl and be_14 < px_now * 0.999) or (
                    (not is_long) and (cur_sl <= 0 or be_14 < cur_sl) and be_14 > px_now * 1.001
                ):
                    res["new_sl"] = be_14
                    res["be_locked"] = True
                    res["ratchet_tier"] = "be"
                    res["reason"] = f"Pre-TP1 +{be_r_thr:g}R Profit Guard -> BE SL ${be_14:,.4f}"
                    cur_sl = be_14
            elif fav_move >= 0.85 * r_dist:
                half_sl = eng.round_asset_price(entry_px - side * 0.40 * r_dist, entry_px)
                if (is_long and half_sl > cur_sl and half_sl < px_now * 0.999) or (
                    (not is_long) and (cur_sl <= 0 or half_sl < cur_sl) and half_sl > px_now * 1.001
                ):
                    res["new_sl"] = half_sl
                    res["ratchet_tier"] = "085r"
                    res["reason"] = f"Pre-TP1 +0.85R Risk-Cut -> SL tightened to -0.40R (${half_sl:,.4f})"
                    cur_sl = half_sl

                # Check if peak hit an opposing S/R wall and printed 2 consecutive 15m reversal candles while still in profit
                if len(post_15) >= 2 and isinstance(box_lv, dict):
                    c1, c2 = post_15.iloc[-2], post_15.iloc[-1]
                    two_rev = (
                        (float(c1["close"]) < float(c1["open"]) and float(c2["close"]) < float(c2["open"]) and float(c2["close"]) < float(c1["close"]))
                        if is_long
                        else (float(c1["close"]) > float(c1["open"]) and float(c2["close"]) > float(c2["open"]) and float(c2["close"]) > float(c1["close"]))
                    )
                    still_net_green = (side * (float(c2["close"]) - avg_e) / max(avg_e, 1e-12)) >= 0.0030
                    if two_rev and still_net_green:
                        walls = [
                            float(box_lv.get(k, 0.0) or 0.0)
                            for k in (("RH", "SH", "EMA50", "EMA200") if is_long else ("RL", "SL", "EMA50", "EMA200"))
                        ]
                        hit_wall = any(
                            w > 0 and (
                                (w > entry_px * 1.004 and max_hi >= w * 0.9975) if is_long
                                else (w < entry_px * 0.996 and min_lo <= w * 1.0025)
                            )
                            for w in walls
                        )
                        if hit_wall:
                            res["early_exit"] = True
                            res["reason"] = f"Pre-TP1 S/R Wall 2x15m Reversal Profit-Protect @ ${float(c2['close']):,.4f}"
                            return res
            elif tier0_r > 0 and fav_move >= tier0_r * r_dist:
                t0_sl = eng.round_asset_price(entry_px - side * tier0_sl_r * r_dist, entry_px)
                if (is_long and t0_sl > cur_sl and t0_sl < px_now * 0.999) or (
                    (not is_long) and (cur_sl <= 0 or t0_sl < cur_sl) and t0_sl > px_now * 1.001
                ):
                    res["new_sl"] = t0_sl
                    res["ratchet_tier"] = "tier0"
                    res["reason"] = f"Pre-TP1 +{tier0_r:g}R Tier-0 Risk-Cut -> SL tightened to -{tier0_sl_r:g}R (${t0_sl:,.4f})"
                    cur_sl = t0_sl
    except Exception:
        pass
    return res


def evaluate_mtf_structural_reload(
    pair: str,
    is_long: bool,
    orig_entry_px: float,
    cur_avg_entry_px: float,
    init_sl_px: float,
    open_qty: float,
    leverage_used: int,
    already_scaled_out: bool,
    already_reloaded: bool,
    avail_inr: float,
    usd_inr: float,
    df1d_override: pd.DataFrame | None = None,
    df4h_override: pd.DataFrame | None = None,
    df1h_override: pd.DataFrame | None = None,
    opened_ts: float = 0.0,
) -> dict:
    """
    v47 Post-Scale-Out Structural Reload ('Zero-Giveback Pyramid'):
      Only fires AFTER 4H Supertrend(10,3) already banked 50% realized cash profit (`already_scaled_out=True`),
      at most once per trade (`already_reloaded=False`), when:
        1. 1D macro trend (including 1D EMA50 vs EMA200) is STILL active in trade direction.
        2. Price is > +1.0R beyond `orig_entry_px`, pulled back within 1.0x 4H ATR14 of 4H 50 EMA,
           and closed a fresh 1H Sniper candle across 1H 50 EMA in trend direction.
        3. Natural 4-bar 4H Swing SL (`min/max -/+ 0.35x 4H ATR`) is ALREADY strictly in profit beyond
           the NEW blended average entry (`struct_sl >= new_avg_entry * 1.0025` for LONG / `<= 0.9975` for SHORT)
           AND has >= 0.80% natural breathing room from reload price (`cl_1h`).
      Guarantees a reload NEVER turns locked profit into a loss and NEVER chokes normal 4H pullbacks!
    """
    out = {"reload": False, "add_qty": 0.0, "reload_px": 0.0, "new_avg_entry": 0.0, "new_sl": 0.0, "add_margin_inr": 0.0, "reason": ""}
    if (not already_scaled_out) or already_reloaded or open_qty <= 0 or orig_entry_px <= 0:
        return out
    try:
        tuning = get_strategy_tuning()
        if not bool(tuning.get("mtf_structural_reload_enabled", True)):
            return out
        side = 1 if is_long else -1
        lev = max(1, int(leverage_used or 3))
        u_inr = max(1.0, float(usd_inr or 85.0))
        df1d = df1d_override if df1d_override is not None else _closed_tf_candles(pair, "1d", 220)
        df4h = df4h_override if df4h_override is not None else _closed_tf_candles(pair, "4h", 120)
        df1h = df1h_override if df1h_override is not None else _closed_tf_candles(pair, "1h", 260)
        if df1d is None or len(df1d) < 60 or df4h is None or len(df4h) < 55 or df1h is None or len(df1h) < 55:
            return out

        adx_min = float(tuning.get("mtf_adx_min", 20.0))
        bias_arr, e50_1d_arr, _, _ = mtf_daily_bias_series(df1d, adx_min=adx_min)
        # Strict 1D-Gated Reload Parity (v50):
        # Once 1D Close has ever been aligned with 1D 50 EMA at or since entry (or when opened_ts == 0),
        # require active 1D Macro Bias (`int(bias_arr[-1]) == side`) before pyramiding!
        # Only while trade is still counter-1D (approaching 1D 50 EMA from below/above) allow 1H 50>/<200 + 1H 50 slope.
        _was_1d_aligned = True
        if opened_ts > 0 and "timestamp" in df1d.columns:
            _op_ms_rl = int(float(opened_ts) * 1000)
            _ct_1d_rl = df1d["timestamp"].astype("int64").to_numpy() + 86400_000
            _ent_d_idx = max(0, int(np.searchsorted(_ct_1d_rl, _op_ms_rl, side="right")) - 1)
            _c1d_sub = df1d["close"].astype(float).to_numpy()[_ent_d_idx:]
            _e1d_sub = e50_1d_arr[_ent_d_idx:]
            _was_1d_aligned = bool(np.any(_c1d_sub > _e1d_sub) if is_long else np.any(_c1d_sub < _e1d_sub))
        if _was_1d_aligned:
            if int(bias_arr[-1]) != side:
                return out
        else:
            _e200_1_s = df1h["EMA200"] if "EMA200" in df1h.columns else df1h["close"].astype(float).ewm(span=200, adjust=False).mean()
            _e50_1_now = float(df1h["EMA50"].iloc[-1])
            _e200_1_now = float(_e200_1_s.iloc[-1])
            _e50_1_b5 = float(df1h["EMA50"].iloc[-6]) if len(df1h) >= 6 else _e50_1_now
            _s5_rl = (_e50_1_now - _e50_1_b5) / max(_e50_1_b5, 1e-12) * 100.0
            _c1d_rl_ok = (_e50_1_now > _e200_1_now and _s5_rl > 0.0) if is_long else (_e50_1_now < _e200_1_now and _s5_rl < 0.0)
            if not _c1d_rl_ok:
                return out

        e50_4h = float(df4h["EMA50"].iloc[-1])
        atr_4h = float(df4h["ATR14"].iloc[-1])
        cur_1h, prev_1h = df1h.iloc[-1], df1h.iloc[-2]
        cl_1h, op_1h = float(cur_1h["close"]), float(cur_1h["open"])
        e1c, e1p = float(cur_1h["EMA50"]), float(prev_1h["EMA50"])
        r1_dist = abs(orig_entry_px - float(init_sl_px or orig_entry_px * (1.0 - side * 0.03)))
        if atr_4h <= 0 or abs(cl_1h - e50_4h) > 1.0 * atr_4h or (side * (cl_1h - orig_entry_px)) <= 1.0 * r1_dist:
            return out

        ok_1h = (
            ((float(prev_1h["close"]) <= e1p or float(cur_1h["low"]) <= e1c) and cl_1h > e1c and cl_1h > op_1h)
            if is_long
            else ((float(prev_1h["close"]) >= e1p or float(cur_1h["high"]) >= e1c) and cl_1h < e1c and cl_1h < op_1h)
        )
        if not ok_1h:
            return out

        max_add_notional_inr = max(0.0, float(avail_inr or 0.0)) * 0.50 * lev
        max_add_qty_by_avail = (max_add_notional_inr / u_inr) / cl_1h if cl_1h > 0 else 0.0
        add_qty = eng.format_order_quantity(pair, min(float(open_qty), max_add_qty_by_avail))
        add_notional_inr = add_qty * cl_1h * u_inr
        if add_qty <= 0 or add_notional_inr < 2448.0:
            return out

        avg_cur = float(cur_avg_entry_px or orig_entry_px)
        new_avg = (open_qty * avg_cur + add_qty * cl_1h) / (open_qty + add_qty)
        if is_long:
            struct_sl = float(df4h["low"].iloc[-4:].min()) - 0.35 * atr_4h
            safe_be = new_avg * 1.0025
            valid_sl = (struct_sl >= safe_be) and ((cl_1h - struct_sl) / cl_1h >= 0.008)
        else:
            struct_sl = float(df4h["high"].iloc[-4:].max()) + 0.35 * atr_4h
            safe_be = new_avg * 0.9975
            valid_sl = (struct_sl <= safe_be) and ((struct_sl - cl_1h) / cl_1h >= 0.008)
        if not valid_sl:
            return out

        new_avg_r = eng.round_asset_price(new_avg, cl_1h)
        new_sl_r = eng.round_asset_price(struct_sl, cl_1h)
        add_margin_inr = round(add_notional_inr / lev, 2)
        out.update({
            "reload": True,
            "add_qty": add_qty,
            "reload_px": eng.round_asset_price(cl_1h, cl_1h),
            "new_avg_entry": new_avg_r,
            "new_sl": new_sl_r,
            "add_margin_inr": add_margin_inr,
            "reason": (
                f"Post-Scale-Out 50% Reload ({add_qty} @ ${cl_1h:,.4f}) | "
                f"Blended Entry ${new_avg_r:,.4f} Protected by 4H Swing SL ${new_sl_r:,.4f}"
            ),
        })
    except Exception:
        pass
    return out


def live_mtf_ema50_exit_check(
    pair: str,
    is_long: bool,
    entry_px: float,
    opened_ts: float,
    already_scaled_out: bool = False,
) -> dict:
    """
    Live/Paper Step 4 exit evaluator for `mtf_ema50_1d_4h_1h`:
      - scale_out_50: True when 2 consecutive completed 4H candles closed across 4H 50 EMA against trade
                      (honoring `mtf_scale_out_profit_only`, default False = Exact Spec / Any 4H).
      - full_exit_1d: True when latest completed 1D candle closed across 1D 50 EMA against trade.
      - be_sl: Dynamic breakeven SL (>= +0.25% or rt_cost + accrued_funding + 0.05%) for remaining 50% runner.
    """
    res = {"scale_out_50": False, "full_exit_1d": False, "be_sl": 0.0, "reason": ""}
    try:
        tuning = get_strategy_tuning()
        exit_mode = str(tuning.get("mtf_exit_mode") or "split_4h_1d_be")
        profit_only = bool(tuning.get("mtf_scale_out_profit_only", False))
        side = 1 if is_long else -1
        opened_s = float(opened_ts or 0.0)
        opened_ms = int(opened_s * 1000)

        # 1. Check 1D 50 EMA Runner Exit (completed Daily candle) — with v50 Counter-1D Runner Upgrade Parity!
        #    If trade entered counter-1D (e.g. B1 1H 200 EMA LONG while 1D Close < 1D 50 EMA) and has NOT yet
        #    upgraded onto the trend side of 1D 50 EMA, trail runner via 2x post-entry 4H closes across 4H 50 EMA
        #    instead of dumping prematurely on the first 00:00 UTC daily close still below 1D 50 EMA!
        _is_counter_1d_active = False
        df1d = _closed_tf_candles(pair, "1d", 120)
        if df1d is not None and len(df1d) >= 55:
            ct_1d_arr = df1d["timestamp"].astype("int64").to_numpy() + 86400_000
            ent_1d_idx = max(0, int(np.searchsorted(ct_1d_arr, opened_ms, side="right")) - 1)
            c1d_since = df1d["close"].astype(float).to_numpy()[ent_1d_idx:]
            e1d_since = df1d["EMA50"].astype(float).to_numpy()[ent_1d_idx:]
            was_ever_1d_aligned = bool(np.any(c1d_since > e1d_since) if is_long else np.any(c1d_since < e1d_since))
            _is_counter_1d_active = not was_ever_1d_aligned
            last_1d = df1d.iloc[-1]
            if was_ever_1d_aligned and int(last_1d["timestamp"]) + 86400_000 > opened_ms:
                c1d = float(last_1d["close"])
                e1d = float(last_1d["EMA50"])
                if (is_long and c1d < e1d) or ((not is_long) and c1d > e1d):
                    res["full_exit_1d"] = True
                    res["reason"] = f"1D Close (${c1d:,.4f}) crossed 1D 50 EMA (${e1d:,.4f})"
                    return res

        df4h_cached = None
        if _is_counter_1d_active:
            df4h_cached = _closed_tf_candles(pair, "4h", 120)
            if df4h_cached is not None and len(df4h_cached) >= 55:
                cp4, cl4 = df4h_cached.iloc[-2], df4h_cached.iloc[-1]
                if int(cp4["timestamp"]) >= opened_ms:
                    cross_c1d = (
                        (float(cl4["close"]) < float(cl4["EMA50"]) and float(cp4["close"]) < float(cp4["EMA50"]))
                        if is_long
                        else (float(cl4["close"]) > float(cl4["EMA50"]) and float(cp4["close"]) > float(cp4["EMA50"]))
                    )
                    if cross_c1d:
                        res["full_exit_1d"] = True
                        res["reason"] = f"Counter-1D 2x4H Close crossed 4H 50 EMA (${float(cl4['EMA50']):,.4f})"
                        return res

        # 2. Check 4H 50% Scale-Out: v42/v50 uses 4H Supertrend(10,3.0) flip (or classic 2x 4H close across EMA50)
        if (not already_scaled_out) and exit_mode in ("split_4h_1d", "split_4h_1d_be", "pure_4h"):
            scale_mode = str(tuning.get("mtf_scale_out_mode") or "supertrend_4h").strip().lower()
            df4h = df4h_cached if df4h_cached is not None else _closed_tf_candles(pair, "4h", 120)
            if df4h is not None and len(df4h) >= 55:
                c_prev = df4h.iloc[-2]
                c_last = df4h.iloc[-1]
                if int(c_prev["timestamp"]) >= opened_ms - 14400_000:
                    if scale_mode == "supertrend_4h":
                        st_dir_4, st_line_4 = mtf_calc_supertrend(df4h, 10, 3.0)
                        ts_4h = df4h["timestamp"].astype("int64").to_numpy()
                        close_4h = ts_4h + 14400_000
                        if int(close_4h[-1]) <= opened_ms:
                            scale_trig = False
                        else:
                            entry_4h_idx = int(np.searchsorted(close_4h, opened_ms, side="right")) - 1
                            if entry_4h_idx >= len(df4h) - 1:
                                scale_trig = False
                            else:
                                start_k = max(0, entry_4h_idx)
                                st_aligned_since_entry = any(
                                    int(st_dir_4[k]) == side for k in range(start_k, len(df4h) - 1)
                                )
                                scale_trig = bool(st_aligned_since_entry and int(st_dir_4[-1]) == -side)
                        scale_reason = f"4H Supertrend(10,3.0) flipped against trade (${float(st_line_4[-1]):,.4f})"
                    else:
                        scale_trig = (
                            (int(c_last["timestamp"]) + 14400_000 > opened_ms)
                            and (
                                (float(c_last["close"]) < float(c_last["EMA50"]) and float(c_prev["close"]) < float(c_prev["EMA50"]))
                                if is_long
                                else (float(c_last["close"]) > float(c_last["EMA50"]) and float(c_prev["close"]) > float(c_prev["EMA50"]))
                            )
                        )
                        scale_reason = f"2 consecutive 4H closes crossed 4H 50 EMA (${float(c_last['EMA50']):,.4f})"
                    cur_px = float(c_last["close"])
                    in_prof = (side * (cur_px - float(entry_px or 0.0)) > 0) if entry_px > 0 else False
                    if scale_trig and (not profit_only or in_prof):
                        if exit_mode == "pure_4h":
                            res["full_exit_1d"] = True
                            res["reason"] = f"Pure 4H Exit: {scale_reason}"
                            return res
                        res["scale_out_50"] = True
                        if exit_mode == "split_4h_1d_be" and entry_px > 0 and in_prof:
                            held_hrs = max(0.0, (time.time() - opened_s) / 3600.0) if opened_s > 0 else 0.0
                            accrued_fund = int(held_hrs // 8.0) * 0.0001
                            rt_cost = (0.0005 + 0.0005) * 1.18 + 0.0010
                            be_off = mtf_runner_be_offset_frac(rt_cost_frac=rt_cost, accrued_funding_frac=accrued_fund)
                            res["be_sl"] = eng.round_asset_price(entry_px * (1.0 + side * be_off), entry_px)
                        res["reason"] = scale_reason
    except Exception:
        pass
    return res


class MtfEma50TrendStrategy(Strategy):
    id = "mtf_ema50_1d_4h_1h"
    name = "MTF 50 EMA Trend (1D Bias + Chop • 4H Pullback & 50% Exit • 1H Sniper)"
    short = "MTF 50 EMA"
    timeframe = "1D Macro Bias -> 4H 50 EMA Pullback & Swing SL -> 1H 50 EMA Trigger -> 4H/1D Split Exit"
    description = (
        "Multi-timeframe 50 EMA trend playbook assigning each timeframe one exact job: "
        "(1) Daily (1D) locks macro permission (2 consecutive closes above rising / below falling 1D 50 EMA + ADX/whipsaw chop filter); "
        "(2) 4-Hour (4H) requires a relief pullback into the 4H 50 EMA zone (no chasing extended holes) and sets a tight structural SL behind the 4H swing high/low + 0.25x ATR; "
        "(3) 1-Hour (1H) triggers entry on a confirmed 1H close back across the 1H 50 EMA in trend direction; "
        "(4) Split Trailing Exit banks 50% after 2 consecutive 4H closes across 4H 50 EMA (+ BE lock) and trails the remaining 50% runner until a Daily close across 1D 50 EMA."
    )
    daily_warmup_days = 250
    tp1_name = "50% Scale-Out (2x 4H Close Across 4H 50 EMA -> BE)"
    tp2_name = "50% Runner (1D Close Across 1D 50 EMA)"
    uses_live_price = True
    mtf_split_exit = True

    def compute_levels(self, pair):
        df1d = _closed_tf_candles(pair, "1d", 250)
        df4h = _closed_tf_candles(pair, "4h", 160)
        df1h = _closed_tf_candles(pair, "1h", 260)
        if df1d.empty or len(df1d) < 60 or df4h.empty or len(df4h) < 55 or df1h.empty or len(df1h) < 55:
            return None
        tuning = get_strategy_tuning()
        adx_min = float(tuning.get("mtf_adx_min", 18.0))
        bias_arr, e50_1d, adx_1d, slope_1d = mtf_daily_bias_series(df1d, adx_min=adx_min)
        b_side = int(bias_arr[-1])
        bias_str = "BULLISH" if b_side == 1 else ("BEARISH" if b_side == -1 else "CASH (CHOP)")

        ema50_1d_v = float(e50_1d[-1])
        atr_1d_arr = mtf_calc_atr(df1d, 14)
        atr_1d_v = float(atr_1d_arr[-1]) if len(atr_1d_arr) else 0.0
        ext_1d_atr_v = ((float(df1d["close"].iloc[-1]) - ema50_1d_v) / atr_1d_v) if atr_1d_v > 0 else 0.0
        st4_dir_arr, st4_line_arr = mtf_calc_supertrend(df4h, 10, 3.0)
        st4_dir_v = int(st4_dir_arr[-1]) if len(st4_dir_arr) else 0
        st4_line_v = float(st4_line_arr[-1]) if len(st4_line_arr) else 0.0
        ema200_1d_v = float(df1d["close"].astype(float).ewm(span=200, adjust=False).mean().iloc[-1])
        ema50_4h_v = float(df4h["EMA50"].iloc[-1])
        atr_4h_v = float(df4h["ATR14"].iloc[-1])
        if "EMA200" not in df1h.columns:
            df1h = df1h.copy()
            df1h["EMA200"] = df1h["close"].astype(float).ewm(span=200, adjust=False).mean()
        ema50_1h_v = float(df1h["EMA50"].iloc[-1])
        ema200_1h_v = float(df1h["EMA200"].iloc[-1])
        atr_1h_v = float(df1h["ATR14"].iloc[-1])
        adx_1h_arr = mtf_calc_adx(df1h, 14)
        adx_1h_v = float(adx_1h_arr[-1]) if len(adx_1h_arr) else 0.0
        e50_1h_b5 = float(df1h["EMA50"].iloc[-6]) if len(df1h) >= 6 else ema50_1h_v
        slope5_1h_v = ((ema50_1h_v - e50_1h_b5) / max(e50_1h_b5, 1e-12) * 100.0) if e50_1h_b5 > 0 else 0.0
        b1_adx_min = float(tuning.get("mtf_1h_adx_min", STRATEGY_TUNING_DEFAULTS["mtf_1h_adx_min"]) or 0.0)
        b1_slope_min = float(tuning.get("mtf_1h_e50_slope_pct", STRATEGY_TUNING_DEFAULTS["mtf_1h_e50_slope_pct"]) or 0.0)
        if ema50_1h_v > ema200_1h_v and slope5_1h_v > b1_slope_min and adx_1h_v >= b1_adx_min:
            b1_side = 1
            b1_bias_str = "BULLISH (1H 50>200 Rising)"
        elif ema50_1h_v < ema200_1h_v and slope5_1h_v < -b1_slope_min and adx_1h_v >= b1_adx_min:
            b1_side = -1
            b1_bias_str = "BEARISH (1H 50<200 Falling)"
        else:
            b1_side = 0
            b1_bias_str = "CASH (1H Filter)"
        last_1h_c = float(df1h["close"].iloc[-1])
        sw_4h_hi = float(df4h["high"].iloc[-MTF_SL_SWING_4H:].max())
        sw_4h_lo = float(df4h["low"].iloc[-MTF_SL_SWING_4H:].min())
        above_1d = df1d["close"].to_numpy(float) > e50_1d
        w_slice = above_1d[-(MTF_WHIPSAW_LOOKBACK + 1):]
        whipsaws = int(np.sum(w_slice[1:] != w_slice[:-1]))

        ref = last_1h_c or ema50_1d_v
        pdh_1d_v = float(df1d["high"].iloc[-1])
        pdl_1d_v = float(df1d["low"].iloc[-1])
        return {
            "EMA50_1D": eng.round_asset_price(ema50_1d_v, ref),
            "EMA200_1D": eng.round_asset_price(ema200_1d_v, ref),
            "PDH_1D": eng.round_asset_price(pdh_1d_v, ref),
            "PDL_1D": eng.round_asset_price(pdl_1d_v, ref),
            "ATR14_1D": eng.round_asset_price(atr_1d_v, ref),
            "EXT_1D_ATR": round(ext_1d_atr_v, 2),
            "ST4H_DIR": st4_dir_v,
            "ST4H_LINE": eng.round_asset_price(st4_line_v, ref) if st4_line_v > 0 else 0.0,
            "EMA50_4H": eng.round_asset_price(ema50_4h_v, ref),
            "EMA50_1H": eng.round_asset_price(ema50_1h_v, ref),
            "EMA200_1H": eng.round_asset_price(ema200_1h_v, ref),
            "ATR14_1H": eng.round_asset_price(atr_1h_v, ref),
            "ADX14_1H": round(adx_1h_v, 1),
            "SLOPE5_1H_PCT": round(slope5_1h_v, 3),
            "B1_1H_SIDE": b1_side,
            "B1_1H_BIAS": b1_bias_str,
            "ATR14_4H": eng.round_asset_price(atr_4h_v, ref),
            "ADX14_1D": round(float(adx_1d[-1]), 1),
            "SLOPE_1D_PCT": round(float(slope_1d[-1]), 2),
            "WHIPSAWS_1D": whipsaws,
            "MTF_BIAS_SIDE": b_side,
            "MTF_BIAS": bias_str,
            "SWING_4H_HIGH": eng.round_asset_price(sw_4h_hi, ref),
            "SWING_4H_LOW": eng.round_asset_price(sw_4h_lo, ref),
            "LAST_1H_CLOSE": eng.round_asset_price(last_1h_c, ref),
            # Compatibility keys for generic Chart/Levels UI
            "RH": eng.round_asset_price(sw_4h_hi, ref),
            "RL": eng.round_asset_price(sw_4h_lo, ref),
            "MID": eng.round_asset_price(ema50_4h_v, ref),
            "SH": eng.round_asset_price(sw_4h_hi + MTF_SL_ATR_BUF * atr_4h_v, ref),
            "SL": eng.round_asset_price(max(1e-8, sw_4h_lo - MTF_SL_ATR_BUF * atr_4h_v), ref),
            "EMA50": eng.round_asset_price(ema50_1d_v, ref),
            "EMA200": eng.round_asset_price(ema200_1d_v, ref),
            "daily_close": float(df1d["close"].iloc[-1]),
            "trend_bias": "BULLISH" if b_side == 1 else ("BEARISH" if b_side == -1 else "NEUTRAL"),
            "_df1d": df1d,
            "_df4h": df4h,
            "_df1h": df1h,
        }

    def evaluate_signal(
        self,
        pair,
        levels=None,
        margin_inr=100000,
        leverage=DEFAULT_LEVERAGE,
        usd_inr=85.0,
        allow_box_flip: bool = False,
    ):
        lv = levels if (isinstance(levels, dict) and "_df1h" in levels) else self.compute_levels(pair)
        if not lv:
            return None
        df4h = lv["_df4h"]
        df1h = lv["_df1h"]
        b_side = int(lv["MTF_BIAS_SIDE"])
        bias_str = str(lv["MTF_BIAS"])
        e50_1d = float(lv["EMA50_1D"])
        e50_4h = float(lv["EMA50_4H"])
        atr_4h = float(lv["ATR14_4H"])
        e50_1h = float(lv["EMA50_1H"])
        cur_1h = df1h.iloc[-1]
        prev_1h = df1h.iloc[-2]
        entry_raw = float(cur_1h["close"])
        candle_ts = int(cur_1h["timestamp"])
        candle_time = datetime.fromtimestamp(candle_ts / 1000, tz=IST).strftime("%H:%M IST")
        session = eng.get_current_session_info(datetime.now(IST))

        public_lv = {k: v for k, v in lv.items() if not str(k).startswith("_")}
        out = {
            "timestamp": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            "candle_evaluated": f"1D {bias_str} | 4H EMA50 ${e50_4h:,.2f} | 1H Sniper ({candle_time})",
            "session": session, "session_name": f"{session['emoji']} {session['name']}",
            "is_prime_session": session["is_prime"], "is_us_open_candle": session["session_id"] == "NEW_YORK",
            "pair": pair, "levels": public_lv, "candle_ts": candle_ts,
            "signal": "NEUTRAL", "signal_kind": None, "trigger_zone": None,
            "entry": eng.round_asset_price(entry_raw, entry_raw), "entry2_sweep": 0.0,
            "stop_loss": 0.0, "tp1": 0.0, "tp2": 0.0,
            "daily_trend_summary": f"1D {bias_str} (50 EMA ${e50_1d:,.2f} | Slope {lv['SLOPE_1D_PCT']:+.2f}% | ADX {lv['ADX14_1D']} | Whipsaws {lv['WHIPSAWS_1D']})",
            "mtf_split_exit": True,
        }
        out.update(position_metrics(pair, entry_raw, 0.0, 0.0, 0.0, margin_inr, leverage, usd_inr, entry2_sweep=0.0))

        _mtf_tuning = get_strategy_tuning()
        _entry_eng = str(_mtf_tuning.get("mtf_entry_engine", "b1_1h200_e50slope") or "b1_1h200_e50slope").strip().lower()
        _use_b1_1h200 = (_entry_eng == "b1_1h200_e50slope") and ("EMA200_1H" in lv)
        _ext_cap_1d = float(_mtf_tuning.get("mtf_ext_atr_cap", 2.5) or 0.0)
        _ext_1d_v = float(lv.get("EXT_1D_ATR", 0.0) or 0.0)
        e200_1h = float(lv.get("EMA200_1H") or e50_4h)

        if _use_b1_1h200:
            _b1_adx_min = float(_mtf_tuning.get("mtf_1h_adx_min", STRATEGY_TUNING_DEFAULTS["mtf_1h_adx_min"]) or 0.0)
            _b1_touch_atr = float(_mtf_tuning.get("mtf_1h_e200_touch_atr", STRATEGY_TUNING_DEFAULTS["mtf_1h_e200_touch_atr"]) or 0.50)
            _b1_reclaim_atr = float(_mtf_tuning.get("mtf_1h_e200_reclaim_atr", STRATEGY_TUNING_DEFAULTS["mtf_1h_e200_reclaim_atr"]) or 0.35)
            _b1_max_ext_atr = float(_mtf_tuning.get("mtf_1h_e200_max_ext_atr", STRATEGY_TUNING_DEFAULTS["mtf_1h_e200_max_ext_atr"]) or 2.50)
            e200_series = df1h["EMA200"].to_numpy(float) if "EMA200" in df1h.columns else df1h["close"].astype(float).ewm(span=200, adjust=False).mean().to_numpy(float)
            atr1_series = df1h["ATR14"].to_numpy(float)
            e200_1h = float(e200_series[-1])
            p1_e200 = float(e200_series[-2])
            atr_1h_cur = float(atr1_series[-1])
            s5_1h = float(lv.get("SLOPE5_1H_PCT", 0.0) or 0.0)
            adx_1h = float(lv.get("ADX14_1H", 0.0) or 0.0)
            out["candle_evaluated"] = (
                f"1H {lv.get('B1_1H_BIAS', 'CASH')} | 1H 200 EMA ${e200_1h:,.4f} | 1H 50 EMA ${e50_1h:,.4f} ({s5_1h:+.2f}%) | {candle_time}"
            )
            out["daily_trend_summary"] = (
                f"1H {lv.get('B1_1H_BIAS', 'CASH')} (50 EMA ${e50_1h:,.4f} [{s5_1h:+.2f}%] vs 200 EMA ${e200_1h:,.4f} | "
                f"1H ADX {adx_1h:.1f} | 1D {bias_str})"
            )
            cand_side = int(lv.get("B1_1H_SIDE", 0) or 0)
            if cand_side == 0 or atr_1h_cur <= 0:
                out["setup"] = (
                    f"CASH / 1H TREND FILTER ACTIVE (1H 50 EMA ${e50_1h:,.4f} [{s5_1h:+.2f}%/5b] vs 1H 200 EMA ${e200_1h:,.4f} | "
                    f"1H ADX {adx_1h:.1f} < {_b1_adx_min:g} or stack unaligned)"
                )
                out["trigger_reason"] = out["setup"]
                return self._stamp(out)

            counter_1d = (b_side != cand_side)
            if (not counter_1d) and _ext_cap_1d > 0 and ((cand_side == 1 and _ext_1d_v > _ext_cap_1d) or (cand_side == -1 and _ext_1d_v < -_ext_cap_1d)):
                out["setup"] = (
                    f"SKIP (Rule A Exhaustion Guard): 1D stretched {_ext_1d_v:+.2f}x ATR14 past 1D 50 EMA "
                    f"(cap +/-{_ext_cap_1d:.1f}x ATR14 — do not chase exhausted {'top' if cand_side == 1 else 'bottom'})"
                )
                out["trigger_reason"] = out["setup"]
                return self._stamp(out)

            hi_1_arr = df1h["high"].to_numpy(float)
            lo_1_arr = df1h["low"].to_numpy(float)
            touched_200 = False
            for k in range(max(0, len(df1h) - 3), len(df1h)):
                ek2, ak1 = float(e200_series[k]), float(atr1_series[k])
                if cand_side == 1 and lo_1_arr[k] <= ek2 + _b1_touch_atr * ak1 and hi_1_arr[k] >= ek2 - 1.50 * ak1:
                    touched_200 = True
                    break
                if cand_side == -1 and hi_1_arr[k] >= ek2 - _b1_touch_atr * ak1 and lo_1_arr[k] <= ek2 + 1.50 * ak1:
                    touched_200 = True
                    break
            ext_200 = cand_side * (entry_raw - e200_1h) / atr_1h_cur
            c1_o, c1_h, c1_l, c1_c = float(cur_1h["open"]), float(cur_1h["high"]), float(cur_1h["low"]), entry_raw
            p1_c = float(prev_1h["close"])
            if cand_side == 1:
                ok_200 = touched_200 and (0.0 <= ext_200 <= _b1_max_ext_atr) and (p1_c <= p1_e200 + _b1_reclaim_atr * atr_1h_cur or c1_l <= e200_1h + _b1_reclaim_atr * atr_1h_cur) and (c1_c > e200_1h) and (c1_c > c1_o)
            else:
                ok_200 = touched_200 and (0.0 <= ext_200 <= _b1_max_ext_atr) and (p1_c >= p1_e200 - _b1_reclaim_atr * atr_1h_cur or c1_h >= e200_1h - _b1_reclaim_atr * atr_1h_cur) and (c1_c < e200_1h) and (c1_c < c1_o)

            if not ok_200:
                out["setup"] = (
                    f"WAITING 1H 200 EMA BOUNCE ({'LONG' if cand_side == 1 else 'SHORT'}: Price ${entry_raw:,.4f} vs 1H 200 EMA ${e200_1h:,.4f}, "
                    f"ext {ext_200:+.2f}x 1H ATR | 1H 50 EMA ${e50_1h:,.4f} [{s5_1h:+.2f}%])"
                )
                out["trigger_reason"] = out["setup"]
                return self._stamp(out)
            b_side = cand_side
            bias_str = str(lv.get("B1_1H_BIAS") or ("BULLISH" if b_side == 1 else "BEARISH"))
        else:
            # Classic v49 Engine: Step 1 Daily Permission & Chop Filter -> Step 2 4H 50 EMA Zone -> Step 3 1H 50 EMA Sniper
            if b_side == 0:
                out["setup"] = f"CASH / CHOP FILTER ACTIVE (1D 50 EMA ${e50_1d:,.2f} | ADX {lv['ADX14_1D']} | Slope {lv['SLOPE_1D_PCT']:+.2f}% | Whipsaws {lv['WHIPSAWS_1D']})"
                out["trigger_reason"] = out["setup"]
                return self._stamp(out)

            if _ext_cap_1d > 0 and ((b_side == 1 and _ext_1d_v > _ext_cap_1d) or (b_side == -1 and _ext_1d_v < -_ext_cap_1d)):
                out["setup"] = (
                    f"SKIP (Rule A Exhaustion Guard): 1D stretched {_ext_1d_v:+.2f}x ATR14 past 1D 50 EMA "
                    f"(cap +/-{_ext_cap_1d:.1f}x ATR14 — do not chase exhausted {'top' if b_side == 1 else 'bottom'})"
                )
                out["trigger_reason"] = out["setup"]
                return self._stamp(out)

            hi_4 = df4h["high"].to_numpy(float)
            lo_4 = df4h["low"].to_numpy(float)
            e_4 = df4h["EMA50"].to_numpy(float)
            a_4 = df4h["ATR14"].to_numpy(float)
            touched_4h = False
            for k in range(max(0, len(df4h) - MTF_ZONE_LOOKBACK_4H), len(df4h)):
                if b_side == 1 and lo_4[k] <= e_4[k] + MTF_ZONE_ATR_MULT * a_4[k] and hi_4[k] >= e_4[k] - 1.5 * a_4[k]:
                    touched_4h = True
                    break
                if b_side == -1 and hi_4[k] >= e_4[k] - MTF_ZONE_ATR_MULT * a_4[k] and lo_4[k] <= e_4[k] + 1.5 * a_4[k]:
                    touched_4h = True
                    break

            ext_atr = (b_side * (entry_raw - e50_4h) / atr_4h) if atr_4h > 0 else 99.0
            if (not touched_4h) or ext_atr > MTF_MAX_EXT_ATR_4H or ext_atr < -1.5:
                out["setup"] = (
                    f"WAIT FOR 4H PULLBACK ({bias_str}: Price ${entry_raw:,.2f} vs 4H 50 EMA ${e50_4h:,.2f}, "
                    f"ext {ext_atr:+.2f}x ATR — do not chase)"
                )
                out["trigger_reason"] = out["setup"]
                return self._stamp(out)

            c1_o, c1_h, c1_l, c1_c = float(cur_1h["open"]), float(cur_1h["high"]), float(cur_1h["low"]), entry_raw
            p1_c, p1_e = float(prev_1h["close"]), float(prev_1h["EMA50"])
            if b_side == 1:
                ok_1h = (p1_c <= p1_e or c1_l <= e50_1h) and (c1_c > e50_1h) and (c1_c > c1_o)
            else:
                ok_1h = (p1_c >= p1_e or c1_h >= e50_1h) and (c1_c < e50_1h) and (c1_c < c1_o)

            if not ok_1h:
                out["setup"] = (
                    f"4H ZONE ARMED — WAITING 1H SNIPER ({bias_str}: Price ${entry_raw:,.2f} near 4H 50 EMA ${e50_4h:,.2f}; "
                    f"wait for 1H close {'above' if b_side == 1 else 'below'} 1H 50 EMA ${e50_1h:,.2f})"
                )
                out["trigger_reason"] = out["setup"]
                return self._stamp(out)

        # Step 2B: Tight Structural SL behind nearest 4H/1H swing high/low + configurable 4H ATR14 buffer
        #          with v49 Far-SL Tightener (`mtf_max_sl_cap_pct`, default 4.5%)
        _tun_now = get_strategy_tuning()
        sl_atr_buf = float(_tun_now.get("mtf_sl_atr_buf", MTF_SL_ATR_BUF))
        max_sl_cap_pct = float(_tun_now.get("mtf_max_sl_cap_pct", 4.5) if _tun_now.get("mtf_max_sl_cap_pct") is not None else 4.5)
        max_lev_cfg = int(round(float(_tun_now.get("mtf_max_leverage", 7.0) or 7.0))) if _use_b1_1h200 else min(5, int(leverage or 5))
        if b_side == 1:
            raw_sl = min(float(lv["SWING_4H_LOW"]), float(df1h["low"].iloc[-4:].min())) - sl_atr_buf * atr_4h
            sl_dist_pct = (entry_raw - raw_sl) / entry_raw * 100.0
            if max_sl_cap_pct > 0 and sl_dist_pct > max_sl_cap_pct:
                sl_dist_pct = max_sl_cap_pct
                raw_sl = entry_raw * (1.0 - max_sl_cap_pct / 100.0)
        else:
            raw_sl = max(float(lv["SWING_4H_HIGH"]), float(df1h["high"].iloc[-4:].max())) + sl_atr_buf * atr_4h
            sl_dist_pct = (raw_sl - entry_raw) / entry_raw * 100.0
            if max_sl_cap_pct > 0 and sl_dist_pct > max_sl_cap_pct:
                sl_dist_pct = max_sl_cap_pct
                raw_sl = entry_raw * (1.0 + max_sl_cap_pct / 100.0)

        dyn_lev, est_liq_dist_pct = mtf_dynamic_leverage(sl_dist_pct, max_leverage=max_lev_cfg)
        if raw_sl <= 0 or dyn_lev <= 0:
            out["setup"] = (
                f"SKIP: 4H Swing SL {sl_dist_pct:.2f}% rejected by Dynamic Leverage / Liquidation Guard "
                f"(allowed [{MTF_MIN_SL_PCT:.1f}%, {MTF_MAX_SL_PCT:.1f}%], <= 50% est. liq dist)"
            )
            out["trigger_reason"] = out["setup"]
            return self._stamp(out)

        entry = eng.round_asset_price(entry_raw, entry_raw)
        stop = eng.round_asset_price(raw_sl, entry)
        _pdh_1d = float(lv.get("PDH_1D", 0.0) or 0.0)
        _pdl_1d = float(lv.get("PDL_1D", 0.0) or 0.0)
        _near_sr = 0.0
        if b_side == -1 and _pdl_1d > 0 and -0.002 <= ((entry - _pdl_1d) / entry) <= 0.008:
            _near_sr = _pdl_1d
        elif b_side == 1 and _pdh_1d > 0 and -0.002 <= ((_pdh_1d - entry) / entry) <= 0.008:
            _near_sr = _pdh_1d
        # Reference visual targets: TP1 @ 2R (indicative scale-out ref), TP2 @ far 35% placeholder (trailed by 1D 50 EMA)
        tp1_ref = eng.round_asset_price(entry + b_side * 2.0 * abs(entry - stop), entry)
        tp2_far = eng.round_asset_price(max(1e-8, entry * (1.0 + b_side * MTF_FAR_TP_PCT / 100.0)), entry)
        d = "LONG" if b_side == 1 else "SHORT"
        _sc_mode_lbl = (
            "4H ST(10,3) Flip"
            if str(_mtf_tuning.get("mtf_scale_out_mode", "supertrend_4h")).strip().lower() == "supertrend_4h"
            else "2x4H Cross"
        )
        _ex_mode_now = str(_mtf_tuning.get("mtf_exit_mode", "split_4h_1d_be")).strip().lower()
        if _ex_mode_now == "pure_1d":
            _split_desc = "Exit: 100% Runner on 1D 50 EMA"
        elif _ex_mode_now == "pure_4h":
            _split_desc = f"Exit: 100% on {_sc_mode_lbl}"
        elif _ex_mode_now == "split_4h_1d":
            _split_desc = f"Split Exit: 50% on {_sc_mode_lbl} -> 50% on 1D 50 EMA"
        else:
            _split_desc = f"Split Exit: 50% on {_sc_mode_lbl} + BE -> 50% on 1D 50 EMA"
        if _use_b1_1h200:
            reason = (
                f"1H {bias_str} (50 EMA ${e50_1h:,.4f} [{float(lv.get('SLOPE5_1H_PCT', 0.0)):+.2f}%], ADX {lv.get('ADX14_1H', 0.0)}) | "
                f"1H 200 EMA Bounce (${e200_1h:,.4f}) | "
                f"4H/1H Swing SL ${stop:,.4f} ({sl_dist_pct:.2f}% @ ≤{dyn_lev}x dyn lev, est liq {est_liq_dist_pct:.1f}%) | "
                f"{_split_desc}"
            )
            _trig_z = f"1H 200 EMA Bounce (${e200_1h:,.4f}) + 1H 50 Slope (${e50_1h:,.4f})"
            _setup_s = f"{'BUY (Long)' if d == 'LONG' else 'SELL (Short)'}: v50 B1 1H 200 EMA Bounce ({session['name']})"
        else:
            reason = (
                f"1D {bias_str} (50 EMA ${e50_1d:,.2f}, ADX {lv['ADX14_1D']}) | "
                f"4H Pullback @ 4H 50 EMA (${e50_4h:,.2f}) | 1H Sniper Close {'above' if b_side == 1 else 'below'} 1H 50 EMA (${e50_1h:,.2f}) | "
                f"4H Swing SL ${stop:,.4f} ({sl_dist_pct:.2f}% @ {dyn_lev}x dyn lev, est liq {est_liq_dist_pct:.1f}%) | "
                f"{_split_desc}"
            )
            _trig_z = f"4H 50 EMA (${e50_4h:,.2f}) + 1H Sniper (${e50_1h:,.2f})"
            _setup_s = f"{'BUY (Long)' if d == 'LONG' else 'SELL (Short)'}: MTF 1D/4H/1H 50 EMA Sniper ({session['name']})"
        out.update({
            "signal": d, "signal_kind": "MTF_EMA50_SNIPER",
            "trigger_zone": _trig_z,
            "trigger_reason": reason,
            "setup": _setup_s,
            "entry": entry, "entry2_sweep": 0.0, "stop_loss": stop, "tp1": tp1_ref, "tp2": tp2_far,
            "mtf_split_exit": True,
            "near_sr_level": _near_sr,
            "leverage_used": dyn_lev,
            "est_liq_dist_pct": est_liq_dist_pct,
        })
        out.update(position_metrics(pair, entry, stop, tp1_ref, tp2_far, margin_inr, dyn_lev, usd_inr, entry2_sweep=0.0))
        return self._stamp(out)

    def plan_setups(self, pair, levels, live_price, margin_inr, leverage, usd_inr):
        lv = levels if (isinstance(levels, dict) and "EMA50_4H" in levels) else self.compute_levels(pair)
        if not lv:
            return {"BUY": None, "SELL": None, "note": "MTF 1D/4H/1H levels unavailable."}
        sig = self.evaluate_signal(pair, lv, margin_inr, leverage, usd_inr)
        e50_4h = float(lv["EMA50_4H"])
        atr_4h = float(lv["ATR14_4H"])
        sw_hi = float(lv["SWING_4H_HIGH"])
        sw_lo = float(lv["SWING_4H_LOW"])

        def _mk(direction: str):
            side = 1 if direction == "BUY" else -1
            entry = eng.round_asset_price(e50_4h, e50_4h)
            stop = eng.round_asset_price(
                (min(sw_lo, entry * 0.985) - MTF_SL_ATR_BUF * atr_4h) if side == 1
                else (max(sw_hi, entry * 1.015) + MTF_SL_ATR_BUF * atr_4h),
                entry,
            )
            if stop <= 0:
                return None
            tp1_ref = eng.round_asset_price(entry + side * 2.0 * abs(entry - stop), entry)
            tp2_far = eng.round_asset_price(max(1e-8, entry * (1.0 + side * MTF_FAR_TP_PCT / 100.0)), entry)
            d = {
                "direction": direction, "entry": entry, "entry2_sweep": 0.0,
                "stop_loss": stop, "tp1": tp1_ref, "tp2": tp2_far, "mtf_split_exit": True,
                "setup": f"Planned MTF 1D/4H/1H {'BUY' if side == 1 else 'SELL'} @ 4H 50 EMA Zone",
                "trigger_reason": (
                    f"1D Bias: {lv['MTF_BIAS']} | Wait 4H 50 EMA (${e50_4h:,.2f}) + 1H 50 EMA Sniper | "
                    f"4H Swing SL ${stop:,.4f} | Split 4H (50% + BE) + 1D Runner Exit"
                ),
            }
            d.update(position_metrics(pair, entry, stop, tp1_ref, tp2_far, margin_inr, leverage, usd_inr, entry2_sweep=0.0))
            return self._stamp(d)

        b, s = _mk("BUY"), _mk("SELL")
        if sig and sig.get("signal") == "LONG":
            return {"BUY": self._stamp({**sig, "direction": "BUY"}), "SELL": s, "note": f"⚡ Live 1H Sniper LONG: {sig.get('trigger_reason')}"}
        if sig and sig.get("signal") == "SHORT":
            return {"BUY": b, "SELL": self._stamp({**sig, "direction": "SELL"}), "note": f"⚡ Live 1H Sniper SHORT: {sig.get('trigger_reason')}"}
        return {"BUY": b, "SELL": s, "note": str((sig or {}).get("setup") or f"1D Bias: {lv['MTF_BIAS']} | 4H 50 EMA ${e50_4h:,.2f}")}

    def chart_lines(self, levels, plan=None):
        if not levels:
            return []
        lines = []
        if levels.get("EMA50_1D"):
            lines.append({"label": "1D 50 EMA (Macro Bias / Runner)", "price": levels["EMA50_1D"], "color": "#8b5cf6", "dash": "solid"})
        if levels.get("EMA50_4H"):
            lines.append({"label": "4H 50 EMA (Pullback Zone / 50% Exit)", "price": levels["EMA50_4H"], "color": "#f59e0b", "dash": "solid"})
        if levels.get("EMA200_1H"):
            lines.append({"label": "1H 200 EMA (B1 Bounce Zone)", "price": levels["EMA200_1H"], "color": "#eab308", "dash": "solid"})
        if levels.get("EMA50_1H"):
            lines.append({"label": "1H 50 EMA (Slope / Sniper)", "price": levels["EMA50_1H"], "color": "#06b6d4", "dash": "dot"})
        if levels.get("SWING_4H_HIGH"):
            lines.append({"label": "4H Swing High (Short SL Ref)", "price": levels["SWING_4H_HIGH"], "color": "#dc2626", "dash": "dash"})
        if levels.get("SWING_4H_LOW"):
            lines.append({"label": "4H Swing Low (Long SL Ref)", "price": levels["SWING_4H_LOW"], "color": "#10b981", "dash": "dash"})
        return lines

    def metric_badges(self, levels):
        if not levels:
            return []
        return [
            ("1D Bias", str(levels.get("MTF_BIAS", "CASH"))),
            ("1D 50 EMA", f"${float(levels.get('EMA50_1D', 0.0)):,.2f}"),
            ("4H 50 EMA", f"${float(levels.get('EMA50_4H', 0.0)):,.2f}"),
            ("1H 50 EMA", f"${float(levels.get('EMA50_1H', 0.0)):,.2f}"),
            ("1D ADX", f"{float(levels.get('ADX14_1D', 0.0)):.1f}"),
        ]

    def level_rows(self, levels, live_price):
        if not levels:
            return []
        rows = []
        for lbl, key in (
            ("1D 50 EMA (Macro Bias & Runner)", "EMA50_1D"),
            ("4H 50 EMA (Pullback Zone & 50% Exit)", "EMA50_4H"),
            ("1H 50 EMA (Sniper Entry Trigger)", "EMA50_1H"),
            ("4H Swing High (Short SL Anchor)", "SWING_4H_HIGH"),
            ("4H Swing Low (Long SL Anchor)", "SWING_4H_LOW"),
        ):
            val = float(levels.get(key, 0.0) or 0.0)
            if val > 0:
                dist = ((live_price - val) / val * 100.0) if live_price else 0.0
                rows.append({"Level": lbl, "Price": f"${val:,.4f}", "Dist vs Live": f"{dist:+.2f}%"})
        return rows


AUTOTRADE_MODE_CHOICES: list[tuple[str, str]] = [
    ("mtf_ema50_1d_4h_1h", "MTF 50 EMA Trend (1D Bias + Chop • 4H Pullback & 50% Exit • 1H Sniper • ETH Solo 2%) (Recommended)"),
    (ROUTER_MODE_ID, "Weekly Auto Router: Trend -> EMA Cross Trend | Range -> Box Fixed 1:3 (1 trade/day)"),
    ("box_fixed_rr", "Box Fixed 1:3 R:R (Daily 50/200 • Fixed SH/SL • No BE Trail • Daily TP/SL Lock)"),
    ("box_plus_ema50_200_regime", "Combo: Regime-Adaptive [Box All Regimes + Auto Trend EMA]"),
    ("box_plus_ema50_200_bear", "Combo: Box (L+S) + Bear 15m 50/200 EMA"),
    ("box_plus_ema50_200_both", "Combo: Box + Bull & Bear 15m 50/200 EMA"),
    ("box_theory", f"{active_manual_label()} Only"),
    ("ema50_200", "15m 50/200 EMA Pullback Only"),
    ("ema_cross_trend", "EMA Cross Trend: 7d Trend -> 50/200 Cross -> 50 EMA Bounce, 200 EMA Trailing SL (Best on both years)"),
    ("weekly_trend_ema", "Weekly Trend: 15m 50/200 EMA with 7d Trend Only"),
    ("weekly_trend_router", "Weekly Trend Router: 7d Trend -> EMA 50/200 | Range -> Box Sweep + RSI"),
]
DEFAULT_AUTOTRADE_MODE = "box_plus_ema50_200_regime"


def resolve_autotrade_mode(mode: str | None) -> str:
    valid = {k for k, _ in AUTOTRADE_MODE_CHOICES}
    m = str(mode or "").strip()
    return m if m in valid else DEFAULT_AUTOTRADE_MODE


def autotrade_mode_label(mode: str | None) -> str:
    m = resolve_autotrade_mode(mode)
    return dict(AUTOTRADE_MODE_CHOICES).get(m, m)


def autotrade_mode_strategy_ids(mode: str | None) -> list[str]:
    """Ordered component strategies for live scanning under a given AutoTrade/Backtest mode."""
    m = resolve_autotrade_mode(mode)
    if m == "mtf_ema50_1d_4h_1h":
        return ["mtf_ema50_1d_4h_1h"]
    if m == "box_fixed_rr":
        return ["box_fixed_rr"]
    if m == "box_theory":
        return ["box_theory"]
    if m == "ema50_200":
        return ["ema50_200"]
    if m == "weekly_trend_ema":
        return ["ema50_200"]
    if m == "ema_cross_trend":
        return ["ema_cross_trend"]
    if m == ROUTER_MODE_ID:
        return ["ema_cross_trend", "box_fixed_rr"]
    if m == "weekly_trend_router":
        return ["box_theory", "ema50_200"]
    if m == "box_plus_ema50_200_regime":
        try:
            reg = str(eng.compute_market_regime().get("regime", "RANGING_CHOP"))
            if reg == "RANGING_CHOP":
                return ["box_theory"]
        except Exception:
            pass
    return ["box_theory", "ema50_200"]


# ----------------------------------------------------------------------------------------------
# Registry
# ----------------------------------------------------------------------------------------------
STRATEGY_REGISTRY: dict[str, Strategy] = {
    BoxTheorySweep.id: BoxTheorySweep(),
    BoxFixedRRStrategy.id: BoxFixedRRStrategy(),
    AtrReversal.id: AtrReversal(),
    Ema9RetestStrategy.id: Ema9RetestStrategy(),
    Ema50200PullbackStrategy.id: Ema50200PullbackStrategy(allow_bear=True, allow_bull=True),
    Ema9Vwap15mStrategy.id: Ema9Vwap15mStrategy(),
    "box_plus_ema50_200_regime": BoxPlusEma50200Strategy(
        sid="box_plus_ema50_200_regime",
        name="Combo: Regime-Adaptive [Box + Auto Trend EMA]",
        short_lbl="Combo (Regime-Adaptive)",
        allow_bull_ema=True,
        regime_adaptive=True,
    ),
    "box_plus_ema50_200_bear": BoxPlusEma50200Strategy(
        sid="box_plus_ema50_200_bear",
        name="Combo: Box (L+S) + Bear 15m 50/200 EMA",
        short_lbl="Combo (Box + Bear EMA)",
        allow_bull_ema=False,
    ),
    "box_plus_ema50_200_both": BoxPlusEma50200Strategy(
        sid="box_plus_ema50_200_both",
        name="Combo: Box + Bull & Bear 15m 50/200 EMA",
        short_lbl="Combo (Box + Bull&Bear EMA)",
        allow_bull_ema=True,
    ),
    CombinedPriorityStrategy.id: CombinedPriorityStrategy(include_strategy3_entry=True),
    "weekly_trend_ema": WeeklyTrendStrategy(
        sid="weekly_trend_ema", name="Weekly Trend: 15m 50/200 EMA with 7d Trend", short_lbl="Weekly Trend EMA", include_box=False,
    ),
    EmaCrossTrendStrategy.id: EmaCrossTrendStrategy(),
    MtfEma50TrendStrategy.id: MtfEma50TrendStrategy(),
    "box_flip": BoxFlipContinuationStrategy(sid="box_flip", name="Box Flip Continuation (Manual)"),
    "box_flip_weekly": BoxFlipContinuationStrategy(sid="box_flip_weekly", name="Box Flip Continuation + 7d Trend (Manual)", weekly_aligned=True),
    "weekly_trend_router": WeeklyTrendStrategy(
        sid="weekly_trend_router", name="Weekly Trend Router: EMA (Trend) + Box+RSI (Range)", short_lbl="Weekly Router", include_box=True,
    ),
}
DEFAULT_STRATEGY_ID = BoxTheorySweep.id


STRATEGY_REGISTRY[ROUTER_MODE_ID] = WeeklyAutoRouterStrategy()

def get_strategy(strategy_id: str | None) -> Strategy:
    return STRATEGY_REGISTRY.get(strategy_id or DEFAULT_STRATEGY_ID, STRATEGY_REGISTRY[DEFAULT_STRATEGY_ID])


def list_strategies() -> list[Strategy]:
    return [
        STRATEGY_REGISTRY[MtfEma50TrendStrategy.id],
        STRATEGY_REGISTRY[BoxFixedRRStrategy.id],
        STRATEGY_REGISTRY[BoxTheorySweep.id],
        STRATEGY_REGISTRY[Ema50200PullbackStrategy.id],
        STRATEGY_REGISTRY[EmaCrossTrendStrategy.id],
        STRATEGY_REGISTRY[Ema9Vwap15mStrategy.id],
        STRATEGY_REGISTRY[AtrReversal.id],
        STRATEGY_REGISTRY[Ema9RetestStrategy.id],
    ]


def strategy_by_name(name: str) -> Strategy | None:
    return next((s for s in STRATEGY_REGISTRY.values() if s.name == name), None)


def setup_tag(strategy_id: str, kind: str) -> str:
    """Session-state tag for execution inputs; Box Theory keeps the legacy BUY / SELL / SIGNAL tags."""
    return kind if strategy_id == DEFAULT_STRATEGY_ID else f"{strategy_id}_{kind}"
