#!/usr/bin/env python3
"""
Side-by-Side Realism A/B Benchmark:
  Control Benchmark : Proven `mtf_ema50_1d_4h_1h` (1D/4H/1H, 0.50x 4H ATR)
  Option A1         : `mtf_ema50_4h_1h_15m` Short-Swing (Pure 4H EMA Runner)
  Option A2         : `mtf_ema50_4h_1h_15m` Short-Swing (+4.0R Windfall Cap)
  Option B1         : `mtf_ema50_1h_15m_5m_intraday` (Market Sniper, Session ON, 1.5R/3.0R + EOD Stop)
  Option B2         : `mtf_ema50_1h_15m_5m_intraday` (Post-Only Maker Limit, Session ON, 1.5R/3.0R + EOD Stop)

Uses exact overlapping 24-month zero-gap offline OHLCV cache (`2024-12-02 -> 2026-12-02`, Start ₹30,000,
Dynamic Leverage, Realism execution costs + slippage + 8h funding, zero-lookahead causality audit).
"""
import os
import sys
import time
from datetime import datetime, timezone
from unittest.mock import patch
import numpy as np
import pandas as pd

REPO_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(REPO_DIR, ".cache", "historical_candles_3yr")
if REPO_DIR not in sys.path:
    sys.path.insert(0, REPO_DIR)

import coindcx_engine as eng
import strategies as st_mod

TOP4 = list(eng.MTF_TOP4_HIGHBETA)  # ["B-ETH_USDT", "B-SOL_USDT", "B-DOGE_USDT", "B-XRP_USDT"]


def load_parquet_cache() -> dict[tuple[str, str], pd.DataFrame]:
    cache = {}
    for p in TOP4:
        sym = p.replace("B-", "").replace("_", "")
        for iv in ("1d", "15m", "5m"):
            fp = os.path.join(CACHE_DIR, f"{sym}_{iv}.parquet")
            if not os.path.exists(fp):
                raise FileNotFoundError(f"Missing cached parquet file: {fp}")
            cache[(p, iv)] = pd.read_parquet(fp).sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
    return cache


def verify_zero_lookahead(frames_1d: dict, frames_a: dict, frames_b: dict) -> dict:
    """Programmatic causal audit over EVERY bar of all 4 coins across Control, Option A, and Option B."""
    violations = {"control_1d_4h_1h": 0, "opt_a_4h_1h_15m": 0, "opt_b_1h_15m_5m": 0}
    for p in TOP4:
        f0 = frames_1d[p]
        for i in range(60, len(f0["ts_1h"])):
            ct = int(f0["close_ts_1h"][i])
            if int(f0["ts_1d"][int(f0["d_ptr"][i])]) + 86400_000 > ct:
                violations["control_1d_4h_1h"] += 1
            if int(f0["ts_4h"][int(f0["f_ptr"][i])]) + 14400_000 > ct:
                violations["control_1d_4h_1h"] += 1

        fa = frames_a[p]
        c15 = fa["close_ts_15m"]
        valid_a = (fa["h4_ptr"] >= 0) & (fa["h1_ptr"] >= 0)
        if np.any(fa["close_ts_4h"][fa["h4_ptr"][valid_a]] > c15[valid_a]):
            violations["opt_a_4h_1h_15m"] += 1
        if np.any(fa["close_ts_1h"][fa["h1_ptr"][valid_a]] > c15[valid_a]):
            violations["opt_a_4h_1h_15m"] += 1

        fb = frames_b[p]
        c5 = fb["close_ts_5m"]
        valid_b = (fb["h1_ptr"] >= 0) & (fb["m15_ptr"] >= 0)
        if np.any(fb["close_ts_1h"][fb["h1_ptr"][valid_b]] > c5[valid_b]):
            violations["opt_b_1h_15m_5m"] += 1
        if np.any(fb["close_ts_15m"][fb["m15_ptr"][valid_b]] > c5[valid_b]):
            violations["opt_b_1h_15m_5m"] += 1
    return violations


