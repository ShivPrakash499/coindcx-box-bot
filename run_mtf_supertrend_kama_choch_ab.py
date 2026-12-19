"""
Runs the isolated MTF A/B Experiment on `Experiment` branch (2024-12-02 -> 2026-12-02, Realism Costs):
  - Control:   Proven MTF 50 EMA (1D ADX>=18, 4H EMA50 pullback, 1H EMA50 sniper, 4H/1D split)
  - Variant 1: MTF + 4H Supertrend(10, 3.0) exit + 1D ADX >= 20 gate (V1a split, V1b 100% 4H ST)
  - Variant 2: KAMA(20) / HMA(34) macro bias + 15m CHoCH liquidity-sweep entry (tighter SL -> ~2x margin)
Also asserts strict indicator causality (no lookahead) before printing tables.
"""
from __future__ import annotations

import os
import sys
import time

import numpy as np
import pandas as pd

REPO_DIR = os.path.dirname(os.path.abspath(__file__))
if REPO_DIR not in sys.path:
    sys.path.insert(0, REPO_DIR)

import mtf_ab_variants as m

DATA_DIR = os.path.join(REPO_DIR, ".cache", "historical_candles_3yr")
TOP4 = [
    ("B-ETH_USDT", "ETHUSDT"),
    ("B-SOL_USDT", "SOLUSDT"),
    ("B-DOGE_USDT", "DOGEUSDT"),
    ("B-XRP_USDT", "XRPUSDT"),
]


def verify_causality(df1d: pd.DataFrame, df15m: pd.DataFrame):
    """Confirms Supertrend, KAMA, and HMA match identically up to index k when future bars are mutated."""
    h = df1d["high"].to_numpy(float)
    l = df1d["low"].to_numpy(float)
    c = df1d["close"].to_numpy(float)
    cut = 250
    h2, l2, c2 = h.copy(), l.copy(), c.copy()
    h2[cut:] *= 1.8
    l2[cut:] *= 0.4
    c2[cut:] *= 1.5
    st1, _ = m.compute_supertrend(h, l, c, 10, 3.0)
    st2, _ = m.compute_supertrend(h2, l2, c2, 10, 3.0)
    assert np.array_equal(st1[:cut], st2[:cut]), "Supertrend lookahead detected!"
    k1, k2 = m.compute_kama(c, 20), m.compute_kama(c2, 20)
    assert np.allclose(k1[:cut], k2[:cut], rtol=1e-12, atol=1e-12), "KAMA lookahead detected!"
    hm1, hm2 = m.compute_hma(c, 34), m.compute_hma(c2, 34)
    assert np.allclose(hm1[:cut], hm2[:cut], rtol=1e-12, atol=1e-12), "HMA lookahead detected!"
    print("[CAUSALITY PASS] Supertrend(10,3.0), KAMA(20) & HMA(34) verified zero-lookahead.")


def half_year_breakdown(label: str, trades: list[dict], start_wallet: float = 30000.0):
    windows = [
        ("H1 (2024-12->2025-05)", "2024-12-02", "2025-06-01"),
        ("H2 (2025-06->2025-11)", "2025-06-01", "2025-12-01"),
        ("H3 (2025-12->2026-05)", "2025-12-01", "2026-06-01"),
        ("H4 (2026-06->2026-11)", "2026-06-01", "2026-12-03"),
    ]
    print(f"\n  {label}:")
    print("  | Half-Year | Trades | WR | PF | Net PnL (₹) |")
    print("  |---|---:|---:|---:|---:|")
    green = 0
    for wn, ws, we in windows:
        s_ms = int(pd.Timestamp(ws, tz="UTC").timestamp() * 1000)
        e_ms = int(pd.Timestamp(we, tz="UTC").timestamp() * 1000)
        sub = [t for t in trades if s_ms <= t["entry_ts"] < e_ms]
        pnl = sum(t["pnl"] for t in sub)
        w = [t["pnl"] for t in sub if t["pnl"] > 0]
        lo = [abs(t["pnl"]) for t in sub if t["pnl"] <= 0]
        pf = (sum(w) / sum(lo)) if lo else (99.9 if w else 0.0)
        wr = (len(w) / len(sub) * 100.0) if sub else 0.0
        if pnl > 0:
            green += 1
        print(f"  | {wn} | {len(sub)} | {wr:.1f}% | {pf:.2f} | ₹{pnl:+,.0f} |")
    print(f"  -> Green Half-Years: {green}/4")


