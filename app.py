from __future__ import annotations
import os
import sys
import importlib
import traceback
import threading
import time
from datetime import datetime

# Guarantee repository root directory is in sys.path
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

import streamlit as st

# Sync Streamlit Cloud secrets into os.environ BEFORE backend modules initialize
try:
    import json as _json
    if hasattr(st, "secrets"):
        for _sec_k, _sec_v in st.secrets.items():
            if isinstance(_sec_v, (str, int, float, bool)):
                os.environ[str(_sec_k)] = str(_sec_v)
            elif hasattr(_sec_v, "items"):
                if str(_sec_k) == "gcp_service_account":
                    os.environ["GOOGLE_CREDENTIALS_JSON"] = _json.dumps(dict(_sec_v))
                for _sub_k, _sub_v in _sec_v.items():
                    if isinstance(_sub_v, (str, int, float, bool)) and str(_sub_k) not in ("type", "project_id", "private_key_id", "private_key", "client_email", "client_id", "auth_uri", "token_uri", "auth_provider_x509_cert_url", "client_x509_cert_url", "universe_domain"):
                        os.environ[str(_sub_k)] = str(_sub_v)
except Exception:
    pass

import pandas as pd
import pytz
import plotly.graph_objects as go
from dotenv import load_dotenv

load_dotenv()

_MODULE_MTIMES = sys.__dict__.setdefault("_app_module_mtimes", {})

def _reload_if_updated(mod):
    """Hot-reloads a backend module only when its file on disk has actually been updated."""
    try:
        mod_file = getattr(mod, "__file__", None)
        if not mod_file or not os.path.exists(mod_file):
            return
        mtime = os.path.getmtime(mod_file)
        name = mod.__name__
        if _MODULE_MTIMES.get(name) != mtime:
            if name in _MODULE_MTIMES:
                importlib.reload(mod)
            _MODULE_MTIMES[name] = mtime
    except Exception:
        pass

# Safe, hot-reloadable module imports with graceful fallbacks
try:
    import coindcx_engine
    _reload_if_updated(coindcx_engine)

    GLOBAL_FUTURES_PAIRS = coindcx_engine.GLOBAL_FUTURES_PAIRS
    calculate_daily_box_levels = coindcx_engine.calculate_daily_box_levels
    evaluate_715_pm_signal = coindcx_engine.evaluate_715_pm_signal
    evaluate_tri_session_signal = coindcx_engine.evaluate_tri_session_signal
    get_current_session_info = coindcx_engine.get_current_session_info
    fetch_coindcx_candles = coindcx_engine.fetch_coindcx_candles
    fetch_live_ticker = coindcx_engine.fetch_live_ticker
    calculate_trade_setup_details = coindcx_engine.calculate_trade_setup_details
    fetch_futures_funding_rate = coindcx_engine.fetch_futures_funding_rate
    fetch_coindcx_futures_balance = coindcx_engine.fetch_coindcx_futures_balance
    fetch_coindcx_active_positions = coindcx_engine.fetch_coindcx_active_positions
    fetch_coindcx_open_orders = coindcx_engine.fetch_coindcx_open_orders
    exit_coindcx_position = coindcx_engine.exit_coindcx_position
    exit_all_coindcx_positions = coindcx_engine.exit_all_coindcx_positions
    update_coindcx_position_tpsl = coindcx_engine.update_coindcx_position_tpsl
    place_coindcx_futures_order = coindcx_engine.place_coindcx_futures_order
    calculate_trade_costs_and_safe_tp = coindcx_engine.calculate_trade_costs_and_safe_tp
    round_asset_price = coindcx_engine.round_asset_price
    get_coindcx_live_usdt_inr_rate = coindcx_engine.get_coindcx_live_usdt_inr_rate
    format_order_quantity = getattr(coindcx_engine, "format_order_quantity", lambda pair, qty: round(float(qty), 4))
    get_pair_lot_spec = getattr(coindcx_engine, "get_pair_lot_spec", lambda pair: {})
    run_strategy_backtest = getattr(coindcx_engine, "run_strategy_backtest", None)
    compute_market_bias = coindcx_engine.compute_market_bias
    get_rotational_margin_inr = coindcx_engine.get_rotational_margin_inr
except Exception as _mod_err:
    st.error(f"❌ Backend Engine Initialization Error: {_mod_err}")
    st.code(traceback.format_exc())
    st.stop()

try:
    import strategies as strategy_registry
    _reload_if_updated(strategy_registry)
except Exception as _strat_err:
    st.error(f"❌ Strategy Registry Initialization Error: {_strat_err}")
    st.code(traceback.format_exc())
    st.stop()

try:
    import sheets_logger
    _reload_if_updated(sheets_logger)
    log_trade_to_google_sheet = sheets_logger.log_trade_to_google_sheet
except Exception as _sheet_err:
    def log_trade_to_google_sheet(*args, **kwargs):
        return (False, f"Google Sheets integration offline: {_sheet_err}") if kwargs.get("return_details") else False

try:
    import alert_notifier
    _reload_if_updated(alert_notifier)
    send_sweep_alert = alert_notifier.send_sweep_alert
    send_email_notification = alert_notifier.send_email_notification
except Exception as _alert_err:
    def send_sweep_alert(*args, **kwargs):
        pass
    def send_email_notification(*args, **kwargs):
        return False, f"Email notifier offline: {_alert_err}"

try:
    import email_notifier
    import signal_monitor
    _reload_if_updated(email_notifier)
    _reload_if_updated(signal_monitor)
    from email_notifier import send_trade_email, send_test_trade_email, get_email_config
except Exception as _em_err:
    _EMAIL_ERR = str(_em_err)
    email_notifier = signal_monitor = None
    def send_trade_email(*args, **kwargs):
        return False, f"Email module offline: {_EMAIL_ERR}"
    def send_test_trade_email(*args, **kwargs):
        return False, f"Email module offline: {_EMAIL_ERR}"
    def get_email_config():
        return {"sender": "", "receiver": "", "configured": False}

try:
    from sheets_logger import (
        log_trade_closed,
        log_failed_trade_diagnostic,
        fetch_all_sheet_trades,
        sync_historical_app_trades_to_sheet,
    )
except Exception:
    def log_trade_closed(*args, **kwargs):
        return False
    def log_failed_trade_diagnostic(*args, **kwargs):
        return False
    def fetch_all_sheet_trades(*args, **kwargs):
        return {"ok": False, "error": "sheets_logger unavailable", "live_trades": [], "closed_trades": [], "markdown_summary": ""}
    def sync_historical_app_trades_to_sheet(*args, **kwargs):
        return False, "sheets_logger unavailable"

try:
    import gemini_advisor
    _reload_if_updated(gemini_advisor)
except Exception as _gem_err:
    gemini_advisor = None

st.set_page_config(
    page_title="Crypto Trade Pro Terminal",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="collapsed"
)

IST = pytz.timezone("Asia/Kolkata")

def _safe_scan_and_alert(pairs, margin_inr, leverage, usd_inr, send=True, strategy_ids=None, autotrade=False):
    """Calls signal_monitor.scan_and_alert safely even across hot-reloads on Streamlit Cloud."""
    if not signal_monitor:
        return []
    try:
        return signal_monitor.scan_and_alert(
            pairs=pairs,
            margin_inr=margin_inr,
            leverage=leverage,
            usd_inr=usd_inr,
            send=send,
            strategy_ids=strategy_ids,
            autotrade=autotrade,
        )
    except TypeError:
        try:
            importlib.reload(signal_monitor)
            return signal_monitor.scan_and_alert(
                pairs=pairs,
                margin_inr=margin_inr,
                leverage=leverage,
                usd_inr=usd_inr,
                send=send,
                strategy_ids=strategy_ids,
                autotrade=autotrade,
            )
        except TypeError:
            return signal_monitor.scan_and_alert(
                pairs, margin_inr, leverage, usd_inr, send=send, strategy_ids=strategy_ids
            )

# ----------------- 24/7 BACKGROUND SIGNAL MONITOR DAEMON (STARTS BEFORE PIN GATE) -----------------
_DAEMON_VERSION = 35
sys.__dict__["_active_daemon_version"] = _DAEMON_VERSION

@st.cache_resource
def _ensure_background_monitor(daemon_version: int = _DAEMON_VERSION):
    """Starts the 24/7 background monitor daemon once per version,
    BEFORE check_authentication() so alerts and AutoTrade run 24/7 even when no browser session is logged in."""
    def _monitor_worker():
        time.sleep(15)  # Let browser static JS chunks finish loading before first background scan
        while sys.__dict__.get("_active_daemon_version") == daemon_version:
            try:
                _reload_if_updated(strategy_registry)
                _reload_if_updated(sheets_logger)
                _reload_if_updated(coindcx_engine)
                _reload_if_updated(signal_monitor)
                _is_exp_worker = coindcx_engine.is_experiment_environment()
                _is_stg_worker = coindcx_engine.is_staging_environment()
                if not _is_exp_worker:
                    if not coindcx_engine._PERSIST.get("session_verified") or (time.time() - float(coindcx_engine._WALLET_BALANCE_CACHE.get("ts", 0.0))) > 25.0:
                        coindcx_engine._fetch_coindcx_futures_balance_sync()
                    if (time.time() - float(coindcx_engine._ACTIVE_POSITIONS_CACHE.get("ts", 0.0))) > 25.0:
                        coindcx_engine._fetch_coindcx_active_positions_sync()
                    if not _is_stg_worker:
                        coindcx_engine._trigger_bg_sheet_account_publish()
                if signal_monitor and not _is_exp_worker:
                    if _is_stg_worker:
                        coindcx_engine.migrate_staging_row2_fresh_start_if_needed()
                        coindcx_engine.rebalance_staging_paper_wallet_if_due()
                    else:
                        coindcx_engine.migrate_main_row2_1coin_5x_if_needed()
                    auto_cfg = coindcx_engine.get_autotrade_config()
                    _def_lev_w = coindcx_engine.get_effective_default_leverage()
                    rot = coindcx_engine.get_rotational_margin_inr(leverage=_def_lev_w)
                    _fallback_m_w = coindcx_engine.STAGING_DAILY_RESET_WALLET_INR if _is_stg_worker else coindcx_engine.DEFAULT_WALLET_INR
                    m_inr = float(auto_cfg.get("single_trade_margin_inr") or rot.get("margin_inr", _fallback_m_w))
                    lev = int(auto_cfg.get("leverage") or _def_lev_w)
                    u_inr = float(coindcx_engine.get_coindcx_live_usdt_inr_rate())
                    watch_pairs = coindcx_engine.get_high_volatility_watchlist(top_n=12)
                    _auto_flag = (
                        bool(auto_cfg.get("paper_autotrade_enabled", True))
                        if _is_stg_worker
                        else bool(auto_cfg.get("enabled", False))
                    )
                    _send_flag = bool(auto_cfg.get("email_alerts_enabled", False if _is_stg_worker else True))
                    _auto_mode_w = strategy_registry.resolve_autotrade_mode(auto_cfg.get("autotrade_strategy_mode"))
                    _safe_scan_and_alert(
                        pairs=watch_pairs,
                        margin_inr=m_inr,
                        leverage=lev,
                        usd_inr=u_inr,
                        send=_send_flag,
                        strategy_ids=strategy_registry.autotrade_mode_strategy_ids(_auto_mode_w),
                        autotrade=_auto_flag,
                    )
                    # Also scan Manual Trade Signals (Box Sweep + Shifted Flip, 15m 50/200 EMA, 15m 9 EMA + VWAP)
                    # for 24/7 manual email alerts with 1-click Execute/Chart links (NEVER AutoTrades manual-only setups)
                    if hasattr(signal_monitor, "scan_manual_trade_signals"):
                        signal_monitor.scan_manual_trade_signals(
                            pairs=watch_pairs,
                            margin_inr=m_inr,
                            leverage=lev,
                            usd_inr=u_inr,
                            send_emails=_send_flag,
                            bypass_cache=True,
                        )
            except Exception as e:
                print(f"[Crypto Trade Assistant Background Monitor Error]: {e}")
            time.sleep(60)

    th = threading.Thread(target=_monitor_worker, daemon=True, name=f"CryptoTradeAssistantDaemon_v{daemon_version}")
    th.start()
    return daemon_version

_ensure_background_monitor(_DAEMON_VERSION)

# ----------------- SECURITY & AUTHENTICATION GATE -----------------
def get_security_pin():
    try:
        if hasattr(st, "secrets") and "APP_PIN" in st.secrets:
            return str(st.secrets["APP_PIN"]).strip()
    except Exception:
        pass
    return os.getenv("APP_PIN", "1234").strip()

def check_authentication():
    required_pin = get_security_pin()
    # Allow iPhone Air Shortcut (?coindcx_alert=...) to record the notification BEFORE the PIN gate
    # so even a background Shortcut call or locked browser session logs it to Google Sheets + memory!
    try:
        _pre_qp = st.query_params
        _raw_push_alert = _pre_qp.get("coindcx_alert") or _pre_qp.get("alert") or ""
        if _raw_push_alert:
            _auto_cfg_pre = coindcx_engine.get_autotrade_config()
            _m_pre = float(_auto_cfg_pre.get("single_trade_margin_inr", 20000.0) or 20000.0)
            _l_pre = int(_auto_cfg_pre.get("leverage", 10) or 10)
            _parsed_push = coindcx_engine.record_coindcx_push_notification(
                _raw_push_alert, margin_inr=_m_pre, leverage=_l_pre
            )
            st.session_state["incoming_coindcx_push"] = _parsed_push
            st.session_state["_applied_push_ts"] = ""
            try:
                if "coindcx_alert" in st.query_params:
                    del st.query_params["coindcx_alert"]
                if "alert" in st.query_params:
                    del st.query_params["alert"]
            except Exception:
                pass
        _url_pin = str(_pre_qp.get("pin", "")).strip()
        if _url_pin and _url_pin == required_pin:
            st.session_state.authenticated = True
    except Exception:
        pass

    if st.session_state.get("authenticated", False):
        return True
    _pre_bal = fetch_coindcx_futures_balance(force_refresh=False) or {}
    _pre_pos = fetch_coindcx_active_positions(force_refresh=False) or []
    _pre_k, _pre_s = coindcx_engine._get_coindcx_credentials()
    _k_tag = f"{_pre_k[:4]}..{_pre_k[-4:]}" if len(_pre_k) >= 8 else "NoKey"
    _s_tag = f"{_pre_s[:3]}..{_pre_s[-3:]}({len(_pre_s)})" if len(_pre_s) >= 8 else "NoSec"
    _seen_ips = ", ".join(coindcx_engine._PERSIST.get("seen_coindcx_ips") or [])
    _ip_tag = coindcx_engine._PERSIST.get("pinned_ip") or (_seen_ips if _seen_ips else "Scanning NAT")
    _pos_pairs = ", ".join(str(p.get("pair", "")).replace("B-", "").replace("_USDT", "") for p in _pre_pos) if _pre_pos else "0"
    if _pre_bal.get("is_live_api"):
        _api_pill = f"🟢 CoinDCX Live Synced (Key: {_k_tag} | IP: {_ip_tag}) • Wallet: ₹{_pre_bal.get('total_inr', 0):,.2f} • Positions: {len(_pre_pos)} ({_pos_pairs})"
        _pill_col = "#10b981"
    else:
        _err_str = _pre_bal.get("api_error") or coindcx_engine._PERSIST.get("last_auth_error") or "Connecting..."
        _api_pill = f"🔄 CoinDCX Status: {_err_str} (Key: {_k_tag}/{_s_tag} | Seen IPs: {_ip_tag} | Pos: {len(_pre_pos)})"
        _pill_col = "#f59e0b"

    pin_slot = st.empty()
    with pin_slot.container():
        st.html(
            f"""
            <div style="max-width: 420px; margin: 48px auto 16px auto; padding: 28px 24px; background: #0f172a; border-radius: 16px; box-shadow: 0 12px 32px rgba(0,0,0,0.25); text-align: center; border: 1px solid #1e293b; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;">
                <div style="font-size: 38px; margin-bottom: 8px;">⚡</div>
                <h2 style="margin: 0; color: #f8fafc; font-weight: 800; font-size: 22px; letter-spacing: -0.4px;">Crypto Trade Pro</h2>
                <div style="display: inline-block; background: rgba(59,130,246,0.15); color: #60a5fa; font-size: 11px; font-weight: 700; padding: 3px 10px; border-radius: 20px; margin-top: 6px; text-transform: uppercase; letter-spacing: 0.5px;">24/7 Daemon Active</div>
                <div style="color: {_pill_col}; font-size: 11px; font-weight: 600; margin-top: 8px;">{_api_pill}</div>
                <p style="color: #94a3b8; font-size: 12.5px; margin-top: 8px; margin-bottom: 0px;">Enter your PIN to unlock execution & position controls.</p>
            </div>
            """
        )

        _, col_center, _ = st.columns([1, 1.4, 1])
        with col_center:
            with st.form("pin_security_form", clear_on_submit=False):
                entered_pin = st.text_input(
                    "Access PIN",
                    type="password",
                    placeholder="Enter PIN",
                    label_visibility="collapsed"
                )
                unlock_clicked = st.form_submit_button("🔓 Unlock Terminal", use_container_width=True, type="primary")
                if unlock_clicked:
                    if entered_pin.strip() == required_pin:
                        st.session_state.authenticated = True
                        pin_slot.empty()
                        st.rerun()
                    else:
                        st.error("❌ Incorrect PIN.")

    st.stop()

check_authentication()

# ----------------- DATA CACHING -----------------
@st.cache_data(ttl=300)
def get_cached_box_levels(pair):
    return calculate_daily_box_levels(pair)

@st.cache_data(ttl=8)
def get_cached_ticker(pair):
    return fetch_live_ticker(pair)

@st.cache_data(ttl=120)
def get_cached_funding(pair):
    return fetch_futures_funding_rate(pair)

def get_cached_balance():
    return fetch_coindcx_futures_balance(force_refresh=False)
get_cached_balance.clear = lambda: coindcx_engine._trigger_bg_wallet_refresh()

def get_cached_positions():
    return fetch_coindcx_active_positions(force_refresh=False)
get_cached_positions.clear = lambda: coindcx_engine._trigger_bg_positions_refresh()

@st.cache_data(ttl=10)
def _get_cached_open_orders_v(_version: int = 0):
    return fetch_coindcx_open_orders()

def get_cached_open_orders():
    _ver = int(coindcx_engine._PERSIST.get("open_orders_version", 0) or 0)
    return _get_cached_open_orders_v(_ver)

def _clear_cached_open_orders():
    coindcx_engine._bump_open_orders_version()
    _get_cached_open_orders_v.clear()

get_cached_open_orders.clear = _clear_cached_open_orders

@st.cache_data(ttl=300)
def get_cached_bias(pair):
    return compute_market_bias(pair)

@st.cache_data(ttl=180)
def get_cached_market_regime():
    return coindcx_engine.compute_market_regime()

@st.cache_data(ttl=300)
def get_cached_strategy_levels(strategy_id, pair):
    return strategy_registry.get_strategy(strategy_id).compute_levels(pair)

@st.cache_data(ttl=45)
def get_cached_shifted_box_state(pair: str):
    """Canonical live broken-box / shifted polarity-flip box state for Chart, Execute & Signals."""
    if hasattr(strategy_registry, "get_live_shifted_box_state"):
        return strategy_registry.get_live_shifted_box_state(pair, get_cached_strategy_levels("box_theory", pair))
    return {"upper_box_broken": False, "lower_box_broken": False, "reconfig": None}

@st.cache_data(ttl=45)
def get_cached_strategy_signal(strategy_id, pair, m_inr, lev, u_inr):
    s = strategy_registry.get_strategy(strategy_id)
    return s.evaluate_signal(pair, get_cached_strategy_levels(strategy_id, pair), m_inr, lev, u_inr)

@st.cache_data(ttl=45)
def _cached_strategy_plan(strategy_id, pair, live_px, m_inr, lev, u_inr):
    s = strategy_registry.get_strategy(strategy_id)
    return s.plan_setups(pair, get_cached_strategy_levels(strategy_id, pair), live_px, m_inr, lev, u_inr)

def get_cached_strategy_plan(strategy_id, pair, live_px, m_inr, lev, u_inr):
    lp = float(live_px) if strategy_registry.get_strategy(strategy_id).uses_live_price else 0.0
    return _cached_strategy_plan(strategy_id, pair, lp, m_inr, lev, u_inr)

@st.cache_data(ttl=60)
def get_cached_top_movers(watch_tuple: tuple, top_n: int = 6):
    return coindcx_engine.fetch_top_volatility_movers(list(watch_tuple), top_n=top_n)

@st.cache_data(ttl=60)
def get_cached_signals_scan(watch_tuple: tuple, m_inr: float, lev: int, u_inr: float, strat_tuple: tuple, auto_send: bool, auto_trade: bool):
    # UI render calls `send=False` so browser refreshes never block or send duplicate emails while cold;
    # the 24/7 background daemon (`_monitor_worker`) handles `send=True` with synchronous live position verification!
    return _safe_scan_and_alert(
        list(watch_tuple), m_inr, lev, u_inr,
        send=False, strategy_ids=list(strat_tuple), autotrade=auto_trade
    )

@st.cache_data(ttl=45)
def get_cached_manual_signals_scan(watch_tuple: tuple, m_inr: float, lev: int, u_inr: float):
    if signal_monitor and hasattr(signal_monitor, "scan_manual_trade_signals"):
        return signal_monitor.scan_manual_trade_signals(
            pairs=list(watch_tuple),
            margin_inr=float(m_inr),
            leverage=int(lev),
            usd_inr=float(u_inr),
            send_emails=False,
        )
    return []

def fmt_px(p):
    if p is None:
        return "$0.0000"
    p_f = float(p)
    if p_f == 0:
        return "$0.0000"
    return f"${p_f:,.6f}" if abs(p_f) < 0.001 else f"${p_f:,.4f}"

def clean_sym(pair: str) -> str:
    return str(pair).replace("B-", "").replace("_USDT", "")

@st.cache_data(ttl=20)
def get_cached_sheet_trades():
    return fetch_all_sheet_trades()

@st.cache_data(ttl=180)
def get_cached_futures_funds_ledger():
    return coindcx_engine.fetch_coindcx_futures_wallet_transactions(force_refresh=False)

NAV_SECTIONS = [
    "⚡ Signals",
    "🎯 Execute",
    "📊 Positions",
    "💰 Funds",
    "📈 Chart & Levels",
    "🧪 Backtest",
    "🤖 AI Advisor",
]

# ----------------- SESSION STATE & AUTO-SYNC ACTIVE ASSET ON LOAD -----------------
if "executed_trades" not in st.session_state:
    st.session_state.executed_trades = []

if "active_position" not in st.session_state:
    st.session_state.active_position = None

if "paper_pending_orders" not in st.session_state:
    st.session_state.paper_pending_orders = []

if "realized_pnl_inr" not in st.session_state:
    st.session_state.realized_pnl_inr = 0.0

if "favorite_pairs" not in st.session_state:
    st.session_state.favorite_pairs = ["B-ETH_USDT", "B-BTC_USDT", "B-SOL_USDT", "B-INJ_USDT", "B-DOGE_USDT", "B-XRP_USDT"]

if "chart_timeframe" not in st.session_state:
    st.session_state.chart_timeframe = "15m"

if "api_error_logs" not in st.session_state:
    st.session_state.api_error_logs = []

if "last_order_status" not in st.session_state:
    st.session_state.last_order_status = None

if "active_nav_section" not in st.session_state:
    st.session_state.active_nav_section = NAV_SECTIONS[0]

def _detect_active_trade_pair() -> str | None:
    """Returns the pair of the currently active live position, App/API lock, or paper position."""
    try:
        live_pos = get_cached_positions() or []
        if live_pos:
            first_pair = live_pos[0].get("pair")
            if first_pair:
                if first_pair not in GLOBAL_FUTURES_PAIRS:
                    GLOBAL_FUTURES_PAIRS.append(first_pair)
                return first_pair
    except Exception:
        pass
    try:
        slot = coindcx_engine.get_active_portfolio_trade_status(manage_exchange=False)
        if slot.get("active_pair"):
            sp = slot.get("active_pair")
            if sp not in GLOBAL_FUTURES_PAIRS:
                GLOBAL_FUTURES_PAIRS.append(sp)
            return sp
    except Exception:
        pass
    pos = st.session_state.get("active_position")
    if pos and pos.get("pair") in GLOBAL_FUTURES_PAIRS:
        return pos.get("pair")
    return None

# Process URL query parameters first (e.g. from trade alert email action button or iPhone Air Shortcut ?coindcx_alert=...)
_qp = st.query_params
_push_obj = st.session_state.get("incoming_coindcx_push")
_push_uid = str(_push_obj.get("push_id") or _push_obj.get("timestamp") or "") if isinstance(_push_obj, dict) else ""
if _push_obj and _push_obj.get("ok") and st.session_state.get("_applied_push_ts") != _push_uid:
    st.session_state["_applied_push_ts"] = _push_uid
    _p_push = _push_obj["pair"]
    st.session_state.selected_pair = _p_push
    st.session_state.pair_selector_widget = _p_push
    st.session_state["_pair_auto_synced"] = True
    st.session_state["_user_manual_pair_selected"] = True
    st.session_state.active_nav_section = "🎯 Execute"
    _box_mode_lbl = f"{strategy_registry.get_strategy('box_theory').name} Only"
    st.session_state["exec_strategy_mode"] = _box_mode_lbl
    st.session_state["url_prefill"] = {
        "pair": _p_push,
        "strategy_id": "box_theory",
        "direction": _push_obj["direction"],
        "entry": float(_push_obj["entry"]),
        "entry2_sweep": float(_push_obj.get("entry2_sweep", 0.0)),
        "stop_loss": float(_push_obj["stop_loss"]),
        "tp1": float(_push_obj["tp1"]),
        "tp2": float(_push_obj["tp2"]),
        "trigger_reason": _push_obj.get("trigger_reason", "📲 iPhone Air CoinDCX Alert"),
        "raw_text": _push_obj.get("raw_text", ""),
        "timestamp": _push_obj.get("timestamp", ""),
    }
    # Force-reset the Execute tab ticket radio & price input widgets so stale/old setups are never shown
    _email_tag = strategy_registry.setup_tag("box_theory", "EMAIL")
    _lbl_alert = f"📧 Alert {_push_obj['direction']} ({fmt_px(_push_obj['entry'])})"
    st.session_state[f"trade_choice_exec_{_p_push}_{_box_mode_lbl}"] = _lbl_alert
    st.session_state[f"last_setup_tag_{_p_push}"] = ""
    st.session_state[f"custom_entry_{_p_push}_{_email_tag}"] = float(_push_obj["entry"])
    st.session_state[f"custom_e2_{_p_push}_{_email_tag}"] = float(_push_obj.get("entry2_sweep", 0.0))
    st.session_state[f"custom_sl_{_p_push}_{_email_tag}"] = float(_push_obj["stop_loss"])
    st.session_state[f"custom_tp1_{_p_push}_{_email_tag}"] = float(_push_obj["tp1"])
    st.session_state[f"custom_tp2_{_p_push}_{_email_tag}"] = float(_push_obj["tp2"])

_url_pair = _qp.get("pair")
if _url_pair and _url_pair in GLOBAL_FUTURES_PAIRS:
    st.session_state.selected_pair = _url_pair
    st.session_state.pair_selector_widget = _url_pair
    st.session_state["_pair_auto_synced"] = True
    st.session_state["_user_manual_pair_selected"] = True
else:
    _active_trade_pair = _detect_active_trade_pair()
    if "selected_pair" not in st.session_state:
        _init_pair = _active_trade_pair if _active_trade_pair else "B-ETH_USDT"
        st.session_state.selected_pair = _init_pair
        st.session_state.pair_selector_widget = _init_pair
    elif _active_trade_pair and not st.session_state.get("_user_manual_pair_selected"):
        if st.session_state.selected_pair != _active_trade_pair:
            st.session_state.selected_pair = _active_trade_pair
            st.session_state.pair_selector_widget = _active_trade_pair
            st.session_state["_pair_auto_synced"] = True

_url_tab = _qp.get("tab", "").lower()
is_execution_link = _url_tab in ("execute", "execution", "trade")
is_chart_link = _url_tab in ("chart", "charts", "levels")

_url_sig = str(sorted(_qp.to_dict().items())) if (is_execution_link or is_chart_link) else ""
if is_chart_link and st.session_state.get("_url_applied") != _url_sig:
    st.session_state["_url_applied"] = _url_sig
    st.session_state.active_nav_section = "📈 Chart & Levels"
    _p_ch = st.session_state.selected_pair
    _url_sid_ch = _qp.get("strategy", strategy_registry.DEFAULT_STRATEGY_ID)
    if _url_sid_ch in ("box_theory", "ema50_200", "ema9_vwap_15m"):
        st.session_state[f"chart_strategy_{_p_ch}"] = _url_sid_ch
    _url_dir_ch = str(_qp.get("direction", "")).upper()
    if _url_dir_ch in ("LONG", "BUY"):
        st.session_state[f"chart_quick_dir_{_p_ch}"] = "🟢 BUY / LONG"
    elif _url_dir_ch in ("SHORT", "SELL"):
        st.session_state[f"chart_quick_dir_{_p_ch}"] = "🔴 SELL / SHORT"

if is_execution_link and st.session_state.get("_url_applied") != _url_sig:
    st.session_state["_url_applied"] = _url_sig
    st.session_state.active_nav_section = "🎯 Execute"
    _p = st.session_state.selected_pair
    if "margin" in _qp:
        try:
            st.session_state[f"exec_margin_inr_{_p}"] = int(float(_qp["margin"]))
        except Exception:
            pass
    if "lev" in _qp:
        try:
            st.session_state[f"exec_leverage_{_p}"] = int(_qp["lev"])
        except Exception:
            pass
    _url_sid = _qp.get("strategy", strategy_registry.DEFAULT_STRATEGY_ID)
    if _url_sid not in strategy_registry.STRATEGY_REGISTRY:
        _url_sid = strategy_registry.DEFAULT_STRATEGY_ID
    st.session_state["exec_strategy_mode"] = f"{strategy_registry.get_strategy(_url_sid).name} Only"
    try:
        if "entry" in _qp and "sl" in _qp:
            _dir = str(_qp.get("direction", "LONG")).upper()
            st.session_state["url_prefill"] = {
                "pair": _p,
                "strategy_id": _url_sid,
                "direction": "BUY" if _dir in ("LONG", "BUY") else "SELL",
                "entry": float(_qp["entry"]),
                "stop_loss": float(_qp["sl"]),
                "tp1": float(_qp.get("tp1", _qp["entry"])),
                "tp2": float(_qp.get("tp2", _qp["entry"])),
            }
    except Exception:
        pass

def _switch_pair_and_nav(
    target_pair: str,
    nav_section: str | None = None,
    strategy_name: str | None = None,
    prefill_ticket: dict | None = None,
    chart_strategy_id: str | None = None,
):
    """Single-click callback that updates selected_pair, strategy mode, optional prefill ticket, and nav tab in sync."""
    if target_pair in GLOBAL_FUTURES_PAIRS:
        st.session_state.selected_pair = target_pair
        st.session_state.pair_selector_widget = target_pair
        st.session_state["_pair_auto_synced"] = True
        st.session_state["_user_manual_pair_selected"] = True
    if strategy_name:
        st.session_state["exec_strategy_mode"] = f"{strategy_name} Only"
    if chart_strategy_id in ("box_theory", "ema50_200", "ema9_vwap_15m"):
        st.session_state[f"chart_strategy_{target_pair}"] = chart_strategy_id
    if isinstance(prefill_ticket, dict) and prefill_ticket.get("entry"):
        _pf_sid = str(prefill_ticket.get("strategy_id") or strategy_registry.DEFAULT_STRATEGY_ID)
        _pf_dir = "BUY" if str(prefill_ticket.get("direction") or prefill_ticket.get("signal") or "BUY").upper() in ("BUY", "LONG") else "SELL"
        st.session_state["url_prefill"] = {
            "pair": target_pair,
            "strategy_id": _pf_sid,
            "direction": _pf_dir,
            "entry": float(prefill_ticket["entry"]),
            "stop_loss": float(prefill_ticket["stop_loss"]),
            "tp1": float(prefill_ticket["tp1"]),
            "tp2": float(prefill_ticket["tp2"]),
            "trigger_reason": str(prefill_ticket.get("trigger_reason", "Manual Signal")),
            "is_box_flip": bool(prefill_ticket.get("is_box_flip", False)),
            "manual_only": bool(prefill_ticket.get("manual_only", False)),
        }
        st.session_state[f"last_setup_tag_{target_pair}"] = ""
    if nav_section in NAV_SECTIONS:
        st.session_state.active_nav_section = nav_section

def _on_pair_dropdown_change():
    picked = st.session_state.get("pair_selector_widget")
    if picked in GLOBAL_FUTURES_PAIRS:
        st.session_state.selected_pair = picked
        st.session_state["_pair_auto_synced"] = True
        st.session_state["_user_manual_pair_selected"] = True

