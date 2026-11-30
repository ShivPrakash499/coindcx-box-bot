"""Configuration dataclasses for v2 VWAP-Band + 1H HTF Regime & Decoupled Entries."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class V2RegimeConfig:
    balance_band_sigma: float = 0.50     # ±0.5σ = VWAP Balance/Chop Zone
    expansion_band_sigma: float = 1.00   # ±1.0σ = Expansion Band
    slope_window_minutes: int = 120      # 2 hours (24 bars on 5m, 8 bars on 15m)
    slope_min_pct: float = 0.0008        # 0.08% VWAP move over 2 hours
    cross_window_minutes: int = 120      # 2 hours VWAP close-cross count
    max_cross_count_2h: int = 2          # >= 2 close crosses in 2h -> CHOP
    er_period: int = 20                  # Kaufman Efficiency Ratio period
    er_min: float = 0.30                 # ER(20) < 0.30 -> CHOP
    post_reset_skip_minutes: int = 30    # First 30 min after 00:00 UTC -> CHOP
    htf_rising_bars: int = 3             # 1H VWAP rising/falling over last 3 completed 1H bars


@dataclass(frozen=True)
class V2StrategyConfig:
    setup: str = "setup_a_pullback"      # "setup_a_pullback" | "setup_b_breakout"
    ema_period: int = 9
    atr_period: int = 14
    vol_sma_period: int = 20
    pullback_atr_tol: float = 0.25       # Touch within 0.25 * ATR(14) of 9 EMA or VWAP
    pullback_vwap_breach_atr: float = 0.25  # Must not close beyond VWAP ∓ 0.25 * ATR(14)
    pullback_lookback_bars: int = 4      # Lookback for prior trend impulse + pullback touch
    min_body_ratio: float = 0.50         # Confirmation candle body > 50% of total range
    breakout_vol_mult: float = 1.50      # Setup B volume >= 1.5x 20-bar SMA volume
    breakout_cross_lookback: int = 3     # Setup B EMA9/VWAP cross within breakout leg (0..2 bars back)
    overextension_atr_mult: float = 2.50 # Skip if |close - vwap| > 2.5 * ATR(14)
    pre_reset_entry_cutoff_min: int = 15 # No new entries within 15m of 23:55 UTC when not holding across reset


@dataclass(frozen=True)
class V2BacktestConfig:
    fee_pct_per_side: float = 0.0005      # 0.05% taker fee per side
    slippage_pct_per_side: float = 0.0002 # 0.02% slippage per side
    sl_atr_mult: float = 1.50             # Wider of 1.5 * ATR(14) or 10-bar swing beyond VWAP
    sl_swing_lookback: int = 10           # Last 10-bar swing low/high
    min_sl_dist_pct: float = 0.0060       # Hard floor: skip any trade with SL < 0.60%
    delayed_be_r: float = 1.50            # Do NOT move SL to BE until +1.5R reached
    exit_profile: str = "fixed_3r"        # "fixed_3r" | "partial_vwap_runner" | "chandelier_runner"
    fixed_tp_r: float = 3.0               # For `fixed_3r`
    partial_tp_r: float = 2.0             # For `partial_vwap_runner`: book 35% at 1:2R
    partial_tp_fraction: float = 0.35     # 35% booked at TP1, 65% runner
    chandelier_atr_mult: float = 2.50     # For `chandelier_runner`: 2.5x ATR(14) trailing stop after +1.5R
    sl_cooldown_bars: int = 6             # Minimum 6-bar cooldown after a stop-out
    max_trades_per_day: int = 2           # Max 2 trades per symbol per UTC day
    hold_across_reset: bool = False       # False = flatten at 23:55 UTC; True = hold winners across 00:00 UTC
    hard_exit_utc_minute: int = 23 * 60 + 55
    risk_per_trade_pct: float = 1.0       # 1% account risk per 1R
    max_leverage: float = 10.0            # Cap risk-normalized notional at 10x