def compute_control_unified(
    frames_1d: dict,
    pairs: list[str],
    max_slots: int,
    risk_pct: float,
    cost_mode: str = "realism",
    sl_atr_buf: float = 0.50,
    duration_days: int = 730,
) -> dict:
    """Runs exact proven `mtf_ema50_1d_4h_1h` engine and formats unified telemetry."""
    sim = eng._simulate_mtf_sync_portfolio(
        loaded_frames=frames_1d,
        universe=pairs,
        duration_days=duration_days,
        wallet_start=30000.0,
        leverage=5,
        usd_inr=85.0,
        max_slots=max_slots,
        adx_min=18.0,
        exit_mode="split_4h_1d_be",
        scale_out_profit_only=False,
        risk_pct=risk_pct,
        cost_mode=cost_mode,
        sl_atr_buf=sl_atr_buf,
        use_dynamic_leverage=True,
    )
    trades = sim["trades"]
    for t in trades:
        t["hold_hours"] = round(float(t.get("hold_days", 0.0)) * 24.0, 2)
    summary = eng._mtf_daytrade_summary_metrics(
        trades=trades, wallet_start=30000.0, ending_wallet=sim["ending_wallet_inr"],
        max_dd_pct=sim["max_drawdown_pct"], window_days=float(duration_days),
    )
    return {
        **summary,
        "trades": trades,
        "trades_df": pd.DataFrame(trades) if trades else pd.DataFrame(),
        "liquidations": int(sim["liquidations"]),
        "fill_rate_pct": None,
    }


def half_year_breakdown(res: dict, start_wallet: float = 30000.0) -> tuple[list[dict], int]:
    tdf = res.get("trades_df")
    if tdf is None or tdf.empty:
        return [], 0
    df = tdf.sort_values("exit_ts").reset_index(drop=True)
    df["entry_dt_utc"] = pd.to_datetime(df["entry_ts"], unit="ms", utc=True)
    windows = [
        ("H1 (2024-12 -> 2025-05)", "2024-12-01", "2025-06-01"),
        ("H2 (2025-06 -> 2025-11)", "2025-06-01", "2025-12-01"),
        ("H3 (2025-12 -> 2026-05)", "2025-12-01", "2026-06-01"),
        ("H4 (2026-06 -> 2026-11)", "2026-06-01", "2027-01-01"),
    ]
    rows = []
    running_start = float(start_wallet)
    for lbl, s_dt, e_dt in windows:
        ts_s = pd.Timestamp(s_dt, tz="UTC")
        ts_e = pd.Timestamp(e_dt, tz="UTC")
        sub = df[(df["entry_dt_utc"] >= ts_s) & (df["entry_dt_utc"] < ts_e)].copy()
        n = len(sub)
        wins = sub[sub["is_win"] == True]
        losses = sub[sub["is_win"] == False]
        wr = round(len(wins) / n * 100.0, 1) if n else 0.0
        gp = float(wins["net_pnl_inr"].sum()) if not wins.empty else 0.0
        gl = abs(float(losses["net_pnl_inr"].sum())) if not losses.empty else 0.0
        pf = round(gp / gl, 2) if gl > 0 else (99.0 if gp > 0 else 0.0)
        pnl = round(float(sub["net_pnl_inr"].sum()), 2) if n else 0.0
        pct = round((pnl / running_start) * 100.0, 1) if running_start > 0 else 0.0
        p_eq = running_start
        p_peak = running_start
        p_dd = 0.0
        for _, tr in sub.sort_values("exit_ts").iterrows():
            p_eq = max(0.0, p_eq + float(tr["net_pnl_inr"]))
            if p_eq > p_peak:
                p_peak = p_eq
            if p_peak > 0:
                p_dd = max(p_dd, (p_peak - p_eq) / p_peak * 100.0)
        rows.append({
            "period": lbl, "trades": n, "wr": wr, "pf": pf,
            "pnl_inr": pnl, "pnl_pct": pct, "period_dd": round(p_dd, 1),
        })
        running_start = max(0.0, running_start + pnl)
    green = sum(1 for r in rows if r["pnl_inr"] > 0)
    return rows, green


