"""
CLI Runner for v2 5m vs. 15m Hard-CHOP + Decoupled Entry + 3 Exit Profile Benchmark.
Usage:
    .venv/bin/python -m experiments.ema9_vwap_5m.run_backtest_v2
"""
from __future__ import annotations

import argparse
from typing import Any

import pandas as pd

from .config import DataConfig
from .data_loader import load_all_symbols
from .metrics import df_to_markdown_table
from .v2_backtest import run_v2_symbol_backtest, v2_trades_to_df
from .v2_config import V2BacktestConfig, V2RegimeConfig, V2StrategyConfig
from .v2_metrics import compute_v2_metrics, compute_v2_regime_distribution, write_v2_markdown_report
from .v2_regime import REGIME_CHOP, REGIME_DOWNTREND, REGIME_UPTREND, compute_v2_indicators_and_regime
from .v2_resampler import build_execution_frame_with_htf
from .v2_strategy import generate_v2_signals


def execute_v2_benchmark(
    data_cfg: DataConfig = DataConfig(),
    regime_cfg: V2RegimeConfig = V2RegimeConfig(),
) -> dict[str, Any]:
    raw_5m, _ = load_all_symbols(cfg=data_cfg, force_refresh=False)

    # Precompute 5m and 15m execution frames with zero-lookahead 1H HTF & 15m trail references
    frames_by_tf: dict[int, dict[str, pd.DataFrame]] = {5: {}, 15: {}}
    base_sc = V2StrategyConfig()
    for tf_min in (5, 15):
        for sym, df5 in raw_5m.items():
            exec_df = build_execution_frame_with_htf(df5, exec_minutes=tf_min, regime_cfg=regime_cfg)
            frames_by_tf[tf_min][sym] = compute_v2_indicators_and_regime(exec_df, regime_cfg=regime_cfg, strat_cfg=base_sc)

    reg_5m_sym, reg_5m_yr = compute_v2_regime_distribution("5m", frames_by_tf[5])
    reg_15m_sym, reg_15m_yr = compute_v2_regime_distribution("15m", frames_by_tf[15])
    regime_sym_df = pd.concat([reg_5m_sym, reg_15m_sym], ignore_index=True)
    regime_yr_df = pd.concat([reg_5m_yr, reg_15m_yr], ignore_index=True)

    print("\n=== v2 VWAP-BAND + 1H HTF + ER(20) REGIME DISTRIBUTION ===")
    print(df_to_markdown_table(regime_sym_df))

    data_cfg.reports_dir.mkdir(parents=True, exist_ok=True)
    main_rows: list[dict[str, Any]] = []
    mfe_rows: list[dict[str, Any]] = []
    reset_rows: list[dict[str, Any]] = []
    run_dfs: dict[str, pd.DataFrame] = {}
    total_chop_trades = 0

    def _run_config(tf_min: int, setup: str, exit_profile: str, hold_reset: bool) -> tuple[str, pd.DataFrame, dict[str, Any]]:
        nonlocal total_chop_trades
        s_cfg = V2StrategyConfig(setup=setup)
        b_cfg = V2BacktestConfig(exit_profile=exit_profile, hold_across_reset=hold_reset)
        all_tr = []
        skip_tight = 0
        for sym in data_cfg.symbols:
            sig_df = generate_v2_signals(frames_by_tf[tf_min][sym], strat_cfg=s_cfg, regime_cfg=regime_cfg, hold_across_reset=hold_reset)
            tr_list, st = run_v2_symbol_backtest(sig_df, symbol=sym, setup_name=setup, bt_cfg=b_cfg)
            all_tr.extend(tr_list)
            skip_tight += st["skipped_tight_sl"]
        tdf = v2_trades_to_df(all_tr)
        m = compute_v2_metrics(tdf)
        assert m["CHOP Trades"] == 0, f"HARD CHOP VIOLATION: {m['CHOP Trades']} CHOP trades in {tf_min}m {setup} {exit_profile}"
        total_chop_trades += m["CHOP Trades"]
        m["Tight SL Skipped"] = skip_tight

        setup_short = "Setup A (Pullback)" if setup == "setup_a_pullback" else "Setup B (Breakout)"
        reset_tag = "HoldReset" if hold_reset else "Flatten2355"
        label = f"{tf_min}m | {setup_short} | {exit_profile} | {reset_tag}"
        slug = f"{tf_min}m_{setup}_{exit_profile}_{'hold' if hold_reset else 'flat'}"
        tdf.to_csv(data_cfg.reports_dir / f"v2_trades_{slug}.csv", index=False)
        run_dfs[label] = tdf
        return label, tdf, m

    # 1. Core 5m vs 15m x Setup A/B x 3 Exit Profiles (flatten at 23:55 UTC)
    for tf_min in (5, 15):
        for setup in ("setup_a_pullback", "setup_b_breakout"):
            for exit_prof in ("fixed_3r", "partial_vwap_runner", "chandelier_runner"):
                label, _, m = _run_config(tf_min, setup, exit_prof, hold_reset=False)
                main_rows.append(
                    {
                        "TF": f"{tf_min}m",
                        "Setup": "A: Pullback" if setup == "setup_a_pullback" else "B: Breakout",
                        "Exit Profile": exit_prof,
                        "Trades": m["Trades"],
                        "CHOP": m["CHOP Trades"],
                        "WR %": m["Win Rate %"],
                        "Gross PF": m["Gross PF"],
                        "Net PF": m["Net PF"],
                        "Exp (R)": m["Exp (R)"],
                        "Net Ret %": m["Net Ret %"],
                        "Max DD %": m["Max DD %"],
                        "Avg Win (R)": m["Avg Win (R)"],
                        "Avg Loss (R)": m["Avg Loss (R)"],
                        "Avg SL %": m["Avg SL %"],
                        "Fee % 1R": m["Fee % of 1R"],
                        "Med Hold": m["Med Hold (m)"],
                        "Streak": m["Worst Streak"],
                    }
                )
                mfe_rows.append(
                    {
                        "Configuration": f"{tf_min}m | {'A: Pullback' if setup == 'setup_a_pullback' else 'B: Breakout'} | {exit_prof}",
                        "Trades": m["Trades"],
                        "MFE Med (R)": m["MFE Med (R)"],
                        "MFE P75 (R)": m["MFE P75 (R)"],
                        "MAE Med (R)": m["MAE Med (R)"],
                        "MAE P75 (R)": m["MAE P75 (R)"],
                        "Avg Win (R)": m["Avg Win (R)"],
                        "Gross PF": m["Gross PF"],
                        "Net PF": m["Net PF"],
                        "Tight SL Skipped": m["Tight SL Skipped"],
                    }
                )

    # 2. Session Reset Hold A/B (`hold_across_reset=False` vs `True`) on Runner Exits
    for tf_min in (5, 15):
        for setup in ("setup_a_pullback", "setup_b_breakout"):
            for exit_prof in ("partial_vwap_runner", "chandelier_runner"):
                for hold_flag in (False, True):
                    label, _, m = _run_config(tf_min, setup, exit_prof, hold_reset=hold_flag)
                    reset_rows.append(
                        {
                            "TF": f"{tf_min}m",
                            "Setup": "A: Pullback" if setup == "setup_a_pullback" else "B: Breakout",
                            "Exit Profile": exit_prof,
                            "Across 00:00 UTC": "HOLD" if hold_flag else "FLATTEN 23:55",
                            "Trades": m["Trades"],
                            "WR %": m["Win Rate %"],
                            "Gross PF": m["Gross PF"],
                            "Net PF": m["Net PF"],
                            "Exp (R)": m["Exp (R)"],
                            "Net Ret %": m["Net Ret %"],
                            "Max DD %": m["Max DD %"],
                            "Avg Win (R)": m["Avg Win (R)"],
                            "Med Hold": m["Med Hold (m)"],
                        }
                    )

    main_matrix_df = pd.DataFrame(main_rows)
    mfe_mae_df = pd.DataFrame(mfe_rows)
    reset_ab_df = pd.DataFrame(reset_rows)

    print("\n=== v2 GROSS vs. NET FEE DIAGNOSTIC MATRIX (5m vs. 15m) ===")
    print(df_to_markdown_table(main_matrix_df))

    # Pick top 4 configurations by Net PF (with >= 30 trades) for detailed per-symbol & yearly tables
    ranked = sorted(
        [(lbl, df_r, compute_v2_metrics(df_r)) for lbl, df_r in run_dfs.items()],
        key=lambda x: (x[2]["Trades"] >= 20, x[2]["Net PF"], x[2]["Exp (R)"]),
        reverse=True,
    )
    top_picks = ranked[:4]

    per_symbol_tables: dict[str, pd.DataFrame] = {}
    yearly_tables: dict[str, pd.DataFrame] = {}
    for lbl, tdf, _ in top_picks:
        s_rows = []
        for sym in list(data_cfg.symbols) + ["OVERALL"]:
            sub_sym = tdf if sym == "OVERALL" else tdf[tdf["symbol"] == sym]
            for reg in (REGIME_UPTREND, REGIME_DOWNTREND, REGIME_CHOP, "OVERALL"):
                sub = sub_sym if reg == "OVERALL" else sub_sym[sub_sym["entry_regime"] == reg]
                if reg == REGIME_CHOP:
                    assert len(sub) == 0
                ms = compute_v2_metrics(sub)
                s_rows.append(
                    {
                        "Symbol": sym,
                        "Regime": reg,
                        "Trades": ms["Trades"],
                        "WR %": ms["Win Rate %"],
                        "Gross PF": ms["Gross PF"],
                        "Net PF": ms["Net PF"],
                        "Exp (R)": ms["Exp (R)"],
                        "Net Ret %": ms["Net Ret %"],
                        "Max DD %": ms["Max DD %"],
                        "Avg Win (R)": ms["Avg Win (R)"],
                        "Avg Loss (R)": ms["Avg Loss (R)"],
                        "Avg SL %": ms["Avg SL %"],
                        "Fee % 1R": ms["Fee % of 1R"],
                        "MFE Med": ms["MFE Med (R)"],
                        "MAE Med": ms["MAE Med (R)"],
                    }
                )
        per_symbol_tables[lbl] = pd.DataFrame(s_rows)

        y_rows = []
        if not tdf.empty:
            for yr in sorted(tdf["entry_year"].unique().tolist()):
                sub_y = tdf[tdf["entry_year"] == yr]
                my = compute_v2_metrics(sub_y)
                y_rows.append(
                    {
                        "Year": int(yr),
                        "Trades": my["Trades"],
                        "CHOP": my["CHOP Trades"],
                        "WR %": my["Win Rate %"],
                        "Gross PF": my["Gross PF"],
                        "Net PF": my["Net PF"],
                        "Exp (R)": my["Exp (R)"],
                        "Net Ret %": my["Net Ret %"],
                        "Max DD %": my["Max DD %"],
                        "Avg Win (R)": my["Avg Win (R)"],
                        "Avg Loss (R)": my["Avg Loss (R)"],
                        "MFE Med": my["MFE Med (R)"],
                        "MAE Med": my["MAE Med (R)"],
                        "Streak": my["Worst Streak"],
                    }
                )
        yearly_tables[lbl] = pd.DataFrame(y_rows)

    bt_def = V2BacktestConfig()
    config_notes = {
        "Symbols & Data": "B-BTC_USDT, B-ETH_USDT, B-SOL_USDT (3-year cached CoinDCX 5m Parquet resampled causally to 15m & 1H)",
        "Hard-CHOP Rules": (
            f"First {regime_cfg.post_reset_skip_minutes}m post-00:00 UTC OR NEUTRAL_HTF OR |close-vwap| < {regime_cfg.balance_band_sigma}σ "
            f"OR |2h vwap_slope| < {regime_cfg.slope_min_pct*100:.2f}% OR 2h cross_count >= {regime_cfg.max_cross_count_2h} OR ER(20) < {regime_cfg.er_min}"
        ),
        "Decoupled Setups": "Setup A (Trend Pullback Continuation, body > 50% range) | Setup B (Fresh Expansion Breakout > ±0.5σ on >=1.5x SMA20 vol)",
        "Anti-Noise / Anti-Fee Guards": f"Min SL >= {bt_def.min_sl_dist_pct*100:.2f}%, Overextension <= {base_sc.overextension_atr_mult}x ATR(14), {bt_def.sl_cooldown_bars}-bar SL cooldown, Max {bt_def.max_trades_per_day} trades/symbol/day",
        "SL & Delayed BE": f"Initial SL = wider of {bt_def.sl_atr_mult}x ATR(14) or {bt_def.sl_swing_lookback}-bar swing beyond VWAP; Breakeven locked only at +{bt_def.delayed_be_r}R",
        "Exit Profiles": "fixed_3r (1:3 R:R) | partial_vwap_runner (35% @ 2R + 65% trailed by completed 15m 21 EMA/VWAP) | chandelier_runner (2.5x ATR14 trail after +1.5R)",
    }

    report_path = data_cfg.reports_dir / "backtest_v2_analysis.md"
    write_v2_markdown_report(
        report_path=report_path,
        regime_sym_df=regime_sym_df,
        regime_yr_df=regime_yr_df,
        main_matrix_df=main_matrix_df,
        reset_ab_df=reset_ab_df,
        mfe_mae_df=mfe_mae_df,
        per_symbol_tables=per_symbol_tables,
        yearly_tables=yearly_tables,
        total_chop_trades=total_chop_trades,
        config_notes=config_notes,
    )
    print(f"\n[Done] Full v2 benchmark report saved to: {report_path}")
    return {"report_path": str(report_path), "total_chop_trades": total_chop_trades}


def main() -> int:
    ap = argparse.ArgumentParser(description="Run isolated v2 5m vs 15m Pure 9 EMA + VWAP benchmark.")
    ap.add_argument("--slope-min", type=float, default=0.0008, help="Min 2h VWAP slope fraction (default: 0.0008 = 0.08%%).")
    ap.add_argument("--er-min", type=float, default=0.30, help="Min Kaufman ER(20) threshold (default: 0.30).")
    args = ap.parse_args()
    execute_v2_benchmark(regime_cfg=V2RegimeConfig(slope_min_pct=args.slope_min, er_min=args.er_min))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
