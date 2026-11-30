"""
v2 Zero-Lookahead Trade Simulator with:
  - Hard CHOP block (asserted at both strategy and execution layers)
  - Initial SL = wider of 1.5 * ATR(14) or 10-bar swing beyond VWAP
  - Hard Minimum Stop Distance Floor (>= 0.60%)
  - 6-bar cooldown after SL + Max 2 trades per symbol per UTC day
  - Delayed Breakeven at +1.5R
  - 3 Exit Profiles: `fixed_3r`, `partial_vwap_runner`, `chandelier_runner`
  - Configurable `hold_across_reset` (23:55 UTC flatten vs multi-day trend hold)
  - Exact Gross vs Net PnL, Fee Impact (% of 1R), and intrabar MFE / MAE (in R)
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd

from .v2_config import V2BacktestConfig
from .v2_regime import REGIME_CHOP


@dataclass
class V2TradeRecord:
    symbol: str
    timeframe: str
    setup: str
    exit_profile: str
    hold_across_reset: bool
    direction: str
    entry_regime: str
    entry_ts: int
    exit_ts: int
    entry_utc: str
    exit_utc: str
    entry_year: int
    entry_raw: float
    entry_exec: float
    initial_sl: float
    risk_pct: float
    tp1_hit: bool
    be_moved: bool
    exit_price_runner_raw: float
    exit_reason: str
    hold_minutes: float
    gross_ret_1x_pct: float
    net_ret_1x_pct: float
    gross_pnl_r: float
    net_pnl_r: float
    fee_impact_r: float
    acct_ret_pct: float
    effective_leverage: float
    mfe_r: float
    mae_r: float


def _leg_gross_and_net_1x(
    direction: int,
    entry_raw: float,
    exit_raw: float,
    fee_pct: float,
    slip_pct: float,
) -> tuple[float, float]:
    """
    Returns (gross_ret_1x_before_fees_and_slip, net_ret_1x_after_fees_and_slip).
    """
    if direction == 1:
        gross_ret = (exit_raw - entry_raw) / entry_raw
        ent_exec = entry_raw * (1.0 + slip_pct)
        ext_exec = exit_raw * (1.0 - slip_pct)
        net_raw = (ext_exec - ent_exec) / ent_exec
    else:
        gross_ret = (entry_raw - exit_raw) / entry_raw
        ent_exec = entry_raw * (1.0 - slip_pct)
        ext_exec = exit_raw * (1.0 + slip_pct)
        net_raw = (ent_exec - ext_exec) / ent_exec
    fee_cost = fee_pct * (1.0 + (ext_exec / ent_exec))
    return gross_ret, net_raw - fee_cost


def run_v2_symbol_backtest(
    df: pd.DataFrame,
    symbol: str,
    setup_name: str,
    bt_cfg: V2BacktestConfig = V2BacktestConfig(),
) -> tuple[list[V2TradeRecord], dict[str, int]]:
    """
    Simulates single-position execution per symbol on 5m or 15m frame.
    Returns (trades, stats_dict) where stats_dict tracks skipped tight SL, cooldown skips, etc.
    """
    stats = {
        "signals_seen": 0,
        "skipped_chop": 0,
        "skipped_tight_sl": 0,
        "skipped_cooldown": 0,
        "skipped_daily_cap": 0,
        "trades_taken": 0,
    }
    if df.empty or len(df) < 2:
        return [], stats

    n = len(df)
    exec_min = int(df["exec_minutes"].iloc[0]) if "exec_minutes" in df.columns else 5
    tf_label = f"{exec_min}m"

    ts = df["timestamp"].to_numpy(dtype=np.int64)
    utc_dt = df["utc_dt"].to_numpy()
    utc_sess = df["utc_session"].to_numpy()
    utc_min = df["utc_minute"].to_numpy(dtype=np.int32)
    opens = df["open"].to_numpy(dtype=np.float64)
    highs = df["high"].to_numpy(dtype=np.float64)
    lows = df["low"].to_numpy(dtype=np.float64)
    closes = df["close"].to_numpy(dtype=np.float64)
    vwaps = df["vwap"].to_numpy(dtype=np.float64)
    atr14s = df["atr14"].to_numpy(dtype=np.float64)
    regimes = df["regime"].to_numpy()
    sig_dirs = df["signal_dir"].to_numpy(dtype=np.int8)

    # Completed 15m reference columns for `partial_vwap_runner`
    m15_close_ts = (
        df["m15_close_ts"].to_numpy(dtype=np.float64)
        if "m15_close_ts" in df.columns
        else df["close_ts"].to_numpy(dtype=np.float64)
    )
    m15_close = (
        df["m15_close"].to_numpy(dtype=np.float64)
        if "m15_close" in df.columns
        else closes
    )
    m15_ema21 = (
        df["m15_ema21"].to_numpy(dtype=np.float64)
        if "m15_ema21" in df.columns
        else df["ema9"].to_numpy(dtype=np.float64)
    )
    m15_vwap = (
        df["m15_vwap"].to_numpy(dtype=np.float64)
        if "m15_vwap" in df.columns
        else vwaps
    )

    fee = float(bt_cfg.fee_pct_per_side)
    slip = float(bt_cfg.slippage_pct_per_side)
    sl_atr_m = float(bt_cfg.sl_atr_mult)
    swing_lb = int(bt_cfg.sl_swing_lookback)
    min_sl_pct = float(bt_cfg.min_sl_dist_pct)
    be_r = float(bt_cfg.delayed_be_r)
    exit_profile = str(bt_cfg.exit_profile)
    fixed_tp_r = float(bt_cfg.fixed_tp_r)
    partial_tp_r = float(bt_cfg.partial_tp_r)
    partial_frac = float(bt_cfg.partial_tp_fraction)
    runner_frac = 1.0 - partial_frac
    chand_mult = float(bt_cfg.chandelier_atr_mult)
    cooldown_bars = int(bt_cfg.sl_cooldown_bars)
    max_per_day = int(bt_cfg.max_trades_per_day)
    hold_reset = bool(bt_cfg.hold_across_reset)
    hard_min = int(bt_cfg.hard_exit_utc_minute)
    risk_per_trade_pct = float(bt_cfg.risk_per_trade_pct)
    max_lev = float(bt_cfg.max_leverage)

    roll_low = pd.Series(lows).rolling(swing_lb, min_periods=1).min().to_numpy(dtype=np.float64)
    roll_high = pd.Series(highs).rolling(swing_lb, min_periods=1).max().to_numpy(dtype=np.float64)

    trades: list[V2TradeRecord] = []

    in_pos = False
    pos_dir = 0
    pos_regime = ""
    entry_idx = -1
    entry_raw = 0.0
    entry_exec = 0.0
    initial_sl = 0.0
    cur_sl = 0.0
    risk_dist = 0.0
    risk_pct = 0.0
    be_trigger_px = 0.0
    be_moved = False
    tp1_price = 0.0
    tp1_hit = False
    tp1_gross_1x = 0.0
    tp1_net_1x = 0.0
    best_fav_px = 0.0
    mfe_r = 0.0
    mae_r = 0.0
    pending_trail_exit_reason = ""
    last_m15_ts_checked = -1.0

    # Pending entry from bar t close -> executes at bar t+1 open
    pending_dir = 0
    pending_sig_idx = -1

    cooldown_until_idx = -1
    daily_trade_counts: dict[Any, int] = {}

    def _finalize(exit_idx: int, runner_raw_px: float, reason: str) -> None:
        nonlocal in_pos, pending_trail_exit_reason, cooldown_until_idx
        g_run, n_run = _leg_gross_and_net_1x(pos_dir, entry_raw, runner_raw_px, fee, slip)
        if tp1_hit:
            gross_1x = partial_frac * tp1_gross_1x + runner_frac * g_run
            net_1x = partial_frac * tp1_net_1x + runner_frac * n_run
        else:
            gross_1x = g_run
            net_1x = n_run

        gross_r = gross_1x / risk_pct if risk_pct > 0.0 else 0.0
        net_r = net_1x / risk_pct if risk_pct > 0.0 else 0.0
        fee_imp_r = gross_r - net_r
        eff_lev = min((risk_per_trade_pct / 100.0) / risk_pct, max_lev) if risk_pct > 0.0 else 0.0
        acct_ret = net_1x * eff_lev * 100.0

        ent_dt = pd.Timestamp(utc_dt[entry_idx])
        ext_dt = pd.Timestamp(utc_dt[exit_idx])
        hold_m = max(0.0, float(ts[exit_idx] - ts[entry_idx]) / 60000.0)

        trades.append(
            V2TradeRecord(
                symbol=symbol,
                timeframe=tf_label,
                setup=setup_name,
                exit_profile=exit_profile,
                hold_across_reset=hold_reset,
                direction="LONG" if pos_dir == 1 else "SHORT",
                entry_regime=pos_regime,
                entry_ts=int(ts[entry_idx]),
                exit_ts=int(ts[exit_idx]),
                entry_utc=ent_dt.strftime("%Y-%m-%d %H:%M UTC"),
                exit_utc=ext_dt.strftime("%Y-%m-%d %H:%M UTC"),
                entry_year=int(ent_dt.year),
                entry_raw=round(entry_raw, 6),
                entry_exec=round(entry_exec, 6),
                initial_sl=round(initial_sl, 6),
                risk_pct=round(risk_pct * 100.0, 4),
                tp1_hit=bool(tp1_hit),
                be_moved=bool(be_moved),
                exit_price_runner_raw=round(runner_raw_px, 6),
                exit_reason=reason,
                hold_minutes=round(hold_m, 1),
                gross_ret_1x_pct=round(gross_1x * 100.0, 4),
                net_ret_1x_pct=round(net_1x * 100.0, 4),
                gross_pnl_r=round(gross_r, 4),
                net_pnl_r=round(net_r, 4),
                fee_impact_r=round(fee_imp_r, 4),
                acct_ret_pct=round(acct_ret, 4),
                effective_leverage=round(eff_lev, 3),
                mfe_r=round(mfe_r, 4),
                mae_r=round(mae_r, 4),
            )
        )
        if reason == "INITIAL_SL":
            cooldown_until_idx = exit_idx + cooldown_bars
        in_pos = False
        pending_trail_exit_reason = ""

    for i in range(n):
        # 1. Execute pending next-bar-open entry
        if not in_pos and pending_dir != 0:
            s_idx = pending_sig_idx
            d = pending_dir
            pending_dir = 0
            pending_sig_idx = -1

            reg_s = str(regimes[s_idx])
            day_key = utc_sess[i]
            if reg_s == REGIME_CHOP:
                stats["skipped_chop"] += 1
            elif i <= cooldown_until_idx:
                stats["skipped_cooldown"] += 1
            elif daily_trade_counts.get(day_key, 0) >= max_per_day:
                stats["skipped_daily_cap"] += 1
            elif (not hold_reset) and (utc_min[i] >= hard_min):
                pass
            else:
                e_raw = opens[i]
                e_exec = e_raw * (1.0 + slip) if d == 1 else e_raw * (1.0 - slip)
                if d == 1:
                    # Wider of 1.5 * ATR(14) or last 10-bar swing low beyond VWAP
                    atr_sl = e_raw - sl_atr_m * atr14s[s_idx]
                    struct_sl = min(vwaps[s_idx], roll_low[s_idx])
                    sl_px = min(atr_sl, struct_sl)
                    r_dist = e_raw - sl_px
                else:
                    atr_sl = e_raw + sl_atr_m * atr14s[s_idx]
                    struct_sl = max(vwaps[s_idx], roll_high[s_idx])
                    sl_px = max(atr_sl, struct_sl)
                    r_dist = sl_px - e_raw

                r_pct = (r_dist / e_raw) if e_raw > 0.0 else 0.0
                if r_dist <= 0.0 or r_pct < min_sl_pct:
                    stats["skipped_tight_sl"] += 1
                else:
                    in_pos = True
                    pos_dir = d
                    pos_regime = reg_s
                    entry_idx = i
                    entry_raw = e_raw
                    entry_exec = e_exec
                    initial_sl = sl_px
                    cur_sl = sl_px
                    risk_dist = r_dist
                    risk_pct = r_pct
                    be_trigger_px = (e_raw + be_r * r_dist) if d == 1 else (e_raw - be_r * r_dist)
                    be_moved = False
                    if exit_profile == "fixed_3r":
                        tp1_price = (e_raw + fixed_tp_r * r_dist) if d == 1 else (e_raw - fixed_tp_r * r_dist)
                    else:
                        tp1_price = (e_raw + partial_tp_r * r_dist) if d == 1 else (e_raw - partial_tp_r * r_dist)
                    tp1_hit = False
                    tp1_gross_1x = 0.0
                    tp1_net_1x = 0.0
                    best_fav_px = e_raw
                    mfe_r = 0.0
                    mae_r = 0.0
                    pending_trail_exit_reason = ""
                    last_m15_ts_checked = float(m15_close_ts[i]) if not np.isnan(m15_close_ts[i]) else -1.0
                    daily_trade_counts[day_key] = daily_trade_counts.get(day_key, 0) + 1
                    stats["trades_taken"] += 1

        # 2. Manage open position on bar i
        if in_pos:
            if pending_trail_exit_reason:
                _finalize(i, opens[i], pending_trail_exit_reason)
            else:
                h_i = highs[i]
                l_i = lows[i]
                c_i = closes[i]

                # Track exact MFE & MAE in R on every bar while open
                if pos_dir == 1:
                    fav_r = (h_i - entry_raw) / risk_dist
                    adv_r = (entry_raw - l_i) / risk_dist
                    if h_i > best_fav_px:
                        best_fav_px = h_i
                else:
                    fav_r = (entry_raw - l_i) / risk_dist
                    adv_r = (h_i - entry_raw) / risk_dist
                    if l_i < best_fav_px:
                        best_fav_px = l_i
                if fav_r > mfe_r:
                    mfe_r = fav_r
                if adv_r > mae_r:
                    mae_r = adv_r

                # Conservative intrabar precedence: check active SL FIRST before TP/BE upgrades
                sl_hit = (l_i <= cur_sl) if pos_dir == 1 else (h_i >= cur_sl)
                if sl_hit:
                    if exit_profile == "chandelier_runner" and be_moved and (
                        (pos_dir == 1 and cur_sl > entry_raw) or (pos_dir == -1 and cur_sl < entry_raw)
                    ):
                        reason_sl = "CHANDELIER_TRAIL_SL"
                    elif be_moved:
                        reason_sl = "BE_SL_AFTER_TP1" if tp1_hit else "BE_SL_AFTER_1_5R"
                    else:
                        reason_sl = "INITIAL_SL"
                    _finalize(i, cur_sl, reason_sl)
                else:
                    # Check delayed Breakeven trigger (+1.5R)
                    if not be_moved:
                        reached_be = (h_i >= be_trigger_px) if pos_dir == 1 else (l_i <= be_trigger_px)
                        if reached_be:
                            be_moved = True
                            cur_sl = entry_raw

                    # Profile 1: `fixed_3r` (full position closed at 1:3 R:R)
                    if exit_profile == "fixed_3r":
                        hit_3r = (h_i >= tp1_price) if pos_dir == 1 else (l_i <= tp1_price)
                        if hit_3r:
                            _finalize(i, tp1_price, "FIXED_3R_TP")

                    # Profile 2: `partial_vwap_runner` (35% booked at 1:2R + trail 65% behind completed 15m 21 EMA or VWAP)
                    elif exit_profile == "partial_vwap_runner":
                        if not tp1_hit:
                            hit_2r = (h_i >= tp1_price) if pos_dir == 1 else (l_i <= tp1_price)
                            if hit_2r:
                                tp1_hit = True
                                be_moved = True
                                cur_sl = entry_raw
                                tp1_gross_1x, tp1_net_1x = _leg_gross_and_net_1x(
                                    pos_dir, entry_raw, tp1_price, fee, slip
                                )
                        # Evaluate 15m trail ONLY after TP1 is hit and on a newly completed 15m candle
                        if tp1_hit and not np.isnan(m15_close_ts[i]) and m15_close_ts[i] > last_m15_ts_checked:
                            last_m15_ts_checked = float(m15_close_ts[i])
                            mc = m15_close[i]
                            me21 = m15_ema21[i]
                            mv = m15_vwap[i]
                            if not (np.isnan(me21) or np.isnan(mv)):
                                # Trail runner behind completed 15m 21 EMA or 15m VWAP (whichever is tighter/protective)
                                trail_lvl = max(me21, mv) if pos_dir == 1 else min(me21, mv)
                                breached_15m = (mc < trail_lvl) if pos_dir == 1 else (mc > trail_lvl)
                                if breached_15m:
                                    pending_trail_exit_reason = "TRAIL_15M_EMA21_VWAP"

                    # Profile 3: `chandelier_runner` (no partial cap; ratchet 2.5x ATR(14) stop after +1.5R)
                    elif exit_profile == "chandelier_runner":
                        if be_moved:
                            if pos_dir == 1:
                                chand_sl = best_fav_px - chand_mult * atr14s[i]
                                cur_sl = max(cur_sl, entry_raw, chand_sl)
                            else:
                                chand_sl = best_fav_px + chand_mult * atr14s[i]
                                cur_sl = min(cur_sl, entry_raw, chand_sl)

                    # Hard flatten 5m before 00:00 UTC reset (unless hold_across_reset=True)
                    if in_pos and (not hold_reset) and utc_min[i] >= hard_min:
                        _finalize(i, c_i, "HARD_EXIT_2355_UTC")

        # 3. If flat at bar i close, queue any signal for bar i+1 open
        if not in_pos and i < n - 1 and sig_dirs[i] != 0:
            stats["signals_seen"] += 1
            pending_dir = int(sig_dirs[i])
            pending_sig_idx = i

    if in_pos:
        _finalize(n - 1, closes[n - 1], "END_OF_DATA")

    return trades, stats


def v2_trades_to_df(trades: list[V2TradeRecord]) -> pd.DataFrame:
    if not trades:
        return pd.DataFrame(
            columns=[
                "symbol", "timeframe", "setup", "exit_profile", "hold_across_reset",
                "direction", "entry_regime", "entry_ts", "exit_ts", "entry_utc",
                "exit_utc", "entry_year", "entry_raw", "entry_exec", "initial_sl",
                "risk_pct", "tp1_hit", "be_moved", "exit_price_runner_raw",
                "exit_reason", "hold_minutes", "gross_ret_1x_pct", "net_ret_1x_pct",
                "gross_pnl_r", "net_pnl_r", "fee_impact_r", "acct_ret_pct",
                "effective_leverage", "mfe_r", "mae_r",
            ]
        )
    return pd.DataFrame([asdict(t) for t in trades])