def exit_mix_pcts(res: dict) -> dict:
    tot = max(1, int(res["total_trades"]))
    c = res.get("exit_reason_counts", {})
    init_sl = c.get("Initial 15m Swing SL", 0)
    be_sl = c.get("TP1 + BE SL Hit", 0) + c.get("TP1 + 15m Trail SL", 0)
    tp1_tp2 = c.get("TP1 (+1.5R) + TP2 (+3.0R)", 0)
    eod_pure = c.get("EOD Time Stop", 0)
    eod_tp1 = c.get("TP1 + EOD Time Stop", 0)
    eod_all = eod_pure + eod_tp1
    return {
        "init_sl_pct": round(init_sl / tot * 100.0, 1),
        "be_sl_pct": round(be_sl / tot * 100.0, 1),
        "tp1_tp2_pct": round(tp1_tp2 / tot * 100.0, 1),
        "eod_all_pct": round(eod_all / tot * 100.0, 1),
        "eod_pure_pct": round(eod_pure / tot * 100.0, 1),
        "eod_tp1_pct": round(eod_tp1 / tot * 100.0, 1),
    }


def fmt_fric_pct(val) -> str:
    if val is None:
        return "Neg Gross"
    return f"{val:.1f}%"


def fmt_fill(val) -> str:
    if val is None:
        return "—"
    return f"{val:.1f}%"


