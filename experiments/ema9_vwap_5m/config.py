"""Configuration dataclasses for the isolated Pure 9 EMA + Session VWAP 5m experiment."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class DataConfig:
    symbols: tuple[str, ...] = ("B-BTC_USDT", "B-ETH_USDT", "B-SOL_USDT")
    years: int = 3
    interval: str = "5m"
    interval_minutes: int = 5
    coindcx_batch_bars: int = 990  # Strict safety margin below CoinDCX 1,000-bar cap
    binance_batch_bars: int = 1500
    request_pause_sec: float = 0.12
    max_retries: int = 5
    max_workers: int = 4
    min_required_years: float = 2.0
    data_dir: Path = BASE_DIR / "data"
    reports_dir: Path = BASE_DIR / "reports"


@dataclass(frozen=True)
class RegimeConfig:
    window: int = 12                    # 12 x 5m = 60 minutes rolling window
    slope_threshold_bps: float = 15.0   # 15 bps (0.15%) VWAP change over window
    alignment_min: float = 0.75         # >= 75% of rolling closes above/below VWAP
    whipsaw_max: int = 2                # >= 2 EMA9/VWAP crosses in window -> CHOP
    post_reset_skip_bars: int = 3       # First 3 bars (15m) after 00:00 UTC -> CHOP


@dataclass(frozen=True)
class StrategyConfig:
    ema_period: int = 9
    atr_period: int = 14
    entry_mode: str = "breakout"        # "breakout" | "pullback_retest"
    pullback_max_bars: int = 6          # Max bars to wait for pullback retest after cross
    overextension_atr_mult: float = 2.0 # Block if |close - vwap| > 2.0 * ATR(14)
    enable_filters: bool = True         # False = Mode 1 Unfiltered Baseline; True = Mode 2 VWAP-Filtered
    skip_reset_bars: int = 3            # Skip first 3 bars (00:00, 00:05, 00:10 UTC)
    pre_reset_entry_cutoff_min: int = 15  # No new entries within 15m of 23:55 UTC hard exit


@dataclass(frozen=True)
class BacktestConfig:
    fee_pct_per_side: float = 0.0005      # 0.05% taker fee per side
    slippage_pct_per_side: float = 0.0002 # 0.02% slippage per side
    sl_swing_lookback: int = 5            # Recent 5-bar swing low/high for initial SL
    sl_atr_buffer: float = 0.5            # 0.5 * ATR(14) SL buffer
    min_sl_dist_pct: float = 0.0005       # 0.05% minimum SL distance sanity floor
    partial_tp_r: float = 2.0             # Book 50% at 1:2 R:R
    partial_tp_fraction: float = 0.50     # 50% booked at TP1, 50% runner
    trail_mode: str = "ema9_trail"        # "ema9_trail" | "vwap_trail"
    ema9_trail_consec_closes: int = 2     # 2 consecutive closes across 9 EMA to exit runner
    hard_exit_utc_minute: int = 23 * 60 + 55  # 23:55 UTC (5m before 00:00 UTC VWAP reset)
    risk_per_trade_pct: float = 1.0       # 1.0% account risk per 1R trade (uncompounded equity)
    max_leverage: float = 10.0            # Cap risk-normalized position notional at 10x equity
