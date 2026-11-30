"""
Zero-lookahead 5m trade simulator for Pure 9 EMA + Session VWAP Crossover.
Executes entries on next bar open (t+1) after bar t signal close, with:
  - Initial SL beyond VWAP / 5-bar swing +/- 0.5 * ATR(14)
  - 50% Partial TP at 1:2 R:R + Breakeven SL move on remaining 50% runner
  - Two trailing SL modes: `ema9_trail` and `vwap_trail`
  - Hard daily flatten at 23:55 UTC (5 min before 00:00 UTC VWAP reset)
  - Realistic per-side taker fee + slippage applied to every leg
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd

from .config import BacktestConfig


@dataclass
class TradeRecord:
    symbol: str
    direction: str
    entry_regime: str
    entry_ts: int
    exit_ts: int
    entry_utc: str
    exit_utc: str
    entry_year: int
    entry_price: float
    initial_sl: float
    tp1_price: float
    risk_pct: float
    tp1_hit: bool
    exit_price_runner: float
    exit_reason: str
    hold_minutes: float
    gross_ret_1x_pct: float
    net_ret_1x_pct: float
    net_pnl_r: float
    acct_ret_pct: float
    effective_leverage: float
    fees_slip_1x_pct: float


def _leg_net_return_1x(
    direction: int,
    entry_exec: float,
    exit_raw: float,
    fee_pct: float,
    slip_pct: float,
) -> tuple[float, float, float]:
    """
    Returns (gross_ret_1x, net_ret_1x, fee_and_slip_cost_1x) for a single leg
    where `entry_exec` already includes entry slippage.
    """
    if direction == 1:
        exit_exec = exit_raw * (1.0 - slip_pct)
        gross_ret = (exit_exec - entry_exec) / entry_exec
    else:
        exit_exec = exit_raw * (1.0 + slip_pct)
        gross_ret = (entry_exec - exit_exec) / entry_exec
    # Fee applied on entry notional (1.0) and exit notional (exit_exec / entry_exec)
    fee_cost = fee_pct * (1.0 + (exit_exec / entry_exec))
    net_ret = gross_ret - fee_cost
    return gross_ret, net_ret, fee_cost


def run_symbol_backtest(
    df: pd.DataFrame,
    symbol: str,
    cfg: BacktestConfig = BacktestConfig(),
) -> list[TradeRecord]:
    """
    Simulates single-position-at-a-time execution on `df` (must contain OHLCV + indicators + regime + signal_dir).
    Strictly causal: signal at bar `t` close -> entry at bar `t+1` open.
    """
    if df.empty or len(df) < 2:
        return []

    n = len(df)
    ts = df["timestamp"].to_numpy(dtype=np.int64)
    utc_dt = df["utc_dt"].to_numpy()
    utc_min = df["utc_minute"].to_numpy(dtype=np.int32)
    opens = df["open"].to_numpy(dtype=np.float64)
    highs = df["high"].to_numpy(dtype=np.float64)
    lows = df["low"].to_numpy(dtype=np.float64)
    closes = df["close"].to_numpy(dtype=np.float64)
    vwaps = df["vwap"].to_numpy(dtype=np.float64)
    ema9s = df["ema9"].to_numpy(dtype=np.float64)
    atr14s = df["atr14"].to_numpy(dtype=np.float64)
    regimes = df["regime"].to_numpy()
    sig_dirs = df["signal_dir"].to_numpy(dtype=np.int8)

    fee = float(cfg.fee_pct_per_side)
    slip = float(cfg.slippage_pct_per_side)
    swing_lb = int(cfg.sl_swing_lookback)
    atr_buf = float(cfg.sl_atr_buffer)
    min_sl_pct = float(cfg.min_sl_dist_pct)
    tp1_r = float(cfg.partial_tp_r)
    tp1_frac = float(cfg.partial_tp_fraction)
    runner_frac = 1.0 - tp1_frac
    hard_min = int(cfg.hard_exit_utc_minute)
    is_ema9_trail = cfg.trail_mode == "ema9_trail"
    consec_req = int(cfg.ema9_trail_consec_closes)
    risk_per_trade_pct = float(cfg.risk_per_trade_pct)
    max_lev = float(cfg.max_leverage)

    # Precompute causal rolling 5-bar swing low/high
    roll_low = pd.Series(lows).rolling(swing_lb, min_periods=1).min().to_numpy(dtype=np.float64)
    roll_high = pd.Series(highs).rolling(swing_lb, min_periods=1).max().to_numpy(dtype=np.float64)

    trades: list[TradeRecord] = []

    in_pos = False
    pos_dir = 0
    pos_regime = ""
    entry_idx = -1
    entry_exec = 0.0
    initial_sl = 0.0
    cur_sl = 0.0
    tp1_price = 0.0
    risk_dist = 0.0
    risk_pct = 0.0
    tp1_hit = False
    tp1_gross_1x = 0.0
    tp1_net_1x = 0.0
    tp1_fee_1x = 0.0
    ema9_cross_consec = 0
    pending_trail_exit_reason = ""

    # Pending entry triggered at bar t close -> executes at bar t+1 open
    pending_entry_dir = 0
    pending_entry_sig_idx = -1

    def _finalize_trade(exit_idx: int, runner_raw_px: float, reason: str) -> None:
        nonlocal in_pos, pending_trail_exit_reason, ema9_cross_consec
        g_run, n_run, f_run = _leg_net_return_1x(pos_dir, entry_exec, runner_raw_px, fee, slip)
        if tp1_hit:
            gross_1x = tp1_frac * tp1_gross_1x + runner_frac * g_run
            net_1x = tp1_frac * tp1_net_1x + runner_frac * n_run
            fees_1x = tp1_frac * tp1_fee_1x + runner_frac * f_run
        else:
            gross_1x = g_run
            net_1x = n_run
            fees_1x = f_run

        # Net PnL expressed in multiples of initial risk R (risk_pct = |entry - initial_sl| / entry)
        net_r = net_1x / risk_pct if risk_pct > 0.0 else 0.0
        # Position sizing for account return: risk 1% per 1R, capped at `max_leverage`
        eff_lev = min((risk_per_trade_pct / 100.0) / risk_pct, max_lev) if risk_pct > 0.0 else 0.0
        acct_ret = net_1x * eff_lev * 100.0

        ent_ts_obj = pd.Timestamp(utc_dt[entry_idx])
        ext_ts_obj = pd.Timestamp(utc_dt[exit_idx])
        hold_min = max(0.0, float(ts[exit_idx] - ts[entry_idx]) / 60000.0)

        trades.append(
            TradeRecord(
                symbol=symbol,
                direction="LONG" if pos_dir == 1 else "SHORT",
                entry_regime=pos_regime,
                entry_ts=int(ts[entry_idx]),
                exit_ts=int(ts[exit_idx]),
                entry_utc=ent_ts_obj.strftime("%Y-%m-%d %H:%M UTC"),
                exit_utc=ext_ts_obj.strftime("%Y-%m-%d %H:%M UTC"),
                entry_year=int(ent_ts_obj.year),
                entry_price=round(entry_exec, 6),
                initial_sl=round(initial_sl, 6),
                tp1_price=round(tp1_price, 6),
                risk_pct=round(risk_pct * 100.0, 4),
                tp1_hit=bool(tp1_hit),
                exit_price_runner=round(runner_raw_px, 6),
                exit_reason=reason,
                hold_minutes=round(hold_min, 1),
                gross_ret_1x_pct=round(gross_1x * 100.0, 4),
                net_ret_1x_pct=round(net_1x * 100.0, 4),
                net_pnl_r=round(net_r, 4),
                acct_ret_pct=round(acct_ret, 4),
                effective_leverage=round(eff_lev, 3),
                fees_slip_1x_pct=round((fees_1x + 2.0 * slip) * 100.0, 4),
            )
        )
        in_pos = False
        pending_trail_exit_reason = ""
        ema9_cross_consec = 0

    for i in range(n):
        # 1. Execute pending next-bar-open entry (from bar i-1 signal close)
        if not in_pos and pending_entry_dir != 0:
            s_idx = pending_entry_sig_idx
            d = pending_entry_dir
            pending_entry_dir = 0
            pending_entry_sig_idx = -1

            # Only enter if bar i is still before hard flatten cutoff
            if utc_min[i] < hard_min:
                raw_open = opens[i]
                ent_px = raw_open * (1.0 + slip) if d == 1 else raw_open * (1.0 - slip)
                if d == 1:
                    sl_px = min(vwaps[s_idx], roll_low[s_idx]) - atr_buf * atr14s[s_idx]
                    r_dist = ent_px - sl_px
                else:
                    sl_px = max(vwaps[s_idx], roll_high[s_idx]) + atr_buf * atr14s[s_idx]
                    r_dist = sl_px - ent_px

                r_pct = (r_dist / ent_px) if ent_px > 0.0 else 0.0
                if r_dist > 0.0 and r_pct >= min_sl_pct:
                    in_pos = True
                    pos_dir = d
                    pos_regime = str(regimes[s_idx])
                    entry_idx = i
                    entry_exec = ent_px
                    initial_sl = sl_px
                    cur_sl = sl_px
                    risk_dist = r_dist
                    risk_pct = r_pct
                    tp1_price = (ent_px + tp1_r * r_dist) if d == 1 else (ent_px - tp1_r * r_dist)
                    tp1_hit = False
                    tp1_gross_1x = 0.0
                    tp1_net_1x = 0.0
                    tp1_fee_1x = 0.0
                    ema9_cross_consec = 0
                    pending_trail_exit_reason = ""

        # 2. Manage open position on bar i
        if in_pos:
            # 2a. Execute pending trailing exit from previous bar close at bar i open
            if pending_trail_exit_reason:
                _finalize_trade(i, opens[i], pending_trail_exit_reason)
            else:
                h_i = highs[i]
                l_i = lows[i]
                c_i = closes[i]

                # 2b. Intrabar SL vs TP1 check (conservative: if both hit in same bar, SL wins)
                if pos_dir == 1:
                    sl_touched = l_i <= cur_sl
                    tp1_touched = (not tp1_hit) and (h_i >= tp1_price)
                else:
                    sl_touched = h_i >= cur_sl
                    tp1_touched = (not tp1_hit) and (l_i <= tp1_price)

                if sl_touched:
                    exit_lbl = "BE_SL_AFTER_TP1" if tp1_hit else "INITIAL_SL"
                    _finalize_trade(i, cur_sl, exit_lbl)
                else:
                    if tp1_touched:
                        tp1_hit = True
                        tp1_gross_1x, tp1_net_1x, tp1_fee_1x = _leg_net_return_1x(
                            pos_dir, entry_exec, tp1_price, fee, slip
                        )
                        # Move runner stop loss immediately to breakeven
                        cur_sl = entry_exec

                    # 2c. Hard daily flatten at 23:55 UTC (5m before 00:00 UTC VWAP reset)
                    if utc_min[i] >= hard_min:
                        _finalize_trade(i, c_i, "HARD_EXIT_2355_UTC")
                    else:
                        # 2d. Evaluate trailing exit at bar i close -> executes at bar i+1 open
                        recross = (ema9s[i] < vwaps[i]) if pos_dir == 1 else (ema9s[i] > vwaps[i])
                        if recross:
                            pending_trail_exit_reason = "TRAIL_EMA9_VWAP_RECROSS"
                        elif is_ema9_trail:
                            across_ema9 = (c_i < ema9s[i]) if pos_dir == 1 else (c_i > ema9s[i])
                            if across_ema9:
                                ema9_cross_consec += 1
                            else:
                                ema9_cross_consec = 0
                            if ema9_cross_consec >= consec_req:
                                pending_trail_exit_reason = "TRAIL_EMA9_2_CLOSES"
                        else:
                            across_vwap = (c_i < vwaps[i]) if pos_dir == 1 else (c_i > vwaps[i])
                            if across_vwap:
                                pending_trail_exit_reason = "TRAIL_VWAP_CLOSE"

        # 3. If flat at bar i close, queue any signal for bar i+1 open
        if not in_pos and i < n - 1 and sig_dirs[i] != 0:
            pending_entry_dir = int(sig_dirs[i])
            pending_entry_sig_idx = i

    # Close any lingering position on the final bar of the dataset
    if in_pos:
        _finalize_trade(n - 1, closes[n - 1], "END_OF_DATA")

    return trades


def trades_to_dataframe(trades: list[TradeRecord]) -> pd.DataFrame:
    if not trades:
        return pd.DataFrame(
            columns=[
                "symbol", "direction", "entry_regime", "entry_ts", "exit_ts",
                "entry_utc", "exit_utc", "entry_year", "entry_price", "initial_sl",
                "tp1_price", "risk_pct", "tp1_hit", "exit_price_runner", "exit_reason",
                "hold_minutes", "gross_ret_1x_pct", "net_ret_1x_pct", "net_pnl_r",
                "acct_ret_pct", "effective_leverage", "fees_slip_1x_pct",
            ]
        )
    return pd.DataFrame([asdict(t) for t in trades])