def main():
    t0 = time.time()
    cache = load_parquet_cache()

    print("=== OVERLAPPING DATE WINDOW & DATA INTEGRITY AUDIT ===")
    for p in TOP4:
        d1, d15, d5 = cache[(p, "1d")], cache[(p, "15m")], cache[(p, "5m")]
        print(
            f"  {p:12s} | 1d: {len(d1):4d} ({pd.to_datetime(int(d1['timestamp'].iloc[0]), unit='ms', utc=True).strftime('%Y-%m-%d')} -> {pd.to_datetime(int(d1['timestamp'].iloc[-1]), unit='ms', utc=True).strftime('%Y-%m-%d')}) | "
            f"15m: {len(d15):6d} ({pd.to_datetime(int(d15['timestamp'].iloc[0]), unit='ms', utc=True).strftime('%Y-%m-%d')} -> {pd.to_datetime(int(d15['timestamp'].iloc[-1]), unit='ms', utc=True).strftime('%Y-%m-%d %H:%M')}) | "
            f"5m: {len(d5):6d} ({pd.to_datetime(int(d5['timestamp'].iloc[0]), unit='ms', utc=True).strftime('%Y-%m-%d')} -> {pd.to_datetime(int(d5['timestamp'].iloc[-1]), unit='ms', utc=True).strftime('%Y-%m-%d %H:%M')})"
        )

    # Pin exact 730-day overlapping window across ALL 3 engines (2024-12-02 09:00 UTC -> 2026-12-02 09:00 UTC)
    eth_15_end = int(cache[("B-ETH_USDT", "15m")]["timestamp"].iloc[-1])  # 2026-12-02 09:00 UTC
    # Control 1D/4H/1H ends at last 1H close_ts = 2026-12-02 09:00 UTC (open 08:00 UTC + 1h)
    # Match Option A & Option B exact window: [eth_15_end - 730d, eth_15_end]
    WIN_END_TS = eth_15_end
    WIN_START_TS = eth_15_end - 730 * 86400_000
    print(
        f"\nExact Overlapping Evaluation Window (730d / 24m): "
        f"{datetime.fromtimestamp(WIN_START_TS/1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} -> "
        f"{datetime.fromtimestamp(WIN_END_TS/1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n"
    )

    def mock_hist(pair, interval="15m", duration_days=730, progress_callback=None):
        return cache.get((pair, interval), pd.DataFrame()).copy()

    with patch.object(eng, "fetch_historical_candles_paginated", side_effect=mock_hist):
        frames_1d = {p: eng._load_mtf_coin_frames(p, duration_days=730, adx_min=18.0) for p in TOP4}
        frames_a = {p: eng._load_mtf_opt_a_coin_frames(p, duration_days=730, df15m_override=cache[(p, "15m")]) for p in TOP4}
        frames_b = {p: eng._load_mtf_opt_b_coin_frames(p, duration_days=730, df5m_override=cache[(p, "5m")]) for p in TOP4}

    viol = verify_zero_lookahead(frames_1d, frames_a, frames_b)
    print(f"[CAUSAL ZERO-LOOKAHEAD AUDIT] Violations: {viol} (Total={sum(viol.values())})\n")
    assert sum(viol.values()) == 0, f"Lookahead violation detected: {viol}"

    # ---------------- TABLE 1: HEAD-TO-HEAD SHOWDOWN ----------------
    print("=== TABLE 1: HEAD-TO-HEAD SHOWDOWN (Exact Same 24-Month Window, Realism Mode, Start ₹30,000, Dynamic Lev) ===")
    t1_rows = []

    def add_row(variant, scope, res):
        _, g = half_year_breakdown(res)
        t1_rows.append((variant, scope, res, g))
        print(
            f"  {variant:34s} | {scope:22s} | Tr={res['total_trades']:4d} | Fill={fmt_fill(res.get('fill_rate_pct')):5s} | "
            f"WR={res['win_rate_pct']:4.1f}% | PF={res['profit_factor']:4.2f} | "
            f"End=₹{res['ending_wallet_inr']:9,.0f} ({res['wallet_roi_pct']:+6.1f}%) | "
            f"DD={res['max_drawdown_pct']:4.1f}% | Cal={res['calmar_ratio']:5.2f} | "
            f"Hold={res['avg_hold_hours']:6.1f}h | SL={res['avg_sl_dist_pct']:4.2f}% | "
            f"Fric=₹{res['total_friction_inr']:7,.0f} ({fmt_fric_pct(res['friction_pct_of_gross']):>9s}) | "
            f"Liq={res['liquidations']} | HY={g}/4"
        )

    # (a) ETH Solo @ 2.0% risk
    print("\n  --- Scope (a): ETH Solo @ 2.0% risk (1-Slot) ---")
    ctrl_eth = compute_control_unified(frames_1d, ["B-ETH_USDT"], max_slots=1, risk_pct=2.0)
    add_row("Control: 1D/4H/1H (0.50x ATR)", "ETH Solo @ 2.0%", ctrl_eth)
    opt_a1_eth = eng._simulate_mtf_opt_a_sync_portfolio(frames_a, ["B-ETH_USDT"], max_slots=1, risk_pct=2.0, option_a_windfall_rr=None, window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS)
    add_row("Option A1: 4H/1H/15m (Pure 4H)", "ETH Solo @ 2.0%", opt_a1_eth)
    opt_a2_eth = eng._simulate_mtf_opt_a_sync_portfolio(frames_a, ["B-ETH_USDT"], max_slots=1, risk_pct=2.0, option_a_windfall_rr=4.0, window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS)
    add_row("Option A2: 4H/1H/15m (+4.0R Cap)", "ETH Solo @ 2.0%", opt_a2_eth)
    opt_b1_eth = eng._simulate_mtf_opt_b_sync_portfolio(frames_b, ["B-ETH_USDT"], max_slots=1, risk_pct=2.0, entry_mode="B1_MARKET", session_gate_enabled=True, window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS)
    add_row("Option B1: 1H/15m/5m (Market)", "ETH Solo @ 2.0%", opt_b1_eth)
    opt_b2_eth = eng._simulate_mtf_opt_b_sync_portfolio(frames_b, ["B-ETH_USDT"], max_slots=1, risk_pct=2.0, entry_mode="B2_MAKER_LIMIT", session_gate_enabled=True, window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS)
    add_row("Option B2: 1H/15m/5m (Maker Lim)", "ETH Solo @ 2.0%", opt_b2_eth)

    # (b) Top-4 High-Beta (3-Slot @ 1.5% risk) + 2-Slot @ 1.5% for Option B
    print("\n  --- Scope (b): Top-4 High-Beta (ETH, SOL, DOGE, XRP) @ 1.5% risk ---")
    ctrl_t4 = compute_control_unified(frames_1d, TOP4, max_slots=3, risk_pct=1.5)
    add_row("Control: 1D/4H/1H (0.50x ATR)", "Top-4 3-Slot @ 1.5%", ctrl_t4)
    opt_a1_t4 = eng._simulate_mtf_opt_a_sync_portfolio(frames_a, TOP4, max_slots=3, risk_pct=1.5, option_a_windfall_rr=None, window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS)
    add_row("Option A1: 4H/1H/15m (Pure 4H)", "Top-4 3-Slot @ 1.5%", opt_a1_t4)
    opt_a2_t4 = eng._simulate_mtf_opt_a_sync_portfolio(frames_a, TOP4, max_slots=3, risk_pct=1.5, option_a_windfall_rr=4.0, window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS)
    add_row("Option A2: 4H/1H/15m (+4.0R Cap)", "Top-4 3-Slot @ 1.5%", opt_a2_t4)
    opt_b1_t4_3 = eng._simulate_mtf_opt_b_sync_portfolio(frames_b, TOP4, max_slots=3, risk_pct=1.5, entry_mode="B1_MARKET", session_gate_enabled=True, window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS)
    add_row("Option B1: 1H/15m/5m (Market)", "Top-4 3-Slot @ 1.5%", opt_b1_t4_3)
    opt_b2_t4_3 = eng._simulate_mtf_opt_b_sync_portfolio(frames_b, TOP4, max_slots=3, risk_pct=1.5, entry_mode="B2_MAKER_LIMIT", session_gate_enabled=True, window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS)
    add_row("Option B2: 1H/15m/5m (Maker Lim)", "Top-4 3-Slot @ 1.5%", opt_b2_t4_3)
    opt_b1_t4_2 = eng._simulate_mtf_opt_b_sync_portfolio(frames_b, TOP4, max_slots=2, risk_pct=1.5, entry_mode="B1_MARKET", session_gate_enabled=True, window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS)
    add_row("Option B1: 1H/15m/5m (Market)", "Top-4 2-Slot @ 1.5%", opt_b1_t4_2)
    opt_b2_t4_2 = eng._simulate_mtf_opt_b_sync_portfolio(frames_b, TOP4, max_slots=2, risk_pct=1.5, entry_mode="B2_MAKER_LIMIT", session_gate_enabled=True, window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS)
    add_row("Option B2: 1H/15m/5m (Maker Lim)", "Top-4 2-Slot @ 1.5%", opt_b2_t4_2)

    # Bonus diagnostic: Cost mode check (Baseline vs Realism vs Severe) on Top-4 3-Slot for Option A1 and Option B2
    print("\n  --- Cost Sensitivity Check (Baseline vs Realism vs Severe on Top-4 3-Slot @ 1.5%) ---")
    for cm in ("baseline", "realism", "severe"):
        ra = eng._simulate_mtf_opt_a_sync_portfolio(frames_a, TOP4, max_slots=3, risk_pct=1.5, cost_mode=cm, window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS)
        rb1 = eng._simulate_mtf_opt_b_sync_portfolio(frames_b, TOP4, max_slots=3, risk_pct=1.5, cost_mode=cm, entry_mode="B1_MARKET", window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS)
        rb2 = eng._simulate_mtf_opt_b_sync_portfolio(frames_b, TOP4, max_slots=3, risk_pct=1.5, cost_mode=cm, entry_mode="B2_MAKER_LIMIT", window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS)
        print(f"  {cm.title():8s} | A1: PF={ra['profit_factor']:4.2f} ROI={ra['wallet_roi_pct']:+6.1f}% DD={ra['max_drawdown_pct']:4.1f}% | B1: PF={rb1['profit_factor']:4.2f} ROI={rb1['wallet_roi_pct']:+6.1f}% DD={rb1['max_drawdown_pct']:4.1f}% | B2: PF={rb2['profit_factor']:4.2f} ROI={rb2['wallet_roi_pct']:+6.1f}% DD={rb2['max_drawdown_pct']:4.1f}%")

    # ---------------- TABLE 2: OPTION B FILTER DIAGNOSTICS ----------------
    print("\n=== TABLE 2: OPTION B FILTER DIAGNOSTICS (Session ON vs 24/7 + Runner Mode + Exit Distribution) ===")
    diag_specs = [
        ("ETH Solo @ 2.0% | B1 Market | Session ON", ["B-ETH_USDT"], 1, 2.0, "B1_MARKET", True, "fixed_3r"),
        ("ETH Solo @ 2.0% | B1 Market | 24/7 OFF",   ["B-ETH_USDT"], 1, 2.0, "B1_MARKET", False, "fixed_3r"),
        ("ETH Solo @ 2.0% | B2 Maker  | Session ON", ["B-ETH_USDT"], 1, 2.0, "B2_MAKER_LIMIT", True, "fixed_3r"),
        ("ETH Solo @ 2.0% | B2 Maker  | 24/7 OFF",   ["B-ETH_USDT"], 1, 2.0, "B2_MAKER_LIMIT", False, "fixed_3r"),
        ("ETH Solo @ 2.0% | B2 Maker  | 15m Trail",  ["B-ETH_USDT"], 1, 2.0, "B2_MAKER_LIMIT", True, "m15_swing_trail"),
        ("Top-4 3-Slot @ 1.5% | B1 Mkt | Session ON", TOP4, 3, 1.5, "B1_MARKET", True, "fixed_3r"),
        ("Top-4 3-Slot @ 1.5% | B1 Mkt | 24/7 OFF",   TOP4, 3, 1.5, "B1_MARKET", False, "fixed_3r"),
        ("Top-4 3-Slot @ 1.5% | B2 Mak | Session ON", TOP4, 3, 1.5, "B2_MAKER_LIMIT", True, "fixed_3r"),
        ("Top-4 3-Slot @ 1.5% | B2 Mak | 24/7 OFF",   TOP4, 3, 1.5, "B2_MAKER_LIMIT", False, "fixed_3r"),
        ("Top-4 3-Slot @ 1.5% | B2 Mak | 15m Trail",  TOP4, 3, 1.5, "B2_MAKER_LIMIT", True, "m15_swing_trail"),
    ]
    for lbl, univ, slots, rpct, em, sg, rm in diag_specs:
        r = eng._simulate_mtf_opt_b_sync_portfolio(
            frames_b, univ, max_slots=slots, risk_pct=rpct, entry_mode=em,
            session_gate_enabled=sg, runner_mode=rm, window_start_ts=WIN_START_TS, window_end_ts=WIN_END_TS,
        )
        ex = exit_mix_pcts(r)
        print(
            f"  {lbl:44s} | Tr={r['total_trades']:3d} | Fill={fmt_fill(r['fill_rate_pct']):5s} | WR={r['win_rate_pct']:4.1f}% | "
            f"PF={r['profit_factor']:4.2f} | ROI={r['wallet_roi_pct']:+6.1f}% | DD={r['max_drawdown_pct']:4.1f}% | "
            f"InitSL={ex['init_sl_pct']:4.1f}% | BESL={ex['be_sl_pct']:4.1f}% | TP1+2={ex['tp1_tp2_pct']:4.1f}% | "
            f"EOD={ex['eod_all_pct']:4.1f}% (Pure {ex['eod_pure_pct']:4.1f}% / TP1+EOD {ex['eod_tp1_pct']:4.1f}%)"
        )

    # ---------------- TABLE 3: HALF-YEAR CONSISTENCY ----------------
    print("\n=== TABLE 3: HALF-YEAR CONSISTENCY (Best Option A & Best Option B vs 1D/4H/1H Control) ===")
    best_a_eth = max([("Option A1 (Pure 4H)", opt_a1_eth), ("Option A2 (+4.0R Cap)", opt_a2_eth)], key=lambda x: (x[1]["profit_factor"], x[1]["calmar_ratio"]))
    best_b_eth = max([("Option B1 (Market)", opt_b1_eth), ("Option B2 (Maker Limit)", opt_b2_eth)], key=lambda x: (x[1]["profit_factor"], x[1]["calmar_ratio"]))
    best_a_t4 = max([("Option A1 (Pure 4H)", opt_a1_t4), ("Option A2 (+4.0R Cap)", opt_a2_t4)], key=lambda x: (x[1]["profit_factor"], x[1]["calmar_ratio"]))
    best_b_t4 = max([
        ("Option B1 3-Slot (Market)", opt_b1_t4_3),
        ("Option B2 3-Slot (Maker Limit)", opt_b2_t4_3),
        ("Option B1 2-Slot (Market)", opt_b1_t4_2),
        ("Option B2 2-Slot (Maker Limit)", opt_b2_t4_2),
    ], key=lambda x: (x[1]["profit_factor"], x[1]["calmar_ratio"]))

    for group_lbl, items in [
        ("ETH Solo @ 2.0% Risk", [("Control 1D/4H/1H", ctrl_eth), best_a_eth, best_b_eth]),
        ("Top-4 High-Beta @ 1.5% Risk", [("Control 1D/4H/1H (3-Slot)", ctrl_t4), (f"Best A: {best_a_t4[0]} (3-Slot)", best_a_t4[1]), (f"Best B: {best_b_t4[0]}", best_b_t4[1])]),
    ]:
        print(f"\n  *** {group_lbl} ***")
        for nm, res in items:
            hy, g = half_year_breakdown(res)
            print(f"  >> {nm} (PF={res['profit_factor']:.2f}, ROI={res['wallet_roi_pct']:+.1f}%, DD={res['max_drawdown_pct']:.1f}%, Green={g}/4)")
            for row in hy:
                print(
                    f"     {row['period']:24s} | Tr={row['trades']:3d} | WR={row['wr']:4.1f}% | PF={row['pf']:5.2f} | "
                    f"PnL=₹{row['pnl_inr']:+9,.0f} ({row['pnl_pct']:+5.1f}%) | Period DD={row['period_dd']:4.1f}%"
                )

    # ---------------- PART 4: GO / NO-GO SCORECARD ----------------
    print("\n=== PART 4: HARD GO / NO-GO SCORECARD (PF>=1.55 | DD<=20% | Friction<35% | Liq=0 | HY>=75% | Zero Lookahead) ===")
    scorecard_items = [
        ("Control 1D/4H/1H (ETH Solo @ 2.0%)", ctrl_eth),
        ("Control 1D/4H/1H (Top-4 3-Slot @ 1.5%)", ctrl_t4),
        (f"Best Option A — ETH Solo ({best_a_eth[0]})", best_a_eth[1]),
        (f"Best Option A — Top-4 3-Slot ({best_a_t4[0]})", best_a_t4[1]),
        (f"Best Option B — ETH Solo ({best_b_eth[0]})", best_b_eth[1]),
        (f"Best Option B — Top-4 ({best_b_t4[0]})", best_b_t4[1]),
    ]
    for nm, res in scorecard_items:
        _, g = half_year_breakdown(res)
        g_pf = res["profit_factor"] >= 1.55
        g_dd = res["max_drawdown_pct"] <= 20.0
        g_fr = (res["friction_pct_of_gross"] is not None) and (res["friction_pct_of_gross"] < 35.0)
        g_lq = res["liquidations"] == 0
        g_hy = g >= 3
        verdict = "GO" if (g_pf and g_dd and g_fr and g_lq and g_hy) else "NO-GO"
        print(
            f"  {nm:52s} | PF={res['profit_factor']:4.2f}({'P' if g_pf else 'F'}) | "
            f"DD={res['max_drawdown_pct']:4.1f}%({'P' if g_dd else 'F'}) | "
            f"Fric={fmt_fric_pct(res['friction_pct_of_gross']):>9s}({'P' if g_fr else 'F'}) | "
            f"Liq={res['liquidations']}({'P' if g_lq else 'F'}) | HY={g}/4({'P' if g_hy else 'F'}) | => {verdict}"
        )

    print(f"\nCompleted full MTF Daytrade A/B Benchmark in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
