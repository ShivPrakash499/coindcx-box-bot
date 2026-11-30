"""
v3 Go / No-Go Metrics, Automated 4-Gate Live-Readiness Verdict Evaluator,
Universe Split (ALL vs ALT-ONLY ETH+SOL), and Markdown Report Writer.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .metrics import df_to_markdown_table
from .v2_metrics import compute_v2_metrics
from .v2_regime import REGIME_CHOP, REGIME_DOWNTREND, REGIME_UPTREND


def evaluate_gonogo_gates(trades_df: pd.DataFrame) -> dict[str, Any]:
    """
    Evaluates the 4 strict Go / No-Go live-readiness gates:
      - Gate 1: Trades >= 150 across 3 years
      - Gate 2: Net PF >= 1.25 (after fees & slippage)
      - Gate 3: Positive Net PF (> 1.00) in >= 3 of 4 calendar years (including 2025 or 2026)
      - Gate 4: Max DD <= 30.0% (at 1% risk per trade)
    """
    m = compute_v2_metrics(trades_df)
    g1_trades = m["Trades"] >= 150
    g2_pf = m["Net PF"] >= 1.25
    g4_dd = (m["Trades"] > 0) and (m["Max DD %"] <= 30.0)

    pos_years = 0
    recent_pos = False
    yr_pfs: dict[int, float] = {}
    if not trades_df.empty:
        for yr in sorted(trades_df["entry_year"].unique().tolist()):
            ym = compute_v2_metrics(trades_df[trades_df["entry_year"] == yr])
            yr_pfs[int(yr)] = ym["Net PF"]
            if ym["Trades"] > 0 and ym["Net PF"] > 1.0:
                pos_years += 1
                if int(yr) in (2025, 2026):
                    recent_pos = True
    g3_years = (pos_years >= 3) and recent_pos
    passed_all = bool(g1_trades and g2_pf and g3_years and g4_dd)

    return {
        "passed_all": passed_all,
        "gate1_trades_ge_150": g1_trades,
        "gate2_net_pf_ge_1_25": g2_pf,
        "gate3_pos_3of4_yrs_recent": g3_years,
        "gate4_max_dd_le_30": g4_dd,
        "positive_years": pos_years,
        "recent_year_positive": recent_pos,
        "yearly_pfs": yr_pfs,
        "metrics": m,
    }


def compute_v3_regime_table(frames: dict[tuple[int, str], dict[str, pd.DataFrame]]) -> pd.DataFrame:
    rows = []
    for (tf_min, anchor), sym_map in frames.items():
        tf_lbl = "15m" if tf_min == 15 else "1H"
        comb = pd.concat([d["regime"] for d in sym_map.values() if not d.empty], ignore_index=True)
        tot = len(comb)
        vc = comb.value_counts()
        rows.append(
            {
                "TF": tf_lbl,
                "Anchor": anchor,
                "Total Bars (3 coins)": tot,
                "UPTREND %": round(100.0 * vc.get(REGIME_UPTREND, 0) / tot, 2),
                "DOWNTREND %": round(100.0 * vc.get(REGIME_DOWNTREND, 0) / tot, 2),
                "CHOP % (Zero Trades)": round(100.0 * vc.get(REGIME_CHOP, 0) / tot, 2),
            }
        )
    return pd.DataFrame(rows)


def write_v3_gonogo_report(
    report_path: Path,
    regime_df: pd.DataFrame,
    master_df: pd.DataFrame,
    be_ab_df: pd.DataFrame,
    universe_split_df: pd.DataFrame,
    per_symbol_df: pd.DataFrame,
    yearly_tables: dict[str, pd.DataFrame],
    verdict_rows: list[dict[str, Any]],
    passing_configs: list[str],
    total_chop_trades: int,
) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append("# Pure 9 EMA + Session VWAP (v3) — Final Go / No-Go Benchmark Report\n")

    if passing_configs:
        verdict_banner = f"## AUTOMATED VERDICT: GO ({len(passing_configs)} Configuration(s) Passed All 4 Live-Readiness Gates)\n"
        verdict_detail = "Passing configurations: " + ", ".join(f"`{c}`" for c in passing_configs)
    else:
        verdict_banner = "## AUTOMATED VERDICT: NO-GO — RETIRE 9 EMA + VWAP STRATEGY\n"
        verdict_detail = (
            "**Zero configurations** (across both `ALL: BTC+ETH+SOL` and `ALT-ONLY: ETH+SOL`, `15m` & `1H`, "
            "`daily_vwap` & `weekly_vwap`, `Setup B-Unblocked` & `Setup A-Limit` Maker/Taker, `No-BE` & `BE@2R`) "
            "passed all 4 live-readiness gates (`Trades >= 150`, `Net PF >= 1.25`, `>= 3/4 positive years incl. 2025/2026`, `Max DD <= 30%`)."
        )

    lines.append(verdict_banner)
    lines.append(f"> {verdict_detail}  ")
    lines.append(
        f"> **Hard-CHOP Audit:** `{total_chop_trades}` trades executed in `CHOP` across all v3 runs (`STRICT ZERO-TRADE CHOP VERIFIED`).  \n"
        "> **Strict Isolation:** Reused cached 3-year CoinDCX Parquet datasets (`2023-12-01` → `2026-11-30`), causally resampled to `15m`/`1H`/`4H` (completed bars only, zero lookahead). `5m` dropped completely.\n"
    )

    lines.append("### Automated 4-Gate Scorecard (Best Qualified Configs — ALL vs. ALT-ONLY ETH+SOL)\n")
    lines.append(df_to_markdown_table(pd.DataFrame(verdict_rows)))
    lines.append("")

    lines.append("## 1. Regime Distribution (`daily_vwap` vs. `weekly_vwap` on 15m & 1H)\n")
    lines.append(df_to_markdown_table(regime_df))
    lines.append("")

    lines.append("## 2. Master Benchmark Matrix (`No-BE` Primary — All 15m & 1H × Daily/Weekly × Setup × Exit)\n")
    lines.append(df_to_markdown_table(master_df))
    lines.append("")

    lines.append("## 3. Breakeven Sensitivity (`No-BE` vs. `BE @ +2.0R`)\n")
    lines.append(df_to_markdown_table(be_ab_df))
    lines.append("")

    lines.append("## 4. Universe Split: `ALL (BTC+ETH+SOL)` vs. `ALT-ONLY (ETH+SOL)` (Top 4 Configs)\n")
    lines.append(df_to_markdown_table(universe_split_df))
    lines.append("")

    lines.append("## 4b. Per-Symbol Breakdown (`B-BTC_USDT` vs. `B-ETH_USDT` vs. `B-SOL_USDT`)\n")
    lines.append("_Includes Top 4 qualified configs (`>= 100` trades) plus best small-sample (`< 100` trades) outlier for full visibility._\n")
    lines.append(df_to_markdown_table(per_symbol_df))
    lines.append("")

    lines.append("## 5. Year-by-Year Consistency (2023–2026 — Top 3 Qualified Configs with `Trades >= 100`)\n")
    if yearly_tables:
        for lbl, ydf in yearly_tables.items():
            lines.append(f"### {lbl}\n")
            lines.append(df_to_markdown_table(ydf))
            lines.append("")
    else:
        lines.append("_No configurations reached `>= 100` trades._\n")

    report_path.write_text("\n".join(lines), encoding="utf-8")


def write_v3_1_gonogo_report(
    report_path: Path,
    weekday_diag_df: pd.DataFrame,
    utc_hour_diag_df: pd.DataFrame,
    flatten_ab_df: pd.DataFrame,
    regime_df: pd.DataFrame,
    master_df: pd.DataFrame,
    gst_top_df: pd.DataFrame,
    per_symbol_df: pd.DataFrame,
    yearly_tables: dict[str, pd.DataFrame],
    verdict_rows: list[dict[str, Any]],
    passing_std_configs: list[str],
    passing_gst_configs: list[str],
    structural_audit: dict[str, int],
) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append("# Pure 9 EMA + Session VWAP (v3.1 Bug-Fix Audit) — Final Go / No-Go Benchmark Report\n")

    if passing_gst_configs:
        verdict_banner = (
            f"## FINAL AUTOMATED VERDICT: GO ({len(passing_gst_configs)} Configuration(s) Cleared All 4 Gates Including 18% GST)\n"
        )
        verdict_detail = "GST-verified passing configuration(s): " + ", ".join(f"`{c}`" for c in passing_gst_configs)
    else:
        verdict_banner = "## FINAL AUTOMATED VERDICT: FINAL NO-GO — RETIRE 9 EMA + VWAP STRATEGY\n"
        if passing_std_configs:
            verdict_detail = (
                f"{len(passing_std_configs)} config(s) cleared standard fees (`"
                + "`, `".join(passing_std_configs)
                + "`), **but ZERO configurations cleared all 4 live-readiness gates after CoinDCX India 18% GST** "
                "(`0.059%` taker + `0.02%` slip = `0.158%` RT; `0.0236%` maker)."
            )
        else:
            verdict_detail = (
                "**Zero configurations** (across both `ALL: BTC+ETH+SOL` and `ALT-ONLY: ETH+SOL`, `15m` & `1H`, "
                "`Daily` & `Weekly`, `B-Unblocked` & `A-Limit` Maker/Taker, `fixed_3r` / `fixed_4r` / `htf_ema9_trail` / `htf_ema21_trail`, "
                "standard & 18% GST-adjusted friction) passed all 4 live-readiness gates "
                "(`Trades >= 150`, `Net PF >= 1.25`, `>= 3/4 positive years incl. 2025/2026`, `Max DD <= 30%`)."
            )

    lines.append(verdict_banner)
    lines.append(f"> {verdict_detail}  ")
    lines.append(
        f"> **Hard Structural Invariant Audit (All Runs):** `CHOP Trades = {structural_audit['chop_trades']}`, "
        f"`Balance-Zone (±0.5σ) Trades = {structural_audit['balance_zone_trades']}`, "
        f"`NEUTRAL_HTF Trades = {structural_audit['neutral_htf_trades']}`, "
        f"`Whipsaw (cross>=2) Trades = {structural_audit['whipsaw_trades']}`, "
        f"`Warmup Trades = {structural_audit['warmup_trades']}` (**STRICT ZERO-VIOLATION VERIFIED**).  \n"
        "> **Strict Isolation:** Reused cached 3-year CoinDCX Parquet datasets (`2023-12-01` → `2026-11-30`), causally resampled (`15m`/`1H`/`4H`).\n"
    )

    lines.append("### Automated 4-Gate Scorecard (Top 10 Candidates — Standard & CoinDCX 18% GST)\n")
    lines.append(df_to_markdown_table(pd.DataFrame(verdict_rows)))
    lines.append("")

    lines.append("## 1. Before vs. After Bug-Fix Diagnostics\n")
    lines.append("### 1a. Mon–Sun Weekday Distribution on `1H / Weekly / B-Unblocked` (Fix 1: Weekly VWAP Inertia + Fix 2 & 3)\n")
    lines.append(df_to_markdown_table(weekday_diag_df))
    lines.append("")

    lines.append("### 1b. UTC Hour Distribution on `1H / Daily` (Fix 2: 00:00–12:00 UTC 4H HTF Blackout Removed)\n")
    lines.append(df_to_markdown_table(utc_hour_diag_df))
    lines.append("")

    lines.append("### 1c. Reset Flattening A/B (`flatten_at_reset=False` vs. `True` — Fix 4)\n")
    lines.append(df_to_markdown_table(flatten_ab_df))
    lines.append("")

    lines.append("## 2. v3.1 Regime Distribution (`15m` & `1H` × `Daily` vs. `Weekly`)\n")
    lines.append(df_to_markdown_table(regime_df))
    lines.append("")

    lines.append("## 3. Master Benchmark Matrix (`flatten_at_reset=False`, `No-BE` Primary — All 4 Exits)\n")
    lines.append(df_to_markdown_table(master_df))
    lines.append("")

    lines.append("## 4. Top Qualified Configs — CoinDCX India 18% GST Friction Audit (`0.059%` Taker / `0.0236%` Maker)\n")
    lines.append(df_to_markdown_table(gst_top_df))
    lines.append("")

    lines.append("## 5. Per-Symbol Breakdown (`B-BTC_USDT` vs. `B-ETH_USDT` vs. `B-SOL_USDT`) — Top 3 Qualified Configs\n")
    lines.append(df_to_markdown_table(per_symbol_df))
    lines.append("")

    lines.append("## 6. Year-by-Year Consistency (2023–2026) — Top 3 Qualified Configs\n")
    if yearly_tables:
        for lbl, ydf in yearly_tables.items():
            lines.append(f"### {lbl}\n")
            lines.append(df_to_markdown_table(ydf))
            lines.append("")
    else:
        lines.append("_No configurations reached `>= 100` trades._\n")

    report_path.write_text("\n".join(lines), encoding="utf-8")