def check_and_update_paper_orders():
    pending = st.session_state.get("paper_pending_orders", [])
    if not pending:
        return
    still_pending = []
    for ord_item in pending:
        p_pair = ord_item.get("pair")
        tick = fetch_live_ticker(p_pair)
        px = float(tick.get("last_price", 0.0))
        if px <= 0:
            still_pending.append(ord_item)
            continue

        p_dir = str(ord_item.get("direction", "BUY")).upper()
        is_buy = p_dir in ("BUY", "LONG")
        entry_lvl = float(ord_item.get("entry", 0.0))

        is_filled = (px <= entry_lvl) if is_buy else (px >= entry_lvl)
        if is_filled:
            ord_item["status"] = "PAPER_FILLED"
            ord_item["fill_price"] = px
            ord_item["filled_at"] = datetime.now(IST).strftime("%H:%M:%S IST")
            st.session_state.active_position = ord_item
            st.session_state.executed_trades.insert(0, ord_item)
            log_trade_to_google_sheet(ord_item, return_details=False)
            send_trade_email(
                pair=p_pair, direction=p_dir, entry=entry_lvl,
                stop_loss=ord_item.get("stop_loss", 0), tp1=ord_item.get("tp1", 0), tp2=ord_item.get("tp2", 0),
                margin_inr=ord_item.get("margin_inr", 10000), leverage=ord_item.get("leverage", 5),
                kind="EXECUTED", note=f"Resting Paper Limit order filled at ${entry_lvl:,.2f}.",
                strategy_name=ord_item.get("strategy_name", ""), strategy_id=ord_item.get("strategy_id", ""),
                trigger_reason=ord_item.get("trigger_reason", "")
            )
            st.toast(f"🎯 Paper Limit Filled: {p_dir} {clean_sym(p_pair)} @ {fmt_px(entry_lvl)}", icon="✅")
        else:
            still_pending.append(ord_item)

    st.session_state.paper_pending_orders = still_pending

check_and_update_paper_orders()

# ----------------- SIDEBAR: COMPACT PRO CONTROLS -----------------
_is_experiment_env = coindcx_engine.is_experiment_environment()
_is_staging_env = coindcx_engine.is_staging_environment()
_env_tier = coindcx_engine.get_environment_tier()

st.sidebar.markdown("### ⚡ Pro Terminal Setup")
if _is_experiment_env:
    st.sidebar.info("🧪 **EXPERIMENT LAB** (`Experiment` branch) — Mirrors Main setup for Backtesting & Testing. Live orders disabled.")
elif _is_staging_env:
    st.sidebar.warning("📝 **STAGING PAPER — Row #2 (1-Coin • ₹30k @ 5x)** (`staging` branch) — Daily `05:30 IST` ₹30k reset + **5% Daily SL Lock** → **`Staging_Trades`**.")
else:
    st.sidebar.success("🟢 **MAIN LIVE — Row #2 (1-Coin • Full Wallet @ 5x)** (`main` branch) — Production CoinDCX Live Trading + **5% Daily SL Lock** → **`Live_Trades`** / **`Closed_Trades`**.")

wallet_data = dict(get_cached_balance() or {})
if _is_staging_env:
    _stg_migrated, _ = coindcx_engine.migrate_staging_row2_fresh_start_if_needed()
    if _stg_migrated:
        st.session_state.pop("sidebar_single_trade_margin_input", None)
        st.session_state.pop("sidebar_leverage_slider", None)
        st.session_state.pop("sidebar_autotrade_strategy_mode", None)
    coindcx_engine.rebalance_staging_paper_wallet_if_due()
elif not _is_experiment_env:
    _main_migrated, _ = coindcx_engine.migrate_main_row2_1coin_5x_if_needed(wallet_data)
    if _main_migrated:
        st.session_state.pop("sidebar_single_trade_margin_input", None)
        st.session_state.pop("sidebar_leverage_slider", None)
        st.session_state.pop("sidebar_autotrade_strategy_mode", None)
_auto_cfg = coindcx_engine.get_autotrade_config()

# Auto-mirror Main's exact Funds, Margin-per-Trade, Leverage & Strategy Mode ONCE on fresh Experiment boot
if _is_experiment_env and not st.session_state.get("_main_mirror_boot_checked"):
    st.session_state["_main_mirror_boot_checked"] = True
    if not _auto_cfg.get("synced_from_main_at"):
        _ok_ms, _, _synced_cfg = coindcx_engine.sync_setup_from_main(reset_paper_wallet=False)
        if _ok_ms and isinstance(_synced_cfg, dict):
            _auto_cfg = _synced_cfg

if _is_staging_env:
    wallet_data = coindcx_engine.get_paper_wallet_snapshot(_auto_cfg, wallet_data)
elif _is_experiment_env and float(_auto_cfg.get("wallet_balance_inr", 0.0) or 0.0) > 0 and not wallet_data.get("is_live_api"):
    _mw_exp = float(_auto_cfg["wallet_balance_inr"])
    wallet_data["total_inr"] = _mw_exp
    wallet_data["available_inr"] = _mw_exp

# Allow live sync or manual override of Futures Wallet Balance (never coerce a real ₹30,000 live or paper wallet!)
_init_wallet_inr = float(wallet_data.get("total_inr", coindcx_engine.DEFAULT_WALLET_INR) or coindcx_engine.DEFAULT_WALLET_INR)
if (not _is_staging_env) and (not wallet_data.get("is_paper_wallet")) and _init_wallet_inr in (250000.0, 40569.80):
    _init_wallet_inr = coindcx_engine.DEFAULT_WALLET_INR
wallet_data["total_inr"] = _init_wallet_inr
if (not _is_staging_env) and float(wallet_data.get("available_inr", 0.0) or 0.0) in (0.0, 250000.0, 40569.80) and not wallet_data.get("is_paper_wallet"):
    wallet_data["available_inr"] = _init_wallet_inr

_wallet_lbl = (
    "📝 Paper Wallet (Daily ₹30k Reset)"
    if _is_staging_env
    else ("🧪 Backtest Wallet (Mirrors Main)" if _is_experiment_env else "Futures Wallet")
)
_wallet_delta = (
    f"Free: ₹{wallet_data['available_inr']:,.2f} | Net: {'+' if float(wallet_data.get('net_pnl_inr', 0.0)) >= 0 else ''}₹{float(wallet_data.get('net_pnl_inr', 0.0)):,.2f}"
    if _is_staging_env
    else f"Free: ₹{wallet_data['available_inr']:,.2f}"
)
st.sidebar.metric(_wallet_lbl, f"₹{wallet_data['total_inr']:,.2f}", _wallet_delta)

if _is_staging_env:
    _w_withdrawn = float(wallet_data.get("withdrawn_inr", 0.0) or 0.0)
    _w_topups = float(wallet_data.get("topups_inr", 0.0) or 0.0)
    _w_pend_rst = bool(wallet_data.get("pending_morning_reset", False))
    st.sidebar.caption(
        f"💰 **Withdrawn:** ₹{_w_withdrawn:,.0f} • **Top-Ups:** ₹{_w_topups:,.0f} • **Reset:** `₹30k @ 05:30 IST`"
        + (" • ⏳ *Queued after close*" if _w_pend_rst else "")
    )
    _sb_r1, _sb_r2 = st.sidebar.columns(2)
    with _sb_r1:
        if st.button("🔄 Rebalance ₹30k", key="btn_staging_rebalance_30k", use_container_width=True, help="Skims profit > ₹30k to Withdrawn Vault or tops up < ₹30k back to ₹30,000 while keeping cumulative cashflow history."):
            _ok_rb, _msg_rb, _ = coindcx_engine.rebalance_staging_paper_wallet_if_due(force_now=True)
            st.session_state["_sb_main_sync_msg"] = (_ok_rb, _msg_rb)
            st.session_state.pop("sidebar_single_trade_margin_input", None)
            get_cached_signals_scan.clear()
            st.rerun()
    with _sb_r2:
        if st.button("🆕 Fresh ₹30k", key="btn_staging_fresh_reset_30k", use_container_width=True, help="Clears any open paper locks and starts fresh at ₹30,000 @ 5x (resets Withdrawn & Top-Ups to ₹0)."):
            coindcx_engine.reset_staging_paper_wallet_fresh(coindcx_engine.STAGING_DAILY_RESET_WALLET_INR, sync_sheet=True)
            st.session_state["_sb_main_sync_msg"] = (True, "Fresh reset complete: ₹30,000 Paper Wallet | 1-Slot @ 5x | Locks cleared.")
            for _k_pop in ("sidebar_single_trade_margin_input", "sidebar_leverage_slider", "sidebar_autotrade_strategy_mode"):
                st.session_state.pop(_k_pop, None)
            get_cached_signals_scan.clear()
            st.rerun()
    if st.session_state.get("_sb_main_sync_msg"):
        _sm_ok, _sm_txt = st.session_state.pop("_sb_main_sync_msg")
        (st.sidebar.success if _sm_ok else st.sidebar.warning)(_sm_txt)
elif _is_experiment_env:
    if st.sidebar.button("🔄 Sync Setup & Funds from Main", key="btn_sync_setup_from_main", use_container_width=True, help="Mirrors Main's exact Funds, Margin, Leverage & Strategy Mode from Google Sheet."):
        _ok_s, _msg_s, _ = coindcx_engine.sync_setup_from_main(reset_paper_wallet=False)
        st.session_state["_sb_main_sync_msg"] = (_ok_s, _msg_s)
        st.session_state.pop("sidebar_single_trade_margin_input", None)
        st.session_state.pop("sidebar_autotrade_strategy_mode", None)
        get_cached_signals_scan.clear()
        st.rerun()
    if st.session_state.get("_sb_main_sync_msg"):
        _sm_ok, _sm_txt = st.session_state.pop("_sb_main_sync_msg")
        (st.sidebar.success if _sm_ok else st.sidebar.warning)(_sm_txt)

if not wallet_data.get("is_live_api"):
    _manual_wallet_inr = st.sidebar.number_input(
        "Sync Wallet Balance (INR)",
        min_value=500.0,
        max_value=10000000.0,
        value=float(wallet_data["total_inr"]),
        step=100.0,
        format="%.2f",
        help="Your total CoinDCX Futures Wallet balance in INR (auto-synced when CoinDCX API key is active)."
    )
    if round(_manual_wallet_inr, 2) != round(float(wallet_data["total_inr"]), 2):
        wallet_data["total_inr"] = round(_manual_wallet_inr, 2)
        wallet_data["available_inr"] = round(_manual_wallet_inr, 2)
        _auto_cfg = coindcx_engine.save_autotrade_config({"wallet_balance_inr": round(_manual_wallet_inr, 2)})
        get_cached_balance.clear()

_eff_alloc_frac = coindcx_engine.get_effective_allocation_fraction()
_one_third_wallet = round(float(wallet_data["total_inr"]) * _eff_alloc_frac, 2)
_saved_margin = float(_auto_cfg.get("single_trade_margin_inr") or 0.0)
if _is_staging_env:
    if _saved_margin <= 0 or not _auto_cfg.get("user_custom_margin"):
        default_margin = _one_third_wallet
    else:
        default_margin = _saved_margin
else:
    if (
        _saved_margin <= 0
        or _saved_margin in (15762.39, 250000.0, 100000.0)
        or not _auto_cfg.get("user_custom_margin")
    ):
        default_margin = _one_third_wallet
    else:
        default_margin = _saved_margin

# Keep Streamlit widget state synced to default slot allocation (100% Full Wallet) whenever wallet updates
if not _auto_cfg.get("user_custom_margin"):
    if st.session_state.get("_last_synced_one_third_margin") != _one_third_wallet:
        st.session_state["_last_synced_one_third_margin"] = _one_third_wallet
        st.session_state["sidebar_single_trade_margin_input"] = float(_one_third_wallet)


def _on_sidebar_margin_change():
    new_m = round(float(st.session_state.get("sidebar_single_trade_margin_input", _one_third_wallet)), 2)
    coindcx_engine.save_autotrade_config({
        "single_trade_margin_inr": new_m,
        "wallet_balance_inr": round(float(wallet_data["total_inr"]), 2),
        "user_custom_margin": True,
    })
    get_cached_signals_scan.clear()


margin_inr = st.sidebar.number_input(
    "Single-Trade Margin (INR)",
    min_value=500.0,
    max_value=max(float(wallet_data["total_inr"]) * 2.0, 1000000.0),
    value=float(default_margin),
    step=500.0,
    format="%.2f",
    key="sidebar_single_trade_margin_input",
    on_change=_on_sidebar_margin_change,
    help=(
        "Exact per-trade paper margin (defaults to 100% of ₹30k daily-reset Paper Wallet for 1-Coin Row #2 @ 5x)."
        if _is_staging_env
        else "Exact per-trade margin used by AutoTrade & Execute (defaults to 100% of Live Futures Wallet for 1-Coin Row #2 @ 5x; CoinDCX uses 98% max for fee safety)."
    ),
)
default_lev = int(_auto_cfg.get("leverage") or coindcx_engine.get_effective_default_leverage())
leverage = st.sidebar.slider("Leverage (x)", min_value=1, max_value=20, value=default_lev, key="sidebar_leverage_slider")
st.sidebar.caption(f"Allocation: **₹{margin_inr:,.2f}** (100% Full-Wallet • 1-Coin Slot) @ **{leverage}x** (`₹{margin_inr * leverage:,.0f}` Notional)")
try:
    _eff_margin, _eff_note = coindcx_engine.compute_wallet_capped_margin(
        float(margin_inr),
        int(leverage),
        wallet_data,
        honor_custom_margin=bool(_auto_cfg.get("user_custom_margin", False)),
    )
    if _eff_note and (_is_staging_env or (_eff_margin + 0.01 < float(wallet_data["total_inr"]) * 0.97)):
        st.sidebar.warning(f"⚠️ AutoTrade will use **₹{_eff_margin:,.2f}** per trade. {_eff_note}")
except Exception:
    pass

live_crypto_rate = get_coindcx_live_usdt_inr_rate()
usd_inr = float(live_crypto_rate)

st.sidebar.markdown("---")
st.sidebar.markdown("### 🤖 AutoTrade (1-Slot • 5x)")

if _is_experiment_env:
    if _auto_cfg.get("enabled") or _auto_cfg.get("paper_autotrade_enabled"):
        _auto_cfg = coindcx_engine.save_autotrade_config({"enabled": False, "paper_autotrade_enabled": False})
    st.sidebar.toggle(
        "Enable AutoTrade (1-Coin • 5x Maker Limit) [LIVE]",
        value=False,
        disabled=True,
        key="sidebar_live_autotrade_disabled_exp",
        help="Live & Paper AutoTrade are disabled on Experiment branch. Use Backtest & Signals to validate changes before pushing to staging.",
    )
    autotrade_on = False
    st.sidebar.caption("🧪 **Experiment (`Experiment` branch):** Backtesting & Strategy Lab only — Live orders & background AutoTrade are safely disabled.")
elif _is_staging_env:
    if _auto_cfg.get("enabled"):
        _auto_cfg = coindcx_engine.save_autotrade_config({"enabled": False, "paper_autotrade_enabled": True})
    st.sidebar.toggle(
        "Enable AutoTrade (Live CoinDCX) [DISABLED]",
        value=False,
        disabled=True,
        key="sidebar_live_autotrade_disabled_staging",
        help="Live CoinDCX AutoTrade is disabled on Staging (staging branch). Only Paper AutoTrade is permitted on Staging.",
    )
    _disk_paper_auto = bool(_auto_cfg.get("paper_autotrade_enabled", True))

    def _on_sidebar_paper_autotrade_change():
        new_p_val = bool(st.session_state.get("sidebar_paper_autotrade_toggle", True))
        coindcx_engine.save_autotrade_config({"paper_autotrade_enabled": new_p_val, "enabled": False})
        get_cached_signals_scan.clear()
        get_cached_positions.clear()

    autotrade_on = st.sidebar.toggle(
        "📝 Enable Paper AutoTrade (1-Coin • 5x)",
        value=_disk_paper_auto,
        key="sidebar_paper_autotrade_toggle",
        on_change=_on_sidebar_paper_autotrade_change,
        help="Staging Variation C (Row #2): Trades 1 coin at a time using 100% of ₹30k daily-reset Paper Wallet @ 5x with 5% Daily SL Lock (₹1,500) on live market data, logging to 'Staging_Trades'.",
    )
    st.sidebar.caption("📝 **Staging Variation C (Row #2):** 1 coin at a time • **100% ₹30k @ 5x** • **5% Daily SL Lock (`₹1,500`)** • Daily `05:30 IST` reset → **`Staging_Trades`**.")
else:
    # Sync stale browser session toggle state if v9 disarmed AutoTrade on disk
    _disk_auto_enabled = bool(_auto_cfg.get("enabled", False))
    if st.session_state.get("_autotrade_disarm_sync_v") != 9:
        st.session_state["_autotrade_disarm_sync_v"] = 9
        st.session_state["sidebar_autotrade_toggle"] = _disk_auto_enabled

    def _on_sidebar_autotrade_toggle_change():
        new_val = bool(st.session_state.get("sidebar_autotrade_toggle", False))
        coindcx_engine.save_autotrade_config({"enabled": new_val})
        get_cached_signals_scan.clear()
        get_cached_positions.clear()

    autotrade_on = st.sidebar.toggle(
        "Enable AutoTrade (1-Coin • 5x Maker Limit)",
        value=_disk_auto_enabled,
        key="sidebar_autotrade_toggle",
        on_change=_on_sidebar_autotrade_toggle_change,
        help="Main LIVE Variation C (Row #2): Trades 1 coin at a time using full Futures Wallet (98% fee-safe cap) @ 5x with 5% Daily SL Lock on CoinDCX Futures.",
    )
    st.sidebar.caption("🟢 **Main LIVE (Row #2):** 1 coin at a time • **Full Wallet @ 5x** • **5% Daily SL Lock** → **`Live_Trades`** / **`Closed_Trades`**.")

_auto_mode_keys = [k for k, _ in strategy_registry.AUTOTRADE_MODE_CHOICES]
_auto_mode_labels = dict(strategy_registry.AUTOTRADE_MODE_CHOICES)
if not _auto_cfg.get("regime_mode_migrated_v33"):
    _mig_updates = {"regime_mode_migrated_v33": True}
    if _auto_cfg.get("autotrade_strategy_mode") in (None, "", "box_plus_ema50_200_bear"):
        _mig_updates["autotrade_strategy_mode"] = "box_plus_ema50_200_regime"
        st.session_state.pop("sidebar_autotrade_strategy_mode", None)
        st.session_state.pop("monitor_strategies", None)
    _auto_cfg = coindcx_engine.save_autotrade_config(_mig_updates)
_saved_auto_mode = strategy_registry.resolve_autotrade_mode(_auto_cfg.get("autotrade_strategy_mode"))
if st.session_state.get("sidebar_autotrade_strategy_mode") not in _auto_mode_keys:
    st.session_state["sidebar_autotrade_strategy_mode"] = _saved_auto_mode

def _on_sidebar_autotrade_strategy_change():
    new_m = strategy_registry.resolve_autotrade_mode(st.session_state.get("sidebar_autotrade_strategy_mode"))
    coindcx_engine.save_autotrade_config({"autotrade_strategy_mode": new_m})
    new_ids = strategy_registry.autotrade_mode_strategy_ids(new_m)
    st.session_state["monitor_strategies"] = [strategy_registry.get_strategy(sid).name for sid in new_ids]
    get_cached_signals_scan.clear()
    get_cached_positions.clear()

selected_autotrade_mode = st.sidebar.selectbox(
    "AutoTrade Strategy",
    options=_auto_mode_keys,
    format_func=lambda k: _auto_mode_labels.get(k, k),
    key="sidebar_autotrade_strategy_mode",
    on_change=_on_sidebar_autotrade_strategy_change,
    help="Select what 24/7 AutoTrade & the default Scanner run: Regime-Adaptive (Box Sweep in all markets + Auto Bull/Bear 15m 50/200 EMA in Strong Trends, paused in Chop), Bear EMA, Bull & Bear EMA, Box Only, or EMA Only.",
)
_live_regime_info = get_cached_market_regime()
_active_mode_strats = strategy_registry.autotrade_mode_strategy_ids(selected_autotrade_mode)
st.sidebar.caption(f"🎯 **Mode:** `{_auto_mode_labels.get(selected_autotrade_mode, selected_autotrade_mode)}`")
st.sidebar.caption(
    f"🧭 **Market Trend:** {_live_regime_info.get('emoji', '🟡')} **{_live_regime_info.get('label', 'RANGING / CHOP')}** "
    f"(`14d {_live_regime_info.get('median_14d_pct', 0.0):+.1f}%` • `2d {_live_regime_info.get('median_2d_pct', 0.0):+.1f}%`)"
)

if (
    round(float(margin_inr), 2) != round(float(_auto_cfg.get("single_trade_margin_inr", 0.0)), 2)
    or int(leverage) != int(_auto_cfg.get("leverage", coindcx_engine.DEFAULT_LEVERAGE))
):
    _auto_cfg = coindcx_engine.save_autotrade_config({
        "single_trade_margin_inr": round(float(margin_inr), 2),
        "wallet_balance_inr": round(float(wallet_data["total_inr"]), 2),
        "leverage": int(leverage),
    })
    get_cached_signals_scan.clear()
    get_cached_positions.clear()

_slot_status = coindcx_engine.get_active_portfolio_trade_status(manage_exchange=False)
_slot_cnt = int(_slot_status.get("count", 0) or 0)
_slot_max = int(_slot_status.get("max_slots", coindcx_engine.get_effective_max_concurrent_trades()) or coindcx_engine.get_effective_max_concurrent_trades())
_slot_pairs_list = _slot_status.get("active_pairs") or ([_slot_status.get("active_pair")] if _slot_status.get("active_pair") else [])
_slot_pairs_str = ", ".join(clean_sym(p) for p in _slot_pairs_list if p)
if _slot_status.get("is_occupied"):
    st.sidebar.warning(f"🔒 **{_slot_max}-Slot Full ({_slot_cnt}/{_slot_max}):** `{_slot_pairs_str}`")
    if st.sidebar.button("🔓 Release App Trade Lock", key="btn_clear_autotrade_lock", use_container_width=True):
        coindcx_engine.clear_autotrade_active_lock()
        st.rerun()
elif _slot_cnt > 0:
    st.sidebar.info(f"🟢 **Active ({_slot_cnt}/{_slot_max} Slots):** `{_slot_pairs_str}` • **{_slot_max - _slot_cnt} Free**")
    if st.sidebar.button("🔓 Clear Saved Lock", key="btn_clear_autotrade_lock", use_container_width=True):
        coindcx_engine.clear_autotrade_active_lock()
        st.rerun()
else:
    st.sidebar.caption(f"🟢 **App Slots Free (0/{_slot_max})** • AutoTrade: **{'ON' if autotrade_on else 'OFF'}**")

if st.session_state.get("_sb_autotrade_unlocked_msg"):
    st.sidebar.success(st.session_state.pop("_sb_autotrade_unlocked_msg"))

_dl_blocked_sb, _dl_msg_sb, _dl_info_sb = coindcx_engine.check_live_daily_loss_stop(wallet_data)
if _dl_blocked_sb:
    st.sidebar.warning(
        f"🛑 **AutoTrade Locked (5% Stop):** ₹{float(_dl_info_sb.get('day_start_inr', 0.0)):,.0f} → "
        f"₹{float(_dl_info_sb.get('current_inr', 0.0)):,.0f}"
    )
if st.sidebar.button(
    "🔓 Unlock AutoTrade",
    key="btn_sidebar_unlock_autotrade",
    type="primary" if _dl_blocked_sb else "secondary",
    use_container_width=True,
    help="Unlocks AutoTrade when blocked until the 05:30 AM IST Box refresh (00:00 UTC) by the 5% Daily Loss Stop (e.g. after withdrawing daily morning profit > ₹30k from Futures Wallet to INR Wallet) by syncing today's start balance to your current Futures Wallet.",
):
    _new_ds = coindcx_engine.unlock_autotrade_daily_loss_stop(wallet_data)
    st.session_state["_sb_autotrade_unlocked_msg"] = f"✅ Unlocked! Start wallet synced to ₹{float(_new_ds['inr']):,.2f}"
    get_cached_signals_scan.clear()
    st.rerun()

if wallet_data.get("is_live_api") and coindcx_engine._PERSIST.get("session_verified"):
    st.sidebar.caption("✅ **CoinDCX Live API:** Connected & Ready")
else:
    _api_err = wallet_data.get("api_error", "") or coindcx_engine._PERSIST.get("last_auth_error", "")
    if _api_err:
        st.sidebar.caption(f"⚠️ **CoinDCX API Notice:** `{_api_err}`")
    else:
        st.sidebar.caption("🔄 **CoinDCX Live API:** Pinning Cloud NAT session...")
    if st.sidebar.button("🔄 Reconnect & Refresh Live Wallet", key="btn_rescan_coindcx_nat", use_container_width=True):
        coindcx_engine._PERSIST["last_nat_probe_ts"] = 0.0
        coindcx_engine._WALLET_BALANCE_CACHE["data"] = None
        coindcx_engine._WALLET_BALANCE_CACHE["last_good_live"] = None
        coindcx_engine._WALLET_BALANCE_CACHE["ts"] = 0.0
        coindcx_engine._ACTIVE_POSITIONS_CACHE["data"] = None
        coindcx_engine._fetch_coindcx_futures_balance_sync()
        coindcx_engine._fetch_coindcx_active_positions_sync()
        st.rerun()

with st.sidebar.expander("⚙️ Watchlist, Theme & Tools", expanded=False):
    chart_theme = st.radio(
        "Theme",
        ["🌙 Dark Pro Terminal", "☀️ Crisp Light Theme"],
        index=0
    )
    _saved_email_on = bool(_auto_cfg.get("email_alerts_enabled", False if (_is_staging_env or _is_experiment_env) else True))
    if "monitor_on" not in st.session_state:
        st.session_state["monitor_on"] = _saved_email_on

    def _on_monitor_email_toggle_change():
        new_em_val = bool(st.session_state.get("monitor_on", False))
        coindcx_engine.save_autotrade_config({"email_alerts_enabled": new_em_val})
        get_cached_signals_scan.clear()

    monitor_on = st.toggle(
        "24/7 Email Alerts",
        value=_saved_email_on,
        key="monitor_on",
        on_change=_on_monitor_email_toggle_change,
        help="Persisted across logins & restarts. Defaults to OFF on Staging so Staging never sends duplicate emails alongside Main.",
    )
    _strategy_names = [s.name for s in strategy_registry.list_strategies()]
    _default_strat_names = [strategy_registry.get_strategy(sid).name for sid in _active_mode_strats if strategy_registry.get_strategy(sid).name in _strategy_names]
    if not _default_strat_names:
        _default_strat_names = [strategy_registry.get_strategy(strategy_registry.DEFAULT_STRATEGY_ID).name]
    monitor_strategy_names = st.multiselect("Scanner Strategies (Signals Tab)", _strategy_names, default=_default_strat_names, key="monitor_strategies")
    monitor_strategy_ids = [s.id for s in strategy_registry.list_strategies() if s.name in monitor_strategy_names]
    _default_watch = list(coindcx_engine.HIGH_VOL_FUTURES_UNIVERSE)
    monitor_pairs = st.multiselect(
        "High-Vol Watchlist",
        GLOBAL_FUTURES_PAIRS,
        default=[p for p in _default_watch if p in GLOBAL_FUTURES_PAIRS],
        key="monitor_pairs"
    )
    if st.button("📧 Send Test Email", key="btn_send_test_email", use_container_width=True):
        test_ticker = get_cached_ticker(st.session_state.selected_pair)
        ok, msg = send_test_trade_email(st.session_state.selected_pair, test_ticker.get("last_price", 100.0), margin_inr)
        (st.success if ok else st.error)(msg)
    if st.button("📋 Test Google Sheet Log", key="btn_test_sheet_sidebar", use_container_width=True):
        ok, msg = log_trade_to_google_sheet({
            "timestamp": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            "pair": st.session_state.selected_pair,
            "signal": "BUY", "entry": 100.0, "stop_loss": 95.0, "tp1": 105.0, "tp2": 110.0,
            "crypto_qty": 1.0, "margin_inr": margin_inr, "leverage": leverage,
            "profit_tp1_inr": 500.0, "loss_sl_inr": 500.0
        }, return_details=True)
        (st.success if ok else st.error)(msg)
    _seen_list = coindcx_engine._PERSIST.get("seen_coindcx_ips") or []
    _pinned_ip_str = coindcx_engine._PERSIST.get("pinned_ip") or (", ".join(_seen_list) if _seen_list else "Scanning...")
    _verified_badge = "✅" if coindcx_engine._PERSIST.get("session_verified") else "⚠️ Not Allowlisted"
    st.caption(f"🌐 **Server Outbound IP(s) (for CoinDCX API):** `{_pinned_ip_str}` ({_verified_badge})")
    st.caption("🛡️ **Permanent Static IP Proxy:** `35.230.95.39` (Auto-Active)")
    if st.button("🔒 Lock Session", use_container_width=True):
        st.session_state.authenticated = False
        st.rerun()

is_light_theme = "Light" in chart_theme

if is_light_theme:
    bg_main = "#f8fafc"
    card_bg = "#ffffff"
    card_border = "#cbd5e1"
    text_color = "#0f172a"
    subtext_color = "#475569"
    banner_bg = "#f1f5f9"
    plot_paper = "#ffffff"
    plot_bg = "#fafbfd"
    plot_grid = "#edf2f7"
    axis_font = "#334155"
    candle_up = "#089981"
    candle_down = "#f23645"
    nav_bg = "#ffffff"
    nav_active_bg = "#2563eb"
    nav_active_txt = "#ffffff"
else:
    bg_main = "#0b0f17"
    card_bg = "#111827"
    card_border = "#263244"
    text_color = "#f8fafc"
    subtext_color = "#94a3b8"
    banner_bg = "#1e293b"
    plot_paper = "#111827"
    plot_bg = "#0b0f17"
    plot_grid = "#1e293b"
    axis_font = "#94a3b8"
    candle_up = "#10b981"
    candle_down = "#ef4444"
    nav_bg = "#161f30"
    nav_active_bg = "#2563eb"
    nav_active_txt = "#ffffff"

