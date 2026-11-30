"""
Metrics aggregation, regime distribution stats, and Markdown report generation
for the isolated Pure 9 EMA + Session VWAP 5m backtest.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .regime import REGIME_CHOP, REGIME_DOWNTREND, REGIME_UPTREND


def compute_regime_distribution(datasets: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Returns:
      - per_symbol_df: % of 5m bars in UPTREND, DOWNTREND, CHOP per symbol + ALL
      - per_year_df: % of 5m bars in UPTREND, DOWNTREND, CHOP per symbol & calendar year
    """
    sym_rows = []
    yr_rows = []
    all_regimes = []

    for sym, df in datasets.items():
        if df.empty:
            continue
        tot = len(df)
        vc = df["regime"].value_counts()
        sym_rows.append(
            {
                "Symbol": sym,
                "Total 5m Bars": tot,
                "UPTREND %": round(100.0 * vc.get(REGIME_UPTREND, 0) / tot, 2),
                "DOWNTREND %": round(100.0 * vc.get(REGIME_DOWNTREND, 0) / tot, 2),
                "CHOP %": round(100.0 * vc.get(REGIME_CHOP, 0) / tot, 2),
            }
        )
        all_regimes.append(df["regime"])

        years = df["utc_dt"].dt.year
        for y, grp in df.groupby(years):
            ytot = len(grp)
            yvc = grp["regime"].value_counts()
            yr_rows.append(
                {
                    "Symbol": sym,
                    "Year": int(y),
                    "Bars": ytot,
                    "UPTREND %": round(100.0 * yvc.get(REGIME_UPTREND, 0) / ytot, 2),
                    "DOWNTREND %": round(100.0 * yvc.get(REGIME_DOWNTREND, 0) / ytot, 2),
                    "CHOP %": round(100.0 * yvc.get(REGIME_CHOP, 0) / ytot, 2),
                }
            )

    if all_regimes:
        comb = pd.concat(all_regimes, ignore_index=True)
        ctot = len(comb)
        cvc = comb.value_counts()
        sym_rows.append(
            {
                "Symbol": "ALL (Combined)",
                "Total 5m Bars": ctot,
                "UPTREND %": round(100.0 * cvc.get(REGIME_UPTREND, 0) / ctot, 2),
                "DOWNTREND %": round(100.0 * cvc.get(REGIME_DOWNTREND, 0) / ctot, 2),
                "CHOP %": round(100.0 * cvc.get(REGIME_CHOP, 0) / ctot, 2),
            }
        )

    return pd.DataFrame(sym_rows), pd.DataFrame(yr_rows)


def compute_trade_metrics(trades_df: pd.DataFrame) -> dict[str, Any]:
    """Computes full required performance statistics for a slice of trades."""
    n = len(trades_df)
    if n == 0:
        return {
            "Trades": 0,
            "Win Rate %": 0.0,
            "Profit Factor": 0.0,
            "Exp (R)": 0.0,
            "Exp (%)": 0.0,
            "Net Ret % (1%R)": 0.0,
            "Raw 1x Ret %": 0.0,
            "Max DD %": 0.0,
            "Avg Win (R)": 0.0,
            "Avg Loss (R)": 0.0,
            "Median Hold (m)": 0.0,
            "Worst Streak": 0,
        }

    ordered = trades_df.sort_values("exit_ts", kind="mergesort")
    r_vals = ordered["net_pnl_r"].to_numpy(dtype=np.float64)
    acct_vals = ordered["acct_ret_pct"].to_numpy(dtype=np.float64)
    raw_1x_vals = ordered["net_ret_1x_pct"].to_numpy(dtype=np.float64)
    holds = ordered["hold_minutes"].to_numpy(dtype=np.float64)

    wins = r_vals > 0.0
    losses = r_vals < 0.0
    win_rate = 100.0 * float(np.sum(wins)) / n

    gross_profit_r = float(np.sum(r_vals[wins])) if np.any(wins) else 0.0
    gross_loss_r = float(np.abs(np.sum(r_vals[losses]))) if np.any(losses) else 0.0
    if gross_loss_r > 0.0:
        pf = gross_profit_r / gross_loss_r
    else:
        pf = 999.0 if gross_profit_r > 0.0 else 0.0

    exp_r = float(np.mean(r_vals))
    exp_pct = float(np.mean(acct_vals))
    net_ret_pct = float(np.sum(acct_vals))
    raw_1x_ret_pct = float(np.sum(raw_1x_vals))

    # Max drawdown on uncompounded cumulative account equity curve (starting at 100.0)
    equity = 100.0 + np.cumsum(acct_vals)
    peaks = np.maximum.accumulate(np.concatenate(([100.0], equity)))[1:]
    dd = np.where(peaks > 0.0, (peaks - equity) / peaks * 100.0, 0.0)
    max_dd_pct = float(np.max(dd)) if len(dd) > 0 else 0.0

    avg_win_r = float(np.mean(r_vals[wins])) if np.any(wins) else 0.0
    avg_loss_r = float(np.mean(r_vals[losses])) if np.any(losses) else 0.0
    med_hold = float(np.median(holds))

    # Worst consecutive losing streak
    worst_streak = 0
    cur_streak = 0
    for is_loss in losses:
        if is_loss:
            cur_streak += 1
            if cur_streak > worst_streak:
                worst_streak = cur_streak
        else:
            cur_streak = 0

    return {
        "Trades": int(n),
        "Win Rate %": round(win_rate, 2),
        "Profit Factor": round(pf, 3),
        "Exp (R)": round(exp_r, 4),
        "Exp (%)": round(exp_pct, 4),
        "Net Ret % (1%R)": round(net_ret_pct, 2),
        "Raw 1x Ret %": round(raw_1x_ret_pct, 2),
        "Max DD %": round(max_dd_pct, 2),
        "Avg Win (R)": round(avg_win_r, 3),
        "Avg Loss (R)": round(avg_loss_r, 3),
        "Median Hold (m)": round(med_hold, 1),
        "Worst Streak": int(worst_streak),
    }


