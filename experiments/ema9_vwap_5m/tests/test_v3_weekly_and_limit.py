"""Unit tests for v3 Monday 00:00 UTC Weekly VWAP reset, 4H zero-lookahead, pessimistic limit+SL, CHOP==0 & Go/No-Go gates."""
from __future__ import annotations

import numpy as np
import pandas as pd

from experiments.ema9_vwap_5m.v2_regime import REGIME_CHOP, REGIME_UPTREND
from experiments.ema9_vwap_5m.v3_backtest import run_v3_symbol_backtest, v3_trades_to_df
from experiments.ema9_vwap_5m.v3_config import V3BacktestConfig, V3RegimeConfig, V3StrategyConfig
from experiments.ema9_vwap_5m.v3_metrics import evaluate_gonogo_gates
from experiments.ema9_vwap_5m.v3_regime import compute_v3_indicators_and_regime
from experiments.ema9_vwap_5m.v3_resampler import build_v3_execution_frame, compute_anchored_vwap_and_std
from experiments.ema9_vwap_5m.v3_strategy import generate_v3_signals


def _make_5m_bars(start_utc: str, n: int, price_fn, vol: float = 100.0) -> pd.DataFrame:
    ts0 = int(pd.Timestamp(start_utc, tz="UTC").value // 10**6)
    rows = []
    for i in range(n):
        c = float(price_fn(i))
        rows.append(
            {
                "timestamp": ts0 + i * 300_000,
                "open": c * 0.9995,
                "high": c * 1.001,
                "low": c * 0.999,
                "close": c,
                "volume": float(vol),
            }
        )
    return pd.DataFrame(rows)


def test_monday_0000_utc_weekly_vwap_reset_and_midweek_continuity():
    """
    Start on Sunday 2025-06-08 23:00 UTC -> Monday 2025-06-09 00:00 UTC -> Tuesday 2025-06-10 00:00 UTC.
    Verify:
      - Weekly VWAP RESETS cleanly on Monday 00:00 UTC (`bars_since_reset == 0`, VWAP equals Monday bar 0 TP)
      - Weekly VWAP DOES NOT reset on Tuesday 00:00 UTC (`bars_since_reset == 24` on 1H bars)
    """
    ts0 = int(pd.Timestamp("2025-06-08 22:00:00", tz="UTC").value // 10**6)  # Sunday 22:00 UTC
    rows = []
    # 28 hourly bars: Sun 22:00, Sun 23:00, Mon 00:00..23:00 (24 bars), Tue 00:00, Tue 01:00
    for i in range(28):
        px = 100.0 if i < 2 else (200.0 if i == 2 else 210.0)
        rows.append(
            {
                "timestamp": ts0 + i * 3_600_000,
                "open": px,
                "high": px,
                "low": px,
                "close": px,
                "volume": 50.0,
            }
        )
    df_1h = pd.DataFrame(rows)
    vwap, _, _, bsr = compute_anchored_vwap_and_std(df_1h, anchor="weekly_vwap")

    # Sunday bars (i=0,1): VWAP = 100.0
    assert abs(vwap[0] - 100.0) < 1e-9 and abs(vwap[1] - 100.0) < 1e-9
    # Monday 00:00 UTC (i=2): MUST reset cleanly to 200.0!
    assert bsr[2] == 0 and abs(vwap[2] - 200.0) < 1e-9, f"Expected Monday reset to 200.0, got bsr={bsr[2]}, vwap={vwap[2]}"
    # Tuesday 00:00 UTC (i=26): MUST NOT reset (bsr == 24, VWAP still anchored to Monday 00:00 UTC)
    assert bsr[26] == 24, f"Weekly VWAP wrongly reset on Tuesday! bsr={bsr[26]}"
    expected_tue_vwap = (200.0 + 24 * 210.0) / 25.0
    assert abs(vwap[26] - expected_tue_vwap) < 1e-9


def test_zero_lookahead_4h_resampling_on_1h_execution():
    """
    Create 24 hours (288 x 5m bars) of steady uptrend.
    Mutate the final 5m bar of the 20:00-24:00 4H block (23:55 UTC).
    All 1H bars 20:00, 21:00, 22:00 (closing 21:00, 22:00, 23:00 — BEFORE 24:00 4H close)
    MUST have bitwise-identical `htf_vwap`, `htf_ema9`, `htf_trend`, and `regime`!
    """
    df_a = _make_5m_bars("2025-06-09 00:00:00", 288, lambda i: 100.0 * (1.0008 ** i))
    df_b = df_a.copy()
    df_b.loc[287, ["open", "high", "low", "close"]] = 5.0
    df_b.loc[287, "volume"] = 999999.0

    r_cfg = V3RegimeConfig(anchor="weekly_vwap")
    ex_a = compute_v3_indicators_and_regime(build_v3_execution_frame(df_a, exec_minutes=60, regime_cfg=r_cfg), regime_cfg=r_cfg)
    ex_b = compute_v3_indicators_and_regime(build_v3_execution_frame(df_b, exec_minutes=60, regime_cfg=r_cfg), regime_cfg=r_cfg)

    # 1H bars 0..22 (closing 01:00..23:00 UTC) MUST NOT see the 23:55 UTC mutation inside incomplete 20:00-24:00 4H bar!
    assert list(ex_a.loc[:22, "htf_trend"]) == list(ex_b.loc[:22, "htf_trend"])
    np.testing.assert_allclose(ex_a.loc[:22, "htf_vwap"].to_numpy(), ex_b.loc[:22, "htf_vwap"].to_numpy(), equal_nan=True, atol=1e-12)
    np.testing.assert_allclose(ex_a.loc[:22, "htf_ema9"].to_numpy(), ex_b.loc[:22, "htf_ema9"].to_numpy(), equal_nan=True, atol=1e-12)
    assert list(ex_a.loc[:22, "regime"]) == list(ex_b.loc[:22, "regime"])


def test_pessimistic_same_bar_limit_fill_and_sl_hit_is_guaranteed_loss():
    """
    On Setup A-Limit: if bar t+1 dips to fill the passive limit at 100.0 AND also dips through
    SL (98.0) AND spikes above 3R TP (106.0) on the SAME candle, pessimistic ordering MUST
    record an INITIAL_SL loss (never an optimistic TP win!).
    """
    ts0 = int(pd.Timestamp("2025-06-10 10:00:00", tz="UTC").value // 10**6)
    rows = []
    # bar 0: baseline, bar 1: LONG signal with limit_price=100.0, ATR=1.0 -> SL = min(100 - 1.5, min(98.5, 98.5)) = 98.5
    # bar 2: huge volatile bar: open=101.0, low=97.0 (fills limit 100.0 AND breaches SL 98.5!), high=110.0 (above 3R TP 104.5!)
    spec = [
        (99.5, 100.0, 99.0, 99.8, 0, np.nan),
        (99.8, 101.2, 99.7, 101.0, 1, 100.0),  # Signal bar -> resting limit @ 100.0, SL = 98.5 (1.5% >= 0.80%)
        (101.0, 110.0, 97.0, 108.0, 0, np.nan), # Touches limit 100.0, SL 98.5, AND TP 104.5 on same bar!
        (108.0, 109.0, 107.0, 108.5, 0, np.nan),
    ]
    for i, (o, h, l, c, sig, lpx) in enumerate(spec):
        ts_i = ts0 + i * 900_000
        dt_i = pd.Timestamp(ts_i, unit="ms", tz="UTC")
        rows.append(
            {
                "timestamp": ts_i,
                "close_ts": ts_i + 900_000,
                "utc_dt": dt_i,
                "utc_day": dt_i.floor("D"),
                "anchor_session": dt_i.floor("D"),
                "utc_minute": dt_i.hour * 60 + dt_i.minute,
                "utc_weekday": dt_i.weekday(),
                "exec_minutes": 15,
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": 500.0,
                "vwap": 98.5,
                "ema9": 100.0,
                "atr14": 1.0,
                "regime": REGIME_UPTREND,
                "signal_dir": sig,
                "limit_price": lpx,
                "htf_close_ts": ts_i + 900_000,
                "htf_close": c,
                "htf_ema9": 99.5,
            }
        )
    df = pd.DataFrame(rows)
    bt_cfg = V3BacktestConfig(
        exec_minutes=15,
        anchor="daily_vwap",
        entry_execution="passive_limit",
        friction_mode="maker_limit",
        exit_profile="fixed_3r",
    )
    trades, stats = run_v3_symbol_backtest(df, "B-ETH_USDT", "setup_a_limit", bt_cfg)
    assert len(trades) == 1
    assert stats["same_bar_limit_sl"] == 1
    assert trades[0].exit_reason == "INITIAL_SL", f"Expected pessimistic INITIAL_SL, got {trades[0].exit_reason}"
    assert trades[0].net_pnl_r < -1.0  # -1.0R minus maker entry + taker SL friction


def test_chop_zero_trades_strictly_enforced_v3():
    rng = np.random.default_rng(303)
    df5 = _make_5m_bars("2025-06-09 00:00:00", 300, lambda i: 100.0 + float(rng.normal(0.0, 0.12)))
    for anchor in ("daily_vwap", "weekly_vwap"):
        r_cfg = V3RegimeConfig(anchor=anchor)
        ex = compute_v3_indicators_and_regime(build_v3_execution_frame(df5, exec_minutes=15, regime_cfg=r_cfg), regime_cfg=r_cfg)
        assert (ex["regime"] == REGIME_CHOP).all()
        for setup in ("setup_b_unblocked", "setup_a_limit"):
            sig_df = generate_v3_signals(ex, strat_cfg=V3StrategyConfig(setup=setup), regime_cfg=r_cfg)
            assert int((sig_df["signal_dir"] != 0).sum()) == 0
            # Inject fake CHOP signal -> simulator MUST still reject it
            sig_df.loc[40, "signal_dir"] = 1
            sig_df.loc[40, "limit_price"] = 100.0
            tr, st = run_v3_symbol_backtest(
                sig_df,
                "B-BTC_USDT",
                setup,
                V3BacktestConfig(
                    exec_minutes=15,
                    anchor=anchor,
                    entry_execution="passive_limit" if setup == "setup_a_limit" else "market_next_open",
                ),
            )
            assert len(tr) == 0 and st["skipped_chop"] == 1


def test_automated_gonogo_gate_evaluator():
    # Empty or losing df -> NO-GO
    empty_ev = evaluate_gonogo_gates(v3_trades_to_df([]))
    assert empty_ev["passed_all"] is False

    # Synthetic strong strategy: 200 trades across 4 years (50/yr, 2023-2026), alternating +2.8R win / -1R loss -> PF=2.8, DD=1%
    rows = []
    for i in range(200):
        yr = 2023 + (i // 50)
        is_win = (i % 2 == 0)
        r = 2.8 if is_win else -1.0
        rows.append(
            {
                "symbol": "B-SOL_USDT",
                "entry_regime": REGIME_UPTREND,
                "exit_ts": 1700000000000 + i * 3600_000,
                "entry_year": yr,
                "gross_pnl_r": r + 0.08,
                "net_pnl_r": r,
                "fee_impact_r": 0.08,
                "acct_ret_pct": r,
                "net_ret_1x_pct": r * 1.5,
                "risk_pct": 1.5,
                "mfe_r": 3.0 if is_win else 0.4,
                "mae_r": 0.3 if is_win else 1.0,
                "hold_minutes": 180.0,
            }
        )
    pass_ev = evaluate_gonogo_gates(pd.DataFrame(rows))
    assert pass_ev["passed_all"] is True
    assert pass_ev["gate1_trades_ge_150"] and pass_ev["gate2_net_pf_ge_1_25"] and pass_ev["gate3_pos_3of4_yrs_recent"] and pass_ev["gate4_max_dd_le_30"]

    # If 2025 & 2026 are both negative, Gate 3 must fail
    decayed = pd.DataFrame(rows)
    decayed.loc[decayed["entry_year"].isin([2025, 2026]), ["net_pnl_r", "acct_ret_pct"]] = -1.0
    fail_ev = evaluate_gonogo_gates(decayed)
    assert fail_ev["gate3_pos_3of4_yrs_recent"] is False
    assert fail_ev["passed_all"] is False