# ----------------- RESPONSIVE CSS (DESKTOP HORIZONTAL NAV / IPHONE VERTICAL NAV) -----------------
st.html(f"""
<style>
    /* Global anti-horizontal-scroll enforcement & top header theme sync */
    html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{
        overflow-x: hidden !important;
        max-width: 100vw !important;
        background-color: {bg_main} !important;
        color: {text_color} !important;
    }}
    header[data-testid="stHeader"] {{
        background-color: {bg_main} !important;
        color: {text_color} !important;
        border-bottom: 1px solid {card_border} !important;
    }}
    /* Left Sidebar full theme synchronization (Dark & Crisp Light Mode) */
    section[data-testid="stSidebar"],
    section[data-testid="stSidebar"] > div,
    div[data-testid="stSidebarContent"],
    div[data-testid="stSidebarUserContent"] {{
        background-color: {card_bg} !important;
        color: {text_color} !important;
        border-right: 1px solid {card_border} !important;
    }}
    section[data-testid="stSidebar"] h1,
    section[data-testid="stSidebar"] h2,
    section[data-testid="stSidebar"] h3,
    section[data-testid="stSidebar"] h4,
    section[data-testid="stSidebar"] p,
    section[data-testid="stSidebar"] label,
    section[data-testid="stSidebar"] span,
    section[data-testid="stSidebar"] div[data-testid="stMarkdownContainer"] p,
    section[data-testid="stSidebar"] div[data-testid="stCaptionContainer"] p {{
        color: {text_color} !important;
    }}
    section[data-testid="stSidebar"] hr {{
        border-color: {card_border} !important;
    }}
    .block-container {{
        padding-top: 1.4rem !important;
        padding-bottom: 2.5rem !important;
        padding-left: 1rem !important;
        padding-right: 1rem !important;
        max-width: 1420px !important;
        overflow-x: hidden !important;
    }}

    /* =========================================================================
       SECTION NAVIGATION: HORIZONTAL ON DESKTOP, VERTICAL ON MOBILE / IPHONE
       ========================================================================= */
    .st-key-active_nav_section div[role="radiogroup"] {{
        display: flex !important;
        flex-direction: row !important;
        flex-wrap: nowrap !important;
        gap: 8px !important;
        width: 100% !important;
        background: {card_bg};
        padding: 6px;
        border-radius: 12px;
        border: 1px solid {card_border};
        box-sizing: border-box;
    }}
    .st-key-active_nav_section div[role="radiogroup"] > label {{
        flex: 1 1 0% !important;
        background: {nav_bg} !important;
        border: 1px solid {card_border} !important;
        border-radius: 8px !important;
        padding: 9px 8px !important;
        margin: 0 !important;
        cursor: pointer !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        transition: all 0.15s ease !important;
        min-height: 40px !important;
        box-sizing: border-box !important;
    }}
    /* Hide the default circular radio dot inside the main section navigator */
    .st-key-active_nav_section div[role="radiogroup"] > label > div:first-child,
    .st-key-active_nav_section div[data-baseweb="radio"] > div:first-child {{
        display: none !important;
    }}
    .st-key-active_nav_section div[role="radiogroup"] > label p {{
        font-weight: 700 !important;
        font-size: 0.9rem !important;
        color: {text_color} !important;
        margin: 0 !important;
        white-space: nowrap !important;
    }}
    .st-key-active_nav_section div[role="radiogroup"] > label:has(input:checked) {{
        background: {nav_active_bg} !important;
        border-color: {nav_active_bg} !important;
        box-shadow: 0 3px 10px rgba(37, 99, 235, 0.35) !important;
    }}
    .st-key-active_nav_section div[role="radiogroup"] > label:has(input:checked) p {{
        color: {nav_active_txt} !important;
    }}

    /* High-contrast Secondary & Primary Buttons across Desktop & Mobile */
    .stButton > button[kind="secondary"],
    .stButton > button:not([kind="primary"]) {{
        background-color: {nav_bg} !important;
        color: {text_color} !important;
        border: 1px solid {card_border} !important;
        font-weight: 700 !important;
        border-radius: 8px !important;
    }}
    .stButton > button[kind="secondary"] p,
    .stButton > button:not([kind="primary"]) p {{
        color: {text_color} !important;
        font-weight: 700 !important;
    }}
    .stButton > button[kind="secondary"]:hover,
    .stButton > button:not([kind="primary"]):hover {{
        border-color: #3b82f6 !important;
        background-color: {banner_bg} !important;
    }}
    .stButton > button[kind="primary"] {{
        background-color: #2563eb !important;
        color: #ffffff !important;
        border: 1px solid #3b82f6 !important;
        font-weight: 700 !important;
        border-radius: 8px !important;
    }}
    .stButton > button[kind="primary"] p {{
        color: #ffffff !important;
        font-weight: 700 !important;
    }}

    /* Pro Terminal Cards & Badges */
    .pro-card {{
        background: {card_bg};
        border: 1px solid {card_border};
        border-radius: 10px;
        padding: 10px 14px;
        box-sizing: border-box;
        width: 100%;
    }}
    .badge-live {{
        background-color: {'#dcfce7' if is_light_theme else 'rgba(16,185,129,0.15)'};
        color: {'#15803d' if is_light_theme else '#34d399'};
        border: 1px solid {'#86efac' if is_light_theme else 'rgba(16,185,129,0.35)'};
        font-weight: 700;
        padding: 2px 8px;
        border-radius: 12px;
        font-size: 0.72rem;
        display: inline-flex;
        align-items: center;
        gap: 4px;
    }}
    .badge-funding-pos {{
        background-color: {'#ecfdf5' if is_light_theme else 'rgba(16,185,129,0.12)'};
        color: {'#059669' if is_light_theme else '#34d399'};
        font-weight: 600;
        padding: 2px 6px;
        border-radius: 6px;
        font-size: 0.72rem;
    }}
    .badge-funding-neg {{
        background-color: {'#fff1f2' if is_light_theme else 'rgba(244,63,94,0.15)'};
        color: {'#e11d48' if is_light_theme else '#fb7185'};
        font-weight: 600;
        padding: 2px 6px;
        border-radius: 6px;
        font-size: 0.72rem;
    }}
    .badge-buy {{
        background-color: {'#dcfce7' if is_light_theme else 'rgba(16,185,129,0.18)'};
        color: {'#16a34a' if is_light_theme else '#34d399'};
        border: 1px solid {'#86efac' if is_light_theme else '#059669'};
        font-weight: 700;
        padding: 3px 10px;
        border-radius: 6px;
        font-size: 0.82rem;
    }}
    .badge-sell {{
        background-color: {'#fee2e2' if is_light_theme else 'rgba(239,68,68,0.18)'};
        color: {'#dc2626' if is_light_theme else '#f87171'};
        border: 1px solid {'#fca5a5' if is_light_theme else '#dc2626'};
        font-weight: 700;
        padding: 3px 10px;
        border-radius: 6px;
        font-size: 0.82rem;
    }}
    /* Responsive Grid for Movers */
    .movers-grid {{
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(135px, 1fr));
        gap: 8px;
        width: 100%;
        margin-bottom: 10px;
    }}
    .mover-pill {{
        background: {card_bg};
        border: 1px solid {card_border};
        border-radius: 8px;
        padding: 8px 10px;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
    }}
    div[data-testid="stMetric"] {{
        background: {card_bg};
        border: 1px solid {card_border};
        border-radius: 8px;
        padding: 8px 10px !important;
    }}
    div[data-testid="stMetricLabel"],
    div[data-testid="stMetricLabel"] > div,
    div[data-testid="stMetricLabel"] p,
    div[data-testid="stMetricLabel"] span {{
        font-size: 0.78rem !important;
        font-weight: 600 !important;
        color: {'#475569' if is_light_theme else '#cbd5e1'} !important;
    }}
    div[data-testid="stMetricValue"],
    div[data-testid="stMetricValue"] > div,
    div[data-testid="stMetricValue"] p,
    div[data-testid="stMetricValue"] span {{
        font-size: 1.08rem !important;
        font-weight: 800 !important;
        color: {text_color} !important;
    }}

    /* High-contrast text for all Radio Buttons (Nav, Timeframes 1m/5m/15m/1h/4h/1d, Tickets) */
    div[role="radiogroup"] label,
    div[role="radiogroup"] label p,
    div[role="radiogroup"] label span,
    div[data-baseweb="radio"] div,
    div[data-baseweb="radio"] p,
    div[data-baseweb="radio"] span {{
        color: {text_color} !important;
        font-weight: 700 !important;
    }}
    div[role="radiogroup"] > label {{
        background: {nav_bg} !important;
        border: 1px solid {card_border} !important;
        border-radius: 8px !important;
        padding: 5px 10px !important;
        margin-right: 4px !important;
    }}
    div[role="radiogroup"] > label:has(input:checked) {{
        background: {nav_active_bg} !important;
        border-color: #3b82f6 !important;
    }}
    div[role="radiogroup"] > label:has(input:checked) p,
    div[role="radiogroup"] > label:has(input:checked) span {{
        color: #ffffff !important;
    }}

    /* High-contrast text for all Widget Labels, Markdown, Captions, Expanders, Selectboxes & Inputs */
    div[data-testid="stWidgetLabel"] p,
    div[data-testid="stWidgetLabel"] label,
    div[data-testid="stMarkdownContainer"] p,
    div[data-testid="stMarkdownContainer"] li,
    div[data-testid="stMarkdownContainer"] h1,
    div[data-testid="stMarkdownContainer"] h2,
    div[data-testid="stMarkdownContainer"] h3,
    div[data-testid="stMarkdownContainer"] h4,
    div[data-testid="stCaptionContainer"],
    div[data-testid="stCaptionContainer"] p,
    div[data-testid="stExpander"] summary p,
    div[data-testid="stExpander"] summary span,
    div[data-testid="stAlert"] p,
    div[data-testid="stAlert"] span {{
        color: {text_color} !important;
    }}
    div[data-testid="stMarkdownContainer"] code,
    div[data-testid="stCaptionContainer"] code,
    div[data-testid="stAlert"] code {{
        background-color: {banner_bg} !important;
        color: {'#0284c7' if is_light_theme else '#38bdf8'} !important;
        padding: 2px 6px !important;
        border-radius: 5px !important;
        border: 1px solid {card_border} !important;
        font-weight: 700 !important;
    }}
    div[data-testid="stExpander"],
    div[data-testid="stExpander"] details,
    div[data-testid="stExpander"] summary {{
        background-color: {card_bg} !important;
        color: {text_color} !important;
        border-color: {card_border} !important;
        border-radius: 8px !important;
    }}
    div[data-testid="stAlert"] {{
        background-color: {banner_bg} !important;
        color: {text_color} !important;
        border: 1px solid {card_border} !important;
    }}
    div[data-baseweb="select"] > div,
    div[data-baseweb="input"],
    div[data-baseweb="base-input"],
    div[data-testid="stNumberInputContainer"],
    button[data-testid="stNumberInputStepDown"],
    button[data-testid="stNumberInputStepUp"] {{
        background-color: {nav_bg} !important;
        color: {text_color} !important;
        border-color: {card_border} !important;
    }}
    div[data-baseweb="select"] span,
    div[data-baseweb="select"] div,
    div[data-baseweb="input"] input,
    div[data-baseweb="base-input"] input,
    button[data-testid="stNumberInputStepDown"] svg,
    button[data-testid="stNumberInputStepUp"] svg {{
        background-color: transparent !important;
        color: {text_color} !important;
        fill: {text_color} !important;
        -webkit-text-fill-color: {text_color} !important;
    }}
    div[data-baseweb="popover"] div,
    ul[role="listbox"],
    li[role="option"] {{
        background-color: {card_bg} !important;
        color: {text_color} !important;
    }}
    li[role="option"]:hover {{
        background-color: {banner_bg} !important;
    }}

    /* Pro Terminal Native HTML Tables (Dark & Crisp Light Mode, Zero Row Clipping) */
    .pro-table-wrap {{
        width: 100%;
        overflow-x: auto;
        background: {card_bg};
        border: 1px solid {card_border};
        border-radius: 10px;
        margin-top: 6px;
        margin-bottom: 12px;
    }}
    table.pro-table {{
        width: 100%;
        border-collapse: collapse;
        font-size: 0.84rem;
        color: {text_color};
        background: {card_bg};
    }}
    table.pro-table thead th {{
        background: {banner_bg};
        color: {subtext_color};
        font-weight: 700;
        text-align: left;
        padding: 9px 12px;
        border-bottom: 1px solid {card_border};
        white-space: nowrap;
        font-size: 0.78rem;
        text-transform: uppercase;
        letter-spacing: 0.02em;
    }}
    table.pro-table tbody td {{
        padding: 8px 12px;
        border-bottom: 1px solid {card_border};
        color: {text_color};
        white-space: nowrap;
        font-weight: 600;
    }}
    table.pro-table tbody tr:hover td {{
        background: {nav_bg};
    }}
    table.pro-table tfoot td {{
        background: {banner_bg};
        color: {text_color};
        font-weight: 800;
        padding: 10px 12px;
        border-top: 2px solid #3b82f6;
        white-space: nowrap;
        font-size: 0.88rem;
    }}

    /* =========================================================================
       MOBILE & IPHONE AIR RESPONSIVE RULES (<= 768px)
       - Vertical Section Selector on iPhone/Mobile
       - 3-per-row Quick-Tap Asset Switcher Buttons
       ========================================================================= */
    @media only screen and (max-width: 768px) {{
        .block-container {{
            padding: 0.8rem 0.55rem 2rem 0.55rem !important;
        }}
        /* Vertical section selection on Mobile & iPhone */
        .st-key-active_nav_section div[role="radiogroup"] {{
            flex-direction: column !important;
            gap: 6px !important;
            padding: 8px !important;
        }}
        .st-key-active_nav_section div[role="radiogroup"] > label {{
            width: 100% !important;
            flex: 1 1 100% !important;
            justify-content: flex-start !important;
            padding: 11px 14px !important;
            min-height: 44px !important;
        }}
        .st-key-active_nav_section div[role="radiogroup"] > label p {{
            font-size: 0.95rem !important;
            width: 100% !important;
            display: flex !important;
            justify-content: space-between !important;
            align-items: center !important;
        }}
        .st-key-active_nav_section div[role="radiogroup"] > label p::after {{
            content: "›";
            font-size: 1.2rem;
            opacity: 0.75;
        }}
        /* Keep Quick-Switch Asset buttons in a compact 3-column grid on iPhone */
        .st-key-quick_asset_bar div[data-testid="stHorizontalBlock"] {{
            display: flex !important;
            flex-direction: row !important;
            flex-wrap: wrap !important;
            gap: 6px !important;
        }}
        .st-key-quick_asset_bar div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"],
        .st-key-quick_asset_bar div[data-testid="stHorizontalBlock"] > div[data-testid="column"] {{
            min-width: calc(33.33% - 6px) !important;
            flex: 1 1 calc(33.33% - 6px) !important;
        }}
        input, select, textarea {{
            font-size: 16px !important;
        }}
    }}
    /* High-Tech AI Advisor Chat Window & Circular Avatars */
    .st-key-ai_advisor_chat_shell {{
        scroll-margin-top: 14px;
    }}
    div[data-testid="stChatMessageAvatarUser"] img,
    div[data-testid="stChatMessageAvatarAssistant"] img,
    div[data-testid="stChatMessageAvatarCustom"] img {{
        border-radius: 50% !important;
        object-fit: cover !important;
        width: 36px !important;
        height: 36px !important;
    }}
    div[data-testid="stChatMessageAvatarAssistant"] img {{
        box-shadow: 0 0 10px rgba(0, 229, 255, 0.45), 0 0 2px rgba(99, 102, 241, 0.8) !important;
        background: #0b1020 !important;
    }}
    div[data-testid="stChatMessageAvatarUser"] img {{
        border: 1.5px solid rgba(148, 163, 184, 0.55) !important;
    }}
    /* Remove vertical whitespace gap from 0px auto-scroll helper iframes */
    div[data-testid="stIFrame"][height="0"],
    iframe[height="0"] {{
        display: block !important;
        height: 0 !important;
        min-height: 0 !important;
        margin: 0 !important;
        padding: 0 !important;
        border: none !important;
    }}
</style>
""")

# ==============================================================================
# 1. PROMINENT ASSET SWITCHER + LIVE PRICE & MATCHED PNL HEADER
# ==============================================================================
# Ensure dropdown widget state is always synced with st.session_state.selected_pair
if st.session_state.get("pair_selector_widget") != st.session_state.selected_pair:
    st.session_state.pair_selector_widget = st.session_state.selected_pair

selected_pair = st.session_state.selected_pair
asset_name = clean_sym(selected_pair)

# Check if any active live position or App/API lock exists
_all_live_pos = get_cached_positions() or []
_slot_info = _slot_status
_active_pos_pairs = [p["pair"] for p in _all_live_pos if p.get("pair") in GLOBAL_FUTURES_PAIRS]
for _sp in list(_slot_info.get("active_pairs") or []) + ([_slot_info.get("active_pair")] if _slot_info.get("active_pair") else []):
    if _sp in GLOBAL_FUTURES_PAIRS and _sp not in _active_pos_pairs:
        _active_pos_pairs.append(_sp)

# Top Quick-Switch Asset Bar (Always visible on iPhone Air & Desktop!)
with st.container(key="quick_asset_bar"):
    sw_col_drop, sw_col_btns = st.columns([1.2, 2.2])
    with sw_col_drop:
        st.selectbox(
            "🪙 Switch Crypto Asset (All 25+ Futures)",
            GLOBAL_FUTURES_PAIRS,
            format_func=lambda p: f"🪙 {clean_sym(p)} / USDT  ({'🟢 OPEN TRADE' if p in _active_pos_pairs else p})",
            key="pair_selector_widget",
            on_change=_on_pair_dropdown_change,
        )
    with sw_col_btns:
        st.markdown(
            f"<div style='font-size:0.78rem; font-weight:700; color:{subtext_color}; margin-bottom:4px;'>"
            f"⚡ 1-TAP SWITCH ASSET (Active: <b style='color:#3b82f6;'>{asset_name}/USDT</b>)</div>",
            unsafe_allow_html=True,
        )
        # Build 6 quick-switch asset buttons: prioritize any active trade coin + current coin + top favorites
        quick_coins = []
        for ap in _active_pos_pairs:
            if ap not in quick_coins:
                quick_coins.append(ap)
        for fp in ["B-ETH_USDT", "B-BTC_USDT", "B-SOL_USDT", "B-INJ_USDT", "B-DOGE_USDT", "B-XRP_USDT"]:
            if fp not in quick_coins and len(quick_coins) < 6:
                quick_coins.append(fp)
        if selected_pair not in quick_coins:
            quick_coins[-1] = selected_pair

        q_cols = st.columns(len(quick_coins))
        for idx_qc, qc_pair in enumerate(quick_coins):
            qc_sym = clean_sym(qc_pair)
            is_cur = (qc_pair == selected_pair)
            is_open_tr = (qc_pair in _active_pos_pairs)
            btn_prefix = "🟢 " if is_open_tr else ("✅ " if is_cur else "")
            q_cols[idx_qc].button(
                f"{btn_prefix}{qc_sym}",
                key=f"top_qswitch_{qc_pair}",
                on_click=_switch_pair_and_nav,
                args=(qc_pair, None, None),
                type="primary" if is_cur else "secondary",
                use_container_width=True,
            )

# Single Unified Live Header Fragment (Live Price + Selected Asset PnL side-by-side)
@st.fragment(run_every="30s")
def render_unified_live_header(pair: str):
    sym = clean_sym(pair)
    tick = get_cached_ticker(pair)
    fund = get_cached_funding(pair)
    lp = float(tick.get("last_price", 0.0))
    chg = float(tick.get("change_24h", 0.0))
    chg_col = "#10b981" if chg >= 0 else "#ef4444"
    chg_sgn = "+" if chg >= 0 else ""
    fund_badge_class = "badge-funding-pos" if fund["is_positive"] else "badge-funding-neg"

    live_positions = get_cached_positions() or []
    matching_live = next((p for p in live_positions if p["pair"] == pair), None)
    other_live = [p for p in live_positions if p["pair"] != pair]

    h_price_col, h_pnl_col = st.columns(2)
    with h_price_col:
        st.html(f"""
            <div class="pro-card">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:4px;">
                    <span class="badge-live">● {sym}/USDT LIVE PRICE</span>
                    <span class="{fund_badge_class}">Fund: {fund['funding_rate_str']} ({fund['countdown']})</span>
                </div>
                <div style="margin-top:4px; display:flex; align-items:baseline; gap:8px; flex-wrap:wrap;">
                    <span style="font-size:1.35rem; font-weight:800; color:{text_color};">{fmt_px(lp)}</span>
                    <span style="font-size:0.88rem; font-weight:700; color:{chg_col};">{chg_sgn}{chg:.2f}% (24h)</span>
                </div>
            </div>
        """)

    with h_pnl_col:
        active_card_pos = matching_live or (other_live[0] if other_live else None)
        if active_card_pos:
            card_sym = clean_sym(active_card_pos["pair"])
            pnl_inr = float(active_card_pos["pnl_inr"])
            roe_pct = float(active_card_pos["roe_pct"])
            entry_p = float(active_card_pos["entry_price"])
            dir_str = active_card_pos["direction"]
            pnl_col = "#10b981" if pnl_inr >= 0 else "#ef4444"
            pnl_sgn = "+" if pnl_inr >= 0 else ""
            extra_count_str = f" (+{len(live_positions)-1} more)" if len(live_positions) > 1 else ""
            st.html(f"""
                <div class="pro-card" style="border-color:{pnl_col};">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:4px;">
                        <span style="font-weight:700; color:{pnl_col}; font-size:0.76rem;">● {card_sym} ACTIVE TRADE ({dir_str} {active_card_pos['leverage']}x){extra_count_str}</span>
                        <span style="font-size:0.74rem; color:{subtext_color};">Entry: {fmt_px(entry_p)}</span>
                    </div>
                    <div style="margin-top:4px; display:flex; align-items:baseline; gap:8px; flex-wrap:wrap;">
                        <span style="font-size:1.35rem; font-weight:800; color:{pnl_col};">{pnl_sgn}₹{pnl_inr:,.2f}</span>
                        <span style="font-size:0.88rem; font-weight:700; color:{pnl_col};">({pnl_sgn}{roe_pct:.2f}% ROE)</span>
                    </div>
                </div>
            """)
        else:
            pos = st.session_state.active_position
            if pos and pos.get("pair") == pair and lp > 0 and pos.get("status") in ("LIVE_FILLED", "PAPER_FILLED"):
                entry_p = float(pos.get("entry", 0.0))
                qty = float(pos.get("crypto_qty", 0.0))
                pos_dir = pos.get("direction") or pos.get("signal", "BUY")
                is_buy = str(pos_dir).upper() in ["BUY", "LONG"]
                u_inr = float(pos.get("usd_inr", 85.0))
                m_inr = float(pos.get("margin_inr", 100000))
                price_diff = (lp - entry_p) if is_buy else (entry_p - lp)
                pnl_usd = price_diff * qty
                pnl_inr = pnl_usd * u_inr
                roe_pct = (pnl_usd / (m_inr / u_inr)) * 100.0 if m_inr > 0 else 0.0
                pnl_col = "#10b981" if pnl_inr >= 0 else "#ef4444"
                pnl_sgn = "+" if pnl_inr >= 0 else ""
                st.html(f"""
                    <div class="pro-card" style="border-color:{pnl_col};">
                        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:4px;">
                            <span style="font-weight:700; color:{pnl_col}; font-size:0.76rem;">● {sym} PAPER ({pos_dir})</span>
                            <span style="font-size:0.74rem; color:{subtext_color};">Entry: {fmt_px(entry_p)}</span>
                        </div>
                        <div style="margin-top:4px; display:flex; align-items:baseline; gap:8px; flex-wrap:wrap;">
                            <span style="font-size:1.35rem; font-weight:800; color:{pnl_col};">{pnl_sgn}₹{pnl_inr:,.2f}</span>
                            <span style="font-size:0.88rem; font-weight:700; color:{pnl_col};">({pnl_sgn}{roe_pct:.2f}% ROE)</span>
                        </div>
                    </div>
                """)
            else:
                other_note = f"Wallet: ₹{wallet_data['total_inr']:,.2f} • AutoTrade: {'ON 🚀' if autotrade_on else 'OFF'}"
                st.html(f"""
                    <div class="pro-card">
                        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:4px;">
                            <span style="font-weight:700; color:{subtext_color}; font-size:0.76rem;">● {sym}/USDT POSITION</span>
                            <span style="font-size:0.74rem; color:{subtext_color};">{other_note}</span>
                        </div>
                        <div style="margin-top:4px; display:flex; align-items:baseline; gap:8px; flex-wrap:wrap;">
                            <span style="font-size:1.25rem; font-weight:800; color:{subtext_color};">FLAT (No {sym} Position)</span>
                        </div>
                    </div>
                """)

render_unified_live_header(selected_pair)

if not wallet_data.get("is_live_api"):
    coindcx_engine._trigger_bg_wallet_refresh()
    coindcx_engine._trigger_bg_positions_refresh()

ticker = get_cached_ticker(selected_pair)
live_price = float(ticker.get("last_price", 0.0))

# ==============================================================================
# 2. RESPONSIVE SECTION SELECTOR (VERTICAL ON MOBILE/IPHONE, HORIZONTAL ON DESKTOP)
# ==============================================================================
if st.session_state.get("active_nav_section") not in NAV_SECTIONS:
    st.session_state.active_nav_section = "🧪 Backtest" if _is_experiment_env else NAV_SECTIONS[0]

active_section = st.radio(
    "Navigate Section",
    NAV_SECTIONS,
    horizontal=True,
    label_visibility="collapsed",
    key="active_nav_section",
)

levels = get_cached_box_levels(selected_pair) if active_section in ("🎯 Execute", "📈 Chart & Levels") else None

