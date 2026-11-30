"""
CLI Runner for the decisive v3 Go / No-Go Benchmark (`15m` & `1H`, Daily vs. Weekly VWAP,
Setup B-Unblocked vs. Setup A-Limit Maker/Taker, No-BE vs. BE@+2R, Automated 4-Gate Verdict).

Usage:
    .venv/bin/python -m experiments.ema9_vwap_5m.run_backtest_v3
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from .config import DataConfig
from .data_loader import load_all_symbols
from .metrics import df_to_markdown_table
from .v2_metrics import compute_v2_metrics
from .v3_backtest import run_v3_symbol_backtest, v3_trades_to_df
from .v3_config import V3BacktestConfig, V3RegimeConfig, V3StrategyConfig
from .v3_metrics import compute_v3_regime_table, evaluate_gonogo_gates, write_v3_gonogo_report
from .v3_regime import compute_v3_indicators_and_regime
from .v3_resampler import build_v3_execution_frame
from .v3_strategy import generate_v3_signals


def execute_v3_gonogo(data_cfg: DataConfig = DataConfig()) -> dict[str, Any]:
    raw_5m, _ = load_all_symbols(cfg=data_cfg, force_refresh=False)

    # Precompute all 4 (TF x Anchor) enriched frames once
    frames: dict[tuple[int, str], dict[str, pd.DataFrame]] = {}
    base_sc = V3StrategyConfig()
    for tf_min in (15, 60):
        for anchor in ("daily_vwap", "weekly_vwap"):
            r_cfg = V3RegimeConfig(anchor=anchor)
            sym_map: dict[str, pd.DataFrame] = {}
            for sym, df5 in raw_5m.items():
                ex = build_v3_execution_frame(df5, exec_minutes=tf_min, regime_cfg=r_cfg)
                sym_map[sym] = compute_v3_indicators_and_regime(ex, regime_cfg=r_cfg, strat_cfg=base_sc)
            frames[(tf_min, anchor)] = sym_map

    regime_df = compute_v3_regime_table(frames)
    print("\n=== v3 REGIME DISTRIBUTION (15m & 1H x DAILY vs. WEEKLY VWAP) ===")
    print(df_to_markdown_table(regime_df))

    data_cfg.reports_dir.mkdir(parents=True, exist_ok=True)
    master_rows: list[dict[str, Any]] = []
    be_ab_rows: list[dict[str, Any]] = []
    all_runs: dict[str, pd.DataFrame] = {}
    total_chop_trades = 0

    def _run_one(
        tf_min: int,
        anchor: str,
        setup: str,
        friction_mode: str,
        exit_profile: str,
        be_r: float | None,
    ) -> tuple[str, pd.DataFrame, dict[str, Any]]:
        nonlocal total_chop_trades
        r_cfg = V3RegimeConfig(anchor=anchor)
        s_cfg = V3StrategyConfig(setup=setup)
        entry_exec = "passive_limit" if setup == "setup_a_limit" else "market_next_open"
        b_cfg = V3BacktestConfig(
            exec_minutes=tf_min,
            anchor=anchor,
            entry_execution=entry_exec,
            friction_mode=friction_mode,
            be_trigger_r=be_r,
            exit_profile=exit_profile,
        )
        tr_all = []
        for sym in data_cfg.symbols:
            sig_df = generate_v3_signals(frames[(tf_min, anchor)][sym], strat_cfg=s_cfg, regime_cfg=r_cfg)
            tr_list, _ = run_v3_symbol_backtest(sig_df, symbol=sym, setup_name=setup, bt_cfg=b_cfg)
            tr_all.extend(tr_list)
        tdf = v3_trades_to_df(tr_all)
        m = compute_v2_metrics(tdf)
        assert m["CHOP Trades"] == 0, f"HARD CHOP VIOLATION: {m['CHOP Trades']} CHOP trades"
        total_chop_trades += m["CHOP Trades"]

        tf_lbl = "15m" if tf_min == 15 else "1H"
        anc_lbl = "Daily" if anchor == "daily_vwap" else "Weekly"
        set_lbl = "B-Unblocked" if setup == "setup_b_unblocked" else f"A-Limit({friction_mode})"
        be_lbl = "No-BE" if be_r is None else f"BE@{be_r:g}R"
        label = f"{tf_lbl} / {anc_lbl} / {set_lbl} / {exit_profile} / {be_lbl}"
        all_runs[label] = tdf
        return label, tdf, m

    # 1. Master Matrix (No-BE primary across all TF x Anchor x Setup/Friction x 3 Exits)
    setup_friction_pairs = [
        ("setup_b_unblocked", "taker_rt"),
        ("setup_a_limit", "maker_limit"),
        ("setup_a_limit", "taker_rt"),
    ]
    for tf_min in (15, 60):
        for anchor in ("daily_vwap", "weekly_vwap"):
            for setup, fric in setup_friction_pairs:
                for exit_prof in ("fixed_3r", "fixed_4r", "htf_ema_trail"):
                    _, _, m = _run_one(tf_min, anchor, setup, fric, exit_prof, be_r=None)
                    master_rows.append(
                        {
                            "TF": "15m" if tf_min == 15 else "1H",
                            "Anchor": "Daily" if anchor == "daily_vwap" else "Weekly",
                            "Setup": "B-Unblocked" if setup == "setup_b_unblocked" else f"A-Limit ({'Maker' if fric == 'maker_limit' else 'Taker'})",
                            "Exit": exit_prof,
                            "Trades": m["Trades"],
                            "CHOP": m["CHOP Trades"],
                            "WR %": m["Win Rate %"],
                            "Gross PF": m["Gross PF"],
                            "Net PF": m["Net PF"],
                            "Exp (R)": m["Exp (R)"],
                            "Net Ret %": m["Net Ret %"],
                            "Max DD %": m["Max DD %"],
                            "Avg Win": m["Avg Win (R)"],
                            "Avg Loss": m["Avg Loss (R)"],
                            "Avg SL %": m["Avg SL %"],
                            "Fee % 1R": m["Fee % of 1R"],
                            "MFE Med/P75": f"{m['MFE Med (R)']}/{m['MFE P75 (R)']}",
                            "MAE Med": m["MAE Med (R)"],
                            "Streak": m["Worst Streak"],
                        }
                    )

    # 2. Breakeven Sensitivity A/B (`No-BE` vs `BE @ +2.0R`) on key configs
    for tf_min in (15, 60):
        for anchor in ("daily_vwap", "weekly_vwap"):
            for setup, fric in (("setup_b_unblocked", "taker_rt"), ("setup_a_limit", "maker_limit")):
                for exit_prof in ("fixed_3r", "fixed_4r"):
                    for be_val in (None, 2.0):
                        lbl_be = f"{'15m' if tf_min == 15 else '1H'} / {'Daily' if anchor == 'daily_vwap' else 'Weekly'} / {'B-Unblocked' if setup == 'setup_b_unblocked' else 'A-Limit(maker_limit)'} / {exit_prof} / {'No-BE' if be_val is None else 'BE@2R'}"
                        if lbl_be in all_runs:
                            m = compute_v2_metrics(all_runs[lbl_be])
                        else:
                            _, _, m = _run_one(tf_min, anchor, setup, fric, exit_prof, be_r=be_val)
                        be_ab_rows.append(
                            {
                                "TF": "15m" if tf_min == 15 else "1H",
                                "Anchor": "Daily" if anchor == "daily_vwap" else "Weekly",
                                "Setup": "B-Unblocked" if setup == "setup_b_unblocked" else "A-Limit (Maker)",
                                "Exit": exit_prof,
                                "BE Rule": "No-BE" if be_val is None else "BE @ +2.0R",
                                "Trades": m["Trades"],
                                "WR %": m["Win Rate %"],
                                "Gross PF": m["Gross PF"],
                                "Net PF": m["Net PF"],
                                "Exp (R)": m["Exp (R)"],
                                "Net Ret %": m["Net Ret %"],
                                "Max DD %": m["Max DD %"],
                                "Avg Win": m["Avg Win (R)"],
                            }
                        )

    master_df = pd.DataFrame(master_rows)
    be_ab_df = pd.DataFrame(be_ab_rows)

    print("\n=== v3 MASTER MATRIX (No-BE PRIMARY) ===")
    print(df_to_markdown_table(master_df))

    # 3. Rank qualified configs (`Trades >= 100`) by Net PF for Top 4 Universe Split & Top 3 Yearly Consistency
    qualified = []
    for lbl, tdf in all_runs.items():
        m_all = compute_v2_metrics(tdf)
        alt_df = tdf[tdf["symbol"].isin(["B-ETH_USDT", "B-SOL_USDT"])]
        m_alt = compute_v2_metrics(alt_df)
        qualified.append((lbl, tdf, alt_df, m_all, m_alt))

    qual_ge100 = [x for x in qualified if x[3]["Trades"] >= 100]
    qual_ge100.sort(key=lambda x: (x[3]["Net PF"], x[3]["Exp (R)"]), reverse=True)
    # Also rank by ALT-ONLY Net PF for visibility
    alt_ge100 = [x for x in qualified if x[4]["Trades"] >= 100]
    alt_ge100.sort(key=lambda x: (x[4]["Net PF"], x[4]["Exp (R)"]), reverse=True)

    # Top 4 Universe Split (ALL vs ALT-ONLY ETH+SOL)
    top4_for_split = qual_ge100[:4] if len(qual_ge100) >= 4 else sorted(qualified, key=lambda x: (x[3]["Trades"] >= 50, x[3]["Net PF"]), reverse=True)[:4]
    uni_rows = []
    for lbl, tdf, alt_df, m_all, m_alt in top4_for_split:
        for u_lbl, sub_df, um in (("ALL (BTC+ETH+SOL)", tdf, m_all), ("ALT-ONLY (ETH+SOL)", alt_df, m_alt)):
            uni_rows.append(
                {
                    "Configuration": lbl,
                    "Universe": u_lbl,
                    "Trades": um["Trades"],
                    "WR %": um["Win Rate %"],
                    "Gross PF": um["Gross PF"],
                    "Net PF": um["Net PF"],
                    "Exp (R)": um["Exp (R)"],
                    "Net Ret %": um["Net Ret %"],
                    "Max DD %": um["Max DD %"],
                    "Avg Win": um["Avg Win (R)"],
                    "Avg SL %": um["Avg SL %"],
                    "Fee % 1R": um["Fee % of 1R"],
                    "MFE Med/P75": f"{um['MFE Med (R)']}/{um['MFE P75 (R)']}",
                }
            )
    universe_split_df = pd.DataFrame(uni_rows)

    # Per-Symbol Breakdown (BTC vs ETH vs SOL) for Top 4 qualified configs + best small-sample (<100) outlier
    sym_rows = []
    small_outliers = [x for x in qualified if 20 <= x[3]["Trades"] < 100]
    small_outliers.sort(key=lambda x: (x[3]["Net PF"], x[3]["Exp (R)"]), reverse=True)
    sym_targets = list(top4_for_split) + (small_outliers[:1] if small_outliers else [])
    for lbl, tdf, _, _, _ in sym_targets:
        for sym in data_cfg.symbols:
            sm = compute_v2_metrics(tdf[tdf["symbol"] == sym])
            sym_rows.append(
                {
                    "Configuration": lbl,
                    "Symbol": sym,
                    "Trades": sm["Trades"],
                    "WR %": sm["Win Rate %"],
                    "Gross PF": sm["Gross PF"],
                    "Net PF": sm["Net PF"],
                    "Exp (R)": sm["Exp (R)"],
                    "Net Ret %": sm["Net Ret %"],
                    "Max DD %": sm["Max DD %"],
                    "Avg SL %": sm["Avg SL %"],
                }
            )
    per_symbol_df = pd.DataFrame(sym_rows)

    # Top 3 Yearly Consistency (strictly >= 100 trades!) + Save CSVs for Top 3
    yearly_tables: dict[str, pd.DataFrame] = {}
    for rank_i, (lbl, tdf, _, _, _) in enumerate(qual_ge100[:3], start=1):
        tdf.to_csv(data_cfg.reports_dir / f"v3_top{rank_i}_trades.csv", index=False)
        y_rows = []
        for yr in sorted(tdf["entry_year"].unique().tolist()):
            ym = compute_v2_metrics(tdf[tdf["entry_year"] == yr])
            ym_alt = compute_v2_metrics(tdf[(tdf["entry_year"] == yr) & (tdf["symbol"].isin(["B-ETH_USDT", "B-SOL_USDT"]))])
            y_rows.append(
                {
                    "Year": str(int(yr)),
                    "ALL Trades": str(int(ym["Trades"])),
                    "ALL Gross PF": ym["Gross PF"],
                    "ALL Net PF": ym["Net PF"],
                    "ALL Net Ret %": ym["Net Ret %"],
                    "ALL Max DD %": ym["Max DD %"],
                    "ETH+SOL Trades": str(int(ym_alt["Trades"])),
                    "ETH+SOL Net PF": ym_alt["Net PF"],
                    "ETH+SOL Net Ret %": ym_alt["Net Ret %"],
                }
            )
        yearly_tables[f"#{rank_i}: {lbl}"] = pd.DataFrame(y_rows)

    # 4. Automated 4-Gate Go / No-Go Verdict across EVERY config (both ALL and ALT-ONLY ETH+SOL)
    passing_configs: list[str] = []
    verdict_candidates = []
    for lbl, tdf, alt_df, _, _ in qualified:
        for u_lbl, sub_df in (("ALL", tdf), ("ETH+SOL", alt_df)):
            ev = evaluate_gonogo_gates(sub_df)
            tag = f"{lbl} [{u_lbl}]"
            if ev["passed_all"]:
                passing_configs.append(tag)
            verdict_candidates.append((tag, ev))

    # Show top 8 closest/best candidates (prioritizing passing, then Trades >= 150, then Net PF)
    verdict_candidates.sort(
        key=lambda x: (
            x[1]["passed_all"],
            x[1]["gate1_trades_ge_150"],
            x[1]["metrics"]["Net PF"],
            x[1]["metrics"]["Exp (R)"],
        ),
        reverse=True,
    )
    verdict_rows = []
    for tag, ev in verdict_candidates[:8]:
        mm = ev["metrics"]
        verdict_rows.append(
            {
                "Config [Universe]": tag,
                "Trades (>=150)": f"{mm['Trades']} {'PASS' if ev['gate1_trades_ge_150'] else 'FAIL'}",
                "Net PF (>=1.25)": f"{mm['Net PF']} {'PASS' if ev['gate2_net_pf_ge_1_25'] else 'FAIL'}",
                "Pos Yrs (>=3/4 & 25/26)": f"{ev['positive_years']}/4 {'PASS' if ev['gate3_pos_3of4_yrs_recent'] else 'FAIL'}",
                "Max DD (<=30%)": f"{mm['Max DD %']}% {'PASS' if ev['gate4_max_dd_le_30'] else 'FAIL'}",
                "Verdict": "GO" if ev["passed_all"] else "NO-GO",
            }
        )

    report_path = data_cfg.reports_dir / "backtest_v3_gonogo.md"
    write_v3_gonogo_report(
        report_path=report_path,
        regime_df=regime_df,
        master_df=master_df,
        be_ab_df=be_ab_df,
        universe_split_df=universe_split_df,
        per_symbol_df=per_symbol_df,
        yearly_tables=yearly_tables,
        verdict_rows=verdict_rows,
        passing_configs=passing_configs,
        total_chop_trades=total_chop_trades,
    )

    print("\n=== AUTOMATED 4-GATE GO / NO-GO SCORECARD (TOP 8 CANDIDATES) ===")
    print(df_to_markdown_table(pd.DataFrame(verdict_rows)))
    if passing_configs:
        print(f"\n>>> VERDICT: GO — {len(passing_configs)} config(s) passed all 4 gates!")
    else:
        print("\n>>> VERDICT: NO-GO — RETIRE 9 EMA + VWAP STRATEGY")
    print(f"[Done] Saved v3 Go/No-Go report to: {report_path}")
    return {"report_path": str(report_path), "passing_configs": passing_configs, "total_chop_trades": total_chop_trades}


def main() -> int:
    execute_v3_gonogo()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
