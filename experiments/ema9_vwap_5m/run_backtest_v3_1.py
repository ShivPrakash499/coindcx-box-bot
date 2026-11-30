"""
Isolated v3.1 Bug-Fix & Final Go / No-Go CLI Benchmark (15m & 1H, Offline Parquet).

Fixes audited v3 bugs without curve-fit filters:
  1. Weekly VWAP slope inertia -> Weekly VWAP direction + causal 24h rolling VWAP magnitude
  2. 4H HTF strict monotonicity & 00-12 UTC daily blackout -> net 3-bar slope + 24h rolling 4H VWAP for Daily
  3. Setup B ER(20) breakout paradox -> ER(8) + fresh breakout bar outside ±0.5σ (0 structural-CHOP trades)
  4. Forced reset flattening removed by default + htf_ema9_trail vs htf_ema21_trail + CoinDCX 18% GST check

Usage:
  .venv/bin/python -u -m experiments.ema9_vwap_5m.run_backtest_v3_1
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .config import DataConfig
from .data_loader import load_all_symbols
from .metrics import df_to_markdown_table
from .v2_metrics import compute_v2_metrics
from .v2_regime import REGIME_CHOP, REGIME_DOWNTREND, REGIME_UPTREND
from .v2_resampler import HTF_NEUTRAL
from .v3_backtest import run_v3_symbol_backtest, v3_trades_to_df
from .v3_config import (
    GST_MAKER_FEE_PER_SIDE,
    GST_TAKER_FEE_PER_SIDE,
    V3BacktestConfig,
    V3RegimeConfig,
    V3StrategyConfig,
)
from .v3_metrics import compute_v3_regime_table, evaluate_gonogo_gates, write_v3_1_gonogo_report
from .v3_regime import compute_v3_indicators_and_regime
from .v3_resampler import build_v3_execution_frame
from .v3_strategy import generate_v3_signals

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
UTC_BUCKETS = [(0, 4, "00-03 UTC"), (4, 8, "04-07 UTC"), (8, 12, "08-11 UTC"), (12, 16, "12-15 UTC"), (16, 20, "16-19 UTC"), (20, 24, "20-23 UTC")]


def _audit_structural_invariants(
    trades_df: pd.DataFrame,
    sig_frames_by_sym: dict[str, pd.DataFrame],
    audit_acc: dict[str, int],
) -> None:
    """
    Strictly verifies 0 trades were signaled inside CHOP, ±0.5σ balance zone,
    NEUTRAL_HTF, whipsaw (cross >= 2), or post-reset warmup (< 2 bars).
    """
    if trades_df.empty:
        return
    chop_n = int((trades_df["entry_regime"] == REGIME_CHOP).sum())
    audit_acc["chop_trades"] += chop_n
    assert chop_n == 0, f"HARD CHOP VIOLATION: {chop_n} CHOP trades"

    # Cross-check exact signal bar (bar immediately preceding entry_ts, or up to 2 bars back for passive limit)
    for sym, grp in trades_df.groupby("symbol"):
        sdf = sig_frames_by_sym[sym]
        ts_arr = sdf["timestamp"].to_numpy(dtype=np.int64)
        idx_map = {int(t): idx for idx, t in enumerate(ts_arr)}
        sig_arr = sdf["signal_dir"].to_numpy(dtype=np.int8)
        bsr_arr = sdf["bars_since_reset"].to_numpy(dtype=np.int32)
        htf_arr = sdf["htf_trend"].to_numpy()
        cross_arr = sdf["vwap_cross_count"].to_numpy(dtype=np.int32)
        in_bal_arr = np.abs(sdf["close"].to_numpy(dtype=np.float64) - sdf["vwap"].to_numpy(dtype=np.float64)) < (
            0.50 * sdf["vwap_std"].to_numpy(dtype=np.float64) - 1e-12
        )

        for e_ts in grp["entry_ts"].to_numpy(dtype=np.int64):
            e_idx = idx_map[int(e_ts)]
            # Signal originated 1 bar prior (market) or 1..2 bars prior (passive limit)
            s_idx = e_idx - 1
            if s_idx >= 0 and sig_arr[s_idx] == 0 and e_idx - 2 >= 0 and sig_arr[e_idx - 2] != 0:
                s_idx = e_idx - 2
            assert s_idx >= 0 and sig_arr[s_idx] != 0, f"Could not trace signal bar for {sym} entry_ts={e_ts}"
            if bsr_arr[s_idx] < 2:
                audit_acc["warmup_trades"] += 1
            if htf_arr[s_idx] == HTF_NEUTRAL:
                audit_acc["neutral_htf_trades"] += 1
            if in_bal_arr[s_idx]:
                audit_acc["balance_zone_trades"] += 1
            if cross_arr[s_idx] >= 2:
                audit_acc["whipsaw_trades"] += 1

    for k, v in audit_acc.items():
        assert v == 0, f"STRUCTURAL INVARIANT VIOLATION: {k}={v}"


def _build_before_after_diagnostics(
    raw_5m: dict[str, pd.DataFrame],
    frames_v31: dict[tuple[int, str], dict[str, pd.DataFrame]],
    symbols: tuple[str, ...],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    # Build legacy v3 frames for exact Before vs. After comparison on 1H Weekly & 1H Daily
    r_leg_wk = V3RegimeConfig(
        anchor="weekly_vwap",
        use_rvwap24h_weekly_slope=False,
        htf_strict_monotonic=True,
        htf_use_rvwap24h_for_daily_4h=False,
        use_breakout_er8=False,
    )
    r_leg_dy = V3RegimeConfig(
        anchor="daily_vwap",
        use_rvwap24h_weekly_slope=False,
        htf_strict_monotonic=True,
        htf_use_rvwap24h_for_daily_4h=False,
        use_breakout_er8=False,
    )
    r_fix_wk = V3RegimeConfig(anchor="weekly_vwap")
    r_fix_dy = V3RegimeConfig(anchor="daily_vwap")

    leg_1h_wk = {s: compute_v3_indicators_and_regime(build_v3_execution_frame(raw_5m[s], 60, r_leg_wk), r_leg_wk) for s in symbols}
    leg_1h_dy = {s: compute_v3_indicators_and_regime(build_v3_execution_frame(raw_5m[s], 60, r_leg_dy), r_leg_dy) for s in symbols}
    fix_1h_wk = frames_v31[(60, "weekly_vwap")]
    fix_1h_dy = frames_v31[(60, "daily_vwap")]

    # Run 1H / Weekly / B-Unblocked / htf_ema9_trail Before vs After
    s_b = V3StrategyConfig(setup="setup_b_unblocked")
    bt_leg_wk = V3BacktestConfig(exec_minutes=60, anchor="weekly_vwap", entry_execution="market_next_open", friction_mode="taker_rt", exit_profile="htf_ema9_trail", flatten_at_reset=True)
    bt_fix_wk = V3BacktestConfig(exec_minutes=60, anchor="weekly_vwap", entry_execution="market_next_open", friction_mode="taker_rt", exit_profile="htf_ema9_trail", flatten_at_reset=False)

    tr_leg_list, tr_fix_list = [], []
    for s in symbols:
        tl, _ = run_v3_symbol_backtest(generate_v3_signals(leg_1h_wk[s], s_b, r_leg_wk), s, "setup_b_unblocked", bt_leg_wk)
        tf, _ = run_v3_symbol_backtest(generate_v3_signals(fix_1h_wk[s], s_b, r_fix_wk), s, "setup_b_unblocked", bt_fix_wk)
        tr_leg_list.extend(tl)
        tr_fix_list.extend(tf)
    tdf_leg_wk = v3_trades_to_df(tr_leg_list)
    tdf_fix_wk = v3_trades_to_df(tr_fix_list)

    leg_wd_counts = pd.to_datetime(tdf_leg_wk["entry_ts"], unit="ms", utc=True).dt.day_of_week.value_counts().to_dict() if not tdf_leg_wk.empty else {}
    fix_wd_counts = pd.to_datetime(tdf_fix_wk["entry_ts"], unit="ms", utc=True).dt.day_of_week.value_counts().to_dict() if not tdf_fix_wk.empty else {}

    comb_leg_wk = pd.concat(list(leg_1h_wk.values()), ignore_index=True)
    comb_fix_wk = pd.concat(list(fix_1h_wk.values()), ignore_index=True)

    wd_rows = []
    for wd_i, wd_name in enumerate(WEEKDAY_NAMES):
        sub_l = comb_leg_wk[comb_leg_wk["utc_weekday"] == wd_i]
        sub_f = comb_fix_wk[comb_fix_wk["utc_weekday"] == wd_i]
        l_tr_pct = 100.0 * (sub_l["regime"] != REGIME_CHOP).mean() if len(sub_l) else 0.0
        f_tr_pct = 100.0 * (sub_f["regime"] != REGIME_CHOP).mean() if len(sub_f) else 0.0
        f_tr_b_pct = 100.0 * (sub_f["regime_breakout"] != REGIME_CHOP).mean() if len(sub_f) else 0.0
        wd_rows.append(
            {
                "Weekday": wd_name,
                "v3 Trend % (Buggy)": round(l_tr_pct, 2),
                "v3.1 Trend % (ER20)": round(f_tr_pct, 2),
                "v3.1 Breakout % (ER8)": round(f_tr_b_pct, 2),
                "v3 B-Unblocked Trades": int(leg_wd_counts.get(wd_i, 0)),
                "v3.1 B-Unblocked Trades": int(fix_wd_counts.get(wd_i, 0)),
            }
        )
    weekday_diag_df = pd.DataFrame(wd_rows)

    # 1b. UTC Hour Distribution on 1H / Daily (proving 00-12 UTC blackout is gone)
    comb_leg_dy = pd.concat(list(leg_1h_dy.values()), ignore_index=True)
    comb_fix_dy = pd.concat(list(fix_1h_dy.values()), ignore_index=True)
    leg_hrs = comb_leg_dy["utc_minute"].to_numpy(dtype=np.int32) // 60
    fix_hrs = comb_fix_dy["utc_minute"].to_numpy(dtype=np.int32) // 60

    hr_rows = []
    for h0, h1, hlbl in UTC_BUCKETS:
        ml = (leg_hrs >= h0) & (leg_hrs < h1)
        mf = (fix_hrs >= h0) & (fix_hrs < h1)
        sl = comb_leg_dy[ml]
        sf = comb_fix_dy[mf]
        hr_rows.append(
            {
                "UTC Window": hlbl,
                "v3 Non-Neutral HTF %": round(100.0 * (sl["htf_trend"] != HTF_NEUTRAL).mean(), 2) if len(sl) else 0.0,
                "v3.1 Non-Neutral HTF %": round(100.0 * (sf["htf_trend"] != HTF_NEUTRAL).mean(), 2) if len(sf) else 0.0,
                "v3 Trend %": round(100.0 * (sl["regime"] != REGIME_CHOP).mean(), 2) if len(sl) else 0.0,
                "v3.1 Trend % (ER20)": round(100.0 * (sf["regime"] != REGIME_CHOP).mean(), 2) if len(sf) else 0.0,
                "v3.1 Breakout % (ER8)": round(100.0 * (sf["regime_breakout"] != REGIME_CHOP).mean(), 2) if len(sf) else 0.0,
            }
        )
    utc_hour_diag_df = pd.DataFrame(hr_rows)

    # 1c. Reset Flattening A/B (`flatten_at_reset=False` vs `True`) on 1H Weekly & 1H Daily
    fl_rows = []
    for anchor, r_cfg, fr_map in (("weekly_vwap", r_fix_wk, fix_1h_wk), ("daily_vwap", r_fix_dy, fix_1h_dy)):
        for exit_prof in ("fixed_3r", "htf_ema9_trail", "htf_ema21_trail"):
            for fl_flag in (False, True):
                bt = V3BacktestConfig(
                    exec_minutes=60,
                    anchor=anchor,
                    entry_execution="market_next_open",
                    friction_mode="taker_rt",
                    exit_profile=exit_prof,
                    flatten_at_reset=fl_flag,
                )
                tr = []
                for s in symbols:
                    tl, _ = run_v3_symbol_backtest(generate_v3_signals(fr_map[s], s_b, r_cfg), s, "setup_b_unblocked", bt)
                    tr.extend(tl)
                tdf = v3_trades_to_df(tr)
                m = compute_v2_metrics(tdf)
                fl_exits = int((tdf["exit_reason"] == "ANCHOR_RESET_FLATTEN").sum()) if not tdf.empty else 0
                fl_rows.append(
                    {
                        "TF / Anchor": f"1H / {'Weekly' if anchor == 'weekly_vwap' else 'Daily'}",
                        "Exit": exit_prof,
                        "Flatten at Reset": "False (v3.1)" if not fl_flag else "True (Legacy)",
                        "Trades": m["Trades"],
                        "Reset Exits": fl_exits,
                        "WR %": m["Win Rate %"],
                        "Gross PF": m["Gross PF"],
                        "Net PF": m["Net PF"],
                        "Avg Win (R)": m["Avg Win (R)"],
                        "Net Ret %": m["Net Ret %"],
                        "Max DD %": m["Max DD %"],
                    }
                )
    flatten_ab_df = pd.DataFrame(fl_rows)
    return weekday_diag_df, utc_hour_diag_df, flatten_ab_df


def execute_v3_1_gonogo() -> dict[str, Any]:
    data_cfg = DataConfig()
    raw_5m, _ = load_all_symbols(cfg=data_cfg, force_refresh=False)

    # Build v3.1 causal frames for 15m (1H HTF) & 1H (4H HTF) x Daily / Weekly VWAP
    frames: dict[tuple[int, str], dict[str, pd.DataFrame]] = {}
    for tf_min in (15, 60):
        for anchor in ("daily_vwap", "weekly_vwap"):
            r_cfg = V3RegimeConfig(anchor=anchor)
            frames[(tf_min, anchor)] = {
                sym: compute_v3_indicators_and_regime(
                    build_v3_execution_frame(raw_5m[sym], exec_minutes=tf_min, regime_cfg=r_cfg),
                    regime_cfg=r_cfg,
                )
                for sym in data_cfg.symbols
            }

    weekday_diag_df, utc_hour_diag_df, flatten_ab_df = _build_before_after_diagnostics(raw_5m, frames, data_cfg.symbols)
    regime_df = compute_v3_regime_table(frames)

    print("\n=== 1a. MON-SUN WEEKDAY DIAGNOSTIC (1H / WEEKLY / B-UNBLOCKED) ===")
    print(df_to_markdown_table(weekday_diag_df))
    print("\n=== 1b. UTC HOUR DIAGNOSTIC (1H / DAILY — 00-12 UTC BLACKOUT FIX) ===")
    print(df_to_markdown_table(utc_hour_diag_df))
    print("\n=== 1c. FLATTEN AT RESET A/B (1H / B-UNBLOCKED) ===")
    print(df_to_markdown_table(flatten_ab_df))

    structural_audit = {
        "chop_trades": 0,
        "balance_zone_trades": 0,
        "neutral_htf_trades": 0,
        "whipsaw_trades": 0,
        "warmup_trades": 0,
    }

    # Cache signal frames per (tf_min, anchor, setup) so GST re-runs are instantaneous
    sig_cache: dict[tuple[int, str, str], dict[str, pd.DataFrame]] = {}
    for tf_min in (15, 60):
        for anchor in ("daily_vwap", "weekly_vwap"):
            r_cfg = V3RegimeConfig(anchor=anchor)
            for setup in ("setup_b_unblocked", "setup_a_limit"):
                s_cfg = V3StrategyConfig(setup=setup)
                sig_cache[(tf_min, anchor, setup)] = {
                    sym: generate_v3_signals(frames[(tf_min, anchor)][sym], strat_cfg=s_cfg, regime_cfg=r_cfg)
                    for sym in data_cfg.symbols
                }

    def _run_cfg(
        tf_min: int,
        anchor: str,
        setup: str,
        friction_mode: str,
        exit_profile: str,
        be_r: float | None = None,
        gst_adjusted: bool = False,
        audit: bool = True,
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        entry_exec = "passive_limit" if setup == "setup_a_limit" else "market_next_open"
        b_cfg = V3BacktestConfig(
            exec_minutes=tf_min,
            anchor=anchor,
            entry_execution=entry_exec,
            friction_mode=friction_mode,
            taker_fee_per_side=GST_TAKER_FEE_PER_SIDE if gst_adjusted else 0.0005,
            maker_fee_per_side=GST_MAKER_FEE_PER_SIDE if gst_adjusted else 0.0002,
            be_trigger_r=be_r,
            exit_profile=exit_profile,
            flatten_at_reset=False,
        )
        sig_by_sym = sig_cache[(tf_min, anchor, setup)]
        tr_all = []
        for sym in data_cfg.symbols:
            tr_list, _ = run_v3_symbol_backtest(sig_by_sym[sym], symbol=sym, setup_name=setup, bt_cfg=b_cfg)
            tr_all.extend(tr_list)
        tdf = v3_trades_to_df(tr_all)
        if audit:
            _audit_structural_invariants(tdf, sig_by_sym, structural_audit)
        return tdf, compute_v2_metrics(tdf)

    setup_friction_pairs = [
        ("setup_b_unblocked", "taker_rt"),
        ("setup_a_limit", "maker_limit"),
        ("setup_a_limit", "taker_rt"),
    ]
    exits_v31 = ("fixed_3r", "fixed_4r", "htf_ema9_trail", "htf_ema21_trail")

    master_rows: list[dict[str, Any]] = []
    # Store config spec + std_df + gst_df for scorecard & top-3 analysis
    all_runs: dict[str, tuple[tuple[int, str, str, str, str, float | None], pd.DataFrame, pd.DataFrame]] = {}

    for tf_min in (15, 60):
        for anchor in ("daily_vwap", "weekly_vwap"):
            for setup, fric in setup_friction_pairs:
                for exit_prof in exits_v31:
                    tdf_std, m = _run_cfg(tf_min, anchor, setup, fric, exit_prof, be_r=None, gst_adjusted=False, audit=True)
                    tdf_gst, _ = _run_cfg(tf_min, anchor, setup, fric, exit_prof, be_r=None, gst_adjusted=True, audit=False)
                    tf_lbl = "15m" if tf_min == 15 else "1H"
                    anc_lbl = "Daily" if anchor == "daily_vwap" else "Weekly"
                    set_lbl = "B-Unblocked" if setup == "setup_b_unblocked" else f"A-Limit({'Maker' if fric == 'maker_limit' else 'Taker'})"
                    lbl = f"{tf_lbl} / {anc_lbl} / {set_lbl} / {exit_prof}"
                    all_runs[lbl] = ((tf_min, anchor, setup, fric, exit_prof, None), tdf_std, tdf_gst)
                    master_rows.append(
                        {
                            "TF": tf_lbl,
                            "Anchor": anc_lbl,
                            "Setup": set_lbl,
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
                            "Streak": m["Worst Streak"],
                        }
                    )

    master_df = pd.DataFrame(master_rows)
    print("\n=== v3.1 MASTER MATRIX (flatten_at_reset=False, No-BE PRIMARY) ===")
    print(df_to_markdown_table(master_df))

    # Automated 4-Gate Scorecard across EVERY config (ALL + ETH+SOL, checking BOTH Standard & 18% GST)
    passing_std: list[str] = []
    passing_gst: list[str] = []
    candidates: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for lbl, (_, tdf_std, tdf_gst) in all_runs.items():
        for u_lbl, sub_std, sub_gst in (
            ("ALL", tdf_std, tdf_gst),
            (
                "ETH+SOL",
                tdf_std[tdf_std["symbol"].isin(["B-ETH_USDT", "B-SOL_USDT"])],
                tdf_gst[tdf_gst["symbol"].isin(["B-ETH_USDT", "B-SOL_USDT"])],
            ),
        ):
            ev_std = evaluate_gonogo_gates(sub_std)
            ev_gst = evaluate_gonogo_gates(sub_gst)
            tag = f"{lbl} [{u_lbl}]"
            if ev_std["passed_all"]:
                passing_std.append(tag)
            if ev_gst["passed_all"]:
                passing_gst.append(tag)
            candidates.append((tag, ev_std, ev_gst))

    candidates.sort(
        key=lambda x: (
            x[2]["passed_all"],
            x[1]["passed_all"],
            x[1]["gate1_trades_ge_150"],
            x[2]["metrics"]["Net PF"],
            x[2]["metrics"]["Exp (R)"],
        ),
        reverse=True,
    )
    verdict_rows = []
    for tag, ev_s, ev_g in candidates[:10]:
        ms = ev_s["metrics"]
        mg = ev_g["metrics"]
        verdict_rows.append(
            {
                "Config [Universe]": tag,
                "Trades (>=150)": f"{ms['Trades']} {'PASS' if ev_s['gate1_trades_ge_150'] else 'FAIL'}",
                "Std Net PF": f"{ms['Net PF']} {'PASS' if ev_s['gate2_net_pf_ge_1_25'] else 'FAIL'}",
                "GST Net PF (>=1.25)": f"{mg['Net PF']} {'PASS' if ev_g['gate2_net_pf_ge_1_25'] else 'FAIL'}",
                "Pos Yrs (GST)": f"{ev_g['positive_years']}/4 {'PASS' if ev_g['gate3_pos_3of4_yrs_recent'] else 'FAIL'}",
                "Max DD (GST)": f"{mg['Max DD %']}% {'PASS' if ev_g['gate4_max_dd_le_30'] else 'FAIL'}",
                "Verdict": "GO" if ev_g["passed_all"] else "NO-GO",
            }
        )

    # Top 3 Qualified Configs (>= 150 trades preferred, else >= 100) for GST table, Per-Symbol & Yearly tables
    all_items = [(lbl, tdf_std, tdf_gst, compute_v2_metrics(tdf_std), compute_v2_metrics(tdf_gst)) for lbl, (_, tdf_std, tdf_gst) in all_runs.items()]
    qual_150 = [x for x in all_items if x[3]["Trades"] >= 150]
    qual_150.sort(key=lambda x: (x[4]["Net PF"], x[4]["Exp (R)"]), reverse=True)
    qual_100 = [x for x in all_items if x[3]["Trades"] >= 100]
    qual_100.sort(key=lambda x: (x[4]["Net PF"], x[4]["Exp (R)"]), reverse=True)
    top3 = qual_150[:3] if len(qual_150) >= 3 else qual_100[:3]

    # GST comparison table (Top 5 qualified configs across ALL & ETH+SOL)
    top5_gst = qual_150[:5] if len(qual_150) >= 5 else qual_100[:5]
    gst_rows = []
    for lbl, tdf_std, tdf_gst, ms, mg in top5_gst:
        alt_std = tdf_std[tdf_std["symbol"].isin(["B-ETH_USDT", "B-SOL_USDT"])]
        alt_gst = tdf_gst[tdf_gst["symbol"].isin(["B-ETH_USDT", "B-SOL_USDT"])]
        for u_lbl, sub_s, sub_g in (("ALL", tdf_std, tdf_gst), ("ETH+SOL", alt_std, alt_gst)):
            evs = evaluate_gonogo_gates(sub_s)
            evg = evaluate_gonogo_gates(sub_g)
            gst_rows.append(
                {
                    "Configuration": lbl,
                    "Universe": u_lbl,
                    "Trades": evs["metrics"]["Trades"],
                    "Gross PF": evs["metrics"]["Gross PF"],
                    "Std Net PF": evs["metrics"]["Net PF"],
                    "GST Net PF": evg["metrics"]["Net PF"],
                    "GST Net Ret %": evg["metrics"]["Net Ret %"],
                    "GST Max DD %": evg["metrics"]["Max DD %"],
                    "GST Fee % 1R": evg["metrics"]["Fee % of 1R"],
                    "GST 4-Gate": "GO" if evg["passed_all"] else "NO-GO",
                }
            )
    gst_top_df = pd.DataFrame(gst_rows)

    # Per-symbol breakdown (Top 3 qualified configs, standard + GST Net PF)
    sym_rows = []
    for lbl, tdf_std, tdf_gst, _, _ in top3:
        for sym in data_cfg.symbols:
            sm_s = compute_v2_metrics(tdf_std[tdf_std["symbol"] == sym])
            sm_g = compute_v2_metrics(tdf_gst[tdf_gst["symbol"] == sym])
            sym_rows.append(
                {
                    "Configuration": lbl,
                    "Symbol": sym,
                    "Trades": sm_s["Trades"],
                    "WR %": sm_s["Win Rate %"],
                    "Gross PF": sm_s["Gross PF"],
                    "Std Net PF": sm_s["Net PF"],
                    "GST Net PF": sm_g["Net PF"],
                    "GST Net Ret %": sm_g["Net Ret %"],
                    "GST Max DD %": sm_g["Max DD %"],
                    "Avg SL %": sm_s["Avg SL %"],
                }
            )
    per_symbol_df = pd.DataFrame(sym_rows)

    # Year-by-year consistency (Top 3 qualified configs, GST-adjusted + Standard) + Save CSVs
    yearly_tables: dict[str, pd.DataFrame] = {}
    for rank_i, (lbl, tdf_std, tdf_gst, _, _) in enumerate(top3, start=1):
        tdf_gst.to_csv(data_cfg.reports_dir / f"v3_1_top{rank_i}_gst_trades.csv", index=False)
        y_rows = []
        for yr in sorted(tdf_std["entry_year"].unique().tolist()):
            ys = compute_v2_metrics(tdf_std[tdf_std["entry_year"] == yr])
            yg = compute_v2_metrics(tdf_gst[tdf_gst["entry_year"] == yr])
            yg_alt = compute_v2_metrics(tdf_gst[(tdf_gst["entry_year"] == yr) & (tdf_gst["symbol"].isin(["B-ETH_USDT", "B-SOL_USDT"]))])
            y_rows.append(
                {
                    "Year": str(int(yr)),
                    "ALL Trades": str(int(ys["Trades"])),
                    "ALL Gross PF": ys["Gross PF"],
                    "ALL Std Net PF": ys["Net PF"],
                    "ALL GST Net PF": yg["Net PF"],
                    "ALL GST Ret %": yg["Net Ret %"],
                    "ALL GST DD %": yg["Max DD %"],
                    "ETH+SOL Trades": str(int(yg_alt["Trades"])),
                    "ETH+SOL GST PF": yg_alt["Net PF"],
                    "ETH+SOL GST Ret %": yg_alt["Net Ret %"],
                }
            )
        yearly_tables[f"#{rank_i}: {lbl}"] = pd.DataFrame(y_rows)

    report_path = data_cfg.reports_dir / "backtest_v3_1_gonogo.md"
    write_v3_1_gonogo_report(
        report_path=report_path,
        weekday_diag_df=weekday_diag_df,
        utc_hour_diag_df=utc_hour_diag_df,
        flatten_ab_df=flatten_ab_df,
        regime_df=regime_df,
        master_df=master_df,
        gst_top_df=gst_top_df,
        per_symbol_df=per_symbol_df,
        yearly_tables=yearly_tables,
        verdict_rows=verdict_rows,
        passing_std_configs=passing_std,
        passing_gst_configs=passing_gst,
        structural_audit=structural_audit,
    )

    print("\n=== v3.1 AUTOMATED 4-GATE SCORECARD (TOP 10 CANDIDATES — STD & 18% GST) ===")
    print(df_to_markdown_table(pd.DataFrame(verdict_rows)))
    if passing_gst:
        print(f"\n>>> FINAL VERDICT: GO — {len(passing_gst)} config(s) passed all 4 gates including 18% GST!")
    else:
        print("\n>>> FINAL VERDICT: FINAL NO-GO — RETIRE 9 EMA + VWAP STRATEGY")
    print(f"[Done] Saved v3.1 Go/No-Go report to: {report_path}")
    return {
        "report_path": str(report_path),
        "passing_std": passing_std,
        "passing_gst": passing_gst,
        "structural_audit": structural_audit,
    }


def main() -> int:
    execute_v3_1_gonogo()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