# ==============================================================================
# SECTION 1: HIGH-VOLATILITY SIGNALS & WATCHLIST MATRIX
# ==============================================================================
if active_section == "⚡ Signals":
    if not monitor_pairs or not monitor_strategy_ids:
        st.info("Select at least one derivative and strategy in the sidebar settings.")
    else:
        hdr_s1, hdr_s2 = st.columns([3.2, 1.0])
        with hdr_s1:
            slot_now = _slot_status
            _s_cnt = int(slot_now.get("count", 0) or 0)
            _s_max = int(slot_now.get("max_slots", coindcx_engine.get_effective_max_concurrent_trades()) or coindcx_engine.get_effective_max_concurrent_trades())
            _s_list = slot_now.get("active_pairs") or ([slot_now.get("active_pair")] if slot_now.get("active_pair") else [])
            _s_pairs = ", ".join(clean_sym(p) for p in _s_list if p)
            if slot_now.get("is_occupied"):
                st.warning(
                    f"🔒 **{_s_max}-Slot Wallet Full ({_s_cnt}/{_s_max} Active):** `{_s_pairs}` • "
                    f"All {_s_max} concurrent trade {'slots are' if _s_max != 1 else 'slot is'} currently occupied."
                )
            elif _s_cnt > 0:
                st.info(
                    f"🟢 **Active Trades ({_s_cnt}/{_s_max} Slots):** `{_s_pairs}` • **{_s_max - _s_cnt} Slot(s) Available** • "
                    f"Single-Trade Margin: **₹{margin_inr:,.2f}** (`{leverage}x`) • AutoTrade: **{'ON 🚀' if autotrade_on else 'OFF'}**"
                )
            else:
                st.caption(
                    f"🟢 **App Slots Free (0/{_s_max})** • Wallet: **₹{wallet_data['total_inr']:,.2f}** • Single-Trade Margin: **₹{margin_inr:,.2f}** (`{leverage}x`) • "
                    f"AutoTrade: **{'ON 🚀' if autotrade_on else 'OFF'}**"
                )
        with hdr_s2:
            if st.button("🔄 Scan Now", key="btn_force_rescan_signals", use_container_width=True):
                try:
                    if signal_monitor and hasattr(signal_monitor, "_LAST_SCAN_CACHE"):
                        signal_monitor._LAST_SCAN_CACHE["ts"] = 0.0
                except Exception:
                    pass
                get_cached_market_regime.clear()
                get_cached_top_movers.clear()
                get_cached_signals_scan.clear()
                st.rerun()

        st.caption(f"🧭 **Detected Market Trend:** {_live_regime_info.get('summary', '')}")

        # Top 6 High-Volatility Movers Grid
        top_movers = get_cached_top_movers(tuple(monitor_pairs), top_n=min(6, len(monitor_pairs)))
        if top_movers:
            cards_html = []
            for idx_m, mv in enumerate(top_movers):
                chg_c = "#10b981" if mv["change_24h_pct"] >= 0 else "#ef4444"
                cards_html.append(
                    f"<div class='mover-pill'>"
                    f"<div style='display:flex;justify-content:space-between;font-size:0.75rem;color:{subtext_color};font-weight:700;'>"
                    f"<span>#{idx_m+1} {mv['symbol']}</span><span style='color:{chg_c};'>{mv['change_24h_pct']:+.1f}%</span></div>"
                    f"<div style='font-size:0.98rem;font-weight:800;color:{text_color};margin:2px 0;'>{fmt_px(mv['last_price'])}</div>"
                    f"<div style='font-size:0.72rem;color:#3b82f6;font-weight:700;'>24h Range: {mv['range_24h_pct']:.1f}%</div>"
                    f"</div>"
                )
            st.html(f"<div class='movers-grid'>{''.join(cards_html)}</div>")

        results = get_cached_signals_scan(
            tuple(monitor_pairs), round(float(margin_inr), 0), int(leverage), round(float(usd_inr), 0),
            tuple(monitor_strategy_ids), bool(monitor_on), bool(autotrade_on)
        )
        active_signals = [r for r in results if r.get("signal") and r["signal"].get("signal") not in (None, "NEUTRAL")]

        # If AutoTrade is ON and the 1-Slot is still free (e.g., scan came from 45s cache before AutoTrade ran),
        # immediately execute the highest-priority confirmed signal so already-confirmed signals trigger right away!
        if autotrade_on and active_signals and not _slot_status.get("is_occupied"):
            _just_autotraded = next((r for r in results if r.get("autotraded")), None)
            if _just_autotraded:
                st.session_state["last_autotrade_banner"] = (
                    f"🚀 **AutoTrade Executed ({clean_sym(_just_autotraded['pair'])}):** {_just_autotraded.get('message', '')}"
                )
                get_cached_positions.clear()
                get_cached_balance.clear()
                st.rerun()
            elif not any(r.get("autotrade_error") for r in active_signals):
                _open_set = set(_slot_status.get("active_pairs") or [])
                if _slot_status.get("active_pair"):
                    _open_set.add(_slot_status.get("active_pair"))
                _elig_signals = [
                    r for r in active_signals
                    if r.get("pair") not in _open_set
                    and (
                        signal_monitor._autotrade_signal_eligible(
                            str((r.get("signal") or {}).get("strategy_id") or r.get("strategy_id") or strategy_registry.DEFAULT_STRATEGY_ID),
                            (r.get("signal") or {}).get("signal"),
                            selected_autotrade_mode,
                        )
                        if signal_monitor and hasattr(signal_monitor, "_autotrade_signal_eligible")
                        else r.get("strategy_id", strategy_registry.DEFAULT_STRATEGY_ID) == strategy_registry.DEFAULT_STRATEGY_ID
                    )
                ]
                if not _elig_signals:
                    _top_r = None
                else:
                    _top_r = _elig_signals[0]
            if not _just_autotraded and not any(r.get("autotrade_error") for r in active_signals) and locals().get("_top_r"):
                _ok_now, _msg_now, _ = coindcx_engine.execute_autotrade_two_entry_signal(
                    pair=_top_r["pair"],
                    sig=_top_r["signal"],
                    single_trade_margin_inr=float(margin_inr),
                    leverage=int(leverage),
                    usd_inr=float(usd_inr),
                )
                if _ok_now:
                    st.session_state["last_autotrade_banner"] = (
                        f"🚀 **AutoTrade Executed ({clean_sym(_top_r['pair'])}):** {_msg_now}"
                    )
                    get_cached_signals_scan.clear()
                    get_cached_positions.clear()
                    get_cached_balance.clear()
                    st.rerun()
                else:
                    _top_r["autotrade_error"] = _msg_now

        if st.session_state.get("last_autotrade_banner"):
            st.success(st.session_state.pop("last_autotrade_banner"))

        for _err_r in active_signals:
            if _err_r.get("autotrade_error"):
                st.warning(f"⚠️ **AutoTrade Notice ({clean_sym(_err_r['pair'])}):** {_err_r['autotrade_error']}")

        # 📲 iPhone Air CoinDCX Push Notification Reader & Synced Feed
        _recent_push_list = coindcx_engine.get_recent_coindcx_notifications(limit=5)
        with st.expander(
            f"📲 CoinDCX iPhone Air Notification Reader ({len(_recent_push_list)} Recent)",
            expanded=True,
        ):
            st.caption(
                "Captures CoinDCX mobile push notifications from your **iPhone Air Shortcut** (`?coindcx_alert=...`) "
                "or pasted text below, converts them into our **100% Maker Limit + Structural Runner + Daily Box** setup, "
                "and syncs them to the `CoinDCX_Notifications` tab in Google Sheets so you can view & execute from iPhone or Desktop."
            )
            _p_col1, _p_col2 = st.columns([3.2, 1.0])
            with _p_col1:
                _manual_push_txt = st.text_input(
                    "Paste or Test a CoinDCX Notification",
                    placeholder="e.g. 🚀 SOL/USDT surged +5.8% in 1h — Futures Bullish Breakout!",
                    key="manual_coindcx_push_input",
                    label_visibility="collapsed",
                )
            with _p_col2:
                if st.button("📲 Parse & Load", key="btn_parse_manual_push", type="primary", use_container_width=True):
                    if _manual_push_txt and _manual_push_txt.strip():
                        _res_p = coindcx_engine.record_coindcx_push_notification(
                            _manual_push_txt.strip(),
                            margin_inr=float(margin_inr),
                            leverage=int(leverage),
                            usd_inr=float(usd_inr),
                        )
                        if _res_p.get("ok"):
                            st.session_state["incoming_coindcx_push"] = _res_p
                            st.rerun()
                        else:
                            st.error(_res_p.get("error", "Could not parse notification."))
            if _recent_push_list:
                for _idx_p, _item_p in enumerate(_recent_push_list[:3]):
                    if not _item_p.get("ok"):
                        st.info(f"🕒 `{_item_p.get('timestamp', '')}` — Raw: `{_item_p.get('raw_text', '')}` ({_item_p.get('error', '')})")
                        continue
                    _p_pair = _item_p["pair"]
                    _p_sym = clean_sym(_p_pair)
                    _p_sig = _item_p.get("signal", "LONG")
                    _p_badge = "badge-buy" if _p_sig == "LONG" else "badge-sell"
                    _raw_clean = str(_item_p.get("raw_text", "")).replace("$", "&#36;")
                    with st.container(border=True):
                        st.markdown(
                            f"<span class='{_p_badge}'>{_p_sig} {_p_sym}/USDT</span> &nbsp; "
                            f"**📲 iPhone Air CoinDCX Alert** (`{_item_p.get('timestamp', '')}`) • Bias: **{_item_p.get('daily_bias', 'RANGE')}**<br>"
                            f"<span style='font-size:0.82rem;opacity:0.85;'>Raw Notification: <code>{_raw_clean[:180]}</code></span>",
                            unsafe_allow_html=True,
                        )
                        pm1, pm2, pm3, pm4 = st.columns(4)
                        pm1.metric("Entry (100% Limit)", fmt_px(_item_p["entry"]))
                        pm2.metric("TP1 (50% Book)", fmt_px(_item_p["tp1"]))
                        pm3.metric("TP2 (50% Runner)", fmt_px(_item_p["tp2"]))
                        pm4.metric("Catastrophe SL", fmt_px(_item_p["stop_loss"]))
                        pb1, pb2 = st.columns(2)
                        if pb1.button(
                            f"🎯 Load {_p_sym} into Execute",
                            key=f"btn_load_push_{_idx_p}_{_p_pair}",
                            use_container_width=True,
                        ):
                            st.session_state["incoming_coindcx_push"] = _item_p
                            st.session_state["_applied_push_ts"] = ""
                            st.rerun()
                        if pb2.button(
                            f"🤖 Execute {_p_sym} 100% Limit + Runner (₹{margin_inr:,.0f} @ {leverage}x)",
                            key=f"btn_exec_push_{_idx_p}_{_p_pair}",
                            type="primary",
                            use_container_width=True,
                        ):
                            _ok_p, _msg_p, _ = coindcx_engine.execute_autotrade_two_entry_signal(
                                pair=_p_pair,
                                sig=_item_p,
                                single_trade_margin_inr=float(margin_inr),
                                leverage=int(leverage),
                                usd_inr=float(usd_inr),
                            )
                            if _ok_p:
                                st.session_state["last_autotrade_banner"] = f"🚀 **Executed CoinDCX Push Alert ({_p_sym}):** {_msg_p}"
                                get_cached_positions.clear()
                                get_cached_balance.clear()
                                st.rerun()
                            else:
                                st.error(_msg_p)

        if active_signals:
            st.markdown(f"#### 🔥 Active Confirmed Signals ({len(active_signals)})")
            for r in active_signals:
                pair_r = r["pair"]
                name_r = clean_sym(pair_r)
                sig = r["signal"]
                is_l = sig["signal"] == "LONG"
                badge = "badge-buy" if is_l else "badge-sell"
                with st.container(border=True):
                    _trig_txt = str(sig.get("trigger_reason") or sig.get("trigger_zone") or "").replace("$", "&#36;")
                    st.markdown(
                        f"<span class='{badge}'>{sig['signal']} {name_r}/USDT</span> &nbsp; "
                        f"**{r['strategy_name']}** • {_trig_txt}",
                        unsafe_allow_html=True
                    )
                    m1, m2, m3, m4 = st.columns(4)
                    _is_ema_sig = (str(sig.get("strategy_id") or r.get("strategy_id")) == "ema50_200")
                    m1.metric("Entry (100% Limit)", fmt_px(sig["entry"]))
                    m2.metric("TP1 (50% -> Lock SL)", fmt_px(sig["tp1"]), f"+{sig['roe_tp1']}% ROE")
                    m3.metric("TP2 (RL/RH Runner)" if _is_ema_sig else "TP2 (50% Runner)", fmt_px(sig["tp2"]), f"+{sig['roe_tp2']}% ROE")
                    m4.metric("SL (15m 200 EMA)" if _is_ema_sig else "Catastrophe SL", fmt_px(sig["stop_loss"]), f"-{sig['roe_sl']}% ROE")

                    b1, b2 = st.columns(2)
                    b1.button(
                        f"🎯 Load {name_r} into Execute",
                        key=f"btn_load_sig_{r['strategy_id']}_{pair_r}",
                        use_container_width=True,
                        on_click=_switch_pair_and_nav,
                        args=(pair_r, "🎯 Execute", r["strategy_name"]),
                    )
                    if b2.button(
                        f"🤖 Auto-Execute {name_r} (₹{margin_inr:,.0f} @ {leverage}x)",
                        key=f"btn_auto_exec_{r['strategy_id']}_{pair_r}",
                        type="primary",
                        use_container_width=True,
                    ):
                        ok_a, msg_a, _ = coindcx_engine.execute_autotrade_two_entry_signal(
                            pair=pair_r, sig={**sig, "manual_override": True}, single_trade_margin_inr=margin_inr, leverage=leverage, usd_inr=usd_inr
                        )
                        if ok_a:
                            st.session_state["last_autotrade_banner"] = f"🚀 **Auto-Executed ({name_r}):** {msg_a}"
                            get_cached_signals_scan.clear()
                            get_cached_positions.clear()
                            get_cached_balance.clear()
                            st.rerun()
                        else:
                            st.error(msg_a)

        # ✋ Manual Trade Signals Feed (Box Sweep + Shifted Flip • 15m 50/200 EMA • 15m 9 EMA + VWAP)
        _manual_sigs_all = get_cached_manual_signals_scan(
            tuple(monitor_pairs), round(float(margin_inr), 0), int(leverage), round(float(usd_inr), 0)
        )
        _ms_hdr_c1, _ms_hdr_c2, _ms_hdr_c3 = st.columns([2.2, 1.4, 1.0])
        with _ms_hdr_c1:
            st.markdown(f"#### ✋ Manual Trade Signals ({len(_manual_sigs_all)}) — Box Sweep • 15m 50/200 EMA • 15m 9 EMA + VWAP")
        with _ms_hdr_c2:
            _ms_filter = st.selectbox(
                "Filter Manual Strategy",
                ["All 3 Strategies", "Box Sweep (+ Shifted Flip)", "15m 50/200 EMA", "15m 9 EMA + VWAP"],
                index=0,
                label_visibility="collapsed",
                key="manual_signals_filter_sb",
            )
        with _ms_hdr_c3:
            if st.button("📧 Email Signals Now", key="btn_email_manual_signals_now", use_container_width=True):
                if signal_monitor and hasattr(signal_monitor, "scan_manual_trade_signals"):
                    _em_res = signal_monitor.scan_manual_trade_signals(
                        pairs=list(monitor_pairs),
                        margin_inr=float(margin_inr),
                        leverage=int(leverage),
                        usd_inr=float(usd_inr),
                        send_emails=True,
                        bypass_cache=True,
                    )
                    _em_cnt = sum(1 for _x in _em_res if _x.get("emailed"))
                    if _em_cnt > 0:
                        st.success(f"📧 Sent {_em_cnt} Manual Signal email alert(s) with 1-click Execute & Chart links!")
                    else:
                        st.info("ℹ️ No new un-emailed Manual-Only signals right now (or 24/7 Email Alerts toggle is OFF in Sidebar).")

        _ms_filtered = []
        for _ms in _manual_sigs_all:
            _ms_sid = _ms.get("strategy_id")
            if _ms_filter == "Box Sweep (+ Shifted Flip)" and _ms_sid != "box_theory":
                continue
            if _ms_filter == "15m 50/200 EMA" and _ms_sid != "ema50_200":
                continue
            if _ms_filter == "15m 9 EMA + VWAP" and _ms_sid != "ema9_vwap_15m":
                continue
            _ms_filtered.append(_ms)

        if _ms_filtered:
            for _mi, _ms in enumerate(_ms_filtered):
                _mpair = _ms["pair"]
                _mname = clean_sym(_mpair)
                _msig = _ms["signal"]
                _msid = _ms["strategy_id"]
                _mis_l = _msig["signal"] == "LONG"
                _mbadge = "badge-buy" if _mis_l else "badge-sell"
                _mtag = _ms.get("execution_tag", "✋ Manual Only (No AutoTrade)")
                _mtag_col = "#10b981" if _ms.get("autotrade_eligible") else "#f59e0b"
                with st.container(border=True):
                    _mtrig = str(_msig.get("trigger_reason") or _msig.get("trigger_zone") or "").replace("$", "&#36;")
                    st.markdown(
                        f"<span class='{_mbadge}'>{_msig['signal']} {_mname}/USDT</span> &nbsp; "
                        f"**{_ms['strategy_name']}** &nbsp; "
                        f"<span style='font-size:0.75rem;padding:2px 8px;border-radius:10px;background:{_mtag_col}22;color:{_mtag_col};font-weight:700;'>{_mtag}</span><br>"
                        f"<span style='font-size:0.84rem;opacity:0.9;'>{_mtrig}</span>",
                        unsafe_allow_html=True,
                    )
                    mm1, mm2, mm3, mm4 = st.columns(4)
                    mm1.metric("Entry", fmt_px(_msig["entry"]))
                    mm2.metric("TP1 (50% Book)", fmt_px(_msig["tp1"]), f"+{_msig.get('roe_tp1', 0)}%")
                    mm3.metric("TP2 (Runner)", fmt_px(_msig["tp2"]), f"+{_msig.get('roe_tp2', 0)}%")
                    mm4.metric("Stop Loss", fmt_px(_msig["stop_loss"]), f"-{_msig.get('roe_sl', 0)}%")

                    mb1, mb2, mb3 = st.columns(3)
                    mb1.button(
                        f"🎯 Load {_mname} in Execute",
                        key=f"btn_ms_exec_{_mi}_{_msid}_{_mpair}",
                        type="primary",
                        use_container_width=True,
                        on_click=_switch_pair_and_nav,
                        args=(_mpair, "🎯 Execute", _ms["strategy_name"], _msig, _msid),
                    )
                    mb2.button(
                        f"📈 Chart & Quick-Execute",
                        key=f"btn_ms_chart_{_mi}_{_msid}_{_mpair}",
                        use_container_width=True,
                        on_click=_switch_pair_and_nav,
                        args=(_mpair, "📈 Chart & Levels", None, None, _msid),
                    )
                    if mb3.button(
                        f"📧 Send Email Alert",
                        key=f"btn_ms_email_{_mi}_{_msid}_{_mpair}",
                        use_container_width=True,
                    ):
                        _ok_me, _msg_me = send_trade_email(
                            pair=_mpair,
                            direction=_msig["signal"],
                            entry=float(_msig["entry"]),
                            stop_loss=float(_msig["stop_loss"]),
                            tp1=float(_msig["tp1"]),
                            tp2=float(_msig["tp2"]),
                            margin_inr=float(margin_inr),
                            leverage=int(leverage),
                            zone=_msig.get("trigger_zone") or "",
                            kind="MANUAL_SIGNAL",
                            note=f"{_mtag}. Click below to review & execute manually on Execute or Chart tab.",
                            strategy_name=_ms["strategy_name"],
                            strategy_id=_msid,
                            trigger_reason=_msig.get("trigger_reason", ""),
                            levels=_msig.get("levels"),
                            manual_only=bool(_ms.get("manual_only", True)),
                        )
                        (st.success if _ok_me else st.error)(_msg_me)
        else:
            st.caption(
                "No live confirmed manual signals matching this filter right now. "
                "You can still plan & manually execute **Box Sweep**, **15m 50/200 EMA**, or **15m 9 EMA + VWAP** anytime on **🎯 Execute** or **📈 Chart & Levels**."
            )

        st.markdown("#### 📡 High-Volatility Watchlist Matrix")
        matrix_rows = []
        for pair_w in monitor_pairs:
            sym_w = clean_sym(pair_w)
            lv = get_cached_box_levels(pair_w)
            px = float(get_cached_ticker(pair_w).get("last_price", 0.0))
            pair_res = [r for r in results if r["pair"] == pair_w]
            active_r = next((r for r in pair_res if r.get("signal") and r["signal"].get("signal") not in (None, "NEUTRAL")), None)

            if lv and px > 0:
                if px >= lv["RH"]:
                    zone = "🔴 Sell Zone" if px <= lv["SH"] else "🔴 Above SH"
                elif px <= lv["RL"]:
                    zone = "🟢 Buy Zone" if px >= lv["SL"] else "🟢 Below SL"
                else:
                    zone = "⚪ Mid-Range"
                tb = lv.get("trend_bias", "RANGE")
                bias_lbl = "🟢 BULL" if tb == "BULLISH" else ("🔴 BEAR" if tb == "BEARISH" else "🟡 RANGE")
                sh_s, rh_s, mid_s, rl_s, sl_s = fmt_px(lv["SH"]), fmt_px(lv["RH"]), fmt_px(lv["MID"]), fmt_px(lv["RL"]), fmt_px(lv["SL"])
            else:
                zone, bias_lbl = "—", "—"
                sh_s = rh_s = mid_s = rl_s = sl_s = "—"

            sig_lv = next(
                (pr_r.get("signal", {}).get("levels", {}) for pr_r in pair_res if isinstance(pr_r.get("signal"), dict) and isinstance(pr_r["signal"].get("levels"), dict) and pr_r["signal"]["levels"].get("ema_15m_trend")),
                {},
            )
            _raw_15m = str(sig_lv.get("ema_15m_trend") or "")
            ema15_lbl = "🔴 50<200" if "BEAR" in _raw_15m else ("🟢 50>200" if "BULL" in _raw_15m else "—")
            sig_status = f"🔥 {active_r['signal']['signal']} ({active_r.get('strategy_name', '')[:12]})" if active_r else "⏳ Watching"
            matrix_rows.append({
                "Asset": sym_w,
                "Price": fmt_px(px),
                "Bias": bias_lbl,
                "15m EMA": ema15_lbl,
                "Zone": zone,
                "Status": sig_status,
                "SH": sh_s,
                "RH": rh_s,
                "MID": mid_s,
                "RL": rl_s,
                "SL": sl_s,
            })

        if matrix_rows:
            _m_trs = []
            for _mr in matrix_rows:
                _st_col = "#10b981" if "LONG" in _mr["Status"] else ("#ef4444" if "SHORT" in _mr["Status"] else subtext_color)
                _m_trs.append(
                    f"<tr>"
                    f"<td style='font-weight:800;'>{_mr['Asset']}</td>"
                    f"<td>{_mr['Price']}</td>"
                    f"<td>{_mr['Bias']}</td>"
                    f"<td>{_mr['15m EMA']}</td>"
                    f"<td>{_mr['Zone']}</td>"
                    f"<td style='color:{_st_col};font-weight:700;'>{_mr['Status']}</td>"
                    f"<td style='color:#ef4444;'>{_mr['SH']}</td>"
                    f"<td style='color:#f97316;'>{_mr['RH']}</td>"
                    f"<td style='color:#38bdf8;'>{_mr['MID']}</td>"
                    f"<td style='color:#10b981;'>{_mr['RL']}</td>"
                    f"<td style='color:#059669;'>{_mr['SL']}</td>"
                    f"</tr>"
                )
            st.html(
                f"<div class='pro-table-wrap'><table class='pro-table'>"
                f"<thead><tr><th>Asset</th><th>Price</th><th>Bias</th><th>15m EMA</th><th>Zone</th><th>Status</th>"
                f"<th>SH</th><th>RH</th><th>MID</th><th>RL</th><th>SL</th></tr></thead>"
                f"<tbody>{''.join(_m_trs)}</tbody></table></div>"
            )

