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
    st.error(f"Backend Engine Initialization Error: {_mod_err}", icon=":material/error:")
    st.code(traceback.format_exc())
    st.stop()

try:
    import strategies as strategy_registry
    _reload_if_updated(strategy_registry)
except Exception as _strat_err:
    st.error(f"Strategy Registry Initialization Error: {_strat_err}", icon=":material/error:")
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

import ui_icons
_reload_if_updated(ui_icons)

_FAVICON_PATH = os.path.join(CURRENT_DIR, "assets", "favicon_bull_bear.png")
_PAGE_ICON = _FAVICON_PATH if os.path.isfile(_FAVICON_PATH) else ":material/candlestick_chart:"
if os.path.isfile(_FAVICON_PATH):
    try:
        from PIL import Image as _PILImage
        _PAGE_ICON = _PILImage.open(_FAVICON_PATH)
    except Exception:
        _PAGE_ICON = _FAVICON_PATH

st.set_page_config(
    page_title="Crypto Trade Pro Terminal",
    page_icon=_PAGE_ICON,
    layout="wide",
    initial_sidebar_state="collapsed"
)

def _inject_browser_favicon():
    """Updates the real top-level browser tab favicon (including Safari apple-touch-icon
    and removing Streamlit Cloud's default crown mask-icon) on both localhost and *.streamlit.app."""
    try:
        import streamlit.components.v1 as _st_comp_fav
        _st_comp_fav.html(
            """<script>(function(){try{var pLoc=window.parent.location;var base=(pLoc.pathname||'').indexOf('/~/+')===0?'/~/+':'';var url=pLoc.origin+base+'/app/static/favicon_bull_bear.png?v=bb3';var apply=function(doc){if(!doc||!doc.head)return;doc.querySelectorAll("link[rel*='icon']").forEach(function(el){el.remove();});[{id:'favicon',rel:'icon'},{id:'alternate-favicon',rel:'shortcut icon'},{id:'apple-touch-favicon',rel:'apple-touch-icon'}].forEach(function(spec){var l=doc.createElement('link');l.id=spec.id;l.rel=spec.rel;l.type='image/png';l.sizes='128x128';l.href=url;doc.head.appendChild(l);});};var run=function(){try{apply(window.top.document);}catch(e){}try{if(window.parent!==window.top)apply(window.parent.document);}catch(e){}};run();setTimeout(run,800);setTimeout(run,2200);}catch(e){}})();</script>""",
            height=0,
            width=0,
        )
    except Exception:
        pass

IST = pytz.timezone("Asia/Kolkata")

def _safe_scan_and_alert(pairs, margin_inr, leverage, usd_inr, send=True, strategy_ids=None, autotrade=False, allow_execution=True):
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
            allow_execution=allow_execution,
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
                allow_execution=allow_execution,
            )
        except TypeError:
            return signal_monitor.scan_and_alert(
                pairs, margin_inr, leverage, usd_inr, send=send, strategy_ids=strategy_ids
            )

# ----------------- 24/7 BACKGROUND SIGNAL MONITOR DAEMON (STARTS BEFORE PIN GATE) -----------------
_DAEMON_VERSION = 50
sys.__dict__["_active_daemon_version"] = _DAEMON_VERSION


def _spawn_background_monitor_thread(daemon_version: int) -> threading.Thread:
    """Spawns one named CryptoTradeAssistantDaemon_v{N} worker thread."""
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
                _gcp_daemon_active = False
                if not _is_exp_worker and not _is_stg_worker and hasattr(coindcx_engine, "is_external_daemon_active"):
                    _gcp_daemon_active, _ = coindcx_engine.is_external_daemon_active(
                        max_age_sec=240.0, deployment="main"
                    )
                if not _is_exp_worker and not _is_stg_worker:
                    if not coindcx_engine._PERSIST.get("session_verified") or (time.time() - float(coindcx_engine._WALLET_BALANCE_CACHE.get("ts", 0.0))) > 25.0:
                        coindcx_engine._fetch_coindcx_futures_balance_sync()
                    if (time.time() - float(coindcx_engine._ACTIVE_POSITIONS_CACHE.get("ts", 0.0))) > 25.0:
                        coindcx_engine._fetch_coindcx_active_positions_sync()
                    if not _gcp_daemon_active:
                        coindcx_engine._trigger_bg_sheet_account_publish()
                        # One-time per-commit live CoinDCX order + auto-cancel canary when Streamlit Cloud `main` leads
                        _cur_sha_w = coindcx_engine.get_git_commit_sha(short=True) or f"v{daemon_version}"
                        if (
                            coindcx_engine._PERSIST.get("session_verified")
                            and not coindcx_engine._PERSIST.get("using_sheet_bridge")
                            and coindcx_engine._PERSIST.get("streamlit_canary_sha") != _cur_sha_w
                        ):
                            coindcx_engine._PERSIST["streamlit_canary_sha"] = _cur_sha_w
                            _st_can = coindcx_engine.run_live_order_canary_test(commit_sha=_cur_sha_w)
                            if _st_can.get("ok") or not _st_can.get("skipped"):
                                coindcx_engine.publish_external_daemon_heartbeat(
                                    wallet_data=coindcx_engine._WALLET_BALANCE_CACHE.get("data"),
                                    positions_data=coindcx_engine._ACTIVE_POSITIONS_CACHE.get("data"),
                                    host="streamlit_main",
                                    deployment="main",
                                    autotrade_enabled=bool(coindcx_engine.get_autotrade_config().get("enabled", False)),
                                    watch_pairs=list(strategy_registry.mtf_allowed_autotrade_pairs()),
                                    status="running_failover",
                                    commit_sha=_cur_sha_w,
                                    last_canary=_st_can,
                                    direct_auth_ok=True,
                                )
                if signal_monitor and not _is_exp_worker:
                    if _gcp_daemon_active:
                        # External 24/7 GCP VM daemon is active and leading AutoTrade on main;
                        # keep Streamlit in warm standby so we never double-execute orders or emails,
                        # and clear any stale local UI locks once Sheet + CoinDCX both confirm flat.
                        try:
                            if hasattr(coindcx_engine, "reconcile_local_locks_from_sheet_if_flat"):
                                coindcx_engine.reconcile_local_locks_from_sheet_if_flat(deployment_id="main")
                        except Exception as _rec_err:
                            print(f"[Lock Reconcile Error]: {_rec_err}")
                        time.sleep(60)
                        continue
                    if _is_stg_worker:
                        coindcx_engine.migrate_staging_row2_fresh_start_if_needed()
                        coindcx_engine.migrate_staging_3lakh_3slot_10x_if_needed()
                        coindcx_engine.rebalance_staging_paper_wallet_if_due()
                    else:
                        coindcx_engine.migrate_main_row2_1coin_5x_if_needed()
                        coindcx_engine.migrate_main_box_fixed_rr_if_needed()
                    coindcx_engine.migrate_recommended_autotrade_v3_if_needed()
                    coindcx_engine.migrate_mtf_ema50_v2_if_needed()
                    coindcx_engine.migrate_v37_clean_ui_if_needed()
                    coindcx_engine.migrate_v39_box_auto_rules_if_needed()
                    coindcx_engine.migrate_v40_box_hardening_if_needed()
                    coindcx_engine.migrate_v41_mtf_auto_v40_manual_if_needed()
                    coindcx_engine.migrate_v42_v1a_rule_ab_if_needed()
                    coindcx_engine.migrate_v43_dual_autotrade_if_needed()
                    coindcx_engine.migrate_v46_parity_and_upgrades_if_needed()
                    coindcx_engine.migrate_v47_active_manager_and_capital_opt2_if_needed()
                    coindcx_engine.migrate_v48_leverage_sync_and_live_canary_if_needed()
                    coindcx_engine.migrate_v49_rec_b_sl_reduction_if_needed()
                    coindcx_engine.migrate_v50_b1_1h200_all12_7x_if_needed()
                    auto_cfg = coindcx_engine.get_autotrade_config()
                    _def_lev_w = coindcx_engine.get_effective_default_leverage()
                    rot = coindcx_engine.get_rotational_margin_inr(leverage=_def_lev_w)
                    _fallback_m_w = coindcx_engine.STAGING_DAILY_RESET_WALLET_INR if _is_stg_worker else coindcx_engine.DEFAULT_WALLET_INR
                    m_inr = float(auto_cfg.get("single_trade_margin_inr") or rot.get("margin_inr", _fallback_m_w))
                    lev = int(auto_cfg.get("leverage") or _def_lev_w)
                    u_inr = float(coindcx_engine.get_coindcx_live_usdt_inr_rate())
                    _auto_mode_w = strategy_registry.UI_AUTOTRADE_MODE
                    _box_auto_w = bool(auto_cfg.get("box_autotrade_enabled", False))
                    watch_pairs = (
                        list(strategy_registry.mtf_allowed_autotrade_pairs())
                        if (_auto_mode_w == "mtf_ema50_1d_4h_1h" and not _box_auto_w)
                        else coindcx_engine.get_high_volatility_watchlist(top_n=12)
                    )
                    _auto_flag = (
                        bool(auto_cfg.get("paper_autotrade_enabled", True))
                        if _is_stg_worker
                        else bool(auto_cfg.get("enabled", False))
                    )
                    _send_flag = bool(auto_cfg.get("email_alerts_enabled", False if _is_stg_worker else True))
                    _strat_ids_w = list(strategy_registry.autotrade_mode_strategy_ids(_auto_mode_w))
                    if _auto_mode_w == "mtf_ema50_1d_4h_1h" and _box_auto_w and "box_theory" not in _strat_ids_w:
                        _strat_ids_w.append("box_theory")
                    _safe_scan_and_alert(
                        pairs=watch_pairs,
                        margin_inr=m_inr,
                        leverage=lev,
                        usd_inr=u_inr,
                        send=_send_flag,
                        strategy_ids=_strat_ids_w,
                        autotrade=_auto_flag,
                    )
                    # Scan v23 Box Sweep Manual Trade Signals ONLY when not already scanning box_theory for AutoTrade
                    if (
                        _auto_mode_w != "box_theory"
                        and bool(auto_cfg.get("manual_trade_enabled", False))
                        and hasattr(signal_monitor, "scan_manual_trade_signals")
                    ):
                        _manual_watch = coindcx_engine.get_high_volatility_watchlist(top_n=12)
                        signal_monitor.scan_manual_trade_signals(
                            pairs=_manual_watch,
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
    return th


@st.cache_resource
def _ensure_background_monitor(daemon_version: int = _DAEMON_VERSION):
    """Starts the 24/7 background monitor daemon once per version and returns its thread registry
    so the watchdog below can verify `th.is_alive()` on every rerun and auto-respawn if needed."""
    return {
        "version": daemon_version,
        "thread": _spawn_background_monitor_thread(daemon_version),
        "lock": threading.Lock(),
    }


def _ensure_background_monitor_alive(daemon_version: int = _DAEMON_VERSION):
    """Watchdog: checks `th.is_alive()` on every rerun and respawns the daemon thread if it ever died."""
    reg = _ensure_background_monitor(daemon_version)
    if isinstance(reg, dict):
        th = reg.get("thread")
        if th is None or not th.is_alive():
            lk = reg.get("lock")
            if lk is not None:
                with lk:
                    if reg.get("thread") is None or not reg["thread"].is_alive():
                        reg["thread"] = _spawn_background_monitor_thread(daemon_version)
            else:
                reg["thread"] = _spawn_background_monitor_thread(daemon_version)
    return reg


_ensure_background_monitor_alive(_DAEMON_VERSION)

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
    # Keep non-blocking background cache warm without exposing API/slot status on the lock screen (Main live only)
    if not coindcx_engine.is_staging_environment() and not coindcx_engine.is_experiment_environment():
        try:
            fetch_coindcx_futures_balance(force_refresh=False)
            fetch_coindcx_active_positions(force_refresh=False)
        except Exception:
            pass

    _pin_bg_uri = ui_icons.load_bg_data_uri(is_light=False, compact=False)
    _pin_bg_compact_uri = ui_icons.load_bg_data_uri(is_light=False, compact=True) or _pin_bg_uri
    _pin_fav_uri = ui_icons.load_favicon_data_uri()
    _pin_emblem_html = (
        f'<img src="{_pin_fav_uri}" width="44" height="44" alt="" style="width:44px;height:44px;border-radius:50%;flex-shrink:0;box-shadow:0 0 18px rgba(16,185,129,0.35),0 0 18px rgba(239,68,68,0.30);" />'
        if _pin_fav_uri
        else ui_icons.icon_3d("terminal", size=44, margin_right=0)
    )
    _pin_scrim = "linear-gradient(180deg, rgba(6,11,22,0.58) 0%, rgba(7,12,24,0.56) 50%, rgba(6,11,22,0.72) 100%)"
    _pin_bg_wide_css = (
        f"background-image: {_pin_scrim}, url('{_pin_bg_uri}') !important;"
        if _pin_bg_uri
        else "background-color: #070b14 !important;"
    )
    _pin_bg_compact_css = (
        f"background-image: {_pin_scrim}, url('{_pin_bg_compact_uri}') !important;"
        if _pin_bg_compact_uri
        else "background-color: #070b14 !important;"
    )
    pin_slot = st.empty()
    with pin_slot.container():
        st.html(
            f"""
            <style>
                html, body, .stApp {{
                    background-color: #070b14 !important;
                    color: #f8fafc !important;
                }}
                .stApp::before {{
                    content: "";
                    position: fixed;
                    inset: 0;
                    z-index: 0;
                    pointer-events: none;
                    {_pin_bg_wide_css}
                    background-size: cover !important;
                    background-position: center center !important;
                    background-repeat: no-repeat !important;
                }}
                @media (max-width: 1180px), (max-aspect-ratio: 4/3) {{
                    .stApp::before {{
                        {_pin_bg_compact_css}
                        background-size: cover !important;
                        background-position: center center !important;
                    }}
                }}
                [data-testid="stAppViewContainer"], [data-testid="stMain"] {{
                    position: relative;
                    z-index: 1;
                    background: transparent !important;
                    color: #f8fafc !important;
                }}
                header[data-testid="stHeader"] {{
                    background: transparent !important;
                }}
                [data-testid="stMainBlockContainer"],
                .block-container {{
                    min-height: 100vh !important;
                    display: flex !important;
                    flex-direction: column !important;
                    justify-content: center !important;
                    align-items: center !important;
                    padding-top: 2rem !important;
                    padding-bottom: 2rem !important;
                    max-width: 1040px !important;
                    margin: 0 auto !important;
                }}
                [data-testid="stMainBlockContainer"] > div,
                .block-container > div {{
                    width: 100% !important;
                    flex: 0 0 auto !important;
                    margin-top: auto !important;
                    margin-bottom: auto !important;
                }}
                [data-testid="stMainBlockContainer"] div[data-testid="stVerticalBlock"] {{
                    width: 100% !important;
                    align-items: center !important;
                    justify-content: center !important;
                }}
                div[data-testid="stForm"] {{
                    background: rgba(11, 18, 32, 0.78) !important;
                    backdrop-filter: blur(16px) !important;
                    -webkit-backdrop-filter: blur(16px) !important;
                    border: 1px solid rgba(56, 189, 248, 0.24) !important;
                    border-radius: 16px !important;
                    padding: 22px 22px 18px 22px !important;
                    box-shadow: 0 18px 44px rgba(0, 0, 0, 0.48), inset 0 1px 0 rgba(255, 255, 255, 0.06) !important;
                    max-width: 440px !important;
                    margin: 0 auto !important;
                }}
                .stFormSubmitButton > button,
                button[data-testid="stBaseButton-primaryFormSubmit"] {{
                    background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%) !important;
                    color: #ffffff !important;
                    border: 1px solid #60a5fa !important;
                    border-radius: 9px !important;
                    font-weight: 700 !important;
                }}
                .stFormSubmitButton > button p,
                .stFormSubmitButton > button span {{
                    color: #ffffff !important;
                }}
            </style>
            <div style="width: 100%; max-width: 820px; margin: 0 auto 22px auto; padding: 18px 26px; background: rgba(11, 18, 32, 0.78); backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px); border-radius: 16px; box-shadow: 0 16px 40px rgba(0,0,0,0.48), inset 0 1px 0 rgba(255,255,255,0.08); border: 1px solid rgba(56,189,248,0.26); display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap; box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;">
                <div style="display:flex;align-items:center;gap:14px;min-width:0;">
                    {_pin_emblem_html}
                    <div>
                        <h1 style="margin: 0; color: #f8fafc; font-weight: 800; font-size: 1.45rem; letter-spacing: -0.02em; line-height: 1.15;">Trade Prod Assistant</h1>
                        <p style="color: #94a3b8; font-size: 0.84rem; margin: 3px 0 0 0;">Enter your access PIN below to unlock terminal controls.</p>
                    </div>
                </div>
                <div style="display:inline-flex;align-items:center;gap:7px;background:rgba(56,189,248,0.14);color:#38bdf8;border:1px solid rgba(56,189,248,0.32);font-size:0.74rem;font-weight:700;padding:5px 13px;border-radius:999px;text-transform:uppercase;letter-spacing:0.06em;white-space:nowrap;">
                    {ui_icons.orb_3d("bull", size=8)} 24/7 Daemon Active
                </div>
            </div>
            """
        )
        _inject_browser_favicon()

        with st.form("pin_security_form", clear_on_submit=False):
            entered_pin = st.text_input(
                "Access PIN",
                type="password",
                placeholder="Enter PIN",
                label_visibility="collapsed"
            )
            unlock_clicked = st.form_submit_button("Unlock Terminal", icon=":material/lock_open:", use_container_width=True, type="primary")
            if unlock_clicked:
                if entered_pin.strip() == required_pin:
                    st.session_state.authenticated = True
                    pin_slot.empty()
                    st.rerun()
                else:
                    st.error("Incorrect PIN.", icon=":material/error:")

    st.stop()

check_authentication()

# ----------------- DATA CACHING -----------------
@st.cache_data(ttl=300, show_spinner=False)
def get_cached_box_levels(pair):
    return calculate_daily_box_levels(pair)

@st.cache_data(ttl=8, show_spinner=False)
def get_cached_ticker(pair):
    return fetch_live_ticker(pair)

@st.cache_data(ttl=120, show_spinner=False)
def get_cached_funding(pair):
    return fetch_futures_funding_rate(pair)

def get_cached_balance():
    if coindcx_engine.is_staging_environment():
        return coindcx_engine.get_paper_wallet_snapshot()
    return fetch_coindcx_futures_balance(force_refresh=False)
get_cached_balance.clear = lambda: (
    None
    if (coindcx_engine.is_staging_environment() or coindcx_engine.is_experiment_environment())
    else coindcx_engine._trigger_bg_wallet_refresh()
)

def get_cached_positions():
    if coindcx_engine.is_staging_environment() or coindcx_engine.is_experiment_environment():
        return []
    return fetch_coindcx_active_positions(force_refresh=False)
get_cached_positions.clear = lambda: (
    None
    if (coindcx_engine.is_staging_environment() or coindcx_engine.is_experiment_environment())
    else coindcx_engine._trigger_bg_positions_refresh()
)

@st.cache_data(ttl=10, show_spinner=False)
def _get_cached_open_orders_v(_version: int = 0):
    if coindcx_engine.is_staging_environment() or coindcx_engine.is_experiment_environment():
        return []
    return fetch_coindcx_open_orders()

def get_cached_open_orders():
    _ver = int(coindcx_engine._PERSIST.get("open_orders_version", 0) or 0)
    return _get_cached_open_orders_v(_ver)

def _clear_cached_open_orders():
    coindcx_engine._bump_open_orders_version()
    _get_cached_open_orders_v.clear()

get_cached_open_orders.clear = _clear_cached_open_orders

@st.cache_data(ttl=300, show_spinner=False)
def get_cached_bias(pair):
    return compute_market_bias(pair)

@st.cache_data(ttl=180, show_spinner=False)
def get_cached_market_regime():
    return coindcx_engine.compute_market_regime()

@st.cache_data(ttl=300, show_spinner=False)
def get_cached_strategy_levels(strategy_id, pair):
    return strategy_registry.get_strategy(strategy_id).compute_levels(pair)

@st.cache_data(ttl=45, show_spinner=False)
def get_cached_shifted_box_state(pair: str):
    """Canonical live broken-box / shifted polarity-flip box state for Chart, Execute & Signals."""
    if hasattr(strategy_registry, "get_live_shifted_box_state"):
        return strategy_registry.get_live_shifted_box_state(pair, get_cached_strategy_levels("box_theory", pair))
    return {"upper_box_broken": False, "lower_box_broken": False, "reconfig": None}

@st.cache_data(ttl=45, show_spinner=False)
def get_cached_trigger_diagnostics(pair: str) -> dict:
    """7d trend, Daily Bias, 15m 50/200 cross state, EMA Cross setup stage, SL distance & RSI for the Signals matrix."""
    if hasattr(strategy_registry, "signal_trigger_diagnostics"):
        return strategy_registry.signal_trigger_diagnostics(pair)
    return {"ok": False}

@st.cache_data(ttl=45, show_spinner=False)
def get_cached_strategy_signal(strategy_id, pair, m_inr, lev, u_inr):
    s = strategy_registry.get_strategy(strategy_id)
    lv = get_cached_strategy_levels(strategy_id, pair)
    if strategy_id == "box_theory":
        return s.evaluate_signal(pair, lv, m_inr, lev, u_inr, allow_box_flip=True)
    return s.evaluate_signal(pair, lv, m_inr, lev, u_inr)

@st.cache_data(ttl=45, show_spinner=False)
def _cached_strategy_plan(strategy_id, pair, live_px, m_inr, lev, u_inr):
    s = strategy_registry.get_strategy(strategy_id)
    return s.plan_setups(pair, get_cached_strategy_levels(strategy_id, pair), live_px, m_inr, lev, u_inr)

def get_cached_strategy_plan(strategy_id, pair, live_px, m_inr, lev, u_inr):
    lp = float(live_px) if strategy_registry.get_strategy(strategy_id).uses_live_price else 0.0
    return _cached_strategy_plan(strategy_id, pair, lp, m_inr, lev, u_inr)

@st.cache_data(ttl=60, show_spinner=False)
def get_cached_top_movers(watch_tuple: tuple, top_n: int = 6):
    return coindcx_engine.fetch_top_volatility_movers(list(watch_tuple), top_n=top_n)

@st.cache_data(ttl=60, show_spinner=False)
def get_cached_signals_scan(watch_tuple: tuple, m_inr: float, lev: int, u_inr: float, strat_tuple: tuple, auto_send: bool, auto_trade: bool, allow_execution: bool = True):
    # UI render calls `send=False` so browser refreshes never block or send duplicate emails while cold;
    # when the 24/7 GCP VM daemon leads on main, `allow_execution=False` prevents split-brain UI orders.
    return _safe_scan_and_alert(
        list(watch_tuple), m_inr, lev, u_inr,
        send=False, strategy_ids=list(strat_tuple), autotrade=auto_trade, allow_execution=allow_execution
    )

@st.cache_data(ttl=45, show_spinner=False)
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

@st.cache_data(ttl=20, show_spinner=False)
def get_cached_sheet_trades():
    return fetch_all_sheet_trades()

@st.cache_data(ttl=180, show_spinner=False)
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
        "trigger_reason": _push_obj.get("trigger_reason", "iPhone Air CoinDCX Alert"),
        "raw_text": _push_obj.get("raw_text", ""),
        "timestamp": _push_obj.get("timestamp", ""),
    }
    # Force-reset the Execute tab ticket dropdown & price input widgets so stale/old setups are never shown
    _email_tag = strategy_registry.setup_tag("box_theory", "EMAIL")
    _lbl_alert = f"Alert {_push_obj['direction']} ({fmt_px(_push_obj['entry'])})"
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
    _url_sid_ch = _qp.get("strategy", strategy_registry.UI_AUTOTRADE_MODE)
    if _url_sid_ch in ("mtf_ema50_1d_4h_1h", "box_theory"):
        st.session_state[f"chart_strategy_{_p_ch}"] = _url_sid_ch
    _url_dir_ch = str(_qp.get("direction", "")).upper()
    if _url_dir_ch in ("LONG", "BUY"):
        st.session_state[f"chart_quick_dir_{_p_ch}"] = "BUY / LONG"
    elif _url_dir_ch in ("SHORT", "SELL"):
        st.session_state[f"chart_quick_dir_{_p_ch}"] = "SELL / SHORT"

if is_execution_link and st.session_state.get("_url_applied") != _url_sig:
    st.session_state["_url_applied"] = _url_sig
    st.session_state.active_nav_section = "🎯 Execute"
    _p = st.session_state.selected_pair
    if "margin" in _qp:
        try:
            st.session_state[f"exec_margin_inr_{_p}"] = max(500.0, round(float(_qp["margin"]), 2))
            st.session_state[f"_sidebar_sync_hold_exec_{_p}"] = True
        except Exception:
            pass
    if "lev" in _qp:
        try:
            st.session_state[f"exec_leverage_{_p}"] = int(_qp["lev"])
            st.session_state[f"_sidebar_sync_hold_exec_{_p}"] = True
        except Exception:
            pass
    _url_sid = strategy_registry.UI_MANUAL_STRATEGY_ID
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
    """Single-click callback that updates selected_pair, optional prefill ticket, and nav tab in sync."""
    if target_pair in GLOBAL_FUTURES_PAIRS:
        st.session_state.selected_pair = target_pair
        st.session_state.pair_selector_widget = target_pair
        st.session_state["_pair_auto_synced"] = True
        st.session_state["_user_manual_pair_selected"] = True
    if chart_strategy_id in ("mtf_ema50_1d_4h_1h", "box_theory"):
        st.session_state[f"chart_strategy_{target_pair}"] = chart_strategy_id
    if isinstance(prefill_ticket, dict) and prefill_ticket.get("entry"):
        _pf_sid = strategy_registry.UI_MANUAL_STRATEGY_ID
        _pf_dir = "BUY" if str(prefill_ticket.get("direction") or prefill_ticket.get("signal") or "BUY").upper() in ("BUY", "LONG") else "SELL"
        st.session_state["url_prefill"] = {
            "pair": target_pair,
            "strategy_id": _pf_sid,
            "direction": _pf_dir,
            "entry": float(prefill_ticket["entry"]),
            "stop_loss": float(prefill_ticket["stop_loss"]),
            "tp1": float(prefill_ticket["tp1"]),
            "tp2": float(prefill_ticket["tp2"]),
            "trigger_reason": str(prefill_ticket.get("trigger_reason", f"{strategy_registry.active_manual_label()} Manual Signal")),
            "is_box_flip": bool(prefill_ticket.get("is_box_flip", False)),
            "manual_only": True,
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
            st.toast(f"Paper Limit Filled: {p_dir} {clean_sym(p_pair)} @ {fmt_px(entry_lvl)}", icon=":material/check_circle:")
        else:
            still_pending.append(ord_item)

    st.session_state.paper_pending_orders = still_pending

check_and_update_paper_orders()

# ----------------- SIDEBAR: COMPACT PRO CONTROLS -----------------
_is_experiment_env = coindcx_engine.is_experiment_environment()
_is_staging_env = coindcx_engine.is_staging_environment()
_env_tier = coindcx_engine.get_environment_tier()
_sb_is_light = "Light" in str(st.session_state.get("sidebar_chart_theme_select", "Dark Pro Terminal"))
_sb_txt = "#0f172a" if _sb_is_light else "#f8fafc"
_sb_sub = "#475569" if _sb_is_light else "#94a3b8"

st.sidebar.html(
    ui_icons.heading_3d_html(
        "terminal",
        "Pro Terminal Setup",
        size=24,
        font_size="1.05rem",
        text_color=_sb_txt,
        sub_color=_sb_sub,
        margin_top="0px",
        margin_bottom="8px",
    )
)
_theme_opts = ["Dark Pro Terminal", "Crisp Light Theme"]
if st.session_state.get("sidebar_chart_theme_select") not in _theme_opts:
    st.session_state["sidebar_chart_theme_select"] = _theme_opts[0]
chart_theme = st.sidebar.selectbox(
    "Appearance Theme",
    _theme_opts,
    key="sidebar_chart_theme_select",
)
if _is_experiment_env:
    st.sidebar.html(
        ui_icons.banner_3d_html(
            "backtest",
            "EXPERIMENT LAB (Experiment branch)",
            "Mirrors Main setup for Backtesting & Testing. Live orders disabled.",
            tone="info",
            is_light=_sb_is_light,
            compact=True,
        )
    )
elif _is_staging_env:
    st.sidebar.html(
        ui_icons.banner_3d_html(
            "ledger",
            f"STAGING PAPER — v{_DAEMON_VERSION} MTF V1a (All-Weather)",
            f"staging branch • ₹{int(coindcx_engine.STAGING_DAILY_RESET_WALLET_INR):,} Paper Wallet • All-12 (24h Vol Rank) • 30% Slot (2x–7x) • Max 1 Same-Dir → Staging_Trades.",
            tone="warning",
            is_light=_sb_is_light,
            compact=True,
        )
    )
else:
    st.sidebar.html(
        ui_icons.banner_3d_html(
            "bull",
            f"MAIN LIVE — v{_DAEMON_VERSION} MTF V1a (All-Weather)",
            f"main branch • {strategy_registry.active_autotrade_summary()}.",
            tone="success",
            is_light=_sb_is_light,
            compact=True,
        )
    )

# AutoTrade Strategy & Coin Scope card renders here (top of sidebar)
_sb_strategy_slot = st.sidebar.container(border=True, key="sb_strategy_slot")
_sb_strategy_slot.html(
    f'<div style="font-size:0.86rem;font-weight:800;color:{_sb_txt};margin:0 0 2px 0;">AutoTrade — v{_DAEMON_VERSION} MTF V1a (All-Weather)</div>'
)

wallet_data = dict(get_cached_balance() or {})
if _is_staging_env:
    _stg_migrated, _ = coindcx_engine.migrate_staging_row2_fresh_start_if_needed()
    _stg_3l_migrated, _ = coindcx_engine.migrate_staging_3lakh_3slot_10x_if_needed()
    _stg_rec_migrated, _ = coindcx_engine.migrate_recommended_autotrade_v3_if_needed()
    _stg_mtf_migrated, _ = coindcx_engine.migrate_mtf_ema50_v2_if_needed()
    _stg_clean_migrated, _ = coindcx_engine.migrate_v37_clean_ui_if_needed()
    _stg_v39_migrated, _ = coindcx_engine.migrate_v39_box_auto_rules_if_needed()
    _stg_v40_migrated, _ = coindcx_engine.migrate_v40_box_hardening_if_needed()
    _stg_v41_migrated, _ = coindcx_engine.migrate_v41_mtf_auto_v40_manual_if_needed()
    _stg_v42_migrated, _ = coindcx_engine.migrate_v42_v1a_rule_ab_if_needed()
    _stg_v43_migrated, _ = coindcx_engine.migrate_v43_dual_autotrade_if_needed()
    _stg_v46_migrated, _ = coindcx_engine.migrate_v46_parity_and_upgrades_if_needed()
    _stg_v47_migrated, _ = coindcx_engine.migrate_v47_active_manager_and_capital_opt2_if_needed()
    _stg_v48_migrated, _ = coindcx_engine.migrate_v48_leverage_sync_and_live_canary_if_needed()
    _stg_v49_migrated, _ = coindcx_engine.migrate_v49_rec_b_sl_reduction_if_needed()
    _stg_v50_migrated, _ = coindcx_engine.migrate_v50_b1_1h200_all12_7x_if_needed()
    if _stg_rec_migrated or _stg_mtf_migrated or _stg_clean_migrated or _stg_v39_migrated or _stg_v40_migrated or _stg_v41_migrated or _stg_v42_migrated or _stg_v43_migrated or _stg_v46_migrated or _stg_v47_migrated or _stg_v48_migrated or _stg_v49_migrated or _stg_v50_migrated:
        st.session_state.pop("bt_multi_strat_mode", None)
    if _stg_v49_migrated or _stg_v50_migrated:
        for _pfx_49 in ("sb_tuning", "bt_tuning"):
            for _k_49 in ("mtf_entry_engine", "mtf_max_leverage", "mtf_slot_margin_pct", "mtf_max_same_dir_slots", "mtf_max_sl_cap_pct", "pre_tp1_tier0_r", "pre_tp1_tier0_sl_r", "pre_tp1_be_r"):
                st.session_state.pop(f"{_pfx_49}_{_k_49}", None)
    if _stg_v40_migrated or _stg_v41_migrated or _stg_v42_migrated or _stg_v43_migrated or _stg_v46_migrated or _stg_v47_migrated or _stg_v48_migrated or _stg_v49_migrated or _stg_v50_migrated:
        st.session_state.pop("sidebar_box_risk_pct", None)
        st.session_state.pop("sidebar_box_breakout_buf_pct", None)
        st.session_state.pop("sidebar_box_sweep_vol_mult", None)
        st.session_state.pop("sidebar_box_max_adx_for_fade", None)
        st.session_state.pop("sidebar_box_min_tp1_r", None)
        st.session_state.pop("sidebar_box_max_sl_cap_pct", None)
        st.session_state.pop("sidebar_box_funding_filter", None)
        st.session_state.pop("sidebar_mtf_universe", None)
        st.session_state.pop("sidebar_max_concurrent_trades", None)
        st.session_state.pop("sidebar_box_autotrade_toggle", None)
    if _stg_migrated or _stg_3l_migrated:
        st.session_state.pop("sidebar_single_trade_margin_input", None)
        st.session_state.pop("sidebar_leverage_slider", None)
        st.session_state.pop("sidebar_max_concurrent_trades", None)
    coindcx_engine.rebalance_staging_paper_wallet_if_due()
elif not _is_experiment_env:
    _main_migrated, _ = coindcx_engine.migrate_main_row2_1coin_5x_if_needed(wallet_data)
    _box_fx_migrated, _ = coindcx_engine.migrate_main_box_fixed_rr_if_needed()
    _rec_migrated, _ = coindcx_engine.migrate_recommended_autotrade_v3_if_needed()
    _mtf_migrated, _ = coindcx_engine.migrate_mtf_ema50_v2_if_needed()
    _clean_migrated, _ = coindcx_engine.migrate_v37_clean_ui_if_needed()
    _v39_migrated, _ = coindcx_engine.migrate_v39_box_auto_rules_if_needed()
    _v40_migrated, _ = coindcx_engine.migrate_v40_box_hardening_if_needed()
    _v41_migrated, _ = coindcx_engine.migrate_v41_mtf_auto_v40_manual_if_needed()
    _v42_migrated, _ = coindcx_engine.migrate_v42_v1a_rule_ab_if_needed()
    _v43_migrated, _ = coindcx_engine.migrate_v43_dual_autotrade_if_needed()
    _v46_migrated, _ = coindcx_engine.migrate_v46_parity_and_upgrades_if_needed()
    _v47_migrated, _ = coindcx_engine.migrate_v47_active_manager_and_capital_opt2_if_needed()
    _v48_migrated, _ = coindcx_engine.migrate_v48_leverage_sync_and_live_canary_if_needed()
    _v49_migrated, _ = coindcx_engine.migrate_v49_rec_b_sl_reduction_if_needed()
    _v50_migrated, _ = coindcx_engine.migrate_v50_b1_1h200_all12_7x_if_needed()
    if _v49_migrated or _v50_migrated:
        for _pfx_49m in ("sb_tuning", "bt_tuning"):
            for _k_49m in ("mtf_entry_engine", "mtf_max_leverage", "mtf_slot_margin_pct", "mtf_max_same_dir_slots", "mtf_max_sl_cap_pct", "pre_tp1_tier0_r", "pre_tp1_tier0_sl_r", "pre_tp1_be_r"):
                st.session_state.pop(f"{_pfx_49m}_{_k_49m}", None)
    if _main_migrated or _box_fx_migrated or _rec_migrated or _mtf_migrated or _clean_migrated or _v39_migrated or _v40_migrated or _v41_migrated or _v42_migrated or _v43_migrated or _v46_migrated or _v47_migrated or _v48_migrated or _v49_migrated or _v50_migrated:
        if _main_migrated:
            st.session_state.pop("sidebar_single_trade_margin_input", None)
            st.session_state.pop("sidebar_leverage_slider", None)
        if _v40_migrated or _v41_migrated or _v42_migrated or _v43_migrated or _v46_migrated or _v47_migrated or _v48_migrated or _v49_migrated or _v50_migrated:
            st.session_state.pop("sidebar_box_risk_pct", None)
            st.session_state.pop("sidebar_box_breakout_buf_pct", None)
            st.session_state.pop("sidebar_box_sweep_vol_mult", None)
            st.session_state.pop("sidebar_box_max_adx_for_fade", None)
            st.session_state.pop("sidebar_box_min_tp1_r", None)
            st.session_state.pop("sidebar_box_max_sl_cap_pct", None)
            st.session_state.pop("sidebar_box_funding_filter", None)
            st.session_state.pop("sidebar_mtf_universe", None)
            st.session_state.pop("sidebar_max_concurrent_trades", None)
            st.session_state.pop("sidebar_box_autotrade_toggle", None)
        st.session_state.pop("bt_multi_strat_mode", None)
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
    f"Paper Wallet (Daily ₹{int(coindcx_engine.STAGING_DAILY_RESET_WALLET_INR) // 1000}k Reset)"
    if _is_staging_env
    else ("Backtest Wallet (Mirrors Main)" if _is_experiment_env else "Futures Wallet")
)
_wallet_delta = (
    f"Free: ₹{wallet_data['available_inr']:,.2f} | Net: {'+' if float(wallet_data.get('net_pnl_inr', 0.0)) >= 0 else ''}₹{float(wallet_data.get('net_pnl_inr', 0.0)):,.2f}"
    if _is_staging_env
    else f"Free: ₹{wallet_data['available_inr']:,.2f}"
)
st.sidebar.metric(_wallet_lbl, f"₹{wallet_data['total_inr']:,.2f}", _wallet_delta)

