"""Unit tests for v2 HTF zero-lookahead resampling, Hard-CHOP blocking, SL floor, Gross vs Net & MFE/MAE."""
from __future__ import annotations

import numpy as np
import pandas as pd

from experiments.ema9_vwap_5m.v2_backtest import run_v2_symbol_backtest
from experiments.ema9_vwap_5m.v2_config import V2BacktestConfig, V2RegimeConfig, V2StrategyConfig
from experiments.ema9_vwap_5m.v2_regime import (
    REGIME_CHOP,
    REGIME_DOWNTREND,
    REGIME_UPTREND,
    compute_v2_indicators_and_regime,
)
from experiments.ema9_vwap_5m.v2_resampler import HTF_BULL, build_execution_frame_with_htf
from experiments.ema9_vwap_5m.v2_strategy import generate_v2_signals


def _make_5m_series(start_utc: str, closes: list[float], vol: float = 100.0) -> pd.DataFrame:
    ts0 = int(pd.Timestamp(start_utc, tz="UTC").value // 10**6)
    recs = []
    for i, c in enumerate(closes):
        recs.append(
            {
                "timestamp": ts0 + i * 300_000,
                "open": float(c * 0.9995),
                "high": float(c * 1.0010),
                "low": float(c * 0.9990),
                "close": float(c),
                "volume": float(vol),
            }
        )
    return pd.DataFrame(recs)


def test_zero_lookahead_1h_resampled_vwap_never_uses_incomplete_bar():
    """
    Create 6 hours (72 x 5m bars) of steady uptrend.
    Then violently crash the LAST 5m bar of hour 5 (05:55 UTC, idx=71).
    Bars 05:00..05:50 (idx=60..70) MUST still see ONLY completed 1H bar 04:00-05:00,
    so their `htf_1h_trend`, `htf_1h_vwap`, and `regime` MUST be bitwise identical!
    """
    closes = [100.0 * (1.0015 ** i) for i in range(72)]
    df_a = _make_5m_series("2025-06-01 00:00:00", closes)
    df_b = df_a.copy()
    # Violently crash the final bar of hour 5 (05:55 UTC -> index 71)
    df_b.loc[71, ["open", "high", "low", "close"]] = 10.0
    df_b.loc[71, "volume"] = 999999.0

    ex_a = compute_v2_indicators_and_regime(build_execution_frame_with_htf(df_a, exec_minutes=5))
    ex_b = compute_v2_indicators_and_regime(build_execution_frame_with_htf(df_b, exec_minutes=5))

    # Bars 0..70 (through 05:50 UTC) must NOT know about the 05:55 UTC crash in the incomplete 05:00-06:00 1H bar!
    assert list(ex_a.loc[:70, "htf_1h_trend"]) == list(ex_b.loc[:70, "htf_1h_trend"])
    np.testing.assert_allclose(
        ex_a.loc[:70, "htf_1h_vwap"].to_numpy(),
        ex_b.loc[:70, "htf_1h_vwap"].to_numpy(),
        equal_nan=True,
        atol=1e-12,
    )
    assert list(ex_a.loc[:70, "regime"]) == list(ex_b.loc[:70, "regime"])
    # Meanwhile bar 70 (05:50 UTC) IS in BULL_HTF from completed 00:00..05:00 1H bars
    assert ex_a.loc[70, "htf_1h_trend"] == HTF_BULL


def test_chop_regime_blocks_100_percent_of_entries():
    """Verify CHOP bars yield strictly 0 signals and 0 executed trades across Setup A & Setup B."""
    rng = np.random.default_rng(99)
    # Sideways noisy chop around 100.0 for 100 bars
    closes = [100.0 + float(rng.normal(0.0, 0.15)) for _ in range(100)]
    df5 = _make_5m_series("2025-06-02 00:00:00", closes)
    ex = compute_v2_indicators_and_regime(build_execution_frame_with_htf(df5, exec_minutes=5))
    assert (ex["regime"] == REGIME_CHOP).all()

    for setup in ("setup_a_pullback", "setup_b_breakout"):
        sig_df = generate_v2_signals(ex, strat_cfg=V2StrategyConfig(setup=setup))
        assert int((sig_df["signal_dir"] != 0).sum()) == 0
        trades, _ = run_v2_symbol_backtest(sig_df, "B-BTC_USDT", setup)
        assert len(trades) == 0

    # Even if a malicious caller injects signal_dir=1 on a CHOP bar, simulator MUST still block it!
    malicious = ex.copy()
    malicious.loc[40, "signal_dir"] = 1
    trades_m, stats_m = run_v2_symbol_backtest(malicious, "B-BTC_USDT", "setup_a_pullback")
    assert len(trades_m) == 0 and stats_m["skipped_chop"] == 1


def test_minimum_stop_distance_floor_rejects_tight_sl():
    """Any trade whose initial stop distance is < 0.60% MUST be rejected."""
    ts0 = int(pd.Timestamp("2025-06-03 10:00:00", tz="UTC").value // 10**6)
    bars = []
    for i in range(6):
        ts_i = ts0 + i * 300_000
        dt_i = pd.Timestamp(ts_i, unit="ms", tz="UTC")
        bars.append(
            {
                "timestamp": ts_i,
                "close_ts": ts_i + 300_000,
                "utc_dt": dt_i,
                "utc_session": dt_i.floor("D"),
                "utc_minute": dt_i.hour * 60 + dt_i.minute,
                "bars_since_reset": 120 + i,
                "exec_minutes": 5,
                "open": 100.0,
                "high": 100.1,
                "low": 99.9,   # 10-bar low = 99.9 -> only 0.1% below entry!
                "close": 100.0,
                "volume": 500.0,
                "vwap": 99.9,
                "ema9": 100.0,
                "atr14": 0.10, # 1.5 * ATR = 0.15 -> SL = 99.85 (0.15% < 0.60% floor!)
                "regime": REGIME_UPTREND,
                "signal_dir": 1 if i == 1 else 0,
                "m15_close_ts": ts_i + 300_000,
                "m15_close": 100.0,
                "m15_ema21": 99.9,
                "m15_vwap": 99.9,
            }
        )
    df = pd.DataFrame(bars)
    trades, stats = run_v2_symbol_backtest(df, "B-BTC_USDT", "setup_a_pullback", V2BacktestConfig(min_sl_dist_pct=0.0060))
    assert len(trades) == 0 and stats["skipped_tight_sl"] == 1


def test_gross_vs_net_pnl_and_mfe_mae_exact_accounting():
    """
    Verifies exact Gross vs Net PnL, Fee Impact (% of 1R), delayed +1.5R BE,
    and exact MFE / MAE (in R) across `fixed_3r`, `partial_vwap_runner`, and `chandelier_runner`.
    """
    ts0 = int(pd.Timestamp("2025-06-04 10:00:00", tz="UTC").value // 10**6)
    # Entry on bar 2 open = 100.0; ATR(14) on signal bar 1 = 1.0 -> 1.5*ATR SL = 98.5 (struct low = 99.0 -> SL = 98.5, R = 1.50 = 1.5%)
    # +1.5R BE trigger = 102.25; +2R TP1 = 103.0; +3R fixed TP = 104.5
    spec = [
        # (o, h, l, c, sig, m15_c, m15_e21, m15_vwap)
        (99.5, 99.8, 99.0, 99.6, 0, 99.6, 99.2, 99.1),   # bar 0
        (99.6, 100.2, 99.5, 100.0, 1, 100.0, 99.3, 99.2), # bar 1 SIGNAL
        (100.0, 101.0, 99.25, 100.8, 0, 100.8, 99.6, 99.4), # bar 2 ENTRY @ 100.0; low=99.25 -> MAE = 0.75/1.5 = 0.50R!
        (100.8, 103.3, 100.5, 103.0, 0, 103.0, 100.5, 100.0), # bar 3 hits +1.5R (102.25) & +2R TP1 (103.0)! MFE = 3.3/1.5 = 2.20R
        (103.0, 105.25, 102.8, 105.0, 0, 105.0, 102.0, 101.0), # bar 4 hits +3R (104.5)! High=105.25 -> MFE = 5.25/1.5 = 3.50R
        (105.0, 105.1, 101.5, 101.6, 0, 101.6, 102.2, 101.8), # bar 5 closes < 15m EMA21 (102.2) -> queues 15m trail exit
        (101.5, 101.8, 101.0, 101.2, 0, 101.2, 102.0, 101.8), # bar 6 runner exits at open 101.5
    ]
    rows = []
    for i, (o, h, l, c, sig, m15c, m15e, m15v) in enumerate(spec):
        ts_i = ts0 + i * 900_000  # 15m bars so every bar is a newly completed 15m candle
        dt_i = pd.Timestamp(ts_i, unit="ms", tz="UTC")
        rows.append(
            {
                "timestamp": ts_i,
                "close_ts": ts_i + 900_000,
                "utc_dt": dt_i,
                "utc_session": dt_i.floor("D"),
                "utc_minute": dt_i.hour * 60 + dt_i.minute,
                "bars_since_reset": 40 + i,
                "exec_minutes": 15,
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": 500.0,
                "vwap": 99.2,
                "ema9": 99.8,
                "atr14": 1.0,
                "regime": REGIME_UPTREND,
                "signal_dir": sig,
                "m15_close_ts": ts_i + 900_000,
                "m15_close": m15c,
                "m15_ema21": m15e,
                "m15_vwap": m15v,
            }
        )
    df = pd.DataFrame(rows)

    # 1. Fixed 3R: Gross PnL MUST be exact +3.0R; MAE = 0.50R; MFE = 3.50R; Net < Gross by exact fee+slip
    tr_3r, _ = run_v2_symbol_backtest(df, "B-ETH_USDT", "setup_a_pullback", V2BacktestConfig(exit_profile="fixed_3r"))
    assert len(tr_3r) == 1
    t = tr_3r[0]
    assert t.exit_reason == "FIXED_3R_TP"
    assert abs(t.gross_pnl_r - 3.0) < 1e-4
    assert t.net_pnl_r < t.gross_pnl_r and t.fee_impact_r > 0.05
    assert abs(t.mae_r - 0.50) < 1e-4
    assert abs(t.mfe_r - 3.50) < 1e-4

    # 2. Partial VWAP Runner: 35% @ +2R (103.0 -> +3.0%) + 65% @ 101.5 (+1.5% = +1.0R) -> Gross = 0.35*2 + 0.65*1 = +1.35R!
    tr_pr, _ = run_v2_symbol_backtest(df, "B-ETH_USDT", "setup_a_pullback", V2BacktestConfig(exit_profile="partial_vwap_runner"))
    assert len(tr_pr) == 1
    assert tr_pr[0].tp1_hit is True and tr_pr[0].exit_reason == "TRAIL_15M_EMA21_VWAP"
    assert abs(tr_pr[0].gross_pnl_r - 1.35) < 1e-4

    # 3. Chandelier Runner: best_fav_px on bar 4 = 105.25 -> 2.5*ATR(1.0) stop = 102.75 -> hit on bar 5 (low 101.5)!
    #    Gross PnL = (102.75 - 100.0) / 1.50 = +1.8333R!
    tr_ch, _ = run_v2_symbol_backtest(df, "B-ETH_USDT", "setup_a_pullback", V2BacktestConfig(exit_profile="chandelier_runner"))
    assert len(tr_ch) == 1
    assert tr_ch[0].exit_reason == "CHANDELIER_TRAIL_SL"
    assert abs(tr_ch[0].gross_pnl_r - (2.75 / 1.5)) < 1e-3


def test_cooldown_and_daily_cap_enforcement():
    """Verify 6-bar cooldown after SL and max 2 trades/symbol/UTC day."""
    ts0 = int(pd.Timestamp("2025-06-05 08:00:00", tz="UTC").value // 10**6)
    rows = []
    for i in range(30):
        ts_i = ts0 + i * 300_000
        dt_i = pd.Timestamp(ts_i, unit="ms", tz="UTC")
        # Trigger quick SL hits on bar 2 (after sig 1), bar 4 (should be blocked by 6-bar cooldown!),
        # bar 11 (2nd trade after cooldown), bar 20 (3rd trade -> blocked by max 2/day!)
        is_sig = i in (1, 3, 10, 19)
        low_i = 98.0 if i in (2, 11, 20) else 99.6
        rows.append(
            {
                "timestamp": ts_i,
                "close_ts": ts_i + 300_000,
                "utc_dt": dt_i,
                "utc_session": dt_i.floor("D"),
                "utc_minute": dt_i.hour * 60 + dt_i.minute,
                "bars_since_reset": 96 + i,
                "exec_minutes": 5,
                "open": 100.0,
                "high": 100.2,
                "low": low_i,
                "close": 100.0,
                "volume": 500.0,
                "vwap": 99.0,
                "ema9": 100.0,
                "atr14": 1.0,
                "regime": REGIME_UPTREND,
                "signal_dir": 1 if is_sig else 0,
                "m15_close_ts": ts_i + 300_000,
                "m15_close": 100.0,
                "m15_ema21": 99.5,
                "m15_vwap": 99.0,
            }
        )
    df = pd.DataFrame(rows)
    trades, stats = run_v2_symbol_backtest(
        df, "B-SOL_USDT", "setup_a_pullback", V2BacktestConfig(sl_cooldown_bars=6, max_trades_per_day=2)
    )
    assert len(trades) == 2
    assert stats["skipped_cooldown"] == 1
    assert stats["skipped_daily_cap"] == 1