# ==============================================================================
# SECTION 2: STREAMLINED ORDER EXECUTION STATION
# ==============================================================================
elif active_section == "🎯 Execute":
    cur_asset = clean_sym(selected_pair)
    cur_price = live_price
    wallet = get_cached_balance()
    live_positions = get_cached_positions() or []

    if st.session_state.last_order_status:
        los = st.session_state.last_order_status
        c_b, c_d = st.columns([0.92, 0.08])
        with c_b:
            msg_txt = f"**[{los.get('timestamp', '')}] ({clean_sym(los.get('pair', ''))}):** {los.get('msg', '')}"
            if los.get("type") == "error":
                st.error(msg_txt)
            elif los.get("type") == "success":
                st.success(msg_txt)
            else:
                st.info(msg_txt)
        with c_d:
            if st.button("✕", key="btn_dismiss_banner"):
                st.session_state.last_order_status = None
                st.rerun()

    exec_left, exec_right = st.columns([1.05, 1.05])

    with exec_left:
        st.markdown(f"#### 🎛️ Order Setup — {cur_asset}/USDT")
        _exec_brk = get_cached_shifted_box_state(selected_pair) or {}
        _exec_reconfig = _exec_brk.get("reconfig")
        if isinstance(_exec_reconfig, dict):
            if _exec_reconfig.get("state") == "SHIFTED_UP":
                _rc_banner = (
                    f"🔄 **Broken Upper Box ({_exec_reconfig['trigger']} — Manual Shifted-Box Flip):** "
                    f"AutoTrade RH/SH short fades are **BLOCKED**. Old Resistance flipped to New Buy Zone "
                    f"**RL {fmt_px(_exec_reconfig['RL'])} / SL {fmt_px(_exec_reconfig['SL'])}** → "
                    f"MID **{fmt_px(_exec_reconfig['MID'])}** → New RH **{fmt_px(_exec_reconfig['RH'])}** (Manual Only — No AutoTrade)."
                )
            else:
                _rc_banner = (
                    f"🔄 **Broken Lower Box ({_exec_reconfig['trigger']} — Manual Shifted-Box Flip):** "
                    f"AutoTrade RL/SL long fades are **BLOCKED**. Old Support flipped to New Sell Zone "
                    f"**RH {fmt_px(_exec_reconfig['RH'])} / SH {fmt_px(_exec_reconfig['SH'])}** → "
                    f"MID **{fmt_px(_exec_reconfig['MID'])}** → New RL **{fmt_px(_exec_reconfig['RL'])}** (Manual Only — No AutoTrade)."
                )
            st.info(_rc_banner.replace("$", "\\$"))
        avail_margin_int = max(1000, int(wallet["available_inr"]))
        margin_key = f"exec_margin_inr_{selected_pair}"
        if margin_key not in st.session_state:
            st.session_state[margin_key] = int(margin_inr)

        m_col1, m_col2 = st.columns(2)
        with m_col1:
            trade_margin_inr = st.number_input(
                "Total Trade Margin (INR)",
                min_value=500,
                max_value=max(avail_margin_int, 1000000),
                step=1000,
                key=margin_key
            )
        with m_col2:
            matching_active_pos = next((p for p in live_positions if p["pair"] == selected_pair), None)
            active_pos_leverage = int(round(float(matching_active_pos["leverage"]))) if matching_active_pos else None
            default_slider_leverage = active_pos_leverage if active_pos_leverage else int(leverage)
            trade_leverage = st.slider(
                "Leverage (x)",
                min_value=1,
                max_value=20,
                value=default_slider_leverage,
                key=f"exec_leverage_{selected_pair}"
            )

        trade_usd_inr = float(usd_inr)

        _all_label = "All Strategies (Auto-Detect)"
        _combo_bear_lbl = "Combo: Box + Bear 15m 50/200 EMA"
        _combo_both_lbl = "Combo: Box + Bull & Bear 15m 50/200 EMA"
        _mode_opts = [_all_label, _combo_bear_lbl, _combo_both_lbl] + [f"{s.name} Only" for s in strategy_registry.list_strategies()]
        if st.session_state.get("exec_strategy_mode") not in _mode_opts:
            st.session_state["exec_strategy_mode"] = _mode_opts[0]
        exec_strategy_mode = st.selectbox("Strategy", _mode_opts, key="exec_strategy_mode", label_visibility="collapsed")
        if exec_strategy_mode == _all_label:
            armed_strats = strategy_registry.list_strategies()
        elif exec_strategy_mode in (_combo_bear_lbl, _combo_both_lbl):
            armed_strats = [strategy_registry.get_strategy("box_theory"), strategy_registry.get_strategy("ema50_200")]
        else:
            armed_strats = [s for s in strategy_registry.list_strategies() if f"{s.name} Only" == exec_strategy_mode]

        choices = []
        _pref = st.session_state.get("url_prefill")
        if _pref and _pref.get("pair") == selected_pair:
            if _pref.get("raw_text"):
                st.info(
                    f"📲 **Latest iPhone CoinDCX Alert Loaded (`{_pref.get('timestamp', 'Just now')}`):** "
                    f"`{_pref.get('raw_text', '')[:160]}`"
                )
            _ps = strategy_registry.get_strategy(_pref["strategy_id"])
            if _ps.id in [s.id for s in armed_strats]:
                _pm = strategy_registry.position_metrics(
                    selected_pair, _pref["entry"], _pref["stop_loss"], _pref["tp1"], _pref["tp2"],
                    trade_margin_inr, trade_leverage, trade_usd_inr
                )
                _pset = {
                    "direction": _pref["direction"], "setup": f"{_ps.name}: Alert Ticket",
                    "entry": _pref["entry"], "stop_loss": _pref["stop_loss"],
                    "tp1": _pref["tp1"], "tp2": _pref["tp2"], **_pm,
                    "strategy_id": _ps.id, "strategy_name": _ps.name, "trigger_reason": "Email Alert Link"
                }
                choices.append((f"📧 Alert {_pref['direction']} ({fmt_px(_pref['entry'])})", _pset, strategy_registry.setup_tag(_ps.id, "EMAIL"), _ps))

        for _s in armed_strats:
            _sig = get_cached_strategy_signal(_s.id, selected_pair, trade_margin_inr, trade_leverage, trade_usd_inr)
            _sig_live = bool(_sig and _sig.get("signal") in ("LONG", "SHORT"))
            if _sig_live:
                _sd = "BUY" if _sig["signal"] == "LONG" else "SELL"
                choices.append((
                    f"⚡ LIVE {_sig['signal']} ({fmt_px(_sig['entry'])})",
                    {**_sig, "direction": _sd},
                    strategy_registry.setup_tag(_s.id, "SIGNAL"),
                    _s
                ))
            if exec_strategy_mode in (_all_label, _combo_bear_lbl, _combo_both_lbl) and _s.id not in ("box_theory", "ema50_200", "ema9_vwap_15m"):
                continue
            if exec_strategy_mode in (_combo_bear_lbl, _combo_both_lbl) and _s.id == "ema9_vwap_15m":
                continue
            _plan = get_cached_strategy_plan(_s.id, selected_pair, float(cur_price), trade_margin_inr, trade_leverage, trade_usd_inr)
            _multi_plan_mode = exec_strategy_mode in (_all_label, _combo_bear_lbl, _combo_both_lbl)
            _plan_sfx = (
                " [Box]" if _s.id == "box_theory"
                else (" [50/200 EMA]" if _s.id == "ema50_200" else " [9 EMA+VWAP Manual]")
            ) if _multi_plan_mode else ""
            for _d, _ico in (("BUY", "🟢"), ("SELL", "🔴")):
                _st = _plan.get(_d)
                if not _st or _st.get("signal_kind"):
                    continue
                _p_lbl_prefix = f"🔄 {_d} Flip Plan" if _st.get("is_box_flip") else f"{_ico} {_d} Plan"
                choices.append((
                    f"{_p_lbl_prefix}{_plan_sfx} ({fmt_px(_st['entry'])})",
                    {**_st, "strategy_id": _st.get("strategy_id") or _s.id},
                    strategy_registry.setup_tag(_s.id, _d),
                    _s
                ))

        if choices:
            _labels = [c[0] for c in choices]
            _def = next(
                (i for i, c in enumerate(choices) if c[2].endswith("EMAIL")),
                next((i for i, c in enumerate(choices) if c[2].endswith("SIGNAL")), 0)
            )
            trade_choice = st.radio("Select Ticket", _labels, index=_def, horizontal=True, key=f"trade_choice_exec_{selected_pair}_{exec_strategy_mode}")
            _, active_trade, setup_tag, active_strategy = choices[_labels.index(trade_choice)]
            trade_dir = "BUY" if str(active_trade.get("direction", "BUY")).upper() in ("BUY", "LONG") else "SELL"
            color_class = "badge-buy" if trade_dir == "BUY" else "badge-sell"

            entry_key = f"custom_entry_{selected_pair}_{setup_tag}"
            e2_key = f"custom_e2_{selected_pair}_{setup_tag}"
            sl_key = f"custom_sl_{selected_pair}_{setup_tag}"
            tp1_key = f"custom_tp1_{selected_pair}_{setup_tag}"
            tp2_key = f"custom_tp2_{selected_pair}_{setup_tag}"
            choice_tracker_key = f"last_setup_tag_{selected_pair}"
            levels_tracker_key = f"last_formula_entry_{selected_pair}_{setup_tag}"
            tp1_tracker_key = f"last_formula_tp1_{selected_pair}_{setup_tag}"
            custom_e1_tracker_key = f"last_custom_entry_{selected_pair}_{setup_tag}"

            _sig_sid = str(active_trade.get("strategy_id") or active_strategy.id)
            _is_box_strat = (_sig_sid == "box_theory")
            _is_box_flip_trade = bool(active_trade.get("is_box_flip"))
            _eff_box_lvls = (
                active_trade.get("shifted_box")
                if (_is_box_flip_trade and isinstance(active_trade.get("shifted_box"), dict))
                else levels
            )
            _strat_has_e2 = False  # Entry 2 removed: 100% Single-Slot Maker Limit sizing across all strategies
            _raw_e2_default = 0.0
            _init_norm = coindcx_engine.normalize_two_entry_runner_levels(
                pair=selected_pair,
                direction=trade_dir,
                entry1_px=float(active_trade["entry"]),
                entry2_px=None,
                tp1_px=None if (_is_box_strat and not _is_box_flip_trade) else float(active_trade["tp1"]),
                tp2_px=float(active_trade["tp2"]),
                sl_px=float(active_trade["stop_loss"]),
                live_px=float(active_trade["entry"]),
                levels=_eff_box_lvls if _is_box_strat else None,
            )
            _init_norm["entry2_sweep"] = 0.0

            if (
                st.session_state.get(choice_tracker_key) != setup_tag
                or st.session_state.get(levels_tracker_key) != float(active_trade["entry"])
                or st.session_state.get(tp1_tracker_key) != float(_init_norm["tp1"])
            ):
                st.session_state[choice_tracker_key] = setup_tag
                st.session_state[levels_tracker_key] = float(active_trade["entry"])
                st.session_state[tp1_tracker_key] = float(_init_norm["tp1"])
                st.session_state[custom_e1_tracker_key] = float(_init_norm["entry"])
                st.session_state[entry_key] = float(_init_norm["entry"])
                st.session_state[e2_key] = 0.0
                st.session_state[sl_key] = float(_init_norm["stop_loss"])
                st.session_state[tp1_key] = float(_init_norm["tp1"])
                st.session_state[tp2_key] = float(_init_norm["tp2"])

            # If the user changed Limit Entry 1 (`entry_key`), automatically recalculate TP1 (Midpoint(Entry1, TP2) vs 15m 50 EMA) and SL
            _pending_e1 = float(st.session_state.get(entry_key, _init_norm["entry"]))
            _formula_norm_for_e1 = coindcx_engine.normalize_two_entry_runner_levels(
                pair=selected_pair,
                direction=trade_dir,
                entry1_px=_pending_e1,
                entry2_px=None,
                tp1_px=None if (_is_box_strat and not _is_box_flip_trade) else float(active_trade["tp1"]),
                tp2_px=float(st.session_state.get(tp2_key, _init_norm["tp2"])),
                sl_px=float(st.session_state.get(sl_key, _init_norm["stop_loss"])),
                live_px=_pending_e1,
                levels=_eff_box_lvls if _is_box_strat else None,
            )
            if abs(_pending_e1 - float(st.session_state.get(custom_e1_tracker_key, _init_norm["entry"]))) > 1e-6:
                st.session_state[custom_e1_tracker_key] = _pending_e1
                st.session_state[tp1_key] = float(_formula_norm_for_e1["tp1"])
                st.session_state[tp2_key] = float(_formula_norm_for_e1["tp2"])
                if _is_box_strat:
                    st.session_state[sl_key] = float(_formula_norm_for_e1["stop_loss"])

            p_ref = float(active_trade["entry"])
            step_val = 0.0001 if p_ref >= 0.001 else 0.000001
            fmt_str = "%.4f" if p_ref >= 0.001 else "%.6f"

            adj_col1, adj_col2 = st.columns(2)
            with adj_col1:
                custom_entry = st.number_input("Entry (100% Maker Limit) ($)", value=float(st.session_state.get(entry_key, _init_norm["entry"])), step=step_val, format=fmt_str, key=entry_key)
                _sl_input_lbl = (
                    "SL (15m 200 EMA) ($)" if _sig_sid == "ema50_200"
                    else ("SL (VWAP / 1.5x ATR) ($)" if _sig_sid == "ema9_vwap_15m" else "Catastrophe SL ($)")
                )
                custom_sl = st.number_input(_sl_input_lbl, value=float(st.session_state.get(sl_key, _init_norm["stop_loss"])), step=step_val, format=fmt_str, key=sl_key)
                custom_e2 = 0.0
            with adj_col2:
                _tp1_label = "TP1 (SL -> Ratchet, 100% Runner) ($)" if active_strategy.id == "ema9_retest" else "TP1 (50% Book -> SL Ratchet) ($)"
                _tp2_label = "TP2 (100% Full Runner) ($)" if active_strategy.id == "ema9_retest" else "TP2 (50% Runner) ($)"
                custom_tp1 = st.number_input(_tp1_label, value=float(st.session_state.get(tp1_key, _init_norm["tp1"])), step=step_val, format=fmt_str, key=tp1_key)
                custom_tp2 = st.number_input(_tp2_label, value=float(st.session_state.get(tp2_key, _init_norm["tp2"])), step=step_val, format=fmt_str, key=tp2_key)

            # Ensure Entry 2, SL, TP1, TP2 are strictly on the valid side of Entry 1 for CoinDCX
            # while keeping exact manual 4-decimal user values without rounding them off
            _live_norm = coindcx_engine.normalize_two_entry_runner_levels(
                pair=selected_pair,
                direction=trade_dir,
                entry1_px=custom_entry,
                entry2_px=None,
                tp1_px=custom_tp1,
                tp2_px=custom_tp2,
                sl_px=custom_sl,
                live_px=custom_entry,
                levels=_eff_box_lvls if _is_box_strat else None,
            )
            _is_buy_t = (trade_dir == "BUY")
            if _strat_has_e2:
                custom_e2 = float(custom_e2) if ((0 < custom_e2 < custom_entry) if _is_buy_t else (custom_e2 > custom_entry)) else _live_norm["entry2_sweep"]
            else:
                custom_e2 = 0.0
            _sl_anc = (min(custom_entry, custom_e2) if custom_e2 > 0 else custom_entry) if _is_buy_t else (max(custom_entry, custom_e2) if custom_e2 > 0 else custom_entry)
            custom_sl = float(custom_sl) if ((0 < custom_sl < _sl_anc) if _is_buy_t else (custom_sl > _sl_anc)) else _live_norm["stop_loss"]
            custom_tp1 = float(custom_tp1) if ((custom_tp1 > custom_entry) if _is_buy_t else (0 < custom_tp1 < custom_entry)) else _live_norm["tp1"]
            custom_tp2 = float(custom_tp2) if ((custom_tp2 >= custom_tp1) if _is_buy_t else (0 < custom_tp2 <= custom_tp1)) else _live_norm["tp2"]

            pos_usd = (trade_margin_inr * trade_leverage) / trade_usd_inr
            c_qty = format_order_quantity(selected_pair, pos_usd / custom_entry) if custom_entry > 0 else 0
            rew_tp1 = abs(custom_tp1 - custom_entry)
            rew_tp2 = abs(custom_tp2 - custom_entry)
            r_sl = abs(custom_entry - custom_sl)

            c_roe_tp1 = round((rew_tp1 / custom_entry) * trade_leverage * 100, 2) if custom_entry > 0 else 0
            c_roe_tp2 = round((rew_tp2 / custom_entry) * trade_leverage * 100, 2) if custom_entry > 0 else 0
            c_roe_sl = round((r_sl / custom_entry) * trade_leverage * 100, 2) if custom_entry > 0 else 0

            c_profit_tp1_inr = round((rew_tp1 * c_qty) * trade_usd_inr, 2)
            c_profit_tp2_inr = round((rew_tp2 * c_qty) * trade_usd_inr, 2)
            c_loss_sl_inr = round((r_sl * c_qty) * trade_usd_inr, 2)

            active_trade = {
                **active_trade,
                "entry": custom_entry, "entry2_sweep": custom_e2, "stop_loss": custom_sl, "tp1": custom_tp1, "tp2": custom_tp2,
                "crypto_qty": c_qty, "roe_tp1": c_roe_tp1, "roe_tp2": c_roe_tp2, "roe_sl": c_roe_sl,
                "profit_tp1_inr": c_profit_tp1_inr, "profit_tp2_inr": c_profit_tp2_inr, "loss_sl_inr": c_loss_sl_inr
            }
            cost_details = calculate_trade_costs_and_safe_tp(
                direction=trade_dir, entry_price=active_trade["entry"],
                margin_inr=trade_margin_inr, leverage=trade_leverage, usd_inr=trade_usd_inr
            )
        else:
            active_trade = None
            cost_details = None
            st.info("No setup available for this pair right now.")

    with exec_right:
        if active_trade:
            st.markdown("#### 🎫 Trade Execution Ticket")
            _e2_lvl = 0.0
            _has_e2 = False
            _is_full_runner = (_sig_sid == "ema9_retest")
            _exec_strat_name = "15m 50/200 EMA Pullback" if _sig_sid == "ema50_200" else strategy_registry.get_strategy(_sig_sid).name
            _cur_fill_mode = str(st.session_state.get(f"e1_fill_mode_{selected_pair}", "📌 Limit"))
            _user_custom_e1 = abs(float(active_trade["entry"]) - float(_init_norm["entry"])) > 1e-6
            _user_custom_tp1 = abs(float(active_trade["tp1"]) - float(_formula_norm_for_e1["tp1"])) > 1e-6
            _disp_trade = dict(active_trade)
            if "Market" in _cur_fill_mode and float(cur_price) > 0 and not _user_custom_e1:
                _mkt_norm = coindcx_engine.normalize_two_entry_runner_levels(
                    pair=selected_pair,
                    direction=trade_dir,
                    entry1_px=float(cur_price),
                    entry2_px=None,
                    tp1_px=float(active_trade["tp1"]) if (_user_custom_tp1 or _is_box_flip_trade) else None,
                    tp2_px=float(active_trade["tp2"]),
                    sl_px=float(active_trade["stop_loss"]),
                    live_px=float(cur_price),
                    levels=_eff_box_lvls if _is_box_strat else None,
                )
                _m_e1 = float(_mkt_norm["entry"])
                _m_tp1 = float(_mkt_norm["tp1"])
                _m_tp2 = float(_mkt_norm["tp2"])
                _m_sl = float(_mkt_norm["stop_loss"])
                _m_qty = format_order_quantity(selected_pair, ((trade_margin_inr * trade_leverage) / trade_usd_inr) / _m_e1) if _m_e1 > 0 else active_trade["crypto_qty"]
                _disp_trade.update({
                    "entry": _m_e1,
                    "tp1": _m_tp1,
                    "tp2": _m_tp2,
                    "stop_loss": _m_sl,
                    "crypto_qty": _m_qty,
                    "roe_tp1": round((abs(_m_tp1 - _m_e1) / _m_e1) * trade_leverage * 100, 2) if _m_e1 > 0 else 0,
                    "roe_tp2": round((abs(_m_tp2 - _m_e1) / _m_e1) * trade_leverage * 100, 2) if _m_e1 > 0 else 0,
                    "roe_sl": round((abs(_m_e1 - _m_sl) / _m_e1) * trade_leverage * 100, 2) if _m_e1 > 0 else 0,
                    "profit_tp1_inr": round(abs(_m_tp1 - _m_e1) * _m_qty * trade_usd_inr, 2),
                    "profit_tp2_inr": round(abs(_m_tp2 - _m_e1) * _m_qty * trade_usd_inr, 2),
                })

            _avg_2x = (_disp_trade["entry"] + float(_e2_lvl)) / 2.0 if _has_e2 else _disp_trade["entry"]
            _tranche_m = trade_margin_inr * (0.5 if _has_e2 else 1.0)
            _tranche_q = format_order_quantity(selected_pair, _disp_trade["crypto_qty"] * (0.5 if _has_e2 else 1.0))
            _tp1_half_q = 0.0 if _is_full_runner else format_order_quantity(selected_pair, _tranche_q * 0.5)
            _e2_q = format_order_quantity(selected_pair, ((trade_margin_inr * 0.5 * trade_leverage) / trade_usd_inr) / _e2_lvl) if _has_e2 else 0.0
            _blended_profit = _disp_trade["profit_tp2_inr"] if _is_full_runner else (0.5 * _disp_trade["profit_tp1_inr"] + 0.5 * _disp_trade["profit_tp2_inr"])
            _blended_roe = round(_disp_trade["roe_tp2"], 2) if _is_full_runner else round(0.5 * _disp_trade["roe_tp1"] + 0.5 * _disp_trade["roe_tp2"], 2)
            _fee_inr = cost_details["total_cost_inr"] if cost_details else 0.0
            _be_px = cost_details["breakeven_price"] if cost_details else _disp_trade["entry"]
            _tp1_display = f"{fmt_px(_disp_trade['tp1'])} (SL Ratchet Only • 100% Runner)" if _is_full_runner else f"{fmt_px(_disp_trade['tp1'])} ({_tp1_half_q} {cur_asset} • +{_disp_trade['roe_tp1']}% ROE)"

            st.html(f"""
            <div class="pro-card" style="padding:14px;">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; flex-wrap:wrap; gap:6px;">
                    <span><span class="{color_class}">{trade_dir} {cur_asset}/USDT ({trade_leverage}x)</span> <span style="font-size:0.78rem; color:{subtext_color}; margin-left:6px;">[{_exec_strat_name}]</span></span>
                    <span style="font-weight:700; color:{text_color}; font-size:0.95rem;">Live: {fmt_px(cur_price)}</span>
                </div>
                <div style="display:grid; grid-template-columns:1fr auto; row-gap:6px; font-size:0.86rem; color:{text_color};">
                    <span style="color:{subtext_color};">Entry (100% Single-Slot):</span>
                    <span style="text-align:right; font-weight:700;">{fmt_px(_disp_trade['entry'])} (₹{_tranche_m:,.0f} / {_tranche_q} {cur_asset})</span>

                    <span style="color:{subtext_color};">TP1 ({'SL Ratchet Trigger' if _is_full_runner else '50% Limit Order -> SL Ratchet'}):</span>
                    <span style="text-align:right; color:#38bdf8; font-weight:700;">{_tp1_display}</span>

                    <span style="color:{subtext_color};">TP2 ({'100% Full Runner' if _is_full_runner else ('RL / RH Structural Target' if _sig_sid == 'ema50_200' else '50% Position TP Runner')}):</span>
                    <span style="text-align:right; color:#10b981; font-weight:700;">{fmt_px(_disp_trade['tp2'])} (+{_disp_trade['roe_tp2']}% ROE)</span>

                    <span style="color:{subtext_color};">{'Stop Loss (15m 200 EMA)' if _sig_sid == 'ema50_200' else 'Catastrophe Stop Loss (Position SL)'}:</span>
                    <span style="text-align:right; color:#ef4444; font-weight:700;">{fmt_px(_disp_trade['stop_loss'])} (-{_disp_trade['roe_sl']}%)</span>

                    <span style="color:{subtext_color};">Est. Fee (incl. GST) / Breakeven:</span>
                    <span style="text-align:right; color:{subtext_color}; font-weight:600;">₹{_fee_inr:,.0f} • BE {fmt_px(_be_px)}</span>
                </div>
                <div style="margin-top:10px; padding-top:8px; border-top:1px solid {card_border}; display:flex; justify-content:space-between; align-items:center;">
                    <span style="font-size:0.85rem; font-weight:700; color:{subtext_color};">Projected Runner Profit:</span>
                    <span style="font-size:1.05rem; font-weight:800; color:#10b981;">+₹{_blended_profit:,.0f} (+{_blended_roe}% ROE)</span>
                </div>
            </div>
            """)

            trade_notional_inr = active_trade["crypto_qty"] * active_trade["entry"] * trade_usd_inr
            is_below_min_val = trade_notional_inr < 2448.0
            if is_below_min_val:
                st.warning(f"⚠️ Notional (₹{trade_notional_inr:,.0f}) is below CoinDCX ₹2,448 minimum.")

            ctl1, ctl2, ctl3 = st.columns([1.2, 1.2, 0.8])
            with ctl1:
                exec_mode = st.radio(
                    "Target",
                    ["⚡ Live CoinDCX", "📝 Paper Trade"],
                    index=1 if (coindcx_engine.is_staging_environment() or coindcx_engine.is_experiment_environment()) else (0 if wallet["is_live_api"] else 1),
                    horizontal=True,
                    key=f"exec_mode_choice_{selected_pair}",
                    label_visibility="collapsed"
                )
            with ctl2:
                e1_fill_mode = st.radio(
                    "Entry 1 Type",
                    ["⚡ Market (Instant)", "📌 Limit"],
                    index=1,
                    horizontal=True,
                    key=f"e1_fill_mode_{selected_pair}",
                    label_visibility="collapsed"
                )
            with ctl3:
                price_shield_pct = st.number_input(
                    "Max Slip %",
                    min_value=0.05, max_value=5.0, value=0.50, step=0.05,
                    key=f"price_shield_{selected_pair}"
                )

            _pos_matches_dir = bool(
                matching_active_pos
                and (
                    (str(matching_active_pos.get("direction", "")).upper() in ("LONG", "BUY") and trade_dir == "BUY")
                    or (str(matching_active_pos.get("direction", "")).upper() in ("SHORT", "SELL") and trade_dir == "SELL")
                )
            )
            if _pos_matches_dir:
                _sync_lbl = (
                    f"🛡️ Sync TP1 ({fmt_px(_disp_trade['tp1'])}) + TP2 ({fmt_px(_disp_trade['tp2'])}) + SL ({fmt_px(_disp_trade['stop_loss'])}) to Open {cur_asset} Position"
                ).replace("$", "\\$")
                if st.button(
                    _sync_lbl,
                    key=f"btn_sync_existing_{selected_pair}",
                    use_container_width=True,
                ):
                    with st.spinner(f"Attaching TP1, TP2 & SL to open {cur_asset} position on CoinDCX..."):
                        s_ok, s_msg, _ = coindcx_engine.sync_full_2entry_runner_to_position(
                            pair=selected_pair,
                            direction=matching_active_pos["direction"],
                            entry1_px=float(matching_active_pos["entry_price"]),
                            entry2_px=float(_e2_lvl) if _has_e2 else 0.0,
                            tp1_px=float(_disp_trade["tp1"]),
                            tp2_px=float(_disp_trade["tp2"]),
                            sl_px=float(_disp_trade["stop_loss"]),
                            total_margin_inr=trade_margin_inr,
                            leverage=trade_leverage,
                            usd_inr=trade_usd_inr,
                            strategy_id=_sig_sid,
                        )
                        get_cached_positions.clear()
                        get_cached_open_orders.clear()
                        if s_ok:
                            st.success(f"✅ Synced to CoinDCX: {s_msg}")
                        else:
                            st.error(f"❌ Sync Notice: {s_msg}")

            btn_label = f"🚀 EXECUTE {trade_dir} {cur_asset} ({'LIVE' if 'Live' in exec_mode else 'PAPER'})"
            if st.button(btn_label, key=f"btn_exec_{selected_pair}", type="primary", use_container_width=True):
                exec_time = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
                live_api_msg = ""
                order_placed_ok = True

                shield_blocked, shield_live_px, shield_dev = False, 0.0, 0.0
                if "Live" in exec_mode and wallet["is_live_api"]:
                    shield_live_px = float(fetch_live_ticker(selected_pair).get("last_price", 0.0) or 0.0)
                    _ent = float(active_trade["entry"])
                    shield_dev = abs(shield_live_px - _ent) / _ent * 100.0 if (_ent > 0 and shield_live_px > 0) else 999.0
                    shield_blocked = ("Limit" in e1_fill_mode) and (shield_dev > price_shield_pct)

                if "Live" in exec_mode:
                    if not wallet["is_live_api"]:
                        st.error("❌ CoinDCX API credentials not configured in .env.")
                        order_placed_ok = False
                    elif is_below_min_val:
                        st.error(f"❌ Order value (₹{trade_notional_inr:,.0f}) is below CoinDCX minimum ₹2,448.")
                        order_placed_ok = False
                    elif shield_blocked:
                        _ps_msg = f"🛡️ Price Shield blocked order: Live {fmt_px(shield_live_px)} is {shield_dev:.2f}% from entry {fmt_px(active_trade['entry'])}."
                        st.error(_ps_msg.replace("$", "\\$"))
                        order_placed_ok = False
                    else:
                        _use_market_e1 = "Market" in e1_fill_mode
                        _ref_e1_px = shield_live_px if (_use_market_e1 and shield_live_px > 0) else float(active_trade["entry"])
                        _user_edited_tp1 = abs(float(active_trade["tp1"]) - float(_formula_norm_for_e1["tp1"])) > 1e-6
                        _exec_norm = coindcx_engine.normalize_two_entry_runner_levels(
                            pair=selected_pair,
                            direction=trade_dir,
                            entry1_px=_ref_e1_px,
                            entry2_px=None,
                            tp1_px=None if (not _user_edited_tp1 and _is_box_strat and not _is_box_flip_trade) else float(active_trade["tp1"]),
                            tp2_px=float(active_trade["tp2"]),
                            sl_px=float(active_trade["stop_loss"]),
                            live_px=(shield_live_px if (_use_market_e1 and shield_live_px > 0) else _ref_e1_px),
                            levels=_eff_box_lvls if _is_box_strat else None,
                        )
                        _is_buy_e = (trade_dir == "BUY")
                        _maker_px = float(_ref_e1_px) if not _use_market_e1 else _exec_norm["entry"]
                        _e2_px = (float(_e2_lvl) if ((0 < float(_e2_lvl) < _ref_e1_px) if _is_buy_e else (float(_e2_lvl) > _ref_e1_px)) else _exec_norm["entry2_sweep"]) if _has_e2 else 0.0
                        _tp1_px = float(active_trade["tp1"]) if (_user_edited_tp1 and ((float(active_trade["tp1"]) > _ref_e1_px) if _is_buy_e else (0 < float(active_trade["tp1"]) < _ref_e1_px))) else _exec_norm["tp1"]
                        _tp2_px = float(active_trade["tp2"]) if ((float(active_trade["tp2"]) >= _tp1_px) if _is_buy_e else (0 < float(active_trade["tp2"]) <= _tp1_px)) else _exec_norm["tp2"]
                        _sl_anc_e = (min(_ref_e1_px, _e2_px) if _e2_px > 0 else _ref_e1_px) if _is_buy_e else (max(_ref_e1_px, _e2_px) if _e2_px > 0 else _ref_e1_px)
                        _sl_px = float(active_trade["stop_loss"]) if ((0 < float(active_trade["stop_loss"]) < _sl_anc_e) if _is_buy_e else (float(active_trade["stop_loss"]) > _sl_anc_e)) else _exec_norm["stop_loss"]

                        _e1_qty = (_tranche_q if (_tranche_q * _maker_px * trade_usd_inr) >= 2448.0 else active_trade["crypto_qty"]) if _has_e2 else active_trade["crypto_qty"]
                        _e2_qty = format_order_quantity(selected_pair, (trade_margin_inr * 0.5 * trade_leverage / trade_usd_inr) / _e2_px) if (_has_e2 and _e2_px > 0) else 0.0
                        _e2_order_id = ""
                        _tp1_order_id = "FULL_RUNNER_SL_RATCHET_AT_TP1" if _is_full_runner else "DAEMON_50PCT_REDUCE_AT_TP1"
                        _synced_live_lock = False
                        with st.spinner("Submitting order + Position TP2/SL + TP1 Limit to CoinDCX..."):
                            ok, api_msg, api_extra = place_coindcx_futures_order(
                                pair=selected_pair, side=trade_dir, quantity=_e1_qty,
                                leverage=trade_leverage,
                                order_type="market_order" if _use_market_e1 else "limit_order",
                                price=None if _use_market_e1 else _maker_px,
                                post_only=False, margin_currency="INR",
                                tp_price=None if _use_market_e1 else _tp2_px,
                                sl_price=None if _use_market_e1 else _sl_px
                            )
                            if ok:
                                # Synchronize Position TP2/SL + TP1 Limit Order + Entry 2 Sweep Limit Order
                                s_ok, s_msg, s_det = coindcx_engine.sync_full_2entry_runner_to_position(
                                    pair=selected_pair,
                                    direction=trade_dir,
                                    entry1_px=_maker_px,
                                    entry2_px=_e2_px,
                                    tp1_px=_tp1_px,
                                    tp2_px=_tp2_px,
                                    sl_px=_sl_px,
                                    total_margin_inr=trade_margin_inr,
                                    leverage=trade_leverage,
                                    usd_inr=trade_usd_inr,
                                    strategy_id=_sig_sid,
                                )
                                if s_ok:
                                    _synced_live_lock = True
                                    api_msg = f"{api_msg} | {s_msg}"
                                    _lock_d = s_det.get("lock") or {}
                                    _e2_order_id = str(_lock_d.get("entry2_order_id", ""))
                                    _tp1_order_id = str(_lock_d.get("tp1_order_id", _tp1_order_id))
                                elif _has_e2 and _e2_qty > 0 and (_e2_qty * _e2_px * trade_usd_inr) >= 2448.0:
                                    # If Entry 1 was a resting limit order not yet filled into a position, still place Entry 2 Limit Order!
                                    ok2, msg2, extra2 = place_coindcx_futures_order(
                                        pair=selected_pair, side=trade_dir, quantity=_e2_qty,
                                        leverage=trade_leverage, order_type="limit_order", price=_e2_px,
                                        post_only=False, margin_currency="INR"
                                    )
                                    if ok2:
                                        _e2_order_id = str((extra2 or {}).get("order_id", ""))
                                        api_msg = f"{api_msg} + Entry 2 Sweep Limit ({_e2_qty} @ {fmt_px(_e2_px)})"
                                get_cached_positions.clear()
                                get_cached_open_orders.clear()
                            order_placed_ok = ok
                            live_api_msg = api_msg
                            st.session_state.api_error_logs.insert(0, {
                                "timestamp": exec_time, "pair": selected_pair, "action": f"LIVE_{trade_dir}",
                                "status": "SUCCESS" if ok else "ERROR", "message": api_msg,
                                "details": api_extra or {}
                            })
                            if not ok:
                                st.error(f"❌ CoinDCX Execution Failed: {api_msg}")

                if order_placed_ok:
                    is_live = "Live" in exec_mode
                    cur_market_px = float(get_cached_ticker(selected_pair).get("last_price", 0.0))
                    is_buy_dir = (trade_dir == "BUY")
                    limit_entry_px = _maker_px if is_live else float(active_trade["entry"])
                    rec_sl = _sl_px if is_live else float(active_trade["stop_loss"])
                    rec_tp1 = _tp1_px if is_live else float(active_trade["tp1"])
                    rec_tp2 = _tp2_px if is_live else float(active_trade["tp2"])
                    rec_e2 = _e2_px if is_live else (float(_e2_lvl) if _has_e2 else 0.0)
                    already_reached = (cur_market_px <= limit_entry_px) if is_buy_dir else (cur_market_px >= limit_entry_px) if cur_market_px > 0 else True
                    order_status = "LIVE_FILLED" if is_live else ("PAPER_FILLED" if already_reached else "PAPER_PENDING")

                    if not (is_live and _synced_live_lock):
                        coindcx_engine.register_app_trade_lock(
                            pair=selected_pair, direction=trade_dir, entry=limit_entry_px,
                            stop_loss=rec_sl, tp1=rec_tp1, tp2=rec_tp2,
                            entry2_sweep=rec_e2,
                            margin_inr=trade_margin_inr, leverage=trade_leverage, qty1=_e1_qty if is_live else active_trade["crypto_qty"],
                            mode="App/API Live Execution" if is_live else "App/API Paper Execution",
                            is_live_exchange=is_live,
                            entry2_order_id=_e2_order_id if is_live else "",
                            tp1_order_id=_tp1_order_id if is_live else ("FULL_RUNNER_SL_RATCHET_AT_TP1" if _is_full_runner else "DAEMON_50PCT_REDUCE_AT_TP1"),
                            strategy_id=_sig_sid,
                        )

                    _sig_strat_obj = strategy_registry.get_strategy(_sig_sid)
                    order_record = {
                        "timestamp": exec_time, "pair": selected_pair, "signal": trade_dir, "direction": trade_dir,
                        "setup": active_trade.get("setup", "Box Setup"), "entry": limit_entry_px,
                        "stop_loss": rec_sl, "tp1": rec_tp1, "tp2": rec_tp2,
                        "crypto_qty": active_trade["crypto_qty"], "margin_inr": trade_margin_inr,
                        "leverage": trade_leverage, "usd_inr": trade_usd_inr,
                        "profit_tp1_inr": active_trade["profit_tp1_inr"], "loss_sl_inr": active_trade["loss_sl_inr"],
                        "status": order_status, "strategy_id": _sig_sid,
                        "strategy_name": _sig_strat_obj.name, "trigger_reason": active_trade.get("trigger_reason", "")
                    }

                    if is_live or already_reached:
                        st.session_state.active_position = order_record
                        st.session_state.executed_trades.insert(0, order_record)
                        log_trade_to_google_sheet(order_record, return_details=True)
                        send_trade_email(
                            pair=selected_pair, direction=trade_dir, entry=limit_entry_px, stop_loss=active_trade["stop_loss"],
                            tp1=active_trade["tp1"], tp2=active_trade["tp2"], margin_inr=trade_margin_inr,
                            leverage=trade_leverage, kind="EXECUTED",
                            note="Live order submitted." if is_live else "Paper order filled.",
                            strategy_name=_sig_strat_obj.name, strategy_id=_sig_sid,
                            trigger_reason=active_trade.get("trigger_reason", "")
                        )
                        msg_out = f"✅ {trade_dir} {active_trade['crypto_qty']} {cur_asset} @ {fmt_px(limit_entry_px)} ({live_api_msg or 'Filled'})"
                    else:
                        st.session_state.setdefault("paper_pending_orders", []).insert(0, order_record)
                        msg_out = f"⏳ Resting Paper Limit {trade_dir} {cur_asset} @ {fmt_px(limit_entry_px)} queued."

                    st.session_state.setdefault("trade_plans", {})[selected_pair] = {
                        "direction": "LONG" if trade_dir == "BUY" else "SHORT", "entry": limit_entry_px,
                        "entry2_sweep": float(_e2_lvl), "strategy_id": _sig_sid,
                        "sl": active_trade["stop_loss"], "tp1": active_trade["tp1"], "tp2": active_trade["tp2"],
                        "applied": True, "margin_inr": trade_margin_inr, "leverage": trade_leverage
                    }
                    st.session_state.last_order_status = {
                        "type": "success" if (is_live or already_reached) else "info",
                        "msg": msg_out, "timestamp": exec_time, "pair": selected_pair
                    }
                    st.rerun()

    if st.session_state.executed_trades or st.session_state.api_error_logs:
        with st.expander(f"📜 Session Orders ({len(st.session_state.executed_trades)}) & API Logs ({len(st.session_state.api_error_logs)})", expanded=False):
            if st.session_state.executed_trades:
                st.dataframe(pd.DataFrame([
                    {
                        "Time": t["timestamp"].split()[1], "Asset": clean_sym(t.get("pair", selected_pair)),
                        "Side": t["signal"], "Entry": fmt_px(t["entry"]), "TP1": fmt_px(t["tp1"]),
                        "SL": fmt_px(t["stop_loss"]), "Margin": f"₹{t.get('margin_inr', 0):,.0f}"
                    }
                    for t in st.session_state.executed_trades[:8]
                ]), use_container_width=True, hide_index=True)
            if st.session_state.api_error_logs:
                for entry in st.session_state.api_error_logs[:5]:
                    st.caption(f"`{entry.get('timestamp')}` • **{entry.get('status')}** ({entry.get('pair')}): {entry.get('message')}")

# ==============================================================================
# SECTION 3: LIVE POSITIONS & ORDER MANAGER
# ==============================================================================
elif active_section == "📊 Positions":
    def _lt_finish_close(pos, pnl_inr, reason_label):
        st.session_state.realized_pnl_inr += pnl_inr
        plan = st.session_state.get("trade_plans", {}).get(pos["pair"], {})
        record = {
            "entry_time": plan.get("opened", ""), "exit_time": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S"),
            "pair": pos["pair"], "direction": pos["direction"], "session": "",
            "entry_price": pos["entry_price"], "stop_loss": plan.get("sl", pos.get("stop_loss") or ""),
            "exit_price": pos["mark_price"], "exit_reason": reason_label, "net_pnl_inr": round(pnl_inr, 2),
            "duration_candles": "",
        }
        log_trade_closed(record)
        if pnl_inr < 0:
            log_failed_trade_diagnostic(record)
        send_trade_email(
            pair=pos["pair"], direction=pos["direction"], entry=pos["entry_price"],
            stop_loss=float(plan.get("sl") or pos.get("stop_loss") or 0),
            tp1=float(plan.get("tp1") or pos.get("take_profit") or 0),
            tp2=float(plan.get("tp2") or 0), margin_inr=float(pos.get("locked_margin_inr", 0)),
            leverage=int(pos.get("leverage", 10) or 10),
            kind="CLOSED", note=f"Closed at ~{fmt_px(pos['mark_price'])} | Final PnL: {'+' if pnl_inr >= 0 else ''}₹{pnl_inr:,.2f}"
        )

    @st.fragment(run_every="15s")
    def _render_live_positions_tab_fragment():
        check_and_update_paper_orders()
        pos_hdr_l, pos_hdr_r = st.columns([3.2, 1.1])
        with pos_hdr_l:
            _pos_sync_ts = float(coindcx_engine._ACTIVE_POSITIONS_CACHE.get("last_ok_ts", 0.0) or 0.0)
            _pos_sync_lbl = (
                datetime.fromtimestamp(_pos_sync_ts, IST).strftime("%H:%M:%S IST")
                if _pos_sync_ts > 0
                else "Syncing..."
            )
            st.caption(f"🟢 Auto-refreshing every 15s • Last CoinDCX sync: `{_pos_sync_lbl}`")
        with pos_hdr_r:
            if st.button("🔄 Refresh Positions & Orders", key="btn_refresh_pos_orders_now", use_container_width=True):
                with st.spinner("Refreshing live CoinDCX positions & open orders..."):
                    coindcx_engine._fetch_coindcx_active_positions_sync()
                    coindcx_engine._fetch_coindcx_futures_balance_sync()
                    get_cached_open_orders.clear()
                st.rerun(scope="app")

        live_positions = get_cached_positions() or []
        _cache_is_cold = coindcx_engine._ACTIVE_POSITIONS_CACHE.get("data") is None
        if not live_positions and (
            _cache_is_cold
            or _slot_status.get("has_active_trade")
            or not coindcx_engine._PERSIST.get("session_verified")
        ):
            if coindcx_engine._PERSIST.get("session_verified"):
                # NAT socket is already warm: sync synchronously so we never flash `Open Positions: 0`
                live_positions = coindcx_engine.fetch_coindcx_active_positions(force_refresh=True) or []
            else:
                coindcx_engine._trigger_bg_positions_refresh()
                st.caption("🔄 Synchronizing live positions & Cloud NAT session with CoinDCX...")

        paper = st.session_state.active_position
        plans = st.session_state.get("trade_plans", {})
        pending_paper = st.session_state.get("paper_pending_orders", [])

        total_margin = sum(float(p.get("locked_margin_inr", 0) or 0) for p in live_positions)
        total_unreal = sum(float(p.get("pnl_inr", 0) or 0) for p in live_positions)
        unreal_pct = (total_unreal / total_margin * 100.0) if total_margin > 0 else 0.0
        realized = st.session_state.realized_pnl_inr
        n_open = len(live_positions) + (1 if paper else 0)

        s1, s2, s3, s4 = st.columns(4)
        s1.metric("Open Positions", n_open)
        s2.metric("Margin Deployed", f"₹{total_margin:,.0f}")
        s3.metric("Unrealized PnL", f"{'+' if total_unreal >= 0 else ''}₹{total_unreal:,.2f}", f"{unreal_pct:+.2f}%")
        s4.metric("Session Realized", f"{'+' if realized >= 0 else ''}₹{realized:,.2f}")

        if live_positions and st.button("🚨 Emergency Close All Positions", key="lt_close_all", type="primary", use_container_width=True):
            snapshot = list(live_positions)
            with st.spinner("Closing all positions on CoinDCX..."):
                closed, total, msg = exit_all_coindcx_positions()
            if closed:
                for pos in snapshot:
                    _lt_finish_close(pos, float(pos.get("pnl_inr", 0) or 0), "Manual Close All")
                coindcx_engine.clear_autotrade_active_lock()
            get_cached_positions.clear()
            get_cached_open_orders.clear()
            st.session_state.last_order_status = {"type": "success" if closed == total else "error", "msg": msg, "timestamp": datetime.now(IST).strftime("%H:%M:%S IST"), "pair": "ALL"}
            st.rerun(scope="app")

        if not live_positions and not paper and not pending_paper:
            _ip_diag = coindcx_engine.get_coindcx_outbound_ip_info()
            _auth_err = coindcx_engine._PERSIST.get("last_auth_error", "")
            _act_key, _ = coindcx_engine._get_coindcx_credentials()
            _key_mask = f"{_act_key[:6]}...{_act_key[-4:]}" if len(_act_key) >= 12 else "Not Set"
            if not coindcx_engine._PERSIST.get("session_verified") and _auth_err:
                st.warning(
                    f"⚠️ **CoinDCX Live Sync Notice (`{_auth_err}`)**\n\n"
                    f"- **Active API Key:** `{_key_mask}`\n"
                    f"- **Detected Outbound NAT IP(s):** `{_ip_diag.get('comma_separated') or 'Scanning...'}`\n"
                    f"- If you recently created a new CoinDCX API Key or Streamlit Cloud assigned a new outbound IP, "
                    f"ensure the IP(s) above are allowlisted on your CoinDCX API Key (or update `COINDCX_API_KEY` & `COINDCX_API_SECRET` in Streamlit Secrets)."
                )
            else:
                st.info("No open positions or resting paper orders right now.")
            if st.button("🔄 Force Live Position & NAT Sync Now", key="btn_force_live_pos_sync", use_container_width=True):
                with st.spinner("Scanning Cloud NAT pool & fetching live positions from CoinDCX..."):
                    coindcx_engine._PERSIST["last_nat_probe_ts"] = 0.0
                    coindcx_engine._fetch_coindcx_active_positions_sync()
                    coindcx_engine._fetch_coindcx_futures_balance_sync()
                    get_cached_open_orders.clear()
                st.rerun(scope="app")

        live_open_orders = get_cached_open_orders() or []
        _cfg_pos_now = coindcx_engine.get_autotrade_config()
        locks_map = coindcx_engine._get_active_locks_map(_cfg_pos_now)
        auto_lock_cfg = _cfg_pos_now.get("active_trade_lock") or {}

        for p in live_positions:
            pid, pr = p["id"], p["pair"]
            sym_p = clean_sym(pr)
            is_long = p["direction"] == "LONG"
            entry_p, mark_p = float(p["entry_price"]), float(p["mark_price"])
            pair_lock = locks_map.get(pr) or (auto_lock_cfg if auto_lock_cfg.get("pair") == pr else {})
            plan = plans.get(pr, {})
            if not plan and pair_lock:
                plan = {
                    "direction": p["direction"],
                    "strategy_id": str(pair_lock.get("strategy_id") or "box_theory"),
                    "entry": float(pair_lock.get("entry") or entry_p),
                    "entry2_sweep": float(pair_lock.get("entry2_sweep") or 0.0),
                    "sl": float(pair_lock.get("stop_loss") or 0.0),
                    "tp1": float(pair_lock.get("tp1") or 0.0),
                    "tp2": float(pair_lock.get("tp2") or 0.0),
                    "margin_inr": float(pair_lock.get("margin_inr") or margin_inr),
                    "leverage": int(p.get("leverage") or leverage),
                }
            _pos_strat_id = str(plan.get("strategy_id") or pair_lock.get("strategy_id") or "box_theory")
            _pos_strat_lbl = "15m 50/200 EMA" if _pos_strat_id == "ema50_200" else strategy_registry.get_strategy(_pos_strat_id).short
            cur_sl, cur_tp = p.get("stop_loss"), p.get("take_profit")

            # Compute normalized Maker Limit + Structural Runner levels (preserve EMA SL without Box override for ema50_200)
            pos_box_levels = get_cached_box_levels(pr)
            pos_norm = coindcx_engine.normalize_two_entry_runner_levels(
                pair=pr,
                direction=p["direction"],
                entry1_px=entry_p,
                entry2_px=float(plan.get("entry2_sweep") or 0.0),
                tp1_px=float(plan.get("tp1") or 0.0),
                tp2_px=float(plan.get("tp2") or cur_tp or 0.0),
                sl_px=float(plan.get("sl") or cur_sl or 0.0),
                live_px=mark_p,
                levels=pos_box_levels if _pos_strat_id == "box_theory" else None,
            )
            tp1 = float(pos_norm["tp1"])
            tp2 = float(pos_norm["tp2"])
            e2_target = float(pos_norm["entry2_sweep"])
            sl_target = float(pos_norm["stop_loss"])

            ratchet, target_sl = "⏳ Waiting for TP1", None
            if tp1 and tp2:
                half = (tp1 + tp2) / 2.0
                reached = (lambda lvl: mark_p >= lvl) if is_long else (lambda lvl: mark_p <= lvl)
                tp1_lock_already_hit = bool(pair_lock.get("tp1_hit"))
                if reached(half):
                    ratchet, target_sl = "🔒 ≥50% to TP2: Ratchet SL to TP1", tp1
                elif reached(tp1) or tp1_lock_already_hit:
                    prof_sl = coindcx_engine.compute_tp1_profit_lock_sl(pr, p["direction"], entry_p, tp1)
                    ratchet, target_sl = f"✅ TP1 reached: Lock SL in Profit ({fmt_px(prof_sl)})", prof_sl

            pnl_inr, roe = float(p["pnl_inr"]), float(p["roe_pct"])
            col = "#10b981" if pnl_inr >= 0 else "#ef4444"

            with st.container(border=True):
                badge = "badge-buy" if is_long else "badge-sell"
                st.markdown(
                    f"<div style='display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;'>"
                    f"<div><span class='{badge}'>{p['direction']} {sym_p}/USDT</span> &nbsp; <b>{p['quantity']}</b> @ {fmt_px(entry_p)} ({p['leverage']}x) &nbsp; <span style='font-size:0.78rem;opacity:0.8;'>[{_pos_strat_lbl}]</span></div>"
                    f"<div style='font-size:1.15rem;font-weight:800;color:{col};'>{'+' if pnl_inr >= 0 else ''}₹{pnl_inr:,.2f} ({roe:+.2f}% ROE)</div>"
                    f"</div>",
                    unsafe_allow_html=True
                )
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Entry (Mark)", fmt_px(entry_p), f"Mark {mark_p:g}")
                m2.metric("Current SL", fmt_px(float(cur_sl)) if cur_sl else fmt_px(sl_target))
                m3.metric("TP1 (50% Limit)", fmt_px(tp1))
                m4.metric("TP2 (Position TP)", fmt_px(tp2))
                st.caption(f"{ratchet} • Liq: {fmt_px(float(p.get('liquidation_price', 0) or 0))} • Margin: ₹{float(p.get('locked_margin_inr', 0) or 0):,.0f}")

                b1, b2, b3, b4 = st.columns(4)
                if b1.button(
                    f"📈 View {sym_p} Chart",
                    key=f"lt_focus_{pid}",
                    use_container_width=True,
                    on_click=_switch_pair_and_nav,
                    args=(pr, "📈 Chart & Levels", None),
                ):
                    st.rerun(scope="app")
                if b2.button(f"🛡️ Sync TP1+TP2+SL", key=f"lt_sync_all_{pid}", use_container_width=True):
                    with st.spinner(f"Syncing TP1, TP2 & SL on CoinDCX for {sym_p}..."):
                        s_ok, s_msg, _ = coindcx_engine.sync_full_2entry_runner_to_position(
                            pair=pr,
                            direction=p["direction"],
                            entry1_px=entry_p,
                            entry2_px=0.0,
                            tp1_px=tp1,
                            tp2_px=tp2,
                            sl_px=sl_target,
                            total_margin_inr=float(plan.get("margin_inr") or margin_inr),
                            leverage=int(round(float(p.get("leverage") or leverage))),
                            usd_inr=float(usd_inr),
                            strategy_id=_pos_strat_id,
                        )
                        get_cached_positions.clear()
                        get_cached_open_orders.clear()
                    if s_ok:
                        st.success(f"✅ {s_msg}")
                        st.rerun()
                    else:
                        st.error(s_msg)
                if target_sl is not None:
                    better = (cur_sl is None) or ((target_sl > float(cur_sl)) if is_long else (target_sl < float(cur_sl)))
                    if better and b3.button("🔒 Ratchet SL", key=f"lt_ratchet_{pid}", use_container_width=True):
                        ok, m = update_coindcx_position_tpsl(pid, cur_tp or tp2, target_sl, pair=pr)
                        get_cached_positions.clear()
                        get_cached_open_orders.clear()
                        (st.success if ok else st.error)(m)
                if b4.button(f"❌ Close {sym_p}", key=f"lt_close_{pid}", use_container_width=True):
                    with st.spinner(f"Closing {sym_p}..."):
                        ok, m = exit_coindcx_position(pid, pair=pr)
                    if ok:
                        _lt_finish_close(p, pnl_inr, "Manual close")
                        coindcx_engine.clear_autotrade_active_lock(pr)
                        get_cached_positions.clear()
                        get_cached_open_orders.clear()
                        st.rerun(scope="app")
                    else:
                        st.error(m)

                with st.expander(f"⚙️ Edit TP1 / TP2 / SL — {sym_p}"):
                    step = 0.01 if mark_p > 1.0 else 0.0001
                    fmt_s = "%.3f" if mark_p > 1.0 else "%.4f"
                    e1, e2, e3 = st.columns(3)
                    new_tp1 = e1.number_input("TP1 50% Limit ($)", value=float(tp1), step=step, format=fmt_s, key=f"lt_tp1_{pid}")
                    new_tp2 = e2.number_input("TP2 Runner ($)", value=float(cur_tp or tp2), step=step, format=fmt_s, key=f"lt_tp_{pid}")
                    new_sl = e3.number_input("Stop Loss ($)", value=float(cur_sl or sl_target), step=step, format=fmt_s, key=f"lt_sl_{pid}")
                    if st.button("💾 Save & Sync TP1 / TP2 / SL to CoinDCX", key=f"lt_save_{pid}", type="primary", use_container_width=True):
                        s_ok, s_msg, _ = coindcx_engine.sync_full_2entry_runner_to_position(
                            pair=pr,
                            direction=p["direction"],
                            entry1_px=entry_p,
                            entry2_px=0.0,
                            tp1_px=new_tp1,
                            tp2_px=new_tp2,
                            sl_px=new_sl,
                            total_margin_inr=float(plan.get("margin_inr") or margin_inr),
                            leverage=int(round(float(p.get("leverage") or leverage))),
                            usd_inr=float(usd_inr),
                            strategy_id=_pos_strat_id,
                        )
                        get_cached_positions.clear()
                        get_cached_open_orders.clear()
                        if s_ok:
                            st.success(f"✅ {s_msg}")
                            st.rerun()
                        else:
                            st.error(s_msg)

        if live_open_orders:
            st.markdown("#### 📋 Live CoinDCX Open Orders (Entry / TP1 50% Book & TP/SL Brackets)")
            st.caption("Note: Opposite-side `🎯 TP1 50% Profit-Book Limit` orders are resting profit-taking orders for already-open positions, not pending entry orders.")
            for o in live_open_orders:
                o_id = o.get("id", "")
                o_pair = o.get("pair", "")
                o_side = str(o.get("side", "")).upper()
                o_px = o.get("price") or o.get("stop_price") or 0
                o_meta = coindcx_engine.classify_coindcx_open_order(o, live_positions=live_positions, locks_map=locks_map)
                role_tag = o_meta["role_label"]
                qty_str = (
                    f"{o_meta['remaining_qty']:g} / {o_meta['total_qty']:g} rem"
                    if o_meta["is_partial"]
                    else f"{o_meta['remaining_qty']:g}"
                )
                status_tag = o_meta["status_label"]
                with st.container(border=True):
                    oc1, oc2 = st.columns([3.5, 1])
                    oc1.markdown(
                        f"**{o_side} {clean_sym(o_pair)}** ({role_tag}) • Qty `{qty_str}` @ `{fmt_px(float(o_px))}` • `{status_tag}`"
                    )
                    if oc2.button("❌ Cancel Order", key=f"cancel_live_ord_{o_id}", use_container_width=True):
                        coindcx_engine.cancel_coindcx_open_entry_orders(o_pair, order_id=o_id)
                        get_cached_open_orders.clear()
                        st.rerun()

        if paper:
            pr = paper.get("pair", "")
            px = float(get_cached_ticker(pr).get("last_price", 0.0)) if pr else 0.0
            is_b = str(paper.get("direction") or paper.get("signal", "BUY")).upper() in ("BUY", "LONG")
            e_px, qty = float(paper.get("entry", 0)), float(paper.get("crypto_qty", 0))
            diff = (px - e_px) if is_b else (e_px - px)
            p_inr = diff * qty * float(paper.get("usd_inr", 85.0)) if px else 0.0
            with st.container(border=True):
                st.markdown(f"📝 **Paper Position** — {'LONG' if is_b else 'SHORT'} {clean_sym(pr)} ({qty} @ {fmt_px(e_px)})")
                q1, q2, q3 = st.columns(3)
                q1.metric("Mark Price", fmt_px(px) if px else "—")
                q2.metric("SL / TP1", f"{fmt_px(float(paper.get('stop_loss', 0)))} / {fmt_px(float(paper.get('tp1', 0)))}")
                q3.metric("Unrealized PnL", f"{'+' if p_inr >= 0 else ''}₹{p_inr:,.2f}")
                if st.button("❌ Close Paper Position", key="lt_close_paper", use_container_width=True):
                    st.session_state.realized_pnl_inr += p_inr
                    st.session_state.active_position = None
                    coindcx_engine.clear_autotrade_active_lock()
                    st.rerun(scope="app")

        if pending_paper:
            st.markdown("#### ⏳ Resting Paper Limit Orders")
            for idx, p_ord in enumerate(list(pending_paper)):
                p_pair = p_ord.get("pair", "")
                p_entry = float(p_ord.get("entry", 0.0))
                with st.container(border=True):
                    c1, c2 = st.columns([3, 1])
                    c1.markdown(f"**{p_ord.get('direction', 'BUY')} LIMIT {clean_sym(p_pair)}** • Qty `{p_ord['crypto_qty']}` @ `{fmt_px(p_entry)}`")
                    if c2.button("❌ Cancel", key=f"lt_cancel_pending_{idx}", use_container_width=True):
                        st.session_state.paper_pending_orders.remove(p_ord)
                        st.rerun()

    _render_live_positions_tab_fragment()