if not _is_staging_env and not _is_experiment_env:
    if wallet_data.get("is_live_api") and coindcx_engine._PERSIST.get("session_verified"):
        st.sidebar.html(
            f'<div style="font-size:0.78rem;color:{_sb_sub};margin:2px 0 8px 0;">'
            f'{ui_icons.orb_3d("bull", size=9)} <b style="color:{_sb_txt};">CoinDCX Live API:</b> Connected &amp; Ready'
            f'</div>'
        )
    else:
        _api_err = wallet_data.get("api_error", "") or coindcx_engine._PERSIST.get("last_auth_error", "")
        if _api_err:
            st.sidebar.html(
                f'<div style="font-size:0.78rem;color:{_sb_sub};margin:2px 0 8px 0;">'
                f'{ui_icons.orb_3d("amber", size=9)} <b style="color:{_sb_txt};">CoinDCX API Notice:</b> <code>{_api_err}</code>'
                f'</div>'
            )
        else:
            st.sidebar.html(
                f'<div style="font-size:0.78rem;color:{_sb_sub};margin:2px 0 8px 0;">'
                f'{ui_icons.orb_3d("cyan", size=9)} <b style="color:{_sb_txt};">CoinDCX Live API:</b> Pinning Cloud NAT session...'
                f'</div>'
            )
        if st.sidebar.button("Reconnect & Refresh Live Wallet", icon=":material/refresh:", key="btn_rescan_coindcx_nat", use_container_width=True):
            coindcx_engine._PERSIST["last_nat_probe_ts"] = 0.0
            coindcx_engine._PERSIST["last_proxy_401_ts"] = 0.0
            coindcx_engine._WALLET_BALANCE_CACHE["data"] = None
            coindcx_engine._WALLET_BALANCE_CACHE["last_good_live"] = None
            coindcx_engine._WALLET_BALANCE_CACHE["ts"] = 0.0
            coindcx_engine._ACTIVE_POSITIONS_CACHE["data"] = None
            coindcx_engine._fetch_coindcx_futures_balance_sync()
            coindcx_engine._fetch_coindcx_active_positions_sync()
            st.rerun()

if not _is_staging_env and not _is_experiment_env:
    if hasattr(coindcx_engine, "get_cached_external_daemon_status"):
        _gcp_alive_ui, _gcp_hb_ui = coindcx_engine.get_cached_external_daemon_status(max_age_sec=240.0, deployment="main")
        if _gcp_alive_ui:
            _gcp_ts_lbl = str(_gcp_hb_ui.get("updated_ist") or "").replace(" IST", "")[-8:] or "Live"
            _gcp_sha_lbl = str(_gcp_hb_ui.get("commit_sha") or "").strip()
            _gcp_sha_txt = f" @ <code>{_gcp_sha_lbl}</code>" if _gcp_sha_lbl else ""
            _gcp_st_lbl = "Updating..." if str(_gcp_hb_ui.get("status") or "").lower() == "updating" else "Active"
            st.sidebar.html(
                f'<div style="font-size:0.76rem;color:{_sb_sub};margin:-4px 0 4px 0;">'
                f'{ui_icons.orb_3d("bull", size=8)} <b style="color:{_sb_txt};">24/7 GCP Daemon:</b> {_gcp_st_lbl}{_gcp_sha_txt} ({_gcp_ts_lbl} IST)'
                f'</div>'
            )
    _disk_gcp_au = bool(coindcx_engine.get_autotrade_config().get("gcp_daemon_auto_update", True))

    def _on_gcp_auto_update_toggle():
        coindcx_engine.save_autotrade_config(
            {"gcp_daemon_auto_update": bool(st.session_state.get("sidebar_gcp_auto_update_toggle", True))},
            sync_sheet=True,
        )

    st.sidebar.toggle(
        "Auto-Update GCP VM (origin/main)",
        value=_disk_gcp_au,
        key="sidebar_gcp_auto_update_toggle",
        on_change=_on_gcp_auto_update_toggle,
        help="When ON, the 24/7 GCP VM checks origin/main every 5 minutes, syntax-verifies (auto-rolling back on error), and restarts automatically with zero SSH needed. Toggle OFF to pause VM updates.",
    )

if _is_staging_env:
    _w_withdrawn = float(wallet_data.get("withdrawn_inr", 0.0) or 0.0)
    _w_topups = float(wallet_data.get("topups_inr", 0.0) or 0.0)
    _w_pend_rst = bool(wallet_data.get("pending_morning_reset", False))
    _stg_rst_amt = int(coindcx_engine.STAGING_DAILY_RESET_WALLET_INR)
    _stg_rst_k = f"₹{_stg_rst_amt // 1000}k" if _stg_rst_amt % 1000 == 0 else f"₹{_stg_rst_amt:,}"
    st.sidebar.caption(
        f"**Withdrawn:** ₹{_w_withdrawn:,.0f} • **Top-Ups:** ₹{_w_topups:,.0f} • **Reset:** `{_stg_rst_k} @ 05:30 IST`"
        + (" • *Queued after close*" if _w_pend_rst else "")
    )
    _sb_r1, _sb_r2 = st.sidebar.columns(2)
    with _sb_r1:
        if st.button(f"Rebalance {_stg_rst_k}", icon=":material/sync:", key="btn_staging_rebalance_30k", use_container_width=True, help=f"Skims profit > {_stg_rst_k} to Withdrawn Vault or tops up < {_stg_rst_k} back to ₹{_stg_rst_amt:,} while keeping cumulative cashflow history."):
            _ok_rb, _msg_rb, _ = coindcx_engine.rebalance_staging_paper_wallet_if_due(force_now=True)
            st.session_state["_sb_main_sync_msg"] = (_ok_rb, _msg_rb)
            st.session_state.pop("sidebar_single_trade_margin_input", None)
            get_cached_signals_scan.clear()
            st.rerun()
    with _sb_r2:
        if st.button(f"Fresh {_stg_rst_k}", icon=":material/restart_alt:", key="btn_staging_fresh_reset_30k", use_container_width=True, help=f"Clears any open paper locks and starts fresh at ₹{_stg_rst_amt:,} (resets Withdrawn & Top-Ups to ₹0)."):
            coindcx_engine.reset_staging_paper_wallet_fresh(coindcx_engine.STAGING_DAILY_RESET_WALLET_INR, sync_sheet=True)
            st.session_state["_sb_main_sync_msg"] = (True, f"Fresh reset complete: ₹{_stg_rst_amt:,} Paper Wallet | Locks cleared.")
            for _k_pop in ("sidebar_single_trade_margin_input", "sidebar_leverage_slider", "sidebar_autotrade_strategy_mode"):
                st.session_state.pop(_k_pop, None)
            get_cached_signals_scan.clear()
            st.rerun()
    if st.session_state.get("_sb_main_sync_msg"):
        _sm_ok, _sm_txt = st.session_state.pop("_sb_main_sync_msg")
        (st.sidebar.success if _sm_ok else st.sidebar.warning)(_sm_txt)
elif _is_experiment_env:
    if st.sidebar.button("Sync Setup & Funds from Main", icon=":material/cloud_sync:", key="btn_sync_setup_from_main", use_container_width=True, help="Mirrors Main's exact Funds, Margin, Leverage & Strategy Mode from Google Sheet."):
        _ok_s, _msg_s, _ = coindcx_engine.sync_setup_from_main(reset_paper_wallet=False)
        st.session_state["_sb_main_sync_msg"] = (_ok_s, _msg_s)
        st.session_state.pop("sidebar_single_trade_margin_input", None)
        st.session_state.pop("sidebar_autotrade_strategy_mode", None)
        get_cached_signals_scan.clear()
        st.rerun()
    if st.session_state.get("_sb_main_sync_msg"):
        _sm_ok, _sm_txt = st.session_state.pop("_sb_main_sync_msg")
        (st.sidebar.success if _sm_ok else st.sidebar.warning)(_sm_txt)

if (not _is_staging_env) and (not wallet_data.get("is_live_api")):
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


margin_inr = float(default_margin)
default_lev = int(_auto_cfg.get("leverage") or coindcx_engine.get_effective_default_leverage())
leverage = int(default_lev)

live_crypto_rate = get_coindcx_live_usdt_inr_rate()
usd_inr = float(live_crypto_rate)


def _render_mtf_tuning_inputs(prefix: str, base: dict) -> dict:
    """Renders strictly the active MTF V1a (1D/4H/1H) tuning parameters (no legacy strategy clutter)."""
    _lbls = strategy_registry.STRATEGY_TUNING_LABELS
    _out = {}
    _tc1, _tc2 = st.columns(2)
    for _i, _k in enumerate(strategy_registry.UI_MTF_TUNING_KEYS):
        _dv = strategy_registry.STRATEGY_TUNING_DEFAULTS[_k]
        _col = _tc1 if _i % 2 == 0 else _tc2
        _cur = base.get(_k, _dv)
        if isinstance(_dv, bool):
            _out[_k] = _col.checkbox(_lbls.get(_k, _k), value=bool(_cur), key=f"{prefix}_{_k}")
        elif _k == "mtf_adx_min":
            _out[_k] = float(_col.number_input(_lbls.get(_k, _k), min_value=0.0, max_value=50.0, value=float(_cur), step=1.0, key=f"{prefix}_{_k}"))
        elif _k == "mtf_risk_pct":
            _out[_k] = float(_col.number_input(_lbls.get(_k, _k), min_value=0.5, max_value=5.0, value=min(5.0, max(0.5, float(_cur))), step=0.5, key=f"{prefix}_{_k}"))
        elif _k == "mtf_slot_margin_pct":
            _out[_k] = float(_col.number_input(_lbls.get(_k, _k), min_value=0.0, max_value=95.0, value=min(95.0, max(0.0, float(_cur))), step=5.0, key=f"{prefix}_{_k}"))
        elif _k == "mtf_max_leverage":
            _out[_k] = float(_col.number_input(_lbls.get(_k, _k), min_value=2, max_value=10, value=min(10, max(2, int(round(float(_cur))))), step=1, key=f"{prefix}_{_k}"))
        elif _k == "mtf_entry_engine":
            _eopts = list(strategy_registry.MTF_ENTRY_ENGINE_CHOICES.keys())
            _out[_k] = _col.selectbox(
                _lbls.get(_k, _k), _eopts, index=_eopts.index(_cur) if _cur in _eopts else 0,
                format_func=lambda v: strategy_registry.MTF_ENTRY_ENGINE_CHOICES.get(v, v), key=f"{prefix}_{_k}",
            )
        elif _k == "mtf_max_sl_cap_pct":
            _out[_k] = float(_col.number_input(_lbls.get(_k, _k), min_value=0.0, max_value=12.0, value=min(12.0, max(0.0, float(_cur))), step=0.5, key=f"{prefix}_{_k}"))
        elif _k in ("pre_tp1_tier0_r", "pre_tp1_be_r"):
            _out[_k] = float(_col.number_input(_lbls.get(_k, _k), min_value=0.0, max_value=5.0, value=min(5.0, max(0.0, float(_cur))), step=0.05, format="%.2f", key=f"{prefix}_{_k}"))
        elif _k == "pre_tp1_tier0_sl_r":
            _out[_k] = float(_col.number_input(_lbls.get(_k, _k), min_value=0.10, max_value=1.00, value=min(1.0, max(0.10, float(_cur))), step=0.05, format="%.2f", key=f"{prefix}_{_k}"))
        elif _k == "mtf_sl_atr_buf":
            _out[_k] = float(_col.number_input(_lbls.get(_k, _k), min_value=0.0, max_value=2.0, value=min(2.0, max(0.0, float(_cur))), step=0.25, key=f"{prefix}_{_k}"))
        elif _k == "mtf_ext_atr_cap":
            _out[_k] = float(_col.number_input(_lbls.get(_k, _k), min_value=0.0, max_value=10.0, value=min(10.0, max(0.0, float(_cur))), step=0.5, key=f"{prefix}_{_k}"))
        elif _k == "mtf_sl_cooldown_days":
            _out[_k] = float(_col.number_input(_lbls.get(_k, _k), min_value=0.0, max_value=30.0, value=min(30.0, max(0.0, float(_cur))), step=1.0, key=f"{prefix}_{_k}"))
        elif _k == "mtf_max_same_dir_slots":
            _out[_k] = float(_col.number_input(_lbls.get(_k, _k), min_value=0, max_value=10, value=min(10, max(0, int(round(float(_cur))))), step=1, key=f"{prefix}_{_k}"))
        elif _k == "mtf_scale_out_mode":
            _sopts = list(strategy_registry.MTF_SCALE_OUT_MODE_CHOICES.keys())
            _out[_k] = _col.selectbox(
                _lbls.get(_k, _k), _sopts, index=_sopts.index(_cur) if _cur in _sopts else 0,
                format_func=lambda v: strategy_registry.MTF_SCALE_OUT_MODE_CHOICES.get(v, v), key=f"{prefix}_{_k}",
            )
        elif _k == "mtf_exit_mode":
            _mopts = list(strategy_registry.MTF_EXIT_MODE_CHOICES.keys())
            _out[_k] = _col.selectbox(
                _lbls.get(_k, _k), _mopts, index=_mopts.index(_cur) if _cur in _mopts else 0,
                format_func=lambda v: strategy_registry.MTF_EXIT_MODE_CHOICES.get(v, v), key=f"{prefix}_{_k}",
            )
        elif _k == "mtf_cost_mode":
            _copts = list(strategy_registry.MTF_COST_MODE_CHOICES.keys())
            _out[_k] = _col.selectbox(
                _lbls.get(_k, _k), _copts, index=_copts.index(_cur) if _cur in _copts else 0,
                format_func=lambda v: strategy_registry.MTF_COST_MODE_CHOICES.get(v, v), key=f"{prefix}_{_k}",
            )
    return _out


def _seed_widgets_from_sidebar(sync_tag: str, values: dict, source=None) -> None:
    """Seeds section widgets from the Sidebar AutoTrade settings and re-seeds them whenever those Sidebar
    values change (or Streamlit dropped the widget state), while keeping manual in-section overrides otherwise."""
    src = tuple(values.values()) if source is None else source
    tag_key = f"_sidebar_sync_{sync_tag}"
    if st.session_state.pop(f"_sidebar_sync_hold_{sync_tag}", False):
        # Keep explicit prefills (e.g. e-mail Execute links) and only fill whatever is still missing
        st.session_state[tag_key] = src
        st.session_state.update({k: v for k, v in values.items() if k not in st.session_state})
    elif st.session_state.get(tag_key) != src or any(k not in st.session_state for k in values):
        st.session_state[tag_key] = src
        st.session_state.update(values)

st.sidebar.markdown("---")
st.sidebar.html(
    ui_icons.heading_3d_html(
        "autotrade",
        f"AutoTrade (v{_DAEMON_VERSION} MTF V1a)",
        size=24,
        font_size="1.05rem",
        text_color=_sb_txt,
        sub_color=_sb_sub,
        margin_top="2px",
        margin_bottom="6px",
    )
)

_sb_auto_slots = max(1, int(_auto_cfg.get("max_concurrent_trades") or coindcx_engine.get_effective_max_concurrent_trades(_auto_cfg)))
_sb_auto_tun = dict(_auto_cfg.get("strategy_tuning") or {})
_sb_auto_risk = float(_sb_auto_tun.get("mtf_risk_pct", 3.0) or 3.0)
_sb_auto_maxlev = int(round(float(_sb_auto_tun.get("mtf_max_leverage", 7.0) or 7.0)))
_sb_auto_slot_pct = float(_sb_auto_tun.get("mtf_slot_margin_pct", 30.0) if _sb_auto_tun.get("mtf_slot_margin_pct") is not None else 30.0)
_sb_auto_lev_txt = f"2x–{_sb_auto_maxlev}x" if _sb_auto_slot_pct > 0 else f"≤{_sb_auto_maxlev}x"
_sb_auto_sd = int(float(_sb_auto_tun.get("mtf_max_same_dir_slots", 1) or 0))
_sb_univ_raw = str(_sb_auto_tun.get("mtf_autotrade_universe", "all_12") or "all_12").strip().lower()
_sb_auto_univ = "All-12" if _sb_univ_raw == "all_12" else ("Top-4" if _sb_univ_raw == "top4_highbeta" else "ETH Solo")
_sb_auto_sd_txt = f" (max {_sb_auto_sd} same-dir)" if _sb_auto_sd > 0 else ""
_sb_auto_loss_raw = _auto_cfg.get("daily_loss_limit_pct")
_sb_auto_loss = float(coindcx_engine.DEFAULT_DAILY_LOSS_LIMIT_PCT if _sb_auto_loss_raw is None else _sb_auto_loss_raw)

if _is_experiment_env:
    if _auto_cfg.get("enabled") or _auto_cfg.get("paper_autotrade_enabled"):
        _auto_cfg = coindcx_engine.save_autotrade_config({"enabled": False, "paper_autotrade_enabled": False})
    st.sidebar.toggle(
        f"Enable AutoTrade ({_sb_auto_univ} • {_sb_auto_slots}-Slot) [DISABLED]",
        value=False,
        disabled=True,
        key="sidebar_live_autotrade_disabled_exp",
        help="Live & Paper AutoTrade are disabled on Experiment branch. Use Backtest & Signals to validate changes before pushing to staging.",
    )
    autotrade_on = False
    st.sidebar.caption("**Experiment (`Experiment` branch):** Backtesting & Strategy Lab only — Live orders & background AutoTrade are safely disabled.")
elif _is_staging_env:
    if _auto_cfg.get("enabled"):
        _auto_cfg = coindcx_engine.save_autotrade_config({"enabled": False, "paper_autotrade_enabled": True})
    _disk_paper_auto = bool(_auto_cfg.get("paper_autotrade_enabled", True))

    def _on_sidebar_paper_autotrade_change():
        new_p_val = bool(st.session_state.get("sidebar_paper_autotrade_toggle", True))
        coindcx_engine.save_autotrade_config({"paper_autotrade_enabled": new_p_val, "enabled": False})
        get_cached_signals_scan.clear()
        get_cached_positions.clear()

    autotrade_on = st.sidebar.toggle(
        f"Enable Paper AutoTrade ({_sb_auto_univ} • {_sb_auto_slots}-Slot)",
        value=_disk_paper_auto,
        key="sidebar_paper_autotrade_toggle",
        on_change=_on_sidebar_paper_autotrade_change,
        help=f"Staging Paper v{_DAEMON_VERSION} MTF V1a: Trades {_sb_auto_univ} (24h Vol Ranked){_sb_auto_sd_txt} @ {_sb_auto_risk:.1f}% risk/trade ({_sb_auto_slot_pct:g}% slot • Dynamic {_sb_auto_lev_txt}), logging to 'Staging_Trades'.",
    )
    st.sidebar.caption(
        f"**Staging PAPER (v{_DAEMON_VERSION}):** {_sb_auto_univ}{_sb_auto_sd_txt} • "
        f"**{_sb_auto_risk:.1f}% risk** • `{_sb_auto_slot_pct:g}% slot ({_sb_auto_lev_txt})` • `{_sb_auto_loss:g}%` Daily SL Lock → **`Staging_Trades`**."
    )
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
        f"Enable AutoTrade ({_sb_auto_univ} • Dynamic {_sb_auto_lev_txt})",
        value=_disk_auto_enabled,
        key="sidebar_autotrade_toggle",
        on_change=_on_sidebar_autotrade_toggle_change,
        help=f"Main LIVE {strategy_registry.active_autotrade_label()}: Trades {_sb_auto_univ} (24h Vol Ranked){_sb_auto_sd_txt} @ {_sb_auto_risk:.1f}% risk/trade ({_sb_auto_slot_pct:g}% slot • Dynamic {_sb_auto_lev_txt}) & {_sb_auto_loss:g}% Daily SL Lock on CoinDCX Futures.",
    )
    st.sidebar.html(
        f'<div style="font-size:0.78rem;color:{_sb_sub};line-height:1.4;margin-bottom:6px;">'
        f'{ui_icons.orb_3d("bull", size=9)} <b style="color:{_sb_txt};">Main LIVE ({strategy_registry.active_autotrade_label()}):</b> {_sb_auto_univ}{_sb_auto_sd_txt} • {_sb_auto_risk:.1f}% risk • {_sb_auto_slot_pct:g}% slot ({_sb_auto_lev_txt}) • {_sb_auto_loss:g}% Daily SL Lock → <code>Live_Trades</code> / <code>Closed_Trades</code>.'
        f'</div>'
    )

# Independent 2nd AutoTrade Toggle: Box Sweep (All-12 • 2.0% Risk • Shared Slot Pool)
_sb_box_risk_disp = float(dict(_auto_cfg.get("strategy_tuning") or {}).get("box_risk_pct", coindcx_engine.DEFAULT_BOX_RISK_PCT) or coindcx_engine.DEFAULT_BOX_RISK_PCT)
if _is_experiment_env:
    box_autotrade_on = False
else:
    _disk_box_auto_on = bool(_auto_cfg.get("box_autotrade_enabled", False))

    def _on_sidebar_box_autotrade_toggle_change():
        new_b_val = bool(st.session_state.get("sidebar_box_autotrade_toggle", False))
        coindcx_engine.save_autotrade_config({"box_autotrade_enabled": new_b_val}, sync_sheet=True)
        get_cached_signals_scan.clear()
        get_cached_positions.clear()

    box_autotrade_on = st.sidebar.toggle(
        f"Enable {strategy_registry.active_manual_label()} AutoTrade (All-12 • {_sb_box_risk_disp:.1f}% Risk)",
        value=_disk_box_auto_on,
        key="sidebar_box_autotrade_toggle",
        on_change=_on_sidebar_box_autotrade_toggle_change,
        help=(
            f"Optional secondary strategy (OFF by default on both Main & Staging). Runs upgraded {strategy_registry.active_manual_label()} "
            f"(15m Wyckoff Vol + SFP + ADX<=22 + Funding Filter + >=1.2R TP1) alongside {strategy_registry.active_autotrade_label()} "
            f"in the shared {_sb_auto_slots}-slot pool across all 12 high-vol coins @ {_sb_box_risk_disp:.1f}% risk. "
            "Enforces 100% Main/Staging One-Way Netting parity (max 1 position per coin; no same-pair stacking or opposite hedge)."
        ),
    )
    if box_autotrade_on:
        st.sidebar.caption(
            f"**{strategy_registry.active_manual_label()} AutoTrade ON:** All-12 coins • `{_sb_box_risk_disp:.1f}% risk` • Shared `{_sb_auto_slots}-Slot` pool • "
            "1 position/coin (Main/Staging parity • no same-pair stacking or opposite hedge)."
        )

# Active AutoTrade strategy identity resolved from single source of truth
selected_autotrade_mode = strategy_registry.UI_AUTOTRADE_MODE
if _auto_cfg.get("autotrade_strategy_mode") != selected_autotrade_mode:
    _auto_cfg = coindcx_engine.save_autotrade_config({"autotrade_strategy_mode": selected_autotrade_mode})

_auto_tuning_sb = dict(_auto_cfg.get("strategy_tuning") or {})
_saved_max_trades = max(1, min(10, int(_auto_cfg.get("max_concurrent_trades") or coindcx_engine.get_effective_max_concurrent_trades(_auto_cfg))))
_raw_prof_sb = _auto_cfg.get("daily_profit_target_pct")
_saved_profit_pct = float(coindcx_engine.DEFAULT_DAILY_PROFIT_TARGET_PCT if _raw_prof_sb is None else _raw_prof_sb)
_raw_loss_sb = _auto_cfg.get("daily_loss_limit_pct")
_saved_loss_pct = float(coindcx_engine.DEFAULT_DAILY_LOSS_LIMIT_PCT if _raw_loss_sb is None else _raw_loss_sb)
_raw_risk_sb = _auto_tuning_sb.get("box_risk_pct")
_saved_box_risk_pct = float(coindcx_engine.DEFAULT_BOX_RISK_PCT if _raw_risk_sb is None else _raw_risk_sb)
_raw_buf_sb = _auto_tuning_sb.get("box_breakout_buf_pct")
_saved_box_buf_pct = float(coindcx_engine.DEFAULT_BOX_BREAKOUT_BUF_PCT if _raw_buf_sb is None else _raw_buf_sb)
_saved_box_sw_vol = float(1.35 if _auto_tuning_sb.get("box_sweep_vol_mult") is None else _auto_tuning_sb.get("box_sweep_vol_mult"))
_saved_box_max_adx = float(22.0 if _auto_tuning_sb.get("box_max_adx_for_fade") is None else _auto_tuning_sb.get("box_max_adx_for_fade"))
_saved_box_min_tp1_r = float(1.20 if _auto_tuning_sb.get("box_min_tp1_r") is None else _auto_tuning_sb.get("box_min_tp1_r"))
_saved_box_max_sl_cap = float(3.5 if _auto_tuning_sb.get("box_max_sl_cap_pct") is None else _auto_tuning_sb.get("box_max_sl_cap_pct"))
_saved_box_fund_flt = bool(True if _auto_tuning_sb.get("box_funding_filter_enabled") is None else _auto_tuning_sb.get("box_funding_filter_enabled"))


def _on_sidebar_max_trades_change():
    _nv = max(1, min(10, int(st.session_state.get("sidebar_max_concurrent_trades", 1) or 1)))
    coindcx_engine.save_autotrade_config({"max_concurrent_trades": _nv}, sync_sheet=True)
    get_cached_signals_scan.clear()


def _on_sidebar_daily_profit_pct_change():
    _raw = st.session_state.get("sidebar_daily_profit_pct")
    _nv = max(0.0, min(100.0, round(float(10.0 if _raw is None else _raw), 1)))
    coindcx_engine.save_autotrade_config({"daily_profit_target_pct": _nv}, sync_sheet=True)
    get_cached_signals_scan.clear()


def _on_sidebar_daily_loss_pct_change():
    _raw = st.session_state.get("sidebar_daily_loss_pct")
    _nv = max(0.0, min(50.0, round(float(5.0 if _raw is None else _raw), 1)))
    coindcx_engine.save_autotrade_config({"daily_loss_limit_pct": _nv}, sync_sheet=True)
    get_cached_signals_scan.clear()


def _on_sidebar_box_risk_pct_change():
    _raw = st.session_state.get("sidebar_box_risk_pct")
    _nv = max(0.0, min(5.0, round(float(2.0 if _raw is None else _raw), 2)))
    _t = dict((coindcx_engine.get_autotrade_config() or {}).get("strategy_tuning") or {})
    _t["box_risk_pct"] = _nv
    coindcx_engine.save_autotrade_config({"strategy_tuning": _t}, sync_sheet=True)
    get_cached_signals_scan.clear()


def _on_sidebar_box_breakout_buf_pct_change():
    _raw = st.session_state.get("sidebar_box_breakout_buf_pct")
    _nv = max(0.0, min(5.0, round(float(0.30 if _raw is None else _raw), 2)))
    _t = dict((coindcx_engine.get_autotrade_config() or {}).get("strategy_tuning") or {})
    _t["box_breakout_buf_pct"] = _nv
    coindcx_engine.save_autotrade_config({"strategy_tuning": _t}, sync_sheet=True)
    get_cached_signals_scan.clear()


def _on_sidebar_box_v46_filters_change():
    _t = dict((coindcx_engine.get_autotrade_config() or {}).get("strategy_tuning") or {})
    _t["box_sweep_vol_mult"] = max(0.0, min(5.0, round(float(st.session_state.get("sidebar_box_sweep_vol_mult", 1.35) or 0.0), 2)))
    _t["box_max_adx_for_fade"] = max(0.0, min(60.0, round(float(st.session_state.get("sidebar_box_max_adx_for_fade", 22.0) or 0.0), 1)))
    _t["box_min_tp1_r"] = max(0.0, min(5.0, round(float(st.session_state.get("sidebar_box_min_tp1_r", 1.20) or 0.0), 2)))
    _t["box_max_sl_cap_pct"] = max(0.0, min(12.0, round(float(st.session_state.get("sidebar_box_max_sl_cap_pct", 3.5) or 0.0), 2)))
    _t["box_funding_filter_enabled"] = bool(st.session_state.get("sidebar_box_funding_filter", True))
    coindcx_engine.save_autotrade_config({"strategy_tuning": _t}, sync_sheet=True)
    get_cached_signals_scan.clear()


def _on_sidebar_leverage_change():
    _nl = max(1, min(20, int(st.session_state.get("sidebar_leverage_slider", default_lev) or default_lev)))
    coindcx_engine.save_autotrade_config({"leverage": _nl}, sync_sheet=True)
    get_cached_signals_scan.clear()


if "sidebar_max_concurrent_trades" not in st.session_state:
    st.session_state["sidebar_max_concurrent_trades"] = _saved_max_trades
if "sidebar_daily_profit_pct" not in st.session_state:
    st.session_state["sidebar_daily_profit_pct"] = _saved_profit_pct
if "sidebar_daily_loss_pct" not in st.session_state:
    st.session_state["sidebar_daily_loss_pct"] = _saved_loss_pct
if "sidebar_box_risk_pct" not in st.session_state:
    st.session_state["sidebar_box_risk_pct"] = _saved_box_risk_pct
if "sidebar_box_breakout_buf_pct" not in st.session_state:
    st.session_state["sidebar_box_breakout_buf_pct"] = _saved_box_buf_pct
if "sidebar_box_sweep_vol_mult" not in st.session_state:
    st.session_state["sidebar_box_sweep_vol_mult"] = _saved_box_sw_vol
if "sidebar_box_max_adx_for_fade" not in st.session_state:
    st.session_state["sidebar_box_max_adx_for_fade"] = _saved_box_max_adx
if "sidebar_box_min_tp1_r" not in st.session_state:
    st.session_state["sidebar_box_min_tp1_r"] = _saved_box_min_tp1_r
if "sidebar_box_max_sl_cap_pct" not in st.session_state:
    st.session_state["sidebar_box_max_sl_cap_pct"] = _saved_box_max_sl_cap
if "sidebar_box_funding_filter" not in st.session_state:
    st.session_state["sidebar_box_funding_filter"] = _saved_box_fund_flt

_sb_tuning_saved = strategy_registry.get_strategy_tuning()
_ui_univ_choices = strategy_registry.UI_MTF_AUTOTRADE_UNIVERSE_CHOICES
_ui_univ_keys = list(_ui_univ_choices.keys())
_cur_univ = str(_sb_tuning_saved.get("mtf_autotrade_universe", "all_12") or "all_12").strip().lower()
if _cur_univ not in _ui_univ_keys:
    _cur_univ = "all_12"
if st.session_state.get("sidebar_mtf_universe") not in _ui_univ_keys:
    st.session_state["sidebar_mtf_universe"] = _cur_univ


def _on_sidebar_mtf_universe_change():
    _new_u = str(st.session_state.get("sidebar_mtf_universe", "all_12") or "all_12").strip().lower()
    if _new_u not in _ui_univ_keys:
        _new_u = "all_12"
    _cur_t = dict((coindcx_engine.get_autotrade_config() or {}).get("strategy_tuning") or {})
    _cur_t["mtf_autotrade_universe"] = _new_u
    coindcx_engine.save_autotrade_config({"strategy_tuning": _cur_t}, sync_sheet=True)
    get_cached_signals_scan.clear()


selected_mtf_universe = _sb_strategy_slot.selectbox(
    "AutoTrade Coin Scope",
    options=_ui_univ_keys,
    format_func=lambda k: _ui_univ_choices.get(k, k),
    key="sidebar_mtf_universe",
    on_change=_on_sidebar_mtf_universe_change,
    help=f"Coins eligible for 24/7 v{_DAEMON_VERSION} MTF AutoTrade: All-12 High-Vol Watchlist (24h Volatility Ranked — default), Top-4 High-Beta, or ETH Solo.",
)

with _sb_strategy_slot.expander(f"v{_DAEMON_VERSION} MTF Settings", icon=":material/tune:"):
    st.caption("Saved to the AutoTrade config and shared by the 24/7 daemon, Signals & Backtest.")
    _sb_tuning_new = _render_mtf_tuning_inputs("sb_tuning", _sb_tuning_saved)
    if st.button(f"Save v{_DAEMON_VERSION} Settings", key="btn_save_strategy_tuning", use_container_width=True):
        _merged_t = dict((_auto_cfg.get("strategy_tuning") or {}))
        _merged_t.update(_sb_tuning_new)
        _merged_t["mtf_autotrade_universe"] = selected_mtf_universe
        coindcx_engine.save_autotrade_config({"strategy_tuning": _merged_t}, sync_sheet=True)
        get_cached_signals_scan.clear()
        st.toast(f"v{_DAEMON_VERSION} MTF settings saved for the AutoTrade daemon.")

