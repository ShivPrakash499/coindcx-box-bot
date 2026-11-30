"""Unit tests for next-bar-open execution, 50% TP1 + BE move, trailing SL modes, and 23:55 UTC flatten."""
from __future__ import annotations

import numpy as np
import pandas as pd

from experiments.ema9_vwap_5m.backtest import run_symbol_backtest
from experiments.ema9_vwap_5m.config import BacktestConfig, StrategyConfig
from experiments.ema9_vwap_5m.indicators import compute_indicators
from experiments.ema9_vwap_5m.regime import REGIME_UPTREND, classify_vwap_regime
from experiments.ema9_vwap_5m.strategy import generate_signals


def _make_df(start_utc: str, bars: list[dict]) -> pd.DataFrame:
    ts0 = int(pd.Timestamp(start_utc, tz="UTC").value // 10**6)
    recs = []
    for i, b in enumerate(bars):
        recs.append(
            {
                "timestamp": ts0 + i * 300_000,
                "utc_dt": pd.Timestamp(ts0 + i * 300_000, unit="ms", tz="UTC"),
                "utc_minute": int((pd.Timestamp(ts0 + i * 300_000, unit="ms", tz="UTC").hour * 60)
                                  + pd.Timestamp(ts0 + i * 300_000, unit="ms", tz="UTC").minute),
                "bars_since_reset": i,
                "open": float(b["o"]),
                "high": float(b["h"]),
                "low": float(b["l"]),
                "close": float(b["c"]),
                "volume": float(b.get("v", 100.0)),
                "vwap": float(b["vwap"]),
                "ema9": float(b["ema9"]),
                "atr14": float(b.get("atr14", 1.0)),
                "regime": b.get("regime", REGIME_UPTREND),
                "signal_dir": int(b.get("sig", 0)),
            }
        )
    return pd.DataFrame(recs)


def test_partial_tp1_breakeven_move_and_exact_pnl_accounting():
    """
    Verifies:
      - Signal on bar 1 close -> enters on bar 2 OPEN (100.0)
      - Initial SL = min(vwap=99.0, 5-bar low=98.5) - 0.5*ATR(1.0) = 98.0 (Risk = 2.0 -> 2%)
      - TP1 = 100.0 + 2 * 2.0 = 104.0 (50% booked)
      - Runner SL moves to Breakeven (100.0) and stops out on bar 4 -> net PnL = ~+1.0R (before zero fees)
    """
    bars = [
        {"o": 99.0, "h": 99.5, "l": 98.5, "c": 99.0, "vwap": 99.0, "ema9": 98.8, "sig": 0},
        {"o": 99.0, "h": 100.2, "l": 99.0, "c": 100.0, "vwap": 99.0, "ema9": 99.5, "sig": 1},  # Signal close!
        {"o": 100.0, "h": 101.0, "l": 99.5, "c": 100.8, "vwap": 99.2, "ema9": 100.0, "sig": 0}, # Entry @ 100.0
        {"o": 100.8, "h": 104.5, "l": 100.5, "c": 103.5, "vwap": 99.5, "ema9": 102.0, "sig": 0}, # Hits TP1 @ 104.0 -> BE lock!
        {"o": 103.5, "h": 103.6, "l": 99.8, "c": 100.1, "vwap": 99.5, "ema9": 101.0, "sig": 0},  # Hits BE SL @ 100.0!
        {"o": 100.1, "h": 101.0, "l": 100.0, "c": 100.5, "vwap": 99.5, "ema9": 100.8, "sig": 0},
    ]
    df = _make_df("2025-04-01 10:00:00", bars)

    # Zero-friction exact math verification first
    bt_zero = BacktestConfig(fee_pct_per_side=0.0, slippage_pct_per_side=0.0, trail_mode="vwap_trail")
    trades = run_symbol_backtest(df, "B-BTC_USDT", bt_zero)
    assert len(trades) == 1
    tr = trades[0]
    assert tr.entry_price == 100.0
    assert abs(tr.initial_sl - 98.0) < 1e-6
    assert abs(tr.tp1_price - 104.0) < 1e-6
    assert tr.tp1_hit is True
    assert tr.exit_reason == "BE_SL_AFTER_TP1"
    # 50% at +4% (+2R) + 50% at 0% (0R) = +2.0% raw 1x = +1.0R exact!
    assert abs(tr.net_ret_1x_pct - 2.0) < 1e-6
    assert abs(tr.net_pnl_r - 1.0) < 1e-6

    # Now verify realistic fee + slippage strictly reduces net PnL
    bt_real = BacktestConfig(fee_pct_per_side=0.0005, slippage_pct_per_side=0.0002, trail_mode="vwap_trail")
    trades_real = run_symbol_backtest(df, "B-BTC_USDT", bt_real)
    assert len(trades_real) == 1
    assert trades_real[0].net_pnl_r < tr.net_pnl_r
    assert trades_real[0].net_pnl_r > 0.85


def test_ema9_trail_two_consecutive_closes_vs_vwap_trail():
    """
    Tests that:
      - `ema9_trail` exits runner at next bar open after 2 consecutive closes < ema9.
      - `vwap_trail` stays in through those 2 closes < ema9 and exits only after a close < vwap.
    """
    bars = [
        {"o": 99.0, "h": 99.5, "l": 98.5, "c": 99.0, "vwap": 99.0, "ema9": 98.8, "sig": 0},
        {"o": 99.0, "h": 100.2, "l": 99.0, "c": 100.0, "vwap": 99.0, "ema9": 99.5, "sig": 1},  # Signal
        {"o": 100.0, "h": 105.0, "l": 99.8, "c": 104.5, "vwap": 100.5, "ema9": 103.5, "sig": 0}, # Entry @ 100, TP1 @ 104 hit!
        {"o": 104.5, "h": 104.6, "l": 102.5, "c": 102.8, "vwap": 101.0, "ema9": 103.2, "sig": 0}, # Close 1 < ema9 (still > vwap)
        {"o": 102.8, "h": 103.0, "l": 102.0, "c": 102.2, "vwap": 101.0, "ema9": 102.8, "sig": 0}, # Close 2 < ema9 -> ema9_trail exits next open!
        {"o": 102.0, "h": 102.5, "l": 100.8, "c": 100.9, "vwap": 101.0, "ema9": 102.2, "sig": 0}, # Close < vwap -> vwap_trail exits next open!
        {"o": 101.2, "h": 101.5, "l": 100.8, "c": 101.0, "vwap": 101.0, "ema9": 101.8, "sig": 0},
    ]
    df = _make_df("2025-04-02 10:00:00", bars)

    t_ema9 = run_symbol_backtest(df, "B-ETH_USDT", BacktestConfig(fee_pct_per_side=0.0, slippage_pct_per_side=0.0, trail_mode="ema9_trail"))
    t_vwap = run_symbol_backtest(df, "B-ETH_USDT", BacktestConfig(fee_pct_per_side=0.0, slippage_pct_per_side=0.0, trail_mode="vwap_trail"))

    assert len(t_ema9) == 1 and t_ema9[0].exit_reason == "TRAIL_EMA9_2_CLOSES"
    assert t_ema9[0].exit_price_runner == 102.0  # Bar 5 open
    assert len(t_vwap) == 1 and t_vwap[0].exit_reason == "TRAIL_VWAP_CLOSE"
    assert t_vwap[0].exit_price_runner == 101.2  # Bar 6 open


def test_hard_flatten_at_2355_utc():
    bars = [
        {"o": 99.0, "h": 99.5, "l": 98.5, "c": 99.0, "vwap": 99.0, "ema9": 98.8, "sig": 0},     # 23:40
        {"o": 99.0, "h": 100.2, "l": 99.0, "c": 100.0, "vwap": 99.0, "ema9": 99.5, "sig": 1},   # 23:45 signal
        {"o": 100.0, "h": 101.2, "l": 99.8, "c": 101.0, "vwap": 99.2, "ema9": 100.2, "sig": 0}, # 23:50 entry @ 100
        {"o": 101.0, "h": 102.0, "l": 100.8, "c": 101.8, "vwap": 99.4, "ema9": 100.8, "sig": 0}, # 23:55 HARD FLATTEN!
        {"o": 101.8, "h": 105.0, "l": 101.5, "c": 104.5, "vwap": 103.0, "ema9": 102.0, "sig": 0}, # 00:00 next day
    ]
    df = _make_df("2025-04-03 23:40:00", bars)
    trades = run_symbol_backtest(df, "B-SOL_USDT", BacktestConfig(fee_pct_per_side=0.0, slippage_pct_per_side=0.0))
    assert len(trades) == 1
    assert trades[0].exit_reason == "HARD_EXIT_2355_UTC"
    assert trades[0].exit_price_runner == 101.8


def test_zero_lookahead_strategy_signals():
    rng = np.random.default_rng(123)
    ts0 = int(pd.Timestamp("2025-05-01 00:00:00", tz="UTC").value // 10**6)
    n = 150
    prices = 100.0 + np.cumsum(rng.normal(0.02, 0.45, size=n))
    df_a = pd.DataFrame(
        [
            {
                "timestamp": ts0 + i * 300_000,
                "open": float(p),
                "high": float(p + 0.35),
                "low": float(p - 0.35),
                "close": float(p + rng.normal(0, 0.12)),
                "volume": float(rng.uniform(50, 500)),
            }
            for i, p in enumerate(prices)
        ]
    )
    cut = 75
    df_b = df_a.copy()
    df_b.loc[cut + 1 :, ["open", "high", "low", "close"]] *= 0.25

    for mode in ("breakout", "pullback_retest"):
        s_cfg = StrategyConfig(enable_filters=False, entry_mode=mode)
        sig_a = generate_signals(classify_vwap_regime(compute_indicators(df_a, s_cfg)), s_cfg)
        sig_b = generate_signals(classify_vwap_regime(compute_indicators(df_b, s_cfg)), s_cfg)
        np.testing.assert_array_equal(
            sig_a.loc[:cut, "signal_dir"].to_numpy(),
            sig_b.loc[:cut, "signal_dir"].to_numpy(),
            err_msg=f"Lookahead bias detected in strategy entry_mode={mode}!",
        )
