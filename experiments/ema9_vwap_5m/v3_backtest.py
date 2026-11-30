"""
v3 Zero-Lookahead Trade Simulator supporting:
  - Market next-bar-open entries (`Setup B-Unblocked`)
  - Passive resting Limit entries at 9 EMA (`Setup A-Limit`, 2-bar TTL, strictly pessimistic same-bar SL guard)
  - Dual friction modeling (`maker_limit` vs `taker_rt`)
  - Stop floor (`>= 0.80%` on 15m, `>= 1.20%` on 1H)
  - No-BE vs BE @ +2.0R
  - 3 Exit Profiles: `fixed_3r`, `fixed_4r`, `htf_ema_trail`
  - Hard CHOP zero-trade enforcement (`chop_trades == 0`)
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd

from .v2_regime import REGIME_CHOP
from .v3_config import V3BacktestConfig


@dataclass
class V3TradeRecord:
    symbol: str
    timeframe: str
    anchor: str
    setup: str
    friction_mode: str
    be_mode: str
    exit_profile: str
    direction: str
    entry_regime: str
    entry_ts: int
    exit_ts: int
    entry_utc: str
    exit_utc: str
    entry_year: int
    entry_raw: float
    initial_sl: float
    risk_pct: float
    be_moved: bool
    exit_price_raw: float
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


def _calc_gross_and_net(
    direction: int,
    entry_raw: float,
    exit_raw: float,
    is_maker_entry: bool,
    is_maker_exit: bool,
    bt_cfg: V3BacktestConfig,
) -> tuple[float, float]:
    """
    Computes (gross_ret_1x, net_ret_1x) with exact maker vs taker fee/slippage modeling:
      - Maker fill: `maker_fee_per_side` (0.02%), 0% slippage
      - Taker fill: `taker_fee_per_side` (0.05%) + `taker_slip_per_side` (0.02%)
    """
    if bt_cfg.friction_mode == "taker_rt":
        ent_fee, ent_slip = bt_cfg.taker_fee_per_side, bt_cfg.taker_slip_per_side
        ext_fee, ext_slip = bt_cfg.taker_fee_per_side, bt_cfg.taker_slip_per_side
    else:
        ent_fee = bt_cfg.maker_fee_per_side if is_maker_entry else bt_cfg.taker_fee_per_side
        ent_slip = 0.0 if is_maker_entry else bt_cfg.taker_slip_per_side
        ext_fee = bt_cfg.maker_fee_per_side if is_maker_exit else bt_cfg.taker_fee_per_side
        ext_slip = 0.0 if is_maker_exit else bt_cfg.taker_slip_per_side

    if direction == 1:
        gross_ret = (exit_raw - entry_raw) / entry_raw
        ent_exec = entry_raw * (1.0 + ent_slip)
        ext_exec = exit_raw * (1.0 - ext_slip)
        net_raw = (ext_exec - ent_exec) / ent_exec
    else:
        gross_ret = (entry_raw - exit_raw) / entry_raw
        ent_exec = entry_raw * (1.0 - ent_slip)
        ext_exec = exit_raw * (1.0 + ext_slip)
        net_raw = (ent_exec - ext_exec) / ent_exec

    fee_cost = ent_fee + ext_fee * (ext_exec / ent_exec)
    return gross_ret, net_raw - fee_cost


def run_v3_symbol_backtest(
    df: pd.DataFrame,
    symbol: str,
    setup_name: str,
    bt_cfg: V3BacktestConfig = V3BacktestConfig(),
) -> tuple[list[V3TradeRecord], dict[str, int]]:
    stats = {
        "signals_seen": 0,
        "skipped_chop": 0,
        "skipped_tight_sl": 0,
        "skipped_cooldown": 0,
        "skipped_daily_cap": 0,
        "limit_expired": 0,
        "same_bar_limit_sl": 0,
        "trades_taken": 0,
    }
    if df.empty or len(df) < 2:
        return [], stats

    n = len(df)
    exec_min = int(df["exec_minutes"].iloc[0]) if "exec_minutes" in df.columns else int(bt_cfg.exec_minutes)
    tf_label = "15m" if exec_min == 15 else "1H"
    min_sl_pct = bt_cfg.min_sl_dist_15m if exec_min == 15 else bt_cfg.min_sl_dist_1h
    max_per_day = bt_cfg.max_trades_per_day_15m if exec_min == 15 else bt_cfg.max_trades_per_day_1h
    be_lbl = "No-BE" if bt_cfg.be_trigger_r is None else f"BE@{bt_cfg.be_trigger_r:g}R"

    ts = df["timestamp"].to_numpy(dtype=np.int64)
    utc_dt = df["utc_dt"].to_numpy()
    utc_day = df["utc_day"].to_numpy()
    anchor_sess = df["anchor_session"].to_numpy()
    opens = df["open"].to_numpy(dtype=np.float64)
    highs = df["high"].to_numpy(dtype=np.float64)
    lows = df["low"].to_numpy(dtype=np.float64)
    closes = df["close"].to_numpy(dtype=np.float64)
    vwaps = df["vwap"].to_numpy(dtype=np.float64)
    atr14s = df["atr14"].to_numpy(dtype=np.float64)
    regimes = (
        df["signal_regime"].to_numpy()
        if "signal_regime" in df.columns
        else df["regime"].to_numpy()
    )
    structural_chops = (
        df["structural_chop"].to_numpy(dtype=bool)
        if "structural_chop" in df.columns
        else (regimes == REGIME_CHOP)
    )
    sig_dirs = df["signal_dir"].to_numpy(dtype=np.int8)
    limit_pxs = (
        df["limit_price"].to_numpy(dtype=np.float64)
        if "limit_price" in df.columns
        else np.full(n, np.nan, dtype=np.float64)
    )
    htf_close_ts = (
        df["htf_close_ts"].to_numpy(dtype=np.float64)
        if "htf_close_ts" in df.columns
        else np.full(n, np.nan, dtype=np.float64)
    )
    htf_close = (
        df["htf_close"].to_numpy(dtype=np.float64)
        if "htf_close" in df.columns
        else closes
    )
    htf_ema9 = (
        df["htf_ema9"].to_numpy(dtype=np.float64)
        if "htf_ema9" in df.columns
        else df["ema9"].to_numpy(dtype=np.float64)
    )
    htf_ema21 = (
        df["htf_ema21"].to_numpy(dtype=np.float64)
        if "htf_ema21" in df.columns
        else htf_ema9
    )

    # v3.1 Fix 4: Only flatten at anchor session reset when explicitly requested (`flatten_at_reset=True`).
    # Default `flatten_at_reset=False` lets multi-day 1H/Weekly and overnight Daily runners breathe.
    if bt_cfg.flatten_at_reset:
        utc_min = df["utc_minute"].to_numpy(dtype=np.int32)
        utc_wd = df["utc_weekday"].to_numpy(dtype=np.int32)
        last_bar_min = (24 * 60) - exec_min
        if bt_cfg.anchor == "weekly_vwap":
            is_reset_flatten_bar = (utc_wd == 6) & (utc_min >= last_bar_min)
        else:
            is_reset_flatten_bar = utc_min >= last_bar_min
    else:
        is_reset_flatten_bar = np.zeros(n, dtype=bool)

    roll_low = pd.Series(lows).rolling(int(bt_cfg.sl_swing_lookback), min_periods=1).min().to_numpy(dtype=np.float64)
    roll_high = pd.Series(highs).rolling(int(bt_cfg.sl_swing_lookback), min_periods=1).max().to_numpy(dtype=np.float64)

    trades: list[V3TradeRecord] = []

    in_pos = False
    pos_dir = 0
    pos_regime = ""
    pos_is_maker_entry = False
    entry_idx = -1
    entry_raw = 0.0
    initial_sl = 0.0
    cur_sl = 0.0
    risk_dist = 0.0
    risk_pct = 0.0
    tp_price = 0.0
    be_moved = False
    htf_trail_armed = False
    mfe_r = 0.0
    mae_r = 0.0
    pending_trail_reason = ""
    last_htf_ts_checked = -1.0

    # Pending order state (either 1-bar market next-open OR multi-bar resting passive limit)
    pend_active = False
    pend_dir = 0
    pend_sig_idx = -1
    pend_is_limit = False
    pend_limit_px = 0.0
    pend_sl_px = 0.0
    pend_regime = ""
    pend_expires_idx = -1

    cooldown_until_idx = -1
    daily_counts: dict[Any, int] = {}

    def _finalize(exit_idx: int, exit_raw_px: float, reason: str, is_maker_exit: bool) -> None:
        nonlocal in_pos, pending_trail_reason, cooldown_until_idx
        gross_1x, net_1x = _calc_gross_and_net(
            pos_dir, entry_raw, exit_raw_px, pos_is_maker_entry, is_maker_exit, bt_cfg
        )
        gross_r = gross_1x / risk_pct if risk_pct > 0.0 else 0.0
        net_r = net_1x / risk_pct if risk_pct > 0.0 else 0.0
        fee_imp_r = gross_r - net_r
        eff_lev = min((bt_cfg.risk_per_trade_pct / 100.0) / risk_pct, bt_cfg.max_leverage) if risk_pct > 0.0 else 0.0
        acct_ret = net_1x * eff_lev * 100.0

        ent_dt = pd.Timestamp(utc_dt[entry_idx])
        ext_dt = pd.Timestamp(utc_dt[exit_idx])
        hold_m = max(0.0, float(ts[exit_idx] - ts[entry_idx]) / 60000.0)

        trades.append(
            V3TradeRecord(
                symbol=symbol,
                timeframe=tf_label,
                anchor=bt_cfg.anchor,
                setup=setup_name,
                friction_mode=bt_cfg.friction_mode,
                be_mode=be_lbl,
                exit_profile=bt_cfg.exit_profile,
                direction="LONG" if pos_dir == 1 else "SHORT",
                entry_regime=pos_regime,
                entry_ts=int(ts[entry_idx]),
                exit_ts=int(ts[exit_idx]),
                entry_utc=ent_dt.strftime("%Y-%m-%d %H:%M UTC"),
                exit_utc=ext_dt.strftime("%Y-%m-%d %H:%M UTC"),
                entry_year=int(ent_dt.year),
                entry_raw=round(entry_raw, 6),
                initial_sl=round(initial_sl, 6),
                risk_pct=round(risk_pct * 100.0, 4),
                be_moved=bool(be_moved),
                exit_price_raw=round(exit_raw_px, 6),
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
            cooldown_until_idx = exit_idx + int(bt_cfg.sl_cooldown_bars)
        in_pos = False
        pending_trail_reason = ""

    def _open_position(
        bar_i: int,
        d: int,
        reg_s: str,
        e_raw: float,
        sl_px: float,
        is_maker_ent: bool,
    ) -> bool:
        nonlocal in_pos, pos_dir, pos_regime, pos_is_maker_entry, entry_idx, entry_raw
        nonlocal initial_sl, cur_sl, risk_dist, risk_pct, tp_price, be_moved, htf_trail_armed
        nonlocal mfe_r, mae_r, pending_trail_reason, last_htf_ts_checked

        r_dist = (e_raw - sl_px) if d == 1 else (sl_px - e_raw)
        r_pct = (r_dist / e_raw) if e_raw > 0.0 else 0.0
        if r_dist <= 0.0 or r_pct < min_sl_pct:
            stats["skipped_tight_sl"] += 1
            return False

        in_pos = True
        pos_dir = d
        pos_regime = reg_s
        pos_is_maker_entry = is_maker_ent
        entry_idx = bar_i
        entry_raw = e_raw
        initial_sl = sl_px
        cur_sl = sl_px
        risk_dist = r_dist
        risk_pct = r_pct
        tp_mult = 3.0 if bt_cfg.exit_profile == "fixed_3r" else (4.0 if bt_cfg.exit_profile == "fixed_4r" else 0.0)
        tp_price = ((e_raw + tp_mult * r_dist) if d == 1 else (e_raw - tp_mult * r_dist)) if tp_mult > 0.0 else 0.0
        be_moved = False
        htf_trail_armed = False
        mfe_r = 0.0
        mae_r = 0.0
        pending_trail_reason = ""
        last_htf_ts_checked = float(htf_close_ts[bar_i]) if not np.isnan(htf_close_ts[bar_i]) else -1.0
        daily_counts[utc_day[bar_i]] = daily_counts.get(utc_day[bar_i], 0) + 1
        stats["trades_taken"] += 1
        return True

    for i in range(n):
        filled_limit_this_bar = False

        # 1. Process pending entry (next-bar market OR resting passive limit)
        if not in_pos and pend_active:
            # Cancel resting order on expiry; only cancel on session rollover/flatten when `flatten_at_reset=True`
            sess_roll_cancel = bt_cfg.flatten_at_reset and (
                anchor_sess[i] != anchor_sess[pend_sig_idx] or is_reset_flatten_bar[i]
            )
            if sess_roll_cancel or i > pend_expires_idx:
                if pend_is_limit:
                    stats["limit_expired"] += 1
                pend_active = False
            elif pend_regime == REGIME_CHOP or structural_chops[pend_sig_idx]:
                stats["skipped_chop"] += 1
                pend_active = False
            elif i <= cooldown_until_idx:
                stats["skipped_cooldown"] += 1
                pend_active = False
            elif daily_counts.get(utc_day[i], 0) >= max_per_day:
                stats["skipped_daily_cap"] += 1
                pend_active = False
            else:
                if not pend_is_limit:
                    # Market entry at bar i open
                    e_raw = opens[i]
                    if pend_dir == 1:
                        sl_px = min(e_raw - bt_cfg.sl_atr_mult * atr14s[pend_sig_idx], min(vwaps[pend_sig_idx], roll_low[pend_sig_idx]))
                    else:
                        sl_px = max(e_raw + bt_cfg.sl_atr_mult * atr14s[pend_sig_idx], max(vwaps[pend_sig_idx], roll_high[pend_sig_idx]))
                    _open_position(i, pend_dir, pend_regime, e_raw, sl_px, is_maker_ent=False)
                    pend_active = False
                else:
                    # Passive Limit entry at `pend_limit_px`
                    touched = (lows[i] <= pend_limit_px) if pend_dir == 1 else (highs[i] >= pend_limit_px)
                    if touched:
                        # If bar opens already past limit price, fill at open; otherwise fill at exact passive limit price
                        if pend_dir == 1:
                            fill_px = min(opens[i], pend_limit_px)
                        else:
                            fill_px = max(opens[i], pend_limit_px)
                        opened = _open_position(i, pend_dir, pend_regime, fill_px, pend_sl_px, is_maker_ent=True)
                        pend_active = False
                        if opened:
                            filled_limit_this_bar = True
                    elif i == pend_expires_idx:
                        stats["limit_expired"] += 1
                        pend_active = False

        # 2. Manage open position on bar i
        if in_pos:
            if pending_trail_reason and not filled_limit_this_bar:
                _finalize(i, opens[i], pending_trail_reason, is_maker_exit=False)
            else:
                h_i = highs[i]
                l_i = lows[i]
                c_i = closes[i]

                if pos_dir == 1:
                    fav_r = (h_i - entry_raw) / risk_dist
                    adv_r = (entry_raw - l_i) / risk_dist
                else:
                    fav_r = (entry_raw - l_i) / risk_dist
                    adv_r = (h_i - entry_raw) / risk_dist
                if fav_r > mfe_r:
                    mfe_r = fav_r
                if adv_r > mae_r:
                    mae_r = adv_r

                # STRICT PESSIMISTIC INTRABAR GUARD:
                # Always check SL FIRST — including on the EXACT bar a passive limit filled!
                sl_hit = (l_i <= cur_sl) if pos_dir == 1 else (h_i >= cur_sl)
                if sl_hit:
                    if filled_limit_this_bar:
                        stats["same_bar_limit_sl"] += 1
                    reason_sl = "BE_SL" if be_moved else "INITIAL_SL"
                    _finalize(i, cur_sl, reason_sl, is_maker_exit=False)
                else:
                    # On the passive limit fill bar itself, never assume an optimistic same-bar TP hit
                    # (only evaluate TP / BE / trail cleanly starting after fill bar if limit filled intrabar,
                    # or check BE/TP on non-fill bars!)
                    if not filled_limit_this_bar:
                        # Optional BE move at +2.0R (or No-BE when be_trigger_r is None)
                        if bt_cfg.be_trigger_r is not None and not be_moved:
                            if fav_r >= float(bt_cfg.be_trigger_r):
                                be_moved = True
                                cur_sl = entry_raw

                        if bt_cfg.exit_profile in ("fixed_3r", "fixed_4r"):
                            tp_hit = (h_i >= tp_price) if pos_dir == 1 else (l_i <= tp_price)
                            if tp_hit:
                                _finalize(
                                    i,
                                    tp_price,
                                    "FIXED_3R_TP" if bt_cfg.exit_profile == "fixed_3r" else "FIXED_4R_TP",
                                    is_maker_exit=True,
                                )
                        elif bt_cfg.exit_profile in ("htf_ema_trail", "htf_ema9_trail", "htf_ema21_trail"):
                            if not htf_trail_armed and fav_r >= float(bt_cfg.htf_trail_arm_r):
                                htf_trail_armed = True
                            if htf_trail_armed and not np.isnan(htf_close_ts[i]) and htf_close_ts[i] > last_htf_ts_checked:
                                last_htf_ts_checked = float(htf_close_ts[i])
                                hc = htf_close[i]
                                use_ema21 = bt_cfg.exit_profile == "htf_ema21_trail"
                                he = htf_ema21[i] if use_ema21 else htf_ema9[i]
                                if not np.isnan(he):
                                    breached = (hc < he) if pos_dir == 1 else (hc > he)
                                    if breached:
                                        pending_trail_reason = "HTF_EMA21_TRAIL" if use_ema21 else "HTF_EMA9_TRAIL"

                    # Flatten cleanly at end of anchor session ONLY when `flatten_at_reset=True`
                    if in_pos and bt_cfg.flatten_at_reset and is_reset_flatten_bar[i]:
                        _finalize(i, c_i, "ANCHOR_RESET_FLATTEN", is_maker_exit=False)

        # 3. Queue new signal at bar i close (only if flat and no active resting order)
        if not in_pos and not pend_active and i < n - 1 and sig_dirs[i] != 0 and (not is_reset_flatten_bar[i]):
            stats["signals_seen"] += 1
            d_sig = int(sig_dirs[i])
            reg_sig = str(regimes[i])
            if bt_cfg.entry_execution == "passive_limit":
                lpx = float(limit_pxs[i])
                if not np.isnan(lpx) and lpx > 0.0:
                    if d_sig == 1:
                        sl_p = min(lpx - bt_cfg.sl_atr_mult * atr14s[i], min(vwaps[i], roll_low[i]))
                    else:
                        sl_p = max(lpx + bt_cfg.sl_atr_mult * atr14s[i], max(vwaps[i], roll_high[i]))
                    pend_active = True
                    pend_dir = d_sig
                    pend_sig_idx = i
                    pend_is_limit = True
                    pend_limit_px = lpx
                    pend_sl_px = sl_p
                    pend_regime = reg_sig
                    pend_expires_idx = i + int(bt_cfg.limit_ttl_bars)
            else:
                pend_active = True
                pend_dir = d_sig
                pend_sig_idx = i
                pend_is_limit = False
                pend_limit_px = 0.0
                pend_sl_px = 0.0
                pend_regime = reg_sig
                pend_expires_idx = i + 1

    if in_pos:
        _finalize(n - 1, closes[n - 1], "END_OF_DATA", is_maker_exit=False)

    return trades, stats


def v3_trades_to_df(trades: list[V3TradeRecord]) -> pd.DataFrame:
    if not trades:
        return pd.DataFrame(
            columns=[
                "symbol", "timeframe", "anchor", "setup", "friction_mode", "be_mode",
                "exit_profile", "direction", "entry_regime", "entry_ts", "exit_ts",
                "entry_utc", "exit_utc", "entry_year", "entry_raw", "initial_sl",
                "risk_pct", "be_moved", "exit_price_raw", "exit_reason", "hold_minutes",
                "gross_ret_1x_pct", "net_ret_1x_pct", "gross_pnl_r", "net_pnl_r",
                "fee_impact_r", "acct_ret_pct", "effective_leverage", "mfe_r", "mae_r",
            ]
        )
    return pd.DataFrame([asdict(t) for t in trades])