# ==============================================================================
# SECTION 3B: FUNDS, CAPITAL FLOWS & LIFETIME PORTFOLIO GROWTH
# ==============================================================================
elif active_section == "💰 Funds":
    f_hdr_l, f_hdr_r = st.columns([3.2, 1.1])
    with f_hdr_l:
        st.markdown("### 💰 CoinDCX Futures Funds & Lifetime Capital Growth")
        st.caption(
            "Live audit of every CoinDCX Futures Wallet credit, debit, transfer, trade settlement, and funding fee "
            "from Day 1 — reconciled directly against your current Futures Wallet equity."
        )
    with f_hdr_r:
        if st.button("🔄 Refresh CoinDCX Ledger", key="btn_refresh_funds_ledger", type="primary", use_container_width=True):
            with st.spinner("Fetching complete CoinDCX Futures transaction history from Day 1..."):
                get_cached_futures_funds_ledger.clear()
                coindcx_engine._fetch_coindcx_futures_balance_sync()
                coindcx_engine._fetch_coindcx_active_positions_sync()
                coindcx_engine.fetch_coindcx_futures_wallet_transactions(force_refresh=True)
            st.rerun()

    with st.spinner("Loading CoinDCX Futures Wallet ledger from Day 1..."):
        ledger_res = get_cached_futures_funds_ledger() or {}

    live_pos_funds = get_cached_positions() or []
    wallet_funds = get_cached_balance() or wallet_data or {}

    if not ledger_res.get("ok"):
        st.warning(
            f"⚠️ **CoinDCX Futures Ledger Fetch Notice:** `{ledger_res.get('error') or 'Unable to load transaction history'}`\n\n"
            f"- Current Synced Futures Wallet Value: **₹{float(wallet_funds.get('total_inr', 0.0) or 0.0):,.2f}** "
            f"(Available: ₹{float(wallet_funds.get('available_inr', 0.0) or 0.0):,.2f})\n"
            f"- Click **🔄 Refresh CoinDCX Ledger** above to retry, or upload your exported CoinDCX CSV in the **Bank / Spot Statement** tab below."
        )

    funds_summary = coindcx_engine.compute_futures_funds_summary(
        transactions=ledger_res.get("transactions") or [],
        wallet=wallet_funds,
        positions=live_pos_funds,
        spot_balances=ledger_res.get("spot_balances") or [],
        usd_inr=usd_inr,
    )

    if funds_summary["total_transactions"] > 0:
        st.caption(
            f"📅 **Ledger Coverage:** `{funds_summary['first_tx_ist']}` → `{funds_summary['latest_tx_ist']}` • "
            f"**{funds_summary['total_transactions']:,} transactions** ({int(ledger_res.get('pages_fetched', 0) or 0)} page(s)) • "
            f"Synced: `{ledger_res.get('fetched_at_ist') or 'Live'}` • Live USDT/INR: `₹{funds_summary['usd_inr_rate']:.2f}`"
        )

    # ---- ROW 1 KPI CARDS: CAPITAL FLOW & CURRENT EQUITY ----
    added_inr = funds_summary["total_added_all_inr"]
    wd_inr = funds_summary["total_withdrawn_all_inr"]
    net_cap_inr = funds_summary["net_capital_inr"]
    peak_cap_inr = funds_summary["peak_net_capital_inr"]
    cur_realized_inr = funds_summary["current_realized_wallet_inr"]
    unreal_inr = funds_summary["unrealized_pnl_inr"]
    cur_equity_inr = funds_summary["current_equity_inr"]

    added_sub = f"{funds_summary['deposit_count']} deposit(s)"
    if funds_summary["total_added_usdt"] > 0:
        added_sub += f" (+{funds_summary['total_added_usdt']:,.2f} USDT)"
    wd_sub = f"{funds_summary['withdrawal_count']} withdrawal(s)"
    if funds_summary["total_withdrawn_usdt"] > 0:
        wd_sub += f" (-{funds_summary['total_withdrawn_usdt']:,.2f} USDT)"

    fk1, fk2, fk3, fk4 = st.columns(4)
    fk1.metric("Total Added to Futures", f"₹{added_inr:,.2f}", added_sub)
    fk2.metric("Total Withdrawn", f"₹{wd_inr:,.2f}", wd_sub)
    fk3.metric("Net Capital Invested", f"₹{net_cap_inr:,.2f}", f"Peak Deployed: ₹{peak_cap_inr:,.2f}")
    fk4.metric(
        "Current Futures Equity",
        f"₹{cur_equity_inr:,.2f}",
        f"Realized ₹{cur_realized_inr:,.0f} | Open {'+' if unreal_inr >= 0 else ''}₹{unreal_inr:,.0f}",
    )

    # ---- ROW 2 KPI CARDS: PROFIT, % GROWTH, TRADING/FUNDING & SPOT ----
    tot_pnl = funds_summary["total_growth_inr"]
    real_pnl = funds_summary["realized_growth_inr"]
    g_net = funds_summary["growth_pct_net_capital"]
    g_peak = funds_summary["growth_pct_peak_capital"]
    g_added = funds_summary["growth_pct_total_added"]

    growth_main_str = f"{g_net:+.2f}%" if g_net is not None else ("House Money ∞" if tot_pnl >= 0 else "N/A")
    growth_sub_parts = []
    if g_peak is not None:
        growth_sub_parts.append(f"Peak ROI: {g_peak:+.2f}%")
    if g_added is not None:
        growth_sub_parts.append(f"Added ROI: {g_added:+.2f}%")
    growth_sub_str = " • ".join(growth_sub_parts) if growth_sub_parts else "No capital added yet"

    spot_str = f"Spot INR ₹{funds_summary['spot_inr_total']:,.0f}"
    if funds_summary["spot_usdt_total"] > 0:
        spot_str += f" • {funds_summary['spot_usdt_total']:,.2f} USDT"
    elif not funds_summary["spot_balances"]:
        spot_str = f"Locked Margin: ₹{funds_summary['locked_margin_inr']:,.0f}"

    fk5, fk6, fk7, fk8 = st.columns(4)
    fk5.metric(
        "Net Profit / Loss (Live)",
        f"{'+' if tot_pnl >= 0 else ''}₹{tot_pnl:,.2f}",
        f"Realized: {'+' if real_pnl >= 0 else ''}₹{real_pnl:,.2f}",
    )
    fk6.metric("% Growth (vs Net Capital)", growth_main_str, growth_sub_str)
    fk7.metric(
        "Trading & Funding Ledger",
        f"{'+' if (funds_summary['net_order_ledger_inr'] + funds_summary['net_funding_inr']) >= 0 else ''}₹{(funds_summary['net_order_ledger_inr'] + funds_summary['net_funding_inr']):,.2f}",
        f"Orders ₹{funds_summary['net_order_ledger_inr']:+,.0f} | Funding ₹{funds_summary['net_funding_inr']:+,.0f}",
    )
    fk8.metric(
        "Available Futures Cash",
        f"₹{funds_summary['available_inr']:,.2f}",
        spot_str,
    )

    # ---- INTERACTIVE PLOTLY GROWTH CHART: FUTURES WALLET VALUE VS NET CAPITAL INVESTED ----
    tl_rows = funds_summary.get("timeline") or []
    if len(tl_rows) >= 2:
        tl_df = pd.DataFrame(tl_rows)
        fig_funds = go.Figure()
        fig_funds.add_trace(go.Scatter(
            x=tl_df["date"],
            y=tl_df["net_capital_inr"],
            mode="lines",
            name="Net Capital Invested (₹)",
            line=dict(color="#f59e0b", width=2.2, dash="dash"),
            hovertemplate="Date: %{x}<br>Net Invested: ₹%{y:,.2f}<extra></extra>",
        ))
        fig_funds.add_trace(go.Scatter(
            x=tl_df["date"],
            y=tl_df["ledger_wallet_inr"],
            mode="lines+markers",
            name="Futures Wallet Equity (₹)",
            line=dict(color="#10b981" if tot_pnl >= 0 else "#ef4444", width=2.6),
            marker=dict(size=4),
            fill="tonexty",
            fillcolor="rgba(16,185,129,0.12)" if tot_pnl >= 0 else "rgba(239,68,68,0.12)",
            hovertemplate="Date: %{x}<br>Wallet Equity: ₹%{y:,.2f}<extra></extra>",
        ))
        fig_funds.update_layout(
            title=dict(text="📈 Futures Wallet Equity vs Net Capital Invested (₹)", font=dict(size=14, color=text_color)),
            paper_bgcolor=plot_paper,
            plot_bgcolor=plot_bg,
            font=dict(color=axis_font),
            height=340,
            margin=dict(l=16, r=16, t=42, b=24),
            legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1.0),
            xaxis=dict(gridcolor=plot_grid, title=""),
            yaxis=dict(gridcolor=plot_grid, title="INR (₹)", tickprefix="₹"),
            hovermode="x unified",
        )
        st.plotly_chart(fig_funds, use_container_width=True, key="funds_equity_growth_chart")

    # ---- 4 SUB-TABS FOR DETAILED CAPITAL FLOW, MONTHLY GROWTH, AUDIT & BANK CSV ----
    ftab_tr, ftab_mo, ftab_aud, ftab_csv = st.tabs([
        "📥 Deposits & Withdrawals",
        "📅 Monthly Growth",
        "🧾 Full Ledger & Audit",
        "🏦 Bank / Spot Statement CSV",
    ])

    with ftab_tr:
        tr_rows = list(funds_summary.get("transfers_rows") or [])
        if not tr_rows:
            st.info("No Futures Wallet deposit or withdrawal transfer records found yet.")
        else:
            tr_filter = st.radio(
                "Filter Transfers",
                ["All Transfers", "Deposits Only", "Withdrawals Only"],
                horizontal=True,
                key="funds_transfers_filter",
                label_visibility="collapsed",
            )
            tr_df = pd.DataFrame(list(reversed(tr_rows)))  # newest first
            if tr_filter == "Deposits Only":
                tr_df = tr_df[tr_df["Type"] == "CREDIT"].reset_index(drop=True)
            elif tr_filter == "Withdrawals Only":
                tr_df = tr_df[tr_df["Type"] == "DEBIT"].reset_index(drop=True)

            st.caption(
                f"Showing **{len(tr_df)}** transfer(s) • Total Added: **₹{added_inr:,.2f}** • "
                f"Total Withdrawn: **₹{wd_inr:,.2f}** • Net Invested: **₹{net_cap_inr:,.2f}**"
            )
            st.dataframe(tr_df, use_container_width=True, hide_index=True)
            st.download_button(
                "⬇️ Download Transfers CSV",
                data=tr_df.to_csv(index=False).encode("utf-8"),
                file_name=f"coindcx_futures_transfers_{datetime.now(IST).strftime('%Y%m%d')}.csv",
                mime="text/csv",
                key="dl_funds_transfers_csv",
            )

    with ftab_mo:
        mo_rows = list(funds_summary.get("monthly_rows") or [])
        if not mo_rows:
            st.info("No monthly Futures transaction history available yet.")
        else:
            mo_df = pd.DataFrame(list(reversed(mo_rows)))  # latest month first
            st.dataframe(mo_df, use_container_width=True, hide_index=True)
            st.download_button(
                "⬇️ Download Monthly Summary CSV",
                data=mo_df.to_csv(index=False).encode("utf-8"),
                file_name=f"coindcx_futures_monthly_growth_{datetime.now(IST).strftime('%Y%m%d')}.csv",
                mime="text/csv",
                key="dl_funds_monthly_csv",
            )

    with ftab_aud:
        r_rows = list(funds_summary.get("reason_rows") or [])
        rec_bal = funds_summary["ledger_reconciled_balance_inr"]
        rec_diff = funds_summary["ledger_reconciliation_diff_inr"]
        st.markdown("#### 🔍 CoinDCX Ledger Category Audit & Reconciliation")
        ac1, ac2, ac3 = st.columns(3)
        ac1.metric("Reconciled Ledger Net Sum", f"₹{rec_bal:,.2f}")
        ac2.metric("Live Realized Futures Wallet", f"₹{cur_realized_inr:,.2f}")
        ac3.metric("Reconciliation Delta", f"{'+' if rec_diff >= 0 else ''}₹{rec_diff:,.2f}")
        if r_rows:
            st.dataframe(pd.DataFrame(r_rows), use_container_width=True, hide_index=True)

        if funds_summary["spot_balances"]:
            st.markdown("#### 🪙 CoinDCX Spot / Main Wallet Non-Zero Balances")
            st.dataframe(pd.DataFrame(funds_summary["spot_balances"]), use_container_width=True, hide_index=True)

        all_desc = list(funds_summary.get("all_rows_desc") or [])
        if all_desc:
            st.markdown(f"#### 📜 Full Transaction Ledger (Showing latest {min(500, len(all_desc))} of {len(all_desc):,})")
            search_tx = st.text_input(
                "Filter ledger by reason, type, currency, or date (e.g. funding, universal, 2026-11)",
                value="",
                key="funds_ledger_search",
            ).strip().lower()
            full_df = pd.DataFrame([
                {
                    "Date & Time (IST)": x["dt_str"],
                    "Category": x["category"].title(),
                    "Type": x["transaction_type"].upper(),
                    "Amount": x["amount"],
                    "Currency": x["currency"],
                    "Signed INR (₹)": x["signed_inr"],
                    "Reason": x["reason"],
                }
                for x in all_desc
            ])
            if search_tx:
                mask_tx = full_df.apply(lambda row: search_tx in " ".join(str(v).lower() for v in row.values), axis=1)
                full_df = full_df[mask_tx].reset_index(drop=True)
            st.dataframe(full_df.head(500), use_container_width=True, hide_index=True)
            st.download_button(
                "⬇️ Download Complete Ledger CSV",
                data=full_df.to_csv(index=False).encode("utf-8"),
                file_name=f"coindcx_futures_full_ledger_{datetime.now(IST).strftime('%Y%m%d')}.csv",
                mime="text/csv",
                key="dl_funds_full_ledger_csv",
            )

    with ftab_csv:
        st.info(
            "ℹ️ **Why optional CSV upload?** CoinDCX's REST API exposes your complete **Futures Wallet** history "
            "(Universal Wallet ↔ Futures transfers, orders & funding — shown automatically above), "
            "but does **not** expose **Bank ↔ CoinDCX Spot INR** deposits/withdrawals via API.\n\n"
            "If you also want to track your total Bank INR Deposits & Withdrawals, export your INR statement CSV from "
            "**CoinDCX App/Web → Reports / Statement** and upload it below."
        )
        up_csv = st.file_uploader(
            "Upload CoinDCX INR Deposit / Withdrawal Statement CSV",
            type=["csv"],
            key="funds_bank_csv_uploader",
        )
        if up_csv is not None:
            parsed_csv = coindcx_engine.parse_coindcx_statement_csv(up_csv.getvalue())
            if not parsed_csv.get("ok"):
                st.error(f"❌ {parsed_csv.get('error')}")
            else:
                bc1, bc2, bc3 = st.columns(3)
                bc1.metric("Bank INR Deposited", f"₹{parsed_csv['total_deposited_inr']:,.2f}", f"{parsed_csv['deposit_count']} deposit(s)")
                bc2.metric("Bank INR Withdrawn", f"₹{parsed_csv['total_withdrawn_inr']:,.2f}", f"{parsed_csv['withdrawal_count']} withdrawal(s)")
                bc3.metric("Net Bank Cash Invested", f"₹{parsed_csv['net_bank_invested_inr']:,.2f}")
                if parsed_csv.get("rows"):
                    st.dataframe(pd.DataFrame(parsed_csv["rows"]), use_container_width=True, hide_index=True)

