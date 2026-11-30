"""
CLI Runner for the isolated 3-year 5m Pure 9 EMA + Session VWAP Crossover backtest.
Usage:
    .venv/bin/python -m experiments.ema9_vwap_5m.run_backtest
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from typing import Any

import pandas as pd

from .backtest import run_symbol_backtest, trades_to_dataframe
from .config import BacktestConfig, DataConfig, RegimeConfig, StrategyConfig
from .data_loader import load_all_symbols
from .indicators import compute_indicators
from .metrics import (
    build_segmented_table,
    build_yearly_table,
    compute_regime_distribution,
    compute_trade_metrics,
    df_to_markdown_table,
    write_markdown_report,
)
from .regime import classify_vwap_regime
from .strategy import generate_signals


def execute_experiment(
    data_cfg: DataConfig = DataConfig(),
    regime_cfg: RegimeConfig = RegimeConfig(),
    force_refresh: bool = False,
) -> dict[str, Any]:
    raw_datasets, metadata = load_all_symbols(cfg=data_cfg, force_refresh=force_refresh)

    # Precompute indicators & default VWAP-only regime once per symbol
    enriched: dict[str, pd.DataFrame] = {}
    base_strat_cfg = StrategyConfig()
    for sym, df in raw_datasets.items():
        ind_df = compute_indicators(df, cfg=base_strat_cfg)
        enriched[sym] = classify_vwap_regime(ind_df, cfg=regime_cfg)

    regime_sym_df, regime_yr_df = compute_regime_distribution(enriched)
    print("\n=== VWAP-ONLY REGIME DISTRIBUTION (BY SYMBOL) ===")
    print(df_to_markdown_table(regime_sym_df))

    # A/B Control Matrix:
    #   Mode 1 (Unfiltered Baseline) x ema9_trail & vwap_trail
    #   Mode 2 (VWAP-Filtered Breakout) x ema9_trail & vwap_trail
    #   Mode 2 (VWAP-Filtered Pullback Retest) x ema9_trail & vwap_trail
    run_specs = [
        (
            "mode1_unfiltered_ema9_trail",
            "Mode 1: Unfiltered Baseline | ema9_trail",
            StrategyConfig(enable_filters=False, entry_mode="breakout"),
            BacktestConfig(trail_mode="ema9_trail"),
        ),
        (
            "mode1_unfiltered_vwap_trail",
            "Mode 1: Unfiltered Baseline | vwap_trail",
            StrategyConfig(enable_filters=False, entry_mode="breakout"),
            BacktestConfig(trail_mode="vwap_trail"),
        ),
        (
            "mode2_filtered_breakout_ema9_trail",
            "Mode 2: VWAP-Filtered (Breakout) | ema9_trail",
            StrategyConfig(enable_filters=True, entry_mode="breakout"),
            BacktestConfig(trail_mode="ema9_trail"),
        ),
        (
            "mode2_filtered_breakout_vwap_trail",
            "Mode 2: VWAP-Filtered (Breakout) | vwap_trail",
            StrategyConfig(enable_filters=True, entry_mode="breakout"),
            BacktestConfig(trail_mode="vwap_trail"),
        ),
        (
            "mode2_filtered_pullback_ema9_trail",
            "Mode 2: VWAP-Filtered (Pullback Retest) | ema9_trail",
            StrategyConfig(enable_filters=True, entry_mode="pullback_retest"),
            BacktestConfig(trail_mode="ema9_trail"),
        ),
        (
            "mode2_filtered_pullback_vwap_trail",
            "Mode 2: VWAP-Filtered (Pullback Retest) | vwap_trail",
            StrategyConfig(enable_filters=True, entry_mode="pullback_retest"),
            BacktestConfig(trail_mode="vwap_trail"),
        ),
    ]

    data_cfg.reports_dir.mkdir(parents=True, exist_ok=True)
    run_summaries: list[dict[str, Any]] = []
    segmented_tables: dict[str, pd.DataFrame] = {}
    yearly_tables: dict[str, pd.DataFrame] = {}

    for slug, label, s_cfg, b_cfg in run_specs:
        all_trades = []
        for sym in data_cfg.symbols:
            sig_df = generate_signals(enriched[sym], cfg=s_cfg)
            sym_trades = run_symbol_backtest(sig_df, symbol=sym, cfg=b_cfg)
            all_trades.extend(sym_trades)

        tdf = trades_to_dataframe(all_trades)
        csv_path = data_cfg.reports_dir / f"trades_{slug}.csv"
        tdf.to_csv(csv_path, index=False)

        overall_m = compute_trade_metrics(tdf)
        run_summaries.append({"Configuration": label, **overall_m})
        segmented_tables[label] = build_segmented_table(tdf, symbols=data_cfg.symbols)
        yearly_tables[label] = build_yearly_table(tdf)

    # Sensitivity sweep on VWAP slope threshold (10 / 15 / 25 bps) for Mode 2 Breakout
    sens_rows = []
    for bps in (10.0, 15.0, 25.0):
        r_cfg_s = replace(regime_cfg, slope_threshold_bps=bps)
        for trail in ("ema9_trail", "vwap_trail"):
            s_trades = []
            for sym in data_cfg.symbols:
                reg_s = classify_vwap_regime(enriched[sym], cfg=r_cfg_s)
                sig_s = generate_signals(reg_s, cfg=StrategyConfig(enable_filters=True, entry_mode="breakout"))
                s_trades.extend(run_symbol_backtest(sig_s, symbol=sym, cfg=BacktestConfig(trail_mode=trail)))
            tdf_s = trades_to_dataframe(s_trades)
            m_s = compute_trade_metrics(tdf_s)
            sens_rows.append({"Slope Threshold (bps)": bps, "Trail Mode": trail, **m_s})
    sensitivity_df = pd.DataFrame(sens_rows)

    print("\n=== EXECUTIVE A/B COMPARISON (OVERALL ACROSS BTC, ETH, SOL) ===")
    print(df_to_markdown_table(pd.DataFrame(run_summaries)))

    bt_default = BacktestConfig()
    config_notes = {
        "Symbols": ", ".join(data_cfg.symbols),
        "Interval & Window": f"{data_cfg.interval} (~{data_cfg.years} years)",
        "VWAP Reset": "00:00:00 UTC daily (hard position flatten at 23:55 UTC)",
        "Regime Window & Slope Threshold": f"{regime_cfg.window} bars (60m), slope > {regime_cfg.slope_threshold_bps} bps, alignment >= {int(regime_cfg.alignment_min * 100)}%, whipsaw >= {regime_cfg.whipsaw_max} -> CHOP",
        "No-Trade Filters (Mode 2)": f"Block CHOP, skip first {base_strat_cfg.skip_reset_bars} bars post-reset, overextension > {base_strat_cfg.overextension_atr_mult}x ATR(14)",
        "Risk & Exits": f"SL = VWAP / {bt_default.sl_swing_lookback}-bar swing +/- {bt_default.sl_atr_buffer}x ATR(14); 50% TP1 @ 1:{bt_default.partial_tp_r:g} R + BE lock; 1% risk/trade (capped {bt_default.max_leverage:g}x)",
        "Friction": f"{bt_default.fee_pct_per_side * 100:.2f}% fee + {bt_default.slippage_pct_per_side * 100:.2f}% slippage per side ({(bt_default.fee_pct_per_side + bt_default.slippage_pct_per_side) * 200:.2f}% round-trip)",
    }

    report_path = data_cfg.reports_dir / "backtest_analysis.md"
    write_markdown_report(
        report_path=report_path,
        metadata=metadata,
        regime_sym_df=regime_sym_df,
        regime_yr_df=regime_yr_df,
        run_summaries=run_summaries,
        segmented_tables=segmented_tables,
        yearly_tables=yearly_tables,
        sensitivity_df=sensitivity_df,
        config_notes=config_notes,
    )
    print(f"\n[Done] Full report saved to: {report_path}")
    return {
        "report_path": str(report_path),
        "run_summaries": run_summaries,
        "metadata": metadata,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Run isolated 3-year 5m Pure 9 EMA + Session VWAP backtest.")
    ap.add_argument("--force-refresh", action="store_true", help="Re-download 5m candles instead of using cached Parquet.")
    ap.add_argument("--years", type=int, default=3, help="Number of historical years to fetch (default: 3).")
    ap.add_argument("--slope-bps", type=float, default=15.0, help="VWAP slope threshold in bps (default: 15.0).")
    args = ap.parse_args()

    execute_experiment(
        data_cfg=DataConfig(years=args.years),
        regime_cfg=RegimeConfig(slope_threshold_bps=args.slope_bps),
        force_refresh=args.force_refresh,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