with _sb_strategy_slot:
    with st.expander(f"{strategy_registry.active_manual_label()} Manual Settings", icon=":material/tune:"):
        st.caption(
            f"Manual {strategy_registry.active_manual_label()} sizing & shared pool cap "
            f"(v{_DAEMON_VERSION} AutoTrade self-sizes {_sb_auto_slot_pct:g}% slot @ {_sb_auto_lev_txt} with Max {max(1, _sb_auto_sd)} Same-Dir)."
        )
        _sb_c_t1, _sb_c_t2 = st.columns(2)
        max_trades_cfg = int(_sb_c_t1.number_input(
            "Max Trades",
            min_value=1,
            max_value=10,
            step=1,
            key="sidebar_max_concurrent_trades",
            on_change=_on_sidebar_max_trades_change,
            help="Shared pool ceiling (keep >=2 so v50 Max 1 Same-Dir can hold 1 LONG + 1 SHORT simultaneously when hedged).",
        ))
        leverage = int(_sb_c_t2.number_input(
            "Manual Lev (x)",
            min_value=1,
            max_value=20,
            value=int(default_lev),
            step=1,
            key="sidebar_leverage_slider",
            on_change=_on_sidebar_leverage_change,
            help=f"Leverage cap for Manual {strategy_registry.active_manual_label()} tickets (v{_DAEMON_VERSION} AutoTrade uses its own Max Leverage = {_sb_auto_maxlev}x).",
        ))
        margin_inr = float(st.number_input(
            "AutoTrade Margin (INR)",
            min_value=500.0,
            max_value=max(float(wallet_data["total_inr"]) * 2.0, 1000000.0),
            value=float(default_margin),
            step=500.0,
            format="%.2f",
            key="sidebar_single_trade_margin_input",
            on_change=_on_sidebar_margin_change,
            help=f"Used by Manual {strategy_registry.active_manual_label()} tickets (v{_DAEMON_VERSION} AutoTrade uses {_sb_auto_slot_pct:g}% wallet slot sizing).",
        ))
        _sb_rk1, _sb_rk2 = st.columns(2)
        box_risk_pct_cfg = float(_sb_rk1.number_input(
            "Risk % / Trade",
            min_value=0.0,
            max_value=5.0,
            step=0.5,
            format="%.2f",
            key="sidebar_box_risk_pct",
            on_change=_on_sidebar_box_risk_pct_change,
            help=f"Fee-inclusive wallet risk cap for {strategy_registry.active_manual_label()} using dynamic 5x/3x/2x leverage (0 = fixed margin).",
        ))
        box_buf_pct_cfg = float(_sb_rk2.number_input(
            "Breakout Buf %",
            min_value=0.0,
            max_value=5.0,
            step=0.05,
            format="%.2f",
            key="sidebar_box_breakout_buf_pct",
            on_change=_on_sidebar_box_breakout_buf_pct_change,
            help="Minimum % displacement past SH/SL required on both closed 30m candles for a broken box.",
        ))
        _sb_rk3, _sb_rk4 = st.columns(2)
        _sb_rk3.number_input(
            "15m Sweep Vol x",
            min_value=0.0,
            max_value=5.0,
            step=0.05,
            format="%.2f",
            key="sidebar_box_sweep_vol_mult",
            on_change=_on_sidebar_box_v46_filters_change,
            help="Wyckoff capitulation volume multiplier on 15m sweeps vs 20-bar Vol SMA (1.35 = default, 0 = off).",
        )
        _sb_rk4.number_input(
            "Max 1D ADX (Fade)",
            min_value=0.0,
            max_value=60.0,
            step=1.0,
            format="%.1f",
            key="sidebar_box_max_adx_for_fade",
            on_change=_on_sidebar_box_v46_filters_change,
            help="Blocks intact-box mean-reversion fades when 1D ADX(14) > X unless Rule A exhaustion is active (22.0 = default, 0 = off).",
        )
        _sb_rk5, _sb_rk6 = st.columns(2)
        _sb_rk5.number_input(
            "Min TP1 R Floor",
            min_value=0.0,
            max_value=5.0,
            step=0.1,
            format="%.2f",
            key="sidebar_box_min_tp1_r",
            on_change=_on_sidebar_box_v46_filters_change,
            help="Promotes TP1 up to >= X * SL distance when TP2 >= X * SL; rejects cramped boxes where TP2 < X * SL (1.20 = default, 0 = off).",
        )
        _sb_rk6.number_input(
            "Max SL Cap %",
            min_value=0.0,
            max_value=12.0,
            step=0.5,
            format="%.1f",
            key="sidebar_box_max_sl_cap_pct",
            on_change=_on_sidebar_box_v46_filters_change,
            help="Far-SL tightener: caps overly wide Box SL distance at <= X% from entry (3.5 = default, 0 = off).",
        )
        st.checkbox(
            "Funding Skew Filter",
            key="sidebar_box_funding_filter",
            on_change=_on_sidebar_box_v46_filters_change,
            help="Blocks intact-box fades into crowded > ±0.03%/8h perpetual funding skew.",
        )
        daily_loss_pct_cfg = float(st.number_input(
            "Daily Loss %",
            min_value=0.0,
            max_value=50.0,
            step=0.5,
            format="%.1f",
            key="sidebar_daily_loss_pct",
            on_change=_on_sidebar_daily_loss_pct_change,
            help="Closes AutoTrade positions & locks day when realized/overall loss >= X% (0 = off). Note: the +10% daily profit exit guard has been removed.",
        ))
daily_profit_pct_cfg = float(_saved_profit_pct)

_live_regime_info = get_cached_market_regime()
_active_mode_strats = [selected_autotrade_mode]
_reg_lbl_raw = str(_live_regime_info.get("label", "RANGING / CHOP"))
_reg_tone = "bull" if "UP" in _reg_lbl_raw.upper() else ("bear" if "DOWN" in _reg_lbl_raw.upper() else "amber")
_sb_risk_v37 = float(_sb_tuning_saved.get("mtf_risk_pct", 3.0) or 3.0)
_sb_slot_v47 = float(_sb_tuning_saved.get("mtf_slot_margin_pct", 30.0) if _sb_tuning_saved.get("mtf_slot_margin_pct") is not None else 30.0)
_sb_maxlev_v50 = int(round(float(_sb_tuning_saved.get("mtf_max_leverage", 7.0) or 7.0)))
_sb_sd_v50 = int(round(float(_sb_tuning_saved.get("mtf_max_same_dir_slots", 1.0) or 0.0)))
_sb_eng_v50 = str(_sb_tuning_saved.get("mtf_entry_engine", "b1_1h200_e50slope") or "b1_1h200_e50slope").strip().lower()
_sb_slcap_v47 = float(_sb_tuning_saved.get("mtf_max_sl_cap_pct", 4.5) if _sb_tuning_saved.get("mtf_max_sl_cap_pct") is not None else 4.5)
_sb_atr_v37 = float(_sb_tuning_saved.get("mtf_sl_atr_buf", 0.50) or 0.50)
_sb_ext_v42 = float(_sb_tuning_saved.get("mtf_ext_atr_cap", 2.5) if _sb_tuning_saved.get("mtf_ext_atr_cap") is not None else 2.5)
_sb_cd_v42 = float(_sb_tuning_saved.get("mtf_sl_cooldown_days", 5.0) if _sb_tuning_saved.get("mtf_sl_cooldown_days") is not None else 5.0)
_sb_sc_v42 = "4H ST(10,3)" if str(_sb_tuning_saved.get("mtf_scale_out_mode", "supertrend_4h")) == "supertrend_4h" else "2x4H EMA50"
_sb_e200_v46 = "1D EMA50/200" if bool(_sb_tuning_saved.get("mtf_ema200_filter", True)) else "1D EMA50"
_sb_entry_hdr = (
    f"1H 200 EMA + 1H 50 Slope • ADX&ge;18 • {_sb_sc_v42} • Taker"
    if _sb_eng_v50 == "b1_1h200_e50slope"
    else f"{_sb_sc_v42} + {_sb_e200_v46} • ADX&ge;{float(_sb_tuning_saved.get('mtf_adx_min', 20.0)):g} • Taker"
)
_sb_slot_lbl = f" • <code>{_sb_slot_v47:g}% slot (2x–{_sb_maxlev_v50}x)</code>" if _sb_slot_v47 > 0 else f" • <code>&le;{_sb_maxlev_v50}x</code>"
_sb_sd_lbl = f" • <code>Max {_sb_sd_v50} Same-Dir</code>" if _sb_sd_v50 > 0 else ""
_sb_sl_lbl = f" • <code>SL&le;{_sb_slcap_v47:g}%</code>" if _sb_slcap_v47 > 0 else ""
_sb_strategy_slot.html(
    f'<div style="font-size:0.77rem;color:{_sb_sub};line-height:1.45;margin:4px 0 8px 0;">'
    f'<div>{ui_icons.orb_3d("blue", size=9)} <b style="color:{_sb_txt};">AutoTrade:</b> <code>{strategy_registry.active_autotrade_label()}</code> ({_sb_entry_hdr})</div>'
    f'<div style="margin-top:3px;">{ui_icons.orb_3d("bull", size=9)} <b style="color:{_sb_txt};">Sizing &amp; Guards:</b> <code>{_sb_risk_v37:.1f}% risk</code>{_sb_slot_lbl}{_sb_sd_lbl}{_sb_sl_lbl} • <code>45m-1h S/R + 1D Reload</code></div>'
    f'<div style="margin-top:3px;">{ui_icons.orb_3d("amber", size=9)} <b style="color:{_sb_txt};">{strategy_registry.active_manual_label()}:</b> <code>{"AutoTrade ON (All-12)" if box_autotrade_on else "Manual Only"}</code> (<code>{box_risk_pct_cfg:.1f}%</code> • <code>+{box_buf_pct_cfg:.2f}% buf</code>)</div>'
    f'<div style="margin-top:3px;">{ui_icons.orb_3d(_reg_tone, size=9)} <b style="color:{_sb_txt};">Market Trend:</b> <b style="color:{_sb_txt};">{ui_icons.strip_emojis(_reg_lbl_raw)}</b> '
    f'(<code>14d {_live_regime_info.get("median_14d_pct", 0.0):+.1f}%</code> • <code>2d {_live_regime_info.get("median_2d_pct", 0.0):+.1f}%</code>)</div>'
    f'<div style="margin-top:2px;font-size:0.71rem;">MTF backup: <code>backup/mtf-v38</code> • Daily +10% exit removed ({_sb_auto_loss:g}% SL stop active).</div>'
    f'</div>'
)

# Manual Trade Sidebar Toggle (default OFF, strictly Manual Only)
st.sidebar.markdown("---")
st.sidebar.html(
    ui_icons.heading_3d_html(
        "manual",
        f"Manual Trade ({strategy_registry.active_manual_label()})",
        size=22,
        font_size="0.98rem",
        text_color=_sb_txt,
        sub_color=_sb_sub,
        margin_top="2px",
        margin_bottom="4px",
    )
)
_disk_manual_enabled = bool(_auto_cfg.get("manual_trade_enabled", False))


def _on_sidebar_manual_trade_toggle_change():
    new_m_en = bool(st.session_state.get("sidebar_manual_trade_toggle", False))
    coindcx_engine.save_autotrade_config({"manual_trade_enabled": new_m_en})
    if not new_m_en and st.session_state.get("active_nav_section") == "🎯 Execute":
        st.session_state["active_nav_section"] = "⚡ Signals"
    get_cached_manual_signals_scan.clear()


manual_trade_enabled = st.sidebar.toggle(
    f"Enable Manual Trade ({strategy_registry.active_manual_label()})",
    value=_disk_manual_enabled,
    key="sidebar_manual_trade_toggle",
    on_change=_on_sidebar_manual_trade_toggle_change,
    help=f"Default OFF. Toggle ON to unlock manual Execute & Chart Quick-Execute for {strategy_registry.active_manual_label()} (NEVER AutoTraded).",
)
if manual_trade_enabled:
    st.sidebar.caption(
        f"**Manual Execute ON ({strategy_registry.active_manual_label()}):** `₹{margin_inr:,.0f}` cap @ `{leverage}x` • "
        f"`{box_risk_pct_cfg:.1f}% risk` • `+{box_buf_pct_cfg:.2f}% buf` • `+1R BE/+1.5R/+2R trail` (manual orders are never cancelled by daemon)."
    )
else:
    st.sidebar.caption(f"Manual Trade is **OFF** — only **{strategy_registry.active_autotrade_label()}** AutoTrade is active. Toggle ON anytime for **{strategy_registry.active_manual_label()}** manual execution.")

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
    st.sidebar.html(
        ui_icons.banner_3d_html(
            "lock",
            f"{_slot_max}-Slot Full ({_slot_cnt}/{_slot_max})",
            f"Active coin: {_slot_pairs_str}",
            tone="warning",
            is_light=_sb_is_light,
            compact=True,
        )
    )
    if st.sidebar.button("Release App Trade Lock", icon=":material/lock_open:", key="btn_clear_autotrade_lock", use_container_width=True):
        coindcx_engine.clear_autotrade_active_lock(sync_sheet=True)
        st.rerun()
elif _slot_cnt > 0:
    st.sidebar.html(
        ui_icons.banner_3d_html(
            "bull",
            f"Active ({_slot_cnt}/{_slot_max} Slots)",
            f"{_slot_pairs_str} • {_slot_max - _slot_cnt} Free",
            tone="info",
            is_light=_sb_is_light,
            compact=True,
        )
    )
    if st.sidebar.button("Clear Saved Lock", icon=":material/lock_open:", key="btn_clear_autotrade_lock", use_container_width=True):
        coindcx_engine.clear_autotrade_active_lock(sync_sheet=True)
        st.rerun()
else:
    st.sidebar.html(
        f'<div style="font-size:0.78rem;color:{_sb_sub};margin:4px 0 8px 0;">'
        f'{ui_icons.orb_3d("bull", size=9)} <b style="color:{_sb_txt};">App Slots Free (0/{_slot_max})</b> • AutoTrade: <b style="color:{_sb_txt};">{"ON" if autotrade_on else "OFF"}</b>'
        f'</div>'
    )

if st.session_state.get("_sb_autotrade_unlocked_msg"):
    st.sidebar.success(st.session_state.pop("_sb_autotrade_unlocked_msg"), icon=":material/check_circle:")

_dl_blocked_sb, _dl_msg_sb, _dl_info_sb = coindcx_engine.check_live_daily_loss_stop(wallet_data)
if _dl_blocked_sb:
    if _dl_info_sb.get("daily_session_locked"):
        _is_tp_lk_sb = (_dl_info_sb.get("lock_type") == "TP")
        st.sidebar.html(
            ui_icons.banner_3d_html(
                "bull" if _is_tp_lk_sb else "shield",
                "Daily Target Hit (Done for Day)" if _is_tp_lk_sb else "Daily SL Lock (Done for Day)",
                f"{_dl_info_sb.get('lock_reason', 'Trade resolved')} • Resets 05:30 IST",
                tone="success" if _is_tp_lk_sb else "danger",
                is_light=_sb_is_light,
                compact=True,
            )
        )
    else:
        st.sidebar.html(
            ui_icons.banner_3d_html(
                "shield",
                f"AutoTrade Locked ({daily_loss_pct_cfg:.1f}% Stop)",
                f"₹{float(_dl_info_sb.get('day_start_inr', 0.0)):,.0f} → ₹{float(_dl_info_sb.get('current_inr', 0.0)):,.0f}",
                tone="danger",
                is_light=_sb_is_light,
                compact=True,
            )
        )
if _dl_blocked_sb or (not _is_staging_env and not _is_experiment_env):
    if st.sidebar.button(
        "Unlock AutoTrade", icon=":material/lock_open:", key="btn_sidebar_unlock_autotrade",
        type="primary" if _dl_blocked_sb else "secondary", use_container_width=True,
        help=f"Unlocks AutoTrade when blocked until the 05:30 AM IST Box refresh (00:00 UTC) by the {_sb_auto_loss:g}% Daily Loss Stop by syncing today's start balance to your current {'Paper' if _is_staging_env else 'Futures'} Wallet.",
    ):
        _new_ds = coindcx_engine.unlock_autotrade_daily_loss_stop(wallet_data)
        st.session_state["_sb_autotrade_unlocked_msg"] = f"Unlocked! Start wallet synced to ₹{float(_new_ds['inr']):,.2f}"
        get_cached_signals_scan.clear()
        st.rerun()

with st.sidebar.expander("Watchlist & Tools", expanded=False, icon=":material/tune:"):
    _saved_email_on = bool(_auto_cfg.get("email_alerts_enabled", False if (_is_staging_env or _is_experiment_env) else True))
    if not _is_staging_env and not _is_experiment_env:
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
            help="Persisted across logins & restarts.",
        )
    else:
        monitor_on = False
    monitor_strategy_ids = [strategy_registry.UI_AUTOTRADE_MODE]
    if box_autotrade_on and "box_theory" not in monitor_strategy_ids:
        monitor_strategy_ids.append("box_theory")
    _default_watch = list(coindcx_engine.HIGH_VOL_FUTURES_UNIVERSE)
    monitor_pairs = st.multiselect(
        f"Watchlist ({strategy_registry.active_manual_label()})",
        GLOBAL_FUTURES_PAIRS,
        default=[p for p in _default_watch if p in GLOBAL_FUTURES_PAIRS],
        key="monitor_pairs"
    )
    if not _is_staging_env and not _is_experiment_env:
        if st.button("Send Test Email", icon=":material/mail:", key="btn_send_test_email", use_container_width=True):
            test_ticker = get_cached_ticker(st.session_state.selected_pair)
            ok, msg = send_test_trade_email(st.session_state.selected_pair, test_ticker.get("last_price", 100.0), margin_inr)
            (st.success if ok else st.error)(msg)
        if st.button("Test Google Sheet Log", icon=":material/description:", key="btn_test_sheet_sidebar", use_container_width=True):
            ok, msg = log_trade_to_google_sheet({
                "timestamp": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
                "pair": st.session_state.selected_pair,
                "signal": "BUY", "entry": 100.0, "stop_loss": 95.0, "tp1": 105.0, "tp2": 110.0,
                "crypto_qty": 1.0, "margin_inr": margin_inr, "leverage": leverage,
                "profit_tp1_inr": 500.0, "loss_sl_inr": 500.0
            }, return_details=True)
            (st.success if ok else st.error)(msg)
        if st.button(
            "Test Live Order Canary (-35% + Auto-Cancel)",
            icon=":material/verified:",
            key="btn_run_live_canary_sidebar",
            use_container_width=True,
            help="Places a minimal-margin (~₹645 @ 4x) passive BUY limit order -35% below live market price (0% fill risk), verifies CoinDCX leverage sync + order ID, and immediately cancels & verifies 0 open orders.",
        ):
            _c_res = coindcx_engine.run_live_order_canary_test()
            if _c_res.get("ok"):
                st.success(
                    f"Canary Verified ({_c_res.get('pair')}): BUY {_c_res.get('quantity')} @ ${_c_res.get('price')} "
                    f"(-{_c_res.get('discount_pct')}%) • ₹{_c_res.get('margin_inr')} margin @ {_c_res.get('leverage')}x "
                    f"({_c_res.get('leverage_sync')}) • Cancelled & verified in {_c_res.get('elapsed_ms')}ms!"
                )
            else:
                st.warning(f"Canary Notice: {_c_res.get('error')}")
        _seen_list = coindcx_engine._PERSIST.get("seen_coindcx_ips") or []
        _pinned_ip_str = coindcx_engine._PERSIST.get("pinned_ip") or (", ".join(_seen_list) if _seen_list else "Scanning...")
        _verified_badge = "Verified" if coindcx_engine._PERSIST.get("session_verified") else "Not Allowlisted"
        st.caption(f"**Server Outbound IP(s):** `{_pinned_ip_str}` ({_verified_badge})")
        st.caption("**Permanent Static IP Proxy:** `35.230.95.39` (Auto-Active)")
    if st.button("Lock Session", icon=":material/lock:", use_container_width=True):
        st.session_state.authenticated = False
        st.rerun()

is_light_theme = "Light" in chart_theme
_bg_data_uri = ui_icons.load_bg_data_uri(is_light_theme, compact=False)
_bg_compact_uri = ui_icons.load_bg_data_uri(is_light_theme, compact=True) or _bg_data_uri
_spinner_3d_uri = ui_icons.load_favicon_data_uri()

if is_light_theme:
    bg_main = "#eef2f7"
    card_bg = "rgba(255, 255, 255, 0.84)"
    card_bg_solid = "#ffffff"
    sidebar_bg = "rgba(248, 250, 252, 0.90)"
    header_bg = "rgba(248, 250, 252, 0.80)"
    card_border = "rgba(148, 163, 184, 0.42)"
    text_color = "#0f172a"
    subtext_color = "#475569"
    banner_bg = "rgba(241, 245, 249, 0.92)"
    plot_paper = "rgba(255, 255, 255, 0.92)"
    plot_bg = "rgba(248, 250, 252, 0.88)"
    plot_grid = "#e2e8f0"
    axis_font = "#334155"
    candle_up = "#089981"
    candle_down = "#f23645"
    nav_bg = "#ffffff"
    btn_hover_bg = "#eff6ff"
    btn_border = "#cbd5e1"
    nav_active_bg = "#2563eb"
    nav_active_txt = "#ffffff"
    overlay_bg = "rgba(241, 245, 249, 0.56)"
    overlay_card_bg = "rgba(255, 255, 255, 0.92)"
    card_shadow = "0 8px 24px rgba(15, 23, 42, 0.08), inset 0 1px 0 rgba(255, 255, 255, 0.75)"
    _scrim_css = "linear-gradient(180deg, rgba(248,250,252,0.44) 0%, rgba(241,245,249,0.54) 55%, rgba(248,250,252,0.64) 100%)"
else:
    bg_main = "#070b14"
    card_bg = "rgba(13, 21, 36, 0.80)"
    card_bg_solid = "#101827"
    sidebar_bg = "rgba(9, 15, 27, 0.88)"
    header_bg = "rgba(8, 13, 24, 0.76)"
    card_border = "rgba(148, 163, 184, 0.22)"
    text_color = "#f8fafc"
    subtext_color = "#94a3b8"
    banner_bg = "rgba(20, 31, 52, 0.86)"
    plot_paper = "rgba(13, 21, 36, 0.88)"
    plot_bg = "rgba(9, 14, 25, 0.82)"
    plot_grid = "#1e293b"
    axis_font = "#94a3b8"
    candle_up = "#10b981"
    candle_down = "#ef4444"
    nav_bg = "#131e33"
    btn_hover_bg = "#1e2f4d"
    btn_border = "rgba(148, 163, 184, 0.28)"
    nav_active_bg = "#2563eb"
    nav_active_txt = "#ffffff"
    overlay_bg = "rgba(6, 11, 22, 0.54)"
    overlay_card_bg = "rgba(13, 21, 36, 0.92)"
    card_shadow = "0 10px 30px rgba(0, 0, 0, 0.40), inset 0 1px 0 rgba(255, 255, 255, 0.06)"
    _scrim_css = "linear-gradient(180deg, rgba(6,11,22,0.46) 0%, rgba(7,12,24,0.56) 55%, rgba(6,11,22,0.68) 100%)"

_app_bg_wide_css = (
    f"background-image: {_scrim_css}, url('{_bg_data_uri}') !important;"
    if _bg_data_uri
    else f"background-color: {bg_main} !important;"
)
_app_bg_compact_css = (
    f"background-image: {_scrim_css}, url('{_bg_compact_uri}') !important;"
    if _bg_compact_uri
    else f"background-color: {bg_main} !important;"
)

