"""
Signal monitor: scans the watchlist with EVERY registered strategy (see strategies.py) on the last
CLOSED candle and e-mails each NEW signal once, tagged with the strategy name. Used by the app
(while it is open, plus its 24/7 background thread) and by signal_scanner.py (standalone loop).
It never places orders unless AutoTrade is explicitly enabled.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time

from datetime import datetime

import coindcx_engine as eng
import email_notifier
import strategies as strat_registry

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache", "alert_state.json")
MTF_POSITION_STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache", "mtf_position_state.json")
DEFAULT_WATCHLIST = list(eng.HIGH_VOL_FUTURES_UNIVERSE)
COOLDOWN_MIN = 60          # per strategy + pair + direction, plus pair-level anti-spam guard
SAME_SETUP_LOCK_MIN = 240  # 4h deduplication lock for the same setup / price zone in the same direction
MAX_DAILY_ALERTS_PER_PAIR = 3
MAX_DAILY_PORTFOLIO_TRADES = 999
MAX_CONCURRENT_PORTFOLIO_TRADES = int(getattr(eng, "MAX_CONCURRENT_TRADES", 1) or 1)  # Variation C: 1-slot full-wallet @ 5x
_STATE_SCHEMA_VERSION = 3
_SCAN_LOCK = sys.__dict__.setdefault("_signal_monitor_scan_lock", threading.Lock())
_LAST_SCAN_CACHE = sys.__dict__.setdefault("_signal_monitor_last_scan", {"ts": 0.0, "results": []})


_MEM_STATE = sys.__dict__.setdefault("_signal_monitor_state_mem", {"_schema_version": _STATE_SCHEMA_VERSION})


def _canon_pair(p: str) -> str:
    """Normalizes any CoinDCX/Binance pair string ('B-INJ_USDT', 'INJUSDT', 'I-INJ_INR') to its base symbol ('INJ')."""
    if not p:
        return ""
    s = str(p).upper().strip()
    for pref in ("B-", "I-"):
        if s.startswith(pref):
            s = s[len(pref):]
    for suf in ("_USDT", "USDT", "_INR", "INR"):
        if s.endswith(suf) and len(s) > len(suf):
            s = s[:-len(suf)]
            break
    return s.replace("_", "").replace("-", "")


def _load() -> dict:
    merged = dict(_MEM_STATE)
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                merged.update(data)
    except Exception:
        pass
    merged["_schema_version"] = _STATE_SCHEMA_VERSION
    _MEM_STATE.update(merged)
    return merged


def _save(state: dict) -> None:
    state["_schema_version"] = _STATE_SCHEMA_VERSION
    _MEM_STATE.update(state)
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        tmp_path = f"{STATE_FILE}.tmp.{os.getpid()}"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(tmp_path, STATE_FILE)
    except Exception:
        pass


def load_all_mtf_position_states() -> dict:
    """Reads all persisted MTF_SPLIT_4H_1D open position states directly from disk JSON (restart-safe)."""
    try:
        if os.path.exists(MTF_POSITION_STATE_FILE):
            with open(MTF_POSITION_STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
    except Exception:
        pass
    return {}


def get_mtf_position_state(pair: str) -> dict | None:
    """Returns persisted MTF_SPLIT_4H_1D state for `pair` across app restarts, or None."""
    if not pair:
        return None
    all_st = load_all_mtf_position_states()
    rec = all_st.get(str(pair))
    return dict(rec) if isinstance(rec, dict) else None


def save_mtf_position_state(
    pair: str,
    *,
    scaled_out: bool,
    runner_be_price: float,
    initial_sl: float,
    leverage_used: int,
    entry_ts: float,
    direction: str = "",
    entry_price: float = 0.0,
    scale_out_px: float = 0.0,
) -> dict:
    """
    Atomically persists open `MTF_SPLIT_4H_1D` position state to JSON so an app restart
    never double-scales out or loses runner trailing / breakeven / initial SL / leverage state.
    """
    all_st = load_all_mtf_position_states()
    prev = all_st.get(str(pair)) if isinstance(all_st.get(str(pair)), dict) else {}
    rec = {
        "pair": str(pair),
        "strategy_id": "mtf_ema50_1d_4h_1h",
        "tp1_order_id": "MTF_SPLIT_4H_1D",
        "direction": str(direction or prev.get("direction", "")).upper(),
        "entry_price": float(entry_price or prev.get("entry_price", 0.0) or 0.0),
        "scaled_out": bool(scaled_out),
        "runner_be_price": float(runner_be_price or 0.0),
        "initial_sl": float(initial_sl or prev.get("initial_sl", 0.0) or 0.0),
        "leverage_used": int(leverage_used or prev.get("leverage_used", 5) or 5),
        "entry_ts": float(entry_ts or prev.get("entry_ts", 0.0) or time.time()),
        "scale_out_px": float(scale_out_px or prev.get("scale_out_px", 0.0) or 0.0),
        "updated_at": time.time(),
    }
    all_st[str(pair)] = rec
    try:
        os.makedirs(os.path.dirname(MTF_POSITION_STATE_FILE), exist_ok=True)
        tmp_path = f"{MTF_POSITION_STATE_FILE}.tmp.{os.getpid()}"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(all_st, f, indent=2)
        os.replace(tmp_path, MTF_POSITION_STATE_FILE)
    except Exception:
        pass
    return rec


def clear_mtf_position_state(pair: str = None) -> None:
    """Removes closed `MTF_SPLIT_4H_1D` position state from persistent JSON store."""
    all_st = load_all_mtf_position_states()
    if pair is None:
        all_st = {}
    else:
        all_st.pop(str(pair), None)
    try:
        os.makedirs(os.path.dirname(MTF_POSITION_STATE_FILE), exist_ok=True)
        tmp_path = f"{MTF_POSITION_STATE_FILE}.tmp.{os.getpid()}"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(all_st, f, indent=2)
        os.replace(tmp_path, MTF_POSITION_STATE_FILE)
    except Exception:
        pass


def enabled_strategy_ids() -> list:
    """Returns strategy IDs for the active AutoTrade / Scanner mode, optionally overridden by ENABLED_STRATEGIES."""
    env = os.getenv("ENABLED_STRATEGIES", "").strip()
    all_ids = [s.id for s in strat_registry.list_strategies()]
    if env:
        wanted = [x.strip() for x in env.split(",") if x.strip()]
        matched = [i for i in all_ids if i in wanted]
        if matched:
            return matched
    auto_cfg = eng.get_autotrade_config()
    auto_mode = strat_registry.resolve_autotrade_mode(auto_cfg.get("autotrade_strategy_mode"))
    return strat_registry.autotrade_mode_strategy_ids(auto_mode)


def _autotrade_signal_eligible(strategy_id: str, direction: str, auto_mode: str, pair: str = "") -> bool:
    """Checks whether a confirmed signal satisfies the Sidebar AutoTrade Strategy selection (AB-3 aware)."""
    # Manual-only strategies (e.g. 15m 21 EMA + VWAP) are NEVER AutoTrade-eligible!
    if strategy_id == "ema9_vwap_15m" or getattr(strat_registry.get_strategy(strategy_id), "manual_only", False):
        return False
    m = strat_registry.resolve_autotrade_mode(auto_mode)
    d = str(direction or "").upper()
    if m == "mtf_ema50_1d_4h_1h":
        if strategy_id == "box_theory":
            return bool(eng.get_autotrade_config().get("box_autotrade_enabled", False))
        if strategy_id != "mtf_ema50_1d_4h_1h":
            return False
        if pair:
            allowed_bases = {_canon_pair(x) for x in strat_registry.mtf_allowed_autotrade_pairs()}
            return _canon_pair(pair) in allowed_bases
        return True
    if m == "box_fixed_rr":
        return strategy_id == "box_fixed_rr"
    if m == "box_theory":
        return strategy_id == "box_theory"
    if m == "ema50_200":
        return strategy_id == "ema50_200"
    if m == "box_plus_ema50_200_bear":
        return (strategy_id == "box_theory") or (strategy_id == "ema50_200" and d == "SHORT")
    if m == "box_plus_ema50_200_both":
        return strategy_id in ("box_theory", "ema50_200")
    if m == "ema_cross_trend":
        return strategy_id == "ema_cross_trend"
    if m == getattr(strat_registry, "ROUTER_MODE_ID", "weekly_auto_router"):
        return strat_registry.router_allows(strategy_id, pair)[0] if pair else False
    if m in getattr(strat_registry, "WEEKLY_MODES", ()):
        return strat_registry.weekly_mode_allows(m, strategy_id, pair, d)[0] if pair else False
    if m == "box_plus_ema50_200_regime":
        if strategy_id == "box_theory":
            return True  # Daemon v33: Box Sweep active in all 3 regimes
        if strategy_id == "ema50_200":
            reg = str(eng.compute_market_regime().get("regime", "RANGING_CHOP"))
            return (reg == "STRONG_DOWNTREND" and d == "SHORT") or (reg == "STRONG_UPTREND" and d == "LONG")
        return False
    return strategy_id == strat_registry.DEFAULT_STRATEGY_ID


def scan_pair(pair: str, margin_inr: float, leverage: int, usd_inr: float, strategy_id: str = "box_theory"):
    s = strat_registry.get_strategy(strategy_id)
    levels = s.compute_levels(pair)
    if not levels:
        return None
    return s.evaluate_signal(pair, levels, margin_inr, leverage, usd_inr)


def _state_key(strategy_id: str, pair: str, sig: dict) -> str:
    base = f"{pair}|{sig['signal_kind']}|{sig['signal']}"
    return base if strategy_id == strat_registry.DEFAULT_STRATEGY_ID else f"{strategy_id}|{base}"


def _note(strategy_id: str, sig: dict) -> str:
    e1 = sig.get("entry", 0.0)
    e2 = float(sig.get("entry2_sweep", 0.0) or 0.0)
    sl_px = float(sig.get("stop_loss", 0.0) or 0.0)
    tp1 = sig.get("tp1", 0.0)
    tp2 = sig.get("tp2", 0.0)
    if strategy_id in getattr(strat_registry, "MTF_EMA50_STRATEGIES", ()):
        return (
            f"MTF 50 EMA Trend Plan (1D Bias + 4H Pullback + 1H Sniper): Enter at ${e1:,.4f} with tight 4H swing SL. "
            f"Split Trailing Exit: close 50% when 2 consecutive 4H candles close across the 4H 50 EMA (+ move SL to breakeven), "
            f"and trail the remaining 50% Runner until a completed 1D candle closes across the 1D 50 EMA."
        )
    if strategy_id in getattr(strat_registry, "FIXED_SL_NO_TRAIL_STRATEGIES", ("box_fixed_rr",)) or sig.get("fixed_sl_no_trail"):
        return (
            f"Box Fixed 1:3 R:R Plan: Place 100% Maker Limit @ ${e1:,.4f} | "
            f"Fixed Structural SL @ ${sl_px:,.4f} (beyond SH/SL, NO breakeven trail) | "
            f"Fixed 100% 1:3 R:R Take Profit @ ${tp2:,.4f} | Daily TP/SL Lock active after exit."
        )
    if sig.get("single_tp_only") or str(sig.get("signal_kind") or "") == "BROKEN_BOX_RETEST":
        return (
            f"Broken-Box Single-TP Plan (2x 30m Break + Buf): Place 100% Maker Limit @ ${e1:,.4f} | "
            f"Initial SL @ ${sl_px:,.4f} (0.5% from pre-shift RH/RL) | "
            f"Step-Trail: +1R->BE(+0.25%), +1.5R->+0.5R, +2R->+1R | "
            f"Single 100% Take Profit @ ${tp2:,.4f} (next 30d sweep/rejection level, no partial TP1)."
        )
    if e2 > 0:
        return (
            f"2-Entry + Runner Plan: Enter 50% (Tranche 1) at ${e1:,.2f} and place an equal 50% Limit Order (Tranche 2) "
            f"at the Sweep Level (${e2:,.2f}). Book 50% early profit at TP1 (${tp1:,.2f}) & lock SL in profit; "
            f"hold the remaining 50% Runner to TP2 (${tp2:,.2f})!"
        )
    return (
        f"100% Single-Slot Maker Limit + Structural Runner Plan: Place 100% Slot Maker Limit Order at ${e1:,.2f}. "
        f"Book 50% early profit at TP1 (${tp1:,.2f}) & lock SL in profit; "
        f"ratchet SL to TP1 halfway to TP2 and hold the remaining 50% Runner to TP2 (${tp2:,.2f})!"
    )


def scan_and_alert(pairs=None, margin_inr: float = None, leverage: int = 10, usd_inr: float = 85.0,
                   send: bool = True, strategy_ids=None, autotrade: bool = None) -> list:
    """
    Scans high-volatility crypto futures pairs (ordered by live 24h volatility) at 10x leverage:
      1. Suppresses alerts and trades for any asset ALREADY in an active Live CoinDCX trade (`open_live_pairs`).
      2. Enforces '1 Crypto at a Time' so 50% of the single-trade margin is always reserved for Entry 2 @ Sweep.
      3. Sends email alert for the highest-priority confirmed signal when the portfolio slot is free.
      4. When AutoTrade is toggled ON in the Sidebar, automatically executes the 2-Entry + Runner setup
         using the user's configured Single-Trade Margin out of the Futures Wallet.
    """
    if hasattr(eng, "_check_and_kill_obsolete_daemon"):
        eng._check_and_kill_obsolete_daemon()
    auto_cfg = eng.get_autotrade_config()
    auto_mode = strat_registry.resolve_autotrade_mode(auto_cfg.get("autotrade_strategy_mode"))
    if margin_inr is None or margin_inr <= 0:
        margin_inr = float(auto_cfg.get("single_trade_margin_inr", 100000.0))
    if leverage is None or leverage <= 0:
        leverage = int(auto_cfg.get("leverage", 10))
    if autotrade is None:
        if eng.is_experiment_environment():
            autotrade = False
        elif eng.is_staging_environment():
            autotrade = bool(auto_cfg.get("paper_autotrade_enabled", True))
        else:
            autotrade = bool(auto_cfg.get("enabled", False))
    # Always honor saved `email_alerts_enabled` setting (defaults to False on staging & Experiment so neither duplicates main emails)
    _non_live_env = eng.is_staging_environment() or eng.is_experiment_environment()
    email_cfg_enabled = bool(auto_cfg.get("email_alerts_enabled", False if _non_live_env else True))
    send = bool(send) and email_cfg_enabled

    # Dual AutoTrade flag: `autotrade` gates MTF V1a; `box_autotrade` independently gates Box Sweep (all-12 coins)
    box_autotrade_on = bool(auto_cfg.get("box_autotrade_enabled", False))
    any_autotrade_on = bool(autotrade) or (auto_mode == "mtf_ema50_1d_4h_1h" and box_autotrade_on)
    if not pairs:
        if auto_mode == "mtf_ema50_1d_4h_1h" and not box_autotrade_on:
            pairs = list(strat_registry.mtf_allowed_autotrade_pairs())
        else:
            pairs = eng.get_high_volatility_watchlist(top_n=12)
    else:
        # Rank user-supplied pairs by live 24h volatility so highest-volatility movers get first priority
        vol_order = {m["pair"]: idx for idx, m in enumerate(eng.fetch_top_volatility_movers(pairs, top_n=len(pairs)))}
        pairs = sorted(list(pairs), key=lambda p: vol_order.get(p, 999))

    strategy_ids = list(strategy_ids or enabled_strategy_ids())
    if auto_mode == "mtf_ema50_1d_4h_1h" and box_autotrade_on and "box_theory" not in strategy_ids:
        strategy_ids.append("box_theory")
    today_ist = datetime.now(eng.IST).strftime("%Y-%m-%d")
    is_daemon_thread = threading.current_thread().name.startswith("CryptoTradeAssistantDaemon")

    # Fast-path for UI threads: if _SCAN_LOCK is busy or last scan was < 50s ago, return cached results in 0ms!
    if not is_daemon_thread and _LAST_SCAN_CACHE.get("results"):
        cache_age = time.time() - float(_LAST_SCAN_CACHE.get("ts", 0.0))
        if cache_age < 50.0 or _SCAN_LOCK.locked():
            return list(_LAST_SCAN_CACHE["results"])

    with _SCAN_LOCK:
        state = _load()
        results = []
        slot_status = eng.get_active_portfolio_trade_status(manage_exchange=is_daemon_thread)
        portfolio_occupied = bool(slot_status.get("is_occupied", False))
        active_Slot_pair = slot_status.get("active_pair")
        autotrade_daily_key = f"AUTOTRADE_DAILY_COUNT|{today_ist}"
        autotrade_daily_count = int(state.get(autotrade_daily_key, 0))
        _is_stg_scan = bool(eng.is_staging_environment())
        max_slots_now = int(
            eng.get_effective_max_concurrent_trades()
            if hasattr(eng, "get_effective_max_concurrent_trades")
            else MAX_CONCURRENT_PORTFOLIO_TRADES
        )

        # Collect all pairs currently in a Live CoinDCX position, resting Entry Limit order, or active App Trade Lock
        # (normalized by base symbol via `_canon_pair` so `B-INJ_USDT` == `I-INJ_INR` == `INJUSDT`)
        open_live_pairs = set()
        open_live_bases = set()
        for _ap in (slot_status.get("active_pairs") or ([active_Slot_pair] if active_Slot_pair else [])):
            if _ap:
                open_live_pairs.add(_ap)
                open_live_bases.add(_canon_pair(_ap))
        if int(slot_status.get("count", len(open_live_bases)) or len(open_live_bases)) >= max_slots_now:
            portfolio_occupied = True
            if not active_Slot_pair:
                active_Slot_pair = next(iter(open_live_pairs), None)

        live_pos_verified = _is_stg_scan
        if not _is_stg_scan:
            try:
                if is_daemon_thread or send:
                    # Whenever `send=True` (email alerts enabled), ALWAYS perform a synchronous live check
                    # (`return_none_on_error=True`) so a cold cache or transient HTTP 401 can NEVER send emails
                    # while a live trade is actually open on CoinDCX!
                    live_pos_list = eng._fetch_coindcx_active_positions_sync(return_none_on_error=True)
                    if live_pos_list is not None:
                        live_pos_verified = True
                    else:
                        # Fallback to cached positions if available; if still unverified, fail-closed on email sending
                        live_pos_list = eng._ACTIVE_POSITIONS_CACHE.get("data") or []
                else:
                    live_pos_list = eng.fetch_coindcx_active_positions() or []
                    live_pos_verified = True

                for pos in (live_pos_list or []):
                    if isinstance(pos, dict) and pos.get("pair"):
                        p_raw = pos["pair"]
                        open_live_pairs.add(p_raw)
                        open_live_bases.add(_canon_pair(p_raw))
                        if len(open_live_bases) >= max_slots_now:
                            portfolio_occupied = True
                            active_Slot_pair = p_raw

                # Also count unfilled resting Entry Limit Orders on CoinDCX toward the slot cap (prevents extra concurrent trade race)
                if (is_daemon_thread or autotrade) and hasattr(eng, "get_open_entry_limit_orders"):
                    _w_chk = eng.fetch_coindcx_futures_balance(force_refresh=False) or {}
                    if _w_chk.get("is_live_api"):
                        for _eo in (eng.get_open_entry_limit_orders(live_positions=live_pos_list, cfg=auto_cfg) or []):
                            _ep_pair = _eo.get("pair")
                            if _ep_pair:
                                open_live_pairs.add(_ep_pair)
                                open_live_bases.add(_canon_pair(_ep_pair))
                                if len(open_live_bases) >= max_slots_now:
                                    portfolio_occupied = True
                                    active_Slot_pair = _ep_pair
            except Exception:
                pass

        # Live & Staging-Paper 5% Daily Loss Stop (SL Threshold): if hit, keep scanning/alerting but lock new AutoTrades until 05:30 AM IST Box refresh (00:00 UTC)!
        daily_stop_hit, daily_stop_msg = False, ""
        if autotrade and not eng.is_experiment_environment():
            try:
                _dl_w = eng.get_paper_wallet_snapshot(auto_cfg) if eng.is_staging_environment() else None
                daily_stop_hit, daily_stop_msg, _ = eng.check_live_daily_loss_stop(_dl_w)
            except Exception as e:
                print(f"[Daily Loss Stop Check Notice]: {e}")

        for pair in pairs:
            if is_daemon_thread:
                time.sleep(0.03)  # Yield GIL so Streamlit Tornado serves static JS assets immediately
            pair_base = _canon_pair(pair)
            pair_lock_key = f"PAIR_LOCK|{pair}"
            pair_last = state.get(pair_lock_key, {})
            email_daily_key = f"EMAIL_COUNT|{pair}|{today_ist}"
            email_daily_count = int(state.get(email_daily_key, 0))

            pair_primary_triggered = False
            for sid in strategy_ids:
                if sid in ("ema9_retest", "ema50_200") and pair_primary_triggered:
                    continue  # Fallback / continuation strategies only run when Box / primary yielded no setup on this pair
                s = strat_registry.get_strategy(sid)
                row = {
                    "pair": pair, "strategy_id": s.id, "strategy_name": s.name,
                    "signal": None, "emailed": False, "autotraded": False, "autotrade_error": ""
                }
                try:
                    sig = scan_pair(pair, margin_inr, leverage, usd_inr, s.id)
                except Exception as e:
                    results.append({**row, "message": f"scan error: {e}"})
                    continue
                row["signal"] = sig
                if not sig or sig["signal"] == "NEUTRAL":
                    results.append({**row, "message": "no signal"})
                    continue
                if bool(sig.get("manual_only")):
                    results.append({
                        **row, "signal": None,
                        "message": "manual-only setup (Rule A exhaustion counter-trend) — excluded from AutoTrade",
                    })
                    continue
                if auto_mode == getattr(strat_registry, "ROUTER_MODE_ID", "") and s.id in ("ema_cross_trend", "box_fixed_rr"):
                    _rt_ok, _rt_why = strat_registry.router_allows(s.id, pair)
                    if not _rt_ok:
                        results.append({**row, "signal": None, "message": f"paused by Weekly Auto Router ({_rt_why})"})
                        continue
                if auto_mode in getattr(strat_registry, "WEEKLY_MODES", ()) and s.id in ("box_theory", "ema50_200"):
                    _wk_ok, _wk_why = strat_registry.weekly_mode_allows(auto_mode, s.id, pair, sig.get("signal"))
                    if not _wk_ok:
                        results.append({**row, "signal": None, "message": f"paused by Weekly Trend mode ({_wk_why})"})
                        continue
                if sid in ("box_fixed_rr", "box_theory", "atr_reversal"):
                    pair_primary_triggered = True

                _is_fixed_rr_sig = bool(
                    sid in getattr(strat_registry, "FIXED_SL_NO_TRAIL_STRATEGIES", ("box_fixed_rr",))
                    or sig.get("fixed_sl_no_trail")
                )
                _is_single_tp_sig = bool(sig.get("single_tp_only")) or str(sig.get("signal_kind") or "") == "BROKEN_BOX_RETEST"
                _is_mtf_sig = sid in getattr(strat_registry, "MTF_EMA50_STRATEGIES", ())
                if (not _is_fixed_rr_sig) and (not _is_mtf_sig) and (not _is_single_tp_sig) and float(sig.get("roe_tp1", 0.0)) < 3.0:
                    results.append({**row, "message": f"skipped: TP ROE ({sig.get('roe_tp1')}%) < 3% minimum"})
                    continue

                # Skip duplicate same-strategy / opposite-direction trades on assets already active.
                # Same-direction cross-strategy entries (e.g. MTF + Box) pass through on Staging Paper only.
                _sig_dir_n = "LONG" if str(sig.get("signal", "")).upper() in ("LONG", "BUY") else "SHORT"
                _cur_locks_scan = eng._get_active_locks_map(auto_cfg) if hasattr(eng, "_get_active_locks_map") else {}
                _same_pair_blk = False
                if pair in open_live_pairs or (pair_base and pair_base in open_live_bases):
                    _matching_lks = [
                        v for k, v in _cur_locks_scan.items()
                        if _canon_pair(str(v.get("pair") or str(k).split("::")[0])) == pair_base
                        and bool(v.get("is_live_exchange")) == (not _is_stg_scan)
                    ]
                    if _is_stg_scan and _matching_lks:
                        _same_pair_blk = any(
                            str(v.get("strategy_id") or "box_theory") == sid
                            or (("LONG" if str(v.get("direction", "")).upper() in ("LONG", "BUY") else "SHORT") != _sig_dir_n)
                            for v in _matching_lks
                        )
                    else:
                        _same_pair_blk = True
                if _same_pair_blk:
                    results.append({
                        **row,
                        "message": f"skipped: {pair} is already in an active Live Trade"
                    })
                    continue

                if auto_mode == "box_plus_ema50_200_regime" and s.id in ("box_theory", "ema50_200"):
                    if not _autotrade_signal_eligible(s.id, sig.get("signal"), auto_mode):
                        reg_lbl = eng.compute_market_regime().get("label", "RANGING / CHOP")
                        results.append({**row, "signal": None, "message": f"paused by Regime-Adaptive mode ({reg_lbl})"})
                        continue

                # 1-Crypto-at-a-Time Guard: If any crypto is already active, do not alert/open another crypto
                if portfolio_occupied and active_Slot_pair and _canon_pair(active_Slot_pair) != pair_base:
                    results.append({
                        **row,
                        "message": f"{max_slots_now}-slot portfolio guard: {active_Slot_pair} is currently occupying max slots"
                    })
                    continue

                # Fail-Closed Email Guard: If CoinDCX API could not verify live positions on this tick, suppress email alerts
                if send and not live_pos_verified and os.getenv("COINDCX_API_KEY"):
                    results.append({
                        **row,
                        "message": "skipped email: waiting for CoinDCX live position verification"
                    })
                    continue

                key = _state_key(s.id, pair, sig)
                last = state.get(key, {})
                now_ts = time.time()
                is_new_candle = last.get("candle_ts") != sig["candle_ts"]
                cooled = (now_ts - last.get("sent_at", 0)) >= COOLDOWN_MIN * 60
                pair_cooled = (now_ts - pair_last.get("sent_at", 0)) >= COOLDOWN_MIN * 60

                # Same-setup deduplication: if same direction & entry within 0.8%, suppress duplicate email for 4 hours
                last_entry = float(last.get("entry", 0.0) or 0.0)
                cur_entry = float(sig.get("entry", 0.0) or 0.0)
                same_price_zone = (
                    last.get("direction") == sig["signal"]
                    and last_entry > 0
                    and cur_entry > 0
                    and (abs(cur_entry - last_entry) / cur_entry) < 0.008
                )
                same_setup_locked = same_price_zone and ((now_ts - last.get("sent_at", 0)) < SAME_SETUP_LOCK_MIN * 60)

                if not is_new_candle:
                    msg = "already alerted for this candle"
                elif same_setup_locked:
                    msg = "already alerted for this setup zone"
                elif not (cooled and pair_cooled):
                    msg = "on cooldown"
                else:
                    msg = "ready"

                emailed = False
                autotraded = False
                autotrade_error = ""
                already_autotraded_candle = (
                    last.get("candle_ts") == sig["candle_ts"] and bool(last.get("autotraded", False))
                )
                last_autotraded_at = float(last.get("autotraded_at", 0.0) or 0.0)
                already_autotraded_setup = (
                    bool(last.get("autotraded", False))
                    and same_price_zone
                    and ((now_ts - last_autotraded_at) < COOLDOWN_MIN * 60)
                )

                if (
                    send
                    and is_new_candle
                    and cooled
                    and pair_cooled
                    and not same_setup_locked
                    and email_daily_count < MAX_DAILY_ALERTS_PER_PAIR
                ):
                    emailed, msg = email_notifier.send_trade_email(
                        pair=pair, direction=sig["signal"], entry=sig["entry"], stop_loss=sig["stop_loss"],
                        tp1=sig["tp1"], tp2=sig["tp2"], margin_inr=sig["margin_inr"], leverage=sig["leverage"],
                        zone=sig.get("trigger_zone") or "", kind="SIGNAL", note=_note(s.id, sig),
                        strategy_name=s.name, strategy_id=s.id, trigger_reason=sig.get("trigger_reason", ""),
                        levels=sig.get("levels"), entry2_sweep=sig.get("entry2_sweep", 0.0))
                    if emailed:
                        now_sent = time.time()
                        state[key] = {
                            "candle_ts": sig["candle_ts"],
                            "sent_at": now_sent,
                            "direction": sig["signal"],
                            "entry": cur_entry,
                            "tp1": float(sig.get("tp1", 0.0) or 0.0),
                            "autotraded": already_autotraded_candle,
                            "autotraded_at": last_autotraded_at,
                        }
                        pair_last = {
                            "candle_ts": sig["candle_ts"],
                            "sent_at": now_sent,
                            "direction": sig["signal"],
                            "entry": cur_entry,
                            "strategy_id": s.id,
                        }
                        state[pair_lock_key] = pair_last
                        email_daily_count += 1
                        state[email_daily_key] = email_daily_count
                        _save(state)

                # If AutoTrade is toggled ON in Sidebar and no other coin is active, place the 2-Entry + Runner trade!
                # Even if a SIGNAL email was already sent earlier while AutoTrade was OFF, execute immediately
                # as long as this confirmed signal has not already been autotraded!
                _strat_auto_enabled = (
                    box_autotrade_on
                    if (auto_mode == "mtf_ema50_1d_4h_1h" and str(sig.get("strategy_id") or s.id) == "box_theory")
                    else bool(autotrade)
                )
                if any_autotrade_on and _strat_auto_enabled and daily_stop_hit:
                    autotrade_error = daily_stop_msg
                    msg = f"{msg} | 🛑 {daily_stop_msg}"
                elif (
                    _strat_auto_enabled
                    and _autotrade_signal_eligible(str(sig.get("strategy_id") or s.id), sig.get("signal"), auto_mode, pair)
                    and not portfolio_occupied
                    and not already_autotraded_candle
                    and not already_autotraded_setup
                    and autotrade_daily_count < MAX_DAILY_PORTFOLIO_TRADES
                ):
                    ok_auto, auto_msg, auto_meta = eng.execute_autotrade_two_entry_signal(
                        pair=pair, sig=sig, single_trade_margin_inr=margin_inr, leverage=leverage, usd_inr=usd_inr
                    )
                    autotraded = ok_auto
                    msg = f"{msg} | 🤖 {auto_msg}"
                    now_exec = time.time()
                    if ok_auto:
                        if s.id in getattr(strat_registry, "MTF_EMA50_STRATEGIES", ()):
                            _lk_m = (auto_meta or {}).get("lock") or {}
                            save_mtf_position_state(
                                pair,
                                scaled_out=bool(_lk_m.get("scaled_out", _lk_m.get("tp1_hit", False))),
                                runner_be_price=float(_lk_m.get("runner_be_price", 0.0) or 0.0),
                                initial_sl=float(_lk_m.get("initial_sl", _lk_m.get("stop_loss", sig.get("stop_loss", 0.0))) or 0.0),
                                leverage_used=int(_lk_m.get("leverage_used", _lk_m.get("leverage", sig.get("leverage_used", leverage))) or leverage),
                                entry_ts=float(_lk_m.get("entry_ts", _lk_m.get("opened_ts", now_exec)) or now_exec),
                                direction=str(sig.get("signal", "")),
                                entry_price=float(_lk_m.get("entry", cur_entry) or cur_entry),
                            )
                        open_live_pairs.add(pair)
                        open_live_bases.add(pair_base)
                        if len(open_live_bases) >= max_slots_now:
                            portfolio_occupied = True
                            active_Slot_pair = pair
                        state[key] = {
                            "candle_ts": sig["candle_ts"],
                            "sent_at": state.get(key, {}).get("sent_at", now_exec),
                            "direction": sig["signal"],
                            "entry": cur_entry,
                            "tp1": float(sig.get("tp1", 0.0) or 0.0),
                            "autotraded": True,
                            "autotraded_at": now_exec,
                        }
                        autotrade_daily_count += 1
                        state[autotrade_daily_key] = autotrade_daily_count
                        _save(state)
                        # Only send an EXECUTED email if `send` (24/7 Email Alerts) is ON and we did NOT already send a SIGNAL email on this tick!
                        if send and not emailed:
                            emailed, _ = email_notifier.send_trade_email(
                                pair=pair, direction=sig["signal"], entry=sig["entry"], stop_loss=sig["stop_loss"],
                                tp1=sig["tp1"], tp2=sig["tp2"], margin_inr=margin_inr, leverage=leverage,
                                zone=sig.get("trigger_zone") or "", kind="EXECUTED", note=auto_msg,
                                strategy_name=s.name, strategy_id=s.id, trigger_reason=sig.get("trigger_reason", ""),
                                levels=sig.get("levels"), entry2_sweep=sig.get("entry2_sweep", 0.0)
                            )
                    else:
                        autotrade_error = auto_msg
                results.append({**row, "emailed": emailed, "autotraded": autotraded, "autotrade_error": autotrade_error, "message": msg})
        _LAST_SCAN_CACHE["results"] = list(results)
        _LAST_SCAN_CACHE["ts"] = time.time()
        return results


MANUAL_SIGNAL_STRATEGIES: tuple[str, ...] = ("box_theory",)
_LAST_MANUAL_SCAN_CACHE = {"ts": 0.0, "results": []}


def scan_manual_trade_signals(
    pairs=None,
    margin_inr: float = None,
    leverage: int = 10,
    usd_inr: float = 85.0,
    send_emails: bool = False,
    strategy_ids=None,
    bypass_cache: bool = False,
) -> list:
    """
    Scans watchlist pairs for confirmed Manual Trade Signals strictly under exact `v23` Box Theory Sweep
    (Daily 50/200 EMA bias + Broken-Level Guard + Setup 0 Breakout/Breakdown-Retest Continuation +
    Shifted-Box Polarity Flip + Single-Slot Entry & 50% TP1 SL Lock).

    NEVER auto-executes trades. When called from the 24/7 background daemon thread while
    `manual_trade_enabled` is OFF, skips scanning and email alerts cleanly.
    """
    auto_cfg = eng.get_autotrade_config()
    auto_mode = strat_registry.resolve_autotrade_mode(auto_cfg.get("autotrade_strategy_mode"))
    is_daemon_thread = threading.current_thread().name.startswith("CryptoTradeAssistantDaemon")
    if is_daemon_thread and not bool(auto_cfg.get("manual_trade_enabled", False)):
        return []
    if margin_inr is None or margin_inr <= 0:
        margin_inr = float(auto_cfg.get("single_trade_margin_inr", 100000.0))
    if leverage is None or leverage <= 0:
        leverage = int(auto_cfg.get("leverage", 10))

    _non_live_env = eng.is_staging_environment() or eng.is_experiment_environment()
    email_cfg_enabled = bool(auto_cfg.get("email_alerts_enabled", False if _non_live_env else True))
    do_send = bool(send_emails) and email_cfg_enabled

    if not pairs:
        pairs = eng.get_high_volatility_watchlist(top_n=12)
    else:
        pairs = list(pairs)

    sids = tuple(strategy_ids) if strategy_ids else MANUAL_SIGNAL_STRATEGIES

    if not bypass_cache and not do_send and not is_daemon_thread and _LAST_MANUAL_SCAN_CACHE.get("results"):
        if (time.time() - float(_LAST_MANUAL_SCAN_CACHE.get("ts", 0.0))) < 45.0:
            return list(_LAST_MANUAL_SCAN_CACHE["results"])

    reg_info = {}
    try:
        reg_info = eng.compute_market_regime() or {}
    except Exception:
        reg_info = {"regime": "RANGING_CHOP", "label": "RANGING / CHOP"}
    cur_reg_lbl = str(reg_info.get("label", "RANGING / CHOP"))

    state = _load() if do_send else {}
    today_ist = datetime.now(eng.IST).strftime("%Y-%m-%d")
    now_ts = time.time()
    out = []

    for pair in pairs:
        if is_daemon_thread:
            time.sleep(0.02)
        for sid in sids:
            s = strat_registry.get_strategy(sid)
            try:
                levels = s.compute_levels(pair)
                if not levels:
                    continue
                if sid == "box_theory":
                    sig = s.evaluate_signal(pair, levels, margin_inr, leverage, usd_inr, allow_box_flip=True)
                else:
                    sig = s.evaluate_signal(pair, levels, margin_inr, leverage, usd_inr)
            except Exception:
                continue

            if not sig or sig.get("signal") not in ("LONG", "SHORT"):
                continue

            is_flip = bool(sig.get("is_box_flip", False))
            is_brk_cont = str(sig.get("signal_kind") or "") == "BREAKOUT_CONTINUATION"
            is_manual_strat = bool(sig.get("manual_only", False)) or bool(getattr(s, "manual_only", False)) or is_flip
            at_elig = (not is_manual_strat) and _autotrade_signal_eligible(sid, sig.get("signal"), auto_mode, pair)
            _man_lbl = strat_registry.active_manual_label()
            exec_tag = "🤖 AutoTrade + Manual" if at_elig else f"✋ Manual Only — {_man_lbl} (No AutoTrade)"
            if is_brk_cont:
                exec_tag = f"🔄 {_man_lbl} Breakout-Retest Continuation (Manual Only)"
            elif is_flip:
                exec_tag = f"🔄 {_man_lbl} Shifted-Box Polarity Flip (Manual Only)"
            elif sid == "ema9_vwap_15m":
                exec_tag = "✋ Manual Only (No AutoTrade)"
            elif not at_elig:
                exec_tag = f"✋ {_man_lbl} — Manual Only (No AutoTrade)"

            emailed = False
            email_msg = ""
            # Send manual trade signal email when enabled (deduplicated per candle & 4h price zone)
            # For AutoTrade-eligible signals, `scan_and_alert` already handles their email; here we
            # email Manual-Only signals (15m 21 EMA + VWAP, Shifted-Box Flip, and AB-3 paused Box/EMA setups)
            # so the user gets 100% coverage with zero duplicate emails!
            if do_send and (not at_elig):
                m_key = f"MANUAL_SIG|{sid}|{pair}|{sig.get('signal_kind', sid)}|{sig['signal']}"
                last = state.get(m_key, {})
                m_daily_key = f"MANUAL_EMAIL_COUNT|{pair}|{today_ist}"
                m_daily_cnt = int(state.get(m_daily_key, 0))
                cur_entry = float(sig.get("entry", 0.0) or 0.0)
                last_entry = float(last.get("entry", 0.0) or 0.0)
                is_new_candle = last.get("candle_ts") != sig.get("candle_ts")
                cooled = (now_ts - float(last.get("sent_at", 0.0) or 0.0)) >= COOLDOWN_MIN * 60
                same_zone = (
                    last.get("direction") == sig["signal"]
                    and last_entry > 0
                    and cur_entry > 0
                    and (abs(cur_entry - last_entry) / cur_entry) < 0.008
                )
                same_locked = same_zone and ((now_ts - float(last.get("sent_at", 0.0) or 0.0)) < SAME_SETUP_LOCK_MIN * 60)
                if is_new_candle and cooled and (not same_locked) and m_daily_cnt < MAX_DAILY_ALERTS_PER_PAIR:
                    note_txt = (
                        f"{exec_tag}. {_note(sid, sig)} "
                        f"Click below to review on Execute or Chart tab and place manually."
                    )
                    emailed, email_msg = email_notifier.send_trade_email(
                        pair=pair,
                        direction=sig["signal"],
                        entry=float(sig["entry"]),
                        stop_loss=float(sig["stop_loss"]),
                        tp1=float(sig["tp1"]),
                        tp2=float(sig["tp2"]),
                        margin_inr=float(sig.get("margin_inr") or margin_inr),
                        leverage=int(sig.get("leverage") or leverage),
                        zone=sig.get("trigger_zone") or "",
                        kind="MANUAL_SIGNAL",
                        note=note_txt,
                        strategy_name=s.name,
                        strategy_id=sid,
                        trigger_reason=sig.get("trigger_reason", ""),
                        levels=sig.get("levels"),
                        entry2_sweep=float(sig.get("entry2_sweep", 0.0) or 0.0),
                        manual_only=True,
                    )
                    if emailed:
                        state[m_key] = {
                            "candle_ts": sig.get("candle_ts"),
                            "sent_at": time.time(),
                            "direction": sig["signal"],
                            "entry": cur_entry,
                            "strategy_id": sid,
                        }
                        state[m_daily_key] = m_daily_cnt + 1
                        _save(state)

            out.append({
                "pair": pair,
                "strategy_id": sid,
                "strategy_name": s.name,
                "signal": sig,
                "autotrade_eligible": at_elig,
                "manual_only": not at_elig,
                "is_box_flip": is_flip,
                "execution_tag": exec_tag,
                "emailed": emailed,
                "email_msg": email_msg,
            })

    _LAST_MANUAL_SCAN_CACHE["results"] = list(out)
    _LAST_MANUAL_SCAN_CACHE["ts"] = time.time()
    return out