# ==============================================================================
# SECTION 4: INTERACTIVE CHART & KEY BOX LEVELS
# ==============================================================================
elif active_section == "📈 Chart & Levels":
    if levels:
        _bias = get_cached_bias(selected_pair)
        _bias_name = _bias["bias"]
        _bias_icon = "🟢" if _bias_name == "BULLISH" else ("🔴" if _bias_name == "BEARISH" else "🟡")

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Swing High (SH)", fmt_px(levels["SH"]))
        k2.metric("Range High (RH)", fmt_px(levels["RH"]))
        k3.metric("Midpoint (MID)", fmt_px(levels["MID"]))
        k4.metric("Range Low (RL)", fmt_px(levels["RL"]))
        k5.metric("Swing Low (SL)", fmt_px(levels["SL"]))

        st.caption(f"**Daily Trend Bias ({asset_name}):** {_bias_icon} **{_bias_name}** — " + " • ".join(_bias["reasons"]))

        _ch_strat_opts = {
            "box_theory": "📦 Box Theory Sweep (+ Shifted Flip)",
            "ema50_200": "📈 15m 50/200 EMA Pullback",
            "ema9_vwap_15m": "⚡ 15m 9 EMA + VWAP (Manual)",
        }
        _ch_strat_key = f"chart_strategy_{selected_pair}"
        if st.session_state.get(_ch_strat_key) not in _ch_strat_opts:
            st.session_state[_ch_strat_key] = "box_theory"

        cs_col, tf_col, overlay_col, slider_col, live_col, reload_col = st.columns([1.6, 1.5, 1.3, 0.9, 0.9, 0.8])
        with cs_col:
            chart_strat_id = st.selectbox(
                "Chart Strategy",
                options=list(_ch_strat_opts.keys()),
                format_func=lambda k: _ch_strat_opts[k],
                label_visibility="collapsed",
                key=_ch_strat_key,
            )
        with tf_col:
            tf_options = ["1m", "5m", "15m", "1h", "4h", "1d"]
            cur_tf_idx = tf_options.index(st.session_state.chart_timeframe) if st.session_state.chart_timeframe in tf_options else 2
            selected_tf = st.radio("Timeframe", tf_options, index=cur_tf_idx, horizontal=True, label_visibility="collapsed", key=f"tf_radio_{selected_pair}")
            if selected_tf != st.session_state.chart_timeframe:
                st.session_state.chart_timeframe = selected_tf
                st.rerun()
        with overlay_col:
            overlay_mode = st.selectbox(
                "Overlay Mode",
                ["Both BUY & SELL Setups", "Price & Box Levels Only", "BUY Setup Only", "SELL Setup Only"],
                index=0, label_visibility="collapsed", key=f"overlay_mode_{selected_pair}"
            )
        with slider_col:
            candle_count = st.slider("Bars", min_value=30, max_value=150, value=75, step=15, label_visibility="collapsed", key=f"bars_{selected_pair}")
        with live_col:
            chart_auto_refresh = st.toggle(
                "🟢 Live 10s",
                value=True,
                key=f"chart_auto_refresh_{selected_pair}",
                help="Auto-refreshes live price line & active candle every 10 seconds while preserving your zoom.",
            )
        with reload_col:
            if st.button("🔄 Refresh", key=f"btn_chart_refresh_{selected_pair}", use_container_width=True):
                get_cached_ticker.clear()
                st.rerun()

        _ch_brk = get_cached_shifted_box_state(selected_pair) or {}
        _ch_reconfig = _ch_brk.get("reconfig")
        b_setup = calculate_trade_setup_details("BUY", levels, live_price, margin_inr, leverage, usd_inr, pair=selected_pair)
        s_setup = calculate_trade_setup_details("SELL", levels, live_price, margin_inr, leverage, usd_inr, pair=selected_pair)
        if chart_strat_id == "box_theory":
            if isinstance(_ch_reconfig, dict):
                _ch_shift_lv = {
                    **levels,
                    "RL": _ch_reconfig["RL"], "SL": _ch_reconfig["SL"],
                    "MID": _ch_reconfig["MID"], "RH": _ch_reconfig["RH"], "SH": _ch_reconfig["SH"],
                }
                if _ch_reconfig.get("state") == "SHIFTED_UP":
                    _bf = calculate_trade_setup_details("BUY", _ch_shift_lv, live_price, margin_inr, leverage, usd_inr, pair=selected_pair)
                    if _bf:
                        _bf["is_box_flip"] = True
                        _bf["manual_only"] = True
                        b_setup = _bf
                elif _ch_reconfig.get("state") == "SHIFTED_DOWN":
                    _sf = calculate_trade_setup_details("SELL", _ch_shift_lv, live_price, margin_inr, leverage, usd_inr, pair=selected_pair)
                    if _sf:
                        _sf["is_box_flip"] = True
                        _sf["manual_only"] = True
                        s_setup = _sf
        else:
            _ch_plan = get_cached_strategy_plan(chart_strat_id, selected_pair, float(live_price), float(margin_inr), int(leverage), float(usd_inr)) or {}
            if _ch_plan.get("BUY"):
                b_setup = _ch_plan["BUY"]
            if _ch_plan.get("SELL"):
                s_setup = _ch_plan["SELL"]

        active_tf = st.session_state.chart_timeframe
        _fetch_bars = max(int(candle_count), 700) if active_tf in ("5m", "15m", "1h") else int(candle_count)

        @st.fragment(run_every="10s" if chart_auto_refresh else None)
        def _render_live_chart_fragment():
            _fresh_tk = fetch_live_ticker(selected_pair) or {}
            _ch_live_px = float(_fresh_tk.get("last_price", 0.0) or 0.0)
            if _ch_live_px <= 0:
                _ch_live_px = float(live_price or 0.0)
            df_chart_raw = fetch_coindcx_candles(selected_pair, interval=active_tf, limit=_fetch_bars, sync_live_price=True)
            if not df_chart_raw.empty:
                df_chart_raw = df_chart_raw.copy()
                if _ch_live_px > 0:
                    _last_i = len(df_chart_raw) - 1
                    df_chart_raw.at[_last_i, "close"] = _ch_live_px
                    if _ch_live_px > float(df_chart_raw.at[_last_i, "high"]):
                        df_chart_raw.at[_last_i, "high"] = _ch_live_px
                    if _ch_live_px < float(df_chart_raw.at[_last_i, "low"]):
                        df_chart_raw.at[_last_i, "low"] = _ch_live_px
                df_chart_raw["EMA9_CALC"] = df_chart_raw["close"].ewm(span=9, adjust=False).mean()
                try:
                    _vw_c, _vs_c, _ = strategy_registry._compute_weekly_vwap_and_std(df_chart_raw)
                    df_chart_raw["VWAP_CALC"] = _vw_c
                    df_chart_raw["VWAP_U05"] = _vw_c + 0.50 * _vs_c
                    df_chart_raw["VWAP_L05"] = _vw_c - 0.50 * _vs_c
                except Exception:
                    df_chart_raw["VWAP_CALC"] = df_chart_raw["close"]
                    df_chart_raw["VWAP_U05"] = df_chart_raw["close"]
                    df_chart_raw["VWAP_L05"] = df_chart_raw["close"]
                df_chart_raw["EMA50_CALC"] = df_chart_raw["close"].ewm(span=50, adjust=False).mean()
                df_chart_raw["EMA200_CALC"] = df_chart_raw["close"].ewm(span=200, adjust=False).mean()
                df_chart = df_chart_raw.iloc[-int(candle_count):].reset_index(drop=True)
                ts_series = pd.to_datetime(df_chart["timestamp"], unit="ms")
                _ch_upd_ts = datetime.now(IST).strftime("%H:%M:%S IST")
                _ch_state_lbl = "Auto-refresh: 10s ON" if chart_auto_refresh else "Auto-refresh: Paused"
                st.caption(
                    f"🟢 **Live {asset_name}/USDT:** `{fmt_px(_ch_live_px)}` &nbsp;•&nbsp; "
                    f"Updated `{_ch_upd_ts}` ({_ch_state_lbl})"
                )
                fig = go.Figure()

                fig.add_hrect(y0=levels["RH"], y1=levels["SH"], fillcolor="rgba(239,68,68,0.12)", line_width=0, layer="below")
                fig.add_hrect(y0=levels["SL"], y1=levels["RL"], fillcolor="rgba(16,185,129,0.12)", line_width=0, layer="below")
                if isinstance(_ch_reconfig, dict):
                    if _ch_reconfig.get("state") == "SHIFTED_UP":
                        fig.add_hrect(y0=_ch_reconfig["SL"], y1=_ch_reconfig["RL"], fillcolor="rgba(6,182,212,0.14)", line_width=0, layer="below")
                    elif _ch_reconfig.get("state") == "SHIFTED_DOWN":
                        fig.add_hrect(y0=_ch_reconfig["RH"], y1=_ch_reconfig["SH"], fillcolor="rgba(245,158,11,0.14)", line_width=0, layer="below")

                fig.add_trace(go.Candlestick(
                    x=ts_series, open=df_chart["open"], high=df_chart["high"], low=df_chart["low"], close=df_chart["close"],
                    name=f"{asset_name} ({active_tf})",
                    increasing_line_color=candle_up, increasing_fillcolor=candle_up,
                    decreasing_line_color=candle_down, decreasing_fillcolor=candle_down
                ))

                # Always plot 9 EMA, Weekly VWAP, 50 EMA, 200 EMA curves (highlight 9 EMA + VWAP or 50/200 per active chart strategy)
                _w_9vwap = 2.4 if chart_strat_id == "ema9_vwap_15m" else 1.2
                _w_50200 = 2.2 if chart_strat_id == "ema50_200" else 1.6
                fig.add_trace(go.Scatter(x=ts_series, y=df_chart["EMA9_CALC"], mode="lines", name="9 EMA", line=dict(color="#06b6d4", width=_w_9vwap)))
                fig.add_trace(go.Scatter(
                    x=ts_series, y=df_chart["VWAP_CALC"], mode="lines", name="Weekly VWAP",
                    line=dict(color="#facc15", width=_w_9vwap, dash="solid" if chart_strat_id == "ema9_vwap_15m" else "dash"),
                ))
                fig.add_trace(go.Scatter(x=ts_series, y=df_chart["EMA50_CALC"], mode="lines", name="50 EMA", line=dict(color="#8b5cf6", width=_w_50200)))
                fig.add_trace(go.Scatter(x=ts_series, y=df_chart["EMA200_CALC"], mode="lines", name="200 EMA", line=dict(color="#f59e0b", width=_w_50200, dash="dot")))

                # Plot ±0.5σ VWAP Balance Band and 9 EMA / VWAP crossovers when 15m 9 EMA + VWAP strategy is selected
                if chart_strat_id == "ema9_vwap_15m":
                    fig.add_trace(go.Scatter(
                        x=ts_series, y=df_chart["VWAP_U05"], mode="lines", name="+0.5σ VWAP Band",
                        line=dict(color="rgba(250,204,21,0.45)", width=1.0, dash="dot"),
                    ))
                    fig.add_trace(go.Scatter(
                        x=ts_series, y=df_chart["VWAP_L05"], mode="lines", name="-0.5σ VWAP Band",
                        line=dict(color="rgba(250,204,21,0.45)", width=1.0, dash="dot"),
                        fill="tonexty", fillcolor="rgba(250,204,21,0.08)",
                    ))
                if chart_strat_id == "ema9_vwap_15m" and len(df_chart) >= 3:
                    _e9_l = df_chart["EMA9_CALC"].tolist()
                    _vw_l = df_chart["VWAP_CALC"].tolist()
                    _up_x, _up_y, _dn_x, _dn_y = [], [], [], []
                    for _ci in range(1, len(df_chart)):
                        if _e9_l[_ci - 1] <= _vw_l[_ci - 1] and _e9_l[_ci] > _vw_l[_ci]:
                            _up_x.append(ts_series.iloc[_ci])
                            _up_y.append(float(df_chart.iloc[_ci]["low"]) * 0.9985)
                        elif _e9_l[_ci - 1] >= _vw_l[_ci - 1] and _e9_l[_ci] < _vw_l[_ci]:
                            _dn_x.append(ts_series.iloc[_ci])
                            _dn_y.append(float(df_chart.iloc[_ci]["high"]) * 1.0015)
                    if _up_x:
                        fig.add_trace(go.Scatter(
                            x=_up_x, y=_up_y, mode="markers", name="9/VWAP Bull Cross",
                            marker=dict(symbol="triangle-up", size=11, color="#10b981"),
                        ))
                    if _dn_x:
                        fig.add_trace(go.Scatter(
                            x=_dn_x, y=_dn_y, mode="markers", name="9/VWAP Bear Cross",
                            marker=dict(symbol="triangle-down", size=11, color="#ef4444"),
                        ))

                for lbl, key_l, col_l, dsh in [
                    ("SH", "SH", "#ef4444", "dash"),
                    ("RH", "RH", "#f97316", "solid"),
                    ("MID", "MID", "#0284c7", "dot"),
                    ("RL", "RL", "#10b981", "solid"),
                    ("SL", "SL", "#059669", "dash"),
                ]:
                    fig.add_hline(
                        y=levels[key_l], line_dash=dsh, line_color=col_l, line_width=1.8,
                        annotation_text=f"<b>{lbl}: {fmt_px(levels[key_l])}</b>",
                        annotation_position="top left" if key_l in ("SH", "RH", "MID") else "bottom left",
                        annotation_bgcolor=col_l, annotation_font=dict(size=10, color="#ffffff")
                    )
                if isinstance(_ch_reconfig, dict):
                    _rc_up = (_ch_reconfig.get("state") == "SHIFTED_UP")
                    _flip_lines = (
                        [
                            ("Flip RH", "RH", "#06b6d4", "dashdot"),
                            ("Flip MID", "MID", "#0ea5e9", "dot"),
                            ("Flip RL (New Buy)", "RL", "#14b8a6", "dashdot"),
                            ("Flip SL", "SL", "#0d9488", "dash"),
                        ]
                        if _rc_up
                        else [
                            ("Flip SH", "SH", "#d97706", "dash"),
                            ("Flip RH (New Sell)", "RH", "#f59e0b", "dashdot"),
                            ("Flip MID", "MID", "#0ea5e9", "dot"),
                            ("Flip RL", "RL", "#fbbf24", "dashdot"),
                        ]
                    )
                    for _flbl, _fkl, _fcol, _fdsh in _flip_lines:
                        fig.add_hline(
                            y=_ch_reconfig[_fkl], line_dash=_fdsh, line_color=_fcol, line_width=1.7, opacity=0.92,
                            annotation_text=f"<b>🔄 {_flbl}: {fmt_px(_ch_reconfig[_fkl])}</b>",
                            annotation_position="top left" if _fkl in ("SH", "RH", "MID") else "bottom left",
                            annotation_bgcolor=_fcol, annotation_font=dict(size=9, color="#0f172a" if _fcol == "#fbbf24" else "#ffffff"),
                        )

                if _ch_live_px > 0:
                    fig.add_hline(
                        y=_ch_live_px, line_dash="dashdot", line_color="#3b82f6", line_width=2,
                        annotation_text=f"<b>LIVE: {fmt_px(_ch_live_px)}</b>",
                        annotation_position="top right", annotation_bgcolor="#2563eb",
                        annotation_font=dict(size=11, color="#ffffff")
                    )

                if "BUY" in overlay_mode or "Both" in overlay_mode:
                    fig.add_hline(y=b_setup["entry"], line_color="#10b981", line_width=1.6, annotation_text=f"BUY Entry: {fmt_px(b_setup['entry'])}", annotation_position="bottom right")
                    fig.add_hline(y=b_setup["tp1"], line_dash="dot", line_color="#38bdf8", line_width=1.2, annotation_text=f"BUY TP1: {fmt_px(b_setup['tp1'])}", annotation_position="top right")
                    fig.add_hline(y=b_setup["stop_loss"], line_dash="dash", line_color="#ef4444", line_width=1.5, annotation_text=f"BUY SL: {fmt_px(b_setup['stop_loss'])}", annotation_position="bottom right")
                if "SELL" in overlay_mode or "Both" in overlay_mode:
                    fig.add_hline(y=s_setup["entry"], line_color="#f43f5e", line_width=1.6, annotation_text=f"SELL Entry: {fmt_px(s_setup['entry'])}", annotation_position="top right")
                    fig.add_hline(y=s_setup["tp1"], line_dash="dot", line_color="#38bdf8", line_width=1.2, annotation_text=f"SELL TP1: {fmt_px(s_setup['tp1'])}", annotation_position="bottom right")
                    fig.add_hline(y=s_setup["stop_loss"], line_dash="dash", line_color="#f97316", line_width=1.5, annotation_text=f"SELL SL: {fmt_px(s_setup['stop_loss'])}", annotation_position="top right")

                fig.update_layout(
                    height=480,
                    template="plotly_dark" if not is_light_theme else "plotly_white",
                    paper_bgcolor=plot_paper, plot_bgcolor=plot_bg, showlegend=True,
                    uirevision=f"{selected_pair}_{active_tf}_{chart_strat_id}",
                    legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1, font=dict(size=10)),
                    xaxis=dict(rangeslider=dict(visible=False), gridcolor=plot_grid, tickfont=dict(color=axis_font, size=10)),
                    yaxis=dict(gridcolor=plot_grid, side="right", tickfont=dict(color=axis_font, size=10)),
                    margin=dict(l=10, r=10, t=28, b=15),
                    hovermode="x unified"
                )
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.error(f"Could not load {active_tf} candles for {selected_pair}.")

        _render_live_chart_fragment()

        if isinstance(_ch_reconfig, dict):
            if _ch_reconfig.get("state") == "SHIFTED_UP":
                _ch_rc_txt = (
                    f"🔄 **Broken Upper Box ({_ch_reconfig['trigger']} — Manual Shifted-Box Flip):** "
                    f"AutoTrade RH/SH short fades are **BLOCKED**. Old resistance flipped to Support: "
                    f"Flip RL `{fmt_px(_ch_reconfig['RL'])}` / Flip SL `{fmt_px(_ch_reconfig['SL'])}` → "
                    f"Flip MID `{fmt_px(_ch_reconfig['MID'])}` → Flip RH `{fmt_px(_ch_reconfig['RH'])}` (Manual Only)."
                )
            else:
                _ch_rc_txt = (
                    f"🔄 **Broken Lower Box ({_ch_reconfig['trigger']} — Manual Shifted-Box Flip):** "
                    f"AutoTrade RL/SL long fades are **BLOCKED**. Old support flipped to Resistance: "
                    f"Flip RH `{fmt_px(_ch_reconfig['RH'])}` / Flip SH `{fmt_px(_ch_reconfig['SH'])}` → "
                    f"Flip MID `{fmt_px(_ch_reconfig['MID'])}` → Flip RL `{fmt_px(_ch_reconfig['RL'])}` (Manual Only)."
                )
            st.info(_ch_rc_txt.replace("$", "\\$"))

        # ✋ Manual Quick-Execute directly from Chart & Levels tab (Box Sweep • 15m 50/200 EMA • 15m 9 EMA + VWAP)
        if True:
            with st.container(border=True):
                _ch_strat_obj = strategy_registry.get_strategy(chart_strat_id)
                _ch_wallet = get_cached_balance()
                _ch_man_badge = "✋ Manual Only (No AutoTrade)" if chart_strat_id == "ema9_vwap_15m" else "✋ Manual Execution Panel"
                st.markdown(
                    f"#### 🎯 Manual Quick-Execute from Chart — `{asset_name}/USDT` ({_ch_strat_obj.name}) "
                    f"&nbsp;<span style='font-size:0.78rem;padding:2px 8px;border-radius:10px;background:rgba(245,158,11,0.16);color:#f59e0b;font-weight:700;'>{_ch_man_badge}</span>",
                    unsafe_allow_html=True,
                )
                cq_dir_col, cq_mode_col, cq_fill_col, cq_m_col, cq_l_col = st.columns([1.3, 1.3, 1.1, 1.0, 0.9])
                _cq_dir_key = f"chart_quick_dir_{selected_pair}"
                if st.session_state.get(_cq_dir_key) not in ("🟢 BUY / LONG", "🔴 SELL / SHORT"):
                    st.session_state[_cq_dir_key] = "🟢 BUY / LONG" if _bias_name == "BULLISH" else "🔴 SELL / SHORT"
                with cq_dir_col:
                    _cq_dir_choice = st.radio(
                        "Direction",
                        ["🟢 BUY / LONG", "🔴 SELL / SHORT"],
                        horizontal=True,
                        key=_cq_dir_key,
                    )
                with cq_mode_col:
                    _cq_exec_mode = st.radio(
                        "Target",
                        ["⚡ Live CoinDCX", "📝 Paper Trade"],
                        index=1 if (coindcx_engine.is_staging_environment() or coindcx_engine.is_experiment_environment()) else (0 if _ch_wallet.get("is_live_api") else 1),
                        horizontal=True,
                        key=f"chart_quick_mode_{selected_pair}",
                    )
                with cq_fill_col:
                    _cq_fill_mode = st.radio(
                        "Order Type",
                        ["📌 Limit", "⚡ Market"],
                        index=0,
                        horizontal=True,
                        key=f"chart_quick_fill_{selected_pair}",
                    )
                with cq_m_col:
                    _cq_margin = st.number_input(
                        "Margin (₹)",
                        min_value=500,
                        max_value=1000000,
                        value=max(500, int(round(margin_inr))),
                        step=1000,
                        key=f"chart_quick_margin_{selected_pair}",
                    )
                with cq_l_col:
                    _cq_lev = st.number_input(
                        "Lev (x)",
                        min_value=1,
                        max_value=20,
                        value=int(leverage),
                        step=1,
                        key=f"chart_quick_lev_{selected_pair}",
                    )

                _cq_is_buy = "BUY" in _cq_dir_choice
                _cq_dir = "BUY" if _cq_is_buy else "SELL"
                _cq_plan = dict(b_setup if _cq_is_buy else s_setup)
                _cq_use_mkt = "Market" in _cq_fill_mode
                _cq_entry_raw = float(live_price) if (_cq_use_mkt and live_price > 0) else float(_cq_plan["entry"])
                _cq_norm = coindcx_engine.normalize_two_entry_runner_levels(
                    pair=selected_pair,
                    direction=_cq_dir,
                    entry1_px=_cq_entry_raw,
                    entry2_px=None,
                    tp1_px=float(_cq_plan["tp1"]),
                    tp2_px=float(_cq_plan["tp2"]),
                    sl_px=float(_cq_plan["stop_loss"]),
                    live_px=float(live_price) if live_price > 0 else _cq_entry_raw,
                    levels=levels if chart_strat_id == "box_theory" else None,
                )
                _cq_e1 = float(_cq_norm["entry"])
                _cq_tp1 = float(_cq_norm["tp1"])
                _cq_tp2 = float(_cq_norm["tp2"])
                _cq_sl = float(_cq_norm["stop_loss"])
                _cq_qty = format_order_quantity(selected_pair, ((float(_cq_margin) * int(_cq_lev)) / float(usd_inr)) / _cq_e1) if _cq_e1 > 0 else 0.0
                _cq_roe1 = round((abs(_cq_tp1 - _cq_e1) / _cq_e1) * int(_cq_lev) * 100.0, 1) if _cq_e1 > 0 else 0.0
                _cq_roe2 = round((abs(_cq_tp2 - _cq_e1) / _cq_e1) * int(_cq_lev) * 100.0, 1) if _cq_e1 > 0 else 0.0
                _cq_roesl = round((abs(_cq_e1 - _cq_sl) / _cq_e1) * int(_cq_lev) * 100.0, 1) if _cq_e1 > 0 else 0.0

                cm1, cm2, cm3, cm4, cm5 = st.columns(5)
                cm1.metric("Entry", fmt_px(_cq_e1), f"{_cq_qty} {asset_name}")
                cm2.metric("TP1 (50% Book)", fmt_px(_cq_tp1), f"+{_cq_roe1}% ROE")
                cm3.metric("TP2 (Runner)", fmt_px(_cq_tp2), f"+{_cq_roe2}% ROE")
                cm4.metric("Stop Loss", fmt_px(_cq_sl), f"-{_cq_roesl}% ROE")
                cm5.metric("Margin / Lev", f"₹{_cq_margin:,.0f}", f"{_cq_lev}x")

                cb1, cb2 = st.columns([1.6, 1.0])
                with cb1:
                    if st.button(
                        f"🚀 Execute {_cq_dir} {asset_name} from Chart ({'LIVE' if 'Live' in _cq_exec_mode else 'PAPER'} • {_cq_fill_mode})",
                        key=f"btn_chart_quick_exec_{selected_pair}_{chart_strat_id}",
                        type="primary",
                        use_container_width=True,
                    ):
                        _cq_is_live = "Live" in _cq_exec_mode
                        _cq_notional_inr = _cq_qty * _cq_e1 * float(usd_inr)
                        _cq_ok = True
                        _cq_api_msg = ""
                        _cq_synced_lock = False
                        if _cq_is_live:
                            if not _ch_wallet.get("is_live_api"):
                                st.error("❌ CoinDCX API credentials not configured.")
                                _cq_ok = False
                            elif _cq_notional_inr < 2448.0:
                                st.error(f"❌ Order value (₹{_cq_notional_inr:,.0f}) is below CoinDCX minimum ₹2,448.")
                                _cq_ok = False
                            else:
                                with st.spinner(f"Submitting Chart Manual {_cq_dir} order for {asset_name}..."):
                                    _cq_ok, _cq_api_msg, _ = place_coindcx_futures_order(
                                        pair=selected_pair,
                                        side=_cq_dir,
                                        quantity=_cq_qty,
                                        leverage=int(_cq_lev),
                                        order_type="market_order" if _cq_use_mkt else "limit_order",
                                        price=None if _cq_use_mkt else _cq_e1,
                                        post_only=False,
                                        margin_currency="INR",
                                        tp_price=None if _cq_use_mkt else _cq_tp2,
                                        sl_price=None if _cq_use_mkt else _cq_sl,
                                    )
                                    if _cq_ok:
                                        _s_ok_c, _s_msg_c, _ = coindcx_engine.sync_full_2entry_runner_to_position(
                                            pair=selected_pair,
                                            direction=_cq_dir,
                                            entry1_px=_cq_e1,
                                            entry2_px=0.0,
                                            tp1_px=_cq_tp1,
                                            tp2_px=_cq_tp2,
                                            sl_px=_cq_sl,
                                            total_margin_inr=float(_cq_margin),
                                            leverage=int(_cq_lev),
                                            usd_inr=float(usd_inr),
                                            strategy_id=chart_strat_id,
                                        )
                                        if _s_ok_c:
                                            _cq_synced_lock = True
                                            _cq_api_msg = f"{_cq_api_msg} | {_s_msg_c}"
                                        get_cached_positions.clear()
                                        get_cached_open_orders.clear()
                                    else:
                                        st.error(f"❌ CoinDCX Chart Execution Failed: {_cq_api_msg}")

                        if _cq_ok:
                            _cq_ts = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
                            if not (_cq_is_live and _cq_synced_lock):
                                coindcx_engine.register_app_trade_lock(
                                    pair=selected_pair,
                                    direction=_cq_dir,
                                    entry=_cq_e1,
                                    stop_loss=_cq_sl,
                                    tp1=_cq_tp1,
                                    tp2=_cq_tp2,
                                    entry2_sweep=0.0,
                                    margin_inr=float(_cq_margin),
                                    leverage=int(_cq_lev),
                                    qty1=_cq_qty,
                                    mode="Chart Manual Live Execution" if _cq_is_live else "Chart Manual Paper Execution",
                                    is_live_exchange=_cq_is_live,
                                    strategy_id=chart_strat_id,
                                )
                            _cq_rec = {
                                "timestamp": _cq_ts,
                                "pair": selected_pair,
                                "signal": _cq_dir,
                                "direction": _cq_dir,
                                "setup": f"Chart Manual — {_ch_strat_obj.name}",
                                "entry": _cq_e1,
                                "stop_loss": _cq_sl,
                                "tp1": _cq_tp1,
                                "tp2": _cq_tp2,
                                "crypto_qty": _cq_qty,
                                "margin_inr": float(_cq_margin),
                                "leverage": int(_cq_lev),
                                "usd_inr": float(usd_inr),
                                "profit_tp1_inr": round(abs(_cq_tp1 - _cq_e1) * _cq_qty * float(usd_inr), 2),
                                "loss_sl_inr": round(abs(_cq_e1 - _cq_sl) * _cq_qty * float(usd_inr), 2),
                                "status": "LIVE_FILLED" if _cq_is_live else "PAPER_FILLED",
                                "strategy_id": chart_strat_id,
                                "strategy_name": _ch_strat_obj.name,
                                "trigger_reason": f"Chart Manual Quick-Execute ({_ch_strat_obj.name})",
                            }
                            st.session_state.active_position = _cq_rec
                            st.session_state.executed_trades.insert(0, _cq_rec)
                            log_trade_to_google_sheet(_cq_rec, return_details=False)
                            _cfg_em_c = coindcx_engine.get_autotrade_config()
                            if bool(_cfg_em_c.get("email_alerts_enabled", False)):
                                send_trade_email(
                                    pair=selected_pair,
                                    direction=_cq_dir,
                                    entry=_cq_e1,
                                    stop_loss=_cq_sl,
                                    tp1=_cq_tp1,
                                    tp2=_cq_tp2,
                                    margin_inr=float(_cq_margin),
                                    leverage=int(_cq_lev),
                                    kind="EXECUTED",
                                    note=f"Chart Manual {'Live' if _cq_is_live else 'Paper'} order submitted ({_ch_strat_obj.name}).",
                                    strategy_name=_ch_strat_obj.name,
                                    strategy_id=chart_strat_id,
                                    trigger_reason=f"Chart Manual Quick-Execute ({_ch_strat_obj.name})",
                                    levels=levels,
                                    manual_only=(chart_strat_id == "ema9_vwap_15m"),
                                )
                            st.success(
                                f"✅ **Chart Manual {_cq_dir} Executed ({'LIVE' if _cq_is_live else 'PAPER'}):** "
                                f"{_cq_qty} {asset_name} @ {fmt_px(_cq_e1)} | TP1 {fmt_px(_cq_tp1)} | TP2 {fmt_px(_cq_tp2)} | SL {fmt_px(_cq_sl)}"
                                + (f" ({_cq_api_msg})" if _cq_api_msg else "")
                            )
                with cb2:
                    st.button(
                        f"🎯 Open Full Ticket in Execute Tab",
                        key=f"btn_chart_to_exec_{selected_pair}_{chart_strat_id}",
                        use_container_width=True,
                        on_click=_switch_pair_and_nav,
                        args=(
                            selected_pair,
                            "🎯 Execute",
                            _ch_strat_obj.name,
                            {
                                "strategy_id": chart_strat_id,
                                "direction": _cq_dir,
                                "entry": _cq_e1,
                                "stop_loss": _cq_sl,
                                "tp1": _cq_tp1,
                                "tp2": _cq_tp2,
                                "trigger_reason": f"Chart Ticket ({_ch_strat_obj.name})",
                                "manual_only": (chart_strat_id == "ema9_vwap_15m"),
                            },
                            chart_strat_id,
                        ),
                    )
    else:
        st.warning(f"Key levels unavailable for {selected_pair}.")

# ==============================================================================
# SECTION 5: MAIN-PARITY 3-SLOT HIGH-VOLATILITY BACKTEST (EXPERIMENT & LAB)
# ==============================================================================
elif active_section == "🧪 Backtest":
    _bt_hdr = (
        "#### 🧪 Experiment Lab — Main-Parity 1-Slot Backtest (Mirrors Main Funds, Margin, Signals & SL Threshold)"
        if _is_experiment_env
        else "#### 🧪 1-Slot Portfolio High-Volatility Backtest (Main-Parity Guards & SL Threshold)"
    )
    st.markdown(_bt_hdr)
    _bt_mode_keys = [k for k, _ in strategy_registry.AUTOTRADE_MODE_CHOICES]
    _bt_mode_labels = dict(strategy_registry.AUTOTRADE_MODE_CHOICES)
    if st.session_state.get("bt_multi_strat_mode") not in _bt_mode_keys:
        st.session_state["bt_multi_strat_mode"] = selected_autotrade_mode

    bc0, bc1, bc2, bc3 = st.columns([1.8, 0.9, 1.1, 1.0])
    bt_strat_mode = bc0.selectbox(
        "Strategy Mode",
        options=_bt_mode_keys,
        format_func=lambda k: _bt_mode_labels.get(k, k),
        key="bt_multi_strat_mode",
    )
    bt_dur_label = bc1.selectbox("Duration", ["30 Days", "60 Days", "90 Days", "180 Days", "365 Days", "730 Days"], index=0, key="bt_multi_dur")
    _default_bt_wallet = max(1000.0, round(float(wallet_data.get("total_inr", 24423.86) or 24423.86), 2))
    bt_wallet_inr = bc2.number_input(
        "Starting Funds / Wallet (₹)",
        min_value=1000.0,
        max_value=10000000.0,
        value=float(_default_bt_wallet),
        step=1000.0,
        format="%.2f",
        key="bt_multi_wallet",
        help="Mirrors Main's Futures Wallet balance so the 5% Daily Loss Stop (SL Threshold) & Free-Margin Guard behave identically to Main.",
    )
    bt_capital = bc3.number_input(
        "Single-Trade Margin (₹)",
        min_value=1000,
        max_value=5000000,
        value=max(1000, int(round(margin_inr))),
        step=1000,
        key="bt_multi_cap",
        help="Mirrors Main's exact Single-Trade Margin per slot.",
    )

    bg1, bg2, bg3, bg4 = st.columns([1.0, 1.1, 0.9, 1.4])
    bt_lev = bg1.slider("Leverage (x)", 1, 20, int(leverage), key="bt_multi_lev")
    bt_sl_threshold_pct = bg2.number_input(
        "Daily Loss Stop / SL Threshold (%)",
        min_value=0.0,
        max_value=25.0,
        value=float(getattr(strategy_registry, "DAILY_WALLET_LOSS_STOP_PCT", 5.0)),
        step=0.5,
        format="%.1f",
        key="bt_daily_loss_stop_pct",
        help="Locks new trades until the 05:30 AM IST Box refresh (00:00 UTC) when realized daily loss reaches this % of day-start wallet (Main = 5.0%; set 0.0 to A/B test without guard).",
    )
    bt_max_slots = bg3.selectbox("Max Slots", [1, 2, 3, 4], index=0, key="bt_max_slots")
    with bg4:
        st.markdown("<div style='height:26px;'></div>", unsafe_allow_html=True)
        bt_free_margin_guard = st.checkbox(
            "Enforce Main <90% Free-Margin Guard",
            value=True,
            key="bt_free_margin_guard",
            help="Skips new entries when remaining free wallet equity is below 90% of Single-Trade Margin (identical to Main).",
        )

    st.caption(
        f"🎯 **Selected Mode:** `{_bt_mode_labels.get(bt_strat_mode, bt_strat_mode)}` • "
        f"**Funds:** `₹{bt_wallet_inr:,.2f}` | **Margin/Trade:** `₹{bt_capital:,.0f}` @ `{bt_lev}x` | "
        f"**SL Threshold Lock:** `{bt_sl_threshold_pct:.1f}%/day` (`₹{bt_wallet_inr * bt_sl_threshold_pct / 100.0:,.0f}`) | "
        f"**Slots:** `{bt_max_slots}` (Max 2 EMA + 4h Zone Lock). *Backtest results use historical CoinDCX data and are hypothetical.*"
    )

    if st.button("🏆 Run Main-Parity Portfolio Backtest (All 12 High-Vol Movers)", key="btn_run_portfolio_1slot", type="primary", use_container_width=True):
        days_p = int(bt_dur_label.split()[0])
        with st.spinner(f"Simulating {_bt_mode_labels.get(bt_strat_mode, bt_strat_mode)} across 12 High-Vol pairs ({bt_dur_label} @ {bt_lev}x, {bt_sl_threshold_pct:.1f}% SL stop)..."):
            port_res = coindcx_engine.run_portfolio_single_slot_backtest(
                pairs=list(coindcx_engine.HIGH_VOL_FUTURES_UNIVERSE),
                duration_days=days_p,
                margin_inr=float(bt_capital),
                leverage=bt_lev,
                usd_inr=usd_inr,
                strategy_id=bt_strat_mode,
                wallet_inr=float(bt_wallet_inr),
                max_concurrent_trades=int(bt_max_slots),
                daily_loss_stop_pct=float(bt_sl_threshold_pct),
                enforce_free_margin_guard=bool(bt_free_margin_guard),
            )
            st.session_state["bt_portfolio_1slot"] = port_res

    port_out = st.session_state.get("bt_portfolio_1slot")
    if port_out and port_out.get("total_trades", 0) > 0:
        _used_m = float(port_out.get("margin_inr") or bt_capital or 20000.0)
        _used_l = int(port_out.get("leverage") or bt_lev or 10)
        _tot_net = float(port_out["net_profit_inr"])
        _tot_roi = float(port_out["total_roi_pct"])
        _tot_tr = int(port_out["total_trades"])
        _tot_w = int(port_out["win_count"])
        _tot_l = int(port_out["loss_count"])
        _tot_wr = float(port_out["win_rate_pct"])
        _tot_pf = float(port_out["profit_factor"])
        _start_w = float(port_out.get("starting_wallet_inr") or bt_wallet_inr or (_used_m * 3.0))
        _end_w = float(port_out.get("ending_wallet_inr") or (_start_w + _tot_net))
        _w_roi = float(port_out.get("wallet_roi_pct") or ((_tot_net / _start_w * 100.0) if _start_w > 0 else 0.0))
        _max_dd = float(port_out.get("max_drawdown_pct") or 0.0)
        _ga = port_out.get("guards_audit") or {}
        _eq_1l_profit = (_tot_roi / 100.0) * 100000.0

        pk1, pk2, pk3, pk4, pk5 = st.columns(5)
        pk1.metric("Net Portfolio Profit", f"{'+' if _tot_net >= 0 else ''}₹{_tot_net:,.2f}", f"{_w_roi:+.2f}% on Wallet")
        pk2.metric("Ending Wallet Equity", f"₹{_end_w:,.2f}", f"Start ₹{_start_w:,.0f} • DD -{_max_dd:.1f}%")
        pk3.metric("Total Trades", _tot_tr, f"{bt_max_slots}-Slot Portfolio")
        pk4.metric("Win Rate", f"{_tot_wr}%", f"{_tot_w}W / {_tot_l}L")
        pk5.metric("Profit Factor", f"{_tot_pf}", f"Margin ROI {_tot_roi:+.1f}%")

        # Main-Parity Guard Audit Strip (SL Threshold Locks, Slot Cap, EMA Cap, Free-Margin & 4h Lock)
        if _ga:
            _lk_days = int(_ga.get("days_locked_by_sl_threshold", 0) or 0)
            _blk_sl = int(_ga.get("blocked_by_sl_threshold", 0) or 0)
            _blk_slot = int(_ga.get("blocked_by_slot_cap", 0) or 0)
            _blk_ema = int(_ga.get("blocked_by_ema_cap", 0) or 0)
            _blk_fm = int(_ga.get("blocked_by_free_margin", 0) or 0)
            _blk_z4 = int(_ga.get("blocked_by_4h_zone_lock", 0) or 0)
            _lk_dates_s = ", ".join((_ga.get("locked_dates") or [])[:8])
            st.info(
                f"🛡️ **Main-Parity Guards Audit (`{_ga.get('daily_loss_stop_pct', 5.0):.1f}%` SL Threshold):** "
                f"**{_lk_days} day(s)** hit Daily Loss Stop (`{_blk_sl}` trades blocked{f': {_lk_dates_s}' if _lk_dates_s else ''}) • "
                f"Slot Cap Blocked: `{_blk_slot}` • Max 2 EMA Cap Blocked: `{_blk_ema}` • "
                f"<90% Free-Margin Blocked: `{_blk_fm}` • 4h Zone Lock Blocked: `{_blk_z4}`"
            )

        _eq_curve = port_out.get("equity_curve") or []
        if len(_eq_curve) >= 2:
            _eq_x = [pt["time"] for pt in _eq_curve]
            _eq_y = [float(pt["equity_inr"]) for pt in _eq_curve]
            _eq_fig = go.Figure()
            _eq_fig.add_trace(go.Scatter(
                x=_eq_x, y=_eq_y, mode="lines", name="Wallet Equity (₹)",
                line=dict(color="#10b981" if _end_w >= _start_w else "#ef4444", width=2.4),
                fill="tozeroy",
                fillcolor="rgba(16,185,129,0.12)" if _end_w >= _start_w else "rgba(239,68,68,0.12)",
            ))
            _lk_pts = [pt for pt in _eq_curve if pt.get("day_locked")]
            if _lk_pts:
                _eq_fig.add_trace(go.Scatter(
                    x=[pt["time"] for pt in _lk_pts],
                    y=[float(pt["equity_inr"]) for pt in _lk_pts],
                    mode="markers",
                    name="Daily SL Threshold Lock",
                    marker=dict(color="#ef4444", size=7, symbol="x"),
                ))
            _eq_fig.add_hline(y=_start_w, line_dash="dot", line_color="#64748b", line_width=1.2)
            _eq_fig.update_layout(
                height=240,
                template="plotly_dark" if not is_light_theme else "plotly_white",
                paper_bgcolor=plot_paper, plot_bgcolor=plot_bg,
                margin=dict(l=10, r=10, t=22, b=10),
                title=dict(text="📈 Portfolio Wallet Equity Curve (₹)", font=dict(size=13)),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                hovermode="x unified",
            )
            st.plotly_chart(_eq_fig, use_container_width=True)

        _sb = port_out.get("strategy_breakdown") or {}
        if _sb:
            _sb_cols = st.columns(len(_sb))
            for _sbi, (_s_name, _s_stats) in enumerate(_sb.items()):
                _sn = float(_s_stats.get("net_pnl_inr", 0.0))
                _sb_cols[_sbi].metric(
                    f"📌 {_s_name}",
                    f"{'+' if _sn >= 0 else ''}₹{_sn:,.2f}",
                    f"{_s_stats.get('trades', 0)}T • {_s_stats.get('wins', 0)}W/{_s_stats.get('losses', 0)}L ({_s_stats.get('win_rate_pct', 0)}% WR)",
                )

        if abs(_used_m - 100000.0) > 1.0:
            st.caption(
                f"💡 **Margin Scale Note:** Simulated with **₹{_used_m:,.0f}** Single-Trade Margin (`{_used_l}x`) -> **+₹{_tot_net:,.2f}** (`{_tot_roi:+.2f}% ROI`). "
                f"At **₹1,00,000 (`₹1L`)** Single-Trade Margin, this exact same `{_tot_roi:+.2f}% ROI` equals **+₹{_eq_1l_profit:,.2f}**."
            )

        # 1. 1-Slot Shared Portfolio Breakdown Table (All 12 Coins + Exact Total Row)
        st.markdown("##### 1️⃣ 3-Slot Shared Portfolio Breakdown (All 12 Coins — Up to 3 Concurrent Trades Across Portfolio)")
        cs_df = port_out.get("coin_summary_df")
        if cs_df is not None and not cs_df.empty:
            _cs_rows = []
            for _, r in cs_df.iterrows():
                _p_name = str(r.get("pair", ""))
                _tr_c = int(r.get("Trades", 0))
                _w_c = int(r.get("Wins", 0))
                _l_c = int(r.get("Losses", max(0, _tr_c - _w_c)))
                _wr_c = float(r.get("Win_Rate_%", 0.0))
                _np_c = float(r.get("Net_Profit_INR", 0.0))
                _roi_c = float(r.get("ROI_Pct", (_np_c / _used_m * 100.0) if _used_m > 0 else 0.0))
                _av_c = float(r.get("Avg_ROE_Pct", 0.0))
                _np_col = "#10b981" if _np_c > 0 else ("#ef4444" if _np_c < 0 else subtext_color)
                _np_sgn = "+" if _np_c > 0 else ""
                _roi_sgn = "+" if _roi_c > 0 else ""
                _cs_rows.append(
                    f"<tr>"
                    f"<td style='font-weight:800;'>{_p_name}</td>"
                    f"<td>{_tr_c}</td>"
                    f"<td style='color:#10b981;'>{_w_c}</td>"
                    f"<td style='color:#ef4444;'>{_l_c}</td>"
                    f"<td>{_wr_c:.1f}%</td>"
                    f"<td style='color:{_np_col};font-weight:800;'>{_np_sgn}₹{_np_c:,.2f}</td>"
                    f"<td style='color:{_np_col};font-weight:700;'>{_roi_sgn}{_roi_c:.2f}%</td>"
                    f"<td>{_av_c:+.2f}%</td>"
                    f"</tr>"
                )
            _tot_col = "#10b981" if _tot_net >= 0 else "#ef4444"
            _tot_sgn = "+" if _tot_net >= 0 else ""
            _avg_all = float(port_out["trades_df"]["roe_pct"].mean()) if not port_out["trades_df"].empty else 0.0
            _tfoot_html = (
                f"<tfoot><tr>"
                f"<td>TOTAL (ALL {len(cs_df)} COINS)</td>"
                f"<td>{_tot_tr}</td>"
                f"<td style='color:#10b981;'>{_tot_w}</td>"
                f"<td style='color:#ef4444;'>{_tot_l}</td>"
                f"<td>{_tot_wr:.1f}%</td>"
                f"<td style='color:{_tot_col};'>{_tot_sgn}₹{_tot_net:,.2f}</td>"
                f"<td style='color:{_tot_col};'>{_tot_sgn}{_tot_roi:.2f}%</td>"
                f"<td>{_avg_all:+.2f}%</td>"
                f"</tr></tfoot>"
            )
            st.html(
                f"<div class='pro-table-wrap'><table class='pro-table'>"
                f"<thead><tr><th>Futures Pair</th><th>1-Slot Trades</th><th>Wins</th><th>Losses</th>"
                f"<th>Win Rate</th><th>Net Profit (₹)</th><th>Portfolio ROI %</th><th>Avg ROE / Trade</th></tr></thead>"
                f"<tbody>{''.join(_cs_rows)}</tbody>{_tfoot_html}</table></div>"
            )

        # 2. Standalone Per-Coin Backtest Table (Matches Section B of our 30-Day Report)
        st_df = port_out.get("standalone_summary_df")
        if st_df is not None and not st_df.empty:
            with st.expander("📊 View Standalone Per-Coin Backtest (If Each Coin Is Traded Individually Without Sharing the 1-Slot Lock)", expanded=True):
                st.caption(
                    f"Each row below shows that coin's **standalone {bt_dur_label} backtest** (`₹{_used_m:,.0f}` margin @ `{_used_l}x` leverage) "
                    f"when taking all of its own valid setups without waiting on the other 11 coins."
                )
                _st_rows = []
                for _, sr in st_df.iterrows():
                    _sp = str(sr.get("pair", ""))
                    _str = int(sr.get("Trades", 0))
                    _sw = int(sr.get("Wins", 0))
                    _sl = int(sr.get("Losses", 0))
                    _swr = float(sr.get("Win_Rate_%", 0.0))
                    _snp = float(sr.get("Net_Profit_INR", 0.0))
                    _sroi = float(sr.get("ROI_Pct", 0.0))
                    _spf = float(sr.get("Profit_Factor", 0.0))
                    _scol = "#10b981" if _snp >= 0 else "#ef4444"
                    _ssgn = "+" if _snp >= 0 else ""
                    _st_rows.append(
                        f"<tr>"
                        f"<td style='font-weight:800;'>{_sp}</td>"
                        f"<td>{_str}</td>"
                        f"<td style='color:#10b981;'>{_sw}</td>"
                        f"<td style='color:#ef4444;'>{_sl}</td>"
                        f"<td>{_swr:.1f}%</td>"
                        f"<td style='color:{_scol};font-weight:800;'>{_ssgn}₹{_snp:,.2f} ({_ssgn}{_sroi:.2f}%)</td>"
                        f"<td>{_spf:.2f}</td>"
                        f"</tr>"
                    )
                st.html(
                    f"<div class='pro-table-wrap'><table class='pro-table'>"
                    f"<thead><tr><th>Futures Pair</th><th>Standalone Trades</th><th>Wins</th><th>Losses</th>"
                    f"<th>Win Rate</th><th>Standalone Net Profit (₹ & ROI%)</th><th>Profit Factor</th></tr></thead>"
                    f"<tbody>{''.join(_st_rows)}</tbody></table></div>"
                )

        # 3. Individual Portfolio Trades Log (Themed HTML Table)
        with st.expander(f"📜 View Individual 1-Slot Portfolio Trades ({_tot_tr} Trades)"):
            t_df = port_out.get("trades_df")
            if t_df is not None and not t_df.empty:
                _tr_rows = []
                for _idx_t, tr_row in t_df.iterrows():
                    _tp = str(tr_row.get("pair", ""))
                    _td = str(tr_row.get("direction", ""))
                    _tcol = "#10b981" if float(tr_row.get("net_pnl_inr", 0.0)) >= 0 else "#ef4444"
                    _tsgn = "+" if float(tr_row.get("net_pnl_inr", 0.0)) >= 0 else ""
                    _d_badge = "badge-buy" if _td in ("LONG", "BUY") else "badge-sell"
                    _tr_rows.append(
                        f"<tr>"
                        f"<td>{int(_idx_t) + 1}</td>"
                        f"<td>{tr_row.get('entry_time', '')}</td>"
                        f"<td>{tr_row.get('exit_time', '')}</td>"
                        f"<td style='font-weight:800;'>{_tp}</td>"
                        f"<td>{tr_row.get('strategy', '')}</td>"
                        f"<td><span class='{_d_badge}'>{_td}</span></td>"
                        f"<td>{fmt_px(float(tr_row.get('entry_price', 0.0)))}</td>"
                        f"<td>{fmt_px(float(tr_row.get('exit_price', 0.0)))}</td>"
                        f"<td style='color:{_tcol};font-weight:700;'>{float(tr_row.get('roe_pct', 0.0)):+.2f}%</td>"
                        f"<td style='color:{_tcol};font-weight:800;'>{_tsgn}₹{float(tr_row.get('net_pnl_inr', 0.0)):,.2f}</td>"
                        f"<td>{tr_row.get('exit_reason', '')}</td>"
                        f"</tr>"
                    )
                st.html(
                    f"<div class='pro-table-wrap'><table class='pro-table'>"
                    f"<thead><tr><th>#</th><th>Entry Time</th><th>Exit Time</th><th>Pair</th><th>Strategy</th><th>Side</th>"
                    f"<th>Entry</th><th>Exit</th><th>ROE %</th><th>Net PnL (₹)</th><th>Exit Reason</th></tr></thead>"
                    f"<tbody>{''.join(_tr_rows)}</tbody></table></div>"
                )