def build_segmented_table(
    trades_df: pd.DataFrame,
    symbols: tuple[str, ...],
) -> pd.DataFrame:
    rows = []
    for sym in list(symbols) + ["OVERALL"]:
        sub_sym = trades_df if sym == "OVERALL" else trades_df[trades_df["symbol"] == sym]
        for reg in (REGIME_UPTREND, REGIME_DOWNTREND, REGIME_CHOP, "OVERALL"):
            sub = sub_sym if reg == "OVERALL" else sub_sym[sub_sym["entry_regime"] == reg]
            m = compute_trade_metrics(sub)
            rows.append({"Symbol": sym, "Regime": reg, **m})
    return pd.DataFrame(rows)


def build_yearly_table(trades_df: pd.DataFrame) -> pd.DataFrame:
    if trades_df.empty:
        return pd.DataFrame()
    rows = []
    years = sorted(trades_df["entry_year"].unique().tolist())
    for y in years:
        sub_y = trades_df[trades_df["entry_year"] == y]
        for reg in (REGIME_UPTREND, REGIME_DOWNTREND, REGIME_CHOP, "OVERALL"):
            sub = sub_y if reg == "OVERALL" else sub_y[sub_y["entry_regime"] == reg]
            if len(sub) == 0 and reg != "OVERALL":
                continue
            m = compute_trade_metrics(sub)
            rows.append({"Year": int(y), "Regime": reg, **m})
    return pd.DataFrame(rows)


def df_to_markdown_table(df: pd.DataFrame) -> str:
    if df is None or df.empty:
        return "_No rows._"
    cols = list(df.columns)
    header = "| " + " | ".join(str(c) for c in cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"
    body = []
    for _, r in df.iterrows():
        body.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    return "\n".join([header, sep] + body)


def write_markdown_report(
    report_path: Path,
    metadata: dict[str, dict[str, Any]],
    regime_sym_df: pd.DataFrame,
    regime_yr_df: pd.DataFrame,
    run_summaries: list[dict[str, Any]],
    segmented_tables: dict[str, pd.DataFrame],
    yearly_tables: dict[str, pd.DataFrame],
    sensitivity_df: pd.DataFrame,
    config_notes: dict[str, Any],
) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append("# Pure 9 EMA + Session VWAP Crossover (5m) — 3-Year Isolated Backtest Report\n")
    lines.append(
        "> **Strict Isolation:** Built and executed exclusively inside `experiments/ema9_vwap_5m/` "
        "on branch `experiment-ema9-vwap-5m`. Zero external trend indicators (no 21/50/200 EMA, RSI, ADX, Box Theory, or Stochastics). "
        "All entries execute on next-bar open (`t+1`) with `0.05%` fee + `0.02%` slippage per side (`0.14%` round-trip).\n"
    )

    lines.append("## 1. Dataset Coverage & Integrity Audit\n")
    meta_rows = []
    for sym, m in metadata.items():
        meta_rows.append(
            {
                "Symbol": sym,
                "Source": m.get("source"),
                "Clean 5m Bars": f"{m.get('clean_rows', 0):,}",
                "Earliest UTC": m.get("earliest_utc"),
                "Latest UTC": m.get("latest_utc"),
                "Coverage (Days)": m.get("coverage_days"),
                "Dups Dropped": m.get("duplicates_dropped", 0),
                "Gap Events": m.get("gap_count", 0),
                "Missing Bars": m.get("missing_bars_total", 0),
            }
        )
    lines.append(df_to_markdown_table(pd.DataFrame(meta_rows)))
    lines.append("")

    lines.append("## 2. Configuration Parameters\n")
    for k, v in config_notes.items():
        lines.append(f"- **{k}:** `{v}`")
    lines.append("")

    lines.append("## 3. VWAP-Only Regime Distribution (5m Bars)\n")
    lines.append("### By Symbol\n")
    lines.append(df_to_markdown_table(regime_sym_df))
    lines.append("\n### By Symbol & Calendar Year\n")
    lines.append(df_to_markdown_table(regime_yr_df))
    lines.append("")

    lines.append("## 4. Executive A/B Comparison (Baseline vs VWAP-Filtered × Trailing Modes)\n")
    lines.append(df_to_markdown_table(pd.DataFrame(run_summaries)))
    lines.append("")

    lines.append("## 5. Regime-Segmented Performance (Per Symbol & Regime)\n")
    for run_label, seg_df in segmented_tables.items():
        lines.append(f"### {run_label}\n")
        lines.append(df_to_markdown_table(seg_df))
        lines.append("")

    lines.append("## 6. Year-by-Year Consistency Breakdown\n")
    for run_label, yr_df in yearly_tables.items():
        lines.append(f"### {run_label}\n")
        lines.append(df_to_markdown_table(yr_df))
        lines.append("")

    if sensitivity_df is not None and not sensitivity_df.empty:
        lines.append("## 7. VWAP Slope Threshold Sensitivity (Mode 2 Filtered)\n")
        lines.append(df_to_markdown_table(sensitivity_df))
        lines.append("")

    report_path.write_text("\n".join(lines), encoding="utf-8")
