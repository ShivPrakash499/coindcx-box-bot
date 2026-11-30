"""Unit tests verifying all 4 v3.1 bug fixes + CoinDCX 18% GST friction accounting."""
from __future__ import annotations

import numpy as np
import pandas as pd

from experiments.ema9_vwap_5m.v2_regime import REGIME_CHOP, REGIME_UPTREND
from experiments.ema9_vwap_5m.v2_resampler import HTF_BULL, HTF_NEUTRAL
from experiments.ema9_vwap_5m.v3_backtest import run_v3_symbol_backtest
from experiments.ema9_vwap_5m.v3_config import (
    GST_MAKER_FEE_PER_SIDE,
    GST_TAKER_FEE_PER_SIDE,
    V3BacktestConfig,
    V3RegimeConfig,
    V3StrategyConfig,
)
from experiments.ema9_vwap_5m.v3_regime import compute_v3_indicators_and_regime
from experiments.ema9_vwap_5m.v3_resampler import build_v3_execution_frame
from experiments.ema9_vwap_5m.v3_strategy import generate_v3_signals


def _make_5m_series(start_utc: str, closes: list[float], vols: list[float] | None = None) -> pd.DataFrame:
    ts0 = int(pd.Timestamp(start_utc, tz="UTC").value // 10**6)
    rows = []
    for i, c in enumerate(closes):
        v = 100.0 if vols is None else float(vols[i])
        rows.append(
            {
                "timestamp": ts0 + i * 300_000,
                "open": c * 0.9997,
                "high": c * 1.0008,
                "low": c * 0.9992,
                "close": float(c),
                "volume": v,
            }
        )
    return pd.DataFrame(rows)


def test_friday_weekly_vwap_trend_not_blocked_by_inertia():
    """
    Bug Fix 1: Mon-Thu flat sideways around 100.0 builds heavy cumulative weekly volume,
    then Friday launches a clean +3.5% uptrend.
    - Legacy raw Weekly VWAP 6h slope is crushed by Mon-Thu volume inertia -> Friday classified as CHOP.
    - Fixed v3.1 (Weekly VWAP direction + causal 24h rolling VWAP slope magnitude) -> Friday classified as UPTREND.
    """
    # Mon 2025-06-09 00:00 UTC through Fri 2025-06-13 23:55 UTC = 5 days = 120 hours = 1440 x 5m bars
    # First 96 hours (Mon-Thu, 1152 x 5m bars): flat 100.0 with heavy volume (1000/bar)
    # Next 24 hours (Fri, 288 x 5m bars): steady +3.5% rally (100.0 -> 103.5) with normal volume (150/bar)
    closes = [100.0] * 1152 + [100.0 * (1.0 + 0.035 * (k / 287.0)) for k in range(288)]
    vols = [1000.0] * 1152 + [150.0] * 288
    df5 = _make_5m_series("2025-06-09 00:00:00", closes, vols)

    r_legacy = V3RegimeConfig(
        anchor="weekly_vwap",
        use_rvwap24h_weekly_slope=False,
        htf_strict_monotonic=True,
        use_breakout_er8=False,
    )
    r_fixed = V3RegimeConfig(anchor="weekly_vwap")

    ex_leg = compute_v3_indicators_and_regime(build_v3_execution_frame(df5, 60, r_legacy), r_legacy)
    ex_fix = compute_v3_indicators_and_regime(build_v3_execution_frame(df5, 60, r_fixed), r_fixed)

    fri_leg = ex_leg[ex_leg["utc_weekday"] == 4]  # 4 = Friday
    fri_fix = ex_fix[ex_fix["utc_weekday"] == 4]

    assert int((fri_leg["regime"] == REGIME_UPTREND).sum()) == 0, "Expected legacy Weekly VWAP inertia to block Friday rally"
    assert int((fri_fix["regime"] == REGIME_UPTREND).sum()) >= 8, (
        f"Expected v3.1 Weekly VWAP fix to classify Friday rally as UPTREND, got {(fri_fix['regime'] == REGIME_UPTREND).sum()}"
    )


def test_1h_daily_htf_active_before_1200_utc():
    """
    Bug Fix 2: Multi-day clean uptrend on 1H / Daily.
    - Legacy 4H Daily HTF required bsr_htf >= 2 -> 100% NEUTRAL_HTF from 00:00-11:00 UTC on Day 2.
    - Fixed v3.1 (6x4H rolling 24h VWAP + net 3-bar slope) produces BULL_HTF cleanly before 12:00 UTC on Day 2.
    """
    # 48 hours = 576 x 5m bars of steady uptrend across Day 1 & Day 2
    closes = [100.0 * (1.0005 ** i) for i in range(576)]
    df5 = _make_5m_series("2025-06-09 00:00:00", closes)

    r_legacy = V3RegimeConfig(
        anchor="daily_vwap",
        htf_strict_monotonic=True,
        htf_use_rvwap24h_for_daily_4h=False,
    )
    r_fixed = V3RegimeConfig(anchor="daily_vwap")

    ex_leg = compute_v3_indicators_and_regime(build_v3_execution_frame(df5, 60, r_legacy), r_legacy)
    ex_fix = compute_v3_indicators_and_regime(build_v3_execution_frame(df5, 60, r_fixed), r_fixed)

    day2 = pd.Timestamp("2025-06-10 00:00:00", tz="UTC")
    # 1H bars closing 04:00..11:00 UTC (timestamps 03:00..10:00 UTC) read Day 2's 00-04 & 04-08 4H bars (bsr=0,1)
    am_leg = ex_leg[(ex_leg["utc_day"] == day2) & (ex_leg["utc_minute"] >= 3 * 60) & (ex_leg["utc_minute"] < 11 * 60)]
    am_fix = ex_fix[(ex_fix["utc_day"] == day2) & (ex_fix["utc_minute"] >= 3 * 60) & (ex_fix["utc_minute"] < 11 * 60)]

    assert (am_leg["htf_trend"] == HTF_NEUTRAL).all(), "Legacy Daily 4H HTF should have been blacked out on 00-08 4H bars"
    assert (am_fix["htf_trend"] == HTF_BULL).all(), (
        f"Fixed v3.1 Daily 4H HTF must be active before 12:00 UTC, got {am_fix['htf_trend'].tolist()}"
    )


def test_setup_b_fresh_breakout_out_of_12bar_consolidation_and_structural_chop_zero():
    """
    Bug Fix 3:
      - A fresh high-volume breakout candle after a 12-bar sideways consolidation has ER(20) < 0.30,
        yet Setup B-Unblocked MUST trigger cleanly in v3.1 when HTF is BULL, outside ±0.5σ, cross < 2, vol >= 1.3x.
      - Conversely, bars inside ±0.5σ balance, NEUTRAL_HTF, or vwap_cross_count >= 2 MUST produce 0 signals & 0 trades.
    """
    ts0 = int(pd.Timestamp("2025-06-10 00:00:00", tz="UTC").value // 10**6)
    # Build 26 x 1H bars:
    # bars 0..9: gentle initial rise 99.0 -> 99.9 (anchors VWAP ~99.5, +0.5σ ~100.3)
    # bars 10..23: 14-bar consolidation staying cleanly ABOVE VWAP (0 VWAP crosses) inside/touching +0.5σ (ER(20) ~0.18 < 0.30)
    # bar 24: decisive high-volume breakout candle jumping to 101.6 (outside +0.5σ, vol = 3.5x)
    prices = (
        [99.0 + 0.10 * i for i in range(10)]
        + [100.7, 100.0, 100.7, 100.0, 100.7, 100.0, 100.7, 100.0, 100.7, 100.0, 100.7, 100.0, 100.6, 100.1]
        + [101.6, 102.5]
    )
    rows = []
    for i, c in enumerate(prices):
        ts_i = ts0 + i * 3_600_000
        dt_i = pd.Timestamp(ts_i, unit="ms", tz="UTC")
        v = 350.0 if i == 24 else 100.0
        rows.append(
            {
                "timestamp": ts_i,
                "close_ts": ts_i + 3_600_000,
                "open": prices[i - 1] if i > 0 else c,
                "high": c * 1.003,
                "low": c * 0.997,
                "close": c,
                "volume": v,
                "htf_close_ts": ts_i + 3_600_000,
                "htf_close": c,
                "htf_vwap": 100.5,
                "htf_ema9": c * 0.99,
                "htf_ema21": c * 0.98,
                "htf_trend": HTF_BULL,
                "exec_minutes": 60,
                "htf_minutes": 240,
                "anchor": "weekly_vwap",
            }
        )
    df_exec = pd.DataFrame(rows)
    r_leg = V3RegimeConfig(anchor="weekly_vwap", use_breakout_er8=False)
    r_fix = V3RegimeConfig(anchor="weekly_vwap", use_breakout_er8=True)
    s_b = V3StrategyConfig(setup="setup_b_unblocked")

    ex_leg = compute_v3_indicators_and_regime(df_exec, r_leg, s_b)
    ex_fix = compute_v3_indicators_and_regime(df_exec, r_fix, s_b)

    # Confirm ER(20) on breakout bar 24 is indeed < 0.30 due to the 12-bar consolidation
    assert ex_fix.loc[24, "er_20"] < 0.30, f"Expected ER(20) < 0.30, got {ex_fix.loc[24, 'er_20']}"

    sig_leg = generate_v3_signals(ex_leg, s_b, r_leg)
    sig_fix = generate_v3_signals(ex_fix, s_b, r_fix)
    assert sig_leg.loc[24, "signal_dir"] == 0, "Legacy v3 ER(20) should have blocked the fresh breakout"
    assert sig_fix.loc[24, "signal_dir"] == 1, "v3.1 Fix 3 must trigger LONG on fresh high-vol breakout"

    # Structural Hard-CHOP invariants: NEUTRAL_HTF, inside ±0.5σ balance, or cross>=2 MUST block 100%
    for bad_case in ("neutral_htf", "inside_balance", "whipsaw"):
        mod = ex_fix.copy()
        if bad_case == "neutral_htf":
            mod.loc[24, "htf_trend"] = HTF_NEUTRAL
            mod.loc[24, "structural_chop"] = True
        elif bad_case == "inside_balance":
            mod.loc[24, "close"] = mod.loc[24, "vwap"]
            mod.loc[24, "structural_chop"] = True
        elif bad_case == "whipsaw":
            mod.loc[24, "vwap_cross_count"] = 3
            mod.loc[24, "structural_chop"] = True
        bad_sig = generate_v3_signals(mod, s_b, r_fix)
        assert bad_sig.loc[24, "signal_dir"] == 0, f"{bad_case} MUST produce 0 breakout signals"
        # Even if signal_dir were injected manually, backtester MUST reject structural_chop!
        bad_sig.loc[24, "signal_dir"] = 1
        tr, st = run_v3_symbol_backtest(
            bad_sig.iloc[23:],
            "B-BTC_USDT",
            "setup_b_unblocked",
            V3BacktestConfig(exec_minutes=60, anchor="weekly_vwap", flatten_at_reset=False),
        )
        assert len(tr) == 0 and st["skipped_chop"] >= 1, f"{bad_case} MUST produce 0 trades in backtester"


def test_htf_ema21_trail_holds_deeper_dip_and_sunday_reset_hold():
    """
    Bug Fix 4:
      - Entry on Sunday 20:00 UTC -> rises to +2.5R (arms HTF trail) -> dips below htf_ema9 (stays above htf_ema21)
        at Sunday 22:00 UTC -> holds across Sunday 23:00 UTC into Monday 01:00 UTC!
      - Verify:
          * `htf_ema9_trail` (`flatten_at_reset=False`) exits on HTF_EMA9_TRAIL at Sunday 23:00 open.
          * `htf_ema21_trail` (`flatten_at_reset=False`) holds through the dip AND across Sunday 23:00 UTC into Monday!
          * `htf_ema21_trail` (`flatten_at_reset=True`) forcibly flattens at Sunday 23:00 UTC (`ANCHOR_RESET_FLATTEN`).
    """
    # Start Sunday 2025-06-08 19:00 UTC (weekday == 6)
    ts0 = int(pd.Timestamp("2025-06-08 19:00:00", tz="UTC").value // 10**6)
    # 7 hourly bars: Sun 19:00, Sun 20:00, Sun 21:00, Sun 22:00, Sun 23:00, Mon 00:00, Mon 01:00
    spec = [
        # (o, h, l, c, sig, htf_ts_step, htf_c, he9, he21)
        (100.0, 100.5, 98.0, 100.2, 1, 1, 100.2, 99.0, 97.0),   # bar 0 (Sun 19:00): LONG signal -> entry bar 1 open 100.0, SL=98.0 (2% >= 1.2%)
        (100.0, 106.0, 99.5, 105.5, 0, 1, 100.2, 99.0, 97.0),   # bar 1 (Sun 20:00): fills @ 100.0, hits +3.0R (arms trail >= 2R)
        (105.5, 105.8, 102.0, 102.5, 0, 2, 102.5, 104.0, 100.5),# bar 2 (Sun 21:00): NEW HTF bar closes 102.5 < he9(104.0) BUT > he21(100.5)!
        (102.5, 104.0, 102.0, 103.5, 0, 2, 102.5, 104.0, 100.5),# bar 3 (Sun 22:00): ema9 exits at open 102.5; ema21 holds!
        (103.5, 106.5, 103.0, 106.0, 0, 3, 106.0, 104.5, 101.0),# bar 4 (Sun 23:00): Sunday reset bar! flatten=True exits here; False holds!
        (106.0, 109.0, 105.5, 108.5, 0, 3, 106.0, 104.5, 101.0),# bar 5 (Mon 00:00): Monday! ema21 still holding!
        (108.5, 110.0, 108.0, 109.5, 0, 4, 109.5, 106.0, 102.0),# bar 6 (Mon 01:00): END_OF_DATA @ 109.5
    ]
    rows = []
    for i, (o, h, l, c, sig, hstep, hc, he9, he21) in enumerate(spec):
        ts_i = ts0 + i * 3_600_000
        dt_i = pd.Timestamp(ts_i, unit="ms", tz="UTC")
        sess = dt_i.floor("D") - pd.to_timedelta(dt_i.day_of_week, unit="D")
        rows.append(
            {
                "timestamp": ts_i,
                "close_ts": ts_i + 3_600_000,
                "utc_dt": dt_i,
                "utc_day": dt_i.floor("D"),
                "anchor_session": sess,
                "utc_minute": dt_i.hour * 60 + dt_i.minute,
                "utc_weekday": dt_i.day_of_week,
                "exec_minutes": 60,
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": 500.0,
                "vwap": 98.0,
                "ema9": 100.0,
                "atr14": 1.3,
                "regime": REGIME_UPTREND,
                "signal_regime": REGIME_UPTREND,
                "structural_chop": False,
                "signal_dir": sig,
                "limit_price": np.nan,
                "htf_close_ts": ts0 + hstep * 14_400_000,
                "htf_close": hc,
                "htf_ema9": he9,
                "htf_ema21": he21,
            }
        )
    df = pd.DataFrame(rows)

    tr_e9, _ = run_v3_symbol_backtest(
        df, "B-ETH_USDT", "setup_b_unblocked",
        V3BacktestConfig(exec_minutes=60, anchor="weekly_vwap", exit_profile="htf_ema9_trail", flatten_at_reset=False),
    )
    tr_e21_hold, _ = run_v3_symbol_backtest(
        df, "B-ETH_USDT", "setup_b_unblocked",
        V3BacktestConfig(exec_minutes=60, anchor="weekly_vwap", exit_profile="htf_ema21_trail", flatten_at_reset=False),
    )
    tr_e21_flat, _ = run_v3_symbol_backtest(
        df, "B-ETH_USDT", "setup_b_unblocked",
        V3BacktestConfig(exec_minutes=60, anchor="weekly_vwap", exit_profile="htf_ema21_trail", flatten_at_reset=True),
    )

    assert len(tr_e9) == 1 and tr_e9[0].exit_reason == "HTF_EMA9_TRAIL" and tr_e9[0].exit_price_raw == 102.5
    assert len(tr_e21_hold) == 1 and tr_e21_hold[0].exit_reason == "END_OF_DATA" and tr_e21_hold[0].exit_price_raw == 109.5
    assert len(tr_e21_flat) == 1 and tr_e21_flat[0].exit_reason == "ANCHOR_RESET_FLATTEN" and tr_e21_flat[0].exit_price_raw == 106.0


def test_gst_adjusted_friction_accounting():
    """Verify CoinDCX India 18% GST fees (0.059% taker / 0.0236% maker) strictly reduce net PnL vs standard fees."""
    ts0 = int(pd.Timestamp("2025-06-10 10:00:00", tz="UTC").value // 10**6)
    spec = [
        (100.0, 100.5, 98.0, 100.2, 1),
        (100.0, 107.0, 99.5, 106.5, 0),  # hits fixed_3r TP @ 106.0
        (106.5, 107.0, 106.0, 106.8, 0),
    ]
    rows = []
    for i, (o, h, l, c, sig) in enumerate(spec):
        ts_i = ts0 + i * 3_600_000
        dt_i = pd.Timestamp(ts_i, unit="ms", tz="UTC")
        rows.append(
            {
                "timestamp": ts_i,
                "close_ts": ts_i + 3_600_000,
                "utc_dt": dt_i,
                "utc_day": dt_i.floor("D"),
                "anchor_session": dt_i.floor("D"),
                "utc_minute": dt_i.hour * 60 + dt_i.minute,
                "utc_weekday": dt_i.day_of_week,
                "exec_minutes": 60,
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": 500.0,
                "vwap": 98.0,
                "ema9": 100.0,
                "atr14": 1.3,
                "regime": REGIME_UPTREND,
                "signal_regime": REGIME_UPTREND,
                "structural_chop": False,
                "signal_dir": sig,
                "limit_price": np.nan,
                "htf_close_ts": ts_i + 3_600_000,
                "htf_close": c,
                "htf_ema9": 99.0,
                "htf_ema21": 98.5,
            }
        )
    df = pd.DataFrame(rows)

    tr_std, _ = run_v3_symbol_backtest(
        df, "B-BTC_USDT", "setup_b_unblocked",
        V3BacktestConfig(exec_minutes=60, anchor="daily_vwap", friction_mode="taker_rt", exit_profile="fixed_3r", flatten_at_reset=False),
    )
    tr_gst, _ = run_v3_symbol_backtest(
        df, "B-BTC_USDT", "setup_b_unblocked",
        V3BacktestConfig(
            exec_minutes=60,
            anchor="daily_vwap",
            friction_mode="taker_rt",
            taker_fee_per_side=GST_TAKER_FEE_PER_SIDE,
            maker_fee_per_side=GST_MAKER_FEE_PER_SIDE,
            exit_profile="fixed_3r",
            flatten_at_reset=False,
        ),
    )
    assert len(tr_std) == 1 and len(tr_gst) == 1
    assert tr_std[0].gross_pnl_r == tr_gst[0].gross_pnl_r == 3.0
    # GST adds 0.009% per side (~0.0185% RT) / 2.0% risk ~= 0.009R extra drag
    assert tr_gst[0].fee_impact_r > tr_std[0].fee_impact_r
    assert tr_gst[0].net_pnl_r < tr_std[0].net_pnl_r