def print_row(label: str, r: dict):
    print(
        f"| {label} | {r['trades']} | {r['wr']:.1f}% | {r['pf']:.2f} | ₹{r['end_eq']:,.0f} | "
        f"{r['roi']:+.1f}% | {r['max_dd']:.1f}% | {r['calmar']:.2f} | {r['avg_hold']:.1f}d | "
        f"{r['avg_sl']:.2f}% | {r['med_m_pct']:.1f}% (₹{r['med_m_inr']:,.0f}) | {r['avg_util_pct']:.1f}% | "
        f"₹{r['friction_inr']:,.0f} | {r['liquidations']} |"
    )


def main():
    t0 = time.time()
    raw_1d, raw_15m, bundles = {}, {}, {}
    for pair, sym in TOP4:
        raw_1d[pair] = pd.read_parquet(os.path.join(DATA_DIR, f"{sym}_1d.parquet"))
        raw_15m[pair] = pd.read_parquet(os.path.join(DATA_DIR, f"{sym}_15m.parquet"))
        bundles[pair] = m.prepare_coin_bundle(raw_1d[pair], raw_15m[pair])

    verify_causality(raw_1d["B-ETH_USDT"], raw_15m["B-ETH_USDT"])

    variants = [
        ("Control: MTF 50 EMA (ADX>=18, 4H/1D split)", "control"),
        ("V1a: MTF + 4H ST(10,3) Scale + 1D EMA50 (ADX>=20)", "v1a_st_exit_adx20"),
        ("V1b: MTF + 100% 4H ST(10,3) Exit (ADX>=20)", "v1b_st_full_adx20"),
        ("V2a: KAMA(20) + 15m CHoCH Sweep + 4H ST/1D KAMA", "v2a_kama_choch_st"),
        ("V2b: HMA(34) + 15m CHoCH Sweep + 4H ST/1D HMA", "v2b_hma_choch_st"),
        ("V2c: KAMA(20) + 15m CHoCH Sweep + 4H ST/1D EMA50", "v2c_kama_choch_ema1d"),
    ]

    hdr = "| Variant | Trades | WR | PF | End Eq | 2Y ROI | Max DD | Calmar | Hold | Avg SL% | Med Margin (%Eq) | Avg Util% | Friction | Liqs |"
    sep = "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"

    eth_only = {"B-ETH_USDT": bundles["B-ETH_USDT"]}
    print("\n=== TABLE 1: ETH SOLO (2.0% Risk, Dynamic 5x/3x/2x, Realism Costs, 2024-12-02 -> 2026-12-02) ===")
    print(hdr)
    print(sep)
    eth_res = {}
    for lbl, v in variants:
        r = m.run_mtf_variant_backtest(eth_only, v, risk_pct=2.0, max_slots=1, max_same_dir_slots=1)
        eth_res[v] = r
        print_row(lbl, r)

    print("\n=== TABLE 2: TOP-4 HIGH-BETA (ETH, SOL, DOGE, XRP — 3-Slot, Max 2 Same-Dir, 2.0% Risk, Realism) ===")
    print(hdr)
    print(sep)
    top4_res = {}
    for lbl, v in variants:
        r = m.run_mtf_variant_backtest(bundles, v, risk_pct=2.0, max_slots=3, max_same_dir_slots=2)
        top4_res[v] = r
        print_row(lbl, r)

    print("\n=== TABLE 3: HALF-YEAR CONSISTENCY (TOP-4 3-SLOT @ 2.0% RISK + ETH SOLO CONTROL) ===")
    half_year_breakdown("Control — ETH Solo", eth_res["control"]["trades_list"])
    half_year_breakdown("Control — Top-4 (3-Slot)", top4_res["control"]["trades_list"])
    best_v1 = max(("v1a_st_exit_adx20", "v1b_st_full_adx20"), key=lambda k: top4_res[k]["calmar"])
    best_v2 = max(("v2a_kama_choch_st", "v2b_hma_choch_st", "v2c_kama_choch_ema1d"), key=lambda k: top4_res[k]["calmar"])
    half_year_breakdown(f"Best V1 ({best_v1}) — Top-4 (3-Slot)", top4_res[best_v1]["trades_list"])
    half_year_breakdown(f"Best V2 ({best_v2}) — Top-4 (3-Slot)", top4_res[best_v2]["trades_list"])
    print(f"\nCompleted in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