# ----------------- RESPONSIVE CSS (3D BULL/BEAR BACKDROP + FROSTED GLASS + 3D SPINNING OVERLAY) -----------------
st.html(f"""
<style>
    /* Global Fixed 3D Bull/Bear Backdrop via ::before (zero iOS Safari zoom bugs + responsive desktop/tablet/mobile framing!) */
    html, body, .stApp {{
        overflow-x: hidden !important;
        max-width: 100vw !important;
        background-color: {bg_main} !important;
        color: {text_color} !important;
    }}
    .stApp::before {{
        content: "";
        position: fixed;
        inset: 0;
        z-index: 0;
        pointer-events: none;
        {_app_bg_wide_css}
        background-size: cover !important;
        background-position: center center !important;
        background-repeat: no-repeat !important;
    }}
    @media (max-width: 1180px), (max-aspect-ratio: 4/3) {{
        .stApp::before {{
            {_app_bg_compact_css}
            background-size: cover !important;
            background-position: center center !important;
        }}
    }}
    [data-testid="stAppViewContainer"],
    [data-testid="stMain"],
    [data-testid="stMainBlockContainer"],
    .main {{
        position: relative;
        z-index: 1;
        background: transparent !important;
        color: {text_color} !important;
    }}
    header[data-testid="stHeader"] {{
        background: {header_bg} !important;
        backdrop-filter: blur(12px) !important;
        -webkit-backdrop-filter: blur(12px) !important;
        color: {text_color} !important;
        border-bottom: 1px solid {card_border} !important;
    }}
    header[data-testid="stHeader"] button,
    header[data-testid="stHeader"] span,
    header[data-testid="stHeader"] svg {{
        color: {text_color} !important;
        fill: {text_color} !important;
    }}
    [data-testid="stStatusWidget"] {{
        background: {card_bg_solid} !important;
        color: {text_color} !important;
        border: 1px solid {card_border} !important;
        border-radius: 999px !important;
        padding: 2px 10px !important;
    }}
    [data-testid="stStatusWidget"] span,
    [data-testid="stStatusWidget"] label,
    [data-testid="stStatusWidget"] button {{
        color: {text_color} !important;
    }}

    /* Full-Page Frosted 3D Spinning Bull/Bear Loading Overlay (replaces jarring dark scan bar!) */
    @keyframes bullBearSpin3D {{
        0% {{ transform: perspective(520px) rotateY(0deg) scale(1); }}
        50% {{ transform: perspective(520px) rotateY(180deg) scale(1.07); }}
        100% {{ transform: perspective(520px) rotateY(360deg) scale(1); }}
    }}
    div[data-testid="stSpinner"] {{
        position: fixed !important;
        inset: 0 !important;
        z-index: 999999 !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        background: {overlay_bg} !important;
        backdrop-filter: blur(8px) !important;
        -webkit-backdrop-filter: blur(8px) !important;
        margin: 0 !important;
        padding: 16px !important;
    }}
    div[data-testid="stSpinner"] > div {{
        display: flex !important;
        flex-direction: column !important;
        align-items: center !important;
        justify-content: center !important;
        gap: 12px !important;
        background: {overlay_card_bg} !important;
        border: 1px solid {'rgba(37,99,235,0.28)' if is_light_theme else 'rgba(56,189,248,0.32)'} !important;
        border-radius: 18px !important;
        padding: 24px 34px !important;
        box-shadow: {'0 18px 44px rgba(15,23,42,0.16)' if is_light_theme else '0 22px 54px rgba(0,0,0,0.62)'} !important;
        max-width: 340px !important;
        text-align: center !important;
    }}
    div[data-testid="stSpinner"] > div::before {{
        content: "";
        display: block;
        width: 58px;
        height: 58px;
        border-radius: 50%;
        background-image: url('{_spinner_3d_uri}');
        background-size: cover;
        background-position: center;
        box-shadow: 0 0 22px rgba(16, 185, 129, 0.42), 0 0 22px rgba(239, 68, 68, 0.36);
        animation: bullBearSpin3D 1.6s cubic-bezier(0.45, 0.05, 0.55, 0.95) infinite;
    }}
    div[data-testid="stSpinner"] i,
    div[data-testid="stSpinner"] svg,
    div[data-testid="stSpinner"] [data-testid="stSpinnerIcon"],
    div[data-testid="stSpinner"] [role="progressbar"] {{
        display: none !important;
    }}
    div[data-testid="stSpinner"] p,
    div[data-testid="stSpinner"] span {{
        color: {text_color} !important;
        font-weight: 700 !important;
        font-size: 0.92rem !important;
        margin: 0 !important;
    }}

    /* Left Sidebar Frosted Glass Synchronization (Dark & Crisp Light Mode) */
    section[data-testid="stSidebar"] {{
        background: {sidebar_bg} !important;
        backdrop-filter: blur(16px) !important;
        -webkit-backdrop-filter: blur(16px) !important;
        color: {text_color} !important;
        border-right: 1px solid {card_border} !important;
    }}
    section[data-testid="stSidebar"] > div,
    div[data-testid="stSidebarContent"],
    div[data-testid="stSidebarUserContent"] {{
        background: transparent !important;
        color: {text_color} !important;
    }}
    /* Keep the long sidebar scrollable (desktop, touch & trackpad) */
    div[data-testid="stSidebarContent"] {{
        height: 100% !important;
        max-height: 100vh !important;
        overflow-y: auto !important;
        overflow-x: hidden !important;
        overscroll-behavior: contain !important;
        -webkit-overflow-scrolling: touch !important;
        padding-bottom: 4rem !important;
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
        padding-top: 4.4rem !important;
        padding-bottom: 2.5rem !important;
        padding-left: 1rem !important;
        padding-right: 1rem !important;
        max-width: 1420px !important;
        overflow-x: hidden !important;
    }}
    div[data-testid="stTooltipContent"],
    div[data-testid="stTooltipContent"] *,
    div[data-baseweb="tooltip"] > div,
    [role="tooltip"],
    [role="tooltip"] * {{
        background-color: #0f172a !important;
        color: #f8fafc !important;
        -webkit-text-fill-color: #f8fafc !important;
    }}

    /* =========================================================================
       SECTION DROPDOWN BAR & FROSTED GLASS CONTAINERS
       ========================================================================= */
    .st-key-nav_dropdown_shell {{
        background: {card_bg} !important;
        backdrop-filter: blur(14px) !important;
        -webkit-backdrop-filter: blur(14px) !important;
        border: 1px solid {card_border} !important;
        border-radius: 12px !important;
        padding: 8px 12px !important;
        margin: 8px 0 12px 0 !important;
        box-shadow: {card_shadow} !important;
    }}
    .st-key-active_nav_section div[data-baseweb="select"] > div {{
        background: {nav_bg} !important;
        border: 1px solid {'rgba(37, 99, 235, 0.40)' if is_light_theme else 'rgba(56, 189, 248, 0.35)'} !important;
        border-radius: 9px !important;
        font-weight: 700 !important;
        min-height: 40px !important;
    }}
    div[data-testid="stVerticalBlockBorderWrapper"] {{
        background: {card_bg} !important;
        backdrop-filter: blur(12px) !important;
        -webkit-backdrop-filter: blur(12px) !important;
        border-color: {card_border} !important;
        border-radius: 12px !important;
        box-shadow: {card_shadow} !important;
    }}

    /* Unified Theme-Synced Secondary & Primary Buttons across ALL button types (Main, Sidebar, Download, Form, Uploader) */
    .stButton > button[kind="secondary"],
    .stButton > button:not([kind="primary"]),
    .stDownloadButton > button,
    div[data-testid="stFileUploader"] button,
    button[data-testid="stBaseButton-secondary"],
    button[data-testid="stBaseButton-secondaryFormSubmit"],
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"],
    section[data-testid="stSidebar"] .stButton > button:not([kind="primary"]) {{
        background: {nav_bg} !important;
        background-color: {nav_bg} !important;
        color: {text_color} !important;
        border: 1px solid {btn_border} !important;
        font-weight: 700 !important;
        border-radius: 9px !important;
        box-shadow: {'0 2px 8px rgba(15,23,42,0.06)' if is_light_theme else '0 3px 10px rgba(0,0,0,0.32)'} !important;
        transition: all 0.16s ease !important;
    }}
    .stButton > button[kind="secondary"] p,
    .stButton > button[kind="secondary"] span,
    .stButton > button:not([kind="primary"]) p,
    .stButton > button:not([kind="primary"]) span,
    .stDownloadButton > button p,
    .stDownloadButton > button span,
    div[data-testid="stFileUploader"] button p,
    div[data-testid="stFileUploader"] button span,
    button[data-testid="stBaseButton-secondary"] p,
    button[data-testid="stBaseButton-secondary"] span,
    button[data-testid="stBaseButton-secondary"] svg,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] p,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] span {{
        color: {text_color} !important;
        fill: {text_color} !important;
        font-weight: 700 !important;
    }}
    .stButton > button[kind="secondary"]:hover,
    .stButton > button:not([kind="primary"]):hover,
    .stDownloadButton > button:hover,
    div[data-testid="stFileUploader"] button:hover,
    button[data-testid="stBaseButton-secondary"]:hover,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"]:hover {{
        border-color: #2563eb !important;
        background: {btn_hover_bg} !important;
        background-color: {btn_hover_bg} !important;
        color: {text_color} !important;
        transform: translateY(-1px);
    }}
    .stButton > button[kind="secondary"]:active,
    .stButton > button[kind="secondary"]:focus,
    button[data-testid="stBaseButton-secondary"]:active,
    button[data-testid="stBaseButton-secondary"]:focus {{
        border-color: #2563eb !important;
        background: {btn_hover_bg} !important;
        color: {text_color} !important;
    }}
    .stButton > button[kind="primary"],
    .stFormSubmitButton > button,
    button[data-testid="stBaseButton-primary"],
    button[data-testid="stBaseButton-primaryFormSubmit"],
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {{
        background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%) !important;
        background-color: #2563eb !important;
        color: #ffffff !important;
        border: 1px solid #60a5fa !important;
        font-weight: 700 !important;
        border-radius: 9px !important;
        box-shadow: 0 4px 14px rgba(37, 99, 235, 0.36) !important;
        transition: all 0.16s ease !important;
    }}
    .stButton > button[kind="primary"] p,
    .stButton > button[kind="primary"] span,
    .stButton > button[kind="primary"] svg,
    .stFormSubmitButton > button p,
    .stFormSubmitButton > button span,
    button[data-testid="stBaseButton-primary"] p,
    button[data-testid="stBaseButton-primary"] span,
    button[data-testid="stBaseButton-primary"] svg,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] p,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] span {{
        color: #ffffff !important;
        fill: #ffffff !important;
        font-weight: 700 !important;
    }}
    .stButton > button[kind="primary"]:hover,
    .stFormSubmitButton > button:hover,
    button[data-testid="stBaseButton-primary"]:hover {{
        background: linear-gradient(135deg, #1d4ed8 0%, #1e40af 100%) !important;
        border-color: #93c5fd !important;
        transform: translateY(-1px);
        box-shadow: 0 6px 18px rgba(37, 99, 235, 0.48) !important;
    }}
    .stButton > button:disabled,
    button[data-testid="stBaseButton-secondary"]:disabled {{
        opacity: 0.55 !important;
        background: {banner_bg} !important;
        color: {subtext_color} !important;
        border-color: {card_border} !important;
    }}

    /* Pro Terminal Cards & Badges */
    .pro-card {{
        background: {card_bg};
        backdrop-filter: blur(12px);
        -webkit-backdrop-filter: blur(12px);
        border: 1px solid {card_border};
        border-radius: 12px;
        padding: 11px 15px;
        box-sizing: border-box;
        width: 100%;
        box-shadow: {card_shadow};
    }}
    .badge-live {{
        background-color: {'rgba(220,252,231,0.92)' if is_light_theme else 'rgba(16,185,129,0.18)'};
        color: {'#15803d' if is_light_theme else '#34d399'};
        border: 1px solid {'#86efac' if is_light_theme else 'rgba(16,185,129,0.40)'};
        font-weight: 700;
        padding: 2px 9px;
        border-radius: 12px;
        font-size: 0.72rem;
        display: inline-flex;
        align-items: center;
        gap: 5px;
    }}
    .badge-funding-pos {{
        background-color: {'rgba(236,253,245,0.92)' if is_light_theme else 'rgba(16,185,129,0.14)'};
        color: {'#059669' if is_light_theme else '#34d399'};
        font-weight: 600;
        padding: 2px 7px;
        border-radius: 6px;
        font-size: 0.72rem;
    }}
    .badge-funding-neg {{
        background-color: {'rgba(255,241,242,0.92)' if is_light_theme else 'rgba(244,63,94,0.16)'};
        color: {'#e11d48' if is_light_theme else '#fb7185'};
        font-weight: 600;
        padding: 2px 7px;
        border-radius: 6px;
        font-size: 0.72rem;
    }}
    .badge-buy {{
        background-color: {'rgba(220,252,231,0.94)' if is_light_theme else 'rgba(16,185,129,0.20)'};
        color: {'#16a34a' if is_light_theme else '#34d399'};
        border: 1px solid {'#86efac' if is_light_theme else '#059669'};
        font-weight: 700;
        padding: 3px 10px;
        border-radius: 6px;
        font-size: 0.82rem;
    }}
    .badge-sell {{
        background-color: {'rgba(254,226,226,0.94)' if is_light_theme else 'rgba(239,68,68,0.20)'};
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
        backdrop-filter: blur(12px);
        -webkit-backdrop-filter: blur(12px);
        border: 1px solid {card_border};
        border-radius: 10px;
        padding: 9px 11px;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        box-shadow: {card_shadow};
    }}
    div[data-testid="stMetric"] {{
        background: {card_bg};
        backdrop-filter: blur(12px);
        -webkit-backdrop-filter: blur(12px);
        border: 1px solid {card_border};
        border-radius: 10px;
        padding: 9px 11px !important;
        box-shadow: {card_shadow};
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

    /* High-contrast text for Widget Labels, Markdown, Captions, Expanders, Selectboxes & Inputs */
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
        background: {card_bg} !important;
        backdrop-filter: blur(12px) !important;
        -webkit-backdrop-filter: blur(12px) !important;
        color: {text_color} !important;
        border-color: {card_border} !important;
        border-radius: 10px !important;
    }}
    div[data-testid="stAlert"],
    div[data-testid="stAlertContainer"],
    div[data-testid="stAlert"] > div {{
        background: {banner_bg} !important;
        background-color: {banner_bg} !important;
        backdrop-filter: blur(12px) !important;
        -webkit-backdrop-filter: blur(12px) !important;
        color: {text_color} !important;
        border: 1px solid {card_border} !important;
        border-radius: 10px !important;
    }}
    div[data-testid="stAlert"] > div {{
        border: none !important;
    }}
    div[data-testid="stBottom"],
    div[data-testid="stBottom"] > div,
    div[data-testid="stBottomBlockContainer"] {{
        background: transparent !important;
        background-color: transparent !important;
    }}
    div[data-testid="stChatInput"],
    div[data-testid="stChatInput"] > div,
    div[data-testid="stChatInput"] textarea {{
        background: {card_bg_solid if is_light_theme else nav_bg} !important;
        background-color: {card_bg_solid if is_light_theme else nav_bg} !important;
        color: {text_color} !important;
        -webkit-text-fill-color: {text_color} !important;
        border-color: {card_border} !important;
    }}
    div[data-testid="stChatInput"] textarea::placeholder {{
        color: {subtext_color} !important;
        -webkit-text-fill-color: {subtext_color} !important;
        opacity: 0.85 !important;
    }}
    div[data-testid="stChatInput"] button {{
        background: transparent !important;
        color: {text_color} !important;
    }}
    div[data-testid="stChatInput"] button svg {{
        fill: {text_color} !important;
        color: {text_color} !important;
    }}
    div[data-testid="stSelectbox"] div[data-baseweb="select"] > div,
    div[data-testid="stMultiSelect"] div[data-baseweb="select"] > div,
    section[data-testid="stSidebar"] div[data-baseweb="select"] > div,
    div[data-baseweb="select"] > div,
    div[data-testid="stSelectbox"] div[role="group"],
    div[data-testid="stMultiSelect"] div[role="group"],
    .react-aria-ComboBox div[role="group"],
    div[data-baseweb="input"],
    div[data-baseweb="base-input"],
    div[data-testid="stNumberInputContainer"],
    div[data-testid="stTextInputRootElement"],
    button[data-testid="stNumberInputStepDown"],
    button[data-testid="stNumberInputStepUp"] {{
        background: {card_bg_solid if is_light_theme else nav_bg} !important;
        background-color: {card_bg_solid if is_light_theme else nav_bg} !important;
        color: {text_color} !important;
        border: 1px solid {card_border} !important;
        border-radius: 8px !important;
    }}
    div[data-baseweb="select"] > div > div,
    div[data-testid="stSelectbox"] div[role="group"] > div,
    div[data-testid="stMultiSelect"] div[role="group"] > div {{
        background: transparent !important;
        background-color: transparent !important;
        color: {text_color} !important;
    }}
    div[data-baseweb="select"] span,
    div[data-baseweb="select"] input,
    div[data-baseweb="select"] svg,
    div[data-testid="stSelectbox"] div[role="group"] input,
    div[data-testid="stSelectbox"] div[role="group"] span,
    div[data-testid="stSelectbox"] div[role="group"] button,
    div[data-testid="stSelectbox"] div[role="group"] svg,
    div[data-testid="stMultiSelect"] div[role="group"] input,
    div[data-testid="stMultiSelect"] div[role="group"] button,
    div[data-testid="stMultiSelect"] div[role="group"] svg,
    .react-aria-ComboBox input,
    .react-aria-ComboBox svg,
    div[data-baseweb="input"] input,
    div[data-baseweb="base-input"] input,
    div[data-testid="stNumberInput"] input,
    div[data-testid="stTextInput"] input,
    textarea,
    button[data-testid="stNumberInputStepDown"] svg,
    button[data-testid="stNumberInputStepUp"] svg {{
        background-color: transparent !important;
        color: {text_color} !important;
        fill: {text_color} !important;
        -webkit-text-fill-color: {text_color} !important;
        caret-color: {text_color} !important;
    }}
    span[data-baseweb="tag"],
    div[data-testid="stMultiSelect"] span[data-tag],
    div[data-testid="stMultiSelect"] span[role="button"],
    div[data-testid="stMultiSelect"] [data-testid="stMultiSelectTag"] {{
        background-color: #2563eb !important;
        color: #ffffff !important;
    }}
    span[data-baseweb="tag"] span,
    span[data-baseweb="tag"] svg,
    div[data-testid="stMultiSelect"] span[data-tag],
    div[data-testid="stMultiSelect"] span[data-tag] span,
    div[data-testid="stMultiSelect"] span[data-tag] button,
    div[data-testid="stMultiSelect"] span[data-tag] svg,
    section[data-testid="stSidebar"] div[data-testid="stMultiSelect"] span[data-tag] span,
    section[data-testid="stSidebar"] div[data-testid="stMultiSelect"] span[data-tag] svg,
    div[data-testid="stMultiSelect"] [data-testid="stMultiSelectTag"] span,
    div[data-testid="stMultiSelect"] [data-testid="stMultiSelectTag"] svg {{
        color: #ffffff !important;
        fill: #ffffff !important;
        -webkit-text-fill-color: #ffffff !important;
    }}
    div[data-baseweb="input"] input::placeholder,
    div[data-testid="stTextInput"] input::placeholder {{
        color: {subtext_color} !important;
        -webkit-text-fill-color: {subtext_color} !important;
        opacity: 0.85 !important;
    }}
    div[data-baseweb="popover"] div,
    div[data-testid="stSelectboxVirtualDropdown"],
    div[role="listbox"],
    ul[role="listbox"],
    div[role="option"],
    li[role="option"] {{
        background-color: {card_bg_solid} !important;
        color: {text_color} !important;
    }}
    div[role="option"]:hover,
    div[role="option"][data-focused="true"],
    li[role="option"]:hover {{
        background-color: {'#e2e8f0' if is_light_theme else '#1e293b'} !important;
    }}
    /* Crisp Light Theme overrides for Metric Delta Pills, Toggles (BaseWeb + React Aria), Sliders & Tabs */
    {'''
    div[data-testid="stMetricDelta"] {
        background-color: rgba(241, 245, 249, 0.95) !important;
        border: 1px solid #cbd5e1 !important;
        border-radius: 999px !important;
        padding: 1px 8px !important;
        width: fit-content !important;
    }
    div[data-testid="stMetricDelta"] > div,
    div[data-testid="stMetricDelta"] span,
    div[data-testid="stMetricDelta"] p {
        color: #0f172a !important;
        font-weight: 700 !important;
    }
    div[data-testid="stMetricDelta"] svg {
        fill: #0f766e !important;
    }
    div[data-testid="stCheckbox"] label > div:first-of-type,
    section[data-testid="stSidebar"] div[data-testid="stCheckbox"] label > div:first-of-type,
    label[data-baseweb="checkbox"] > div:first-of-type {
        background: #94a3b8 !important;
        background-color: #94a3b8 !important;
        border: 1px solid #64748b !important;
    }
    div[data-testid="stCheckbox"] label[data-selected="true"] > div:first-of-type,
    div[data-testid="stCheckbox"] label:has(input:checked) > div:first-of-type,
    section[data-testid="stSidebar"] div[data-testid="stCheckbox"] label[data-selected="true"] > div:first-of-type,
    section[data-testid="stSidebar"] div[data-testid="stCheckbox"] label:has(input:checked) > div:first-of-type,
    label[data-baseweb="checkbox"]:has(input:checked) > div:first-of-type {
        background: #2563eb !important;
        background-color: #2563eb !important;
        border-color: #1d4ed8 !important;
    }
    div[data-testid="stCheckbox"] label > div:first-of-type > div,
    section[data-testid="stSidebar"] div[data-testid="stCheckbox"] label > div:first-of-type > div,
    label[data-baseweb="checkbox"] > div:first-of-type > div {
        background: #ffffff !important;
        background-color: #ffffff !important;
        box-shadow: 0 1px 3px rgba(15,23,42,0.40) !important;
    }
    div[data-testid="stTabs"] button p {
        color: #334155 !important;
        font-weight: 700 !important;
    }
    div[data-testid="stTabs"] button[aria-selected="true"] p {
        color: #2563eb !important;
    }
    ''' if is_light_theme else ''}

    /* Pro Terminal Native HTML Tables (Frosted Glass Dark & Crisp Light Mode) */
    .pro-table-wrap {{
        width: 100%;
        overflow-x: auto;
        background: {card_bg};
        backdrop-filter: blur(12px);
        -webkit-backdrop-filter: blur(12px);
        border: 1px solid {card_border};
        border-radius: 12px;
        margin-top: 6px;
        margin-bottom: 12px;
        box-shadow: {card_shadow};
    }}
    table.pro-table {{
        width: 100%;
        border-collapse: collapse;
        font-size: 0.81rem;
        color: {text_color};
        background: transparent;
    }}
    table.pro-table thead th {{
        background: {banner_bg};
        color: {subtext_color};
        font-weight: 700;
        text-align: left;
        padding: 9px 9px;
        border-bottom: 1px solid {card_border};
        white-space: nowrap;
        font-size: 0.75rem;
        text-transform: uppercase;
        letter-spacing: 0.025em;
    }}
    table.pro-table tbody td {{
        padding: 8px 9px;
        border-bottom: 1px solid {card_border};
        color: {text_color};
        white-space: nowrap;
        font-weight: 600;
    }}
    table.pro-table tbody tr:hover td {{
        background: {'rgba(37,99,235,0.06)' if is_light_theme else 'rgba(56,189,248,0.08)'};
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
       ========================================================================= */
    @media only screen and (max-width: 768px) {{
        .block-container {{
            padding: 3.6rem 0.55rem 2rem 0.55rem !important;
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

if not st.session_state.get("_main_fav_synced"):
    st.session_state["_main_fav_synced"] = True
    _inject_browser_favicon()

# ==============================================================================
# 1. UNIFIED TOP BAR: SECTION DROPDOWN (LEFT) + TOTAL PNL (UPPER-RIGHT) + THEME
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

if (not _is_staging_env) and (not _is_experiment_env) and not wallet_data.get("is_live_api"):
    coindcx_engine._trigger_bg_wallet_refresh()
    coindcx_engine._trigger_bg_positions_refresh()

ticker = get_cached_ticker(selected_pair)
live_price = float(ticker.get("last_price", 0.0))


def _toggle_ui_theme():
    cur_t = str(st.session_state.get("sidebar_chart_theme_select", "Dark Pro Terminal"))
    st.session_state["sidebar_chart_theme_select"] = (
        "Dark Pro Terminal" if "Light" in cur_t else "Crisp Light Theme"
    )


_visible_nav = list(NAV_SECTIONS) if manual_trade_enabled else [s for s in NAV_SECTIONS if s != "🎯 Execute"]
if st.session_state.get("active_nav_section") not in _visible_nav:
    st.session_state.active_nav_section = "🧪 Backtest" if _is_experiment_env else _visible_nav[0]

_top_nav_col, _top_pnl_col, _top_theme_col = st.columns([1.55, 1.15, 0.34], vertical_alignment="center")
with _top_nav_col:
    with st.container(key="nav_dropdown_shell"):
        _nav_ic_col, _nav_sel_col = st.columns([0.45, 5.55], vertical_alignment="center")
        _cur_nav_key = st.session_state.get("active_nav_section", _visible_nav[0])
        with _nav_ic_col:
            st.html(
                f'<div style="display:flex;align-items:center;justify-content:center;">'
                f'{ui_icons.icon_3d(ui_icons.NAV_SECTION_ICON.get(_cur_nav_key, "signals"), size=30, margin_right=0)}'
                f'</div>'
            )
        with _nav_sel_col:
            active_section = st.selectbox(
                "Navigate Section",
                _visible_nav,
                format_func=lambda s: ui_icons.NAV_SECTION_DISPLAY.get(s, s),
                label_visibility="collapsed",
                key="active_nav_section",
            )


@st.fragment(run_every="30s")
def render_unified_live_pnl_header():
    _is_paper_hdr = bool(_is_staging_env or _is_experiment_env)
    _pnl_tile_title = "PAPER TRADE PNL" if _is_paper_hdr else "TOTAL PNL"
    live_positions = (
        coindcx_engine.get_staging_paper_positions()
        if _is_paper_hdr
        else (get_cached_positions() or [])
    )
    if live_positions:
        total_pnl_inr = sum(float(p.get("pnl_inr", 0.0) or 0.0) for p in live_positions)
        total_margin_inr = sum(float(p.get("locked_margin_inr", 0.0) or 0.0) for p in live_positions)
        if len(live_positions) == 1:
            p0 = live_positions[0]
            roe_pct = float(p0.get("roe_pct", 0.0) or 0.0)
            pos_tag = f"{clean_sym(p0['pair'])} {p0['direction']} {p0['leverage']}x"
            right_meta = f"Entry: {fmt_px(float(p0['entry_price']))}"
        else:
            roe_pct = (total_pnl_inr / total_margin_inr * 100.0) if total_margin_inr > 0 else 0.0
            syms_s = ", ".join(clean_sym(p["pair"]) for p in live_positions[:3])
            pos_tag = f"{len(live_positions)} {'OPEN' if _is_paper_hdr else 'LIVE'} ({syms_s})"
            right_meta = f"Margin: ₹{total_margin_inr:,.0f}"
        pnl_col = "#10b981" if total_pnl_inr >= 0 else "#ef4444"
        pnl_sgn = "+" if total_pnl_inr >= 0 else ""
        orb_t = "bull" if total_pnl_inr >= 0 else "bear"
        st.html(f"""
            <div class="pro-card" style="border-color:{pnl_col};padding:8px 13px;">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
                    <span style="font-weight:700;color:{pnl_col};font-size:0.74rem;display:inline-flex;align-items:center;gap:5px;">
                        {ui_icons.orb_3d(orb_t, size=8)} {_pnl_tile_title} • {pos_tag}
                    </span>
                    <span style="font-size:0.72rem;color:{subtext_color};">{right_meta}</span>
                </div>
                <div style="margin-top:2px;display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;">
                    <span style="font-size:1.18rem;font-weight:800;color:{pnl_col};">{pnl_sgn}₹{total_pnl_inr:,.2f}</span>
                    <span style="font-size:0.82rem;font-weight:700;color:{pnl_col};">({pnl_sgn}{roe_pct:.2f}% ROE)</span>
                </div>
            </div>
        """)
    else:
        pos = st.session_state.active_position
        if pos and pos.get("status") in ("LIVE_FILLED", "PAPER_FILLED"):
            p_pair = pos.get("pair") or selected_pair
            p_sym = clean_sym(p_pair)
            p_lp = float((get_cached_ticker(p_pair) or {}).get("last_price", 0.0) or 0.0)
            entry_p = float(pos.get("entry", 0.0) or 0.0)
            qty = float(pos.get("crypto_qty", 0.0) or 0.0)
            pos_dir = pos.get("direction") or pos.get("signal", "BUY")
            is_buy = str(pos_dir).upper() in ("BUY", "LONG")
            u_inr = float(pos.get("usd_inr", 85.0) or 85.0)
            m_inr = float(pos.get("margin_inr", 100000) or 100000)
            if p_lp > 0 and entry_p > 0:
                price_diff = (p_lp - entry_p) if is_buy else (entry_p - p_lp)
                pnl_usd = price_diff * qty
                pnl_inr = pnl_usd * u_inr
                roe_pct = (pnl_usd / (m_inr / u_inr)) * 100.0 if m_inr > 0 else 0.0
            else:
                pnl_inr, roe_pct = 0.0, 0.0
            pnl_col = "#10b981" if pnl_inr >= 0 else "#ef4444"
            pnl_sgn = "+" if pnl_inr >= 0 else ""
            orb_t = "bull" if pnl_inr >= 0 else "bear"
            st.html(f"""
                <div class="pro-card" style="border-color:{pnl_col};padding:8px 13px;">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
                        <span style="font-weight:700;color:{pnl_col};font-size:0.74rem;display:inline-flex;align-items:center;gap:5px;">
                            {ui_icons.orb_3d(orb_t, size=8)} {_pnl_tile_title} • {p_sym} ({pos_dir})
                        </span>
                        <span style="font-size:0.72rem;color:{subtext_color};">Entry: {fmt_px(entry_p)}</span>
                    </div>
                    <div style="margin-top:2px;display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;">
                        <span style="font-size:1.18rem;font-weight:800;color:{pnl_col};">{pnl_sgn}₹{pnl_inr:,.2f}</span>
                        <span style="font-size:0.82rem;font-weight:700;color:{pnl_col};">({pnl_sgn}{roe_pct:.2f}% ROE)</span>
                    </div>
                </div>
            """)
        else:
            other_note = (
                f"Paper Wallet: ₹{wallet_data['total_inr']:,.2f} • Paper AutoTrade: {'ON' if autotrade_on else 'OFF'}"
                if _is_paper_hdr
                else f"Wallet: ₹{wallet_data['total_inr']:,.2f} • AutoTrade: {'ON' if autotrade_on else 'OFF'}"
            )
            flat_sub = "(FLAT • No Open Paper Position)" if _is_paper_hdr else "(FLAT • No Open Position)"
            st.html(f"""
                <div class="pro-card" style="padding:8px 13px;">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
                        <span style="font-weight:700;color:{subtext_color};font-size:0.74rem;display:inline-flex;align-items:center;gap:5px;">
                            {ui_icons.orb_3d('neutral', size=8)} {_pnl_tile_title}
                        </span>
                        <span style="font-size:0.72rem;color:{subtext_color};">{other_note}</span>
                    </div>
                    <div style="margin-top:2px;display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;">
                        <span style="font-size:1.12rem;font-weight:800;color:{text_color};">₹0.00</span>
                        <span style="font-size:0.78rem;font-weight:600;color:{subtext_color};">{flat_sub}</span>
                    </div>
                </div>
            """)


with _top_pnl_col:
    render_unified_live_pnl_header()

with _top_theme_col:
    st.button(
        "Dark" if is_light_theme else "Light",
        icon=":material/dark_mode:" if is_light_theme else ":material/light_mode:",
        key="btn_top_toggle_theme",
        on_click=_toggle_ui_theme,
        use_container_width=True,
        help="Switch between Dark Pro Terminal and Crisp Light Theme",
    )

levels = get_cached_box_levels(selected_pair) if active_section in ("🎯 Execute", "📈 Chart & Levels") else None

# ==============================================================================
# SECTION 1: HIGH-VOLATILITY SIGNALS & WATCHLIST MATRIX
# ==============================================================================
if active_section == "⚡ Signals":
    if not monitor_pairs or not monitor_strategy_ids:
        st.info("Select at least one derivative and strategy in the sidebar settings.", icon=":material/info:")
    else:
        hdr_s1, hdr_s2 = st.columns([3.2, 1.0])
        with hdr_s1:
            slot_now = _slot_status
            _s_cnt = int(slot_now.get("count", 0) or 0)
            _s_max = int(slot_now.get("max_slots", coindcx_engine.get_effective_max_concurrent_trades()) or coindcx_engine.get_effective_max_concurrent_trades())
            _s_list = slot_now.get("active_pairs") or ([slot_now.get("active_pair")] if slot_now.get("active_pair") else [])
            _s_pairs = ", ".join(clean_sym(p) for p in _s_list if p)
            if slot_now.get("is_occupied"):
                st.html(
                    ui_icons.banner_3d_html(
                        "lock",
                        f"{_s_max}-Slot Wallet Full ({_s_cnt}/{_s_max} Active): {_s_pairs}",
                        f"All {_s_max} concurrent trade {'slots are' if _s_max != 1 else 'slot is'} currently occupied.",
                        tone="warning",
                        is_light=is_light_theme,
                        compact=True,
                    )
                )
            elif _s_cnt > 0:
                st.html(
                    ui_icons.banner_3d_html(
                        "bull",
                        f"Active Trades ({_s_cnt}/{_s_max} Slots): {_s_pairs} • {_s_max - _s_cnt} Slot(s) Available",
                        f"Single-Trade Margin: ₹{margin_inr:,.2f} ({leverage}x) • AutoTrade: {'ON' if autotrade_on else 'OFF'}",
                        tone="info",
                        is_light=is_light_theme,
                        compact=True,
                    )
                )
            else:
                st.html(
                    f'<div style="display:flex;align-items:center;gap:8px;font-size:0.84rem;color:{subtext_color};padding:6px 2px;">'
                    f'{ui_icons.orb_3d("bull", size=10)}'
                    f'<span><b style="color:{text_color};">{"Paper Slots Free" if _is_staging_env else "App Slots Free"} (0/{_s_max})</b> • '
                    f'{"Paper Wallet" if _is_staging_env else "Wallet"}: <b style="color:{text_color};">₹{wallet_data["total_inr"]:,.2f}</b> • '
                    f'{"Margin/Slot" if _is_staging_env else "Single-Trade Margin"}: <b style="color:{text_color};">₹{margin_inr:,.2f}</b> (<code>{leverage}x</code>) • '
                    f'{"Paper AutoTrade" if _is_staging_env else "AutoTrade"}: <b style="color:{"#10b981" if autotrade_on else subtext_color};">{"ON" if autotrade_on else "OFF"}</b></span></div>'
                )
        with hdr_s2:
            if st.button("Scan Now", icon=":material/refresh:", key="btn_force_rescan_signals", use_container_width=True):
                try:
                    if signal_monitor and hasattr(signal_monitor, "_LAST_SCAN_CACHE"):
                        signal_monitor._LAST_SCAN_CACHE["ts"] = 0.0
                except Exception:
                    pass
                get_cached_market_regime.clear()
                get_cached_top_movers.clear()
                get_cached_signals_scan.clear()
                st.rerun()

        _reg_sum_clean = ui_icons.strip_emojis(_live_regime_info.get("summary", ""))
        _reg_strip_tone = "bull" if "UPTREND" in _reg_sum_clean.upper() else ("bear" if "DOWNTREND" in _reg_sum_clean.upper() else "amber")
        st.html(
            f'<div style="display:flex;align-items:center;gap:8px;font-size:0.81rem;color:{subtext_color};margin:2px 0 10px 0;line-height:1.45;">'
            f'{ui_icons.icon_3d("compass", size=20, margin_right=0)}'
            f'<span><b style="color:{text_color};">Detected Market Trend:</b> {ui_icons.orb_3d(_reg_strip_tone, size=9)} {_reg_sum_clean}</span></div>'
        )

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

        _v37_scope_pairs = (
            list(strategy_registry.mtf_allowed_autotrade_pairs())
            if (selected_autotrade_mode == "mtf_ema50_1d_4h_1h" and not box_autotrade_on)
            else list(monitor_pairs)
        )
        _scan_lbl = (
            f"{strategy_registry.active_autotrade_label()} + {strategy_registry.active_manual_label()}"
            if box_autotrade_on
            else strategy_registry.active_autotrade_label()
        )
        _gcp_lead_signals = False
        _gcp_hb_signals = {}
        if not _is_staging_env and not _is_experiment_env and hasattr(coindcx_engine, "get_cached_external_daemon_status"):
            _gcp_lead_signals, _gcp_hb_signals = coindcx_engine.get_cached_external_daemon_status(max_age_sec=240.0, deployment="main")
        _ui_allow_exec = bool(_is_staging_env or not _gcp_lead_signals)
        with st.spinner(f"Scanning live {_scan_lbl} AutoTrade signals..."):
            results = get_cached_signals_scan(
                tuple(_v37_scope_pairs), round(float(margin_inr), 0), int(leverage), round(float(usd_inr), 0),
                tuple(monitor_strategy_ids), bool(monitor_on), bool(autotrade_on), allow_execution=_ui_allow_exec
            )
        active_signals = [r for r in results if r.get("signal") and r["signal"].get("signal") not in (None, "NEUTRAL")]

        if _gcp_lead_signals and (autotrade_on or box_autotrade_on):
            _can_hb = (_gcp_hb_signals or {}).get("last_canary") or coindcx_engine._PERSIST.get("last_live_canary")
            _can_txt = ""
            if isinstance(_can_hb, dict) and _can_hb.get("ok"):
                _can_txt = (
                    f" • Live Canary OK ({_can_hb.get('pair')} @ {_can_hb.get('leverage')}x, "
                    f"₹{_can_hb.get('margin_inr')} margin, cancel verified)"
                )
            st.caption(
                "24/7 GCP VM Daemon is actively leading live AutoTrade execution & TP/SL protection "
                f"(browser UI runs in read-only scan mode to prevent split-brain orders){_can_txt}."
            )
            _gcp_last_err = str((_gcp_hb_signals or {}).get("last_autotrade_error") or "").strip()
            if _gcp_last_err:
                st.warning(f"Latest GCP Daemon Order Notice: {_gcp_last_err}", icon=":material/warning:")
        elif (not _is_staging_env) and (not _is_experiment_env) and (autotrade_on or box_autotrade_on):
            _can_st = (_gcp_hb_signals or {}).get("last_canary") or coindcx_engine._PERSIST.get("last_live_canary")
            if isinstance(_can_st, dict) and _can_st.get("ok"):
                st.caption(
                    f"Streamlit Cloud Main Daemon actively leading (warm failover) • "
                    f"Live Order Canary Verified ({_can_st.get('pair')} BUY @ ${_can_st.get('price')} / -{_can_st.get('discount_pct')}%, "
                    f"₹{_can_st.get('margin_inr')} margin @ {_can_st.get('leverage')}x, cancel verified)."
                )

        # If AutoTrade is ON, no external GCP daemon is leading, and a slot is still free,
        # immediately execute the highest-priority confirmed signal so already-confirmed signals trigger right away!
        if _ui_allow_exec and (autotrade_on or box_autotrade_on) and active_signals and not _slot_status.get("is_occupied"):
            _just_autotraded = next((r for r in results if r.get("autotraded")), None)
            if _just_autotraded:
                st.session_state["last_autotrade_banner"] = (
                    f"**AutoTrade Executed ({clean_sym(_just_autotraded['pair'])}):** {_just_autotraded.get('message', '')}"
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
                            r.get("pair") or "",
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
                        f"**AutoTrade Executed ({clean_sym(_top_r['pair'])}):** {_msg_now}"
                    )
                    get_cached_signals_scan.clear()
                    get_cached_positions.clear()
                    get_cached_balance.clear()
                    st.rerun()
                else:
                    _top_r["autotrade_error"] = _msg_now

        if st.session_state.get("last_autotrade_banner"):
            st.success(st.session_state.pop("last_autotrade_banner"), icon=":material/rocket_launch:")

        for _err_r in active_signals:
            if _err_r.get("autotrade_error"):
                st.warning(f"**AutoTrade Notice ({clean_sym(_err_r['pair'])}):** {_err_r['autotrade_error']}", icon=":material/warning:")

        # iPhone Air CoinDCX Push Notification Reader (Main live + Manual Trade only)
        if manual_trade_enabled and not _is_staging_env and not _is_experiment_env:
            _recent_push_list = coindcx_engine.get_recent_coindcx_notifications(limit=5)
            with st.expander(
                f"CoinDCX iPhone Air Notification Reader ({len(_recent_push_list)} Recent)",
                expanded=False,
                icon=":material/smartphone:",
            ):
                st.caption(
                    "Captures CoinDCX mobile push notifications from your **iPhone Air Shortcut** (`?coindcx_alert=...`) "
                    f"or pasted text below, converts them into our **{strategy_registry.active_manual_label()}** setup, "
                    "and syncs them to the `CoinDCX_Notifications` tab in Google Sheets."
                )
                _p_col1, _p_col2 = st.columns([3.2, 1.0])
                with _p_col1:
                    _manual_push_txt = st.text_input(
                        "Paste or Test a CoinDCX Notification",
                        placeholder="e.g. SOL/USDT surged +5.8% in 1h — Futures Bullish Breakout",
                        key="manual_coindcx_push_input",
                        label_visibility="collapsed",
                    )
                with _p_col2:
                    if st.button("Parse & Load", icon=":material/smartphone:", key="btn_parse_manual_push", type="primary", use_container_width=True):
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
                            st.info(f"`{_item_p.get('timestamp', '')}` — Raw: `{_item_p.get('raw_text', '')}` ({_item_p.get('error', '')})", icon=":material/info:")
                            continue
                        _p_pair = _item_p["pair"]
                        _p_sym = clean_sym(_p_pair)
                        _p_sig = _item_p.get("signal", "LONG")
                        _p_badge = "badge-buy" if _p_sig == "LONG" else "badge-sell"
                        _raw_clean = ui_icons.strip_emojis(str(_item_p.get("raw_text", ""))).replace("$", "&#36;")
                        with st.container(border=True):
                            st.html(
                                f"<div style='display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px;'>"
                                f"<span class='{_p_badge}'>{_p_sig} {_p_sym}/USDT</span>"
                                f"{ui_icons.icon_3d('mobile', size=18, margin_right=0)}"
                                f"<b style='color:{text_color};'>iPhone Air CoinDCX Alert</b> "
                                f"<span style='font-size:0.80rem;color:{subtext_color};'>(<code>{_item_p.get('timestamp', '')}</code>) • Daily Bias: <b>{_item_p.get('daily_bias', 'RANGE')}</b></span>"
                                f"</div>"
                                f"<div style='font-size:0.82rem;color:{subtext_color};'>Raw Notification: <code>{_raw_clean[:180]}</code></div>"
                            )
                            pm1, pm2, pm3, pm4 = st.columns(4)
                            pm1.metric("Entry (100% Limit)", fmt_px(_item_p["entry"]))
                            pm2.metric("TP1 (50% Book)", fmt_px(_item_p["tp1"]))
                            pm3.metric("TP2 (50% Runner)", fmt_px(_item_p["tp2"]))
                            pm4.metric("Catastrophe SL", fmt_px(_item_p["stop_loss"]))
                            pb1, pb2 = st.columns(2)
                            if pb1.button(
                                f"Load {_p_sym} into Execute",
                                icon=":material/target:",
                                key=f"btn_load_push_{_idx_p}_{_p_pair}",
                                use_container_width=True,
                            ):
                                st.session_state["incoming_coindcx_push"] = _item_p
                                st.session_state["_applied_push_ts"] = ""
                                st.rerun()
                            if pb2.button(
                                f"Execute {_p_sym} Manual (₹{margin_inr:,.0f} @ {leverage}x)",
                                icon=":material/rocket_launch:",
                                key=f"btn_exec_push_{_idx_p}_{_p_pair}",
                                type="primary",
                                use_container_width=True,
                            ):
                                _ok_p, _msg_p, _ = coindcx_engine.execute_autotrade_two_entry_signal(
                                    pair=_p_pair,
                                    sig={**_item_p, "manual_override": True},
                                    single_trade_margin_inr=float(margin_inr),
                                    leverage=int(leverage),
                                    usd_inr=float(usd_inr),
                                )
                                if _ok_p:
                                    st.session_state["last_autotrade_banner"] = f"**Executed CoinDCX Push Alert ({_p_sym}):** {_msg_p}"
                                    get_cached_positions.clear()
                                    get_cached_balance.clear()
                                    st.rerun()
                                else:
                                    st.error(_msg_p)

        if active_signals:
            _is_box_auto_ui = (selected_autotrade_mode == "box_theory")
            st.html(
                ui_icons.heading_3d_html(
                    "signals",
                    f"Active {strategy_registry.active_manual_label() if _is_box_auto_ui else strategy_registry.active_autotrade_label()} AutoTrade Signals ({len(active_signals)})",
                    (
                        strategy_registry.active_manual_summary()
                        if _is_box_auto_ui
                        else strategy_registry.active_autotrade_summary()
                    ),
                    size=24,
                    font_size="1.10rem",
                    text_color=text_color,
                    sub_color=subtext_color,
                    margin_top="8px",
                    margin_bottom="6px",
                )
            )
            for r in active_signals:
                pair_r = r["pair"]
                name_r = clean_sym(pair_r)
                sig = r["signal"]
                is_l = sig["signal"] == "LONG"
                badge = "badge-buy" if is_l else "badge-sell"
                _sig_sid_ui = str(sig.get("strategy_id") or r.get("strategy_id") or selected_autotrade_mode)
                _is_brk_single = bool(sig.get("single_tp_only")) or str(sig.get("signal_kind") or "") == "BROKEN_BOX_RETEST"
                with st.container(border=True):
                    _trig_txt = ui_icons.strip_emojis(str(sig.get("trigger_reason") or sig.get("trigger_zone") or "")).replace("$", "&#36;")
                    _card_title = (
                        f"{strategy_registry.active_manual_label()} Broken-Box Single-TP" if _is_brk_single
                        else (f"{strategy_registry.active_manual_label()} (AutoTrade)" if _sig_sid_ui == "box_theory" else f"{strategy_registry.active_autotrade_label()} (AutoTrade)")
                    )
                    st.html(
                        f"<div style='display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px;'>"
                        f"<span class='{badge}'>{sig['signal']} {name_r}/USDT</span>"
                        f"<b style='color:{text_color};'>{_card_title}</b>"
                        f"<span style='font-size:0.84rem;color:{subtext_color};'>• {_trig_txt}</span>"
                        f"</div>"
                    )
                    if _sig_sid_ui == "box_theory":
                        m1, m2, m3, m4 = st.columns(4)
                        m1.metric("Entry (Maker Limit)", fmt_px(sig["entry"]))
                        if _is_brk_single:
                            m2.metric("Single 30d TP (100%)", fmt_px(sig["tp2"]), f"+{sig.get('roe_tp2', 0)}% ROE")
                            m3.metric("Pre-Shift 0.5% SL", fmt_px(sig["stop_loss"]), f"-{sig.get('roe_sl', 0)}% ROE")
                            m4.metric("Daily Guard", f"+{daily_profit_pct_cfg:.1f}% / -{daily_loss_pct_cfg:.1f}%", f"Max {max_trades_cfg} trade(s)")
                        else:
                            m2.metric("TP1 (50% Book)", fmt_px(sig["tp1"]), f"+{sig.get('roe_tp1', 0)}% ROE")
                            m3.metric("TP2 (50% Runner)", fmt_px(sig["tp2"]), f"+{sig.get('roe_tp2', 0)}% ROE")
                            m4.metric("Stop Loss", fmt_px(sig["stop_loss"]), f"-{sig.get('roe_sl', 0)}% ROE")
                        st.button(
                            f"Inspect {name_r} on Box Chart",
                            icon=":material/candlestick_chart:",
                            key=f"btn_view_box_chart_{pair_r}",
                            use_container_width=True,
                            on_click=_switch_pair_and_nav,
                            args=(pair_r, "📈 Chart & Levels", None, None, "box_theory"),
                        )
                    else:
                        _lv_m = sig.get("levels") or get_cached_strategy_levels("mtf_ema50_1d_4h_1h", pair_r) or {}
                        if _lv_m:
                            _chips = [
                                ("1D Bias", str(_lv_m.get("MTF_BIAS", "CASH"))),
                                ("1D 50 EMA", fmt_px(_lv_m.get("EMA50_1D", 0.0))),
                                ("1D ADX", f"{float(_lv_m.get('ADX14_1D', 0.0)):.1f}"),
                                ("4H 50 EMA", fmt_px(_lv_m.get("EMA50_4H", 0.0))),
                                ("1H 50 EMA", fmt_px(_lv_m.get("EMA50_1H", 0.0))),
                                ("Dyn Lev", f"{int(sig.get('leverage_used') or 5)}x"),
                            ]
                            st.html(
                                "<div style='display:flex;flex-wrap:wrap;gap:6px;margin:2px 0 6px 0;'>" + "".join(
                                    f"<span style='font-size:0.74rem;padding:2px 8px;border-radius:10px;border:1px solid {card_border};color:{subtext_color};'>"
                                    f"{k}: <b style='color:{text_color};'>{v}</b></span>"
                                    for k, v in _chips
                                ) + "</div>"
                            )
                        m1, m2, m3, m4 = st.columns(4)
                        m1.metric("Entry (1H Sniper)", fmt_px(sig["entry"]))
                        m2.metric("50% Scale-Out", "4H ST(10,3)" if str(strategy_registry.get_strategy_tuning().get("mtf_scale_out_mode", "supertrend_4h")) == "supertrend_4h" else "2x 4H 50 EMA", "-> Move SL to BE")
                        m3.metric("50% Runner", "1D 50 EMA Close", "Macro Trend Trail")
                        m4.metric("4H Swing SL", fmt_px(sig["stop_loss"]), f"-{sig.get('roe_sl', 0)}% ROE")
                        st.button(
                            f"Inspect {name_r} on v{_DAEMON_VERSION} Chart",
                            icon=":material/candlestick_chart:",
                            key=f"btn_view_v37_chart_{pair_r}",
                            use_container_width=True,
                            on_click=_switch_pair_and_nav,
                            args=(pair_r, "📈 Chart & Levels", None, None, "mtf_ema50_1d_4h_1h"),
                        )

        # Manual Trade Signals Feed — STRICTLY v23 Box Theory Sweep ONLY (gated by Sidebar Manual Trade toggle)
        if manual_trade_enabled and selected_autotrade_mode != "box_theory":
            _manual_sigs_all = get_cached_manual_signals_scan(
                tuple(monitor_pairs), round(float(margin_inr), 0), int(leverage), round(float(usd_inr), 0)
            )
            _ms_hdr_c1, _ms_hdr_c2 = st.columns([3.0, 1.0], vertical_alignment="center")
            with _ms_hdr_c1:
                st.html(
                    ui_icons.heading_3d_html(
                        "manual",
                        f"Manual Trade Signals — {strategy_registry.active_manual_label()} ({len(_manual_sigs_all)})",
                        strategy_registry.active_manual_summary(),
                        size=26,
                        font_size="1.12rem",
                        text_color=text_color,
                        sub_color=subtext_color,
                        margin_top="6px",
                        margin_bottom="6px",
                    )
                )
            with _ms_hdr_c2:
                if (not _is_staging_env and not _is_experiment_env) and st.button("Email Signals Now", icon=":material/mail:", key="btn_email_manual_signals_now", use_container_width=True):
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
                            st.success(f"Sent {_em_cnt} {strategy_registry.active_manual_label()} Manual Signal email alert(s) with 1-click Execute & Chart links!", icon=":material/mail:")
                        else:
                            st.info(f"No new un-emailed {strategy_registry.active_manual_label()} Manual signals right now (or 24/7 Email Alerts toggle is OFF in Sidebar).", icon=":material/info:")

            if _manual_sigs_all:
                for _mi, _ms in enumerate(_manual_sigs_all):
                    _mpair = _ms["pair"]
                    _mname = clean_sym(_mpair)
                    _msig = _ms["signal"]
                    _msid = "box_theory"
                    _mis_l = _msig["signal"] == "LONG"
                    _mbadge = "badge-buy" if _mis_l else "badge-sell"
                    _mtag = ui_icons.strip_emojis(str(_ms.get("execution_tag", f"{strategy_registry.active_manual_label()} — Manual Only (No AutoTrade)")))
                    _mtag_col = "#f59e0b"
                    _mtag_icon = "sync" if ("Flip" in _mtag or "Breakout" in _mtag) else "manual"
                    with st.container(border=True):
                        _mtrig = ui_icons.strip_emojis(str(_msig.get("trigger_reason") or _msig.get("trigger_zone") or "")).replace("$", "&#36;")
                        st.html(
                            f"<div style='display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:5px;'>"
                            f"<span class='{_mbadge}'>{_msig['signal']} {_mname}/USDT</span>"
                            f"<b style='color:{text_color};font-size:0.95rem;'>{strategy_registry.active_manual_label()}</b>"
                            f"<span style='display:inline-flex;align-items:center;gap:5px;font-size:0.75rem;padding:2px 9px;border-radius:10px;background:{_mtag_col}22;border:1px solid {_mtag_col}55;color:{_mtag_col};font-weight:700;'>"
                            f"{ui_icons.icon_3d(_mtag_icon, size=15, margin_right=0)}<span>{_mtag}</span></span>"
                            f"</div>"
                            f"<div style='font-size:0.84rem;color:{subtext_color};line-height:1.4;margin-bottom:6px;'>{_mtrig}</div>"
                        )
                        mm1, mm2, mm3, mm4 = st.columns(4)
                        mm1.metric("Entry (Single-Slot)", fmt_px(_msig["entry"]))
                        mm2.metric("TP1 (50% Book)", fmt_px(_msig["tp1"]), f"+{_msig.get('roe_tp1', 0)}%")
                        mm3.metric("TP2 (50% Runner)", fmt_px(_msig["tp2"]), f"+{_msig.get('roe_tp2', 0)}%")
                        mm4.metric("Stop Loss", fmt_px(_msig["stop_loss"]), f"-{_msig.get('roe_sl', 0)}%")

                        if _is_staging_env or _is_experiment_env:
                            mb1, mb2 = st.columns(2)
                            mb3 = None
                        else:
                            mb1, mb2, mb3 = st.columns(3)
                        mb1.button(
                            f"Load {_mname} in Execute",
                            icon=":material/target:",
                            key=f"btn_ms_exec_{_mi}_{_msid}_{_mpair}",
                            type="primary",
                            use_container_width=True,
                            on_click=_switch_pair_and_nav,
                            args=(_mpair, "🎯 Execute", "Box Theory Sweep", _msig, _msid),
                        )
                        mb2.button(
                            "Chart & Quick-Execute",
                            icon=":material/candlestick_chart:",
                            key=f"btn_ms_chart_{_mi}_{_msid}_{_mpair}",
                            use_container_width=True,
                            on_click=_switch_pair_and_nav,
                            args=(_mpair, "📈 Chart & Levels", None, None, _msid),
                        )
                        if mb3 is not None and mb3.button(
                            "Send Email Alert",
                            icon=":material/mail:",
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
                                strategy_name=f"{strategy_registry.active_manual_label()} (Manual)",
                                strategy_id=_msid,
                                trigger_reason=_msig.get("trigger_reason", ""),
                                levels=_msig.get("levels"),
                                manual_only=True,
                            )
                            (st.success if _ok_me else st.error)(_msg_me)
            else:
                st.caption(
                    f"No live confirmed **{strategy_registry.active_manual_label()}** manual signals right now. "
                    f"You can still plan & manually execute **{strategy_registry.active_manual_label()}** anytime on **Execute** or **Chart & Levels**."
                )
        elif not manual_trade_enabled:
            st.caption(f"Manual Trade is **OFF** — toggle **Enable Manual Trade ({strategy_registry.active_manual_label()})** in the Sidebar to unlock manual Execute & Chart Quick-Execute.")

        # Box Sweep AutoTrade Watchlist Matrix (with 30m Broken-Box & Next 30d TP)
        if selected_autotrade_mode == "box_theory":
            st.html(
                ui_icons.heading_3d_html(
                    "watchlist",
                    f"{strategy_registry.active_manual_label()} AutoTrade Watchlist Matrix",
                    size=24,
                    font_size="1.10rem",
                    text_color=text_color,
                    sub_color=subtext_color,
                    margin_top="10px",
                    margin_bottom="4px",
                )
            )
            st.caption(
                f"**Rules Active:** Intact-box edge sweeps only (Daily 50 EMA touch disabled) • "
                f"Broken Box = **2× closed 30m closes** beyond `SH`/`SL` → **Single 30d TP** & **0.5% pre-shift SL** • "
                f"Daily exit: **+{daily_profit_pct_cfg:.1f}% unrealized** / **-{daily_loss_pct_cfg:.1f}% realized**."
            )
            _tone_of = {"BULLISH": "bull", "BEARISH": "bear"}
            _b39_rows = []
            for pair_w in monitor_pairs:
                sym_w = clean_sym(pair_w)
                lv = get_cached_box_levels(pair_w)
                px = float(get_cached_ticker(pair_w).get("last_price", 0.0) or 0.0)
                if not (lv and px > 0):
                    continue
                _brk = get_cached_shifted_box_state(pair_w) or {}
                _db = str(lv.get("trend_bias", "NEUTRAL"))
                db_lbl = ui_icons.orb_3d(_tone_of.get(_db, "amber"), {"BULLISH": "BULL", "BEARISH": "BEAR"}.get(_db, "RANGE"), size=8)
                if _brk.get("upper_box_broken"):
                    _brk_lbl = ui_icons.orb_3d("bull", "BROKEN UP (2x30m)", size=8)
                    _next_tp = fmt_px(lv.get("NEXT_SH_30D", 0.0))
                elif _brk.get("lower_box_broken"):
                    _brk_lbl = ui_icons.orb_3d("bear", "BROKEN DN (2x30m)", size=8)
                    _next_tp = fmt_px(lv.get("NEXT_SL_30D", 0.0))
                else:
                    _brk_lbl = ui_icons.orb_3d("neutral", "Intact Box", size=8)
                    _next_tp = f"{fmt_px(lv.get('NEXT_SH_30D', 0.0))} / {fmt_px(lv.get('NEXT_SL_30D', 0.0))}"
                _b39_rows.append({
                    "Asset": sym_w, "Price": fmt_px(px), "Bias": db_lbl, "30m Box": _brk_lbl,
                    "SH": fmt_px(lv["SH"]), "RH": fmt_px(lv["RH"]), "MID": fmt_px(lv["MID"]),
                    "RL": fmt_px(lv["RL"]), "SL": fmt_px(lv["SL"]), "Next 30d TP": _next_tp,
                })
            if _b39_rows:
                _b_cols = ["Asset", "Price", "Bias", "30m Box", "SH", "RH", "MID", "RL", "SL", "Next 30d TP"]
                _b_trs = [
                    "<tr>" + "".join(
                        f"<td style='font-weight:800;'>{_br[c]}</td>" if c == "Asset" else f"<td>{_br[c]}</td>"
                        for c in _b_cols
                    ) + "</tr>"
                    for _br in _b39_rows
                ]
                _b_th = "".join(f"<th>{c}</th>" for c in _b_cols)
                st.html(
                    f"<div class='pro-table-wrap'><table class='pro-table'>"
                    f"<thead><tr>{_b_th}</tr></thead>"
                    f"<tbody>{''.join(_b_trs)}</tbody></table></div>"
                )
        else:
            _wm_tun = strategy_registry.get_strategy_tuning()
            _wm_adx = float(_wm_tun.get("mtf_adx_min", 20.0) or 20.0)
            _wm_sc = "4H ST(10,3.0)" if str(_wm_tun.get("mtf_scale_out_mode", "supertrend_4h")) == "supertrend_4h" else "2x 4H 50 EMA"
            _wm_ext = float(_wm_tun.get("mtf_ext_atr_cap", 2.5) if _wm_tun.get("mtf_ext_atr_cap") is not None else 2.5)
            _wm_cd = float(_wm_tun.get("mtf_sl_cooldown_days", 5.0) if _wm_tun.get("mtf_sl_cooldown_days") is not None else 5.0)
            st.html(
                ui_icons.heading_3d_html(
                    "watchlist",
                    f"v{_DAEMON_VERSION} MTF V1a Watchlist Matrix (All-Weather)",
                    size=24,
                    font_size="1.10rem",
                    text_color=text_color,
                    sub_color=subtext_color,
                    margin_top="10px",
                    margin_bottom="4px",
                )
            )
            _wm_is_b1 = str(strategy_registry.get_strategy_tuning().get("mtf_entry_engine", "b1_1h200_e50slope") or "b1_1h200_e50slope").strip().lower() == "b1_1h200_e50slope"
            if _wm_is_b1:
                st.caption(
                    f"Live inputs for **v{_DAEMON_VERSION} AutoTrade (B1: 1H 200 EMA Bounce + 1H 50 Slope • 24h Vol Ranked)**: "
                    f"**1H Stack & Slope** (`1H 50 >/< 1H 200` + `5b slope > ±0.05%`) • **1H ADX(14)** (`≥ 18`) • "
                    f"**50% Scale-Out** (`{_wm_sc}`) • **Runner** (`2x 4H → 1D 50 EMA`) • **Rule A** (`≤{_wm_ext:g}x 1D ATR`) • **Rule B** (`{_wm_cd:g}d CD`)."
                )
            else:
                st.caption(
                    f"Live inputs for **v{_DAEMON_VERSION} AutoTrade (1D/4H/1H MTF V1a)**: **1D Bias** (`LONG` / `SHORT` / `CASH` chop filter) • "
                    f"**1D ADX(14)** (min `{_wm_adx:.1f}`) • **50% Scale-Out** (`{_wm_sc}`) • **1D 50 EMA** (runner exit) • "
                    f"**Rule A** (`≤{_wm_ext:g}x ATR`) • **Rule B** (`{_wm_cd:g}d CD`) • **4H Swing H/L** (initial SL anchor)."
                )
            _v37_matrix_pairs = list(dict.fromkeys(_v37_scope_pairs + list(getattr(coindcx_engine, "MTF_TOP4_HIGHBETA", ["B-ETH_USDT", "B-SOL_USDT", "B-DOGE_USDT", "B-XRP_USDT"]))))
            _v37_scope_set = set(_v37_scope_pairs)
            _mtf_rows = []
            for pair_w in _v37_matrix_pairs:
                sym_w = clean_sym(pair_w)
                px = float(get_cached_ticker(pair_w).get("last_price", 0.0) or 0.0)
                lv_m = get_cached_strategy_levels("mtf_ema50_1d_4h_1h", pair_w) or {}
                pair_res = [r for r in results if r["pair"] == pair_w]
                active_r = next((r for r in pair_res if r.get("signal") and r["signal"].get("signal") not in (None, "NEUTRAL")), None)

                _mb = str(lv_m.get("MTF_BIAS", "CASH"))
                _mb_tone = "bull" if _mb == "BULLISH" else ("bear" if _mb == "BEARISH" else "amber")
                _bias_cell = ui_icons.orb_3d(_mb_tone, _mb, size=9)
                _b1_side = int(lv_m.get("B1_1H_SIDE", 0) or 0)
                _b1_lbl = "LONG" if _b1_side == 1 else ("SHORT" if _b1_side == -1 else "CASH")
                _b1_tone = "bull" if _b1_side == 1 else ("bear" if _b1_side == -1 else "amber")
                _b1_cell = ui_icons.orb_3d(_b1_tone, _b1_lbl, size=9)
                _e1d = float(lv_m.get("EMA50_1D", 0.0) or 0.0)
                _e4h = float(lv_m.get("EMA50_4H", 0.0) or 0.0)
                _e1h = float(lv_m.get("EMA50_1H", 0.0) or 0.0)
                _e200_1h = float(lv_m.get("EMA200_1H", 0.0) or 0.0)
                _s5_1h = float(lv_m.get("SLOPE5_1H_PCT", 0.0) or 0.0)
                _adx1h = float(lv_m.get("ADX14_1H", 0.0) or 0.0)
                _adx1d = float(lv_m.get("ADX14_1D", 0.0) or 0.0)
                _sw_hi = float(lv_m.get("SWING_4H_HIGH", 0.0) or 0.0)
                _sw_lo = float(lv_m.get("SWING_4H_LOW", 0.0) or 0.0)
                _d4h_pct = ((px - _e4h) / _e4h * 100.0) if (_e4h > 0 and px > 0) else 0.0
                _d200_pct = ((px - _e200_1h) / _e200_1h * 100.0) if (_e200_1h > 0 and px > 0) else 0.0
                _scope_tag = ui_icons.orb_3d("bull", "AutoTrade", size=8) if pair_w in _v37_scope_set else ui_icons.orb_3d("neutral", "Watch Only", size=8)

                if active_r:
                    _asig_dir = active_r["signal"]["signal"]
                    _asig_tone = "bull" if _asig_dir == "LONG" else "bear"
                    _st_cell = ui_icons.orb_3d(_asig_tone, f"LIVE {_asig_dir}", size=9)
                elif _wm_is_b1:
                    if _b1_side == 0:
                        _st_cell = ui_icons.orb_3d("amber", "CASH (1H Stack/Slope)", size=8)
                    else:
                        _st_cell = ui_icons.orb_3d("blue", "Waiting 1H 200 Bounce", size=8)
                elif _mb == "CASH":
                    _st_cell = ui_icons.orb_3d("amber", "CASH (Chop Filter)", size=8)
                else:
                    _st_cell = ui_icons.orb_3d("blue", "Waiting 4H/1H Align", size=8)

                if _wm_is_b1:
                    _mtf_rows.append({
                        "Asset": sym_w,
                        "Scope": _scope_tag,
                        "Price": fmt_px(px),
                        "1H B1 Bias": _b1_cell,
                        "1H ADX": f"{_adx1h:.1f}" if _adx1h > 0 else "—",
                        "1H 200 EMA": f"{fmt_px(_e200_1h)} ({_d200_pct:+.1f}%)" if _e200_1h > 0 else "—",
                        "1H 50 EMA": f"{fmt_px(_e1h)} ({_s5_1h:+.2f}%)" if _e1h > 0 else "—",
                        "1D Macro": _bias_cell,
                        "4H Swing H/L": f"{fmt_px(_sw_hi)} / {fmt_px(_sw_lo)}" if (_sw_hi > 0 and _sw_lo > 0) else "—",
                        f"v{_DAEMON_VERSION} Status": _st_cell,
                    })
                else:
                    _mtf_rows.append({
                        "Asset": sym_w,
                        "Scope": _scope_tag,
                        "Price": fmt_px(px),
                        "1D Bias": _bias_cell,
                        "1D ADX": f"{_adx1d:.1f}" if _adx1d > 0 else "—",
                        "1D 50 EMA": fmt_px(_e1d) if _e1d > 0 else "—",
                        "4H 50 EMA": f"{fmt_px(_e4h)} ({_d4h_pct:+.1f}%)" if _e4h > 0 else "—",
                        "1H 50 EMA": fmt_px(_e1h) if _e1h > 0 else "—",
                        "4H Swing H/L": f"{fmt_px(_sw_hi)} / {fmt_px(_sw_lo)}" if (_sw_hi > 0 and _sw_lo > 0) else "—",
                        f"v{_DAEMON_VERSION} Status": _st_cell,
                    })

            if _mtf_rows:
                _m_cols = (
                    ["Asset", "Scope", "Price", "1H B1 Bias", "1H ADX", "1H 200 EMA", "1H 50 EMA", "1D Macro", "4H Swing H/L", f"v{_DAEMON_VERSION} Status"]
                    if _wm_is_b1
                    else ["Asset", "Scope", "Price", "1D Bias", "1D ADX", "1D 50 EMA", "4H 50 EMA", "1H 50 EMA", "4H Swing H/L", f"v{_DAEMON_VERSION} Status"]
                )
                _m_trs = []
                for _mr in _mtf_rows:
                    _cells = "".join(
                        f"<td style='font-weight:800;'>{_mr[c]}</td>" if c == "Asset" else f"<td>{_mr[c]}</td>"
                        for c in _m_cols
                    )
                    _m_trs.append(f"<tr>{_cells}</tr>")
                _th = "".join(f"<th>{c}</th>" for c in _m_cols)
                st.html(
                    f"<div class='pro-table-wrap'><table class='pro-table'>"
                    f"<thead><tr>{_th}</tr></thead>"
                    f"<tbody>{''.join(_m_trs)}</tbody></table></div>"
                )

        if (box_autotrade_on or manual_trade_enabled) and selected_autotrade_mode != "box_theory":
            def _render_box_sweep_signals_matrix():
                _tone_of = {"BULLISH": "bull", "BEARISH": "bear"}
                _box_rows = []
                for pair_w in monitor_pairs:
                    sym_w = clean_sym(pair_w)
                    lv = get_cached_box_levels(pair_w)
                    px = float(get_cached_ticker(pair_w).get("last_price", 0.0) or 0.0)
                    if not (lv and px > 0):
                        continue
                    _brk = get_cached_shifted_box_state(pair_w) or {}
                    _db = str(lv.get("trend_bias", "NEUTRAL"))
                    db_lbl = ui_icons.orb_3d(_tone_of.get(_db, "amber"), {"BULLISH": "BULL", "BEARISH": "BEAR"}.get(_db, "RANGE"), size=9)
                    if px >= lv["RH"]:
                        zone = ui_icons.orb_3d("bear", "Sell Zone" if px <= lv["SH"] else "Above SH", size=9)
                    elif px <= lv["RL"]:
                        zone = ui_icons.orb_3d("bull", "Buy Zone" if px >= lv["SL"] else "Below SL", size=9)
                    else:
                        zone = ui_icons.orb_3d("neutral", "Mid-Range", size=9)
                    if _brk.get("upper_box_broken"):
                        _brk_lbl = ui_icons.orb_3d("bull", "BROKEN UP (2x30m)", size=8)
                        _next_tp = fmt_px(lv.get("NEXT_SH_30D", 0.0))
                    elif _brk.get("lower_box_broken"):
                        _brk_lbl = ui_icons.orb_3d("bear", "BROKEN DN (2x30m)", size=8)
                        _next_tp = fmt_px(lv.get("NEXT_SL_30D", 0.0))
                    else:
                        _brk_lbl = ui_icons.orb_3d("neutral", "Intact Box", size=8)
                        _next_tp = f"{fmt_px(lv.get('NEXT_SH_30D', 0.0))} / {fmt_px(lv.get('NEXT_SL_30D', 0.0))}"
                    _box_act_r = next(
                        (
                            r for r in results
                            if r.get("pair") == pair_w
                            and str((r.get("signal") or {}).get("strategy_id") or r.get("strategy_id") or "") == "box_theory"
                            and (r.get("signal") or {}).get("signal") in ("LONG", "SHORT")
                        ),
                        None,
                    )
                    if _box_act_r:
                        _b_dir = _box_act_r["signal"]["signal"]
                        _b_st_cell = ui_icons.orb_3d("bull" if _b_dir == "LONG" else "bear", f"LIVE {_b_dir}", size=9)
                    else:
                        _b_st_cell = ui_icons.orb_3d("blue", "Waiting Setup", size=8)
                    _box_rows.append({
                        "Asset": sym_w, "Price": fmt_px(px), "Daily Bias": db_lbl, "Zone": zone,
                        "30m Box": _brk_lbl, "SH": fmt_px(lv["SH"]), "RH": fmt_px(lv["RH"]),
                        "MID": fmt_px(lv["MID"]), "RL": fmt_px(lv["RL"]), "SL": fmt_px(lv["SL"]),
                        "Next 30d TP": _next_tp, "Status": _b_st_cell,
                    })
                if _box_rows:
                    _b_cols = ["Asset", "Price", "Daily Bias", "Zone", "30m Box"]
                    _lvl_cols = [("SH", "#ff3b3b"), ("RH", "#ff9f1c"), ("MID", "#38bdf8"), ("RL", "#00e676"), ("SL", "#2dd4bf")]
                    _tail_cols = ["Next 30d TP", "Status"]
                    _b_trs = [
                        "<tr>"
                        + "".join(f"<td style='font-weight:800;'>{_br[c]}</td>" if c == "Asset" else f"<td>{_br[c]}</td>" for c in _b_cols)
                        + "".join(f"<td style='color:{col};font-weight:700;'>{_br[c]}</td>" for c, col in _lvl_cols)
                        + "".join(f"<td>{_br[c]}</td>" for c in _tail_cols)
                        + "</tr>"
                        for _br in _box_rows
                    ]
                    _b_th = (
                        "".join(f"<th>{c}</th>" for c in _b_cols)
                        + "".join(f"<th>{c}</th>" for c, _ in _lvl_cols)
                        + "".join(f"<th>{c}</th>" for c in _tail_cols)
                    )
                    st.html(
                        f"<div class='pro-table-wrap'><table class='pro-table'>"
                        f"<thead><tr>{_b_th}</tr></thead>"
                        f"<tbody>{''.join(_b_trs)}</tbody></table></div>"
                    )

            if box_autotrade_on:
                st.html(
                    ui_icons.heading_3d_html(
                        "watchlist",
                        f"{strategy_registry.active_manual_label()} Signals & Watchlist Matrix",
                        size=24,
                        font_size="1.10rem",
                        text_color=text_color,
                        sub_color=subtext_color,
                        margin_top="14px",
                        margin_bottom="4px",
                    )
                )
                st.caption(
                    f"**{strategy_registry.active_manual_label()} AutoTrade ON** ({strategy_registry.active_manual_summary()}) • "
                    f"All-12 coins • Shared `{max_trades_cfg}-Slot` pool • Daily SL Stop: **`-{daily_loss_pct_cfg:.1f}%`**."
                )
                _render_box_sweep_signals_matrix()
            else:
                with st.expander(f"{strategy_registry.active_manual_label()} Manual Levels Matrix ({strategy_registry.active_manual_summary()})", expanded=True, icon=":material/table_chart:"):
                    _render_box_sweep_signals_matrix()

# ==============================================================================
# SECTION 2: STREAMLINED MANUAL ORDER EXECUTION STATION (v23 BOX SWEEP ONLY)
# ==============================================================================
elif active_section == "🎯 Execute" and not manual_trade_enabled:
    st.html(
        ui_icons.banner_3d_html(
            "lock",
            "Manual Trade is Currently OFF",
            f"AutoTrade runs 24/7 on {strategy_registry.active_autotrade_label()} (All-Weather). Toggle 'Enable Manual Trade ({strategy_registry.active_manual_label()})' ON in the Sidebar to unlock manual execution.",
            tone="info",
            is_light=is_light_theme,
        )
    )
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
        _ex_hdr_l, _ex_hdr_r = st.columns([1.35, 1.0], vertical_alignment="center")
        with _ex_hdr_l:
            st.html(
                ui_icons.heading_3d_html(
                    "settings",
                    f"Order Setup — {cur_asset}/USDT",
                    size=24,
                    font_size="1.10rem",
                    text_color=text_color,
                    sub_color=subtext_color,
                    margin_top="2px",
                    margin_bottom="6px",
                )
            )
        with _ex_hdr_r:
            st.selectbox(
                "Asset",
                GLOBAL_FUTURES_PAIRS,
                format_func=lambda p: f"{clean_sym(p)} / USDT{' (OPEN)' if p in _active_pos_pairs else ''}",
                label_visibility="collapsed",
                key="pair_selector_widget",
                on_change=_on_pair_dropdown_change,
            )
        _exec_brk = get_cached_shifted_box_state(selected_pair) or {}
        _exec_reconfig = _exec_brk.get("reconfig")
        if isinstance(_exec_reconfig, dict):
            if _exec_reconfig.get("state") == "SHIFTED_UP":
                _rc_title = f"Broken Upper Box ({_exec_reconfig['trigger']} — Manual Shifted-Box Flip)"
                _rc_body = (
                    f"AutoTrade RH/SH short fades are BLOCKED. Old Resistance flipped to New Buy Zone "
                    f"RL {fmt_px(_exec_reconfig['RL'])} / SL {fmt_px(_exec_reconfig['SL'])} → "
                    f"MID {fmt_px(_exec_reconfig['MID'])} → New RH {fmt_px(_exec_reconfig['RH'])} (Manual Only — No AutoTrade)."
                )
            else:
                _rc_title = f"Broken Lower Box ({_exec_reconfig['trigger']} — Manual Shifted-Box Flip)"
                _rc_body = (
                    f"AutoTrade RL/SL long fades are BLOCKED. Old Support flipped to New Sell Zone "
                    f"RH {fmt_px(_exec_reconfig['RH'])} / SH {fmt_px(_exec_reconfig['SH'])} → "
                    f"MID {fmt_px(_exec_reconfig['MID'])} → New RL {fmt_px(_exec_reconfig['RL'])} (Manual Only — No AutoTrade)."
                )
            st.html(ui_icons.banner_3d_html("sync", _rc_title, _rc_body, tone="info", is_light=is_light_theme, compact=True))
        avail_margin_int = max(1000, int(wallet["available_inr"]))
        margin_key = f"exec_margin_inr_{selected_pair}"
        lev_key = f"exec_leverage_{selected_pair}"
        matching_active_pos = next((p for p in live_positions if p["pair"] == selected_pair), None)
        active_pos_leverage = int(round(float(matching_active_pos["leverage"]))) if matching_active_pos else None
        default_slider_leverage = active_pos_leverage if active_pos_leverage else int(leverage)
        _seed_widgets_from_sidebar(
            f"exec_{selected_pair}",
            {margin_key: max(500.0, round(float(margin_inr), 2)), lev_key: int(default_slider_leverage)},
        )

        m_col1, m_col2 = st.columns(2)
        with m_col1:
            trade_margin_inr = st.number_input(
                "Total Trade Margin (INR)",
                min_value=500.0,
                max_value=float(max(avail_margin_int, 1000000)),
                step=500.0,
                format="%.2f",
                key=margin_key,
                help="Defaults to the Sidebar Single-Trade Margin (override for this trade).",
            )
        with m_col2:
            trade_leverage = st.slider(
                "Leverage (x)",
                min_value=1,
                max_value=20,
                key=lev_key,
                help="Defaults to the open position's leverage, else the Sidebar Leverage.",
            )

        trade_usd_inr = float(usd_inr)

        exec_strategy_mode = "v23_box_manual"
        armed_strats = [strategy_registry.get_strategy(strategy_registry.UI_MANUAL_STRATEGY_ID)]
        st.html(
            f'<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:4px 0 8px 0;padding:6px 10px;'
            f'border-radius:9px;background:rgba(245,158,11,0.12);border:1px solid rgba(245,158,11,0.35);font-size:0.80rem;">'
            f'{ui_icons.icon_3d("manual", size=18, margin_right=0)}'
            f'<b style="color:{text_color};">Manual Strategy:</b> '
            f'<span style="color:#f59e0b;font-weight:700;">{strategy_registry.active_manual_label()} ({strategy_registry.active_manual_summary()})</span>'
            f'</div>'
        )

        choices = []
        _pref = st.session_state.get("url_prefill")
        if _pref and _pref.get("pair") == selected_pair:
            if _pref.get("raw_text"):
                st.html(
                    ui_icons.banner_3d_html(
                        "mobile",
                        f"Latest iPhone CoinDCX Alert Loaded ({_pref.get('timestamp', 'Just now')})",
                        ui_icons.strip_emojis(str(_pref.get("raw_text", "")))[:160],
                        tone="info",
                        is_light=is_light_theme,
                        compact=True,
                    )
                )
            _ps = armed_strats[0]
            _pm = strategy_registry.position_metrics(
                selected_pair, _pref["entry"], _pref["stop_loss"], _pref["tp1"], _pref["tp2"],
                trade_margin_inr, trade_leverage, trade_usd_inr
            )
            _pset = {
                "direction": _pref["direction"], "setup": f"{strategy_registry.active_manual_label()}: Alert Ticket",
                "entry": _pref["entry"], "stop_loss": _pref["stop_loss"],
                "tp1": _pref["tp1"], "tp2": _pref["tp2"], **_pm,
                "strategy_id": _ps.id, "strategy_name": f"{strategy_registry.active_manual_label()} (Manual)", "trigger_reason": "Manual Alert Ticket"
            }
            choices.append((f"Alert {_pref['direction']} ({fmt_px(_pref['entry'])})", _pset, strategy_registry.setup_tag(_ps.id, "EMAIL"), _ps))

        for _s in armed_strats:
            _sig = get_cached_strategy_signal(_s.id, selected_pair, trade_margin_inr, trade_leverage, trade_usd_inr)
            _sig_live = bool(_sig and _sig.get("signal") in ("LONG", "SHORT"))
            if _sig_live:
                _sd = "BUY" if _sig["signal"] == "LONG" else "SELL"
                choices.append((
                    f"LIVE {_sig['signal']} ({fmt_px(_sig['entry'])})",
                    {**_sig, "direction": _sd},
                    strategy_registry.setup_tag(_s.id, "SIGNAL"),
                    _s
                ))
            _plan = get_cached_strategy_plan(_s.id, selected_pair, float(cur_price), trade_margin_inr, trade_leverage, trade_usd_inr)
            for _d in ("BUY", "SELL"):
                _st = _plan.get(_d)
                if not _st or _st.get("signal_kind"):
                    continue
                _p_lbl_prefix = f"{_d} Flip Plan" if _st.get("is_box_flip") else f"{_d} Plan"
                choices.append((
                    f"{_p_lbl_prefix} [{strategy_registry.active_manual_label()}] ({fmt_px(_st['entry'])})",
                    {**_st, "strategy_id": _s.id},
                    strategy_registry.setup_tag(_s.id, _d),
                    _s
                ))

        if choices:
            _labels = [c[0] for c in choices]
            _def = next(
                (i for i, c in enumerate(choices) if c[2].endswith("EMAIL")),
                next((i for i, c in enumerate(choices) if c[2].endswith("SIGNAL")), 0)
            )
            _tc_key = f"trade_choice_exec_{selected_pair}_{exec_strategy_mode}"
            if _tc_key in st.session_state and st.session_state[_tc_key] not in _labels:
                st.session_state[_tc_key] = _labels[_def]
            trade_choice = st.selectbox("Select Ticket", _labels, index=_def, key=_tc_key)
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

            _sig_sid = strategy_registry.UI_MANUAL_STRATEGY_ID
            _is_box_strat = True
            _is_box_flip_trade = bool(active_trade.get("is_box_flip"))
            _eff_box_lvls = (
                active_trade.get("shifted_box")
                if (_is_box_flip_trade and isinstance(active_trade.get("shifted_box"), dict))
                else levels
            )
            _strat_has_e2 = False  # Single-Slot Maker Limit sizing (Entry 2 removed)
            _raw_e2_default = 0.0
            _init_norm = coindcx_engine.normalize_two_entry_runner_levels(
                pair=selected_pair,
                direction=trade_dir,
                entry1_px=float(active_trade["entry"]),
                entry2_px=None,
                tp1_px=None if (not _is_box_flip_trade) else float(active_trade["tp1"]),
                tp2_px=float(active_trade["tp2"]),
                sl_px=float(active_trade["stop_loss"]),
                live_px=float(active_trade["entry"]),
                levels=_eff_box_lvls,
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
                custom_entry = st.number_input("Entry (100% Single-Slot Limit) ($)", value=float(st.session_state.get(entry_key, _init_norm["entry"])), step=step_val, format=fmt_str, key=entry_key)
                custom_sl = st.number_input("Catastrophe SL ($)", value=float(st.session_state.get(sl_key, _init_norm["stop_loss"])), step=step_val, format=fmt_str, key=sl_key)
                custom_e2 = 0.0
            with adj_col2:
                custom_tp1 = st.number_input("TP1 (50% Book -> SL Ratchet) ($)", value=float(st.session_state.get(tp1_key, _init_norm["tp1"])), step=step_val, format=fmt_str, key=tp1_key)
                custom_tp2 = st.number_input("TP2 (50% Runner) ($)", value=float(st.session_state.get(tp2_key, _init_norm["tp2"])), step=step_val, format=fmt_str, key=tp2_key)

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
            st.html(
                ui_icons.heading_3d_html(
                    "ticket",
                    "Trade Execution Ticket",
                    size=24,
                    font_size="1.10rem",
                    text_color=text_color,
                    sub_color=subtext_color,
                    margin_top="2px",
                    margin_bottom="6px",
                )
            )
            _e2_lvl = 0.0
            _has_e2 = False
            _is_full_runner = False
            _exec_strat_name = f"{strategy_registry.active_manual_label()} (Manual)"
            _cur_fill_mode = str(st.session_state.get(f"e1_fill_mode_{selected_pair}", "Limit"))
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

                    <span style="color:{subtext_color};">TP2 (50% Position TP Runner):</span>
                    <span style="text-align:right; color:#10b981; font-weight:700;">{fmt_px(_disp_trade['tp2'])} (+{_disp_trade['roe_tp2']}% ROE)</span>

                    <span style="color:{subtext_color};">Catastrophe Stop Loss (Position SL):</span>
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
                st.warning(f"Notional (₹{trade_notional_inr:,.0f}) is below CoinDCX ₹2,448 minimum.", icon=":material/warning:")

            if _is_staging_env or _is_experiment_env:
                ctl1, ctl2 = st.columns([1.2, 1.2])
                with ctl1:
                    exec_mode = "Paper Trade"
                    st.caption("**Target:** `Paper Trade Only (Staging)`")
                with ctl2:
                    _e1_opts = ["Market (Instant)", "Limit"]
                    _e1_key = f"e1_fill_mode_{selected_pair}"
                    if _e1_key in st.session_state and st.session_state[_e1_key] not in _e1_opts:
                        st.session_state[_e1_key] = "Limit"
                    e1_fill_mode = st.selectbox(
                        "Entry 1 Type",
                        _e1_opts,
                        index=1,
                        key=_e1_key,
                    )
                price_shield_pct = 0.50
            else:
                ctl1, ctl2, ctl3 = st.columns([1.2, 1.2, 0.8])
                with ctl1:
                    _em_opts = ["Live CoinDCX", "Paper Trade"]
                    _em_def_idx = 0 if wallet["is_live_api"] else 1
                    _em_key = f"exec_mode_choice_{selected_pair}"
                    if _em_key in st.session_state and st.session_state[_em_key] not in _em_opts:
                        st.session_state[_em_key] = _em_opts[_em_def_idx]
                    exec_mode = st.selectbox(
                        "Target",
                        _em_opts,
                        index=_em_def_idx,
                        key=_em_key,
                    )
                with ctl2:
                    _e1_opts = ["Market (Instant)", "Limit"]
                    _e1_key = f"e1_fill_mode_{selected_pair}"
                    if _e1_key in st.session_state and st.session_state[_e1_key] not in _e1_opts:
                        st.session_state[_e1_key] = "Limit"
                    e1_fill_mode = st.selectbox(
                        "Entry 1 Type",
                        _e1_opts,
                        index=1,
                        key=_e1_key,
                    )
                with ctl3:
                    price_shield_pct = st.number_input(
                        "Max Slip %",
                        min_value=0.05, max_value=5.0, value=0.50, step=0.05,
                        key=f"price_shield_{selected_pair}"
                    )

            _pos_matches_dir = bool(
                (not _is_staging_env and not _is_experiment_env)
                and matching_active_pos
                and (
                    (str(matching_active_pos.get("direction", "")).upper() in ("LONG", "BUY") and trade_dir == "BUY")
                    or (str(matching_active_pos.get("direction", "")).upper() in ("SHORT", "SELL") and trade_dir == "SELL")
                )
            )
            if _pos_matches_dir:
                _sync_lbl = (
                    f"Sync TP1 ({fmt_px(_disp_trade['tp1'])}) + TP2 ({fmt_px(_disp_trade['tp2'])}) + SL ({fmt_px(_disp_trade['stop_loss'])}) to Open {cur_asset} Position"
                ).replace("$", "\\$")
                if st.button(
                    _sync_lbl,
                    icon=":material/shield:",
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
                            is_manual=True,
                            register_lock=False,
                        )
                        get_cached_positions.clear()
                        get_cached_open_orders.clear()
                        if s_ok:
                            st.success(f"Synced to CoinDCX: {s_msg}", icon=":material/check_circle:")
                        else:
                            st.error(f"Sync Notice: {s_msg}", icon=":material/error:")

            btn_label = f"EXECUTE {trade_dir} {cur_asset} ({'LIVE' if 'Live' in exec_mode else 'PAPER'})"
            if st.button(btn_label, icon=":material/bolt:", key=f"btn_exec_{selected_pair}", type="primary", use_container_width=True):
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
                        st.error("CoinDCX API credentials not configured in .env.", icon=":material/error:")
                        order_placed_ok = False
                    elif is_below_min_val:
                        st.error(f"Order value (₹{trade_notional_inr:,.0f}) is below CoinDCX minimum ₹2,448.", icon=":material/error:")
                        order_placed_ok = False
                    elif shield_blocked:
                        _ps_msg = f"Price Shield blocked order: Live {fmt_px(shield_live_px)} is {shield_dev:.2f}% from entry {fmt_px(active_trade['entry'])}."
                        st.error(_ps_msg.replace("$", "\\$"), icon=":material/shield:")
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
                                    is_manual=True,
                                    register_lock=False,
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
                                st.error(f"CoinDCX Execution Failed: {api_msg}", icon=":material/error:")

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

                    # NEVER register Manual Live CoinDCX orders into AutoTrade `active_trade_locks`
                    # so the 24/7 daemon never cancels, expires, rewrites TP/SL, or blocks v37 AutoTrade slots!
                    if not is_live:
                        coindcx_engine.register_app_trade_lock(
                            pair=selected_pair, direction=trade_dir, entry=limit_entry_px,
                            stop_loss=rec_sl, tp1=rec_tp1, tp2=rec_tp2,
                            entry2_sweep=rec_e2,
                            margin_inr=trade_margin_inr, leverage=trade_leverage, qty1=active_trade["crypto_qty"],
                            mode="Manual Paper Execution",
                            is_live_exchange=False,
                            entry2_order_id="",
                            tp1_order_id="FULL_RUNNER_SL_RATCHET_AT_TP1" if _is_full_runner else "DAEMON_50PCT_REDUCE_AT_TP1",
                            strategy_id=_sig_sid,
                            is_manual=True,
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
                        "strategy_name": (f"{_sig_strat_obj.name} (Staging Paper)" if _is_staging_env else _sig_strat_obj.name),
                        "trigger_reason": active_trade.get("trigger_reason", ""),
                        "is_staging_paper": bool(_is_staging_env),
                        "worksheet_name": "Staging_Trades" if _is_staging_env else "Live_Trades",
                    }

                    if is_live or already_reached:
                        st.session_state.active_position = order_record
                        st.session_state.executed_trades.insert(0, order_record)
                        log_trade_to_google_sheet(order_record, return_details=True)
                        if not _is_staging_env and not _is_experiment_env:
                            send_trade_email(
                                pair=selected_pair, direction=trade_dir, entry=limit_entry_px, stop_loss=active_trade["stop_loss"],
                                tp1=active_trade["tp1"], tp2=active_trade["tp2"], margin_inr=trade_margin_inr,
                                leverage=trade_leverage, kind="EXECUTED",
                                note="Live order submitted." if is_live else "Paper order filled.",
                                strategy_name=_sig_strat_obj.name, strategy_id=_sig_sid,
                                trigger_reason=active_trade.get("trigger_reason", "")
                            )
                        msg_out = f"{trade_dir} {active_trade['crypto_qty']} {cur_asset} @ {fmt_px(limit_entry_px)} ({live_api_msg or 'Filled'})"
                    else:
                        st.session_state.setdefault("paper_pending_orders", []).insert(0, order_record)
                        msg_out = f"Resting Paper Limit {trade_dir} {cur_asset} @ {fmt_px(limit_entry_px)} queued."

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

    if st.session_state.executed_trades or (not _is_staging_env and st.session_state.api_error_logs):
        _exp_lbl = (
            f"Paper Session Orders ({len(st.session_state.executed_trades)})"
            if _is_staging_env
            else f"Session Orders ({len(st.session_state.executed_trades)}) & API Logs ({len(st.session_state.api_error_logs)})"
        )
        with st.expander(_exp_lbl, expanded=False, icon=":material/description:"):
            if st.session_state.executed_trades:
                st.dataframe(pd.DataFrame([
                    {
                        "Time": t["timestamp"].split()[1], "Asset": clean_sym(t.get("pair", selected_pair)),
                        "Side": t["signal"], "Entry": fmt_px(t["entry"]), "TP1": fmt_px(t["tp1"]),
                        "SL": fmt_px(t["stop_loss"]), "Margin": f"₹{t.get('margin_inr', 0):,.0f}"
                    }
                    for t in st.session_state.executed_trades[:8]
                ]), use_container_width=True, hide_index=True)
            if (not _is_staging_env) and st.session_state.api_error_logs:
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
        if _is_staging_env or _is_experiment_env:
            _p_hdr_l, _p_hdr_r = st.columns([3.2, 1.1], vertical_alignment="center")
            with _p_hdr_l:
                st.html(
                    f'<div style="display:flex;align-items:center;gap:7px;font-size:0.82rem;color:{subtext_color};">'
                    f'{ui_icons.orb_3d("amber", size=9)}'
                    f'<span><b>PAPER TRADING ONLY</b> • Live public prices from CoinDCX (your real CoinDCX positions &amp; orders are completely isolated) • Auto-refreshing every 15s</span></div>'
                )
            with _p_hdr_r:
                if st.button("Refresh Paper Prices", icon=":material/refresh:", key="btn_refresh_paper_pos_now", use_container_width=True):
                    get_cached_ticker.clear()
                    st.rerun(scope="app")

            _stg_cfg_p = coindcx_engine.get_autotrade_config()
            _paper_pos_list = coindcx_engine.get_staging_paper_positions(_stg_cfg_p)
            _p_tot_margin = sum(float(p["locked_margin_inr"]) for p in _paper_pos_list)
            _p_tot_unreal = sum(float(p["pnl_inr"]) for p in _paper_pos_list)
            _p_unreal_pct = (_p_tot_unreal / _p_tot_margin * 100.0) if _p_tot_margin > 0 else 0.0
            _p_realized = float(_stg_cfg_p.get("paper_realized_pnl_inr", 0.0) or 0.0)

            _pw_pos_snap = coindcx_engine.get_paper_wallet_snapshot(_auto_cfg)
            ps1, ps2, ps3, ps4 = st.columns(4)
            ps1.metric("Open Paper Positions", len(_paper_pos_list))
            ps2.metric("Paper Margin Deployed", f"₹{_p_tot_margin:,.0f}")
            ps3.metric("Paper Trade Unrealized PnL", f"{'+' if _p_tot_unreal >= 0 else ''}₹{_p_tot_unreal:,.2f}", f"{_p_unreal_pct:+.2f}%")
            ps4.metric("Paper Trade Realized PnL", f"{'+' if _p_realized >= 0 else ''}₹{_p_realized:,.2f}")
            st.caption(
                f"**Paper Wallet:** ₹{_pw_pos_snap['total_inr']:,.2f} | **Free:** ₹{_pw_pos_snap['available_inr']:,.2f} | "
                f"**Daily ₹{int(coindcx_engine.STAGING_DAILY_RESET_WALLET_INR):,} Reset:** "
                + ("Queued until open paper positions close" if _pw_pos_snap.get("pending_morning_reset") else f"Active (Last reset: {_pw_pos_snap.get('last_reset_date') or 'Today'})")
            )

            if _paper_pos_list and st.button("Close All Paper Positions (Paper Only)", icon=":material/cancel:", key="stg_close_all_paper", type="primary", use_container_width=True):
                _p_msgs = []
                for _pp_row in list(_paper_pos_list):
                    _ok_c, _msg_c, _ = coindcx_engine.close_staging_paper_position(_pp_row["lock_key"], exit_reason="Manual Paper Close All")
                    _p_msgs.append(_msg_c)
                get_cached_signals_scan.clear()
                st.session_state["_stg_paper_close_msg"] = " | ".join(_p_msgs)
                st.rerun(scope="app")

            if st.session_state.get("_stg_paper_close_msg"):
                st.success(st.session_state.pop("_stg_paper_close_msg"))

            if not _paper_pos_list:
                st.info(
                    "No open **Paper Positions** right now. When MTF or Box Sweep AutoTrade triggers on live market prices, "
                    "positions appear here with live unrealized PnL and `Staging_Trades` logging.",
                    icon=":material/info:",
                )
            for _pp in _paper_pos_list:
                _pr = _pp["pair"]
                _sym_p = clean_sym(_pr)
                _lk_k = _pp["lock_key"]
                _is_l = _pp["direction"] == "LONG"
                _p_col = "#10b981" if _pp["pnl_inr"] >= 0 else "#ef4444"
                _p_sgn = "+" if _pp["pnl_inr"] >= 0 else ""
                _sid_lbl = (
                    strategy_registry.active_autotrade_label()
                    if _pp["strategy_id"] == "mtf_ema50_1d_4h_1h"
                    else strategy_registry.active_manual_label()
                )
                with st.container(border=True):
                    st.html(
                        f"<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;'>"
                        f"<div style='display:flex;align-items:center;gap:8px;flex-wrap:wrap;'>"
                        f"<span class='{'badge-buy' if _is_l else 'badge-sell'}'>{_pp['direction']} {_sym_p}/USDT</span>"
                        f"<span style='font-size:0.74rem;padding:2px 8px;border-radius:8px;background:rgba(245,158,11,0.18);border:1px solid rgba(245,158,11,0.45);color:#f59e0b;font-weight:800;'>PAPER ONLY</span>"
                        f"<b style='color:{text_color};'>{_pp['quantity']:g} @ {fmt_px(_pp['entry_price'])} ({_pp['leverage']}x)</b>"
                        f"<span style='font-size:0.78rem;color:{subtext_color};'>[{_sid_lbl}]</span>"
                        f"</div>"
                        f"<span style='font-size:0.95rem;font-weight:800;color:{_p_col};'>{_p_sgn}₹{_pp['pnl_inr']:,.2f} ({_p_sgn}{_pp['roe_pct']:.2f}% ROE)</span>"
                        f"</div>"
                    )
                    pm1, pm2, pm3, pm4 = st.columns(4)
                    pm1.metric("Live Mark Price", fmt_px(_pp["mark_price"]))
                    pm2.metric("Current SL", fmt_px(_pp["stop_loss"]) if _pp["stop_loss"] > 0 else "—")
                    pm3.metric("TP1", fmt_px(_pp["tp1"]) if _pp["tp1"] > 0 else "—")
                    pm4.metric("TP2", fmt_px(_pp["tp2"]) if _pp["tp2"] > 0 else "—")
                    st.caption(
                        f"Margin: `₹{_pp['locked_margin_inr']:,.2f}` • Opened: `{_pp['opened_at'] or '—'}` • "
                        f"Mode: `{_pp['tp1_order_id'] or 'STANDARD'}` • Lock: `{_lk_k}`"
                    )
                    pb1, pb2 = st.columns(2)
                    pb1.button(
                        f"View {_sym_p} Chart", icon=":material/candlestick_chart:",
                        key=f"stg_view_chart_{_lk_k}", use_container_width=True,
                        on_click=_switch_pair_and_nav, args=(_pr, "📈 Chart & Levels", None, None, _pp["strategy_id"]),
                    )
                    if pb2.button(f"Close Paper {_sym_p}", icon=":material/close:", key=f"stg_close_paper_{_lk_k}", use_container_width=True):
                        _ok_cp, _msg_cp, _ = coindcx_engine.close_staging_paper_position(_lk_k, exit_reason="Manual Paper Close")
                        get_cached_signals_scan.clear()
                        if _ok_cp:
                            st.session_state["_stg_paper_close_msg"] = _msg_cp
                        else:
                            st.error(_msg_cp)
                        st.rerun(scope="app")
            return

        pos_hdr_l, pos_hdr_r = st.columns([3.2, 1.1], vertical_alignment="center")
        with pos_hdr_l:
            _pos_sync_ts = float(coindcx_engine._ACTIVE_POSITIONS_CACHE.get("last_ok_ts", 0.0) or 0.0)
            _pos_sync_lbl = (
                datetime.fromtimestamp(_pos_sync_ts, IST).strftime("%H:%M:%S IST")
                if _pos_sync_ts > 0
                else "Syncing..."
            )
            st.html(
                f'<div style="display:flex;align-items:center;gap:7px;font-size:0.82rem;color:{subtext_color};">'
                f'{ui_icons.orb_3d("bull", size=9)}'
                f'<span>Auto-refreshing every 15s • Last CoinDCX sync: <code>{_pos_sync_lbl}</code></span></div>'
            )
        with pos_hdr_r:
            if st.button("Refresh Positions & Orders", icon=":material/refresh:", key="btn_refresh_pos_orders_now", use_container_width=True):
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
                st.caption("Synchronizing live positions & Cloud NAT session with CoinDCX...")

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

        if live_positions and st.button("Emergency Close All Positions", icon=":material/cancel:", key="lt_close_all", type="primary", use_container_width=True):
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
                    f"**CoinDCX Live Sync Notice (`{_auth_err}`)**\n\n"
                    f"- **Active API Key:** `{_key_mask}`\n"
                    f"- **Detected Outbound NAT IP(s):** `{_ip_diag.get('comma_separated') or 'Scanning...'}`\n"
                    f"- If you recently created a new CoinDCX API Key or Streamlit Cloud assigned a new outbound IP, "
                    f"ensure the IP(s) above are allowlisted on your CoinDCX API Key (or update `COINDCX_API_KEY` & `COINDCX_API_SECRET` in Streamlit Secrets).",
                    icon=":material/warning:",
                )
            else:
                st.info("No open positions or resting paper orders right now.", icon=":material/info:")
            if st.button("Force Live Position & NAT Sync Now", icon=":material/refresh:", key="btn_force_live_pos_sync", use_container_width=True):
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
            _pos_strat_lbl = (
                strategy_registry.active_autotrade_label() if _pos_strat_id == "mtf_ema50_1d_4h_1h"
                else (strategy_registry.active_manual_label() if _pos_strat_id == "box_theory" else strategy_registry.get_strategy(_pos_strat_id).short)
            )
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

            ratchet, target_sl = "Waiting for TP1", None
            if tp1 and tp2:
                half = (tp1 + tp2) / 2.0
                reached = (lambda lvl: mark_p >= lvl) if is_long else (lambda lvl: mark_p <= lvl)
                tp1_lock_already_hit = bool(pair_lock.get("tp1_hit"))
                if reached(half):
                    ratchet, target_sl = "≥50% to TP2: Ratchet SL to TP1", tp1
                elif reached(tp1) or tp1_lock_already_hit:
                    prof_sl = coindcx_engine.compute_tp1_profit_lock_sl(pr, p["direction"], entry_p, tp1)
                    ratchet, target_sl = f"TP1 reached: Lock SL in Profit ({fmt_px(prof_sl)})", prof_sl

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
                    f"View {sym_p} Chart",
                    icon=":material/candlestick_chart:",
                    key=f"lt_focus_{pid}",
                    use_container_width=True,
                    on_click=_switch_pair_and_nav,
                    args=(pr, "📈 Chart & Levels", None),
                ):
                    st.rerun(scope="app")
                _pos_is_autotrade = bool(pair_lock) and not (
                    bool(pair_lock.get("is_manual", False)) or ("manual" in str(pair_lock.get("mode") or "").lower())
                )
                if b2.button("Sync TP1+TP2+SL", icon=":material/shield:", key=f"lt_sync_all_{pid}", use_container_width=True):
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
                            is_manual=not _pos_is_autotrade,
                            register_lock=_pos_is_autotrade,
                        )
                        get_cached_positions.clear()
                        get_cached_open_orders.clear()
                    if s_ok:
                        st.success(s_msg, icon=":material/check_circle:")
                        st.rerun()
                    else:
                        st.error(s_msg)
                if target_sl is not None:
                    better = (cur_sl is None) or ((target_sl > float(cur_sl)) if is_long else (target_sl < float(cur_sl)))
                    if better and b3.button("Ratchet SL", icon=":material/lock:", key=f"lt_ratchet_{pid}", use_container_width=True):
                        ok, m = update_coindcx_position_tpsl(pid, cur_tp or tp2, target_sl, pair=pr)
                        get_cached_positions.clear()
                        get_cached_open_orders.clear()
                        (st.success if ok else st.error)(m)
                if b4.button(f"Close {sym_p}", icon=":material/close:", key=f"lt_close_{pid}", use_container_width=True):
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

                with st.expander(f"Edit TP1 / TP2 / SL — {sym_p}", icon=":material/tune:"):
                    step = 0.01 if mark_p > 1.0 else 0.0001
                    fmt_s = "%.3f" if mark_p > 1.0 else "%.4f"
                    e1, e2, e3 = st.columns(3)
                    new_tp1 = e1.number_input("TP1 50% Limit ($)", value=float(tp1), step=step, format=fmt_s, key=f"lt_tp1_{pid}")
                    new_tp2 = e2.number_input("TP2 Runner ($)", value=float(cur_tp or tp2), step=step, format=fmt_s, key=f"lt_tp_{pid}")
                    new_sl = e3.number_input("Stop Loss ($)", value=float(cur_sl or sl_target), step=step, format=fmt_s, key=f"lt_sl_{pid}")
                    if st.button("Save & Sync TP1 / TP2 / SL to CoinDCX", icon=":material/save:", key=f"lt_save_{pid}", type="primary", use_container_width=True):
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
                            is_manual=not _pos_is_autotrade,
                            register_lock=_pos_is_autotrade,
                        )
                        get_cached_positions.clear()
                        get_cached_open_orders.clear()
                        if s_ok:
                            st.success(s_msg, icon=":material/check_circle:")
                            st.rerun()
                        else:
                            st.error(s_msg)

        if live_open_orders:
            st.html(
                ui_icons.heading_3d_html(
                    "ledger",
                    "Live CoinDCX Open Orders (Entry / TP1 50% Book & TP/SL Brackets)",
                    size=22,
                    font_size="1.05rem",
                    text_color=text_color,
                    sub_color=subtext_color,
                    margin_top="8px",
                    margin_bottom="4px",
                )
            )
            st.caption("Note: Opposite-side `TP1 50% Profit-Book Limit` orders are resting profit-taking orders for already-open positions, not pending entry orders.")
            for o in live_open_orders:
                o_id = o.get("id", "")
                o_pair = o.get("pair", "")
                o_side = str(o.get("side", "")).upper()
                o_px = o.get("price") or o.get("stop_price") or 0
                o_meta = coindcx_engine.classify_coindcx_open_order(o, live_positions=live_positions, locks_map=locks_map)
                role_tag = ui_icons.strip_emojis(str(o_meta["role_label"]))
                qty_str = (
                    f"{o_meta['remaining_qty']:g} / {o_meta['total_qty']:g} rem"
                    if o_meta["is_partial"]
                    else f"{o_meta['remaining_qty']:g}"
                )
                status_tag = ui_icons.strip_emojis(str(o_meta["status_label"]))
                with st.container(border=True):
                    oc1, oc2 = st.columns([3.5, 1])
                    oc1.markdown(
                        f"**{o_side} {clean_sym(o_pair)}** ({role_tag}) • Qty `{qty_str}` @ `{fmt_px(float(o_px))}` • `{status_tag}`"
                    )
                    if oc2.button("Cancel Order", icon=":material/close:", key=f"cancel_live_ord_{o_id}", use_container_width=True):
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
                st.markdown(f"**Paper Position** — {'LONG' if is_b else 'SHORT'} {clean_sym(pr)} ({qty} @ {fmt_px(e_px)})")
                q1, q2, q3 = st.columns(3)
                q1.metric("Mark Price", fmt_px(px) if px else "—")
                q2.metric("SL / TP1", f"{fmt_px(float(paper.get('stop_loss', 0)))} / {fmt_px(float(paper.get('tp1', 0)))}")
                q3.metric("Unrealized PnL", f"{'+' if p_inr >= 0 else ''}₹{p_inr:,.2f}")
                if st.button("Close Paper Position", icon=":material/close:", key="lt_close_paper", use_container_width=True):
                    st.session_state.realized_pnl_inr += p_inr
                    st.session_state.active_position = None
                    coindcx_engine.clear_autotrade_active_lock()
                    st.rerun(scope="app")

        if pending_paper:
            st.html(
                ui_icons.heading_3d_html(
                    "ledger",
                    "Resting Paper Limit Orders",
                    size=22,
                    font_size="1.05rem",
                    text_color=text_color,
                    sub_color=subtext_color,
                    margin_top="8px",
                    margin_bottom="4px",
                )
            )
            for idx, p_ord in enumerate(list(pending_paper)):
                p_pair = p_ord.get("pair", "")
                p_entry = float(p_ord.get("entry", 0.0))
                with st.container(border=True):
                    c1, c2 = st.columns([3, 1])
                    c1.markdown(f"**{p_ord.get('direction', 'BUY')} LIMIT {clean_sym(p_pair)}** • Qty `{p_ord['crypto_qty']}` @ `{fmt_px(p_entry)}`")
                    if c2.button("Cancel", icon=":material/close:", key=f"lt_cancel_pending_{idx}", use_container_width=True):
                        st.session_state.paper_pending_orders.remove(p_ord)
                        st.rerun()

    _render_live_positions_tab_fragment()

# ==============================================================================
# SECTION 3B: FUNDS, CAPITAL FLOWS & LIFETIME PORTFOLIO GROWTH
# ==============================================================================
elif active_section == "💰 Funds" and _is_staging_env:
    def _fmt_signed_inr(val: float) -> str:
        _v = float(val or 0.0)
        return f"+₹{_v:,.2f}" if _v >= 0 else f"-₹{abs(_v):,.2f}"

    _pf_l, _pf_r, _pf_cln = st.columns([2.9, 1.0, 1.05], vertical_alignment="center")
    with _pf_l:
        st.html(
            ui_icons.heading_3d_html(
                "funds",
                f"Staging Paper Funds & Daily ₹{int(coindcx_engine.STAGING_DAILY_RESET_WALLET_INR):,} Reset Ledger",
                "Strictly isolated paper wallet (no live CoinDCX wallet sync). Refreshes to ₹3,00,000 once daily when all paper positions are closed.",
                size=26,
                font_size="1.18rem",
                text_color=text_color,
                sub_color=subtext_color,
                margin_top="2px",
                margin_bottom="6px",
            )
        )
    with _pf_r:
        if st.button("Refresh Paper Ledger", icon=":material/refresh:", key="btn_refresh_paper_funds", type="primary", use_container_width=True):
            get_cached_sheet_trades.clear()
            get_cached_ticker.clear()
            st.rerun()
    with _pf_cln:
        with st.popover("Clean Paper Journal", icon=":material/delete_sweep:", use_container_width=True):
            st.warning(
                "Clears **all previous paper trade rows** from `Staging_Trades` & `Staging_Wallet_Resets` "
                "and resets paper PnL, Vault & Top-Ups to ₹0.\n\n"
                "If no paper positions are open, Paper Wallet resets to **₹3,00,000**. "
                "**Main `Live_Trades` & `Closed_Trades` are never touched.**",
                icon=":material/warning:",
            )
            if st.button("Yes, Clean Paper Journal", icon=":material/delete_forever:", key="btn_confirm_clean_paper_journal", type="primary", use_container_width=True):
                with st.spinner("Cleaning Staging paper trade journal..."):
                    _ok_cj, _msg_cj = coindcx_engine.clean_staging_paper_journal_and_stats(clear_resets=True)
                get_cached_sheet_trades.clear()
                get_cached_signals_scan.clear()
                st.session_state["_stg_journal_clean_msg"] = (_ok_cj, _msg_cj)
                st.rerun()

    if st.session_state.get("_stg_journal_clean_msg"):
        _cj_ok, _cj_txt = st.session_state.pop("_stg_journal_clean_msg")
        (st.success if _cj_ok else st.error)(_cj_txt, icon=":material/check_circle:" if _cj_ok else ":material/error:")

    _pw_snap_f = coindcx_engine.get_paper_wallet_snapshot(_auto_cfg)
    _paper_pos_f = coindcx_engine.get_staging_paper_positions(_auto_cfg)
    _sheet_f = get_cached_sheet_trades() or {}
    _pf_unreal = sum(float(p.get("pnl_inr", 0.0) or 0.0) for p in _paper_pos_f)
    _pf_locked = sum(float(p.get("locked_margin_inr", 0.0) or 0.0) for p in _paper_pos_f)
    _pf_unreal_pct = (_pf_unreal / _pf_locked * 100.0) if _pf_locked > 0 else 0.0
    _pf_realized = float(_sheet_f.get("staging_net_realized_pnl_inr", _auto_cfg.get("paper_realized_pnl_inr", 0.0)) or 0.0)
    _pf_stg_closed = int(_sheet_f.get("staging_total_closed", 0) or 0)
    _pf_stg_w = int(_sheet_f.get("staging_win_count", 0) or 0)
    _pf_stg_l = int(_sheet_f.get("staging_loss_count", 0) or 0)
    _pf_stg_wr = round((_pf_stg_w / _pf_stg_closed) * 100.0, 1) if _pf_stg_closed > 0 else 0.0
    _pf_tgt = float(coindcx_engine.STAGING_DAILY_RESET_WALLET_INR)
    _pf_slots = int(coindcx_engine.STAGING_MAX_CONCURRENT_TRADES)
    _pf_lev = int(coindcx_engine.STAGING_DEFAULT_LEVERAGE)
    _pf_slot_margin = round(_pf_tgt * float(coindcx_engine.STAGING_ALLOCATION_FRACTION), 2)
    _pf_rst_short = "Pending" if _pw_snap_f.get("pending_morning_reset") else "Active"

    pf1, pf2, pf3, pf4 = st.columns(4)
    pf1.metric("Paper Wallet Balance", f"₹{_pw_snap_f['total_inr']:,.2f}", f"Free ₹{_pw_snap_f['available_inr']:,.0f} • Lock ₹{_pw_snap_f['locked_inr']:,.0f}")
    pf2.metric("Daily Reset Target", f"₹{_pf_tgt:,.0f}", f"{_pf_slots} Slots • {_pf_lev}x • {_pf_rst_short}")
    pf3.metric("Paper Trade Unrealized PnL", _fmt_signed_inr(_pf_unreal), f"{_pf_unreal_pct:+.2f}% on locked")
    pf4.metric("Paper Trade Realized PnL", _fmt_signed_inr(_pf_realized), f"{_pf_stg_w}W / {_pf_stg_l}L ({_pf_stg_wr}% WR)")

    pf5, pf6, pf7, pf8 = st.columns(4)
    pf5.metric("Profit Skimmed (Vault)", f"₹{float(_pw_snap_f.get('withdrawn_inr', 0.0) or 0.0):,.2f}")
    pf6.metric("Top-Ups Added", f"₹{float(_pw_snap_f.get('topups_inr', 0.0) or 0.0):,.2f}")
    _pf_net_cf = float(_pw_snap_f.get("net_pnl_inr", 0.0) or 0.0)
    pf7.metric("Net Paper Cashflow", _fmt_signed_inr(_pf_net_cf))
    pf8.metric("Default Margin / Slot", f"₹{_pf_slot_margin:,.0f}", f"{_pf_lev}x Default Leverage")

    ptab_trades, ptab_resets = st.tabs(["Staging_Trades Ledger", "Staging_Wallet_Resets Daily Log"])
    with ptab_trades:
        _stg_tr_rows = list(_sheet_f.get("staging_trades") or [])
        if not _stg_tr_rows:
            st.info("No paper trades logged in `Staging_Trades` yet.", icon=":material/info:")
        else:
            _stg_tr_df = pd.DataFrame(list(reversed(_stg_tr_rows)))
            st.dataframe(_stg_tr_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download Staging_Trades CSV",
                icon=":material/download:",
                data=_stg_tr_df.to_csv(index=False).encode("utf-8"),
                file_name=f"staging_trades_{datetime.now(IST).strftime('%Y%m%d')}.csv",
                mime="text/csv",
                key="dl_staging_trades_csv",
            )
    with ptab_resets:
        _stg_rst_rows = list(_sheet_f.get("staging_wallet_resets") or [])
        if not _stg_rst_rows:
            st.info("No daily ₹3,00,000 wallet resets logged in `Staging_Wallet_Resets` yet.", icon=":material/info:")
        else:
            _stg_rst_df = pd.DataFrame(list(reversed(_stg_rst_rows)))
            st.dataframe(_stg_rst_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download Staging_Wallet_Resets CSV",
                icon=":material/download:",
                data=_stg_rst_df.to_csv(index=False).encode("utf-8"),
                file_name=f"staging_wallet_resets_{datetime.now(IST).strftime('%Y%m%d')}.csv",
                mime="text/csv",
                key="dl_staging_wallet_resets_csv",
            )

elif active_section == "💰 Funds":
    f_hdr_l, f_hdr_r = st.columns([3.2, 1.1], vertical_alignment="center")
    with f_hdr_l:
        st.html(
            ui_icons.heading_3d_html(
                "funds",
                "CoinDCX Futures Funds & Lifetime Capital Growth",
                "Live audit of every CoinDCX Futures Wallet credit, debit, transfer, trade settlement, and funding fee from Day 1.",
                size=26,
                font_size="1.18rem",
                text_color=text_color,
                sub_color=subtext_color,
                margin_top="2px",
                margin_bottom="6px",
            )
        )
    with f_hdr_r:
        if st.button("Refresh CoinDCX Ledger", icon=":material/refresh:", key="btn_refresh_funds_ledger", type="primary", use_container_width=True):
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
            f"**CoinDCX Futures Ledger Fetch Notice:** `{ledger_res.get('error') or 'Unable to load transaction history'}`\n\n"
            f"- Current Synced Futures Wallet Value: **₹{float(wallet_funds.get('total_inr', 0.0) or 0.0):,.2f}** "
            f"(Available: ₹{float(wallet_funds.get('available_inr', 0.0) or 0.0):,.2f})\n"
            f"- Click **Refresh CoinDCX Ledger** above to retry, or upload your exported CoinDCX CSV in the **Bank / Spot Statement** tab below.",
            icon=":material/warning:",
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
            f"**Ledger Coverage:** `{funds_summary['first_tx_ist']}` → `{funds_summary['latest_tx_ist']}` • "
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
            title=dict(text="Futures Wallet Equity vs Net Capital Invested (₹)", font=dict(size=14, color=text_color)),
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
        "Deposits & Withdrawals",
        "Monthly Growth",
        "Full Ledger & Audit",
        "Bank / Spot Statement CSV",
    ])

    with ftab_tr:
        tr_rows = list(funds_summary.get("transfers_rows") or [])
        if not tr_rows:
            st.info("No Futures Wallet deposit or withdrawal transfer records found yet.", icon=":material/info:")
        else:
            tr_filter = st.selectbox(
                "Filter Transfers",
                ["All Transfers", "Deposits Only", "Withdrawals Only"],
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
                "Download Transfers CSV",
                icon=":material/download:",
                data=tr_df.to_csv(index=False).encode("utf-8"),
                file_name=f"coindcx_futures_transfers_{datetime.now(IST).strftime('%Y%m%d')}.csv",
                mime="text/csv",
                key="dl_funds_transfers_csv",
            )

    with ftab_mo:
        mo_rows = list(funds_summary.get("monthly_rows") or [])
        if not mo_rows:
            st.info("No monthly Futures transaction history available yet.", icon=":material/info:")
        else:
            mo_df = pd.DataFrame(list(reversed(mo_rows)))  # latest month first
            st.dataframe(mo_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download Monthly Summary CSV",
                icon=":material/download:",
                data=mo_df.to_csv(index=False).encode("utf-8"),
                file_name=f"coindcx_futures_monthly_growth_{datetime.now(IST).strftime('%Y%m%d')}.csv",
                mime="text/csv",
                key="dl_funds_monthly_csv",
            )

    with ftab_aud:
        r_rows = list(funds_summary.get("reason_rows") or [])
        rec_bal = funds_summary["ledger_reconciled_balance_inr"]
        rec_diff = funds_summary["ledger_reconciliation_diff_inr"]
        st.html(
            ui_icons.heading_3d_html(
                "ledger",
                "CoinDCX Ledger Category Audit & Reconciliation",
                size=22,
                font_size="1.05rem",
                text_color=text_color,
                sub_color=subtext_color,
                margin_top="4px",
                margin_bottom="6px",
            )
        )
        ac1, ac2, ac3 = st.columns(3)
        ac1.metric("Reconciled Ledger Net Sum", f"₹{rec_bal:,.2f}")
        ac2.metric("Live Realized Futures Wallet", f"₹{cur_realized_inr:,.2f}")
        ac3.metric("Reconciliation Delta", f"{'+' if rec_diff >= 0 else ''}₹{rec_diff:,.2f}")
        if r_rows:
            st.dataframe(pd.DataFrame(r_rows), use_container_width=True, hide_index=True)

        if funds_summary["spot_balances"]:
            st.html(
                ui_icons.heading_3d_html(
                    "coin",
                    "CoinDCX Spot / Main Wallet Non-Zero Balances",
                    size=22,
                    font_size="1.05rem",
                    text_color=text_color,
                    sub_color=subtext_color,
                    margin_top="8px",
                    margin_bottom="6px",
                )
            )
            st.dataframe(pd.DataFrame(funds_summary["spot_balances"]), use_container_width=True, hide_index=True)

        all_desc = list(funds_summary.get("all_rows_desc") or [])
        if all_desc:
            st.html(
                ui_icons.heading_3d_html(
                    "ledger",
                    f"Full Transaction Ledger (Showing latest {min(500, len(all_desc))} of {len(all_desc):,})",
                    size=22,
                    font_size="1.05rem",
                    text_color=text_color,
                    sub_color=subtext_color,
                    margin_top="8px",
                    margin_bottom="6px",
                )
            )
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
                "Download Complete Ledger CSV",
                icon=":material/download:",
                data=full_df.to_csv(index=False).encode("utf-8"),
                file_name=f"coindcx_futures_full_ledger_{datetime.now(IST).strftime('%Y%m%d')}.csv",
                mime="text/csv",
                key="dl_funds_full_ledger_csv",
            )

    with ftab_csv:
        st.info(
            "**Why optional CSV upload?** CoinDCX's REST API exposes your complete **Futures Wallet** history "
            "(Universal Wallet ↔ Futures transfers, orders & funding — shown automatically above), "
            "but does **not** expose **Bank ↔ CoinDCX Spot INR** deposits/withdrawals via API.\n\n"
            "If you also want to track your total Bank INR Deposits & Withdrawals, export your INR statement CSV from "
            "**CoinDCX App/Web → Reports / Statement** and upload it below.",
            icon=":material/info:",
        )
        up_csv = st.file_uploader(
            "Upload CoinDCX INR Deposit / Withdrawal Statement CSV",
            type=["csv"],
            key="funds_bank_csv_uploader",
        )
        if up_csv is not None:
            parsed_csv = coindcx_engine.parse_coindcx_statement_csv(up_csv.getvalue())
            if not parsed_csv.get("ok"):
                st.error(f"{parsed_csv.get('error')}", icon=":material/error:")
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
    _ch_strat_opts = {
        "box_theory": f"{strategy_registry.active_manual_label()} ({strategy_registry.active_manual_summary()})",
        "mtf_ema50_1d_4h_1h": f"{strategy_registry.active_autotrade_label()} ({strategy_registry.active_autotrade_summary()} • AutoTrade)",
    }
    _ch_strat_key = f"chart_strategy_{selected_pair}"
    if st.session_state.get(_ch_strat_key) not in _ch_strat_opts:
        st.session_state[_ch_strat_key] = "box_theory"
    _preview_ch_strat = str(st.session_state.get(_ch_strat_key, "box_theory"))
    _mtf_lvls_ch = get_cached_strategy_levels("mtf_ema50_1d_4h_1h", selected_pair) or {}

    if levels or _mtf_lvls_ch:
        _bias = get_cached_bias(selected_pair)
        _bias_name = _bias["bias"]
        _bias_tone = "bull" if _bias_name == "BULLISH" else ("bear" if _bias_name == "BEARISH" else "amber")

        if _preview_ch_strat == "mtf_ema50_1d_4h_1h" and _mtf_lvls_ch:
            _ch_is_b1 = str(strategy_registry.get_strategy_tuning().get("mtf_entry_engine", "b1_1h200_e50slope") or "b1_1h200_e50slope").strip().lower() == "b1_1h200_e50slope"
            k1, k2, k3, k4, k5 = st.columns(5)
            if _ch_is_b1:
                _b1_ch_side = int(_mtf_lvls_ch.get("B1_1H_SIDE", 0) or 0)
                _b1_ch_lbl = "LONG" if _b1_ch_side == 1 else ("SHORT" if _b1_ch_side == -1 else "CASH")
                k1.metric("1H B1 Bias", _b1_ch_lbl)
                k2.metric("1H 200 EMA", fmt_px(_mtf_lvls_ch.get("EMA200_1H", 0.0)))
                k3.metric("1H 50 EMA", f"{fmt_px(_mtf_lvls_ch.get('EMA50_1H', 0.0))} ({float(_mtf_lvls_ch.get('SLOPE5_1H_PCT', 0.0)):+.2f}%)")
                k4.metric("1H ADX(14)", f"{float(_mtf_lvls_ch.get('ADX14_1H', 0.0)):.1f}")
                k5.metric("1D Macro Bias", str(_mtf_lvls_ch.get("MTF_BIAS", "CASH")))
                _mtf_b = _b1_ch_lbl
                _mtf_b_tone = "bull" if _b1_ch_side == 1 else ("bear" if _b1_ch_side == -1 else "amber")
                _runner_ch_txt = "4H→1D 50 EMA"
            else:
                k1.metric("1D Macro Bias", str(_mtf_lvls_ch.get("MTF_BIAS", "CASH")))
                k2.metric("1D 50 EMA", fmt_px(_mtf_lvls_ch.get("EMA50_1D", 0.0)))
                k3.metric("4H 50 EMA", fmt_px(_mtf_lvls_ch.get("EMA50_4H", 0.0)))
                k4.metric("1H 50 EMA", fmt_px(_mtf_lvls_ch.get("EMA50_1H", 0.0)))
                k5.metric("1D ADX(14)", f"{float(_mtf_lvls_ch.get('ADX14_1D', 0.0)):.1f}")
                _mtf_b = str(_mtf_lvls_ch.get("MTF_BIAS", "CASH"))
                _mtf_b_tone = "bull" if _mtf_b == "BULLISH" else ("bear" if _mtf_b == "BEARISH" else "amber")
                _runner_ch_txt = "1D 50 EMA"
            st.html(
                f'<div style="display:flex;align-items:center;gap:8px;font-size:0.80rem;color:{subtext_color};margin:4px 0 8px 0;line-height:1.45;">'
                f'{ui_icons.icon_3d("compass", size=19, margin_right=0)}'
                f'<span><b style="color:{text_color};">v{_DAEMON_VERSION} MTF V1a ({asset_name}):</b> '
                f'{ui_icons.orb_3d(_mtf_b_tone, size=9)} <b style="color:{text_color};">{_mtf_b}</b> • '
                f'4H Swing High <code>{fmt_px(_mtf_lvls_ch.get("SWING_4H_HIGH", 0.0))}</code> / '
                f'4H Swing Low <code>{fmt_px(_mtf_lvls_ch.get("SWING_4H_LOW", 0.0))}</code> • '
                f'Split Exit: <code>50% on {"4H ST(10,3) Flip" if str(strategy_registry.get_strategy_tuning().get("mtf_scale_out_mode", "supertrend_4h")) == "supertrend_4h" else "2x 4H Cross"} + BE</code> → <code>50% on {_runner_ch_txt}</code></span></div>'
            )
        elif levels:
            k1, k2, k3, k4, k5 = st.columns(5)
            k1.metric("Swing High (SH)", fmt_px(levels["SH"]))
            k2.metric("Range High (RH)", fmt_px(levels["RH"]))
            k3.metric("Midpoint (MID)", fmt_px(levels["MID"]))
            k4.metric("Range Low (RL)", fmt_px(levels["RL"]))
            k5.metric("Swing Low (SL)", fmt_px(levels["SL"]))

            _bias_reasons_html = ui_icons.md_code_to_html(" • ".join(_bias["reasons"]))
            st.html(
                f'<div style="display:flex;align-items:center;gap:8px;font-size:0.80rem;color:{subtext_color};margin:4px 0 8px 0;line-height:1.45;">'
                f'{ui_icons.icon_3d("compass", size=19, margin_right=0)}'
                f'<span><b style="color:{text_color};">{strategy_registry.active_manual_label()} — Daily Trend Bias ({asset_name}):</b> '
                f'{ui_icons.orb_3d(_bias_tone, size=9)} <b style="color:{text_color};">{_bias_name}</b> — {_bias_reasons_html}</span></div>'
            )

        pair_col, cs_col, tf_col, overlay_col, slider_col, live_col, reload_col = st.columns([1.15, 1.6, 0.78, 1.25, 0.85, 0.85, 0.82], vertical_alignment="center")
        with pair_col:
            st.selectbox(
                "Asset",
                GLOBAL_FUTURES_PAIRS,
                format_func=lambda p: f"{clean_sym(p)}/USDT{' • OPEN' if p in _active_pos_pairs else ''}",
                label_visibility="collapsed",
                key="pair_selector_widget",
                on_change=_on_pair_dropdown_change,
            )
        with cs_col:
            chart_strat_id = st.selectbox(
                "Chart Strategy",
                options=list(_ch_strat_opts.keys()),
                format_func=lambda k: _ch_strat_opts[k],
                label_visibility="collapsed",
                key=_ch_strat_key,
            )
        with tf_col:
            tf_options = ["15m", "1h", "4h", "1d"] if chart_strat_id == "mtf_ema50_1d_4h_1h" else ["5m", "15m", "1h", "4h", "1d"]
            _def_tf = "1h" if chart_strat_id == "mtf_ema50_1d_4h_1h" else "15m"
            cur_tf_idx = tf_options.index(st.session_state.chart_timeframe) if st.session_state.chart_timeframe in tf_options else tf_options.index(_def_tf)
            selected_tf = st.selectbox("Timeframe", tf_options, index=cur_tf_idx, label_visibility="collapsed", key=f"tf_select_{selected_pair}")
            if selected_tf != st.session_state.chart_timeframe:
                st.session_state.chart_timeframe = selected_tf
                st.rerun()
        with overlay_col:
            overlay_mode = st.selectbox(
                "Overlay Mode",
                ["Levels Only", "Both BUY & SELL Setups", "BUY Setup Only", "SELL Setup Only"] if chart_strat_id == "mtf_ema50_1d_4h_1h" else ["Both BUY & SELL Setups", "Price & Box Levels Only", "BUY Setup Only", "SELL Setup Only"],
                index=0, label_visibility="collapsed", key=f"overlay_mode_{selected_pair}_{chart_strat_id}"
            )
        with slider_col:
            candle_count = st.slider("Bars", min_value=30, max_value=150, value=75, step=15, label_visibility="collapsed", key=f"bars_{selected_pair}")
        with live_col:
            chart_auto_refresh = st.toggle(
                "Live 10s",
                value=True,
                key=f"chart_auto_refresh_{selected_pair}",
                help="Updates only the live price & price-level readout in-place every 10s without refreshing or collapsing an expanded chart.",
            )
        with reload_col:
            if st.button("Refresh", icon=":material/refresh:", key=f"btn_chart_refresh_{selected_pair}", use_container_width=True):
                get_cached_ticker.clear()
                st.rerun()

        _ch_brk = get_cached_shifted_box_state(selected_pair) or {} if chart_strat_id == "box_theory" else {}
        _ch_reconfig = _ch_brk.get("reconfig") if chart_strat_id == "box_theory" else None
        b_setup = calculate_trade_setup_details("BUY", levels, live_price, margin_inr, leverage, usd_inr, pair=selected_pair) if levels else None
        s_setup = calculate_trade_setup_details("SELL", levels, live_price, margin_inr, leverage, usd_inr, pair=selected_pair) if levels else None
        if chart_strat_id == "box_theory" and levels:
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
            _ch_plan = get_cached_strategy_plan("mtf_ema50_1d_4h_1h", selected_pair, float(live_price), float(margin_inr), int(leverage), float(usd_inr)) or {}
            if _ch_plan.get("BUY"):
                b_setup = _ch_plan["BUY"]
            if _ch_plan.get("SELL"):
                s_setup = _ch_plan["SELL"]

        active_tf = st.session_state.chart_timeframe
        _fetch_bars = max(int(candle_count), 700) if active_tf in ("5m", "15m", "1h") else int(candle_count)

        _live_line_col = "#1d4ed8" if is_light_theme else "#ffffff"
        # Lightweight 10s fragment: dynamically updates ONLY the Live Price & Level distances + in-place Plotly LIVE line.
        # The Plotly chart itself stays OUTSIDE this fragment so Fullscreen Expand / Zoom / Pan NEVER collapses or resets!
        @st.fragment(run_every="10s" if chart_auto_refresh else None)
        def _render_live_chart_fragment():
            _fresh_tk = fetch_live_ticker(selected_pair) or {}
            _ch_live_px = float(_fresh_tk.get("last_price", 0.0) or 0.0)
            if _ch_live_px <= 0:
                _ch_live_px = float(live_price or 0.0)
            _ch_24h = float(_fresh_tk.get("change_24h", 0.0) or 0.0)
            _ch_24h_col = "#10b981" if _ch_24h >= 0 else "#ef4444"
            _ch_upd_ts = datetime.now(IST).strftime("%H:%M:%S IST")
            _ch_state_lbl = "Live price ticks: 10s ON (chart stays locked when expanded)" if chart_auto_refresh else "Live price ticks: Paused"
            _dist_parts = []
            if _ch_live_px > 0:
                if chart_strat_id == "mtf_ema50_1d_4h_1h" and _mtf_lvls_ch:
                    for _dk, _dlbl in (("EMA50_1D", "1D 50 EMA"), ("EMA50_4H", "4H 50 EMA"), ("EMA50_1H", "1H 50 EMA")):
                        _dv = float(_mtf_lvls_ch.get(_dk, 0.0) or 0.0)
                        if _dv > 0:
                            _dpct = ((_ch_live_px - _dv) / _dv) * 100.0
                            _dist_parts.append(f"{_dlbl}: <code>{_dpct:+.2f}%</code>")
                elif levels:
                    for _dk, _dlbl in (("RH", "RH"), ("MID", "MID"), ("RL", "RL")):
                        _dv = float(levels.get(_dk, 0.0) or 0.0)
                        if _dv > 0:
                            _dpct = ((_ch_live_px - _dv) / _dv) * 100.0
                            _dist_parts.append(f"{_dlbl}: <code>{_dpct:+.2f}%</code>")
            _dist_html = (" &nbsp;•&nbsp; " + " | ".join(_dist_parts)) if _dist_parts else ""
            st.html(
                f'<div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;'
                f'font-size:0.80rem;color:{subtext_color};margin:2px 0 6px 0;padding:6px 11px;'
                f'background:{card_bg};border:1px solid {card_border};border-radius:9px;">'
                f'<span style="display:inline-flex;align-items:center;gap:7px;flex-wrap:wrap;">'
                f'{ui_icons.orb_3d("bull" if chart_auto_refresh else "neutral", size=9)}'
                f'<b style="color:{text_color};">Live {asset_name}/USDT:</b> '
                f'<b style="color:{text_color};font-size:0.92rem;">{fmt_px(_ch_live_px)}</b> '
                f'<span style="color:{_ch_24h_col};font-weight:700;">({_ch_24h:+.2f}% 24h)</span>'
                f'{_dist_html}'
                f'</span>'
                f'<span style="font-size:0.75rem;">Updated <code>{_ch_upd_ts}</code> • {_ch_state_lbl}</span>'
                f'</div>'
            )
            if _ch_live_px > 0:
                try:
                    import streamlit.components.v1 as _st_components
                    _px_lbl = fmt_px(_ch_live_px).replace('"', "")
                    _st_components.html(
                        f"""
                        <script>
                        (function() {{
                            try {{
                                const livePx = {float(_ch_live_px)};
                                const liveLbl = "<b>LIVE: {_px_lbl}</b>";
                                const doc = window.parent.document;
                                const plots = doc.querySelectorAll('.js-plotly-plot');
                                if (!plots || !plots.length) return;
                                const gd = doc.querySelector('.st-key-live_candlestick_chart_wrap .js-plotly-plot') || plots[0];
                                const Plotly = window.parent.Plotly;
                                if (gd && Plotly && gd.layout) {{
                                    const relayoutUpdate = {{}};
                                    const shapes = gd.layout.shapes || [];
                                    for (let i = 0; i < shapes.length; i++) {{
                                        const sh = shapes[i];
                                        if (sh && sh.type === 'line' && sh.line && sh.line.color === '{_live_line_col}' && sh.line.dash === 'solid') {{
                                            relayoutUpdate['shapes[' + i + '].y0'] = livePx;
                                            relayoutUpdate['shapes[' + i + '].y1'] = livePx;
                                        }}
                                    }}
                                    const anns = gd.layout.annotations || [];
                                    for (let j = 0; j < anns.length; j++) {{
                                        const an = anns[j];
                                        if (an && typeof an.text === 'string' && an.text.indexOf('LIVE:') !== -1) {{
                                            relayoutUpdate['annotations[' + j + '].y'] = livePx;
                                            relayoutUpdate['annotations[' + j + '].text'] = liveLbl;
                                        }}
                                    }}
                                    if (Object.keys(relayoutUpdate).length > 0) {{
                                        Plotly.relayout(gd, relayoutUpdate);
                                    }}
                                    if (gd.data && gd.data.length > 0 && gd.data[0].type === 'candlestick') {{
                                        const c0 = gd.data[0];
                                        const n = (c0.close || []).length;
                                        if (n > 0) {{
                                            const newClose = Array.from(c0.close);
                                            const newHigh = Array.from(c0.high);
                                            const newLow = Array.from(c0.low);
                                            newClose[n - 1] = livePx;
                                            if (livePx > newHigh[n - 1]) newHigh[n - 1] = livePx;
                                            if (livePx < newLow[n - 1]) newLow[n - 1] = livePx;
                                            Plotly.restyle(gd, {{ close: [newClose], high: [newHigh], low: [newLow] }}, [0]);
                                        }}
                                    }}
                                }} else if (gd) {{
                                    // Fallback DOM label sync when Plotly is webpack-scoped: update LIVE badge text without re-mounting
                                    const texts = gd.querySelectorAll('g.annotation-text-g text');
                                    texts.forEach(function(t) {{
                                        if (t.textContent && t.textContent.indexOf('LIVE:') !== -1) {{
                                            t.textContent = 'LIVE: {_px_lbl}';
                                        }}
                                    }});
                                }}
                            }} catch (e) {{}}
                        }})();
                        </script>
                        """,
                        height=0,
                        width=0,
                    )
                except Exception:
                    pass

        _render_live_chart_fragment()

        # Render the full candlestick Plotly figure ONCE outside the 10s fragment so Fullscreen Expand NEVER collapses!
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
            df_chart_raw["EMA50_CALC"] = df_chart_raw["close"].ewm(span=50, adjust=False).mean()
            df_chart_raw["EMA200_CALC"] = df_chart_raw["close"].ewm(span=200, adjust=False).mean()
            df_chart = df_chart_raw.iloc[-int(candle_count):].reset_index(drop=True)
            ts_series = pd.to_datetime(df_chart["timestamp"], unit="ms")
            fig = go.Figure()

            if chart_strat_id == "box_theory" and levels:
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

            _ema50_col = "#7e22ce" if is_light_theme else "#e879f9"
            _ema200_col = "#b45309" if is_light_theme else "#facc15"
            fig.add_trace(go.Scatter(x=ts_series, y=df_chart["EMA50_CALC"], mode="lines", name=f"{active_tf} 50 EMA", line=dict(color=_ema50_col, width=2.6, dash="solid")))
            if chart_strat_id == "box_theory":
                fig.add_trace(go.Scatter(x=ts_series, y=df_chart["EMA200_CALC"], mode="lines", name=f"{active_tf} 200 EMA", line=dict(color=_ema200_col, width=2.4, dash="solid")))

            def _hc_fg(bg_hex: str) -> str:
                return "#0f172a" if bg_hex.lower() in ("#facc15", "#00e676", "#22d3ee", "#2dd4bf", "#38bdf8", "#00f5d4", "#a3e635", "#ff9f1c", "#fb923c", "#e879f9", "#fbbf24") else "#ffffff"

            if chart_strat_id == "mtf_ema50_1d_4h_1h" and _mtf_lvls_ch:
                _mtf_marker_specs = (
                    [
                        ("1D 50 EMA", "EMA50_1D", "#7e22ce"),
                        ("4H 50 EMA", "EMA50_4H", "#b45309"),
                        ("1H 50 EMA", "EMA50_1H", "#0369a1"),
                        ("4H Swing High", "SWING_4H_HIGH", "#dc2626"),
                        ("4H Swing Low", "SWING_4H_LOW", "#15803d"),
                    ]
                    if is_light_theme
                    else [
                        ("1D 50 EMA", "EMA50_1D", "#e879f9"),
                        ("4H 50 EMA", "EMA50_4H", "#facc15"),
                        ("1H 50 EMA", "EMA50_1H", "#22d3ee"),
                        ("4H Swing High", "SWING_4H_HIGH", "#ff4d6d"),
                        ("4H Swing Low", "SWING_4H_LOW", "#00e676"),
                    ]
                )
                for _mlbl, _mkey, _mcol in _mtf_marker_specs:
                    _mv = float(_mtf_lvls_ch.get(_mkey, 0.0) or 0.0)
                    if _mv > 0:
                        fig.add_hline(
                            y=_mv, line_dash="solid", line_color=_mcol, line_width=2.4,
                            annotation_text=f"<b>{_mlbl}: {fmt_px(_mv)}</b>",
                            annotation_position="top left" if _mkey in ("EMA50_1D", "EMA50_4H", "SWING_4H_HIGH") else "bottom left",
                            annotation_bgcolor=_mcol,
                            annotation_bordercolor="#0f172a" if is_light_theme else "#ffffff",
                            annotation_borderwidth=1,
                            annotation_font=dict(size=11, color=_hc_fg(_mcol)),
                        )
            elif chart_strat_id == "box_theory" and levels:
                _box_marker_specs = (
                    [
                        ("SH", "SH", "#b91c1c"),
                        ("RH", "RH", "#c2410c"),
                        ("MID", "MID", "#0284c7"),
                        ("RL", "RL", "#16a34a"),
                        ("SL", "SL", "#0f766e"),
                    ]
                    if is_light_theme
                    else [
                        ("SH", "SH", "#ff3b3b"),
                        ("RH", "RH", "#ff9f1c"),
                        ("MID", "MID", "#38bdf8"),
                        ("RL", "RL", "#00e676"),
                        ("SL", "SL", "#2dd4bf"),
                    ]
                )
                for lbl, key_l, col_l in _box_marker_specs:
                    fig.add_hline(
                        y=levels[key_l], line_dash="solid", line_color=col_l, line_width=2.4,
                        annotation_text=f"<b>{lbl}: {fmt_px(levels[key_l])}</b>",
                        annotation_position="top left" if key_l in ("SH", "RH", "MID") else "bottom left",
                        annotation_bgcolor=col_l,
                        annotation_bordercolor="#0f172a" if is_light_theme else "#ffffff",
                        annotation_borderwidth=1,
                        annotation_font=dict(size=11, color=_hc_fg(col_l)),
                    )
                if isinstance(_ch_reconfig, dict):
                    _rc_up = (_ch_reconfig.get("state") == "SHIFTED_UP")
                    _flip_lines = (
                        [
                            ("Flip RH", "RH", "#00f5d4"),
                            ("Flip MID", "MID", "#38bdf8"),
                            ("Flip RL (New Buy)", "RL", "#a3e635"),
                            ("Flip SL", "SL", "#2dd4bf"),
                        ]
                        if _rc_up
                        else [
                            ("Flip SH", "SH", "#fb923c"),
                            ("Flip RH (New Sell)", "RH", "#facc15"),
                            ("Flip MID", "MID", "#38bdf8"),
                            ("Flip RL", "RL", "#a3e635"),
                        ]
                    )
                    for _flbl, _fkl, _fcol in _flip_lines:
                        fig.add_hline(
                            y=_ch_reconfig[_fkl], line_dash="solid", line_color=_fcol, line_width=2.3, opacity=1.0,
                            annotation_text=f"<b>{_flbl}: {fmt_px(_ch_reconfig[_fkl])}</b>",
                            annotation_position="top left" if _fkl in ("SH", "RH", "MID") else "bottom left",
                            annotation_bgcolor=_fcol,
                            annotation_bordercolor="#0f172a",
                            annotation_borderwidth=1,
                            annotation_font=dict(size=11, color="#0f172a"),
                        )

            if _ch_live_px > 0:
                fig.add_hline(
                    y=_ch_live_px, line_dash="solid", line_color=_live_line_col, line_width=2.8,
                    annotation_text=f"<b>LIVE: {fmt_px(_ch_live_px)}</b>",
                    annotation_position="top right", annotation_bgcolor="#2563eb",
                    annotation_bordercolor=_live_line_col, annotation_borderwidth=1.5,
                    annotation_font=dict(size=12, color="#ffffff"),
                )

            _buy_e_col = "#15803d" if is_light_theme else "#00e676"
            _tp1_col = "#0369a1" if is_light_theme else "#38bdf8"
            _buy_sl_col = "#b91c1c" if is_light_theme else "#ff3b3b"
            _sell_e_col = "#be123c" if is_light_theme else "#ff4d8d"
            _sell_sl_col = "#c2410c" if is_light_theme else "#ff9f1c"
            if ("BUY" in overlay_mode or "Both" in overlay_mode) and b_setup:
                fig.add_hline(y=b_setup["entry"], line_dash="solid", line_color=_buy_e_col, line_width=2.2, annotation_text=f"<b>BUY Entry: {fmt_px(b_setup['entry'])}</b>", annotation_position="bottom right", annotation_font=dict(size=11, color=_hc_fg(_buy_e_col)), annotation_bgcolor=_buy_e_col, annotation_bordercolor="#0f172a" if is_light_theme else "#ffffff", annotation_borderwidth=1)
                fig.add_hline(y=b_setup["tp1"], line_dash="solid", line_color=_tp1_col, line_width=2.2, annotation_text=f"<b>BUY TP1: {fmt_px(b_setup['tp1'])}</b>", annotation_position="top right", annotation_font=dict(size=11, color=_hc_fg(_tp1_col)), annotation_bgcolor=_tp1_col, annotation_bordercolor="#0f172a" if is_light_theme else "#ffffff", annotation_borderwidth=1)
                fig.add_hline(y=b_setup["stop_loss"], line_dash="solid", line_color=_buy_sl_col, line_width=2.2, annotation_text=f"<b>BUY SL: {fmt_px(b_setup['stop_loss'])}</b>", annotation_position="bottom right", annotation_font=dict(size=11, color=_hc_fg(_buy_sl_col)), annotation_bgcolor=_buy_sl_col, annotation_bordercolor="#0f172a" if is_light_theme else "#ffffff", annotation_borderwidth=1)
            if ("SELL" in overlay_mode or "Both" in overlay_mode) and s_setup:
                fig.add_hline(y=s_setup["entry"], line_dash="solid", line_color=_sell_e_col, line_width=2.2, annotation_text=f"<b>SELL Entry: {fmt_px(s_setup['entry'])}</b>", annotation_position="top right", annotation_font=dict(size=11, color=_hc_fg(_sell_e_col)), annotation_bgcolor=_sell_e_col, annotation_bordercolor="#0f172a" if is_light_theme else "#ffffff", annotation_borderwidth=1)
                fig.add_hline(y=s_setup["tp1"], line_dash="solid", line_color=_tp1_col, line_width=2.2, annotation_text=f"<b>SELL TP1: {fmt_px(s_setup['tp1'])}</b>", annotation_position="bottom right", annotation_font=dict(size=11, color=_hc_fg(_tp1_col)), annotation_bgcolor=_tp1_col, annotation_bordercolor="#0f172a" if is_light_theme else "#ffffff", annotation_borderwidth=1)
                fig.add_hline(y=s_setup["stop_loss"], line_dash="solid", line_color=_sell_sl_col, line_width=2.2, annotation_text=f"<b>SELL SL: {fmt_px(s_setup['stop_loss'])}</b>", annotation_position="top right", annotation_font=dict(size=11, color=_hc_fg(_sell_sl_col)), annotation_bgcolor=_sell_sl_col, annotation_bordercolor="#0f172a" if is_light_theme else "#ffffff", annotation_borderwidth=1)

            fig.update_layout(
                height=480,
                template="plotly_dark" if not is_light_theme else "plotly_white",
                paper_bgcolor=plot_paper, plot_bgcolor=plot_bg, showlegend=True,
                dragmode="pan",
                uirevision=f"{selected_pair}_{active_tf}_{chart_strat_id}",
                legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1, font=dict(size=11)),
                xaxis=dict(
                    rangeslider=dict(visible=False),
                    fixedrange=False,
                    gridcolor=plot_grid,
                    tickfont=dict(color=axis_font, size=11),
                    showspikes=True,
                    spikemode="across",
                    spikesnap="cursor",
                    spikethickness=1,
                    spikecolor=subtext_color,
                ),
                yaxis=dict(
                    fixedrange=False,
                    gridcolor=plot_grid,
                    side="right",
                    tickfont=dict(color=axis_font, size=11),
                    showspikes=True,
                    spikemode="across",
                    spikesnap="cursor",
                    spikethickness=1,
                    spikecolor=subtext_color,
                ),
                margin=dict(l=10, r=10, t=28, b=15),
                hovermode="x",
            )
            with st.container(key="live_candlestick_chart_wrap"):
                st.plotly_chart(
                    fig,
                    use_container_width=True,
                    key=f"plotly_chart_{selected_pair}_{active_tf}_{chart_strat_id}",
                    config={
                        "scrollZoom": True,
                        "displayModeBar": True,
                        "displaylogo": False,
                        "doubleClick": "reset",
                        "responsive": True,
                        "modeBarButtonsToRemove": ["lasso2d", "select2d"],
                    },
                )
        else:
            st.error(f"Could not load {active_tf} candles for {selected_pair}.")

        if isinstance(_ch_reconfig, dict):
            if _ch_reconfig.get("state") == "SHIFTED_UP":
                _ch_rc_title = f"Broken Upper Box ({_ch_reconfig['trigger']} — Manual Shifted-Box Flip)"
                _ch_rc_body = (
                    f"AutoTrade RH/SH short fades are BLOCKED. Old resistance flipped to Support: "
                    f"Flip RL {fmt_px(_ch_reconfig['RL'])} / Flip SL {fmt_px(_ch_reconfig['SL'])} → "
                    f"Flip MID {fmt_px(_ch_reconfig['MID'])} → Flip RH {fmt_px(_ch_reconfig['RH'])} (Manual Only)."
                )
            else:
                _ch_rc_title = f"Broken Lower Box ({_ch_reconfig['trigger']} — Manual Shifted-Box Flip)"
                _ch_rc_body = (
                    f"AutoTrade RL/SL long fades are BLOCKED. Old support flipped to Resistance: "
                    f"Flip RH {fmt_px(_ch_reconfig['RH'])} / Flip SH {fmt_px(_ch_reconfig['SH'])} → "
                    f"Flip MID {fmt_px(_ch_reconfig['MID'])} → Flip RL {fmt_px(_ch_reconfig['RL'])} (Manual Only)."
                )
            st.html(ui_icons.banner_3d_html("sync", _ch_rc_title, _ch_rc_body, tone="info", is_light=is_light_theme, compact=True))

        # Manual Quick-Execute directly from Chart & Levels — STRICTLY v23 Box Sweep ONLY & gated by Sidebar toggle
        if manual_trade_enabled and chart_strat_id == "box_theory" and b_setup and s_setup:
            with st.container(border=True):
                _ch_strat_obj = strategy_registry.get_strategy("box_theory")
                _ch_wallet = get_cached_balance()
                _ch_man_badge = f"{strategy_registry.active_manual_label()} — Manual Only (No AutoTrade)"
                st.html(
                    f'<div style="display:flex;align-items:center;gap:9px;flex-wrap:wrap;margin-bottom:8px;">'
                    f'{ui_icons.icon_3d("manual", size=24, margin_right=0)}'
                    f'<span style="font-size:1.06rem;font-weight:800;color:{text_color};">Manual Quick-Execute from Chart — <code>{asset_name}/USDT</code> ({strategy_registry.active_manual_label()})</span>'
                    f'<span style="font-size:0.75rem;padding:2px 9px;border-radius:10px;background:rgba(245,158,11,0.16);border:1px solid rgba(245,158,11,0.38);color:#f59e0b;font-weight:700;">{_ch_man_badge}</span>'
                    f'</div>'
                )
                cq_dir_col, cq_mode_col, cq_fill_col, cq_m_col, cq_l_col = st.columns([1.2, 1.2, 1.0, 1.0, 0.9])
                _cq_dir_key = f"chart_quick_dir_{selected_pair}"
                if st.session_state.get(_cq_dir_key) not in ("BUY / LONG", "SELL / SHORT"):
                    st.session_state[_cq_dir_key] = "BUY / LONG" if _bias_name == "BULLISH" else "SELL / SHORT"
                with cq_dir_col:
                    _cq_dir_choice = st.selectbox(
                        "Direction",
                        ["BUY / LONG", "SELL / SHORT"],
                        key=_cq_dir_key,
                    )
                with cq_mode_col:
                    if _is_staging_env or _is_experiment_env:
                        _cq_exec_mode = "Paper Trade"
                        st.caption("**Target:** `Paper Only`")
                    else:
                        _cq_mode_opts = ["Live CoinDCX", "Paper Trade"]
                        _cq_mode_def = 0 if _ch_wallet.get("is_live_api") else 1
                        _cq_mode_key = f"chart_quick_mode_{selected_pair}"
                        if _cq_mode_key in st.session_state and st.session_state[_cq_mode_key] not in _cq_mode_opts:
                            st.session_state[_cq_mode_key] = _cq_mode_opts[_cq_mode_def]
                        _cq_exec_mode = st.selectbox(
                            "Target",
                            _cq_mode_opts,
                            index=_cq_mode_def,
                            key=_cq_mode_key,
                        )
                with cq_fill_col:
                    _cq_fill_opts = ["Limit", "Market"]
                    _cq_fill_key = f"chart_quick_fill_{selected_pair}"
                    if _cq_fill_key in st.session_state and st.session_state[_cq_fill_key] not in _cq_fill_opts:
                        st.session_state[_cq_fill_key] = "Limit"
                    _cq_fill_mode = st.selectbox(
                        "Order Type",
                        _cq_fill_opts,
                        index=0,
                        key=_cq_fill_key,
                    )
                _seed_widgets_from_sidebar(
                    f"chart_quick_{selected_pair}",
                    {
                        f"chart_quick_margin_{selected_pair}": max(500.0, round(float(margin_inr), 2)),
                        f"chart_quick_lev_{selected_pair}": int(leverage),
                    },
                )
                with cq_m_col:
                    _cq_margin = st.number_input(
                        "Margin (₹)",
                        min_value=500.0,
                        max_value=10000000.0,
                        step=500.0,
                        format="%.2f",
                        key=f"chart_quick_margin_{selected_pair}",
                    )
                with cq_l_col:
                    _cq_lev = st.number_input(
                        "Lev (x)",
                        min_value=1,
                        max_value=20,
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
                    levels=levels,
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
                        f"Execute {_cq_dir} {asset_name} from Chart ({'LIVE' if 'Live' in _cq_exec_mode else 'PAPER'} • {_cq_fill_mode})",
                        icon=":material/bolt:",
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
                                st.error("CoinDCX API credentials not configured.", icon=":material/error:")
                                _cq_ok = False
                            elif _cq_notional_inr < 2448.0:
                                st.error(f"Order value (₹{_cq_notional_inr:,.0f}) is below CoinDCX minimum ₹2,448.", icon=":material/error:")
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
                                            is_manual=True,
                                            register_lock=False,
                                        )
                                        if _s_ok_c:
                                            _cq_synced_lock = True
                                            _cq_api_msg = f"{_cq_api_msg} | {_s_msg_c}"
                                        get_cached_positions.clear()
                                        get_cached_open_orders.clear()
                                    else:
                                        st.error(f"CoinDCX Chart Execution Failed: {_cq_api_msg}", icon=":material/error:")

                        if _cq_ok:
                            _cq_ts = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
                            if not _cq_is_live:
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
                                    mode="Chart Manual Paper Execution",
                                    is_live_exchange=False,
                                    strategy_id=chart_strat_id,
                                    is_manual=True,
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
                                "strategy_name": (f"{_ch_strat_obj.name} (Staging Paper)" if _is_staging_env else _ch_strat_obj.name),
                                "trigger_reason": f"Chart Manual Quick-Execute ({_ch_strat_obj.name})",
                                "is_staging_paper": bool(_is_staging_env),
                                "worksheet_name": "Staging_Trades" if _is_staging_env else "Live_Trades",
                            }
                            st.session_state.active_position = _cq_rec
                            st.session_state.executed_trades.insert(0, _cq_rec)
                            log_trade_to_google_sheet(_cq_rec, return_details=False)
                            _cfg_em_c = coindcx_engine.get_autotrade_config()
                            if (not _is_staging_env and not _is_experiment_env) and bool(_cfg_em_c.get("email_alerts_enabled", False)):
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
                                    manual_only=True,
                                )
                            st.success(
                                f"**Chart Manual {_cq_dir} Executed ({'LIVE' if _cq_is_live else 'PAPER'}):** "
                                f"{_cq_qty} {asset_name} @ {fmt_px(_cq_e1)} | TP1 {fmt_px(_cq_tp1)} | TP2 {fmt_px(_cq_tp2)} | SL {fmt_px(_cq_sl)}"
                                + (f" ({_cq_api_msg})" if _cq_api_msg else ""),
                                icon=":material/check_circle:",
                            )
                with cb2:
                    st.button(
                        "Open Full Ticket in Execute Tab",
                        icon=":material/target:",
                        key=f"btn_chart_to_exec_{selected_pair}_{chart_strat_id}",
                        use_container_width=True,
                        on_click=_switch_pair_and_nav,
                        args=(
                            selected_pair,
                            "🎯 Execute",
                            _ch_strat_obj.name,
                            {
                                "strategy_id": "box_theory",
                                "direction": _cq_dir,
                                "entry": _cq_e1,
                                "stop_loss": _cq_sl,
                                "tp1": _cq_tp1,
                                "tp2": _cq_tp2,
                                "trigger_reason": f"Chart Ticket ({strategy_registry.active_manual_label()})",
                                "manual_only": True,
                            },
                            "box_theory",
                        ),
                    )
        elif manual_trade_enabled and chart_strat_id == "mtf_ema50_1d_4h_1h":
            st.caption(f"Viewing **{strategy_registry.active_autotrade_label()} (AutoTrade)** levels. Switch chart view above to **{strategy_registry.active_manual_label()} (Manual Only)** to use Chart Quick-Execute.")
    else:
        st.warning(f"Key levels unavailable for {selected_pair}.", icon=":material/warning:")

# ==============================================================================
# SECTION 5: MAIN-PARITY 3-SLOT HIGH-VOLATILITY BACKTEST (EXPERIMENT & LAB)
# ==============================================================================
elif active_section == "🧪 Backtest":
    _bt_hdr_slots = int(coindcx_engine.get_effective_max_concurrent_trades())
    _bt_title = (
        f"Experiment Lab — Main-Parity {_bt_hdr_slots}-Slot Backtest"
        if _is_experiment_env
        else (f"{_bt_hdr_slots}-Slot Paper-Parity Backtest" if _is_staging_env else f"{_bt_hdr_slots}-Slot Portfolio High-Volatility Backtest")
    )
    _bt_sub = (
        "Mirrors Main Funds, Margin, Signals & SL Threshold"
        if _is_experiment_env
        else ("Paper Wallet ₹3,00,000 • 3 Slots • 10x Defaults" if _is_staging_env else "Main-Parity Guards & SL Threshold")
    )
    st.html(
        ui_icons.heading_3d_html(
            "backtest",
            _bt_title,
            _bt_sub,
            size=26,
            font_size="1.15rem",
            text_color=text_color,
            sub_color=subtext_color,
            margin_top="2px",
            margin_bottom="8px",
        )
    )
    _bt_mode_keys = [k for k, _ in strategy_registry.UI_BACKTEST_MODE_CHOICES]
    _bt_mode_labels = dict(strategy_registry.UI_BACKTEST_MODE_CHOICES)
    if st.session_state.get("bt_multi_strat_mode") not in _bt_mode_keys:
        st.session_state.pop("bt_multi_strat_mode", None)
    _default_bt_wallet = max(1000.0, round(float(wallet_data.get("total_inr", 24423.86) or 24423.86), 2))
    _bt_live_slots = int(coindcx_engine.get_effective_max_concurrent_trades())
    _bt_slot_opts = sorted(set([1, 2, 3, 4, _bt_live_slots]))
    _bt_scope_opts = [
        "Single Coin (Independent Test)",
        "Top-4 High-Beta (ETH, SOL, DOGE, XRP)",
        "Top-5 High-Volume Majors (BTC, ETH, SOL, XRP, DOGE)",
        "All 12 High-Vol Movers",
    ]
    _bt_def_scope = (
        "All 12 High-Vol Movers"
        if (selected_autotrade_mode == "box_theory" or selected_mtf_universe == "all_12")
        else ("Top-4 High-Beta (ETH, SOL, DOGE, XRP)" if selected_mtf_universe == "top4_highbeta" else "Single Coin (Independent Test)")
    )
    _seed_widgets_from_sidebar(
        "backtest",
        {
            "bt_multi_strat_mode": selected_autotrade_mode,
            "bt_multi_wallet": float(_default_bt_wallet),
            "bt_multi_cap": max(500.0, round(float(margin_inr), 2)),
            "bt_multi_lev": int(leverage),
            "bt_max_slots": int(_bt_live_slots),
            "bt_daily_loss_stop_pct": float(daily_loss_pct_cfg),
            "bt_coin_scope": _bt_def_scope,
        },
    )

    bc0, bc1, bc2, bc3 = st.columns([1.8, 0.9, 1.1, 1.0])
    bt_strat_mode = bc0.selectbox(
        "Strategy Mode",
        options=_bt_mode_keys,
        format_func=lambda k: _bt_mode_labels.get(k, k),
        key="bt_multi_strat_mode",
    )
    bt_dur_label = bc1.selectbox("Duration", ["30 Days", "60 Days", "90 Days", "180 Days", "365 Days", "730 Days"], index=0, key="bt_multi_dur")
    bt_wallet_inr = bc2.number_input(
        "Starting Funds / Wallet (₹)",
        min_value=1000.0,
        max_value=10000000.0,
        step=1000.0,
        format="%.2f",
        key="bt_multi_wallet",
        help="Starting wallet equity for simulation (mirrors your live/paper wallet).",
    )
    bt_capital = bc3.number_input(
        "Single-Trade Margin (₹)",
        min_value=500.0,
        max_value=10000000.0,
        step=500.0,
        format="%.2f",
        key="bt_multi_cap",
        help=f"Used by {strategy_registry.active_manual_label()} ({strategy_registry.active_autotrade_label()} sizes automatically from Risk % of wallet).",
    )

    bg1, bg2, bg3, bg4 = st.columns([1.0, 1.1, 0.9, 1.4])
    bt_lev = bg1.slider("Max Leverage (x)", 1, 20, key="bt_multi_lev", help=f"Max leverage cap (v{_DAEMON_VERSION} uses dynamic 2x–7x).")
    bt_sl_threshold_pct = bg2.number_input(
        "Daily Loss Stop / SL Threshold (%)",
        min_value=0.0,
        max_value=25.0,
        step=0.5,
        format="%.1f",
        key="bt_daily_loss_stop_pct",
        help="Locks new trades until the 05:30 AM IST reset when realized daily loss reaches this % of day-start wallet (Default = 5.0%).",
    )
    bt_max_slots = bg3.selectbox(
        "Max Slots",
        _bt_slot_opts,
        key="bt_max_slots",
        help="Maximum concurrent positions.",
    )
    with bg4:
        st.markdown("<div style='height:26px;'></div>", unsafe_allow_html=True)
        bt_free_margin_guard = st.checkbox(
            "Enforce <90% Free-Margin Guard",
            value=True,
            key="bt_free_margin_guard",
            help="Skips new entries when remaining free wallet equity is below 90% of Single-Trade Margin.",
        )

    _live_tuning = strategy_registry.get_strategy_tuning()
    if bt_strat_mode == "mtf_ema50_1d_4h_1h":
        with st.expander(f"v{_DAEMON_VERSION} MTF Backtest Settings", expanded=False, icon=":material/tune:"):
            _bt_tun_cap = (
                f"Defaults to your v{_DAEMON_VERSION} Paper AutoTrade settings. Override here to test variations without affecting the active daemon."
                if _is_staging_env
                else f"Defaults to your live v{_DAEMON_VERSION} AutoTrade settings. Override here to test variations without affecting the live daemon."
            )
            st.caption(_bt_tun_cap)
            bt_strategy_tuning = _render_mtf_tuning_inputs("bt_tuning", _live_tuning)
    else:
        with st.expander(f"{strategy_registry.active_manual_label()} Backtest Settings", expanded=False, icon=":material/tune:"):
            st.caption(f"Defaults to your active {strategy_registry.active_manual_label()} settings. Override here without affecting the daemon.")
            _btx1, _btx2 = st.columns(2)
            _bt_bx_risk = float(_btx1.number_input("Risk % / Trade", min_value=0.0, max_value=5.0, value=float(_live_tuning.get("box_risk_pct", coindcx_engine.DEFAULT_BOX_RISK_PCT)), step=0.5, format="%.2f", key="bt_box_risk_pct"))
            _bt_bx_buf = float(_btx2.number_input("Breakout Buf %", min_value=0.0, max_value=5.0, value=float(_live_tuning.get("box_breakout_buf_pct", coindcx_engine.DEFAULT_BOX_BREAKOUT_BUF_PCT)), step=0.05, format="%.2f", key="bt_box_breakout_buf_pct"))
            _btx3, _btx4 = st.columns(2)
            _bt_bx_sw_vol = float(_btx3.number_input("15m Sweep Vol x", min_value=0.0, max_value=5.0, value=float(_live_tuning.get("box_sweep_vol_mult", 1.35)), step=0.05, format="%.2f", key="bt_box_sweep_vol_mult"))
            _bt_bx_adx = float(_btx4.number_input("Max 1D ADX (Fade)", min_value=0.0, max_value=60.0, value=float(_live_tuning.get("box_max_adx_for_fade", 22.0)), step=1.0, format="%.1f", key="bt_box_max_adx_for_fade"))
            _btx5, _btx6 = st.columns(2)
            _bt_bx_min_r = float(_btx5.number_input("Min TP1 R Floor", min_value=0.0, max_value=5.0, value=float(_live_tuning.get("box_min_tp1_r", 1.20)), step=0.1, format="%.2f", key="bt_box_min_tp1_r"))
            _bt_bx_sl_cap = float(_btx6.number_input("Max SL Cap %", min_value=0.0, max_value=12.0, value=float(_live_tuning.get("box_max_sl_cap_pct", 3.5)), step=0.5, format="%.1f", key="bt_box_max_sl_cap_pct"))
            _bt_bx_fund = bool(st.checkbox("Funding Skew Filter", value=bool(_live_tuning.get("box_funding_filter_enabled", True)), key="bt_box_funding_filter"))
        bt_strategy_tuning = {
            "box_v23_manual_mode": False,
            "box_disable_daily_ema50_touch": True,
            "box_breakout_buf_pct": _bt_bx_buf,
            "box_broken_respect_daily_bias": True,
            "box_broken_trail_be_enabled": True,
            "box_risk_pct": _bt_bx_risk,
            "box_ext_atr_override": float(_live_tuning.get("box_ext_atr_override", 2.5)),
            "box_broken_vol_mult": float(_live_tuning.get("box_broken_vol_mult", 1.25)),
            "box_sweep_vol_mult": _bt_bx_sw_vol,
            "box_max_adx_for_fade": _bt_bx_adx,
            "box_min_tp1_r": _bt_bx_min_r,
            "box_max_sl_cap_pct": _bt_bx_sl_cap,
            "box_funding_filter_enabled": _bt_bx_fund,
        }

    _sc1, _sc2 = st.columns([1.6, 1.2])
    if st.session_state.get("bt_coin_scope") not in _bt_scope_opts:
        st.session_state["bt_coin_scope"] = _bt_def_scope
    bt_coin_scope = _sc1.selectbox(
        "Coin Universe / Test Scope",
        _bt_scope_opts,
        key="bt_coin_scope",
        help="Run on a single coin (e.g. ETH Solo), Top-4 High-Beta, Top-5 Majors, or all 12 High-Vol Movers.",
    )
    _single_pool = list(coindcx_engine.HIGH_VOL_FUTURES_UNIVERSE)
    _eth_idx = _single_pool.index("B-ETH_USDT") if "B-ETH_USDT" in _single_pool else 0
    _bt_same_dir_cap = None
    if bt_coin_scope == "Single Coin (Independent Test)":
        bt_single_coin = _sc2.selectbox(
            "Single Coin to Backtest",
            _single_pool,
            index=_eth_idx,
            format_func=lambda p: f"{clean_sym(p)}/USDT ({p})",
            key="bt_single_coin_pair",
        )
        _bt_pairs = [bt_single_coin]
        _bt_scope_lbl = f"{clean_sym(bt_single_coin)} Solo"
    else:
        _sd_opts = [None, 2, 1]
        _sd_raw_def = int(round(float(bt_strategy_tuning.get("mtf_max_same_dir_slots", 2) or 0)))
        _sd_def_val = _sd_raw_def if _sd_raw_def in (1, 2) else None
        _sd_choice = _sc2.selectbox(
            "Max Same-Direction Slots (Correlated Cap)",
            _sd_opts,
            index=_sd_opts.index(_sd_def_val),
            format_func=lambda v: "No Cap" if v is None else f"Max {v} Same-Direction",
            key="bt_max_same_dir_slots",
        )
        _bt_same_dir_cap = _sd_choice
        if bt_coin_scope.startswith("Top-5"):
            _bt_pairs = list(getattr(coindcx_engine, "MTF_TOP5_MAJORS", ["B-BTC_USDT", "B-ETH_USDT", "B-SOL_USDT", "B-XRP_USDT", "B-DOGE_USDT"]))
            _bt_scope_lbl = "Top-5 High-Vol Majors"
        elif bt_coin_scope.startswith("Top-4"):
            _bt_pairs = list(getattr(coindcx_engine, "MTF_TOP4_HIGHBETA", ["B-ETH_USDT", "B-SOL_USDT", "B-DOGE_USDT", "B-XRP_USDT"]))
            _bt_scope_lbl = "Top-4 High-Beta"
        else:
            _bt_pairs = list(coindcx_engine.HIGH_VOL_FUTURES_UNIVERSE)
            _bt_scope_lbl = "All 12 High-Vol Movers"

    st.caption(
        f"**Selected Mode:** `{_bt_mode_labels.get(bt_strat_mode, bt_strat_mode)}` • "
        f"**Universe:** `{_bt_scope_lbl}` ({len(_bt_pairs)} pair{'s' if len(_bt_pairs) != 1 else ''}) • "
        f"**Funds:** `₹{bt_wallet_inr:,.2f}` | **Margin/Trade:** `₹{bt_capital:,.0f}` @ `{bt_lev}x` | "
        f"**SL Threshold Lock:** `{bt_sl_threshold_pct:.1f}%/day` (`₹{bt_wallet_inr * bt_sl_threshold_pct / 100.0:,.0f}`) | "
        f"**Slots:** `{bt_max_slots}`. *Backtest results use historical CoinDCX data and are hypothetical.*"
    )

    _bt_run_lbl = (
        f"Run Paper-Parity Portfolio Backtest ({_bt_scope_lbl})"
        if _is_staging_env
        else f"Run Main-Parity Portfolio Backtest ({_bt_scope_lbl})"
    )
    if st.button(_bt_run_lbl, icon=":material/emoji_events:", key="btn_run_portfolio_1slot", type="primary", use_container_width=True):
        days_p = int(bt_dur_label.split()[0])
        with st.spinner(f"Simulating {_bt_mode_labels.get(bt_strat_mode, bt_strat_mode)} across {_bt_scope_lbl} ({bt_dur_label} @ {bt_lev}x)..."):
            port_res = coindcx_engine.run_portfolio_single_slot_backtest(
                pairs=_bt_pairs,
                duration_days=days_p,
                margin_inr=float(bt_capital),
                leverage=bt_lev,
                usd_inr=usd_inr,
                strategy_id=bt_strat_mode,
                wallet_inr=float(bt_wallet_inr),
                max_concurrent_trades=int(bt_max_slots),
                daily_loss_stop_pct=float(bt_sl_threshold_pct),
                enforce_free_margin_guard=bool(bt_free_margin_guard),
                strategy_tuning=bt_strategy_tuning,
                session_target_pct=0.0,
                session_risk_frac=0.0,
                one_trade_per_day=False,
                max_same_dir_slots=_bt_same_dir_cap,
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

        # Main-Parity Guard Audit Strip
        if _ga:
            _lk_days = int(_ga.get("days_locked_by_sl_threshold", 0) or 0)
            _blk_sl = int(_ga.get("blocked_by_sl_threshold", 0) or 0)
            _blk_slot = int(_ga.get("blocked_by_slot_cap", 0) or 0)
            _blk_fm = int(_ga.get("blocked_by_free_margin", 0) or 0)
            _blk_z4 = int(_ga.get("blocked_by_4h_zone_lock", 0) or 0)
            _lk_dates_s = ", ".join((_ga.get("locked_dates") or [])[:8])
            st.html(
                ui_icons.banner_3d_html(
                    "shield",
                    f"{'Paper-Parity' if _is_staging_env else 'Main-Parity'} Guards Audit ({_ga.get('daily_loss_stop_pct', 5.0):.1f}% SL Threshold)",
                    f"{_lk_days} day(s) hit Daily Loss Stop ({_blk_sl} trades blocked{f': {_lk_dates_s}' if _lk_dates_s else ''}) • "
                    f"Slot Cap Blocked: {_blk_slot} • "
                    f"&lt;90% Free-Margin Blocked: {_blk_fm}"
                    + (f" • 4h Zone Lock Blocked: {_blk_z4}" if _blk_z4 else ""),
                    tone="info",
                    is_light=is_light_theme,
                    compact=True,
                )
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
                title=dict(text="Portfolio Wallet Equity Curve (₹)", font=dict(size=13)),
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
                    f"{_s_name}",
                    f"{'+' if _sn >= 0 else ''}₹{_sn:,.2f}",
                    f"{_s_stats.get('trades', 0)}T • {_s_stats.get('wins', 0)}W/{_s_stats.get('losses', 0)}L ({_s_stats.get('win_rate_pct', 0)}% WR)",
                )

        if abs(_used_m - 100000.0) > 1.0:
            st.caption(
                f"**Margin Scale Note:** Simulated with **₹{_used_m:,.0f}** Single-Trade Margin (`{_used_l}x`) -> **+₹{_tot_net:,.2f}** (`{_tot_roi:+.2f}% ROI`). "
                f"At **₹1,00,000 (`₹1L`)** Single-Trade Margin, this exact same `{_tot_roi:+.2f}% ROI` equals **+₹{_eq_1l_profit:,.2f}**."
            )

        cs_df = port_out.get("coin_summary_df")
        _cs_cnt = len(cs_df) if (cs_df is not None and not cs_df.empty) else len(_bt_pairs)
        st.html(
            ui_icons.heading_3d_html(
                "positions",
                f"Shared Portfolio Breakdown ({_cs_cnt} Coin{'s' if _cs_cnt != 1 else ''})",
                size=22,
                font_size="1.02rem",
                text_color=text_color,
                sub_color=subtext_color,
                margin_top="8px",
                margin_bottom="4px",
            )
        )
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
                f"<thead><tr><th>Futures Pair</th><th>Portfolio Trades</th><th>Wins</th><th>Losses</th>"
                f"<th>Win Rate</th><th>Net Profit (₹)</th><th>Portfolio ROI %</th><th>Avg ROE / Trade</th></tr></thead>"
                f"<tbody>{''.join(_cs_rows)}</tbody>{_tfoot_html}</table></div>"
            )

        st_df = port_out.get("standalone_summary_df")
        if st_df is not None and not st_df.empty and len(st_df) > 1:
            with st.expander("View Standalone Per-Coin Backtest (If Each Coin Is Traded Individually Without Sharing Portfolio Slots)", expanded=True, icon=":material/analytics:"):
                st.caption(
                    f"Each row below shows that coin's **standalone {bt_dur_label} backtest** (`₹{_used_m:,.0f}` margin @ `{_used_l}x` leverage) "
                    f"when taking all of its own valid setups without waiting on the other {len(st_df) - 1} coin(s)."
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
        with st.expander(f"View Individual Portfolio Trades ({_tot_tr} Trades)", icon=":material/description:"):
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
    _ai_hdr_l, _ai_hdr_r = st.columns([3.2, 1.0], vertical_alignment="center")
    _ai_sub_txt = (
        f"Reads Staging_Trades in Crypto_Trades_Journal, live Staging Paper positions, {strategy_registry.active_autotrade_label()} (1D/4H/1H), and {strategy_registry.active_manual_label()} Manual Levels."
        if _is_staging_env
        else f"Reads Crypto_Trades_Journal, live CoinDCX Futures positions, {strategy_registry.active_autotrade_label()} (1D/4H/1H), and {strategy_registry.active_manual_label()} Manual Levels."
    )
    with _ai_hdr_l:
        st.html(
            ui_icons.heading_3d_html(
                "ai",
                "Gemini AI Trade Recommendation Bot & Google Sheet Reader",
                _ai_sub_txt,
                size=26,
                font_size="1.18rem",
                text_color=text_color,
                sub_color=subtext_color,
                margin_top="2px",
                margin_bottom="8px",
            )
        )
    with _ai_hdr_r:
        st.selectbox(
            "Focus Asset",
            GLOBAL_FUTURES_PAIRS,
            format_func=lambda p: f"{clean_sym(p)} / USDT{' (OPEN)' if p in _active_pos_pairs else ''}",
            label_visibility="collapsed",
            key="pair_selector_widget",
            on_change=_on_pair_dropdown_change,
        )

    # 1. Fetch Google Sheet Trades
    sheet_data = get_cached_sheet_trades()
    if (not _is_staging_env) and sheet_data.get("ok") and int(sheet_data.get("total_logged", 0)) == 0:
        # Auto-seed historical app-executed trades on first load if sheet is empty (Main only)
        sync_historical_app_trades_to_sheet()
        get_cached_sheet_trades.clear()
        sheet_data = get_cached_sheet_trades()

    _journal_tab_name = sheets_logger.STAGING_TRADES_SHEET_NAME if _is_staging_env else "Live_Trades"
    _journal_url = (
        (sheet_data.get("staging_trades_url") if _is_staging_env else sheet_data.get("live_trades_url"))
        or sheet_data.get("sheet_url")
        or (sheets_logger.get_trade_journal_url(_journal_tab_name) if hasattr(sheets_logger, "get_trade_journal_url") else "")
    )

    sh_col1, sh_col2, sh_col3, sh_col4 = st.columns(4)
    if _is_staging_env:
        _tot_log = int(sheet_data.get("staging_total_logged", 0))
        _tot_cls = int(sheet_data.get("staging_total_closed", 0))
        _w_cnt = int(sheet_data.get("staging_win_count", 0))
        _l_cnt = int(sheet_data.get("staging_loss_count", 0))
        _wr_sh = round((_w_cnt / _tot_cls) * 100.0, 1) if _tot_cls > 0 else 0.0
        _net_sh = float(sheet_data.get("staging_net_realized_pnl_inr", 0.0))

        sh_col1.metric("Paper Logged Trades", f"{_tot_log}", delta="Staging_Trades Tab")
        sh_col2.metric("Paper Closed Trades", f"{_tot_cls}", delta=f"{_w_cnt}W / {_l_cnt}L ({_wr_sh}% WR)")
        sh_col3.metric(
            "Paper Trade Realized PnL",
            f"{'+' if _net_sh >= 0 else ''}₹{_net_sh:,.2f}",
            delta="Staging_Trades Tab",
            delta_color="normal" if _net_sh >= 0 else "inverse",
        )
    else:
        _tot_log = int(sheet_data.get("total_logged", 0))
        _tot_cls = int(sheet_data.get("total_closed", 0))
        _w_cnt = int(sheet_data.get("win_count", 0))
        _l_cnt = int(sheet_data.get("loss_count", 0))
        _wr_sh = round((_w_cnt / _tot_cls) * 100.0, 1) if _tot_cls > 0 else 0.0
        _net_sh = float(sheet_data.get("net_realized_pnl_inr", 0.0))

        sh_col1.metric("Sheet Logged Trades", f"{_tot_log}", delta="Live_Trades Tab")
        sh_col2.metric("Audited Closed Trades", f"{_tot_cls}", delta=f"{_w_cnt}W / {_l_cnt}L ({_wr_sh}% WR)")
        sh_col3.metric(
            "Sheet Realized PnL",
            f"{'+' if _net_sh >= 0 else ''}₹{_net_sh:,.2f}",
            delta="Closed_Trades Tab",
            delta_color="normal" if _net_sh >= 0 else "inverse",
        )
    sh_col4.metric("Active Terminal Pair", f"{asset_name}/USDT", delta=fmt_px(live_price))

    if _is_staging_env:
        btn_sc1, btn_sc_j, btn_sc3 = st.columns([1.2, 1.3, 2.5], vertical_alignment="center")
        if btn_sc1.button("Refresh Google Sheet", icon=":material/refresh:", use_container_width=True):
            get_cached_sheet_trades.clear()
            st.rerun()
        with btn_sc_j:
            if _journal_url:
                st.link_button("Open Trade Journal", url=_journal_url, icon=":material/open_in_new:", use_container_width=True)
            else:
                st.button("Open Trade Journal", icon=":material/open_in_new:", disabled=True, use_container_width=True, help="Set GOOGLE_SHEET_URL or configure Google Sheet credentials to enable direct link.")
    else:
        btn_sc1, btn_sc2, btn_sc_j, btn_sc3 = st.columns([1.1, 1.3, 1.2, 1.8], vertical_alignment="center")
        if btn_sc1.button("Refresh Google Sheet", icon=":material/refresh:", use_container_width=True):
            get_cached_sheet_trades.clear()
            st.rerun()
        if btn_sc2.button("Sync App Trades to Sheet", icon=":material/cloud_sync:", use_container_width=True):
            ok_sync, msg_sync = sync_historical_app_trades_to_sheet()
            get_cached_sheet_trades.clear()
            if ok_sync:
                st.success(msg_sync, icon=":material/check_circle:")
            else:
                st.error(msg_sync, icon=":material/error:")
            st.rerun()
        with btn_sc_j:
            if _journal_url:
                st.link_button("Open Trade Journal", url=_journal_url, icon=":material/open_in_new:", use_container_width=True)
            else:
                st.button("Open Trade Journal", icon=":material/open_in_new:", disabled=True, use_container_width=True, help="Set GOOGLE_SHEET_URL or configure Google Sheet credentials to enable direct link.")
    with btn_sc3:
        if sheet_data.get("ok"):
            _conn_title = f"Connected to Google Sheet: {sheet_data.get('sheet_name', 'Crypto_Trades_Journal')}"
            _conn_body = (
                f'<a href="{_journal_url}" target="_blank" rel="noopener noreferrer" style="color:inherit;text-decoration:underline;font-weight:700;">'
                f'Open {_journal_tab_name} in Google Sheets ↗</a>'
                if _journal_url
                else ""
            )
            st.html(
                ui_icons.banner_3d_html(
                    "bull",
                    _conn_title,
                    _conn_body,
                    tone="success",
                    is_light=is_light_theme,
                    compact=True,
                )
            )
        else:
            st.error(f"Sheet Read Error: {sheet_data.get('error')}", icon=":material/error:")

    _exp_sheet_lbl = (
        f"View All Staging Paper Trades (`Staging_Trades` — {_tot_log} Logged, {_tot_cls} Closed)"
        if _is_staging_env
        else f"View All Trades Read from Google Sheet (`Crypto_Trades_Journal` — {_tot_log} Logged, {_tot_cls} Closed)"
    )
    with st.expander(_exp_sheet_lbl, expanded=False, icon=":material/table_chart:"):
        live_list = [] if _is_staging_env else sheet_data.get("live_trades", [])
        closed_list = [] if _is_staging_env else sheet_data.get("closed_trades", [])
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
                    return ":material/person:"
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
                return ":material/person:"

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
            return ":material/smart_toy:"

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
                "Gemini Model (Auto-Discovers Latest on Your Subscription)",
                options=model_options,
                index=0,
                format_func=lambda m: ui_icons.strip_emojis(model_labels.get(m, m)),
                key="gemini_model_selector",
            )
        with cfg_c_ref:
            st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
            if st.button("Models", icon=":material/refresh:", key="btn_refresh_gemini_models", help="Re-discover latest models unlocked on your Gemini subscription", use_container_width=True):
                gemini_advisor.discover_available_gemini_models(api_key=current_gem_key, force_refresh=True)
                gemini_advisor.trigger_vertex_model_probe_bg(api_key=current_gem_key, force=True)
                st.rerun()
        with cfg_c2:
            st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
            _has_v_adc, _v_proj_ui = gemini_advisor.has_vertex_adc_credentials()
            if _has_v_adc:
                _v_top_lbl = gemini_advisor._VERTEX_WORKING_MODEL_CACHE.get("model") or disc_info.get("top_model") or "gemini-4-hydrogen"
                st.html(
                    ui_icons.banner_3d_html(
                        "ai",
                        "Vertex AI Live (Cloud / AI Ultra Credits)",
                        f"Connected via Streamlit Server Secrets ({_v_proj_ui}) • Auto-Latest: {_v_top_lbl}",
                        tone="success",
                        is_light=is_light_theme,
                        compact=True,
                    )
                )
            elif current_gem_key and disc_info.get("ok"):
                st.html(
                    ui_icons.banner_3d_html(
                        "ai",
                        "Gemini LLM Live",
                        f"Connected via Streamlit Server Secrets • Auto-Latest: {disc_info.get('top_model')} ({len(disc_info.get('model_ids') or [])} models unlocked)",
                        tone="success",
                        is_light=is_light_theme,
                        compact=True,
                    )
                )
            elif current_gem_key and disc_info.get("error"):
                st.warning(
                    f"**Connected via Streamlit Server Secrets (`GEMINI_API_KEY`) — Key Check Notice:** "
                    f"`{str(disc_info.get('error'))[:120]}` *(using Live Quant fallback until resolved)*",
                    icon=":material/warning:",
                )
            else:
                st.info(
                    "**Connected via Streamlit Server Secrets (`gen-lang-client-0777980903`)** — "
                    "Intent-Routed **Live Quant + Sheet Engine** active "
                    "*(add `VERTEX_ADC_JSON` or `GEMINI_API_KEY` to Streamlit Secrets to unlock live Gemini 4 Argon / Carbon / Hydrogen)*",
                    icon=":material/info:",
                )

        # Initialize Chat History in Session State
        _welcome_journal_link = f" • [Open Crypto_Trades_Journal]({_journal_url})" if _journal_url else ""
        if "gemini_chat_messages" not in st.session_state:
            st.session_state.gemini_chat_messages = [
                {
                    "role": "assistant",
                    "content": (
                        f"**Connected to your `Crypto_Trades_Journal` Google Sheet** "
                        f"(`{_tot_log}` logged trades, `{_tot_cls}` audited closed trades: `{_w_cnt}W / {_l_cnt}L`){_welcome_journal_link} "
                        f"and live {'Staging Paper' if _is_staging_env else 'CoinDCX Futures'} data for **`{asset_name}/USDT`** (`{fmt_px(live_price)}`).\n\n"
                        f"Click any quick action above or type a prompt below to get trade audits, risk checks, and high-probability setup recommendations."
                    ),
                    "model": "system",
                }
            ]
        elif (
            st.session_state.gemini_chat_messages
            and st.session_state.gemini_chat_messages[0].get("model") == "system"
            and "Click any quick action below" in str(st.session_state.gemini_chat_messages[0].get("content", ""))
        ):
            st.session_state.gemini_chat_messages[0]["content"] = (
                st.session_state.gemini_chat_messages[0]["content"].replace(
                    "Click any quick action below or type a prompt",
                    "Click any quick action above or type a prompt below",
                )
            )
        if "gemini_last_interaction_id" not in st.session_state:
            st.session_state.gemini_last_interaction_id = None

        # 3. Quick-Action Recommendation Prompts
        st.html(
            ui_icons.heading_3d_html(
                "signals",
                "1-Click AI Trade Recommendations & Sheet Audits",
                size=21,
                font_size="0.98rem",
                text_color=text_color,
                sub_color=subtext_color,
                margin_top="4px",
                margin_bottom="6px",
            )
        )
        qa_c1, qa_c2, qa_c3, qa_c4, qa_c5 = st.columns([1.25, 1.25, 1.25, 1.25, 0.7])
        quick_prompt = None
        if qa_c1.button("Audit All Sheet Trades", icon=":material/analytics:", use_container_width=True):
            quick_prompt = (
                "Audit all of my Staging Paper trades from the `Staging_Trades` worksheet in Crypto_Trades_Journal. "
                "Break down winning vs losing setups, risk sizing consistency across the ₹3,00,000 / 3-slot / 10x paper wallet, "
                "and concrete checklist rules for A+ entries."
                if _is_staging_env
                else (
                    "Audit all of my App-executed trades from the Crypto_Trades_Journal Google Sheet (`Live_Trades` and `Closed_Trades`). "
                    "Break down: (1) Why my winning trades (`B-INJ_USDT LONG` and `B-FET_USDT LONG`) succeeded, "
                    "(2) The exact root causes of the losing trades (`B-SOL_USDT`, `B-ETH_USDT`, `B-AVAX_USDT`, `B-RENDER_USDT`, `B-FET_USDT`), "
                    "and (3) Concrete checklist rules I should follow today so I only take A+ setups."
                )
            )
        if qa_c2.button(f"Best Setup on {asset_name} Now", icon=":material/target:", use_container_width=True):
            quick_prompt = (
                f"Analyze `{selected_pair}` right now using its live price, v{_DAEMON_VERSION} MTF V1a (`1D/4H/1H` bias, pullback zone, 1H sniper trigger, 4H ST(10,3) scale-out), "
                f"{strategy_registry.active_manual_label()} Manual Box Levels (`SH`, `RH`, `MID`, `RL`, `SL`), active signal status, and our historical Google Sheet trades. Should I enter `LONG`, `SHORT`, or `WAIT`? "
                f"Give exact Entry, 4H/1D split exit or Box TP1/TP2, and Stop Loss levels."
            )
        if qa_c3.button("Review Open Position Risk", icon=":material/shield:", use_container_width=True):
            quick_prompt = (
                f"Check my currently open {'Staging Paper' if _is_staging_env else 'CoinDCX Futures'} positions and "
                f"{coindcx_engine.get_effective_max_concurrent_trades()}-Slot Portfolio Trade Locks. "
                "Evaluate my current unrealized PnL, distance to TP1/TP2/SL, and recommend whether I should hold, "
                "ratchet my Stop Loss, or close the trade based on lessons from our Google Sheet journal."
            )
        if qa_c4.button("Top Coins to Trade Today", icon=":material/emoji_events:", use_container_width=True):
            quick_prompt = (
                f"Based on our Google Sheet trade history (`Crypto_Trades_Journal`) and our AutoTrade Strategy "
                f"(`{strategy_registry.autotrade_mode_label(selected_autotrade_mode)}` @ {int(leverage)}x), "
                "which coins have performed best for us, which coins/conditions caused drawdowns, and what is the optimal single-trade margin "
                "and execution gameplan for today's sessions?"
            )
        if qa_c5.button("Clear Chat", icon=":material/delete:", use_container_width=True):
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
                        st.caption(f"Model: `{msg['model']}` • Grounded on `Crypto_Trades_Journal` + Live CoinDCX Feed")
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
                        with st.spinner(f"Consulting `{selected_gemini_model}` with live `Crypto_Trades_Journal` Sheet + `{selected_pair}` market data..."):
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
                        cap_txt = f"Model: `{used_m}` • Grounded on `Crypto_Trades_Journal` + Live CoinDCX Feed"
                        if (_has_v_adc or active_key) and not resp.get("llm_used") and fb_note:
                            cap_txt += f" • Gemini API fallback: `{fb_note[:140]}`"
                        st.caption(cap_txt)
                        st.markdown(resp.get("text", ""))
                        st.session_state.gemini_chat_messages.append({
                            "role": "assistant",
                            "content": resp.get("text", ""),
                            "model": used_m,
                        })
                    else:
                        err_msg = f"**{resp.get('error', 'Failed to generate recommendation.')}**"
                        st.error(err_msg, icon=":material/warning:")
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

# Auto-refresh UI at most ONCE at the very end of the page ONLY when transitioning from cold/unverified to Live Synced (Main live only)
if (not _is_staging_env) and (not _is_experiment_env) and (not wallet_data.get("is_live_api") or not coindcx_engine._PERSIST.get("session_verified")) and not st.session_state.get("_cold_wallet_synced_once"):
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