# ==============================================================================
# SECTION 6: GEMINI AI TRADE ADVISOR & GOOGLE SHEET JOURNAL READER
# ==============================================================================
elif active_section == "🤖 AI Advisor":
    st.markdown("### 🤖 Gemini AI Trade Recommendation Bot & Google Sheet Reader")
    st.caption(
        "Reads all App-executed trades directly from your **`Crypto_Trades_Journal` Google Sheet** (`Live_Trades` & `Closed_Trades`) "
        "plus live CoinDCX Futures positions, Daily Box Levels (`SH`, `RH`, `MID`, `RL`, `SL`), `15m 50/200 EMA` trend structure, and "
        "Daily `50/200 EMA` bias to deliver personalized audits and real-time setup recommendations."
    )

    # 1. Fetch Google Sheet Trades
    sheet_data = get_cached_sheet_trades()
    if sheet_data.get("ok") and int(sheet_data.get("total_logged", 0)) == 0:
        # Auto-seed historical app-executed trades on first load if sheet is empty
        sync_historical_app_trades_to_sheet()
        get_cached_sheet_trades.clear()
        sheet_data = get_cached_sheet_trades()

    sh_col1, sh_col2, sh_col3, sh_col4 = st.columns(4)
    _tot_log = int(sheet_data.get("total_logged", 0))
    _tot_cls = int(sheet_data.get("total_closed", 0))
    _w_cnt = int(sheet_data.get("win_count", 0))
    _l_cnt = int(sheet_data.get("loss_count", 0))
    _wr_sh = round((_w_cnt / _tot_cls) * 100.0, 1) if _tot_cls > 0 else 0.0
    _net_sh = float(sheet_data.get("net_realized_pnl_inr", 0.0))

    sh_col1.metric("📄 Sheet Logged Trades", f"{_tot_log}", delta="Live_Trades Tab")
    sh_col2.metric("✅ Audited Closed Trades", f"{_tot_cls}", delta=f"{_w_cnt}W / {_l_cnt}L ({_wr_sh}% WR)")
    sh_col3.metric(
        "💰 Sheet Realized PnL",
        f"{'+' if _net_sh >= 0 else ''}₹{_net_sh:,.2f}",
        delta="Closed_Trades Tab",
        delta_color="normal" if _net_sh >= 0 else "inverse",
    )
    sh_col4.metric("🪙 Active Terminal Pair", f"{asset_name}/USDT", delta=fmt_px(live_price))

    btn_sc1, btn_sc2, btn_sc3 = st.columns([1.2, 1.5, 2.3])
    if btn_sc1.button("🔄 Refresh Google Sheet", use_container_width=True):
        get_cached_sheet_trades.clear()
        st.rerun()
    if btn_sc2.button("📥 Sync App Trades to Sheet", use_container_width=True):
        ok_sync, msg_sync = sync_historical_app_trades_to_sheet()
        get_cached_sheet_trades.clear()
        if ok_sync:
            st.success(msg_sync)
        else:
            st.error(msg_sync)
        st.rerun()
    with btn_sc3:
        if sheet_data.get("ok"):
            st.success(f"🟢 Connected to Google Sheet **`{sheet_data.get('sheet_name', 'Crypto_Trades_Journal')}`**")
        else:
            st.error(f"🔴 Sheet Read Error: {sheet_data.get('error')}")

    with st.expander(f"📋 View All Trades Read from Google Sheet (`Crypto_Trades_Journal` — {_tot_log} Logged, {_tot_cls} Closed)", expanded=False):
        live_list = sheet_data.get("live_trades", [])
        closed_list = sheet_data.get("closed_trades", [])
        if live_list:
            st.markdown("#### 1. `Live_Trades` Worksheet (Executed App Orders & Signals)")
            _lt_rows = []
            for idx_lt, r_lt in enumerate(reversed(live_list), 1):
                _st_txt = str(r_lt.get("Status", ""))
                _st_col = "#10b981" if "WIN" in _st_txt.upper() else ("#ef4444" if "LOSS" in _st_txt.upper() else "#3b82f6")
                _dir_lt = str(r_lt.get("Direction", ""))
                _b_cls = "badge-buy" if _dir_lt in ("LONG", "BUY") else "badge-sell"
                _lt_rows.append(
                    f"<tr>"
                    f"<td>{idx_lt}</td>"
                    f"<td>{r_lt.get('Timestamp (IST)', '')}</td>"
                    f"<td style='font-weight:800;'>{r_lt.get('Pair', '')}</td>"
                    f"<td><span class='{_b_cls}'>{_dir_lt}</span></td>"
                    f"<td>${r_lt.get('Entry ($)', '')}</td>"
                    f"<td>${r_lt.get('TP1 Mid ($)', '')}</td>"
                    f"<td>${r_lt.get('TP2 Target ($)', '')}</td>"
                    f"<td>${r_lt.get('Stop Loss ($)', '')}</td>"
                    f"<td>₹{r_lt.get('Margin (INR)', '')} ({r_lt.get('Leverage', '')})</td>"
                    f"<td style='color:{_st_col};font-weight:800;'>{_st_txt}</td>"
                    f"<td>{r_lt.get('Trigger Reason', '')}</td>"
                    f"</tr>"
                )
            st.html(
                f"<div class='pro-table-wrap'><table class='pro-table'>"
                f"<thead><tr><th>#</th><th>Timestamp (IST)</th><th>Pair</th><th>Side</th><th>Entry ($)</th>"
                f"<th>TP1 ($)</th><th>TP2 ($)</th><th>SL ($)</th><th>Margin (Lev)</th><th>Status / Outcome</th><th>Trigger / Audit Notes</th></tr></thead>"
                f"<tbody>{''.join(_lt_rows)}</tbody></table></div>"
            )
        if closed_list:
            st.markdown("#### 2. `Closed_Trades` Worksheet (Realized PnL Ledger)")
            _ct_rows = []
            for idx_ct, r_ct in enumerate(reversed(closed_list), 1):
                _pnl_raw = str(r_ct.get("Net PnL (INR)", "0")).replace(",", "").replace("₹", "").replace("Rs.", "").strip()
                try:
                    _pnl_f = float(_pnl_raw)
                except Exception:
                    _pnl_f = 0.0
                _p_col = "#10b981" if _pnl_f >= 0 else "#ef4444"
                _p_sgn = "+" if _pnl_f >= 0 else ""
                _dir_ct = str(r_ct.get("Direction", ""))
                _b_cls = "badge-buy" if _dir_ct in ("LONG", "BUY") else "badge-sell"
                _ct_rows.append(
                    f"<tr>"
                    f"<td>{idx_ct}</td>"
                    f"<td>{r_ct.get('Exit Time', '')}</td>"
                    f"<td style='font-weight:800;'>{r_ct.get('Pair', '')}</td>"
                    f"<td><span class='{_b_cls}'>{_dir_ct}</span></td>"
                    f"<td>${r_ct.get('Entry', '')}</td>"
                    f"<td>${r_ct.get('Exit', '')}</td>"
                    f"<td>${r_ct.get('Stop Loss', '')}</td>"
                    f"<td style='color:{_p_col};font-weight:800;'>{_p_sgn}₹{_pnl_f:,.2f}</td>"
                    f"<td>{r_ct.get('Exit Reason', '')}</td>"
                    f"</tr>"
                )
            st.html(
                f"<div class='pro-table-wrap'><table class='pro-table'>"
                f"<thead><tr><th>#</th><th>Exit Time</th><th>Pair</th><th>Side</th><th>Entry ($)</th>"
                f"<th>Exit ($)</th><th>SL ($)</th><th>Net PnL (₹)</th><th>Outcome & Diagnostic</th></tr></thead>"
                f"<tbody>{''.join(_ct_rows)}</tbody></table></div>"
            )
        staging_list = sheet_data.get("staging_trades", [])
        if staging_list:
            _stg_tot = int(sheet_data.get("staging_total_logged", len(staging_list)))
            _stg_cls = int(sheet_data.get("staging_total_closed", 0))
            _stg_w = int(sheet_data.get("staging_win_count", 0))
            _stg_l = int(sheet_data.get("staging_loss_count", 0))
            _stg_wr = round((_stg_w / _stg_cls) * 100.0, 1) if _stg_cls > 0 else 0.0
            _stg_net = float(sheet_data.get("staging_net_realized_pnl_inr", 0.0))
            st.markdown("#### 3. `Staging_Trades` Worksheet (Staging Live-Market Paper Trading Ledger)")
            st.caption(
                f"Logged: **{_stg_tot}** | Closed: **{_stg_cls}** ({_stg_w}W / {_stg_l}L • **{_stg_wr}% WR**) | "
                f"Net Realized PnL: **{'+' if _stg_net >= 0 else ''}₹{_stg_net:,.2f}**"
            )
            _st_rows = []
            for idx_st, r_st in enumerate(reversed(staging_list), 1):
                _sp_raw = str(r_st.get("Net PnL (INR)", "")).replace(",", "").replace("₹", "").replace("Rs.", "").strip()
                try:
                    _sp_f = float(_sp_raw) if _sp_raw else None
                except Exception:
                    _sp_f = None
                _st_status = str(r_st.get("Status", ""))
                _sp_col = ("#10b981" if _sp_f >= 0 else "#ef4444") if _sp_f is not None else ("#f59e0b" if "ORPHAN" in _st_status.upper() else "#3b82f6")
                _sp_txt = (f"{'+' if _sp_f >= 0 else ''}₹{_sp_f:,.2f}") if _sp_f is not None else ("Orphaned" if "ORPHAN" in _st_status.upper() else "Open")
                _roe_raw = str(r_st.get("ROE (%)", "")).strip()
                _roe_txt = f"{_roe_raw}%" if _roe_raw else "—"
                _w_after = str(r_st.get("Paper Wallet After (INR)", "")).strip()
                _w_txt = f"₹{_w_after}" if _w_after else "—"
                _dir_st = str(r_st.get("Direction", ""))
                _b_cls = "badge-buy" if _dir_st in ("LONG", "BUY") else "badge-sell"
                _st_rows.append(
                    f"<tr>"
                    f"<td>{idx_st}</td>"
                    f"<td>{r_st.get('Timestamp (IST)', '')}</td>"
                    f"<td style='font-weight:800;'>{r_st.get('Pair', '')}</td>"
                    f"<td><span class='{_b_cls}'>{_dir_st}</span></td>"
                    f"<td>{r_st.get('Strategy', '')}</td>"
                    f"<td>${r_st.get('Entry ($)', '')}</td>"
                    f"<td>{('$' + str(r_st.get('Exit Price ($)', ''))) if r_st.get('Exit Price ($)') else '—'}</td>"
                    f"<td>₹{r_st.get('Margin (INR)', '')} ({r_st.get('Leverage', '')})</td>"
                    f"<td>{_roe_txt}</td>"
                    f"<td style='color:{_sp_col};font-weight:800;'>{_sp_txt}</td>"
                    f"<td>{_w_txt}</td>"
                    f"<td>{_st_status}</td>"
                    f"<td>{r_st.get('Exit Reason', '') or r_st.get('Trigger Reason', '')}</td>"
                    f"</tr>"
                )
            st.html(
                f"<div class='pro-table-wrap'><table class='pro-table'>"
                f"<thead><tr><th>#</th><th>Entry Time (IST)</th><th>Pair</th><th>Side</th><th>Strategy</th><th>Entry ($)</th>"
                f"<th>Exit ($)</th><th>Margin (Lev)</th><th>ROE</th><th>Net PnL (₹)</th><th>Wallet After</th><th>Status</th><th>Exit / Trigger Notes</th></tr></thead>"
                f"<tbody>{''.join(_st_rows)}</tbody></table></div>"
            )

    st.markdown("---")

    # 2. Gemini Model & API Key Configuration Bar
    if gemini_advisor is None:
        st.error("Gemini Advisor module (`gemini_advisor.py` / `google-genai`) could not be loaded.")
    else:
        @st.cache_data(ttl=21600, show_spinner=False)
        def _load_user_google_avatar():
            """Dynamically loads the user's Google profile picture (circular 128x128 PNG bytes, cached 6h)."""
            try:
                import io as _io
                import requests as _req
                photo_url = sheets_logger.fetch_sheet_owner_photo_url()
                if not photo_url:
                    return "👤"
                r = _req.get(photo_url, timeout=6)
                if r.status_code == 200 and r.content and len(r.content) > 200:
                    try:
                        from PIL import Image, ImageDraw
                        im = Image.open(_io.BytesIO(r.content)).convert("RGBA")
                        side = min(im.size)
                        left = (im.width - side) // 2
                        top = (im.height - side) // 2
                        im = im.crop((left, top, left + side, top + side)).resize((128, 128), Image.Resampling.LANCZOS)
                        mask_big = Image.new("L", (512, 512), 0)
                        ImageDraw.Draw(mask_big).ellipse((2, 2, 510, 510), fill=255)
                        im.putalpha(mask_big.resize((128, 128), Image.Resampling.LANCZOS))
                        buf = _io.BytesIO()
                        im.save(buf, format="PNG", optimize=True)
                        return buf.getvalue()
                    except Exception:
                        return r.content
                return photo_url
            except Exception:
                return "👤"

        @st.cache_data(ttl=86400, show_spinner=False)
        def _load_ai_advisor_avatar():
            """Loads the custom high-tech glowing cybernetic AI Advisor avatar PNG."""
            p = os.path.join(CURRENT_DIR, "assets", "ai_advisor_avatar.png")
            if os.path.isfile(p):
                try:
                    with open(p, "rb") as _f:
                        return _f.read()
                except Exception:
                    return p
            return "⚡"

        def _scroll_ai_chat_into_view(mode: str = "latest_answer", nonce: int = 0) -> None:
            """Smoothly moves the AI Advisor chat window UP into the viewport and focuses the newest turn."""
            try:
                import streamlit.components.v1 as _st_components
                _st_components.html(
                    f"""
                    <script>
                    (function() {{
                        const mode = "{mode}";
                        const nonce = {int(nonce)};
                        function doScroll() {{
                            try {{
                                const doc = window.parent.document;
                                const shell = doc.querySelector('.st-key-ai_advisor_chat_shell');
                                const bottomAnchor = doc.getElementById('ai-chat-bottom-anchor');
                                const latestAnswer = doc.getElementById('ai-chat-latest-answer');
                                if (shell) {{
                                    shell.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
                                }} else if (bottomAnchor) {{
                                    bottomAnchor.scrollIntoView({{ behavior: 'smooth', block: 'end' }});
                                }}
                                const target = (mode === 'latest_answer' && latestAnswer) ? latestAnswer : bottomAnchor;
                                if (target) {{
                                    let scroller = target.parentElement;
                                    while (scroller && scroller !== doc.body) {{
                                        const cs = window.parent.getComputedStyle(scroller);
                                        if ((cs.overflowY === 'auto' || cs.overflowY === 'scroll') && scroller.scrollHeight > scroller.clientHeight + 8) {{
                                            if (mode === 'latest_answer' && latestAnswer) {{
                                                const topRel = latestAnswer.getBoundingClientRect().top - scroller.getBoundingClientRect().top + scroller.scrollTop - 12;
                                                scroller.scrollTo({{ top: Math.max(0, topRel), behavior: 'smooth' }});
                                            }} else {{
                                                scroller.scrollTo({{ top: scroller.scrollHeight, behavior: 'smooth' }});
                                            }}
                                            break;
                                        }}
                                        scroller = scroller.parentElement;
                                    }}
                                }}
                            }} catch (e) {{}}
                        }}
                        setTimeout(doScroll, 60);
                        setTimeout(doScroll, 280);
                    }})();
                    </script>
                    """,
                    height=0,
                    width=0,
                )
            except Exception:
                pass

        user_avatar = _load_user_google_avatar()
        ai_avatar = _load_ai_advisor_avatar()

        current_gem_key = gemini_advisor.get_gemini_api_key()
        entered_gem_key = ""
        # Warm Vertex AI model probe in the background so the first prompt responds in ~4-6s
        gemini_advisor.trigger_vertex_model_probe_bg(api_key=current_gem_key)
        selector_opts, disc_info = gemini_advisor.get_selector_model_options(api_key=current_gem_key)
        cfg_c1, cfg_c_ref, cfg_c2 = st.columns([2.2, 0.55, 2.0])
        with cfg_c1:
            model_options = [m[0] for m in selector_opts]
            model_labels = {m[0]: m[1] for m in selector_opts}
            if st.session_state.get("gemini_model_selector") not in model_options:
                st.session_state["gemini_model_selector"] = "auto"
            selected_gemini_model = st.selectbox(
                "🧠 Gemini Model (Auto-Discovers Latest on Your Subscription)",
                options=model_options,
                index=0,
                format_func=lambda m: model_labels.get(m, m),
                key="gemini_model_selector",
            )
        with cfg_c_ref:
            st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
            if st.button("🔄 Models", key="btn_refresh_gemini_models", help="Re-discover latest models unlocked on your Gemini subscription", use_container_width=True):
                gemini_advisor.discover_available_gemini_models(api_key=current_gem_key, force_refresh=True)
                gemini_advisor.trigger_vertex_model_probe_bg(api_key=current_gem_key, force=True)
                st.rerun()
        with cfg_c2:
            st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
            _has_v_adc, _v_proj_ui = gemini_advisor.has_vertex_adc_credentials()
            if _has_v_adc:
                _v_top_lbl = gemini_advisor._VERTEX_WORKING_MODEL_CACHE.get("model") or disc_info.get("top_model") or "gemini-4-hydrogen"
                st.success(
                    f"🟢 **Vertex AI Live (Cloud / AI Ultra Credits)** — Connected via Streamlit Server Secrets "
                    f"(`{_v_proj_ui}`) • Auto-Latest: **`{_v_top_lbl}`**"
                )
            elif current_gem_key and disc_info.get("ok"):
                st.success(
                    f"🟢 **Gemini LLM Live** — Connected via Streamlit Server Secrets • "
                    f"Auto-Latest: **`{disc_info.get('top_model')}`** (`{len(disc_info.get('model_ids') or [])}` models unlocked)"
                )
            elif current_gem_key and disc_info.get("error"):
                st.warning(
                    f"⚠️ **Connected via Streamlit Server Secrets (`GEMINI_API_KEY`) — Key Check Notice:** "
                    f"`{str(disc_info.get('error'))[:120]}` *(using Live Quant fallback until resolved)*"
                )
            else:
                st.info(
                    "🟡 **Connected via Streamlit Server Secrets (`gen-lang-client-0777980903`)** — "
                    "Intent-Routed **Live Quant + Sheet Engine** active "
                    "*(add `VERTEX_ADC_JSON` or `GEMINI_API_KEY` to Streamlit Secrets to unlock live Gemini 4 Argon / Carbon / Hydrogen)*"
                )

        # Initialize Chat History in Session State
        if "gemini_chat_messages" not in st.session_state:
            st.session_state.gemini_chat_messages = [
                {
                    "role": "assistant",
                    "content": (
                        f"👋 **Hello! I am connected to your `Crypto_Trades_Journal` Google Sheet** "
                        f"(`{_tot_log}` logged trades, `{_tot_cls}` audited closed trades: `{_w_cnt}W / {_l_cnt}L`) "
                        f"and live CoinDCX Futures data for **`{asset_name}/USDT`** (`{fmt_px(live_price)}`).\n\n"
                        f"Click any quick action below or type a prompt to get trade audits, risk checks, and high-probability setup recommendations!"
                    ),
                    "model": "system",
                }
            ]
        if "gemini_last_interaction_id" not in st.session_state:
            st.session_state.gemini_last_interaction_id = None

        # 3. Quick-Action Recommendation Prompts
        st.markdown("##### ⚡ 1-Click AI Trade Recommendations & Sheet Audits")
        qa_c1, qa_c2, qa_c3, qa_c4, qa_c5 = st.columns([1.25, 1.25, 1.25, 1.25, 0.7])
        quick_prompt = None
        if qa_c1.button("📊 Audit All Sheet Trades", use_container_width=True):
            quick_prompt = (
                "Audit all of my App-executed trades from the Crypto_Trades_Journal Google Sheet (`Live_Trades` and `Closed_Trades`). "
                "Break down: (1) Why my winning trades (`B-INJ_USDT LONG` and `B-FET_USDT LONG`) succeeded, "
                "(2) The exact root causes of the losing trades (`B-SOL_USDT`, `B-ETH_USDT`, `B-AVAX_USDT`, `B-RENDER_USDT`, `B-FET_USDT`), "
                "and (3) Concrete checklist rules I should follow today so I only take A+ setups."
            )
        if qa_c2.button(f"🎯 Best Setup on {asset_name} Now", use_container_width=True):
            quick_prompt = (
                f"Analyze `{selected_pair}` right now using its live price, Daily Box Levels (`SH`, `RH`, `MID`, `RL`, `SL`), "
                f"`15m 50/200 EMA` pullback levels, active signal status, and our historical Google Sheet trades. Should I enter `LONG`, `SHORT`, or `WAIT`? "
                f"Give exact Maker Limit Entry (100% slot), TP1 (50% book), TP2 (50% structural runner / RL / RH), and Stop Loss (Box SH/SL or 15m 200 EMA) levels."
            )
        if qa_c3.button("🛡️ Review Open Position Risk", use_container_width=True):
            quick_prompt = (
                "Check my currently open CoinDCX Futures positions and 3-Slot Portfolio Trade Locks. "
                "Evaluate my current unrealized PnL, distance to TP1/TP2/SL, and recommend whether I should hold, "
                "ratchet my Stop Loss, or close the trade based on lessons from our Google Sheet journal."
            )
        if qa_c4.button("🏆 Top Coins to Trade Today", use_container_width=True):
            quick_prompt = (
                "Based on our Google Sheet trade history (`Crypto_Trades_Journal`) and our Combo 10x Strategy (`Box Theory Sweep` + `15m 50/200 EMA Pullback`), "
                "which coins have performed best for us, which coins/conditions caused drawdowns, and what is the optimal single-trade margin "
                "and execution gameplan for today's sessions?"
            )
        if qa_c5.button("🗑️ Clear Chat", use_container_width=True):
            st.session_state.gemini_chat_messages = st.session_state.gemini_chat_messages[:1]
            st.session_state.gemini_last_interaction_id = None
            st.rerun()

        # 4. Dedicated Scrollable Chat Window (moves UP into view automatically when AI responds!)
        with st.container(key="ai_advisor_chat_shell"):
            chat_box = st.container(height=540, border=True)

        # Chat Input box pinned right underneath the chat window
        typed_prompt = st.chat_input(
            f"Ask Gemini about your Google Sheet trades, {asset_name}/USDT levels, or what trade to take next..."
        )
        active_prompt = quick_prompt or typed_prompt

        with chat_box:
            msgs_existing = st.session_state.gemini_chat_messages
            last_asst_idx = max((i for i, m in enumerate(msgs_existing) if m.get("role") == "assistant"), default=-1)
            for idx_m, msg in enumerate(msgs_existing):
                _role = msg.get("role", "assistant")
                _av = user_avatar if _role == "user" else ai_avatar
                if (not active_prompt) and idx_m == last_asst_idx and idx_m > 0:
                    st.markdown('<div id="ai-chat-latest-answer"></div>', unsafe_allow_html=True)
                with st.chat_message(_role, avatar=_av):
                    if msg.get("model") and msg.get("model") != "system":
                        st.caption(f"🧠 Model: `{msg['model']}` • 📊 Grounded on `Crypto_Trades_Journal` + Live CoinDCX Feed")
                    st.markdown(msg.get("content", ""))

            if active_prompt:
                active_key = (entered_gem_key or current_gem_key or "").strip()
                if active_key and active_key != current_gem_key:
                    gemini_advisor.save_gemini_api_key(active_key)

                st.session_state.gemini_chat_messages.append({"role": "user", "content": active_prompt})
                with st.chat_message("user", avatar=user_avatar):
                    st.markdown(active_prompt)

                # Immediately bring the chat window UP into view while the AI is thinking
                _scroll_nonce = int(st.session_state.get("_ai_scroll_nonce", 0)) + 1
                st.session_state["_ai_scroll_nonce"] = _scroll_nonce
                st.markdown('<div id="ai-chat-latest-answer"></div>', unsafe_allow_html=True)

                with st.chat_message("assistant", avatar=ai_avatar):
                    _scroll_ai_chat_into_view(mode="bottom", nonce=_scroll_nonce)
                    try:
                        with st.spinner(f"⚡ Consulting `{selected_gemini_model}` with live `Crypto_Trades_Journal` Sheet + `{selected_pair}` market data..."):
                            live_mkt_ctx = gemini_advisor.build_live_market_context(selected_pair=selected_pair)
                            resp = gemini_advisor.ask_gemini_trade_advisor(
                                user_prompt=active_prompt,
                                preferred_model=selected_gemini_model,
                                previous_interaction_id=st.session_state.get("gemini_last_interaction_id"),
                                sheet_markdown_context=sheet_data.get("markdown_summary", ""),
                                market_context=live_mkt_ctx,
                                api_key=active_key,
                                selected_pair=selected_pair,
                                prefer_vertex=True,
                            )
                    except Exception as _ai_exc:
                        resp = {"ok": False, "error": f"AI Advisor runtime error: {str(_ai_exc)[:200]}"}

                    if resp.get("ok"):
                        used_m = resp.get("model_used") or selected_gemini_model
                        fb_note = str(resp.get("fallback_reason") or "").strip()
                        st.session_state.gemini_last_interaction_id = resp.get("interaction_id")
                        cap_txt = f"🧠 Model: `{used_m}` • 📊 Grounded on `Crypto_Trades_Journal` + Live CoinDCX Feed"
                        if (_has_v_adc or active_key) and not resp.get("llm_used") and fb_note:
                            cap_txt += f" • ⚠️ Gemini API fallback: `{fb_note[:140]}`"
                        st.caption(cap_txt)
                        st.markdown(resp.get("text", ""))
                        st.session_state.gemini_chat_messages.append({
                            "role": "assistant",
                            "content": resp.get("text", ""),
                            "model": used_m,
                        })
                    else:
                        err_msg = f"⚠️ **{resp.get('error', 'Failed to generate recommendation.')}**"
                        st.error(err_msg)
                        st.session_state.gemini_chat_messages.append({
                            "role": "assistant",
                            "content": err_msg,
                            "model": "error",
                        })

            st.markdown('<div id="ai-chat-bottom-anchor"></div>', unsafe_allow_html=True)

        # Scroll chat window smoothly UP to the new AI answer once rendered
        if active_prompt:
            _scroll_nonce_done = int(st.session_state.get("_ai_scroll_nonce", 0)) + 1
            st.session_state["_ai_scroll_nonce"] = _scroll_nonce_done
            _scroll_ai_chat_into_view(mode="latest_answer", nonce=_scroll_nonce_done)

# Auto-refresh UI at most ONCE at the very end of the page ONLY when transitioning from cold/unverified to Live Synced
if (not wallet_data.get("is_live_api") or not coindcx_engine._PERSIST.get("session_verified")) and not st.session_state.get("_cold_wallet_synced_once"):
    @st.fragment(run_every="4s")
    def _auto_sync_cold_wallet_fragment():
        cur_bal = coindcx_engine._WALLET_BALANCE_CACHE.get("data")
        if isinstance(cur_bal, dict) and cur_bal.get("is_live_api") and coindcx_engine._PERSIST.get("session_verified"):
            st.session_state["_cold_wallet_synced_once"] = True
            st.rerun()
        else:
            coindcx_engine._trigger_bg_wallet_refresh()
            coindcx_engine._trigger_bg_positions_refresh()

    _auto_sync_cold_wallet_fragment()
