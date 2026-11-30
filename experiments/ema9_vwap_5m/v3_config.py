"""Configuration dataclasses for the decisive v3 / v3.1 Go / No-Go Benchmark (15m & 1H)."""
from __future__ import annotations

from dataclasses import dataclass

# CoinDCX India 18% GST-adjusted fee rates (0.05% * 1.18 = 0.059% taker; 0.02% * 1.18 = 0.0236% maker)
GST_TAKER_FEE_PER_SIDE: float = 0.00059
GST_MAKER_FEE_PER_SIDE: float = 0.000236


@dataclass(frozen=True)
class V3RegimeConfig:
    anchor: str = "daily_vwap"            # "daily_vwap" | "weekly_vwap"
    balance_band_sigma: float = 0.50      # ±0.5σ VWAP Balance Zone -> CHOP
    expansion_band_sigma: float = 1.00    # ±1.0σ VWAP Expansion Band
    post_reset_warmup_bars: int = 2       # Skip first 2 bars after daily or weekly reset
    slope_min_15m: float = 0.0008         # 0.08% over 2h (8 x 15m bars)
    slope_min_1h: float = 0.0020          # 0.20% over 6h (6 x 1H bars)
    lookback_bars_15m: int = 8            # 2h on 15m
    lookback_bars_1h: int = 6             # 6h on 1H
    max_cross_count: int = 2              # >= 2 close-vs-VWAP crosses in lookback -> CHOP
    er_period: int = 20                   # Kaufman Efficiency Ratio period (mature trends / Setup A)
    er_breakout_period: int = 8           # Short Kaufman ER window for Setup B breakouts (v3.1 Fix 3)
    er_min: float = 0.30                  # ER < 0.30 -> CHOP
    htf_rising_bars: int = 3              # HTF VWAP net slope over last 3 completed HTF bars
    # v3.1 Bug-Fix toggles (True/False defaults = fixed v3.1; flip to reproduce v3 legacy diagnostics)
    use_rvwap24h_weekly_slope: bool = True         # Fix 1: Weekly VWAP direction + 24h rolling VWAP magnitude
    htf_strict_monotonic: bool = False             # Fix 2: Net 3-bar HTF slope instead of strict v[t]>v[t-1]>v[t-2]
    htf_use_rvwap24h_for_daily_4h: bool = True     # Fix 2: Use 6x4H (24h) rolling VWAP on Daily 4H HTF to remove 00-12 UTC blackout
    use_breakout_er8: bool = True                  # Fix 3: Avoid ER(20) paradox on Setup B fresh breakouts


@dataclass(frozen=True)
class V3StrategyConfig:
    setup: str = "setup_b_unblocked"      # "setup_b_unblocked" | "setup_a_limit"
    ema_period: int = 9
    atr_period: int = 14
    vol_sma_period: int = 20
    # Setup B-Unblocked params
    breakout_cross_lookback: int = 6      # Allow EMA9/VWAP cross within last 1..6 bars
    breakout_balance_lookback: int = 6    # Or first break outside ±0.5σ after touching balance in prior 6 bars
    breakout_vol_mult: float = 1.30       # Volume >= 1.3x 20-bar SMA volume
    breakout_overext_atr: float = 3.00    # |close - vwap| <= 3.0 * ATR(14)
    # Setup A-Limit params
    limit_overext_atr: float = 2.50       # |close - vwap| <= 2.5 * ATR(14)
    limit_ttl_bars: int = 2               # Resting limit order valid for 2 bars


@dataclass(frozen=True)
class V3BacktestConfig:
    exec_minutes: int = 15                # 15 or 60 (5m dropped completely)
    anchor: str = "daily_vwap"            # "daily_vwap" | "weekly_vwap"
    entry_execution: str = "market_next_open"  # "market_next_open" | "passive_limit"
    friction_mode: str = "taker_rt"       # "taker_rt" | "maker_limit"
    taker_fee_per_side: float = 0.0005    # 0.05% taker fee
    maker_fee_per_side: float = 0.0002    # 0.02% maker fee
    taker_slip_per_side: float = 0.0002   # 0.02% slippage on market/stop fills
    sl_atr_mult: float = 1.50             # Wider of 1.5 * ATR(14) or 8-bar swing beyond VWAP
    sl_swing_lookback: int = 8            # 8-bar swing low/high
    min_sl_dist_15m: float = 0.0080       # >= 0.80% SL floor on 15m
    min_sl_dist_1h: float = 0.0120        # >= 1.20% SL floor on 1H
    be_trigger_r: float | None = None     # None = NO breakeven move; 2.0 = BE at +2.0R
    exit_profile: str = "fixed_3r"        # "fixed_3r" | "fixed_4r" | "htf_ema9_trail" | "htf_ema21_trail" (alias: "htf_ema_trail")
    htf_trail_arm_r: float = 2.0          # Arm HTF EMA trail once price crosses +2.0R
    flatten_at_reset: bool = False        # Fix 4: Default False so multi-day runners aren't cut at midnight/Sun 23:00 UTC
    sl_cooldown_bars: int = 4             # 4-bar cooldown after SL
    max_trades_per_day_15m: int = 2       # Max 2 trades/symbol/UTC day on 15m
    max_trades_per_day_1h: int = 1        # Max 1 trade/symbol/UTC day on 1H
    limit_ttl_bars: int = 2               # Resting limit expiry for Setup A-Limit
    risk_per_trade_pct: float = 1.0       # 1% account risk per 1R
    max_leverage: float = 10.0            # Cap risk-normalized leverage at 10x
