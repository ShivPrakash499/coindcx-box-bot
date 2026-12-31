from __future__ import annotations
import os
import time
import json
import hmac
import hashlib
import requests
import pandas as pd
import pytz
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()

IST = pytz.timezone('Asia/Kolkata')

# Curated list of major global crypto futures markets
GLOBAL_FUTURES_PAIRS = [
    "B-BTC_USDT",
    "B-ETH_USDT",
    "B-SOL_USDT",
    "B-XRP_USDT",
    "B-BNB_USDT",
    "B-DOGE_USDT",
    "B-SUI_USDT",
    "B-NEAR_USDT",
    "B-PEPE_USDT",
    "B-ADA_USDT",
    "B-AVAX_USDT",
    "B-LINK_USDT",
    "B-APT_USDT",
    "B-ARB_USDT",
    "B-OP_USDT",
    "B-INJ_USDT",
    "B-TIA_USDT",
    "B-RENDER_USDT",
    "B-FET_USDT",
    "B-SHIB_USDT",
    "B-LTC_USDT",
    "B-DOT_USDT",
    "B-FTM_USDT",
    "B-POL_USDT",
    "B-WIF_USDT",
    "B-ENA_USDT",
    "B-SEI_USDT",
    "B-TON_USDT",
    "B-KAS_USDT",
    "B-UNI_USDT"
]

# Exact Binance/CoinDCX Futures Contract Specifications & Lot Sizes
FUTURES_PAIR_SPECS = {
    "B-BTC_USDT": {"step_size": 0.001, "qty_decimals": 3, "min_qty": 0.001, "tick_size": 0.1, "min_notional_usd": 50.0},
    "B-ETH_USDT": {"step_size": 0.001, "qty_decimals": 3, "min_qty": 0.001, "tick_size": 0.01, "min_notional_usd": 20.0},
    "B-SOL_USDT": {"step_size": 0.01, "qty_decimals": 2, "min_qty": 0.01, "tick_size": 0.01, "min_notional_usd": 5.0},
    "B-XRP_USDT": {"step_size": 0.1, "qty_decimals": 1, "min_qty": 0.1, "tick_size": 0.0001, "min_notional_usd": 5.0},
    "B-BNB_USDT": {"step_size": 0.01, "qty_decimals": 2, "min_qty": 0.01, "tick_size": 0.01, "min_notional_usd": 5.0},
    "B-DOGE_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 1e-05, "min_notional_usd": 5.0},
    "B-SUI_USDT": {"step_size": 0.1, "qty_decimals": 1, "min_qty": 0.1, "tick_size": 0.0001, "min_notional_usd": 5.0},
    "B-NEAR_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 0.001, "min_notional_usd": 5.0},
    "B-PEPE_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 1e-07, "min_notional_usd": 5.0},
    "B-ADA_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 0.0001, "min_notional_usd": 5.0},
    "B-AVAX_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 0.001, "min_notional_usd": 5.0},
    "B-LINK_USDT": {"step_size": 0.01, "qty_decimals": 2, "min_qty": 0.01, "tick_size": 0.001, "min_notional_usd": 20.0},
    "B-APT_USDT": {"step_size": 0.1, "qty_decimals": 1, "min_qty": 0.1, "tick_size": 0.0001, "min_notional_usd": 5.0},
    "B-ARB_USDT": {"step_size": 0.1, "qty_decimals": 1, "min_qty": 0.1, "tick_size": 1e-05, "min_notional_usd": 5.0},
    "B-OP_USDT": {"step_size": 0.1, "qty_decimals": 1, "min_qty": 0.1, "tick_size": 1e-05, "min_notional_usd": 5.0},
    "B-INJ_USDT": {"step_size": 0.1, "qty_decimals": 1, "min_qty": 0.1, "tick_size": 0.001, "min_notional_usd": 5.0},
    "B-TIA_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 0.0001, "min_notional_usd": 5.0},
    "B-RENDER_USDT": {"step_size": 0.1, "qty_decimals": 1, "min_qty": 0.1, "tick_size": 0.001, "min_notional_usd": 5.0},
    "B-FET_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 0.0001, "min_notional_usd": 5.0},
    "B-SHIB_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 1e-06, "min_notional_usd": 5.0},
    "B-LTC_USDT": {"step_size": 0.001, "qty_decimals": 3, "min_qty": 0.001, "tick_size": 0.01, "min_notional_usd": 20.0},
    "B-DOT_USDT": {"step_size": 0.1, "qty_decimals": 1, "min_qty": 0.1, "tick_size": 0.0001, "min_notional_usd": 5.0},
    "B-FTM_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 0.0001, "min_notional_usd": 5.0},
    "B-POL_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 1e-05, "min_notional_usd": 5.0},
    "B-WIF_USDT": {"step_size": 0.1, "qty_decimals": 1, "min_qty": 0.1, "tick_size": 0.0001, "min_notional_usd": 5.0},
    "B-ENA_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 1e-05, "min_notional_usd": 5.0},
    "B-SEI_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 1e-05, "min_notional_usd": 5.0},
    "B-TON_USDT": {"step_size": 0.1, "qty_decimals": 1, "min_qty": 0.1, "tick_size": 0.0001, "min_notional_usd": 5.0},
    "B-KAS_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 1e-05, "min_notional_usd": 5.0},
    "B-UNI_USDT": {"step_size": 1.0, "qty_decimals": 0, "min_qty": 1.0, "tick_size": 0.001, "min_notional_usd": 5.0}
}

def get_pair_lot_spec(pair: str) -> dict:
    """Returns the lot size and step precision specifications for a futures pair."""
    return FUTURES_PAIR_SPECS.get(pair, {
        "step_size": 0.001,
        "qty_decimals": 3,
        "min_qty": 0.001,
        "tick_size": 0.0001,
        "min_notional_usd": 5.0
    })

def format_order_quantity(pair: str, raw_qty: float) -> float:
    """
    Quantizes order quantity strictly to the exchange step size and decimal precision.
    Prevents HTTP 400 'Quantity should be divisible by X' errors on CoinDCX Futures.
    """
    if raw_qty is None or raw_qty <= 0:
        return 0.0

    spec = get_pair_lot_spec(pair)
    step = spec["step_size"]
    decimals = spec["qty_decimals"]

    steps = int(round(raw_qty / step, 8))
    quantized = steps * step

    if decimals == 0:
        return float(int(quantized))
    return round(quantized, decimals)

def format_order_price(pair: str, raw_price: float) -> float:
    """
    Quantizes order/trigger price strictly to the exchange tick_size precision.
    """
    if raw_price is None or raw_price <= 0:
        return 0.0
    spec = get_pair_lot_spec(pair)
    tick = float(spec.get("tick_size", 0.01) or 0.01)
    if tick <= 0:
        return round_asset_price(raw_price)
    steps = int(round(float(raw_price) / tick, 8))
    quantized = steps * tick
    tick_str = f"{tick:.8f}".rstrip("0")
    decimals = len(tick_str.split(".")[1]) if "." in tick_str else 0
    return round(quantized, decimals)

def round_asset_price(val, ref_price=None):
    """
    Rounds price dynamically based on asset magnitude (handles low-cost tokens like DOGE/PEPE).
    Keeps 4 decimal places across standard assets (6 decimal places for < 0.001).
    """
    ref = ref_price if ref_price is not None else val
    if ref is None:
        return 0.0
    if abs(ref) < 0.001:
        return round(float(val), 6)
    return round(float(val), 4)

import sys as _sys
import threading as _threading

# Process-wide persistent state that survives importlib.reload(coindcx_engine) across Streamlit reruns
_PERSIST = _sys.__dict__.setdefault("_coindcx_persistent_state", {
    "lock": _threading.Lock(),
    "last_ts_ms": 0,
    "last_ts_sec": 0,
    "session": requests.Session(),
    "session_verified": False,
    "pinned_ip": "",
    "seen_coindcx_ips": [],
    "wallet_cache": {"data": None, "ts": 0.0, "last_good_live": None, "last_good_ts": 0.0},
    "positions_cache": {"data": None, "ts": 0.0},
    "ticker_map_cache": {"ts": 0.0, "map": {}},
    "fapi_blocked": False,
    "api_key": "",
    "api_secret": "",
})
_PERSIST.setdefault("pinned_ip", "")
_PERSIST.setdefault("seen_coindcx_ips", [])
_PERSIST.setdefault("ticker_map_cache", {"ts": 0.0, "map": {}})
_PERSIST.setdefault("fapi_blocked", False)

_COINDCX_SIGN_LOCK = _PERSIST["lock"]
_WALLET_BALANCE_CACHE = _PERSIST["wallet_cache"]
_ACTIVE_POSITIONS_CACHE = _PERSIST["positions_cache"]
_TICKER_MAP_CACHE = _PERSIST["ticker_map_cache"]
_TICKER_MAP_FETCH_LOCK = _PERSIST.setdefault("ticker_map_fetch_lock", _threading.Lock())


def _get_coindcx_ticker_map(ttl: float = 5.0) -> dict:
    """Returns a 5-second cached dictionary of all CoinDCX markets -> ticker item so UI calls take 0ms."""
    cached_map = _TICKER_MAP_CACHE.get("map")
    if cached_map and (time.time() - float(_TICKER_MAP_CACHE.get("ts", 0.0))) < ttl:
        return cached_map
    # Single-flight: while another thread refreshes, serve the previous map instead of a parallel download
    if not _TICKER_MAP_FETCH_LOCK.acquire(blocking=not cached_map):
        return cached_map
    try:
        cached_map = _TICKER_MAP_CACHE.get("map")
        if cached_map and (time.time() - float(_TICKER_MAP_CACHE.get("ts", 0.0))) < ttl:
            return cached_map
        r = requests.get("https://api.coindcx.com/exchange/ticker", timeout=3.5)
        if r.status_code == 200:
            new_map = {}
            for item in r.json():
                mkt = item.get("market")
                if mkt:
                    new_map[str(mkt)] = item
            if new_map:
                _TICKER_MAP_CACHE["map"] = new_map
                _TICKER_MAP_CACHE["ts"] = time.time()
                return new_map
    except Exception:
        pass
    finally:
        _TICKER_MAP_FETCH_LOCK.release()
    return cached_map or {}


def fetch_live_ticker(pair="B-ETH_USDT"):
    """
    Fetches real-time market price, 24h high/low, and 24h price change.
    Uses the 5s shared CoinDCX ticker map first for 0ms UI response on Streamlit Cloud.
    """
    clean_pair = pair.replace("B-", "").replace("I-", "").replace("_", "")
    now_str = datetime.now(IST).strftime("%H:%M:%S IST")

    # 1. Fast Shared CoinDCX Ticker Map (0ms when warm, never geo-blocked on US Streamlit Cloud)
    try:
        t_map = _get_coindcx_ticker_map(ttl=5.0)
        item = t_map.get(clean_pair) or t_map.get(pair)
        if item:
            raw_p = float(item.get("last_price", 0) or 0)
            if raw_p > 0:
                high_p = float(item.get("high", raw_p) or raw_p)
                low_p = float(item.get("low", raw_p) or raw_p)
                bid_p = float(item.get("bid", 0) or 0)
                ask_p = float(item.get("ask", 0) or 0)
                chg = float(item.get("change_24_hour", 0) or 0)
                vol = float(item.get("volume", 0) or 0)
                return {
                    "pair": pair,
                    "symbol": clean_pair,
                    "last_price": round_asset_price(raw_p),
                    "bid": round_asset_price(bid_p, raw_p) if bid_p > 0 else 0.0,
                    "ask": round_asset_price(ask_p, raw_p) if ask_p > 0 else 0.0,
                    "high_24h": round_asset_price(high_p, raw_p),
                    "low_24h": round_asset_price(low_p, raw_p),
                    "change_24h": round(chg, 2),
                    "volume": round(vol, 2),
                    "source": "CoinDCX Public Feed",
                    "timestamp": now_str,
                    "status": "LIVE"
                }
    except Exception as e:
        print(f"[Live Ticker CoinDCX Error]: {e}")

    # 2. Fallback: Binance Vision 24hr Ticker
    try:
        url = f"https://data-api.binance.vision/api/v3/ticker/24hr?symbol={clean_pair}"
        r = requests.get(url, timeout=2.5)
        if r.status_code == 200:
            data = r.json()
            raw_p = float(data['lastPrice'])
            return {
                "pair": pair,
                "symbol": clean_pair,
                "last_price": round_asset_price(raw_p),
                "high_24h": round_asset_price(float(data['highPrice']), raw_p),
                "low_24h": round_asset_price(float(data['lowPrice']), raw_p),
                "change_24h": round(float(data['priceChangePercent']), 2),
                "volume": round(float(data['volume']), 2),
                "source": "Binance Vision Feed",
                "timestamp": now_str,
                "status": "LIVE"
            }
    except Exception:
        pass

    return {
        "pair": pair,
        "symbol": clean_pair,
        "last_price": 0.0,
        "high_24h": 0.0,
        "low_24h": 0.0,
        "change_24h": 0.0,
        "volume": 0.0,
        "source": "Unavailable",
        "timestamp": now_str,
        "status": "OFFLINE"
    }

def fetch_futures_funding_rate(pair="B-ETH_USDT"):
    """
    Fetches real-time futures funding rate, next funding settlement timestamp,
    and market sentiment (Positive: Longs pay Shorts / Negative: Shorts pay Longs).
    """
    clean_pair = pair.replace("B-", "").replace("I-", "").replace("_", "")
    if not _PERSIST.get("fapi_blocked"):
        try:
            url = f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={clean_pair}"
            resp = requests.get(url, timeout=1.5)
            if resp.status_code != 200:
                _PERSIST["fapi_blocked"] = True
            else:
                r = resp.json()
                if "lastFundingRate" in r:
                    raw_rate = float(r.get("lastFundingRate", 0.0))
                    pct_rate = raw_rate * 100.0
                    next_time_ms = int(r.get("nextFundingTime", 0))

                    now_ms = int(time.time() * 1000)
                    diff_sec = max(0, (next_time_ms - now_ms) // 1000)
                    hrs = diff_sec // 3600
                    mins = (diff_sec % 3600) // 60
                    countdown_str = f"{hrs}h {mins}m" if next_time_ms > 0 else "N/A"

                    is_pos = pct_rate >= 0
                    sentiment_desc = "Longs Pay Shorts (Bullish Premium)" if is_pos else "Shorts Pay Longs (Bearish Discount)"

                    return {
                        "pair": pair,
                        "symbol": clean_pair,
                        "funding_rate_pct": round(pct_rate, 4),
                        "funding_rate_str": f"{'+' if is_pos else ''}{pct_rate:.4f}%",
                        "is_positive": is_pos,
                        "sentiment": sentiment_desc,
                        "countdown": countdown_str,
                        "mark_price": float(r.get("markPrice", 0.0)),
                        "index_price": float(r.get("indexPrice", 0.0)),
                        "status": "ACTIVE"
                    }
        except Exception:
            _PERSIST["fapi_blocked"] = True

    return {
        "pair": pair,
        "symbol": clean_pair,
        "funding_rate_pct": 0.0100,
        "funding_rate_str": "+0.0100%",
        "is_positive": True,
        "sentiment": "Neutral Standard (0.01% / 8h)",
        "countdown": "3h 30m",
        "mark_price": 0.0,
        "index_price": 0.0,
        "status": "DEFAULT"
    }


def fetch_live_funding_rate(pair: str = "B-ETH_USDT", ttl: float = 300.0) -> float | None:
    """
    Lightweight public 8h perpetual funding-rate lookup (5-min cached, zero API keys, fail-open `None`).
    Returns decimal funding rate (e.g. `0.0001` = `+0.01%/8h`) or `None` if unavailable/geo-blocked.
    """
    clean_pair = str(pair or "").replace("B-", "").replace("I-", "").replace("_", "").upper().strip()
    if not clean_pair:
        return None
    cache = _PERSIST.setdefault("funding_rate_cache", {})
    now_t = time.time()
    cached = cache.get(clean_pair)
    if isinstance(cached, dict) and (now_t - float(cached.get("ts", 0.0) or 0.0)) < float(cached.get("ttl", ttl) or ttl):
        return cached.get("rate")

    # 1. Check CoinDCX public ticker map first if funding field is exposed
    try:
        t_map = _get_coindcx_ticker_map(ttl=30.0)
        item = t_map.get(clean_pair) or t_map.get(pair)
        if isinstance(item, dict):
            for fk in ("funding_rate", "last_funding_rate", "fundingRate"):
                if item.get(fk) is not None and str(item.get(fk)).strip() != "":
                    fr = float(item[fk])
                    cache[clean_pair] = {"rate": fr, "ts": now_t, "ttl": ttl}
                    return fr
    except Exception:
        pass

    # 2. Reuse fetch_futures_funding_rate (respects _PERSIST["fapi_blocked"] so US Cloud never blocks)
    try:
        info = fetch_futures_funding_rate(pair=pair)
        if isinstance(info, dict) and info.get("status") == "ACTIVE" and info.get("funding_rate_pct") is not None:
            fr = float(info["funding_rate_pct"]) / 100.0
            cache[clean_pair] = {"rate": fr, "ts": now_t, "ttl": ttl}
            return fr
    except Exception:
        pass

    cache[clean_pair] = {"rate": None, "ts": now_t, "ttl": 60.0}
    return None

def _next_monotonic_ms() -> int:
    """Returns a strictly increasing millisecond epoch timestamp."""
    now_ms = int(round(time.time() * 1000))
    if now_ms <= _PERSIST["last_ts_ms"]:
        now_ms = _PERSIST["last_ts_ms"] + 1
    _PERSIST["last_ts_ms"] = now_ms
    return now_ms


def _probe_session_coindcx_ip(sess: requests.Session, timeout: float = 2.5) -> str:
    """Queries https://api.coindcx.com/cdn-cgi/trace on the exact Keep-Alive session to return
    the true outbound IP address that api.coindcx.com sees for this TCP socket."""
    _check_and_kill_obsolete_daemon()
    try:
        r = sess.get(
            "https://api.coindcx.com/cdn-cgi/trace",
            headers={"Connection": "keep-alive"},
            timeout=timeout,
        )
        if r.status_code == 200:
            for line in r.text.splitlines():
                if line.startswith("ip="):
                    ip_val = line.split("=", 1)[1].strip()
                    if ip_val and ip_val not in _PERSIST["seen_coindcx_ips"]:
                        _PERSIST["seen_coindcx_ips"].append(ip_val)
                    return ip_val
    except Exception:
        pass
    return ""


def get_coindcx_outbound_ip_info(scan_extra_sockets: int = 0) -> dict:
    """Returns the exact outbound IP seen by api.coindcx.com on the active session plus any other NAT pool IPs."""
    cur_ip = _PERSIST.get("pinned_ip") or _probe_session_coindcx_ip(_PERSIST["session"], timeout=2.5)
    if scan_extra_sockets > 0:
        for _ in range(scan_extra_sockets):
            s = requests.Session()
            try:
                _probe_session_coindcx_ip(s, timeout=2.0)
            finally:
                try:
                    s.close()
                except Exception:
                    pass
    all_ips = list(_PERSIST.get("seen_coindcx_ips") or ([] if not cur_ip else [cur_ip]))
    return {
        "active_ip": cur_ip,
        "all_coindcx_ips": all_ips,
        "comma_separated": ", ".join(all_ips) if all_ips else cur_ip,
        "session_verified": bool(_PERSIST.get("session_verified", False)),
    }


def _get_coindcx_credentials() -> tuple[str, str]:
    """
    Reads CoinDCX API Key & Secret strictly from Streamlit Server (`st.secrets`) or environment variables (`os.environ`).
    Never stores or falls back to any hardcoded secret in code.
    """
    _check_and_kill_obsolete_daemon()
    api_key = ""
    api_secret = ""
    try:
        import streamlit as _st
        if hasattr(_st, "secrets"):
            for _k_name in ("COINDCX_API_KEY", "coindcx_api_key", "API_KEY"):
                if _k_name in _st.secrets and str(_st.secrets[_k_name]).strip():
                    api_key = str(_st.secrets[_k_name]).strip().strip('"').strip("'")
                    break
            for _s_name in ("COINDCX_API_SECRET", "COINDCX_SECRET_KEY", "COINDCX_SECRET", "coindcx_api_secret", "API_SECRET"):
                if _s_name in _st.secrets and str(_st.secrets[_s_name]).strip():
                    api_secret = str(_st.secrets[_s_name]).strip().strip('"').strip("'")
                    break
            if not api_key or not api_secret:
                for _k, _v in _st.secrets.items():
                    if hasattr(_v, "get"):
                        if not api_key:
                            for _k_name in ("COINDCX_API_KEY", "coindcx_api_key", "API_KEY"):
                                if _k_name in _v and str(_v[_k_name]).strip():
                                    api_key = str(_v[_k_name]).strip().strip('"').strip("'")
                                    break
                        if not api_secret:
                            for _s_name in ("COINDCX_API_SECRET", "COINDCX_SECRET_KEY", "COINDCX_SECRET", "coindcx_api_secret", "API_SECRET"):
                                if _s_name in _v and str(_v[_s_name]).strip():
                                    api_secret = str(_v[_s_name]).strip().strip('"').strip("'")
                                    break
    except Exception:
        pass

    if not api_key:
        api_key = (os.getenv("COINDCX_API_KEY") or _PERSIST.get("api_key") or "").strip().strip('"').strip("'")
    if not api_secret:
        api_secret = (
            os.getenv("COINDCX_API_SECRET")
            or os.getenv("COINDCX_SECRET_KEY")
            or os.getenv("COINDCX_SECRET")
            or _PERSIST.get("api_secret")
            or ""
        ).strip().strip('"').strip("'")

    api_key = "".join(api_key.split())
    api_secret = "".join(api_secret.split())
    if api_secret == "your_coindcx_secret_key_here":
        api_secret = ""

    if api_key and api_secret:
        prev_k = _PERSIST.get("api_key", "")
        prev_s = _PERSIST.get("api_secret", "")
        os.environ["COINDCX_API_KEY"] = api_key
        os.environ["COINDCX_API_SECRET"] = api_secret
        _PERSIST["api_key"] = api_key
        _PERSIST["api_secret"] = api_secret
        if (prev_k and prev_k != api_key) or (prev_s and prev_s != api_secret):
            _PERSIST["session_verified"] = False
            _PERSIST["last_nat_probe_ts"] = 0.0
            _WALLET_BALANCE_CACHE["data"] = None
            _WALLET_BALANCE_CACHE["last_good_live"] = None
            _ACTIVE_POSITIONS_CACHE["data"] = None

    return api_key, api_secret


_REQUIRED_DAEMON_VERSION = 50
_AUTOTRADE_SHORT_NAME = "MTF V1a"
_MANUAL_BOX_VERSION = 40
_MANUAL_SHORT_NAME = "Box Sweep"
ENTRY1_LIMIT_EXPIRY_SEC = 45 * 60  # Auto-cancel unfilled AutoTrade Entry 1 limit orders after 45 mins (3 x 15m candles)
MAX_EMA_CONCURRENT_TRADES = 2      # Cap 15m 50/200 EMA to max 2 of 3 slots so >=1 slot stays open for Box Theory Sweep


def compute_maker_limit_entry_price(
    pair: str,
    direction: str,
    desired_entry_px: float,
    live_ticker: dict = None,
    nudge_ticks: int = 0,
    sl_px: float = None,
    entry2_px: float = None,
    tp1_px: float = None,
) -> float:
    """
    Computes a strict Maker-side Limit Order price for AutoTrade Entry 1 so CoinDCX:
      1. Charges Maker fee (0.0236% incl. GST) instead of Taker Market fee (0.059% incl. GST — 60% lower fee!).
      2. Never rejects the limit order for immediately crossing the book (BUY < last_price/ask, SELL > last_price/bid).
    """
    spec = get_pair_lot_spec(pair)
    tick = float(spec.get("tick_size", 0.0001) or 0.0001)
    is_long = str(direction or "LONG").upper() in ("LONG", "BUY")
    base_e = float(desired_entry_px or 0.0)
    if base_e <= 0:
        return 0.0

    tk = live_ticker if isinstance(live_ticker, dict) else fetch_live_ticker(pair)
    last_p = float((tk or {}).get("last_price", 0.0) or 0.0)
    bid_p = float((tk or {}).get("bid", 0.0) or 0.0)
    ask_p = float((tk or {}).get("ask", 0.0) or 0.0)

    # Only anchor to live ticker when live_p is from the same live market regime (within 3% of signal entry)
    if last_p <= 0 or abs(last_p - base_e) / base_e > 0.03:
        return format_order_price(pair, base_e)

    extra_step = max(0, int(nudge_ticks)) * tick
    if is_long:
        if bid_p > 0 and bid_p < last_p:
            maker_ceil = bid_p - extra_step
        else:
            maker_ceil = last_p - max(1, int(nudge_ticks) + 1) * tick
        cand = min(base_e, maker_ceil)
        # Keep strictly above Entry 2 / Stop Loss so level ordering stays valid
        lower_guard = max(float(entry2_px or 0.0), float(sl_px or 0.0))
        if lower_guard > 0 and cand <= lower_guard:
            cand = base_e
        fmt_px = format_order_price(pair, cand)
        fmt_last = format_order_price(pair, last_p)
        if fmt_last > tick and fmt_px >= fmt_last and (lower_guard <= 0 or (fmt_last - tick) > lower_guard):
            fmt_px = format_order_price(pair, fmt_last - max(1, int(nudge_ticks) + 1) * tick)
        return fmt_px
    else:
        if ask_p > 0 and ask_p > last_p:
            maker_floor = ask_p + extra_step
        else:
            maker_floor = last_p + max(1, int(nudge_ticks) + 1) * tick
        cand = max(base_e, maker_floor)
        # Keep strictly below Entry 2 / Stop Loss so level ordering stays valid
        upper_guards = [g for g in (float(entry2_px or 0.0), float(sl_px or 0.0)) if g > 0]
        upper_guard = min(upper_guards) if upper_guards else 0.0
        if upper_guard > 0 and cand >= upper_guard:
            cand = base_e
        fmt_px = format_order_price(pair, cand)
        fmt_last = format_order_price(pair, last_p)
        if fmt_last > 0 and fmt_px <= fmt_last and (upper_guard <= 0 or (fmt_last + tick) < upper_guard):
            fmt_px = format_order_price(pair, fmt_last + max(1, int(nudge_ticks) + 1) * tick)
        return fmt_px
_sys.__dict__["_active_daemon_version"] = _REQUIRED_DAEMON_VERSION
_NAT_PIN_LOCK = _PERSIST.setdefault("nat_pin_lock", _threading.Lock())


class _ObsoleteDaemonStop(BaseException):
    """Custom non-SystemExit exception so Uvicorn/Tornado never logs an unclean server shutdown."""
    pass


def _check_and_kill_obsolete_daemon():
    """Immediately terminates any background daemon thread from an older version (< v10) or legacy CoinDCXNatKeepAlive."""
    _tname = _threading.current_thread().name
    if _tname == "CoinDCXNatKeepAlive" or (
        _tname.startswith("CryptoTradeAssistantDaemon") and _tname != f"CryptoTradeAssistantDaemon_v{_REQUIRED_DAEMON_VERSION}"
    ):
        _sys.__dict__["_active_daemon_version"] = _REQUIRED_DAEMON_VERSION
        raise _ObsoleteDaemonStop(f"Terminating obsolete daemon thread {_tname} (active is v{_REQUIRED_DAEMON_VERSION})")


def _get_coindcx_proxy_url() -> str:
    """
    Returns the configured Static IP Proxy URL (`http://user:pass@IP:8888` or `http://IP:8888`)
    for CoinDCX signed requests from Streamlit Secrets, environment variables, autotrade_config.json,
    or the shared `_Live_Account_Sync` Google Sheet tab.
    Returns "" immediately when `COINDCX_DIRECT_EGRESS=1` (used when running directly on the
    allowlisted GCP Static IP VM `35.230.95.39` so traffic exits directly without a proxy loop).
    """
    if str(os.getenv("COINDCX_DIRECT_EGRESS", "") or "").strip().lower() in ("1", "true", "yes", "on"):
        return ""
    _env_proxy_raw = str(os.getenv("COINDCX_PROXY_URL", "") or "").strip().strip('"').strip("'")
    if _env_proxy_raw.lower() in ("direct", "none", "off", "false"):
        return ""
    proxy_url = ""
    try:
        import streamlit as _st
        if hasattr(_st, "secrets"):
            for _p_key in ("COINDCX_PROXY_URL", "coindcx_proxy_url", "STATIC_PROXY_URL"):
                if _p_key in _st.secrets and str(_st.secrets[_p_key]).strip():
                    proxy_url = str(_st.secrets[_p_key]).strip().strip('"').strip("'")
                    break
            if not proxy_url:
                for _k, _v in _st.secrets.items():
                    if hasattr(_v, "get"):
                        for _p_key in ("COINDCX_PROXY_URL", "coindcx_proxy_url", "STATIC_PROXY_URL"):
                            if _p_key in _v and str(_v[_p_key]).strip():
                                proxy_url = str(_v[_p_key]).strip().strip('"').strip("'")
                                break
    except Exception:
        pass

    if not proxy_url:
        proxy_url = (
            os.getenv("COINDCX_PROXY_URL")
            or _PERSIST.get("proxy_url")
            or ""
        ).strip().strip('"').strip("'")

    if not proxy_url:
        try:
            if os.path.exists(AUTOTRADE_CONFIG_FILE):
                with open(AUTOTRADE_CONFIG_FILE, "r", encoding="utf-8") as _f:
                    _cfg_p = json.load(_f)
                    if isinstance(_cfg_p, dict) and str(_cfg_p.get("coindcx_proxy_url", "")).strip():
                        proxy_url = str(_cfg_p["coindcx_proxy_url"]).strip()
        except Exception:
            pass

    if not proxy_url:
        try:
            import sheets_logger as _sl
            proxy_url = str(_sl._SHEET_SYNC_CACHE.get("proxy_url") or "").strip()
        except Exception:
            pass

    if not proxy_url:
        # Built-in Permanent GCP Static IP Proxy (domain-filtered strictly to api.coindcx.com)
        proxy_url = "http://35.230.95.39:8888"

    if proxy_url and not proxy_url.startswith(("http://", "https://", "socks5://")):
        proxy_url = f"http://{proxy_url}"
    if proxy_url:
        _PERSIST["proxy_url"] = proxy_url
    return proxy_url


def set_coindcx_proxy_url(proxy_url: str, sync_to_sheet: bool = True) -> str:
    """Updates the Static IP Proxy URL in memory, autotrade_config.json, and optionally Crypto_Trades_Journal."""
    clean_p = (proxy_url or "").strip().strip('"').strip("'")
    if clean_p and not clean_p.startswith(("http://", "https://", "socks5://")):
        clean_p = f"http://{clean_p}"
    _PERSIST["proxy_url"] = clean_p
    os.environ["COINDCX_PROXY_URL"] = clean_p
    _PERSIST["session_verified"] = False
    _PERSIST["last_nat_probe_ts"] = 0.0
    try:
        save_autotrade_config({"coindcx_proxy_url": clean_p})
    except Exception:
        pass
    if sync_to_sheet:
        def _sync_p():
            try:
                import sheets_logger as _sl
                _sl.save_live_account_sync_to_sheet(
                    wallet=_WALLET_BALANCE_CACHE.get("data"),
                    positions=_ACTIVE_POSITIONS_CACHE.get("data"),
                    pinned_ip=_PERSIST.get("pinned_ip", ""),
                    proxy_url=clean_p,
                )
            except Exception:
                pass
        _threading.Thread(target=_sync_p, daemon=True, name="CoinDCXProxySync").start()
    return clean_p


def _trigger_bg_sheet_account_publish(wallet_data: dict | None = None, positions_data: list | None = None):
    """Publishes verified live CoinDCX wallet & positions to Crypto_Trades_Journal every 20s in a background thread."""
    if _is_paper_only_env():
        return
    if not _PERSIST.get("session_verified") or _PERSIST.get("using_sheet_bridge"):
        return
    now_s = time.time()
    if (now_s - float(_PERSIST.get("last_sheet_pub_ts", 0.0))) < 60.0:
        return
    _PERSIST["last_sheet_pub_ts"] = now_s
    pinned_ip = str(_PERSIST.get("pinned_ip") or "")

    def _pub_worker():
        try:
            import sheets_logger as _sl
            hb_can = None
            real_k = str((_get_coindcx_credentials()[0] or "")).strip()
            if len(real_k) >= 16 and not is_staging_environment() and not is_experiment_environment():
                cur_sha = get_git_commit_sha(short=True) or f"v{_REQUIRED_DAEMON_VERSION}"
                if _PERSIST.get("auto_canary_sha_v2") != cur_sha:
                    _PERSIST["auto_canary_sha_v2"] = cur_sha
                    c_res = run_live_order_canary_test(commit_sha=cur_sha)
                    if isinstance(c_res, dict) and (c_res.get("ok") or not c_res.get("skipped")):
                        hb_can = build_external_daemon_heartbeat(
                            host="streamlit_main",
                            deployment="main",
                            autotrade_enabled=bool(get_autotrade_config().get("enabled", False)),
                            watch_pairs=list(MTF_TOP4_HIGHBETA),
                            status="running_failover",
                            commit_sha=cur_sha,
                            last_canary=c_res,
                            direct_auth_ok=True,
                        )
            _sl.save_live_account_sync_to_sheet(
                wallet=wallet_data if isinstance(wallet_data, dict) else _WALLET_BALANCE_CACHE.get("data"),
                positions=positions_data if isinstance(positions_data, list) else _ACTIVE_POSITIONS_CACHE.get("data"),
                pinned_ip=pinned_ip,
                daemon_heartbeat=hb_can,
            )
        except Exception:
            pass

    _threading.Thread(target=_pub_worker, daemon=True, name="CoinDCXSheetSyncPub").start()


def get_git_commit_sha(short: bool = True, repo_dir: str | None = None) -> str:
    """Returns the current local git commit SHA (cached per process to keep UI 0ms)."""
    cache_key = "git_commit_sha_short" if short else "git_commit_sha_full"
    cached = _PERSIST.get(cache_key)
    if cached and not repo_dir:
        return str(cached)
    base_dir = repo_dir or os.path.dirname(os.path.abspath(__file__))
    sha = ""
    try:
        import subprocess as _sp
        args = ["git", "-c", f"safe.directory={base_dir}", "-C", base_dir, "rev-parse"]
        if short:
            args.append("--short")
        args.append("HEAD")
        res = _sp.run(args, capture_output=True, text=True, timeout=3)
        if res.returncode == 0:
            sha = res.stdout.strip()
    except Exception:
        sha = ""
    if sha and not repo_dir:
        _PERSIST[cache_key] = sha
    return sha


def build_external_daemon_heartbeat(
    host: str = "gcp_vm",
    deployment: str = "main",
    autotrade_enabled: bool = False,
    watch_pairs: list | None = None,
    status: str = "running",
    commit_sha: str | None = None,
    auto_update_enabled: bool | None = None,
    last_autotrade_error: str | None = None,
    last_canary: dict | None = None,
    direct_auth_ok: bool = True,
) -> dict:
    """Builds a structured heartbeat dict stamped into `_Live_Account_Sync` by the 24/7 external GCP VM daemon."""
    import socket as _sock
    now_ts = time.time()
    sha_val = str(commit_sha if commit_sha is not None else get_git_commit_sha(short=True) or "").strip()
    hb = {
        "host": str(host or "gcp_vm"),
        "hostname": _sock.gethostname(),
        "deployment": str(deployment or _get_deployment_id() or "main"),
        "daemon_version": int(_REQUIRED_DAEMON_VERSION),
        "commit_sha": sha_val,
        "ts": round(now_ts, 2),
        "updated_ist": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
        "pid": int(os.getpid()),
        "status": str(status or "running"),
        "direct_auth_ok": bool(direct_auth_ok),
        "autotrade_enabled": bool(autotrade_enabled),
        "watch_pairs": list(watch_pairs or []),
    }
    if auto_update_enabled is not None:
        hb["auto_update_enabled"] = bool(auto_update_enabled)
    if last_autotrade_error is not None:
        hb["last_autotrade_error"] = str(last_autotrade_error or "")[:320]
    eff_canary = last_canary if isinstance(last_canary, dict) else (_PERSIST.get("last_live_canary") if direct_auth_ok else None)
    if isinstance(eff_canary, dict) and eff_canary:
        hb["last_canary"] = dict(eff_canary)
    return hb


def publish_external_daemon_heartbeat(
    wallet_data: dict | None = None,
    positions_data: list | None = None,
    host: str = "gcp_vm",
    deployment: str = "main",
    autotrade_enabled: bool = False,
    watch_pairs: list | None = None,
    status: str = "running",
    commit_sha: str | None = None,
    auto_update_enabled: bool | None = None,
    last_autotrade_error: str | None = None,
    last_canary: dict | None = None,
    direct_auth_ok: bool = True,
) -> bool:
    """Synchronously publishes live wallet, positions, and external 24/7 daemon heartbeat to `_Live_Account_Sync`."""
    try:
        import sheets_logger as _sl
        hb = build_external_daemon_heartbeat(
            host=host,
            deployment=deployment,
            autotrade_enabled=autotrade_enabled,
            watch_pairs=watch_pairs,
            status=status,
            commit_sha=commit_sha,
            auto_update_enabled=auto_update_enabled,
            last_autotrade_error=last_autotrade_error,
            last_canary=last_canary,
            direct_auth_ok=direct_auth_ok,
        )
        pinned_ip = str(_PERSIST.get("pinned_ip") or os.getenv("COINDCX_STATIC_IP", "") or "")
        # Never overwrite verified Sheet wallet/positions with a Sheet-bridge echo when direct_auth_ok is False!
        eff_w = (wallet_data if isinstance(wallet_data, dict) else _WALLET_BALANCE_CACHE.get("data")) if direct_auth_ok else None
        eff_p = (positions_data if isinstance(positions_data, list) else _ACTIVE_POSITIONS_CACHE.get("data")) if direct_auth_ok else None
        return bool(_sl.save_live_account_sync_to_sheet(
            wallet=eff_w,
            positions=eff_p,
            pinned_ip=pinned_ip if direct_auth_ok else "",
            daemon_heartbeat=hb,
        ))
    except Exception as _hb_e:
        print(f"[External Daemon Heartbeat Publish Notice]: {_hb_e}")
        return False


def is_external_daemon_active(
    max_age_sec: float = 240.0,
    deployment: str = "main",
    force: bool = False,
) -> tuple[bool, dict]:
    """
    Returns `(True, heartbeat_dict)` when an external 24/7 GCP VM daemon for `deployment`
    has published a fresh heartbeat within `max_age_sec` seconds (default 4 minutes).
    Used by Streamlit Cloud on `main` to stand down from duplicate AutoTrade execution
    while retaining automatic warm failover if the external daemon ever stops heartbeating.
    """
    try:
        import sheets_logger as _sl
        snap = _sl.load_live_account_sync_from_sheet(max_age_sec=max(900.0, float(max_age_sec)), force=bool(force))
        if not isinstance(snap, dict):
            return False, {}
        hb = snap.get("daemon_heartbeat")
        if not isinstance(hb, dict):
            return False, {}
        hb_host = str(hb.get("host") or "").strip().lower()
        hb_dep = str(hb.get("deployment") or "").strip().lower()
        hb_status = str(hb.get("status") or "running").strip().lower()
        hb_auth_ok = bool(hb.get("direct_auth_ok", True))
        hb_ts = float(hb.get("ts", 0.0) or 0.0)
        age = time.time() - hb_ts
        is_fresh = (
            hb_host == "gcp_vm"
            and hb_dep == str(deployment or "main").strip().lower()
            and hb_status not in ("stopped", "degraded_auth")
            and hb_auth_ok
            and hb_ts > 0
            and -60.0 <= age <= float(max_age_sec)
        )
        out = dict(hb)
        out["age_sec"] = round(max(0.0, age), 1) if hb_ts > 0 else None
        return bool(is_fresh), out
    except Exception:
        return False, {}


def get_cached_external_daemon_status(max_age_sec: float = 240.0, deployment: str = "main") -> tuple[bool, dict]:
    """
    0ms non-blocking UI helper: checks the in-memory `_Live_Account_Sync` cache for a fresh
    GCP VM daemon heartbeat without making any network/Google Sheets calls on the UI thread.
    """
    try:
        import sheets_logger as _sl
        cached = _sl._SHEET_SYNC_CACHE.get("data")
        if not isinstance(cached, dict):
            return False, {}
        hb = cached.get("daemon_heartbeat")
        if not isinstance(hb, dict):
            return False, {}
        hb_host = str(hb.get("host") or "").strip().lower()
        hb_dep = str(hb.get("deployment") or "").strip().lower()
        hb_status = str(hb.get("status") or "running").strip().lower()
        hb_auth_ok = bool(hb.get("direct_auth_ok", True))
        hb_ts = float(hb.get("ts", 0.0) or 0.0)
        age = time.time() - hb_ts
        is_fresh = (
            hb_host == "gcp_vm"
            and hb_dep == str(deployment or "main").strip().lower()
            and hb_status not in ("stopped", "degraded_auth")
            and hb_auth_ok
            and hb_ts > 0
            and -60.0 <= age <= float(max_age_sec)
        )
        out = dict(hb)
        out["age_sec"] = round(max(0.0, age), 1) if hb_ts > 0 else None
        return bool(is_fresh), out
    except Exception:
        return False, {}


def _try_load_sheet_account_bridge(api_key: str, max_age_sec: float = 900.0) -> dict | None:
    """
    When a server's GKE node rotates off the allowlisted NAT IP, loads the verified live wallet & positions
    (and any newly configured Static IP Proxy URL) from Crypto_Trades_Journal ('_Live_Account_Sync' tab).
    """
    if _is_paper_only_env():
        return None
    if not api_key:
        return None
    try:
        import sheets_logger as _sl
        snap = _sl.load_live_account_sync_from_sheet(max_age_sec=max_age_sec)
        if not isinstance(snap, dict):
            return None
        sheet_proxy = str(snap.get("proxy_url") or "").strip()
        if sheet_proxy and sheet_proxy != _PERSIST.get("proxy_url", ""):
            _PERSIST["proxy_url"] = sheet_proxy
            os.environ["COINDCX_PROXY_URL"] = sheet_proxy
            _PERSIST["last_nat_probe_ts"] = 0.0
        return snap
    except Exception:
        return None


def _make_single_socket_session(use_proxy: bool = True) -> requests.Session:
    """Creates a requests.Session strictly limited to 1 TCP connection (pool_maxsize=1) so urllib3
    never opens a 2nd unpinned Cloud NAT socket under concurrent load. Automatically attaches
    COINDCX_PROXY_URL when a Static IP proxy is configured and use_proxy=True."""
    s = requests.Session()
    adapter = requests.adapters.HTTPAdapter(pool_connections=1, pool_maxsize=1, max_retries=0)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    if use_proxy:
        proxy_url = _get_coindcx_proxy_url()
        if proxy_url:
            s.proxies = {"http": proxy_url, "https": proxy_url}
    return s


def _is_coindcx_auth_or_ip_error(res) -> bool:
    """
    Returns True ONLY when a CoinDCX response indicates a transport/proxy/gateway failure
    or an authentication / IP-allowlist error (401, 403, 502, 503, 504, or a 400 explicitly
    citing invalid credentials/signature/timestamp/IP).
    Normal 4xx business errors (e.g. HTTP 400 'Insufficient funds', 'Invalid price', 422, 429)
    return False so the verified proxy session is preserved and CoinDCX's real error surfaces.
    """
    if res is None:
        return True
    sc = int(getattr(res, "status_code", 0) or 0)
    if sc == 200:
        return False
    if sc in (401, 403, 502, 503, 504):
        return True
    if sc == 400:
        txt = str(getattr(res, "text", "") or "").lower()
        if any(tok in txt for tok in ("invalid credential", "invalid signature", "timestamp", "not whitelisted", "allowlist", "unauthorized")):
            return True
    return False


def _pin_coindcx_nat_session(api_key: str, api_secret: str, method: str = "GET", url: str = "https://api.coindcx.com/exchange/v1/derivatives/futures/wallets", payload: dict | None = None, timeout: float = 3.5):
    """
    Two-stage Cloud NAT egress IP pinner:
    - Fast-path: Tests the permanent GCP Static IP Proxy (`35.230.95.39:8888`) first on a single socket
      with >= 8.0s timeout (no 30s lockout after transient timeouts/drops; only brief 5s cooldown after a real 401).
    - Phase 1 (Concurrent Priority Probe & Instant Verify): 12 worker threads probe direct Cloud NAT sockets
      using read-only `GET /wallets` (NEVER re-posting mutating `/orders/create` across threads!). Once a
      verified session is acquired, executes the requested `method`/`url`/`payload` strictly ONCE.
    - Phase 2 (Fallback after `w.join()`): Tests remaining unique `seen_ips` on the main pinner thread.
    """
    if not api_key or not api_secret:
        return None
    pin_lock = _PERSIST.get("nat_pin_lock") or _NAT_PIN_LOCK
    if not pin_lock.acquire(blocking=True, timeout=12.0):
        return None

    cand_pool = []
    winning_sess = None
    winning_res = None
    winning_ip = ""
    is_mutating = (method.upper() != "GET") or ("orders/create" in str(url))
    wallets_probe_url = "https://api.coindcx.com/exchange/v1/derivatives/futures/wallets"
    try:
        def _test_signed_on_sess(cand_sess, k_try: str, s_try: str, req_method: str = None, req_url: str = None, req_payload: dict | None = None, req_timeout: float = None):
            sign_lock = _PERSIST.get("lock") or _COINDCX_SIGN_LOCK
            m_use = (req_method or method).upper()
            u_use = req_url or url
            p_use = payload if req_payload is None else req_payload
            t_use = float(timeout if req_timeout is None else req_timeout)
            with sign_lock:
                body = p_use.copy() if p_use else {}
                body["timestamp"] = _next_monotonic_ms()
                json_body = json.dumps(body, separators=(',', ':'))
                signature = hmac.new(s_try.encode('utf-8'), json_body.encode('utf-8'), hashlib.sha256).hexdigest()
                headers = {
                    'Content-Type': 'application/json',
                    'X-AUTH-APIKEY': k_try,
                    'X-AUTH-SIGNATURE': signature,
                    'Connection': 'keep-alive',
                }
                try:
                    if m_use == "GET":
                        r = cand_sess.get(u_use, data=json_body, headers=headers, timeout=t_use)
                    else:
                        r = cand_sess.post(u_use, data=json_body, headers=headers, timeout=t_use)
                    _PERSIST["last_sess_io_ts"] = time.time()
                    return r
                except Exception:
                    return None

        # 1. If a preceding caller that just released pin_lock already pinned a direct verified session, reuse it!
        if _PERSIST.get("session_verified") and not _PERSIST.get("using_sheet_bridge") and _PERSIST.get("session") is not None:
            _reuse_t = max(float(timeout), 8.0) if (_PERSIST.get("pinned_ip") == "35.230.95.39" or is_mutating) else float(timeout)
            r_reuse = _test_signed_on_sess(_PERSIST["session"], api_key, api_secret, req_timeout=_reuse_t)
            if r_reuse is not None and not _is_coindcx_auth_or_ip_error(r_reuse):
                return r_reuse

        now_p = time.time()

        # 2. Fast-path: Always test the permanent GCP Static IP Proxy (`35.230.95.39:8888`) first on a single socket
        #    with >= 8.0s timeout (US-West proxy -> CoinDCX India takes ~1.5-2.5s normally). Only skip for 5s if
        #    the proxy genuinely returned HTTP 401 (never lock out on transient socket drops/timeouts or POST orders).
        active_proxy = _get_coindcx_proxy_url()
        _proxy_401_gap = now_p - float(_PERSIST.get("last_proxy_401_ts", 0.0))
        if active_proxy and (is_mutating or _proxy_401_gap >= 5.0):
            _PERSIST["last_proxy_probe_ts"] = now_p
            cand_proxy = _make_single_socket_session(use_proxy=True)
            cand_pool.append(cand_proxy)
            proxy_ip = "35.230.95.39"
            proxy_timeout = max(float(timeout), 8.0)
            r_proxy = _test_signed_on_sess(cand_proxy, api_key, api_secret, req_timeout=proxy_timeout)
            if r_proxy is not None and not _is_coindcx_auth_or_ip_error(r_proxy):
                sign_lock = _PERSIST.get("lock") or _COINDCX_SIGN_LOCK
                with sign_lock:
                    old_sess = _PERSIST.get("session")
                    if old_sess is not None and old_sess is not cand_proxy:
                        try:
                            old_sess.close()
                        except Exception:
                            pass
                    _PERSIST["session"] = cand_proxy
                    _PERSIST["session_verified"] = True
                    _PERSIST["using_sheet_bridge"] = False
                    _PERSIST["pinned_ip"] = proxy_ip
                    _PERSIST["last_verified_ip"] = proxy_ip
                    _PERSIST["last_sess_io_ts"] = time.time()
                    _PERSIST["last_auth_error"] = ""
                    _PERSIST["last_proxy_401_ts"] = 0.0
                winning_sess = cand_proxy
                return r_proxy
            if r_proxy is not None and int(getattr(r_proxy, "status_code", 0) or 0) == 401:
                _PERSIST["last_proxy_401_ts"] = now_p

        # 2B. Direct-Egress Fast-Path (24/7 allowlisted GCP VM `35.230.95.39` with `COINDCX_DIRECT_EGRESS=1`):
        #     Verify direct socket immediately without spawning 12 NAT-probe threads!
        if str(os.getenv("COINDCX_DIRECT_EGRESS", "")).strip().lower() in ("1", "true", "yes"):
            cand_direct = _make_single_socket_session(use_proxy=False)
            cand_pool.append(cand_direct)
            probe_m_d = "GET" if is_mutating else method
            probe_u_d = wallets_probe_url if is_mutating else url
            probe_p_d = {} if is_mutating else payload
            r_dir = _test_signed_on_sess(cand_direct, api_key, api_secret, req_method=probe_m_d, req_url=probe_u_d, req_payload=probe_p_d, req_timeout=max(float(timeout), 8.0))
            if r_dir is not None and not _is_coindcx_auth_or_ip_error(r_dir):
                dir_ip = _probe_session_coindcx_ip(cand_direct, timeout=2.0) or "35.230.95.39"
                sign_lock = _PERSIST.get("lock") or _COINDCX_SIGN_LOCK
                with sign_lock:
                    old_sess = _PERSIST.get("session")
                    if old_sess is not None and old_sess is not cand_direct:
                        try:
                            old_sess.close()
                        except Exception:
                            pass
                    _PERSIST["session"] = cand_direct
                    _PERSIST["session_verified"] = True
                    _PERSIST["using_sheet_bridge"] = False
                    _PERSIST["pinned_ip"] = dir_ip
                    _PERSIST["last_verified_ip"] = dir_ip
                    _PERSIST["last_sess_io_ts"] = time.time()
                    _PERSIST["last_auth_error"] = ""
                winning_sess = cand_direct
                if is_mutating:
                    return _test_signed_on_sess(cand_direct, api_key, api_secret, req_timeout=max(float(timeout), 8.0))
                return r_dir

        # 3. Avoid back-to-back 120-socket direct NAT scans if a scan just ran < 1.5s ago (or < 60s when Sheet Bridge is active)
        min_probe_gap = 60.0 if _PERSIST.get("using_sheet_bridge") else 1.5
        if (now_p - float(_PERSIST.get("last_nat_probe_ts", 0.0))) < min_probe_gap:
            return None
        _PERSIST["last_nat_probe_ts"] = now_p

        priority_ips = {"35.230.95.39", "35.230.78.192", "34.83.176.217"}
        last_v_ip = _PERSIST.get("last_verified_ip")
        if last_v_ip:
            priority_ips.add(last_v_ip)

        seen_ips = {}
        tested_ips = set()
        pool_lock = _threading.Lock()
        found_evt = _threading.Event()
        win_box = {"sess": None, "res": None, "ip": ""}

        # For mutating POST orders, NEVER send the order payload across parallel NAT probe sockets —
        # verify the NAT socket with read-only GET /wallets first, then execute the POST once on winning_sess!
        probe_m = "GET" if is_mutating else method
        probe_u = wallets_probe_url if is_mutating else url
        probe_p = {} if is_mutating else payload

        def _probe_worker():
            for _ in range(10):
                if found_evt.is_set():
                    return
                cand = _make_single_socket_session(use_proxy=False)
                with pool_lock:
                    cand_pool.append(cand)
                cand_ip = _probe_session_coindcx_ip(cand, timeout=1.6)
                if not cand_ip or found_evt.is_set():
                    continue
                with pool_lock:
                    if cand_ip not in seen_ips:
                        seen_ips[cand_ip] = cand
                if cand_ip in priority_ips and not found_evt.is_set():
                    with pool_lock:
                        tested_ips.add(cand_ip)
                    r_try = _test_signed_on_sess(cand, api_key, api_secret, req_method=probe_m, req_url=probe_u, req_payload=probe_p)
                    if r_try is not None and not _is_coindcx_auth_or_ip_error(r_try):
                        with pool_lock:
                            if not found_evt.is_set():
                                win_box["sess"] = cand
                                win_box["res"] = r_try
                                win_box["ip"] = cand_ip
                                found_evt.set()
                        return

        workers = [_threading.Thread(target=_probe_worker, daemon=True) for _ in range(12)]
        for w in workers:
            w.start()
        for w in workers:
            w.join(timeout=8.5)

        winning_sess = win_box["sess"]
        winning_res = win_box["res"]
        winning_ip = win_box["ip"]

        # Phase 2: Fallback after all workers joined if user allowlisted a different NAT IP not in priority_ips
        if winning_sess is None:
            for cand_ip, cand in list(seen_ips.items()):
                if cand_ip in tested_ips:
                    continue
                tested_ips.add(cand_ip)
                r_try = _test_signed_on_sess(cand, api_key, api_secret, req_method=probe_m, req_url=probe_u, req_payload=probe_p)
                if r_try is not None and not _is_coindcx_auth_or_ip_error(r_try):
                    winning_sess = cand
                    winning_res = r_try
                    winning_ip = cand_ip
                    break

        if winning_sess is not None:
            sign_lock = _PERSIST.get("lock") or _COINDCX_SIGN_LOCK
            with sign_lock:
                old_sess = _PERSIST.get("session")
                if old_sess is not None and old_sess is not winning_sess:
                    try:
                        old_sess.close()
                    except Exception:
                        pass
                _PERSIST["session"] = winning_sess
                _PERSIST["session_verified"] = True
                _PERSIST["using_sheet_bridge"] = False
                _PERSIST["pinned_ip"] = winning_ip
                _PERSIST["last_verified_ip"] = winning_ip
                _PERSIST["last_sess_io_ts"] = time.time()
                _PERSIST["last_auth_error"] = ""
            if is_mutating:
                # Execute the mutating request strictly ONCE on the newly verified socket
                return _test_signed_on_sess(winning_sess, api_key, api_secret, req_timeout=max(float(timeout), 8.0))
            return winning_res
        return None
    finally:
        for s in cand_pool:
            if s is not winning_sess:
                try:
                    s.close()
                except Exception:
                    pass
        pin_lock.release()


def _send_coindcx_signed_request(method, url, payload=None, timeout=3.5):
    """
    Executes signed CoinDCX REST API requests with HMAC-SHA256 authentication.
    - Serializes requests over the pinned single-socket Keep-Alive session (`_COINDCX_SIGN_LOCK`)
      so concurrent calls (`wallets` + `positions`) never open a 2nd unpinned NAT socket or close
      the active Static IP Proxy / NAT connection.
    - Preserves normal 4xx business responses (e.g. HTTP 400 'Insufficient funds') without
      invalidating `session_verified` or masking them as HTTP 401 auth errors.
    """
    _check_and_kill_obsolete_daemon()
    api_key, api_secret = _get_coindcx_credentials()

    if not api_key or not api_secret:
        return None, "API credentials not configured in .env or Streamlit Secrets"

    try:
        res = None
        if _PERSIST.get("session_verified") and not _PERSIST.get("using_sheet_bridge") and _PERSIST.get("session") is not None:
            eff_timeout = max(float(timeout), 8.0) if (_PERSIST.get("pinned_ip") == "35.230.95.39" or method.upper() != "GET") else float(timeout)
            with _COINDCX_SIGN_LOCK:
                sess = _PERSIST["session"]
                body = payload.copy() if payload else {}
                body["timestamp"] = _next_monotonic_ms()
                json_body = json.dumps(body, separators=(',', ':'))
                signature = hmac.new(api_secret.encode('utf-8'), json_body.encode('utf-8'), hashlib.sha256).hexdigest()
                headers = {
                    'Content-Type': 'application/json',
                    'X-AUTH-APIKEY': api_key,
                    'X-AUTH-SIGNATURE': signature,
                    'Connection': 'keep-alive',
                }
                try:
                    if method.upper() == "GET":
                        res = sess.get(url, data=json_body, headers=headers, timeout=eff_timeout)
                    else:
                        res = sess.post(url, data=json_body, headers=headers, timeout=eff_timeout)
                    # Some CoinDCX derivatives endpoints expect epoch seconds instead of milliseconds:
                    if res is not None and res.status_code in (400, 422) and "timestamp" in (res.text or "").lower():
                        sec_ts = max(int(time.time()), int(_PERSIST.get("last_ts_sec", 0) or 0) + 1)
                        _PERSIST["last_ts_sec"] = sec_ts
                        body["timestamp"] = sec_ts
                        json_body_s = json.dumps(body, separators=(',', ':'))
                        headers["X-AUTH-SIGNATURE"] = hmac.new(api_secret.encode('utf-8'), json_body_s.encode('utf-8'), hashlib.sha256).hexdigest()
                        if method.upper() == "GET":
                            res = sess.get(url, data=json_body_s, headers=headers, timeout=eff_timeout)
                        else:
                            res = sess.post(url, data=json_body_s, headers=headers, timeout=eff_timeout)
                    _PERSIST["last_sess_io_ts"] = time.time()
                except Exception:
                    res = None

                if res is not None and not _is_coindcx_auth_or_ip_error(res):
                    _PERSIST["session_verified"] = True
                    _PERSIST["last_auth_error"] = ""
                    return res, None

                # Pinned socket dropped, timed out, or returned auth/gateway error; re-pin via Static Proxy first
                _PERSIST["session_verified"] = False
                _PERSIST["pinned_ip"] = ""

        # Single-flight pinner tries Static IP Proxy (`35.230.95.39:8888`) first, then Cloud NAT fallback
        r_pinned = _pin_coindcx_nat_session(api_key, api_secret, method=method, url=url, payload=payload, timeout=timeout)
        if r_pinned is not None:
            return r_pinned, None

        if res is not None and not _is_coindcx_auth_or_ip_error(res):
            return res, None
        if not _PERSIST.get("using_sheet_bridge"):
            _PERSIST["last_auth_error"] = "HTTP 401 Invalid credentials / Egress IP not allowlisted"
        return res, _PERSIST.get("last_auth_error") or "HTTP 401 Invalid credentials / Egress IP not allowlisted"
    except Exception as e:
        return None, str(e)

_LIVE_USDT_INR_CACHE = {"rate": 106.0, "timestamp": 0.0, "source": "default"}

def get_coindcx_live_usdt_inr_rate() -> float:
    """
    Fetches CoinDCX's official Futures INR margin conversion rate (`USDTINR conversion_price`,
    e.g. ₹106.00/USDT from `/api/v1/derivatives/futures/data/conversions`) so Full-Wallet INR
    sizing matches CoinDCX's exact Futures margin engine (preventing 'Insufficient funds' from
    the ~4% Spot vs Futures USDT/INR spread). Falls back to Spot USDTINR ticker, then USD_INR_RATE.
    Caches for 120 seconds (0ms when warm).
    """
    _check_and_kill_obsolete_daemon()
    now = time.time()
    if now - _LIVE_USDT_INR_CACHE["timestamp"] < 120.0 and _LIVE_USDT_INR_CACHE["rate"] > 50.0:
        return _LIVE_USDT_INR_CACHE["rate"]

    # 1. Official CoinDCX Futures INR Margin Conversion Rate (exact rate used by CoinDCX Futures margin checks)
    try:
        r_conv = requests.get("https://api.coindcx.com/api/v1/derivatives/futures/data/conversions", timeout=2.5)
        if r_conv.status_code == 200:
            conv_items = r_conv.json()
            if isinstance(conv_items, list):
                for item in conv_items:
                    if not isinstance(item, dict):
                        continue
                    sym_c = str(item.get("symbol", "") or "").upper()
                    m_cur = str(item.get("margin_currency_short_name", "") or "").upper()
                    t_cur = str(item.get("target_currency_short_name", "") or "").upper()
                    if sym_c == "USDTINR" or (m_cur == "INR" and t_cur == "USDT"):
                        conv_px = float(item.get("conversion_price", 0.0) or 0.0)
                        if conv_px > 50.0:
                            _LIVE_USDT_INR_CACHE["rate"] = round(conv_px, 2)
                            _LIVE_USDT_INR_CACHE["timestamp"] = now
                            _LIVE_USDT_INR_CACHE["source"] = "coindcx_futures_conversion"
                            return _LIVE_USDT_INR_CACHE["rate"]
    except Exception:
        pass

    # 2. Fallback: CoinDCX Spot USDTINR ticker
    try:
        t_map = _TICKER_MAP_CACHE.get("map") or _get_coindcx_ticker_map(ttl=60.0)
        item = t_map.get("USDTINR") or t_map.get("B-USDT_INR")
        if item:
            price = float(item.get("last_price", 0.0) or 0.0)
            if price > 50.0:
                _LIVE_USDT_INR_CACHE["rate"] = round(price, 2)
                _LIVE_USDT_INR_CACHE["timestamp"] = now
                _LIVE_USDT_INR_CACHE["source"] = "coindcx_spot_ticker"
                return _LIVE_USDT_INR_CACHE["rate"]
    except Exception:
        pass

    # 3. Last-resort fallback: previous cached rate or USD_INR_RATE env
    if _LIVE_USDT_INR_CACHE["rate"] > 50.0 and _LIVE_USDT_INR_CACHE.get("source") != "default":
        _LIVE_USDT_INR_CACHE["timestamp"] = now
        return _LIVE_USDT_INR_CACHE["rate"]
    env_rate = float(os.getenv("USD_INR_RATE", 106.0))
    _LIVE_USDT_INR_CACHE["rate"] = env_rate
    _LIVE_USDT_INR_CACHE["timestamp"] = now
    _LIVE_USDT_INR_CACHE["source"] = "env_default"
    return env_rate

def _get_saved_wallet_balance_default() -> float:
    """Reads the last saved wallet_balance_inr from autotrade_config.json without any network or recursive calls."""
    raw_env_bal = float(os.getenv("TOTAL_WALLET_INR", 47287.18))
    default_balance = 47287.18 if raw_env_bal in (30000.0, 250000.0, 40569.80) else raw_env_bal
    try:
        if os.path.exists(AUTOTRADE_CONFIG_FILE):
            with open(AUTOTRADE_CONFIG_FILE, "r", encoding="utf-8") as _f:
                _saved_cfg = json.load(_f)
                if isinstance(_saved_cfg, dict):
                    _sb = float(_saved_cfg.get("wallet_balance_inr", 0) or 0)
                    if _sb > 0 and _sb not in (30000.0, 250000.0, 40569.80):
                        default_balance = _sb
    except Exception:
        pass
    return default_balance

def _fetch_coindcx_futures_balance_sync() -> dict:
    """Internal synchronous worker that fetches live wallet balance from CoinDCX Futures API."""
    if is_staging_environment():
        return get_paper_wallet_snapshot()
    usd_inr = get_coindcx_live_usdt_inr_rate()
    default_balance = _get_saved_wallet_balance_default()
    api_key, api_secret = _get_coindcx_credentials()
    now_ts = time.time()

    if not api_key or not api_secret:
        return {
            "total_inr": round(default_balance, 2),
            "available_inr": round(default_balance, 2),
            "inr_cash": round(default_balance, 2),
            "locked_inr": 0.0,
            "usdt_cash": 0.0,
            "locked_margin_usd": 0.0,
            "cross_user_margin_usd": 0.0,
            "is_live_api": False,
            "source": f"Synced Wallet Balance (₹{default_balance:,.2f})"
        }

    usdt_balance = 0.0
    inr_balance = 0.0
    locked_inr = 0.0
    locked_margin_usd = 0.0
    cross_margin_usd = 0.0
    is_live = False
    api_err_msg = ""

    def _parse_futures_wallets(resp_obj) -> bool:
        nonlocal usdt_balance, inr_balance, locked_inr, locked_margin_usd, cross_margin_usd
        try:
            wallets = resp_obj.json()
            wallet_list = wallets if isinstance(wallets, list) else (wallets.get("wallets") or wallets.get("data") or []) if isinstance(wallets, dict) else []
            for w in wallet_list:
                if not isinstance(w, dict):
                    continue
                curr = str(w.get("currency_short_name") or w.get("currency") or "").upper()
                bal = float(w.get("balance", 0.0) or w.get("available_balance", 0.0) or 0.0)
                locked = float(w.get("locked_balance", 0.0) or 0.0)
                cross = float(w.get("cross_user_margin", 0.0) or 0.0)
                if curr == "USDT":
                    usdt_balance += bal
                    locked_margin_usd += locked
                    cross_margin_usd += cross
                elif curr == "INR":
                    inr_balance += bal
                    locked_inr += (locked + cross)
            return True
        except Exception as e:
            print(f"[Futures Wallet Parse Error]: {e}")
            return False

    # 1. Primary: CoinDCX Futures Wallet Endpoint (/exchange/v1/derivatives/futures/wallets)
    res_fut, err_fut = _send_coindcx_signed_request("GET", "https://api.coindcx.com/exchange/v1/derivatives/futures/wallets")
    if res_fut is not None and res_fut.status_code == 200:
        is_live = _parse_futures_wallets(res_fut)
    elif res_fut is not None:
        try:
            api_err_msg = res_fut.json().get("message", f"HTTP {res_fut.status_code}")
        except Exception:
            api_err_msg = f"HTTP {res_fut.status_code}"

    if is_live:
        raw_calc_inr = inr_balance + locked_inr + (usdt_balance * usd_inr)
        total_inr = raw_calc_inr
        avail_usdt = max(0.0, usdt_balance - locked_margin_usd - cross_margin_usd)
        avail_inr = inr_balance + (avail_usdt * usd_inr)
        if total_inr <= 0:
            total_inr = default_balance
            avail_inr = default_balance
        live_res = {
            "total_inr": round(total_inr, 2),
            "available_inr": round(avail_inr, 2),
            "inr_cash": round(inr_balance if inr_balance > 0 else total_inr, 2),
            "locked_inr": round(locked_inr, 2),
            "usdt_cash": round(usdt_balance, 4),
            "available_usdt": round(avail_usdt, 4),
            "locked_margin_usd": round(locked_margin_usd, 4),
            "cross_user_margin_usd": round(cross_margin_usd, 4),
            "live_usd_inr": usd_inr,
            "is_live_api": True,
            "source": "CoinDCX Live Futures API",
            "_key_prefix": api_key[:8],
        }
        # Always populate cache FIRST before touching config disk file (prevents any recursion!)
        _WALLET_BALANCE_CACHE["data"] = live_res
        _WALLET_BALANCE_CACHE["ts"] = now_ts
        _WALLET_BALANCE_CACHE["last_good_live"] = live_res
        _WALLET_BALANCE_CACHE["last_good_ts"] = now_ts
        _PERSIST["using_sheet_bridge"] = False
        _trigger_bg_sheet_account_publish(wallet_data=live_res, positions_data=_ACTIVE_POSITIONS_CACHE.get("data"))
        if abs(total_inr - default_balance) > 1.0 and not is_staging_environment():
            try:
                _cur_cfg = get_autotrade_config()
                _upd = {"wallet_balance_inr": round(total_inr, 2)}
                if not _cur_cfg.get("user_custom_margin"):
                    _upd["single_trade_margin_inr"] = round(total_inr * TRADE_ALLOCATION_FRACTION, 2)
                save_autotrade_config(_upd)
            except Exception:
                pass
        return dict(live_res)

    # Cross-Server Sync Bridge via Crypto_Trades_Journal ('_Live_Account_Sync' tab):
    # If another server (e.g. staging on 35.230.78.192) is verified and publishing live account state,
    # or if a new Static IP Proxy URL was saved to the sheet, sync immediately!
    prev_proxy = _PERSIST.get("proxy_url", "")
    bridge = _try_load_sheet_account_bridge(api_key)
    if isinstance(bridge, dict):
        if bridge.get("proxy_url") and bridge.get("proxy_url") != prev_proxy:
            res_retry, _ = _send_coindcx_signed_request("GET", "https://api.coindcx.com/exchange/v1/derivatives/futures/wallets")
            if res_retry is not None and res_retry.status_code == 200 and _parse_futures_wallets(res_retry):
                raw_calc_inr = inr_balance + locked_inr + (usdt_balance * usd_inr)
                total_inr = raw_calc_inr if raw_calc_inr > 0 else default_balance
                avail_usdt = max(0.0, usdt_balance - locked_margin_usd - cross_margin_usd)
                avail_inr = inr_balance + (avail_usdt * usd_inr) if raw_calc_inr > 0 else default_balance
                live_res = {
                    "total_inr": round(total_inr, 2),
                    "available_inr": round(avail_inr, 2),
                    "inr_cash": round(inr_balance if inr_balance > 0 else total_inr, 2),
                    "locked_inr": round(locked_inr, 2),
                    "usdt_cash": round(usdt_balance, 4),
                    "available_usdt": round(avail_usdt, 4),
                    "locked_margin_usd": round(locked_margin_usd, 4),
                    "cross_user_margin_usd": round(cross_margin_usd, 4),
                    "live_usd_inr": usd_inr,
                    "is_live_api": True,
                    "source": "CoinDCX Live Futures API (Static Proxy)",
                    "_key_prefix": api_key[:8],
                }
                _WALLET_BALANCE_CACHE["data"] = live_res
                _WALLET_BALANCE_CACHE["ts"] = now_ts
                _WALLET_BALANCE_CACHE["last_good_live"] = live_res
                _WALLET_BALANCE_CACHE["last_good_ts"] = now_ts
                return dict(live_res)

        b_wallet = bridge.get("wallet")
        if isinstance(b_wallet, dict) and b_wallet.get("is_live_api") and not bridge.get("stale"):
            bridge_ip = str(bridge.get("pinned_ip") or "35.230.78.192")
            synced_wallet = dict(b_wallet)
            synced_wallet["_key_prefix"] = api_key[:8]
            synced_wallet["is_live_api"] = True
            synced_wallet["source"] = f"CoinDCX Live Futures API (Synced via {bridge_ip})"
            _WALLET_BALANCE_CACHE["data"] = synced_wallet
            _WALLET_BALANCE_CACHE["ts"] = now_ts
            _WALLET_BALANCE_CACHE["last_good_live"] = synced_wallet
            _WALLET_BALANCE_CACHE["last_good_ts"] = now_ts
            _PERSIST["session_verified"] = True
            _PERSIST["using_sheet_bridge"] = True
            _PERSIST["pinned_ip"] = bridge_ip
            _PERSIST["last_auth_error"] = ""
            try:
                _b_tot = float(synced_wallet.get("total_inr", 0.0) or 0.0)
                if _b_tot > 0 and not is_staging_environment():
                    _cur_cfg_b = get_autotrade_config()
                    _upd_b = {"wallet_balance_inr": round(_b_tot, 2)}
                    if not _cur_cfg_b.get("user_custom_margin"):
                        _upd_b["single_trade_margin_inr"] = round(_b_tot * TRADE_ALLOCATION_FRACTION, 2)
                    save_autotrade_config(_upd_b)
            except Exception:
                pass
            if isinstance(bridge.get("positions"), list):
                _ACTIVE_POSITIONS_CACHE["data"] = list(bridge["positions"])
                _ACTIVE_POSITIONS_CACHE["ts"] = now_ts
                _ACTIVE_POSITIONS_CACHE["last_ok_ts"] = now_ts
            return dict(synced_wallet)

    last_good = _WALLET_BALANCE_CACHE.get("last_good_live")
    if (
        isinstance(last_good, dict)
        and last_good.get("_key_prefix") == api_key[:8]
        and (now_ts - float(_WALLET_BALANCE_CACHE.get("last_good_ts", 0.0))) < 90.0
        and "expired" not in str(api_err_msg).lower()
    ):
        return dict(last_good)

    return {
        "total_inr": round(default_balance, 2),
        "available_inr": round(default_balance, 2),
        "inr_cash": round(default_balance, 2),
        "locked_inr": 0.0,
        "usdt_cash": 0.0,
        "locked_margin_usd": 0.0,
        "cross_user_margin_usd": 0.0,
        "is_live_api": False,
        "api_error": api_err_msg,
        "source": f"Wallet Balance ({api_err_msg})" if api_err_msg else "Synced Wallet Balance"
    }

def _trigger_bg_wallet_refresh():
    """Spawns a background daemon thread to refresh wallet balance without blocking the Streamlit UI."""
    if _is_paper_only_env():
        return
    now_ts = time.time()
    if _WALLET_BALANCE_CACHE.get("refreshing") and (now_ts - float(_WALLET_BALANCE_CACHE.get("refresh_start_ts", 0.0))) < 15.0:
        return
    _WALLET_BALANCE_CACHE["refreshing"] = True
    _WALLET_BALANCE_CACHE["refresh_start_ts"] = now_ts

    def _bg_worker():
        try:
            res = _fetch_coindcx_futures_balance_sync()
            if isinstance(res, dict) and res.get("is_live_api") and (time.time() - float(_ACTIVE_POSITIONS_CACHE.get("ts", 0.0))) > 10.0:
                if not _is_paper_only_env():
                    _fetch_coindcx_active_positions_sync()
        except Exception:
            pass
        finally:
            _WALLET_BALANCE_CACHE["refreshing"] = False

    _threading.Thread(target=_bg_worker, daemon=True, name="CoinDCXWalletBgRefresh").start()

def fetch_coindcx_futures_balance(force_refresh: bool = False):
    """
    Returns CoinDCX Futures wallet balance in 0ms from cache when available and refreshes asynchronously
    in the background when stale so Streamlit UI navigation never hangs on network retries.
    """
    if is_staging_environment():
        return get_paper_wallet_snapshot()
    api_key, _ = _get_coindcx_credentials()
    now_ts = time.time()
    cached_bal = _WALLET_BALANCE_CACHE.get("data")
    if (
        not force_refresh
        and isinstance(cached_bal, dict)
        and cached_bal.get("_key_prefix") == api_key[:8]
    ):
        if cached_bal.get("is_live_api") and _PERSIST.get("session_verified") and not _PERSIST.get("using_sheet_bridge"):
            _trigger_bg_sheet_account_publish(wallet_data=cached_bal, positions_data=_ACTIVE_POSITIONS_CACHE.get("data"))
        age = now_ts - float(_WALLET_BALANCE_CACHE.get("ts", 0.0))
        if age < 30.0:
            return dict(cached_bal)
        # Stale-while-revalidate: return cached balance in 0ms and refresh in background!
        _trigger_bg_wallet_refresh()
        return dict(cached_bal)

    last_good = _WALLET_BALANCE_CACHE.get("last_good_live")
    if (
        not force_refresh
        and isinstance(last_good, dict)
        and last_good.get("_key_prefix") == api_key[:8]
        and bool(last_good.get("is_live_api"))
        and (now_ts - float(_WALLET_BALANCE_CACHE.get("last_good_ts", 0.0))) < (300.0 if _PERSIST.get("session_verified") else 45.0)
    ):
        _trigger_bg_wallet_refresh()
        return dict(last_good)

    # First load if cache is completely empty: seed instant balance from disk and refresh in background
    # NEVER write `seeded` into `last_good_live` (only real HTTP 200 wallet responses may populate `last_good_live`)!
    default_balance = _get_saved_wallet_balance_default()
    is_verified = bool(_PERSIST.get("session_verified", False))
    auth_err = str(_PERSIST.get("last_auth_error", "") or "")
    seeded = {
        "total_inr": round(default_balance, 2),
        "available_inr": round(default_balance, 2),
        "inr_cash": round(default_balance, 2),
        "locked_inr": 0.0,
        "usdt_cash": 0.0,
        "available_usdt": 0.0,
        "locked_margin_usd": 0.0,
        "cross_user_margin_usd": 0.0,
        "live_usd_inr": 102.0,
        "is_live_api": False,
        "api_error": auth_err,
        "source": "Synced Wallet Balance (Connecting...)" if not auth_err else f"Wallet Balance ({auth_err})",
        "_key_prefix": api_key[:8],
    }
    if force_refresh:
        return _fetch_coindcx_futures_balance_sync()
    _trigger_bg_wallet_refresh()
    return dict(seeded)

def _fetch_coindcx_active_positions_sync(return_none_on_error: bool = False) -> list | None:
    """Internal synchronous worker that fetches active open positions from CoinDCX Futures API."""
    if _is_paper_only_env():
        return []
    now_pos_ts = time.time()
    live_usdt_inr = get_coindcx_live_usdt_inr_rate()
    payload = {
        "page": "1",
        "size": "100",
        "margin_currency_short_name": ["USDT", "INR"]
    }

    res, err = _send_coindcx_signed_request("POST", "https://api.coindcx.com/exchange/v1/derivatives/futures/positions", payload)
    if not res or res.status_code != 200:
        api_key_p, _ = _get_coindcx_credentials()
        bridge_p = _try_load_sheet_account_bridge(api_key_p)
        if isinstance(bridge_p, dict) and isinstance(bridge_p.get("positions"), list) and not bridge_p.get("stale"):
            synced_pos = list(bridge_p["positions"])
            _ACTIVE_POSITIONS_CACHE["data"] = synced_pos
            _ACTIVE_POSITIONS_CACHE["ts"] = now_pos_ts
            _ACTIVE_POSITIONS_CACHE["last_ok_ts"] = now_pos_ts
            _PERSIST["session_verified"] = True
            _PERSIST["using_sheet_bridge"] = True
            _PERSIST["last_auth_error"] = ""
            return list(synced_pos)
        if return_none_on_error:
            return None
        prev = _ACTIVE_POSITIONS_CACHE.get("data")
        last_ok = float(_ACTIVE_POSITIONS_CACHE.get("last_ok_ts", 0.0))
        if prev is not None and _PERSIST.get("session_verified") and (now_pos_ts - last_ok) < 90.0:
            return list(prev)
        _ACTIVE_POSITIONS_CACHE["data"] = None
        _ACTIVE_POSITIONS_CACHE["last_ok_ts"] = 0.0
        return []

    active_positions = []
    try:
        data = res.json()
        if isinstance(data, list):
            # Reuse 5s shared CoinDCX ticker map (0ms when warm) instead of redundant HTTP fetches
            live_prices = {}
            try:
                t_map = _get_coindcx_ticker_map(ttl=5.0)
                for mkt, it in t_map.items():
                    live_prices[mkt] = float(it.get("last_price", 0.0) or 0.0)
            except Exception:
                pass

            for item in data:
                active_pos_qty = float(
                    item.get("active_pos", 0.0)
                    or item.get("quantity", 0.0)
                    or item.get("position_size", 0.0)
                    or 0.0
                )
                if abs(active_pos_qty) > 0:
                    pair = str(item.get("pair", "") or "").strip()
                    if pair and pair not in GLOBAL_FUTURES_PAIRS:
                        GLOBAL_FUTURES_PAIRS.append(pair)
                    direction = "LONG" if active_pos_qty > 0 else "SHORT"
                    entry_price = float(item.get("avg_price", 0.0) or 0.0)
                    liq_price = float(item.get("liquidation_price", 0.0) or 0.0)
                    leverage = float(item.get("leverage", 1.0) or 1.0)

                    # Determine live market mark price
                    clean_sym = pair.replace("B-", "").replace("I-", "").replace("_", "")
                    live_p = live_prices.get(clean_sym, 0.0)
                    if live_p <= 0:
                        live_p = live_prices.get(pair.replace("B-", "").replace("I-", ""), 0.0)
                    if live_p <= 0:
                        try:
                            t_single = fetch_live_ticker(pair)
                            live_p = float(t_single.get("last_price", 0.0) or 0.0)
                        except Exception:
                            pass

                    raw_mark = float(item.get("mark_price", 0.0) or 0.0)
                    mark_price = live_p if live_p > 0 else raw_mark

                    settlement_rate = float(item.get("settlement_currency_avg_price", 0.0) or 0.0)
                    if settlement_rate <= 0:
                        settlement_rate = live_usdt_inr

                    margin_currency = item.get("margin_currency_short_name", "INR").upper()
                    raw_locked_margin = float(item.get("locked_margin", 0.0) or 0.0)

                    if margin_currency == "INR":
                        locked_margin_inr = raw_locked_margin * settlement_rate
                        locked_margin_usd = raw_locked_margin
                    else:
                        locked_margin_usd = raw_locked_margin
                        locked_margin_inr = locked_margin_usd * settlement_rate

                    qty = abs(active_pos_qty)
                    notional_usd = mark_price * qty
                    notional_inr = notional_usd * settlement_rate

                    if mark_price > 0 and entry_price > 0:
                        price_diff = (mark_price - entry_price) if direction == "LONG" else (entry_price - mark_price)
                        pnl_usd = price_diff * qty
                        pnl_inr = pnl_usd * settlement_rate
                        roe_pct = (pnl_inr / locked_margin_inr * 100.0) if locked_margin_inr > 0 else 0.0
                    else:
                        pnl_usd = 0.0
                        pnl_inr = 0.0
                        roe_pct = 0.0

                    tp = item.get("take_profit_trigger")
                    sl = item.get("stop_loss_trigger")
                    margin_type = item.get("margin_type", "isolated")

                    active_positions.append({
                        "id": item.get("id", ""),
                        "pair": pair,
                        "direction": direction,
                        "quantity": qty,
                        "entry_price": round_asset_price(entry_price),
                        "mark_price": round_asset_price(mark_price),
                        "liquidation_price": round_asset_price(liq_price),
                        "leverage": leverage,
                        "settlement_rate": round(settlement_rate, 2),
                        "margin_currency": margin_currency,
                        "locked_margin_usd": round(locked_margin_usd, 2),
                        "locked_margin_inr": round(locked_margin_inr, 2),
                        "notional_usd": round(notional_usd, 2),
                        "notional_inr": round(notional_inr, 2),
                        "pnl_usd": round(pnl_usd, 2),
                        "pnl_inr": round(pnl_inr, 2),
                        "roe_pct": round(roe_pct, 2),
                        "take_profit": float(tp) if tp else None,
                        "stop_loss": float(sl) if sl else None,
                        "margin_type": margin_type,
                        "updated_at": item.get("updated_at")
                    })
    except Exception as e:
        print(f"[CoinDCX Positions Parse Error]: {e}")

    prev_pos = _ACTIVE_POSITIONS_CACHE.get("data")
    prev_fp = sorted(
        (str(p.get("pair", "")), str(p.get("direction", "")), round(float(p.get("quantity", 0.0) or 0.0), 6))
        for p in (prev_pos or []) if isinstance(p, dict)
    ) if isinstance(prev_pos, list) else None
    new_fp = sorted(
        (str(p.get("pair", "")), str(p.get("direction", "")), round(float(p.get("quantity", 0.0) or 0.0), 6))
        for p in active_positions if isinstance(p, dict)
    )
    _ACTIVE_POSITIONS_CACHE["data"] = active_positions
    _ACTIVE_POSITIONS_CACHE["ts"] = now_pos_ts
    _ACTIVE_POSITIONS_CACHE["last_ok_ts"] = now_pos_ts
    if prev_fp is not None and prev_fp != new_fp:
        _bump_open_orders_version()
    _trigger_bg_sheet_account_publish(wallet_data=_WALLET_BALANCE_CACHE.get("data"), positions_data=active_positions)
    if (now_pos_ts - float(_WALLET_BALANCE_CACHE.get("ts", 0.0))) > 20.0 or not (_WALLET_BALANCE_CACHE.get("data") or {}).get("is_live_api"):
        _trigger_bg_wallet_refresh()
    return active_positions

def _trigger_bg_positions_refresh():
    """Spawns a background daemon thread to refresh active positions without blocking the UI."""
    if _is_paper_only_env():
        return
    now_ts = time.time()
    if _ACTIVE_POSITIONS_CACHE.get("refreshing") and (now_ts - float(_ACTIVE_POSITIONS_CACHE.get("refresh_start_ts", 0.0))) < 15.0:
        return
    _ACTIVE_POSITIONS_CACHE["refreshing"] = True
    _ACTIVE_POSITIONS_CACHE["refresh_start_ts"] = now_ts

    def _bg_pos_worker():
        try:
            pos = _fetch_coindcx_active_positions_sync()
            if pos is not None and not _WALLET_BALANCE_CACHE.get("data"):
                _fetch_coindcx_futures_balance_sync()
        except Exception:
            pass
        finally:
            _ACTIVE_POSITIONS_CACHE["refreshing"] = False

    _threading.Thread(target=_bg_pos_worker, daemon=True, name="CoinDCXPosBgRefresh").start()

def _bump_open_orders_version() -> int:
    """Increments the shared open-orders cache version so UI caches bust immediately on any order fill/placement/cancel."""
    v = int(_PERSIST.get("open_orders_version", 0) or 0) + 1
    _PERSIST["open_orders_version"] = v
    return v


def _invalidate_active_positions_cache(remove_pair: str = None, remove_pos_id: str = None, clear_all: bool = False):
    """
    Marks the active-positions cache stale and triggers an immediate background refresh WITHOUT wiping
    warm positions to None/[] (which previously caused `Open Positions: 0` flashes in the Positions tab
    right after an Entry 1 fill or TP/SL sync). Also bumps the open-orders cache version.
    """
    _bump_open_orders_version()
    if clear_all:
        _ACTIVE_POSITIONS_CACHE["data"] = []
        _ACTIVE_POSITIONS_CACHE["ts"] = 0.0
        _ACTIVE_POSITIONS_CACHE["last_ok_ts"] = 0.0
        _trigger_bg_positions_refresh()
        return

    cur = _ACTIVE_POSITIONS_CACHE.get("data")
    if isinstance(cur, list) and (remove_pair or remove_pos_id):
        _ACTIVE_POSITIONS_CACHE["data"] = [
            p for p in cur
            if isinstance(p, dict)
            and (not remove_pair or p.get("pair") != remove_pair)
            and (not remove_pos_id or str(p.get("id", "")) != str(remove_pos_id))
        ]
    _ACTIVE_POSITIONS_CACHE["ts"] = 0.0
    _trigger_bg_positions_refresh()


def fetch_coindcx_active_positions(force_refresh: bool = False):
    """
    Returns active CoinDCX Futures positions in 0ms from cache when warm, refreshing asynchronously
    in the background when stale so Streamlit UI navigation never blocks.
    """
    if _is_paper_only_env():
        return []
    if force_refresh:
        return _fetch_coindcx_active_positions_sync()

    now_pos_ts = time.time()
    cached_pos = _ACTIVE_POSITIONS_CACHE.get("data")
    if cached_pos is not None:
        age = now_pos_ts - float(_ACTIVE_POSITIONS_CACHE.get("ts", 0.0))
        if age >= 8.0 or (len(cached_pos) == 0 and not _PERSIST.get("session_verified")):
            _trigger_bg_positions_refresh()
        return list(cached_pos)

    # First call when cache is cold: leave `data=None` (never poison cache with fake `[]`) and trigger background refresh
    _ACTIVE_POSITIONS_CACHE["ts"] = now_pos_ts - 9.0
    _trigger_bg_positions_refresh()
    return []


_TERMINAL_ORDER_STATUSES = {
    "filled",
    "cancelled",
    "canceled",
    "rejected",
    "expired",
    "closed",
    "partially_cancelled",
    "partially_canceled",
    "failed",
}
_ACTIVE_ORDER_STATUSES = {
    "open",
    "partially_filled",
    "untriggered",
    "init",
    "initial",
}


def _is_active_coindcx_order(order: dict) -> bool:
    """
    Strict client-side filter for CoinDCX Futures open orders so filled, cancelled, or zero-remaining
    orders never leak into the UI or daemon order checks.
    """
    if not isinstance(order, dict):
        return False

    status = str(order.get("status") or "").strip().lower()
    if status in _TERMINAL_ORDER_STATUSES:
        return False
    if status and status not in _ACTIVE_ORDER_STATUSES:
        return False

    def _opt_float(key: str):
        val = order.get(key)
        if val is None or val == "":
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    rem_qty = _opt_float("remaining_quantity")
    tot_qty = _opt_float("total_quantity")
    filled_qty = _opt_float("filled_quantity")
    cancelled_qty = _opt_float("cancelled_quantity")

    if rem_qty is not None and rem_qty <= 1e-12:
        return False
    if tot_qty is not None and tot_qty > 0.0:
        if filled_qty is not None and filled_qty >= tot_qty - 1e-12:
            return False
        if cancelled_qty is not None and cancelled_qty >= tot_qty - 1e-12:
            return False
    return True


def classify_coindcx_open_order(
    order: dict,
    live_positions: list[dict] = None,
    locks_map: dict = None,
) -> dict:
    """
    Classifies a live CoinDCX open order into a clear human-readable role (TP1 50% Book Limit,
    Position TP/SL Bracket, Pending Entry 1 / Entry 2 Limit, or Resting Limit Order) and resolves
    remaining vs total quantity for partial-fill visibility.
    """
    o = order if isinstance(order, dict) else {}
    o_id = str(o.get("id") or "").strip()
    o_pair = str(o.get("pair") or "").strip()
    o_side = str(o.get("side") or "").strip().upper()
    o_type_raw = str(o.get("order_type") or "").strip().lower()
    o_type = o_type_raw.replace("_", " ").upper()
    o_stage = str(o.get("stage") or "").strip().lower()
    o_status = str(o.get("status") or "open").strip().lower()

    try:
        total_qty = float(o.get("total_quantity") or 0.0)
    except (TypeError, ValueError):
        total_qty = 0.0
    rem_raw = o.get("remaining_quantity")
    try:
        rem_qty = float(rem_raw) if (rem_raw is not None and rem_raw != "") else total_qty
    except (TypeError, ValueError):
        rem_qty = total_qty
    is_partial = bool(
        o_status == "partially_filled"
        or (total_qty > 0.0 and 0.0 < rem_qty < total_qty * 0.9999)
    )

    lock = (locks_map or {}).get(o_pair) if isinstance(locks_map, dict) else None
    lock = lock if isinstance(lock, dict) else {}
    pos = next(
        (p for p in (live_positions or []) if isinstance(p, dict) and p.get("pair") == o_pair),
        None,
    )

    is_tpsl = (o_stage == "tpsl_exit") or ("stop" in o_type_raw) or ("take_profit" in o_type_raw)
    is_tp1 = False
    is_entry = False

    if is_tpsl:
        role_label = "🛡️ Position TP/SL Bracket"
    elif o_id and lock.get("tp1_order_id") and str(lock.get("tp1_order_id")) == o_id:
        is_tp1 = True
        role_label = "🎯 TP1 50% Profit-Book Limit"
    elif o_id and lock.get("entry1_order_id") and str(lock.get("entry1_order_id")) == o_id:
        is_entry = True
        role_label = "📥 Pending Entry 1 Limit"
    elif o_id and lock.get("entry2_order_id") and str(lock.get("entry2_order_id")) == o_id:
        is_entry = True
        role_label = "📥 Pending Entry 2 Scale-In"
    elif pos and "limit" in o_type_raw:
        pos_long = str(pos.get("direction", "LONG")).upper() in ("LONG", "BUY")
        opp_side = "SELL" if pos_long else "BUY"
        if o_side == opp_side:
            is_tp1 = True
            role_label = "🎯 TP1 / Reduce-Only Limit"
        else:
            is_entry = True
            role_label = "📥 Scale-In Entry Limit"
    elif "limit" in o_type_raw:
        role_label = "📌 Resting Limit Order"
    else:
        role_label = o_type or "ORDER"

    status_label = o_status.replace("_", " ").upper() if o_status else "OPEN"
    return {
        "role_label": role_label,
        "is_tp1": is_tp1,
        "is_tpsl": is_tpsl,
        "is_entry": is_entry,
        "remaining_qty": rem_qty,
        "total_qty": total_qty,
        "is_partial": is_partial,
        "status_label": status_label,
    }


def fetch_coindcx_open_orders(return_none_on_error: bool = False):
    """
    Fetches open/pending futures orders (Limit, TP/SL, Untriggered) from CoinDCX Futures API.
    Filters out filled/cancelled/zero-remaining orders and deduplicates by order ID.
    When `return_none_on_error=True`, returns `None` if either side query fails or returns non-200
    so callers never mistake a transient API error for 'zero open orders'.
    """
    if _is_paper_only_env():
        return []
    base_payload = {
        "status": "open,partially_filled,untriggered",
        "page": "1",
        "size": "20",
        "margin_currency_short_name": ["USDT", "INR"]
    }

    orders = []
    seen_ids = set()
    all_sides_ok = True
    saw_schema_4xx = False
    last_oo_err = ""
    orders_url = "https://api.coindcx.com/exchange/v1/derivatives/futures/orders"

    def _collect_items(data_list):
        if isinstance(data_list, list):
            for item in data_list:
                if not _is_active_coindcx_order(item):
                    continue
                oid = str(item.get("id") or "").strip()
                if oid:
                    if oid in seen_ids:
                        continue
                    seen_ids.add(oid)
                orders.append(item)

    for side in ("buy", "sell"):
        req_payload = dict(base_payload, side=side)
        res, err_s = _send_coindcx_signed_request("POST", orders_url, req_payload)
        if res and res.status_code == 200:
            try:
                _collect_items(res.json())
            except Exception as _oo_e:
                all_sides_ok = False
                last_oo_err = f"parse({side}): {_oo_e}"
        else:
            all_sides_ok = False
            if res is not None:
                last_oo_err = f"HTTP {res.status_code}: {str(getattr(res, 'text', '') or '')[:160]}"
                if res.status_code in (400, 422):
                    saw_schema_4xx = True
            elif err_s:
                last_oo_err = str(err_s)[:160]

    # v48 Schema Fallback: if CoinDCX rejects `untriggered` / `side` / multi-currency array with HTTP 400/422,
    # query CoinDCX's official `/derivatives/futures/orders` payload (`status="open,partially_filled"`, per margin currency)!
    if not all_sides_ok and saw_schema_4xx:
        fb_ok = True
        for mc_fb in (["INR"], ["USDT"]):
            res_fb, err_fb = _send_coindcx_signed_request(
                "POST",
                orders_url,
                {"status": "open,partially_filled", "page": "1", "size": "50", "margin_currency_short_name": mc_fb},
            )
            if res_fb is not None and res_fb.status_code == 200:
                try:
                    _collect_items(res_fb.json())
                except Exception:
                    fb_ok = False
            elif mc_fb == ["INR"]:
                fb_ok = False
                if res_fb is not None:
                    last_oo_err = f"HTTP {res_fb.status_code}: {str(getattr(res_fb, 'text', '') or '')[:160]}"
                elif err_fb:
                    last_oo_err = str(err_fb)[:160]
        if not fb_ok:
            res_min, err_min = _send_coindcx_signed_request(
                "POST",
                orders_url,
                {"status": "open", "page": "1", "size": "50"},
            )
            if res_min is not None and res_min.status_code == 200:
                try:
                    _collect_items(res_min.json())
                    fb_ok = True
                except Exception:
                    fb_ok = False
            elif res_min is not None:
                last_oo_err = f"HTTP {res_min.status_code}: {str(getattr(res_min, 'text', '') or '')[:160]}"
            elif err_min:
                last_oo_err = str(err_min)[:160]
        if fb_ok:
            all_sides_ok = True
            last_oo_err = ""

    _PERSIST["last_open_orders_error"] = last_oo_err
    if return_none_on_error and not all_sides_ok:
        return None
    return orders


_FUTURES_FUNDS_CACHE = _PERSIST.setdefault(
    "futures_funds_cache",
    {"ts": 0.0, "transactions": [], "spot_balances": [], "ok": False, "error": "", "pages": 0},
)


def _parse_tx_timestamp_ms(val) -> int:
    """Parses CoinDCX epoch seconds, epoch milliseconds, or ISO-8601 timestamp into integer ms."""
    if val is None or val == "":
        return 0
    if isinstance(val, (int, float)):
        v = float(val)
        if v <= 0:
            return 0
        return int(v * 1000) if v < 1e11 else int(v)
    s = str(val).strip()
    if s.replace(".", "", 1).isdigit():
        fv = float(s)
        return int(fv * 1000) if fv < 1e11 else int(fv)
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return int(dt.timestamp() * 1000)
    except Exception:
        return 0


def fetch_coindcx_spot_balances() -> list[dict]:
    """
    Fetches non-zero Spot / Main Wallet balances via POST /exchange/v1/users/balances.
    Fails gracefully (returns []) if the API key is Futures-only or unverified.
    """
    out = []
    try:
        res, _ = _send_coindcx_signed_request(
            "POST",
            "https://api.coindcx.com/exchange/v1/users/balances",
            {},
            timeout=8.0,
        )
        if res is not None and res.status_code == 200:
            data = res.json()
            if isinstance(data, list):
                for item in data:
                    if not isinstance(item, dict):
                        continue
                    cur = str(item.get("currency") or item.get("currency_short_name") or "").upper().strip()
                    bal = float(item.get("balance", 0.0) or 0.0)
                    locked = float(item.get("locked_balance", 0.0) or 0.0)
                    if cur and (bal > 0.0 or locked > 0.0):
                        out.append({
                            "currency": cur,
                            "available": round(bal, 6),
                            "locked": round(locked, 6),
                            "total": round(bal + locked, 6),
                        })
                out.sort(key=lambda x: (0 if x["currency"] == "INR" else (1 if x["currency"] == "USDT" else 2), -x["total"]))
    except Exception:
        pass
    return out


def fetch_coindcx_futures_wallet_transactions(
    force_refresh: bool = False,
    max_pages: int = 60,
) -> dict:
    """
    Paginates GET /exchange/v1/derivatives/futures/wallets/transactions from page 1 to the beginning
    of the user's CoinDCX Futures Wallet history (covering INR & USDT Futures transfers, trade settlements,
    and funding fees). Cached for 180s in `_FUTURES_FUNDS_CACHE` unless `force_refresh=True`.
    """
    if _is_paper_only_env():
        return {
            "ok": False,
            "error": "Disabled in paper-only environment",
            "transactions": [],
            "spot_balances": [],
        }
    now_ts = time.time()
    if (
        not force_refresh
        and _FUTURES_FUNDS_CACHE.get("ok")
        and (now_ts - float(_FUTURES_FUNDS_CACHE.get("ts", 0.0))) < 180.0
    ):
        return {
            "ok": True,
            "transactions": list(_FUTURES_FUNDS_CACHE.get("transactions") or []),
            "spot_balances": list(_FUTURES_FUNDS_CACHE.get("spot_balances") or []),
            "pages_fetched": int(_FUTURES_FUNDS_CACHE.get("pages", 0) or 0),
            "fetched_at_ist": _FUTURES_FUNDS_CACHE.get("fetched_at_ist", ""),
            "error": "",
        }

    api_key, api_secret = _get_coindcx_credentials()
    if not api_key or not api_secret:
        return {
            "ok": False,
            "transactions": [],
            "spot_balances": [],
            "pages_fetched": 0,
            "fetched_at_ist": "",
            "error": "CoinDCX API credentials are not configured.",
        }

    all_tx: list[dict] = []
    seen_ids: set[str] = set()
    prev_page_fp = None
    pages_fetched = 0
    last_err = ""
    success = False

    for page_size in (1000, 500, 100):
        all_tx = []
        seen_ids = set()
        prev_page_fp = None
        pages_fetched = 0
        tried_ok = False
        for page in range(1, max(1, int(max_pages)) + 1):
            url = f"https://api.coindcx.com/exchange/v1/derivatives/futures/wallets/transactions?page={page}&size={page_size}"
            res, err = _send_coindcx_signed_request("GET", url, {}, timeout=12.0)
            if res is None:
                last_err = err or "Connection error reaching CoinDCX Futures Transactions API"
                break
            if res.status_code != 200:
                msg_txt = res.text[:240]
                try:
                    rj = res.json()
                    if isinstance(rj, dict) and rj.get("message"):
                        msg_txt = str(rj["message"])
                except Exception:
                    pass
                last_err = f"CoinDCX API HTTP {res.status_code}: {msg_txt}"
                # HTTP 401/403 is credential/IP rejection -> don't retry smaller page sizes
                if res.status_code in (401, 403):
                    return {
                        "ok": False,
                        "transactions": list(_FUTURES_FUNDS_CACHE.get("transactions") or []),
                        "spot_balances": list(_FUTURES_FUNDS_CACHE.get("spot_balances") or []),
                        "pages_fetched": int(_FUTURES_FUNDS_CACHE.get("pages", 0) or 0),
                        "fetched_at_ist": _FUTURES_FUNDS_CACHE.get("fetched_at_ist", ""),
                        "error": last_err,
                    }
                break

            tried_ok = True
            success = True
            try:
                raw_json = res.json()
            except Exception as je:
                last_err = f"Invalid JSON from CoinDCX transactions API: {je}"
                break

            batch = raw_json if isinstance(raw_json, list) else (
                (raw_json.get("data") or raw_json.get("transactions") or []) if isinstance(raw_json, dict) else []
            )
            if not isinstance(batch, list) or len(batch) == 0:
                break

            # Detect duplicate page if exchange ignores pagination beyond final page
            cur_fp = tuple(
                (
                    str(x.get("id", "")),
                    str(x.get("created_at", "")),
                    str(x.get("amount", "")),
                    str(x.get("transaction_type", "")),
                    str(x.get("reason", "")),
                )
                for x in batch[:10]
            )
            if prev_page_fp is not None and cur_fp == prev_page_fp:
                break
            prev_page_fp = cur_fp

            pages_fetched += 1
            added_this_page = 0
            for item in batch:
                if not isinstance(item, dict):
                    continue
                tx_id = str(item.get("id") or "").strip()
                if tx_id:
                    if tx_id in seen_ids:
                        continue
                    seen_ids.add(tx_id)
                all_tx.append(item)
                added_this_page += 1

            if len(batch) < page_size or added_this_page == 0:
                break
            time.sleep(0.08)

        if tried_ok:
            break

    spot_balances = fetch_coindcx_spot_balances() if success else []
    fetched_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    if success:
        _FUTURES_FUNDS_CACHE.update({
            "ts": now_ts,
            "transactions": list(all_tx),
            "spot_balances": list(spot_balances),
            "ok": True,
            "error": "",
            "pages": pages_fetched,
            "fetched_at_ist": fetched_ist,
        })
    return {
        "ok": success,
        "transactions": all_tx,
        "spot_balances": spot_balances,
        "pages_fetched": pages_fetched,
        "fetched_at_ist": fetched_ist if success else _FUTURES_FUNDS_CACHE.get("fetched_at_ist", ""),
        "error": "" if success else (last_err or "Failed to fetch CoinDCX Futures wallet transactions."),
    }


def compute_futures_funds_summary(
    transactions: list[dict],
    wallet: dict | None = None,
    positions: list[dict] | None = None,
    spot_balances: list[dict] | None = None,
    usd_inr: float | None = None,
) -> dict:
    """
    Aggregates CoinDCX Futures Wallet transaction history from the very beginning into:
      - Total Capital Added / Deposited to Futures Wallet (INR & USDT)
      - Total Withdrawn from Futures Wallet (INR & USDT)
      - Net Capital Invested & Peak Net Capital Deployed
      - Current Realized Futures Wallet Value, Open Unrealized PnL, & Total Equity
      - Realized Growth (INR & %), Total Growth (INR & % vs Net Capital, Peak Capital, and Total Deposited)
      - Breakdown by CoinDCX ledger `reason` (`by_universal_wallet`, `by_futures_order`, `by_futures_funding`, etc.)
      - Chronological Transfers Table, Monthly Summary Table, and Equity vs Invested Capital Timeline
    """
    w = wallet if isinstance(wallet, dict) else {}
    rate = float(usd_inr or w.get("live_usd_inr") or get_coindcx_live_usdt_inr_rate() or 102.0)

    def _to_inr(amt_abs: float, cur: str) -> float:
        c = cur.upper()
        if c == "INR":
            return amt_abs
        if c in ("USDT", "USD", "USDC"):
            return amt_abs * rate
        return amt_abs

    parsed_rows = []
    for idx_t, tx in enumerate(transactions or []):
        if not isinstance(tx, dict):
            continue
        ts_ms = _parse_tx_timestamp_ms(tx.get("created_at") or tx.get("timestamp") or tx.get("updated_at"))
        dt_ist = datetime.fromtimestamp(ts_ms / 1000.0, tz=IST) if ts_ms > 0 else None
        raw_amt = float(tx.get("amount", 0.0) or 0.0)
        ttype = str(tx.get("transaction_type") or tx.get("type") or "").strip().lower()
        if ttype in ("credit", "deposit", "in", "cr"):
            is_credit = True
            norm_type = "credit"
        elif ttype in ("debit", "withdraw", "withdrawal", "out", "dr"):
            is_credit = False
            norm_type = "debit"
        else:
            is_credit = raw_amt >= 0.0
            norm_type = "credit" if is_credit else "debit"
        amt_abs = abs(raw_amt)
        signed_amt = amt_abs if is_credit else -amt_abs
        cur = str(tx.get("currency_short_name") or tx.get("currency") or "INR").upper().strip()
        reason = str(tx.get("reason") or "other").strip()
        reason_l = reason.lower()
        is_transfer = any(k in reason_l for k in ("universal_wallet", "wallet", "transfer", "deposit", "withdraw"))
        is_funding = "funding" in reason_l
        is_order = (not is_transfer) and (not is_funding) and any(
            k in reason_l for k in ("order", "trade", "position", "pnl", "fee", "liquidat", "settle", "margin")
        )
        cat = "transfer" if is_transfer else ("funding" if is_funding else ("order" if is_order else "other"))
        inr_abs = _to_inr(amt_abs, cur)
        signed_inr = inr_abs if is_credit else -inr_abs

        parsed_rows.append({
            "idx": idx_t,
            "ts_ms": ts_ms,
            "dt_str": dt_ist.strftime("%Y-%m-%d %H:%M:%S IST") if dt_ist else str(tx.get("created_at", "")),
            "date_str": dt_ist.strftime("%Y-%m-%d") if dt_ist else "Unknown",
            "ym": dt_ist.strftime("%Y-%m") if dt_ist else "Unknown",
            "month_label": dt_ist.strftime("%b %Y") if dt_ist else "Unknown",
            "transaction_type": norm_type,
            "is_credit": is_credit,
            "amount": round(amt_abs, 6),
            "signed_amount": round(signed_amt, 6),
            "currency": cur,
            "amount_inr": round(inr_abs, 2),
            "signed_inr": round(signed_inr, 2),
            "reason": reason,
            "category": cat,
            "balance_after": tx.get("balance"),
        })

    # Sort oldest -> newest for exact running cumulative capital & wallet trajectory
    parsed_rows.sort(key=lambda r: (r["ts_ms"], r["idx"]))

    total_added_inr = 0.0
    total_withdrawn_inr = 0.0
    total_added_usdt = 0.0
    total_withdrawn_usdt = 0.0
    total_added_all_inr = 0.0
    total_withdrawn_all_inr = 0.0
    deposit_count = 0
    withdrawal_count = 0

    order_credits_inr = 0.0
    order_debits_inr = 0.0
    funding_credits_inr = 0.0
    funding_debits_inr = 0.0
    other_net_inr = 0.0

    cum_net_cap_inr = 0.0
    peak_net_cap_inr = 0.0
    cum_ledger_inr = 0.0

    transfers_rows = []
    reason_agg: dict[tuple[str, str, str], dict] = {}
    monthly_map: dict[str, dict] = {}
    daily_timeline_map: dict[str, dict] = {}

    for r in parsed_rows:
        rk = (r["reason"], r["currency"], r["transaction_type"])
        if rk not in reason_agg:
            reason_agg[rk] = {
                "Reason": r["reason"],
                "Category": r["category"].title(),
                "Currency": r["currency"],
                "Type": r["transaction_type"].upper(),
                "Count": 0,
                "Total Amount": 0.0,
                "INR Equivalent (₹)": 0.0,
            }
        reason_agg[rk]["Count"] += 1
        reason_agg[rk]["Total Amount"] += r["amount"]
        reason_agg[rk]["INR Equivalent (₹)"] += r["amount_inr"]

        ym = r["ym"]
        if ym not in monthly_map:
            monthly_map[ym] = {
                "ym": ym,
                "Month": r["month_label"],
                "Added (₹)": 0.0,
                "Withdrawn (₹)": 0.0,
                "Net Flow (₹)": 0.0,
                "Trading & Funding Ledger (₹)": 0.0,
                "Deposits": 0,
                "Withdrawals": 0,
                "End Net Capital (₹)": 0.0,
                "Est. End Wallet (₹)": 0.0,
            }
        m_row = monthly_map[ym]

        cum_ledger_inr += r["signed_inr"]

        if r["category"] == "transfer":
            if r["is_credit"]:
                deposit_count += 1
                total_added_all_inr += r["amount_inr"]
                if r["currency"] == "INR":
                    total_added_inr += r["amount"]
                elif r["currency"] == "USDT":
                    total_added_usdt += r["amount"]
                m_row["Added (₹)"] += r["amount_inr"]
                m_row["Deposits"] += 1
            else:
                withdrawal_count += 1
                total_withdrawn_all_inr += r["amount_inr"]
                if r["currency"] == "INR":
                    total_withdrawn_inr += r["amount"]
                elif r["currency"] == "USDT":
                    total_withdrawn_usdt += r["amount"]
                m_row["Withdrawn (₹)"] += r["amount_inr"]
                m_row["Withdrawals"] += 1
            cum_net_cap_inr += r["signed_inr"]
            if cum_net_cap_inr > peak_net_cap_inr:
                peak_net_cap_inr = cum_net_cap_inr
            m_row["Net Flow (₹)"] += r["signed_inr"]

            transfers_rows.append({
                "Date & Time (IST)": r["dt_str"],
                "Action": "DEPOSIT (Added to Futures)" if r["is_credit"] else "WITHDRAWAL (Moved Out)",
                "Type": "CREDIT" if r["is_credit"] else "DEBIT",
                "Amount": r["amount"],
                "Currency": r["currency"],
                "INR Value (₹)": round(r["signed_inr"], 2),
                "Cumulative Net Capital (₹)": round(cum_net_cap_inr, 2),
                "Reason": r["reason"],
            })
        elif r["category"] == "order":
            if r["is_credit"]:
                order_credits_inr += r["amount_inr"]
            else:
                order_debits_inr += r["amount_inr"]
            m_row["Trading & Funding Ledger (₹)"] += r["signed_inr"]
        elif r["category"] == "funding":
            if r["is_credit"]:
                funding_credits_inr += r["amount_inr"]
            else:
                funding_debits_inr += r["amount_inr"]
            m_row["Trading & Funding Ledger (₹)"] += r["signed_inr"]
        else:
            other_net_inr += r["signed_inr"]
            m_row["Trading & Funding Ledger (₹)"] += r["signed_inr"]

        m_row["End Net Capital (₹)"] = round(cum_net_cap_inr, 2)
        m_row["Est. End Wallet (₹)"] = round(max(0.0, cum_ledger_inr), 2)

        if r["date_str"] != "Unknown":
            daily_timeline_map[r["date_str"]] = {
                "date": r["date_str"],
                "net_capital_inr": round(cum_net_cap_inr, 2),
                "ledger_wallet_inr": round(cum_ledger_inr, 2),
                "cumulative_pnl_inr": round(cum_ledger_inr - cum_net_cap_inr, 2),
            }

    net_capital_inr = round(total_added_all_inr - total_withdrawn_all_inr, 2)
    cur_realized_inr = round(float(w.get("total_inr", 0.0) or 0.0), 2)
    available_inr = round(float(w.get("available_inr", cur_realized_inr) or 0.0), 2)
    locked_inr = round(max(0.0, cur_realized_inr - available_inr), 2)
    unrealized_pnl_inr = round(
        sum(float(p.get("pnl_inr", 0.0) or 0.0) for p in (positions or []) if isinstance(p, dict)),
        2,
    )
    cur_equity_inr = round(cur_realized_inr + unrealized_pnl_inr, 2)

    # Realized & Total Growth strictly by accounting identity: Current Value - Net Capital Invested
    realized_growth_inr = round(cur_realized_inr - net_capital_inr, 2)
    total_growth_inr = round(cur_equity_inr - net_capital_inr, 2)

    growth_pct_net = round((total_growth_inr / net_capital_inr) * 100.0, 2) if net_capital_inr > 0 else None
    realized_growth_pct_net = round((realized_growth_inr / net_capital_inr) * 100.0, 2) if net_capital_inr > 0 else None
    growth_pct_peak = round((total_growth_inr / peak_net_cap_inr) * 100.0, 2) if peak_net_cap_inr > 0 else None
    growth_pct_added = round((total_growth_inr / total_added_all_inr) * 100.0, 2) if total_added_all_inr > 0 else None

    # Append live "Today" anchor to timeline so chart always terminates at exact Current Equity
    today_str = datetime.now(IST).strftime("%Y-%m-%d")
    timeline_list = [daily_timeline_map[k] for k in sorted(daily_timeline_map.keys())]
    if timeline_list:
        if timeline_list[-1]["date"] == today_str:
            timeline_list[-1]["ledger_wallet_inr"] = cur_equity_inr
            timeline_list[-1]["cumulative_pnl_inr"] = total_growth_inr
        else:
            timeline_list.append({
                "date": today_str,
                "net_capital_inr": net_capital_inr,
                "ledger_wallet_inr": cur_equity_inr,
                "cumulative_pnl_inr": total_growth_inr,
            })

    monthly_rows = []
    for ym_k in sorted(monthly_map.keys()):
        mr = monthly_map[ym_k]
        base_cap = mr["End Net Capital (₹)"] if mr["End Net Capital (₹)"] > 0 else max(1.0, mr["Added (₹)"])
        mr_out = {
            "Month": mr["Month"],
            "Deposits": mr["Deposits"],
            "Withdrawals": mr["Withdrawals"],
            "Added (₹)": round(mr["Added (₹)"], 2),
            "Withdrawn (₹)": round(mr["Withdrawn (₹)"], 2),
            "Net Flow (₹)": round(mr["Net Flow (₹)"], 2),
            "Trading & Funding Ledger (₹)": round(mr["Trading & Funding Ledger (₹)"], 2),
            "End Net Capital (₹)": round(mr["End Net Capital (₹)"], 2),
            "Est. End Wallet (₹)": round(mr["Est. End Wallet (₹)"], 2),
            "Monthly Return %": round((mr["Trading & Funding Ledger (₹)"] / base_cap) * 100.0, 2) if base_cap > 0 else 0.0,
        }
        monthly_rows.append(mr_out)

    reason_rows = []
    for rk_v in sorted(reason_agg.values(), key=lambda x: (-x["INR Equivalent (₹)"], x["Reason"])):
        reason_rows.append({
            **rk_v,
            "Total Amount": round(rk_v["Total Amount"], 4),
            "INR Equivalent (₹)": round(rk_v["INR Equivalent (₹)"], 2),
        })

    # Spot wallet INR/USDT summary
    spot_inr_total = 0.0
    spot_usdt_total = 0.0
    for sb in (spot_balances or []):
        if sb.get("currency") == "INR":
            spot_inr_total += float(sb.get("total", 0.0) or 0.0)
        elif sb.get("currency") == "USDT":
            spot_usdt_total += float(sb.get("total", 0.0) or 0.0)

    first_tx_ist = parsed_rows[0]["dt_str"] if parsed_rows else ""
    latest_tx_ist = parsed_rows[-1]["dt_str"] if parsed_rows else ""

    return {
        "total_transactions": len(parsed_rows),
        "first_tx_ist": first_tx_ist,
        "latest_tx_ist": latest_tx_ist,
        "usd_inr_rate": rate,
        "deposit_count": deposit_count,
        "withdrawal_count": withdrawal_count,
        "total_added_inr": round(total_added_inr, 2),
        "total_withdrawn_inr": round(total_withdrawn_inr, 2),
        "total_added_usdt": round(total_added_usdt, 4),
        "total_withdrawn_usdt": round(total_withdrawn_usdt, 4),
        "total_added_all_inr": round(total_added_all_inr, 2),
        "total_withdrawn_all_inr": round(total_withdrawn_all_inr, 2),
        "net_capital_inr": net_capital_inr,
        "peak_net_capital_inr": round(peak_net_cap_inr, 2),
        "current_realized_wallet_inr": cur_realized_inr,
        "available_inr": available_inr,
        "locked_margin_inr": locked_inr,
        "unrealized_pnl_inr": unrealized_pnl_inr,
        "current_equity_inr": cur_equity_inr,
        "realized_growth_inr": realized_growth_inr,
        "total_growth_inr": total_growth_inr,
        "growth_pct_net_capital": growth_pct_net,
        "realized_growth_pct_net_capital": realized_growth_pct_net,
        "growth_pct_peak_capital": growth_pct_peak,
        "growth_pct_total_added": growth_pct_added,
        "order_credits_inr": round(order_credits_inr, 2),
        "order_debits_inr": round(order_debits_inr, 2),
        "net_order_ledger_inr": round(order_credits_inr - order_debits_inr, 2),
        "funding_credits_inr": round(funding_credits_inr, 2),
        "funding_debits_inr": round(funding_debits_inr, 2),
        "net_funding_inr": round(funding_credits_inr - funding_debits_inr, 2),
        "other_net_inr": round(other_net_inr, 2),
        "ledger_reconciled_balance_inr": round(cum_ledger_inr, 2),
        "ledger_reconciliation_diff_inr": round(cur_realized_inr - cum_ledger_inr, 2),
        "spot_inr_total": round(spot_inr_total, 2),
        "spot_usdt_total": round(spot_usdt_total, 4),
        "spot_balances": list(spot_balances or []),
        "transfers_rows": transfers_rows,
        "monthly_rows": monthly_rows,
        "reason_rows": reason_rows,
        "timeline": timeline_list,
        "all_rows_desc": list(reversed(parsed_rows)),
    }


def parse_coindcx_statement_csv(raw_bytes: bytes) -> dict:
    """
    Parses an optional CoinDCX App/Web exported INR Deposit/Withdrawal or Ledger Statement CSV
    to summarize Bank <-> Spot INR Deposits, Withdrawals, and Net Cash Invested.
    """
    import io
    try:
        df = pd.read_csv(io.BytesIO(raw_bytes))
    except Exception as e:
        return {"ok": False, "error": f"Could not parse CSV: {e}"}

    if df is None or df.empty:
        return {"ok": False, "error": "Uploaded CSV is empty."}

    cols_map = {str(c).strip().lower(): c for c in df.columns}
    type_col = next((cols_map[k] for k in cols_map if any(w in k for w in ("type", "transaction", "action", "nature", "category"))), None)
    amt_col = next((cols_map[k] for k in cols_map if any(w in k for w in ("amount", "value", "total", "inr", "quantity"))), None)
    cur_col = next((cols_map[k] for k in cols_map if any(w in k for w in ("currency", "asset", "coin"))), None)
    status_col = next((cols_map[k] for k in cols_map if "status" in k), None)
    date_col = next((cols_map[k] for k in cols_map if any(w in k for w in ("date", "time", "created"))), None)

    if not amt_col:
        return {"ok": False, "error": f"Could not locate an Amount column in CSV headers: {list(df.columns)}"}

    dep_inr, wd_inr, dep_cnt, wd_cnt = 0.0, 0.0, 0, 0
    matched_rows = []
    for _, row in df.iterrows():
        if status_col:
            st_val = str(row.get(status_col, "")).strip().lower()
            if st_val and any(bad in st_val for bad in ("fail", "reject", "cancel", "pending", "expire")):
                continue
        if cur_col:
            c_val = str(row.get(cur_col, "")).strip().upper()
            if c_val and c_val != "INR":
                continue
        raw_a = str(row.get(amt_col, "0")).replace(",", "").replace("₹", "").replace("INR", "").strip()
        try:
            amt = float(raw_a)
        except Exception:
            continue
        t_txt = str(row.get(type_col, "")).strip().lower() if type_col else ""
        is_dep = any(w in t_txt for w in ("deposit", "credit", "add", "inr_deposit")) or (not t_txt and amt > 0)
        is_wd = any(w in t_txt for w in ("withdraw", "debit", "payout", "inr_withdraw")) or (not t_txt and amt < 0)
        if is_dep and not is_wd:
            dep_inr += abs(amt)
            dep_cnt += 1
            matched_rows.append({"Date": str(row.get(date_col, "")) if date_col else "", "Type": "DEPOSIT", "Amount (₹)": round(abs(amt), 2)})
        elif is_wd:
            wd_inr += abs(amt)
            wd_cnt += 1
            matched_rows.append({"Date": str(row.get(date_col, "")) if date_col else "", "Type": "WITHDRAWAL", "Amount (₹)": round(-abs(amt), 2)})

    return {
        "ok": True,
        "deposit_count": dep_cnt,
        "withdrawal_count": wd_cnt,
        "total_deposited_inr": round(dep_inr, 2),
        "total_withdrawn_inr": round(wd_inr, 2),
        "net_bank_invested_inr": round(dep_inr - wd_inr, 2),
        "rows": matched_rows,
    }

def _is_paper_only_env() -> bool:
    """True on Staging/Experiment where signed CoinDCX mutations and private positions must NEVER execute."""
    return bool(is_staging_environment() or is_experiment_environment())


def exit_coindcx_position(position_id: str, pair: str = None) -> tuple[bool, str]:
    """
    Market exits a specific open futures position on CoinDCX by position ID (with automatic pair-level
    ID refresh fallback and pending order cleanup).
    Calls POST /exchange/v1/derivatives/futures/positions/exit.
    """
    if _is_paper_only_env():
        return False, "Blocked on Staging/Experiment (Paper-Only Mode): Live CoinDCX exits are disabled."
    if not position_id and not pair:
        return False, "Invalid position ID"

    target_id = str(position_id or "").strip()
    res, err = (None, None)
    if target_id:
        payload = {"id": target_id, "timestamp": int(round(time.time() * 1000))}
        res, err = _send_coindcx_signed_request("POST", "https://api.coindcx.com/exchange/v1/derivatives/futures/positions/exit", payload)

    # Fallback: if position_id was stale or failed and pair is known, refresh active positions and retry
    if (res is None or res.status_code != 200) and pair:
        fresh_pos = _fetch_coindcx_active_positions_sync(return_none_on_error=True)
        if fresh_pos is not None:
            matched = next((p for p in fresh_pos if p.get("pair") == pair), None)
            if matched is None:
                _ACTIVE_POSITIONS_CACHE["data"] = fresh_pos
                try:
                    cancel_coindcx_open_entry_orders(pair, cancel_all_for_pair=True)
                    clear_autotrade_active_lock(pair)
                except Exception:
                    pass
                return True, f"Position for {pair} is already closed on CoinDCX."
            fresh_id = str(matched.get("id", "")).strip()
            if fresh_id:
                payload = {"id": fresh_id, "timestamp": int(round(time.time() * 1000))}
                res, err = _send_coindcx_signed_request("POST", "https://api.coindcx.com/exchange/v1/derivatives/futures/positions/exit", payload)

    if res is not None and res.status_code == 200:
        _invalidate_active_positions_cache(remove_pair=pair, remove_pos_id=target_id)
        try:
            if pair:
                cancel_coindcx_open_entry_orders(pair, cancel_all_for_pair=True)
            clear_autotrade_active_lock(pair)
        except Exception:
            pass
        return True, f"Successfully executed market exit for position {target_id or pair}"
    msg = res.text if res is not None else (err or "Exit request failed")
    try:
        if res is not None:
            err_json = res.json()
            if isinstance(err_json, dict) and "message" in err_json:
                msg = err_json["message"]
    except Exception:
        pass
    return False, f"CoinDCX Exit Error: {msg}"

def exit_all_coindcx_positions() -> tuple[int, int, str]:
    """
    Emergency Close All: Exits every active open position and cancels all pending orders.
    Returns (positions_closed_count, total_positions, summary_message).
    """
    if _is_paper_only_env():
        return 0, 0, "Blocked on Staging/Experiment (Paper-Only Mode): Live CoinDCX exits are disabled."
    positions = _fetch_coindcx_active_positions_sync(return_none_on_error=True)
    if positions is None:
        positions = fetch_coindcx_active_positions()
    cancel_payload = {
        "timestamp": int(time.time()),
        "margin_currency_short_name": ["INR", "USDT"]
    }
    if not positions:
        # Still cancel open orders just in case
        _send_coindcx_signed_request("POST", "https://api.coindcx.com/exchange/v1/derivatives/futures/positions/cancel_all_open_orders", cancel_payload)
        return 0, 0, "No active positions to close. All pending orders cleared."

    success_count = 0
    for p in positions:
        pos_id = p.get("id")
        if pos_id:
            ok, _ = exit_coindcx_position(pos_id)
            if ok:
                success_count += 1

    # Clear all remaining open bracket/limit orders
    _send_coindcx_signed_request("POST", "https://api.coindcx.com/exchange/v1/derivatives/futures/positions/cancel_all_open_orders", cancel_payload)
    _invalidate_active_positions_cache(clear_all=True)
    try:
        clear_autotrade_active_lock()
    except Exception:
        pass
    return success_count, len(positions), f"Closed {success_count}/{len(positions)} active positions and cancelled all pending orders."

def update_coindcx_position_tpsl(position_id: str, tp_price: float = None, sl_price: float = None, pair: str = None) -> tuple[bool, str]:
    """
    Attaches or updates Take Profit and Stop Loss bracket triggers directly on an active position.
    Cancels any existing TP or SL orders for this pair first to prevent 'TP already exists' errors.
    Calls POST /exchange/v1/derivatives/futures/positions/create_tpsl.
    """
    if _is_paper_only_env():
        return False, "Blocked on Staging/Experiment (Paper-Only Mode): Live CoinDCX TP/SL updates are disabled."
    if not position_id:
        return False, "Missing position ID"

    tp_val = format_order_price(pair, float(tp_price)) if (pair and tp_price and tp_price > 0) else (round_asset_price(tp_price) if (tp_price and tp_price > 0) else None)
    sl_val = format_order_price(pair, float(sl_price)) if (pair and sl_price and sl_price > 0) else (round_asset_price(sl_price) if (sl_price and sl_price > 0) else None)

    # Step 1: Pre-cancel existing TP/SL triggers for this pair if open
    cancelled_any = False
    try:
        open_orders = fetch_coindcx_open_orders()
        for o in open_orders:
            o_pair = o.get("pair")
            o_stage = o.get("stage")
            o_type = o.get("order_type", "")
            o_id = o.get("id")
            if o_id and (not pair or o_pair == pair) and o_stage == "tpsl_exit":
                if tp_val is not None and "take_profit" in o_type:
                    _send_coindcx_signed_request("POST", "https://api.coindcx.com/exchange/v1/derivatives/futures/orders/cancel", {"id": o_id, "timestamp": int(round(time.time() * 1000))})
                    cancelled_any = True
                if sl_val is not None and "stop" in o_type and "take_profit" not in o_type:
                    _send_coindcx_signed_request("POST", "https://api.coindcx.com/exchange/v1/derivatives/futures/orders/cancel", {"id": o_id, "timestamp": int(round(time.time() * 1000))})
                    cancelled_any = True
        if cancelled_any:
            time.sleep(0.25)
    except Exception as e:
        print(f"[TP/SL Pre-Cancel Notice]: {e}")

    def _call_create_tpsl(tp_p, sl_p, as_float: bool = False):
        pl = {
            "timestamp": int(round(time.time() * 1000)),
            "id": str(position_id).strip(),
        }
        if tp_p is not None and tp_p > 0:
            pl["take_profit"] = {
                "stop_price": float(tp_p) if as_float else str(tp_p),
                "order_type": "take_profit_market",
            }
        if sl_p is not None and sl_p > 0:
            pl["stop_loss"] = {
                "stop_price": float(sl_p) if as_float else str(sl_p),
                "order_type": "stop_market",
            }
        return _send_coindcx_signed_request("POST", "https://api.coindcx.com/exchange/v1/derivatives/futures/positions/create_tpsl", pl)

    # Step 2: Create new TP/SL triggers (try string stop_price, then numeric float fallback, then individual fallback)
    res, err = _call_create_tpsl(tp_val, sl_val, as_float=False)
    if (res is None or res.status_code != 200) and (tp_val or sl_val):
        res2, err2 = _call_create_tpsl(tp_val, sl_val, as_float=True)
        if res2 is not None and res2.status_code == 200:
            res, err = res2, err2

    if res is not None and res.status_code == 200:
        _invalidate_active_positions_cache()
        return True, f"Position TP ({tp_val}) & SL ({sl_val}) set on CoinDCX!"

    # If combined TP+SL failed because one side violated mark price or already existed, set TP and SL individually
    if tp_val or sl_val:
        tp_ok = False
        sl_ok = False
        if tp_val:
            r_tp, _ = _call_create_tpsl(tp_val, None, as_float=False)
            if r_tp is None or r_tp.status_code != 200:
                r_tp, _ = _call_create_tpsl(tp_val, None, as_float=True)
            tp_ok = bool(r_tp is not None and r_tp.status_code == 200)
        if sl_val:
            r_sl, err_sl = _call_create_tpsl(None, sl_val, as_float=False)
            if r_sl is None or r_sl.status_code != 200:
                r_sl, err_sl = _call_create_tpsl(None, sl_val, as_float=True)
            if r_sl is None or r_sl.status_code != 200:
                time.sleep(0.25)
                r_sl, err_sl = _call_create_tpsl(None, sl_val, as_float=False)
            sl_ok = bool(r_sl is not None and r_sl.status_code == 200)
            if not sl_ok and r_sl is not None:
                res, err = r_sl, err_sl
        if (tp_ok if tp_val else True) and (sl_ok if sl_val else True):
            _invalidate_active_positions_cache()
            parts = []
            if tp_ok:
                parts.append(f"TP={tp_val}")
            if sl_ok:
                parts.append(f"SL={sl_val}")
            return True, f"Position {', '.join(parts)} attached on CoinDCX!"
        elif tp_ok or sl_ok:
            _invalidate_active_positions_cache()
            sl_err_txt = (res.text if res is not None else (err or "failed")) if (sl_val and not sl_ok) else ""
            return False, f"Partial TP/SL: TP={'OK' if tp_ok else 'FAIL'}, SL={'OK' if sl_ok else f'FAIL ({sl_err_txt})'}"

    msg = res.text if res is not None else (err or "Failed to update TP/SL on exchange")
    try:
        if res is not None:
            err_json = res.json()
            if isinstance(err_json, dict) and "message" in err_json:
                msg = err_json["message"]
    except Exception:
        pass
    return False, f"CoinDCX TP/SL Error: {msg}"


# Short-TTL cache for pair maximum leverage caps so we never request > max_leverage on CoinDCX
_PAIR_MAX_LEV_DEFAULTS = {
    "B-BTC_USDT": 20,
    "B-ETH_USDT": 20,
    "B-SOL_USDT": 5,
    "B-XRP_USDT": 10,
    "B-DOGE_USDT": 10,
}


def fetch_coindcx_raw_pair_position_record(pair: str, margin_currency: str = "INR") -> dict | None:
    """
    Fetches CoinDCX's persistent futures position record for `(pair, margin_currency)` —
    INCLUDING flat (`active_pos == 0`) records where CoinDCX stores the pair's saved leverage!
    """
    if _is_paper_only_env():
        return None
    k_now, s_now = _get_coindcx_credentials()
    if not k_now or not s_now:
        return None
    mc = str(margin_currency or "INR").upper()
    payload = {
        "page": "1",
        "size": "100",
        "margin_currency_short_name": [mc],
    }
    res, _ = _send_coindcx_signed_request(
        "POST",
        "https://api.coindcx.com/exchange/v1/derivatives/futures/positions",
        payload,
        timeout=6.0,
    )
    if res is None or res.status_code != 200:
        return None
    try:
        rows = res.json()
        if isinstance(rows, list):
            exact = next(
                (
                    r for r in rows
                    if isinstance(r, dict)
                    and str(r.get("pair") or "") == pair
                    and str(r.get("margin_currency_short_name") or mc).upper() == mc
                ),
                None,
            )
            if exact is not None:
                return exact
            return next((r for r in rows if isinstance(r, dict) and str(r.get("pair") or "") == pair), None)
    except Exception:
        pass
    return None


def sync_coindcx_pair_leverage_before_order(
    pair: str,
    desired_leverage: int,
    margin_currency: str = "INR",
) -> tuple[int, str]:
    """
    v48 Two-Step CoinDCX Pair Leverage Synchronizer:
      CoinDCX stores a persistent per-pair leverage even when `active_pos == 0` and rejects
      `POST /orders/create` (`HTTP 422: Order leverage should be same as position leverage`)
      whenever the order's `leverage` differs from that saved pair record.
      1. If an active non-zero position already exists on `pair`, returns its exact `pos_lev`
         so scale-ins/reloads match the live position 100%.
      2. If `pair` is flat (`active_pos == 0`) and saved `pos_lev != target_lev`, calls
         `POST /exchange/v1/derivatives/futures/positions/update_leverage` BEFORE `/orders/create`.
      3. If `update_leverage` is declined (e.g. resting manual order on `pair`), falls back to
         CoinDCX's saved `pos_lev` so `/orders/create` never fails while preserving coin notional & SL risk.
    """
    if _is_paper_only_env():
        return 0, "paper_only_env"
    max_cap = int(_PAIR_MAX_LEV_DEFAULTS.get(pair, 20))
    target_lev = max(1, min(max_cap, int(desired_leverage or 5)))
    k_now, s_now = _get_coindcx_credentials()
    if not k_now or not s_now:
        return target_lev, "no_live_creds"

    mc = str(margin_currency or "INR").upper()
    rec = fetch_coindcx_raw_pair_position_record(pair, margin_currency=mc)
    rec_id = ""
    rec_lev = 0
    active_qty = 0.0
    if isinstance(rec, dict):
        rec_id = str(rec.get("id") or "").strip()
        try:
            rec_lev = int(round(float(rec.get("leverage", 0) or 0)))
        except Exception:
            rec_lev = 0
        try:
            active_qty = abs(float(
                rec.get("active_pos", 0.0)
                or rec.get("quantity", 0.0)
                or rec.get("position_size", 0.0)
                or 0.0
            ))
        except Exception:
            active_qty = 0.0

    if active_qty > 0 and rec_lev >= 1:
        return rec_lev, f"matched_active_position_{rec_lev}x"
    if rec_lev == target_lev and target_lev >= 1:
        return target_lev, f"already_{target_lev}x"

    upd_url = "https://api.coindcx.com/exchange/v1/derivatives/futures/positions/update_leverage"
    candidate_payloads = []
    if rec_id:
        candidate_payloads.append({"leverage": str(target_lev), "id": rec_id})
    candidate_payloads.append({
        "leverage": str(target_lev),
        "pair": pair,
        "margin_currency_short_name": mc,
    })
    last_err = ""
    for pl in candidate_payloads:
        res_u, err_u = _send_coindcx_signed_request("POST", upd_url, pl, timeout=6.0)
        if res_u is not None and res_u.status_code == 200:
            return target_lev, f"updated_{rec_lev or 'unset'}x_to_{target_lev}x"
        if res_u is not None:
            last_err = f"HTTP {res_u.status_code}: {(res_u.text or '')[:140]}"
        elif err_u:
            last_err = str(err_u)[:140]

    if rec_lev >= 1:
        print(f"[Leverage Sync Fallback] {pair}: update_leverage({target_lev}x) declined ({last_err}); matching saved {rec_lev}x")
        return rec_lev, f"fallback_saved_{rec_lev}x"
    return target_lev, f"unverified_{target_lev}x ({last_err})"


def place_coindcx_futures_order(
    pair: str,
    side: str,
    quantity: float,
    leverage: int = 5,
    order_type: str = "market_order",
    price: float = None,
    margin_currency: str = "INR",
    tp_price: float = None,
    sl_price: float = None,
    post_only: bool = False
) -> tuple[bool, str, dict]:
    """
    Executes a real futures order directly on CoinDCX exchange via API.
    Supports market_order or limit_order, leverage multiplier, and optional auto TP/SL attachments.
    Enforces exchange quantity divisibility, minimum order value, and 2-step persistent pair leverage sync.
    """
    if _is_paper_only_env():
        return False, "Blocked on Staging/Experiment (Paper-Only Mode): Live CoinDCX order placement is disabled.", {}
    side_lower = side.lower()
    order_side = "buy" if side_lower in ["buy", "long"] else "sell"

    # Step 1: Format quantity strictly to pair's step size and precision
    formatted_qty = format_order_quantity(pair, float(quantity))
    if formatted_qty <= 0:
        return False, f"Calculated quantity ({quantity}) is too small for {pair} minimum lot size.", {
            "error_type": "LOT_SIZE_UNDERFLOW",
            "pair": pair,
            "raw_quantity": quantity
        }

    # Step 2 (v48): Two-step CoinDCX pair leverage synchronization (handles BOTH active AND flat active_pos==0 records!)
    lev_sync_note = ""
    try:
        synced_lev, lev_sync_note = sync_coindcx_pair_leverage_before_order(
            pair=pair,
            desired_leverage=int(leverage or 5),
            margin_currency=margin_currency,
        )
        if synced_lev >= 1:
            leverage = int(synced_lev)
    except Exception as e:
        print(f"[Leverage Sync Notice]: {e}")

    # Step 3: Check CoinDCX minimum order value (strictly 2,448 INR)
    usd_inr = get_coindcx_live_usdt_inr_rate()
    ref_p = format_order_price(pair, float(price)) if (price and price > 0) else 0.0
    if ref_p <= 0:
        try:
            t = fetch_live_ticker(pair)
            ref_p = float(t.get("last_price", 0.0) or 0.0)
        except Exception:
            pass

    if ref_p > 0:
        notional_inr = formatted_qty * ref_p * usd_inr
        if notional_inr < 2448.0:
            min_margin_needed = int(round(2500.0 / max(1, leverage))) + 50
            return False, (
                f"Minimum order value on CoinDCX is ₹2,448 INR (current: ₹{notional_inr:,.0f}). "
                f"Please increase trade margin to at least ₹{min_margin_needed:,} or increase leverage."
            ), {
                "error_type": "MIN_ORDER_VALUE_NOT_MET",
                "notional_inr": notional_inr,
                "min_required_inr": 2448.0,
                "formatted_qty": formatted_qty,
                "ref_price": ref_p
            }

    def _build_order_payload(lev_val: int) -> dict:
        pl_o = {
            "side": order_side,
            "pair": pair,
            "order_type": order_type,
            "total_quantity": formatted_qty,
            "leverage": int(lev_val),
            "margin_currency_short_name": margin_currency.upper(),
            "notification": "email_notification",
        }
        if order_type == "limit_order":
            pl_o["price"] = format_order_price(pair, float(price))
            pl_o["time_in_force"] = "good_till_cancel"
            pl_o["hidden"] = False
            pl_o["post_only"] = bool(post_only)
        return pl_o

    if order_type == "limit_order" and (price is None or price <= 0):
        return False, "Limit order requires a valid price", {}

    order_payload = _build_order_payload(int(leverage))
    body = {
        "timestamp": int(round(time.time() * 1000)),
        "order": order_payload
    }

    create_url = "https://api.coindcx.com/exchange/v1/derivatives/futures/orders/create"
    res, err = _send_coindcx_signed_request("POST", create_url, body, timeout=8.0)

    # In-flight 400/422 leverage-mismatch auto-recovery: read exact saved pair leverage from CoinDCX & retry once!
    if res is not None and res.status_code in (400, 422) and "leverage" in (res.text or "").lower():
        rec_retry = fetch_coindcx_raw_pair_position_record(pair, margin_currency=margin_currency)
        saved_lev = int(round(float((rec_retry or {}).get("leverage", 0) or 0))) if isinstance(rec_retry, dict) else 0
        if saved_lev >= 1 and saved_lev != int(leverage):
            leverage = saved_lev
            lev_sync_note = f"retry_matched_saved_{saved_lev}x"
            order_payload = _build_order_payload(saved_lev)
            body = {"timestamp": int(round(time.time() * 1000)), "order": order_payload}
            res, err = _send_coindcx_signed_request("POST", create_url, body, timeout=8.0)

    if res is None:
        return False, f"Connection error: {err or 'Failed to reach CoinDCX server'}", {
            "error_type": "CONNECTION_ERROR",
            "details": err,
            "body": body
        }

    if res.status_code == 200:
        _invalidate_active_positions_cache()
        data = res.json()
        order_info = data[0] if (isinstance(data, list) and len(data) > 0) else (data if isinstance(data, dict) else {})
        order_id = order_info.get("id", "CONFIRMED")

        tpsl_attached = False
        tpsl_msg = ""
        # If TP or SL specified, poll fresh active positions (bypassing cache!) and attach TP/SL
        if tp_price or sl_price:
            for wait_s in (0.6, 1.0, 1.4):
                time.sleep(wait_s)
                try:
                    positions = fetch_coindcx_active_positions(force_refresh=True)
                    matched_pos = next((p for p in positions if p["pair"] == pair), None)
                    if matched_pos and matched_pos.get("id"):
                        tpsl_attached, tpsl_msg = update_coindcx_position_tpsl(
                            matched_pos["id"], tp_price=tp_price, sl_price=sl_price, pair=pair
                        )
                        if tpsl_attached:
                            break
                except Exception as e:
                    print(f"[Auto TP/SL Notice]: {e}")

        tpsl_suffix = f" | {tpsl_msg}" if tpsl_msg else ""
        return True, f"Successfully placed {order_side.upper()} order for {formatted_qty} {pair} on CoinDCX! (Order ID: {order_id}){tpsl_suffix}", {
            "order_id": order_id,
            "leverage_used": int(leverage),
            "leverage_sync": lev_sync_note,
            "tpsl_attached": tpsl_attached,
            "tpsl_message": tpsl_msg,
            "raw_response": data,
            "request_payload": order_payload
        }
    else:
        err_msg = res.text
        raw_json = {}
        try:
            raw_json = res.json()
            if isinstance(raw_json, dict) and "message" in raw_json:
                err_msg = raw_json["message"]
        except Exception:
            pass
        return False, f"CoinDCX API Error ({res.status_code}): {err_msg}", {
            "status_code": res.status_code,
            "error_message": err_msg,
            "leverage_sync": lev_sync_note,
            "raw_response": raw_json or res.text,
            "request_payload": order_payload
        }


def run_live_order_canary_test(
    preferred_pair: str = "B-XRP_USDT",
    target_leverage: int = 4,
    commit_sha: str = "",
) -> dict:
    """
    v48 Safe Live Order Execution & Leverage-Sync Canary:
      1. Selects an idle pair with 0 open CoinDCX positions, 0 resting open orders, and 0 active trade locks.
      2. Exercises `sync_coindcx_pair_leverage_before_order` (`POST /positions/update_leverage` -> `4x`)
         + `place_coindcx_futures_order` using MINIMAL CoinDCX margin (`~₹2,580` notional = `~₹645` margin @ `4x`)
         at a far-out-of-market passive BUY limit price **-35% below live market price** (guaranteed non-executable).
      3. Immediately cancels the resting order inside `finally:` and verifies via `fetch_coindcx_open_orders`
         that `order_id` is 100% removed from CoinDCX's open order book.
    """
    t0 = time.time()
    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    sha_now = str(commit_sha or get_git_commit_sha(short=True) or "").strip()
    out = {
        "ok": False,
        "skipped": False,
        "ts": round(t0, 2),
        "ts_ist": now_ist,
        "commit_sha": sha_now,
        "daemon_version": int(_REQUIRED_DAEMON_VERSION),
        "pair": "",
        "side": "BUY",
        "price": 0.0,
        "live_price": 0.0,
        "discount_pct": 0.0,
        "quantity": 0.0,
        "leverage": int(target_leverage or 4),
        "leverage_sync": "",
        "notional_inr": 0.0,
        "margin_inr": 0.0,
        "order_id": "",
        "cancel_verified": False,
        "elapsed_ms": 0,
        "error": "",
    }
    if _is_paper_only_env():
        out["skipped"] = True
        out["error"] = "Skipped on Staging/Experiment (Paper-Only Mode)."
        return out
    k_now, s_now = _get_coindcx_credentials()
    if not k_now or not s_now:
        out["error"] = "CoinDCX API credentials not configured."
        return out

    live_pos = _fetch_coindcx_active_positions_sync(return_none_on_error=True)
    if live_pos is None:
        out["error"] = "Could not verify live CoinDCX positions before canary."
        return out
    wallet = fetch_coindcx_futures_balance(force_refresh=True) or {}
    avail_inr = float(wallet.get("available_inr", 0.0) or 0.0)
    pre_locked_inr = float(wallet.get("locked_inr", 0.0) or 0.0)
    open_ords = fetch_coindcx_open_orders(return_none_on_error=True)
    if open_ords is None:
        if wallet.get("is_live_api") and len(live_pos) == 0 and pre_locked_inr <= 1.0:
            # Zero locked margin + zero positions mathematically proves 0 resting orders locking margin!
            open_ords = []
        else:
            oo_detail = str(_PERSIST.get("last_open_orders_error") or "").strip()
            out["error"] = f"Could not verify live CoinDCX open orders before canary ({oo_detail})." if oo_detail else "Could not verify live CoinDCX open orders before canary."
            return out

    busy_pairs = {str(p.get("pair")) for p in live_pos if isinstance(p, dict) and p.get("pair")}
    busy_pairs |= {str(o.get("pair")) for o in open_ords if isinstance(o, dict) and o.get("pair")}
    busy_pairs |= {
        str((v or {}).get("pair") or str(k).split("::")[0])
        for k, v in _get_active_locks_map().items()
        if isinstance(v, dict) and bool(v.get("is_live_exchange", False))
    }

    candidates = []
    for p_c in (preferred_pair, "B-XRP_USDT", "B-DOGE_USDT", "B-ETH_USDT", "B-SOL_USDT"):
        if p_c and p_c not in candidates and p_c not in busy_pairs:
            candidates.append(p_c)
    if not candidates:
        out["skipped"] = True
        out["error"] = "All candidate coins currently have active live positions/orders; skipping canary."
        return out

    pair = candidates[0]
    out["pair"] = pair
    tk = fetch_live_ticker(pair) or {}
    live_px = float(tk.get("last_price", 0.0) or 0.0)
    if live_px <= 0:
        out["error"] = f"Live ticker unavailable for {pair}."
        return out
    u_inr = max(50.0, float(get_coindcx_live_usdt_inr_rate() or 106.0))
    max_pair_lev = int(_PAIR_MAX_LEV_DEFAULTS.get(pair, 10))
    # Use target_leverage (default 4x to verify v48 Option-2 leverage sync); step up to max_pair_lev if free margin is tight
    req_lev = max(2, min(max_pair_lev, int(target_leverage or 4)))
    if 0 < avail_inr < (2700.0 / req_lev) and max_pair_lev > req_lev:
        req_lev = max_pair_lev

    # Far-away passive BUY limit price: 35% below current market (strictly within CoinDCX min_price/multiplier_down collar, 0% fill risk)
    canary_px = format_order_price(pair, live_px * 0.65)
    if canary_px <= 0 or canary_px >= live_px * 0.80:
        out["error"] = f"Invalid canary limit price ${canary_px} vs live ${live_px}."
        return out

    spec = get_pair_lot_spec(pair)
    step_q = float(spec.get("step_size", 0.1) or 0.1)
    raw_q = (2580.0 / u_inr) / canary_px
    canary_qty = format_order_quantity(pair, raw_q)
    while (canary_qty * canary_px * u_inr) < 2520.0:
        canary_qty = format_order_quantity(pair, canary_qty + step_q)

    notional_inr = canary_qty * canary_px * u_inr
    est_margin_inr = notional_inr / max(1, req_lev)
    if avail_inr > 0 and avail_inr < est_margin_inr * 1.05:
        out["skipped"] = True
        out["error"] = f"Available free margin ₹{avail_inr:,.0f} < minimal canary margin ₹{est_margin_inr:,.0f}."
        return out

    out.update({
        "live_price": live_px,
        "price": canary_px,
        "discount_pct": round((1.0 - canary_px / live_px) * 100.0, 1),
        "quantity": canary_qty,
        "notional_inr": round(notional_inr, 2),
    })

    oid = ""
    ok_place = False
    try:
        ok_place, msg_place, extra_place = place_coindcx_futures_order(
            pair=pair,
            side="BUY",
            quantity=canary_qty,
            leverage=req_lev,
            order_type="limit_order",
            price=canary_px,
            margin_currency="INR",
            post_only=False,
        )
        eff_lev = int((extra_place or {}).get("leverage_used") or req_lev)
        out["leverage"] = eff_lev
        out["leverage_sync"] = str((extra_place or {}).get("leverage_sync") or "")
        out["margin_inr"] = round(notional_inr / max(1, eff_lev), 2)
        if ok_place:
            oid = str((extra_place or {}).get("order_id") or "").strip()
            out["order_id"] = oid
        else:
            out["error"] = str(msg_place)[:260]
    finally:
        if ok_place or oid:
            canc_http_ok = False
            for _attempt in range(3):
                if oid and oid != "CONFIRMED":
                    if cancel_coindcx_open_entry_orders(pair, order_id=oid) > 0:
                        canc_http_ok = True
                else:
                    # Fallback if CoinDCX returned no id string: cancel only our exact canary price order
                    cur_oo = fetch_coindcx_open_orders(return_none_on_error=True) or []
                    for _o in cur_oo:
                        if (
                            str(_o.get("pair")) == pair
                            and str(_o.get("side", "")).lower() == "buy"
                            and abs(float(_o.get("price", 0.0) or 0.0) - canary_px) <= max(1e-6, canary_px * 0.002)
                            and _o.get("id")
                        ):
                            if cancel_coindcx_open_entry_orders(pair, order_id=str(_o["id"])) > 0:
                                canc_http_ok = True
                rem_oo = fetch_coindcx_open_orders(return_none_on_error=True)
                if isinstance(rem_oo, list):
                    still_there = any(
                        (oid and oid != "CONFIRMED" and str(o.get("id")) == oid)
                        or (
                            str(o.get("pair")) == pair
                            and str(o.get("side", "")).lower() == "buy"
                            and abs(float(o.get("price", 0.0) or 0.0) - canary_px) <= max(1e-6, canary_px * 0.002)
                        )
                        for o in rem_oo
                    )
                    if not still_there:
                        out["cancel_verified"] = True
                        break
                elif canc_http_ok:
                    # Verify via fresh live wallet locked_inr returning to pre_locked_inr baseline
                    w_after = fetch_coindcx_futures_balance(force_refresh=True) or {}
                    if w_after.get("is_live_api") and float(w_after.get("locked_inr", 999999.0) or 0.0) <= (pre_locked_inr + 2.0):
                        out["cancel_verified"] = True
                        break
                time.sleep(0.35)
            if not out["cancel_verified"] and not out["error"]:
                out["error"] = f"Canary order {oid} cancel verification still pending!"

    out["ok"] = bool(ok_place and out["cancel_verified"])
    out["elapsed_ms"] = int(round((time.time() - t0) * 1000))
    _PERSIST["last_live_canary"] = dict(out)
    return out

def get_current_session_info(dt: datetime = None) -> dict:
    """
    Identifies the institutional market session based on Indian Standard Time (IST):
    - 🌅 Asia Open: 07:00 - 08:30 IST (Center 07:30 IST)
    - 🏛️ London Open: 13:00 - 14:30 IST (Center 13:30 IST)
    - ⚡ New York Open: 18:45 - 20:15 IST (Center 19:15 IST)
    - 🌐 24/7 Intraday Monitor: Continuous Zone Watcher
    """
    now = dt or datetime.now(IST)
    minute_of_day = now.hour * 60 + now.minute

    # 07:00 - 08:30 IST (420 to 510 mins)
    if 420 <= minute_of_day <= 510:
        return {
            "session_id": "ASIA",
            "name": "Asia / Tokyo Open",
            "emoji": "🌅",
            "window": "07:00 - 08:30 IST",
            "peak": "07:30 AM IST",
            "is_prime": True,
            "badge_color": "#d97706",
            "description": "Asian Institutional Open (Tokyo, Hong Kong, Singapore desks)"
        }
    # 13:00 - 14:30 IST (780 to 870 mins)
    elif 780 <= minute_of_day <= 870:
        return {
            "session_id": "LONDON",
            "name": "London / Europe Open",
            "emoji": "🏛️",
            "window": "13:00 - 14:30 IST",
            "peak": "01:30 PM IST",
            "is_prime": True,
            "badge_color": "#0284c7",
            "description": "London Institutional Open (Highest European Forex & Crypto Volatility)"
        }
    # 18:45 - 20:15 IST (1125 to 1215 mins)
    elif 1125 <= minute_of_day <= 1215:
        return {
            "session_id": "NEW_YORK",
            "name": "New York / US Open",
            "emoji": "⚡",
            "window": "18:45 - 20:15 IST",
            "peak": "07:15 PM IST",
            "is_prime": True,
            "badge_color": "#7c3aed",
            "description": "Wall Street Open (US Equities, CME Futures & Institutional ETF flow)"
        }
    else:
        return {
            "session_id": "INTRADAY",
            "name": "24/7 Intraday Monitor",
            "emoji": "🌐",
            "window": "Continuous Active",
            "peak": "Real-Time",
            "is_prime": False,
            "badge_color": "#475569",
            "description": "Continuous 24/7 Box Level & Liquidity Pool Monitor"
        }

def calculate_trade_costs_and_safe_tp(direction="BUY", entry_price=0.0, margin_inr=100000, leverage=5, usd_inr=85.0):
    """
    Calculates exact round-trip trade execution fees, slippage buffer, total trade cost,
    minimum breakeven price move, and capital-preserving Safe Take-Profit thresholds
    to protect against capital decay.
    """
    if entry_price <= 0:
        return {}

    notional_inr = margin_inr * leverage
    notional_usd = notional_inr / usd_inr
    crypto_qty = notional_usd / entry_price

    # CoinDCX Futures Fee Structure:
    # Standard Taker: 0.05% (0.0005) on Entry, 0.05% on Exit -> 0.10% Base Round Trip
    taker_fee_rate = 0.0005
    entry_fee_inr = round(notional_inr * taker_fee_rate, 2)
    exit_fee_inr = round(notional_inr * taker_fee_rate, 2)
    round_trip_base_fee_inr = round(entry_fee_inr + exit_fee_inr, 2)
    round_trip_base_fee_usd = round(round_trip_base_fee_inr / usd_inr, 2)

    # Mandatory Indian GST (18%) on Exchange Brokerage/Trading Fees
    gst_rate = 0.18
    entry_gst_inr = round(entry_fee_inr * gst_rate, 2)
    exit_gst_inr = round(exit_fee_inr * gst_rate, 2)
    total_gst_inr = round(entry_gst_inr + exit_gst_inr, 2)
    total_gst_usd = round(total_gst_inr / usd_inr, 2)

    # Total Exchange Cost (Base Fees + 18% GST)
    round_trip_fee_inr = round(round_trip_base_fee_inr + total_gst_inr, 2)
    round_trip_fee_usd = round(round_trip_fee_inr / usd_inr, 2)

    # Slippage / Spread Safety Buffer (0.02% of notional)
    slippage_buffer_inr = round(notional_inr * 0.0002, 2)
    slippage_buffer_usd = round(slippage_buffer_inr / usd_inr, 2)

    # Overall Estimated Trade Cost (Base Fees + 18% GST + Slippage)
    total_cost_inr = round(round_trip_fee_inr + slippage_buffer_inr, 2)
    total_cost_usd = round(total_cost_inr / usd_inr, 2)

    # Minimum Price Move required just to cover all fees, GST, and friction
    min_move_pct = (total_cost_inr / notional_inr) * 100.0
    price_delta_usd = entry_price * (min_move_pct / 100.0)

    # Exact Breakeven Price (accounting for 18% GST)
    if direction.upper() in ["BUY", "LONG"]:
        breakeven_price = round_asset_price(entry_price + price_delta_usd, entry_price)
        # Minimum Safe TP (must be at least 3x the total friction cost to avoid capital decay)
        safe_tp_price = round_asset_price(entry_price + (3.0 * price_delta_usd), entry_price)
    else:
        breakeven_price = round_asset_price(entry_price - price_delta_usd, entry_price)
        safe_tp_price = round_asset_price(entry_price - (3.0 * price_delta_usd), entry_price)

    # Safe Profit at Minimum TP
    safe_profit_gross_inr = round((abs(safe_tp_price - entry_price) * crypto_qty) * usd_inr, 2)
    safe_profit_net_inr = round(safe_profit_gross_inr - total_cost_inr, 2)
    min_safe_roe = round((safe_profit_gross_inr / margin_inr) * 100.0, 2)

    return {
        "direction": direction,
        "entry_price": entry_price,
        "notional_inr": notional_inr,
        "notional_usd": round(notional_usd, 2),
        "crypto_qty": round(crypto_qty, 4),
        "entry_fee_inr": entry_fee_inr,
        "exit_fee_inr": exit_fee_inr,
        "round_trip_base_fee_inr": round_trip_base_fee_inr,
        "round_trip_base_fee_usd": round_trip_base_fee_usd,
        "entry_gst_inr": entry_gst_inr,
        "exit_gst_inr": exit_gst_inr,
        "total_gst_inr": total_gst_inr,
        "total_gst_usd": total_gst_usd,
        "round_trip_fee_inr": round_trip_fee_inr,
        "round_trip_fee_usd": round_trip_fee_usd,
        "slippage_buffer_inr": slippage_buffer_inr,
        "total_cost_inr": total_cost_inr,
        "total_cost_usd": total_cost_usd,
        "cost_pct_of_margin": round((total_cost_inr / margin_inr) * 100.0, 2),
        "min_breakeven_move_pct": round(min_move_pct, 3),
        "breakeven_price": breakeven_price,
        "safe_tp_price": safe_tp_price,
        "safe_profit_net_inr": safe_profit_net_inr,
        "min_safe_roe": min_safe_roe
    }

_CANDLE_FETCH_CACHE = _PERSIST.setdefault("candle_fetch_cache", {})
_CANDLE_FETCH_LOCKS = _PERSIST.setdefault("candle_fetch_locks", {})
_CANDLE_FETCH_LOCKS_GUARD = _PERSIST.setdefault("candle_fetch_locks_guard", _threading.Lock())
_CANDLE_CACHE_TTL_SEC = {
    "1m": 5.0, "5m": 10.0, "15m": 15.0, "30m": 20.0,
    "1h": 30.0, "2h": 45.0, "4h": 60.0, "6h": 60.0, "12h": 60.0, "1d": 60.0,
}


def fetch_coindcx_candles(pair="B-ETH_USDT", interval="15m", limit=100, sync_live_price=True):
    """
    Fetches historical candlestick data for any timeframe (1m, 5m, 15m, 30m, 1h, 2h, 4h, 1d)
    from CoinDCX Futures Candlesticks API (`pcode=f`), CoinDCX Public Candles API, and
    Binance Vision / Binance public APIs. Guarantees ascending order and syncs with live price.
    Raw candles are shared per (pair, interval) for a short TTL with single-flight fetching, so
    Chart, Levels, Bias, Strategy plans and the daemon reuse one download instead of re-fetching.
    """
    intv = str(interval).lower().strip()
    lim = max(10, int(limit or 100))
    cache_key = f"{pair}|{intv}"
    ttl = _CANDLE_CACHE_TTL_SEC.get(intv, 15.0)
    with _CANDLE_FETCH_LOCKS_GUARD:
        key_lock = _CANDLE_FETCH_LOCKS.setdefault(cache_key, _threading.Lock())
    with key_lock:
        hit = _CANDLE_FETCH_CACHE.get(cache_key)
        if hit and (time.time() - hit["ts"]) < ttl and hit["limit"] >= lim:
            df = hit["df"].tail(lim).reset_index(drop=True)
        else:
            df = _fetch_coindcx_candles_network(pair, intv, lim)
            if not df.empty:
                _CANDLE_FETCH_CACHE[cache_key] = {"df": df, "limit": lim, "ts": time.time()}
    df = df.copy()

    # Synchronize the active (last) candle's close with the real-time ticker
    if sync_live_price and not df.empty:
        try:
            ticker = fetch_live_ticker(pair)
            live_p = ticker.get("last_price", 0.0)
            if live_p > 0:
                last_idx = len(df) - 1
                df.at[last_idx, 'close'] = live_p
                if live_p > df.at[last_idx, 'high']:
                    df.at[last_idx, 'high'] = live_p
                if live_p < df.at[last_idx, 'low']:
                    df.at[last_idx, 'low'] = live_p
        except Exception as e:
            print(f"[Sync Live Price Notice]: {e}")

    return df


def _fetch_coindcx_candles_network(pair: str, intv: str, lim: int) -> pd.DataFrame:
    """Uncached candle download (CoinDCX Futures -> CoinDCX Public -> Binance fallbacks)."""
    df = pd.DataFrame()

    intv_minutes_map = {
        "1m": 1, "5m": 5, "15m": 15, "30m": 30,
        "1h": 60, "2h": 120, "4h": 240, "6h": 360, "12h": 720, "1d": 1440,
    }
    dcx_res_map = {
        "1m": "1", "5m": "5", "15m": "15", "30m": "30",
        "1h": "60", "2h": "120", "4h": "240", "6h": "360", "1d": "1D",
    }

    # 1. Primary: CoinDCX Native Futures Candlesticks API (supports 1m, 5m, 15m, 30m, 1h, 2h, 4h, 1d!)
    if intv in dcx_res_map:
        try:
            now_sec = int(time.time())
            mins = intv_minutes_map.get(intv, 15)
            from_sec = now_sec - int((lim + 15) * mins * 60)
            r_fut = requests.get(
                "https://public.coindcx.com/market_data/candlesticks",
                params={
                    "pair": pair,
                    "from": from_sec,
                    "to": now_sec,
                    "resolution": dcx_res_map[intv],
                    "pcode": "f",
                },
                timeout=7,
            )
            if r_fut.status_code == 200:
                payload = r_fut.json()
                data = payload.get("data", []) if isinstance(payload, dict) else []
                if isinstance(data, list) and len(data) > 0:
                    raw_df = pd.DataFrame(data)
                    if "time" in raw_df.columns:
                        raw_df = raw_df.rename(columns={"time": "timestamp"})
                    for col in ["open", "high", "low", "close", "volume"]:
                        if col in raw_df.columns:
                            raw_df[col] = pd.to_numeric(raw_df[col], errors="coerce").astype(float)
                    if "timestamp" in raw_df.columns:
                        raw_df["timestamp"] = pd.to_numeric(raw_df["timestamp"], errors="coerce")
                        if len(raw_df) > 0 and raw_df["timestamp"].iloc[0] < 1e11:
                            raw_df["timestamp"] = raw_df["timestamp"] * 1000
                        raw_df = raw_df.dropna(subset=["timestamp", "open", "high", "low", "close"])
                        df = raw_df.sort_values("timestamp").drop_duplicates(subset=["timestamp"]).tail(lim).reset_index(drop=True)
                        df = df[["timestamp", "open", "high", "low", "close", "volume"]]
        except Exception as e:
            print(f"[CoinDCX Futures Candlesticks Notice ({pair} {intv})]: {e}")

    # 2. Secondary: CoinDCX Public Market Data Candles API (supports [1m, 15m, 1h, 1d])
    if df.empty and intv in ("1m", "15m", "1h", "1d"):
        url = f"https://public.coindcx.com/market_data/candles?pair={pair}&interval={intv}&limit={lim}"
        try:
            response = requests.get(url, timeout=7)
            if response.status_code == 200:
                data = response.json()
                if isinstance(data, list) and len(data) > 0:
                    raw_df = pd.DataFrame(data)
                    if 'time' in raw_df.columns:
                        raw_df = raw_df.rename(columns={'time': 'timestamp'})
                    for col in ['open', 'high', 'low', 'close', 'volume']:
                        if col in raw_df.columns:
                            raw_df[col] = raw_df[col].astype(float)
                    if 'timestamp' in raw_df.columns:
                        raw_df['timestamp'] = pd.to_numeric(raw_df['timestamp'], errors='coerce')
                        if len(raw_df) > 0 and raw_df['timestamp'].iloc[0] < 1e11:
                            raw_df['timestamp'] = raw_df['timestamp'] * 1000
                        df = raw_df.sort_values('timestamp').reset_index(drop=True)
                        df = df[['timestamp', 'open', 'high', 'low', 'close', 'volume']]
        except Exception as e:
            print(f"[CoinDCX Candles Notice]: {e}")

    # 3. Fallback to Binance Vision (US-accessible global mirror) & Binance Public API
    if df.empty:
        clean_pair = pair.replace("B-", "").replace("I-", "").replace("_", "")
        for base_host in ("https://data-api.binance.vision", "https://api.binance.com"):
            try:
                url_binance = f"{base_host}/api/v3/klines?symbol={clean_pair}&interval={intv}&limit={lim}"
                resp_b = requests.get(url_binance, timeout=7)
                if resp_b.status_code == 200:
                    r = resp_b.json()
                    if isinstance(r, list) and len(r) > 0 and isinstance(r[0], list):
                        b_df = pd.DataFrame(r, columns=[
                            'timestamp', 'open', 'high', 'low', 'close', 'volume',
                            'close_time', 'qav', 'num_trades', 'taker_base_vol', 'taker_quote_vol', 'ignore'
                        ])
                        for col in ['open', 'high', 'low', 'close', 'volume']:
                            b_df[col] = b_df[col].astype(float)
                        b_df['timestamp'] = pd.to_numeric(b_df['timestamp'], errors='coerce')
                        df = b_df.sort_values('timestamp').reset_index(drop=True)
                        df = df[['timestamp', 'open', 'high', 'low', 'close', 'volume']]
                        break
            except Exception as e:
                print(f"[Binance Fallback Error ({base_host})]: {e}")

    return df

_HISTORICAL_CANDLES_CACHE = {}

def fetch_historical_candles_paginated(
    pair: str = "B-BTC_USDT",
    interval: str = "15m",
    duration_days: int = 365,
    progress_callback = None
) -> pd.DataFrame:
    """
    Fetches full historical candlestick data across extended durations (e.g. 1 Year on 15m = ~35,000 candles)
    using multi-batch pagination from Binance / CoinDCX public APIs.
    Maintains an in-memory cache to make repeated simulations (e.g. changing margin or leverage) instant.
    """
    clean_pair = pair.replace("B-", "").replace("I-", "").replace("_", "").upper()
    cache_key = f"{clean_pair}_{interval.lower()}_{duration_days}"
    now_ts = time.time()

    if cache_key in _HISTORICAL_CANDLES_CACHE:
        cached_entry = _HISTORICAL_CANDLES_CACHE[cache_key]
        if (now_ts - cached_entry["timestamp"]) < 1800:  # 30-minute cache TTL
            return cached_entry["df"].copy()

    intv_minutes = {
        "1m": 1,
        "5m": 5,
        "15m": 15,
        "30m": 30,
        "1h": 60,
        "2h": 120,
        "4h": 240,
        "6h": 360,
        "12h": 720,
        "1d": 1440
    }
    m = intv_minutes.get(interval.lower(), 15)
    total_candles_needed = int((duration_days * 24 * 60) / m) + 50
    # Safety cap: up to 40,000 candles
    total_candles_needed = min(total_candles_needed, 40000)

    all_candles = []
    end_time = None
    batch_size = 1000
    batches_needed = (total_candles_needed + batch_size - 1) // batch_size

    # Multi-batch fetching loop (uses US-accessible data-api.binance.vision first, then api.binance.com)
    for b_idx in range(batches_needed):
        url = f"https://data-api.binance.vision/api/v3/klines?symbol={clean_pair}&interval={interval}&limit={batch_size}"
        if end_time:
            url += f"&endTime={end_time}"

        try:
            r = requests.get(url, timeout=10)
            if r.status_code == 200:
                data = r.json()
                if not data or not isinstance(data, list):
                    break
                # Binance returns ascending: data[0] is oldest, data[-1] is newest in this batch
                all_candles.extend(data)
                # Next batch fetches candles prior to the oldest one in current batch
                end_time = data[0][0] - 1
                if progress_callback:
                    try:
                        progress_callback(b_idx + 1, batches_needed, len(all_candles))
                    except Exception:
                        pass
            else:
                break
        except Exception as e:
            print(f"[Historical Candles Notice]: {e}")
            break

        if len(all_candles) >= total_candles_needed:
            break

    if not all_candles:
        # Fallback to single fetch
        return fetch_coindcx_candles(pair=pair, interval=interval, limit=min(1000, total_candles_needed), sync_live_price=False)

    # Convert to standardized DataFrame
    b_df = pd.DataFrame(all_candles, columns=[
        'timestamp', 'open', 'high', 'low', 'close', 'volume',
        'close_time', 'qav', 'num_trades', 'taker_base_vol', 'taker_quote_vol', 'ignore'
    ])
    for col in ['open', 'high', 'low', 'close', 'volume']:
        b_df[col] = b_df[col].astype(float)
    b_df['timestamp'] = pd.to_numeric(b_df['timestamp'], errors='coerce')

    df = b_df.drop_duplicates(subset=['timestamp']).sort_values('timestamp').reset_index(drop=True)
    df = df[['timestamp', 'open', 'high', 'low', 'close', 'volume']]

    _HISTORICAL_CANDLES_CACHE[cache_key] = {"df": df, "timestamp": now_ts}
    return df

def compute_box_swing_levels(df_completed: pd.DataFrame) -> dict:
    """
    Single source of truth for Box RH / RL / SH / SL used by BOTH live trading (calculate_daily_box_levels)
    and backtesting (BoxTheorySweep.prepare_backtest), so both always produce identical levels.

    `df_completed` = completed daily candles in ascending order whose LAST row is the previous day (RH/RL day).
    Only the last 30 completed candles are used.
      - SH = nearest prior high at least 0.8% above RH, if within 3.5% of RH; otherwise RH + 1.5%.
      - SL = nearest prior low at least 0.8% below RL, if within 3.5% of RL; otherwise RL - 1.5%.
    """
    dfc = df_completed.tail(30)
    prev_day = dfc.iloc[-1]
    rh = float(prev_day["high"])
    rl = float(prev_day["low"])
    df_hist = dfc.iloc[:-1]

    up_days = dfc[dfc["close"] >= dfc["open"]]
    down_days = dfc[dfc["close"] < dfc["open"]]
    avg_daily_rise = float((up_days["close"] - up_days["open"]).mean()) if len(up_days) > 0 else (rh - rl) * 0.25
    avg_daily_drop = float((down_days["open"] - down_days["close"]).mean()) if len(down_days) > 0 else (rh - rl) * 0.25
    if not avg_daily_rise or avg_daily_rise <= 0 or avg_daily_rise != avg_daily_rise:
        avg_daily_rise = (rh - rl) * 0.25
    if not avg_daily_drop or avg_daily_drop <= 0 or avg_daily_drop != avg_daily_drop:
        avg_daily_drop = (rh - rl) * 0.25

    # Formula B (selected for both live & backtest):
    #   SH = nearest prior high >= RH * 1.008, if it is <= RH * 1.035; otherwise RH * 1.015
    #   SL = nearest prior low  <= RL * 0.992, if it is >= RL * 0.965; otherwise RL * 0.985
    # (avg_daily_rise / avg_daily_drop above are kept for UI display only)
    sh_candidates = [float(h) for h in df_hist["high"].tolist() if float(h) >= rh * 1.008]
    if sh_candidates and min(sh_candidates) <= rh * 1.035:
        sh = min(sh_candidates)
    else:
        sh = rh * 1.015

    sl_candidates = [float(l) for l in df_hist["low"].tolist() if float(l) <= rl * 0.992]
    if sl_candidates and max(sl_candidates) >= rl * 0.965:
        sl = max(sl_candidates)
    else:
        sl = rl * 0.985

    # Next sweep/rejection level within the same 30-day completed-daily window strictly beyond SH / SL
    # (used as the SINGLE 100% Take Profit target when the Box breaks on two closed 30m candles beyond SH / SL).
    highs_30 = [float(h) for h in df_hist["high"].tolist()]
    lows_30 = [float(l) for l in df_hist["low"].tolist()]
    box_h_ref = max(rh - rl, rh * 0.015)

    pivot_highs_above = [
        highs_30[i] for i in range(len(highs_30))
        if highs_30[i] > sh * 1.001
        and (i == 0 or highs_30[i] >= highs_30[i - 1])
        and (i == len(highs_30) - 1 or highs_30[i] >= highs_30[i + 1])
    ]
    all_highs_above = [h for h in highs_30 if h > sh * 1.001]
    if pivot_highs_above:
        next_sh_30d = min(pivot_highs_above)
    elif all_highs_above:
        next_sh_30d = min(all_highs_above)
    else:
        next_sh_30d = sh + box_h_ref

    pivot_lows_below = [
        lows_30[i] for i in range(len(lows_30))
        if lows_30[i] < sl * 0.999
        and (i == 0 or lows_30[i] <= lows_30[i - 1])
        and (i == len(lows_30) - 1 or lows_30[i] <= lows_30[i + 1])
    ]
    all_lows_below = [l for l in lows_30 if l < sl * 0.999]
    if pivot_lows_below:
        next_sl_30d = max(pivot_lows_below)
    elif all_lows_below:
        next_sl_30d = max(all_lows_below)
    else:
        next_sl_30d = max(sl * 0.50, sl - box_h_ref)

    return {
        "RH": rh, "RL": rl, "SH": sh, "SL": sl,
        "NEXT_SH_30D": next_sh_30d, "NEXT_SL_30D": next_sl_30d,
        "avg_daily_rise": avg_daily_rise, "avg_daily_drop": avg_daily_drop,
    }


def calculate_daily_box_levels(pair="B-ETH_USDT"):
    """
    Calculates Previous Day High (RH), Low (RL), Swing High (SH), Swing Low (SL),
    Equilibrium Midpoint (MID), and Daily 50 EMA & 200 EMA Trend Bias.
    Strictly caps SH/SL lookback to 30 completed daily candles, while using 1000 daily candles
    so the 200-day EMA matches TradingView / CoinDCX exactly.
    """
    df_daily = fetch_coindcx_candles(pair=pair, interval="1d", limit=1000, sync_live_price=False)
    if df_daily.empty or len(df_daily) < 2:
        return None

    df_all_completed = df_daily.iloc[:-1].reset_index(drop=True)
    if df_all_completed.empty:
        return None

    # Lock Daily 50 EMA, 200 EMA, and Trend Bias to the previous completed daily candle close
    # so Daily Bias stays fixed for the entire 24h day (matching prepare_backtest() and never flickering intrabar)
    ema50_val = float(df_all_completed['close'].ewm(span=50, adjust=False).mean().iloc[-1])
    ema200_val = float(df_all_completed['close'].ewm(span=200, adjust=False).mean().iloc[-1])

    # Limit search strictly to maximum 30 completed daily candles (never go beyond 30 days)
    df_completed = df_all_completed.tail(30)
    prev_day = df_completed.iloc[-1]
    rh = float(prev_day['high'])
    rl = float(prev_day['low'])
    daily_close = float(prev_day['close'])
    mid = (rh + rl) / 2.0

    if daily_close < ema50_val and daily_close < ema200_val:
        trend_bias = "BEARISH"
    elif daily_close > ema50_val and daily_close > ema200_val:
        trend_bias = "BULLISH"
    else:
        trend_bias = "NEUTRAL"

    # Shared SH/SL formula (identical in live and backtest — see compute_box_swing_levels)
    swing = compute_box_swing_levels(df_completed)
    sh, sl = swing["SH"], swing["SL"]
    next_sh_30d = float(swing.get("NEXT_SH_30D", sh * 1.015) or (sh * 1.015))
    next_sl_30d = float(swing.get("NEXT_SL_30D", sl * 0.985) or (sl * 0.985))
    avg_daily_rise, avg_daily_drop = swing["avg_daily_rise"], swing["avg_daily_drop"]

    # Causal 1D ATR(14), 1D ADX(14), & EMA50 overextension (`(daily_close - EMA50) / ATR14_1D`) on completed 1D bars
    _atr_1d_val = 0.0
    _ext_1d_atr = 0.0
    _adx_1d_val = 0.0
    try:
        _adx_win = df_all_completed.tail(120)
        _h1d = _adx_win["high"].astype(float)
        _l1d = _adx_win["low"].astype(float)
        _c1d = _adx_win["close"].astype(float)
        _pc1d = _c1d.shift(1).fillna(_c1d)
        _tr1d = pd.concat([(_h1d - _l1d), (_h1d - _pc1d).abs(), (_l1d - _pc1d).abs()], axis=1).max(axis=1)
        _atr_s = _tr1d.ewm(alpha=1.0 / 14.0, adjust=False).mean()
        _atr_1d_val = float(_atr_s.iloc[-1])
        if _atr_1d_val > 0:
            _ext_1d_atr = (daily_close - ema50_val) / _atr_1d_val
        if len(_adx_win) >= 15:
            _up_m = _h1d.diff().fillna(0.0)
            _dn_m = (-_l1d.diff()).fillna(0.0)
            _p_dm = _up_m.where((_up_m > _dn_m) & (_up_m > 0), 0.0)
            _m_dm = _dn_m.where((_dn_m > _up_m) & (_dn_m > 0), 0.0)
            _p_di = 100.0 * _p_dm.ewm(alpha=1.0 / 14.0, adjust=False).mean() / _atr_s.clip(lower=1e-12)
            _m_di = 100.0 * _m_dm.ewm(alpha=1.0 / 14.0, adjust=False).mean() / _atr_s.clip(lower=1e-12)
            _dx = 100.0 * (_p_di - _m_di).abs() / (_p_di + _m_di).clip(lower=1e-12)
            _adx_1d_val = float(_dx.ewm(alpha=1.0 / 14.0, adjust=False).mean().iloc[-1])
    except Exception:
        pass

    return {
        "RH": round_asset_price(rh),
        "RL": round_asset_price(rl),
        "SH": round_asset_price(sh, rh),
        "SL": round_asset_price(sl, rl),
        "NEXT_SH_30D": round_asset_price(next_sh_30d, rh),
        "NEXT_SL_30D": round_asset_price(next_sl_30d, rl),
        "MID": round_asset_price(mid, rh),
        "EMA50": round_asset_price(ema50_val, rh),
        "EMA200": round_asset_price(ema200_val, rh),
        "ATR14_1D": round_asset_price(_atr_1d_val, rh) if _atr_1d_val > 0 else 0.0,
        "ADX14_1D": round(_adx_1d_val, 1) if _adx_1d_val > 0 else 0.0,
        "EXT_1D_ATR": round(_ext_1d_atr, 2),
        "daily_close": round_asset_price(daily_close, rh),
        "trend_bias": trend_bias,
        "prev_day_date": datetime.fromtimestamp(prev_day['timestamp'] / 1000, tz=IST).strftime("%Y-%m-%d"),
        "avg_daily_rise": round(avg_daily_rise, 2),
        "avg_daily_drop": round(avg_daily_drop, 2)
    }

def _get_live_15m_ema50(pair: str, fallback_val: float = 0.0) -> float:
    """Fetches the latest closed 15m 50 EMA (200-candle warmup matching live/backtest) for Smart Hybrid TP1."""
    try:
        df15 = fetch_coindcx_candles(pair=pair, interval="15m", limit=205, sync_live_price=False)
        if df15 is not None and not df15.empty:
            now_ms = int(time.time() * 1000)
            closed = df15[df15["timestamp"] + 900000 <= now_ms]
            if closed.empty:
                closed = df15.iloc[:-1]
            if not closed.empty:
                ema_s = closed["close"].ewm(span=50, adjust=False).mean()
                return float(ema_s.iloc[-1])
    except Exception:
        pass
    return float(fallback_val or 0.0)


def _select_smart_hybrid_box_tp1(direction: str, entry: float, mid: float, ema50_15m: float, fallback_edge: float) -> tuple[float, str]:
    """
    Smart Hybrid Strategy 1 TP1 Rule:
      - Selects the NEARER of `Midpoint(Entry 1, TP2)` (`(entry + TP2) / 2`) or `15m 50 EMA`
        in the profitable direction.
      - When `Entry 1` is at the box edge (`RL` / `RH`), `(Entry 1 + TP2) / 2` equals Box `MID`.
      - When `Entry 1` is executed inside the box, `(Entry 1 + TP2) / 2` stays strictly halfway
        between `Entry 1` and `TP2` (`RH` / `RL`), and `15m 50 EMA` is only eligible if it is at least
        `max(0.8% of entry, 50% of distance to Midpoint(Entry 1, TP2))` away from `Entry 1` so TP1 is never set too near.
    """
    is_long = str(direction).upper() in ("BUY", "LONG")
    min_dist = entry * 0.0059
    if is_long:
        tp2_ref = fallback_edge if (fallback_edge > entry * 1.008) else (mid if mid > entry * 1.012 else entry * 1.024)
        tp_mid = (entry + tp2_ref) / 2.0
        mid_lbl = "MID" if (mid > 0 and abs(tp_mid - mid) / max(1e-9, entry) <= 0.002) else "Mid(Entry1,TP2)"
        min_ema_dist = max(entry * 0.008, abs(tp_mid - entry) * 0.50)

        valid_cands = []
        if tp_mid > entry and (tp_mid - entry) >= min_dist:
            valid_cands.append((tp_mid - entry, tp_mid, mid_lbl))
        if ema50_15m > entry and (ema50_15m - entry) >= max(min_dist, min_ema_dist):
            valid_cands.append((ema50_15m - entry, ema50_15m, "15m 50 EMA"))

        if valid_cands:
            _, struct_tp1, lbl = min(valid_cands, key=lambda c: c[0])
        elif tp_mid > entry:
            struct_tp1, lbl = tp_mid, mid_lbl
        elif fallback_edge > entry and (fallback_edge - entry) >= min_dist:
            struct_tp1, lbl = (entry + fallback_edge) / 2.0, mid_lbl
        else:
            struct_tp1, lbl = entry * 1.012, mid_lbl
        tp1_dist = max(min(abs(struct_tp1 - entry), entry * 0.02), entry * 0.006)
        return entry + tp1_dist, lbl
    else:
        tp2_ref = fallback_edge if (0 < fallback_edge < entry * 0.992) else (mid if 0 < mid < entry * 0.988 else entry * 0.976)
        tp_mid = (entry + tp2_ref) / 2.0
        mid_lbl = "MID" if (mid > 0 and abs(tp_mid - mid) / max(1e-9, entry) <= 0.002) else "Mid(Entry1,TP2)"
        min_ema_dist = max(entry * 0.008, abs(entry - tp_mid) * 0.50)

        valid_cands = []
        if 0 < tp_mid < entry and (entry - tp_mid) >= min_dist:
            valid_cands.append((entry - tp_mid, tp_mid, mid_lbl))
        if 0 < ema50_15m < entry and (entry - ema50_15m) >= max(min_dist, min_ema_dist):
            valid_cands.append((entry - ema50_15m, ema50_15m, "15m 50 EMA"))

        if valid_cands:
            _, struct_tp1, lbl = min(valid_cands, key=lambda c: c[0])
        elif 0 < tp_mid < entry:
            struct_tp1, lbl = tp_mid, mid_lbl
        elif 0 < fallback_edge < entry and (entry - fallback_edge) >= min_dist:
            struct_tp1, lbl = (entry + fallback_edge) / 2.0, mid_lbl
        else:
            struct_tp1, lbl = entry * 0.988, mid_lbl
        tp1_dist = max(min(abs(entry - struct_tp1), entry * 0.02), entry * 0.006)
        return entry - tp1_dist, lbl


def calculate_trade_setup_details(direction="BUY", levels=None, live_price=0.0, margin_inr=100000, leverage=5, usd_inr=85.0, pair="B-ETH_USDT"):
    """
    Calculates specific BUY (Long at Range Low / Swing Low) or SELL (Short at Range High / Swing High)
    100% Single-Slot Maker Limit + Structural Runner trade setup parameters:
      - Entry 1 (100% Slot Margin): RL / RH rejection price (Maker Limit Order; Entry 2 removed)
      - Catastrophe SL: 0.5% beyond SL / SH sweep level
      - TP1 (50% Early Book + Lock Profit SL): Nearer of MID or 15m 50 EMA (capped at 2.0% move)
      - TP2 (50% Structural Runner): Opposite Box Edge (RH / RL), with Halfway-to-TP2 SL Ratchet to TP1
    """
    if not levels:
        return None

    rh, rl = levels["RH"], levels["RL"]
    sh, sl = levels["SH"], levels["SL"]
    mid = levels["MID"]
    ema50_15m = float(levels.get("EMA50_15m") or _get_live_15m_ema50(pair, mid))

    lev = max(1, int(leverage))
    if direction.upper() in ["BUY", "LONG"]:
        dir_name = "BUY"
        entry = round_asset_price(live_price if live_price > 0 and live_price <= rl else rl, rh)
        sweep_anchor = round_asset_price(min(sl, entry * 0.992), rh)
        entry2_sweep = 0.0
        avg_entry_2x = entry
        stop_loss = round_asset_price(min(sweep_anchor * 0.995, sl * 0.995), rh)
        raw_tp1, tp1_lbl = _select_smart_hybrid_box_tp1("BUY", entry, mid, ema50_15m, rh)
        tp1 = round_asset_price(raw_tp1, rh)
        tp1_dist = abs(tp1 - entry)
        tp2_target = rh if entry < rh * 0.988 else sh
        tp2 = round_asset_price(max(tp2_target, entry + tp1_dist * 1.6), rh)
        setup_desc = (
            f"BUY (Long): 100% Single-Slot Maker Limit @ ${entry:,.2f} | SL ${stop_loss:,.2f} | "
            f"TP1 @ {tp1_lbl} (${tp1:,.2f}) -> TP2 Structural Runner to RH (${tp2:,.2f})"
        )
    else:
        dir_name = "SELL"
        entry = round_asset_price(live_price if live_price > 0 and live_price >= rh else rh, rh)
        sweep_anchor = round_asset_price(max(sh, entry * 1.008), rh)
        entry2_sweep = 0.0
        avg_entry_2x = entry
        stop_loss = round_asset_price(max(sweep_anchor * 1.005, sh * 1.005), rh)
        raw_tp1, tp1_lbl = _select_smart_hybrid_box_tp1("SELL", entry, mid, ema50_15m, rl)
        tp1 = round_asset_price(raw_tp1, rh)
        tp1_dist = abs(entry - tp1)
        tp2_target = rl if entry > rl * 1.012 else sl
        tp2 = round_asset_price(min(tp2_target, entry - tp1_dist * 1.6), rh)
        setup_desc = (
            f"SELL (Short): 100% Single-Slot Maker Limit @ ${entry:,.2f} | SL ${stop_loss:,.2f} | "
            f"TP1 @ {tp1_lbl} (${tp1:,.2f}) -> TP2 Structural Runner to RL (${tp2:,.2f})"
        )

    margin_usd = margin_inr / usd_inr
    position_usd = margin_usd * leverage
    raw_qty = position_usd / entry if entry > 0 else 0
    crypto_qty = format_order_quantity(pair, raw_qty)
    tranche_qty = crypto_qty

    risk_per_unit = abs(entry - stop_loss) if stop_loss > 0 else 0
    reward_tp1 = abs(entry - tp1)
    reward_tp2 = abs(entry - tp2)

    roe_tp1 = round((reward_tp1 / entry) * leverage * 100, 2) if entry > 0 else 0
    roe_tp2 = round((reward_tp2 / entry) * leverage * 100, 2) if entry > 0 else 0
    roe_blended = round(0.5 * roe_tp1 + 0.5 * roe_tp2, 2)
    roe_sl = round((risk_per_unit / entry) * leverage * 100, 2) if entry > 0 else 0

    profit_tp1_inr = round((reward_tp1 * crypto_qty) * usd_inr, 2)
    profit_tp2_inr = round((reward_tp2 * crypto_qty) * usd_inr, 2)
    profit_blended_inr = round(0.5 * profit_tp1_inr + 0.5 * profit_tp2_inr, 2)
    loss_sl_inr = round((risk_per_unit * crypto_qty) * usd_inr, 2)

    return {
        "direction": dir_name,
        "setup": setup_desc,
        "entry": entry,
        "entry2_sweep": entry2_sweep,
        "avg_entry_2x": avg_entry_2x,
        "tranche_qty": tranche_qty,
        "tranche_margin_inr": round(margin_inr, 2),
        "stop_loss": stop_loss,
        "tp1": tp1,
        "tp2": tp2,
        "crypto_qty": crypto_qty,
        "position_usd": round(position_usd, 2),
        "margin_inr": margin_inr,
        "leverage": leverage,
        "usd_inr": usd_inr,
        "roe_tp1": roe_tp1,
        "roe_tp2": roe_tp2,
        "roe_blended": roe_blended,
        "roe_sl": roe_sl,
        "profit_tp1_inr": profit_tp1_inr,
        "profit_tp2_inr": profit_tp2_inr,
        "profit_blended_inr": profit_blended_inr,
        "loss_sl_inr": loss_sl_inr,
        "target_roe_met": roe_tp1 >= 3.0
    }

def detect_zone_signal(levels: dict, o: float, h: float, l: float, c: float):
    """
    Classifies ONE CLOSED candle against the daily box zones (RH/SH and RL/SL),
    returning Single-Entry + Structural Runner levels (TP1 = min(2% move, MID) for 50% book, TP2 = RL/RH for 50% runner).
    """
    rh, rl, sh, sl, mid = levels["RH"], levels["RL"], levels["SH"], levels["SL"], levels["MID"]

    if (h >= rh and c < rh) or (h >= sh and c < sh):
        sweep_anc = max(sh, h, c * 1.008)
        stop_p = round(sweep_anc * 1.005, 4)
        tp1_dist = min(abs(c - mid), c * 0.02)
        if tp1_dist < c * 0.0058:
            return None
        tp1_p = round(c - tp1_dist, 4)
        tp2_p = round(min(rl if c > rl * 1.012 else sl, c - tp1_dist * 2.0), 4)
        return {"kind": "REVERSAL", "direction": "SHORT", "zone": "Sell Zone RH-SH",
                "entry2_sweep": 0.0, "stop": stop_p, "tp1": tp1_p, "tp2": tp2_p}
    if (l <= rl and c > rl) or (l <= sl and c > sl):
        sweep_anc = min(sl, l, c * 0.992)
        stop_p = round(sweep_anc * 0.995, 4)
        tp1_dist = min(abs(mid - c), c * 0.02)
        if tp1_dist < c * 0.0058:
            return None
        tp1_p = round(c + tp1_dist, 4)
        tp2_p = round(max(rh if c < rh * 0.988 else sh, c + tp1_dist * 2.0), 4)
        return {"kind": "REVERSAL", "direction": "LONG", "zone": "Buy Zone RL-SL",
                "entry2_sweep": 0.0, "stop": stop_p, "tp1": tp1_p, "tp2": tp2_p}
    return None


def compute_market_bias(pair: str = "B-ETH_USDT", live_price: float = 0.0) -> dict:
    """
    Daily 50 EMA & 200 EMA Trend Bias Filter (locked to Previous Completed Daily Candle Close):
      - BEARISH: Prev Completed Daily Close < 50 EMA AND < 200 EMA (SHORT setups only)
      - BULLISH: Prev Completed Daily Close > 50 EMA AND > 200 EMA (LONG setups only)
      - NEUTRAL / RANGE: Prev Completed Daily Close is between 50 EMA and 200 EMA (WAIT / NO TRADE)
    """
    out = {"bias": "NEUTRAL / RANGE", "score": 0, "reasons": []}
    try:
        d = fetch_coindcx_candles(pair=pair, interval="1d", limit=1000, sync_live_price=False)
        if len(d) >= 52:
            d_comp = d.iloc[:-1].reset_index(drop=True)
            ema50 = float(d_comp["close"].ewm(span=50, adjust=False).mean().iloc[-1])
            ema200 = float(d_comp["close"].ewm(span=200, adjust=False).mean().iloc[-1])
            d_close = float(d_comp["close"].iloc[-1])
            out["ema50"] = round_asset_price(ema50, d_close)
            out["ema200"] = round_asset_price(ema200, d_close)
            out["daily_close"] = round_asset_price(d_close, d_close)

            if d_close < ema50 and d_close < ema200:
                out["bias"] = "BEARISH"
                out["score"] = -2
                out["reasons"].append(f"Prev Daily Close (`${d_close:,.2f}`) < 50 EMA (`${ema50:,.2f}`) & < 200 EMA (`${ema200:,.2f}`) → SHORT setups only")
            elif d_close > ema50 and d_close > ema200:
                out["bias"] = "BULLISH"
                out["score"] = 2
                out["reasons"].append(f"Prev Daily Close (`${d_close:,.2f}`) > 50 EMA (`${ema50:,.2f}`) & > 200 EMA (`${ema200:,.2f}`) → LONG setups only")
            else:
                out["bias"] = "NEUTRAL / RANGE"
                out["score"] = 0
                out["reasons"].append(f"Prev Daily Close (`${d_close:,.2f}`) is between 50 EMA (`${ema50:,.2f}`) & 200 EMA (`${ema200:,.2f}`) → Range Mode (Both RH/SH Sell Zone & RL/SL Buy Zone Active on Confirmation)")
    except Exception as e:
        out["reasons"].append(f"Bias unavailable: {e}")
    return out


def evaluate_tri_session_signal(pair="B-ETH_USDT", levels=None, margin_inr=100000, leverage=5, usd_inr=85.0, trigger_alert: bool = False):
    """
    Evaluates 15-minute candles and real-time prices across the Three Institutional Opens:
    - 🌅 Asia Open (07:00 - 08:30 IST)
    - 🏛️ London Open (13:00 - 14:30 IST)
    - ⚡ New York / US Open (18:45 - 20:15 IST)
    - 🌐 24/7 Intraday Monitor
    Automatically triggers email notification when an institutional sweep occurs.
    """
    if not levels:
        levels = calculate_daily_box_levels(pair)
    if not levels:
        return None

    df_15m = fetch_coindcx_candles(pair=pair, interval="15m", limit=40, sync_live_price=False)
    if df_15m.empty:
        return None

    df_15m['ist_dt'] = pd.to_datetime(df_15m['timestamp'], unit='ms').dt.tz_localize('UTC').dt.tz_convert(IST)
    now_ist = datetime.now(IST)
    session = get_current_session_info(now_ist)

    # Confirmation requires a CLOSED candle: drop the still-forming 15m bar
    now_ms = int(time.time() * 1000)
    closed_df = df_15m[df_15m['timestamp'] + 900000 <= now_ms]
    eval_candle = closed_df.iloc[-1] if not closed_df.empty else df_15m.iloc[-2 if len(df_15m) > 1 else -1]
    candle_time_str = eval_candle['ist_dt'].strftime('%H:%M IST')
    candle_label = f"Last closed 15m candle ({candle_time_str}) [{session['emoji']} {session['name']}]"

    open_price = float(eval_candle['open'])
    close_price = float(eval_candle['close'])
    high_price = float(eval_candle['high'])
    low_price = float(eval_candle['low'])
    candle_ts = int(eval_candle['timestamp'])

    rh, rl = levels["RH"], levels["RL"]
    sh, sl = levels["SH"], levels["SL"]
    mid = levels["MID"]

    setup = "WAIT / NO TRADE (No zone rejection or tower confirmation on the last closed candle)"
    entry = close_price
    stop_loss = 0.0
    tp1 = mid
    tp2 = rl
    signal_type = "NEUTRAL"
    signal_kind = None
    trigger_zone = None

    zs = detect_zone_signal(levels, open_price, high_price, low_price, close_price)
    if zs:
        signal_type = zs["direction"]
        signal_kind = zs["kind"]
        trigger_zone = zs["zone"]
        stop_loss = round_asset_price(zs["stop"], rh)
        tp1 = round_asset_price(zs["tp1"], rh)
        tp2 = round_asset_price(zs["tp2"], rh)
        word = "BUY (Long)" if signal_type == "LONG" else "SELL (Short)"
        label = "Rejection Reversal" if signal_kind == "REVERSAL" else "Tower Continuation (alert-only, untested)"
        setup = f"{word}: {label} - {trigger_zone} ({session['name']})"

    margin_usd = margin_inr / usd_inr
    position_usd = margin_usd * leverage
    raw_qty = position_usd / entry if entry > 0 else 0
    crypto_qty = format_order_quantity(pair, raw_qty)

    risk_per_unit = abs(entry - stop_loss) if stop_loss > 0 else 0
    reward_tp1 = abs(entry - tp1)
    reward_tp2 = abs(entry - tp2)

    roe_tp1 = round((reward_tp1 / entry) * leverage * 100, 2) if entry > 0 else 0
    roe_tp2 = round((reward_tp2 / entry) * leverage * 100, 2) if entry > 0 else 0
    roe_sl = round((risk_per_unit / entry) * leverage * 100, 2) if entry > 0 else 0

    profit_tp1_inr = round((reward_tp1 * crypto_qty) * usd_inr, 2)
    profit_tp2_inr = round((reward_tp2 * crypto_qty) * usd_inr, 2)
    loss_sl_inr = round((risk_per_unit * crypto_qty) * usd_inr, 2)

    target_roe_met = roe_tp1 >= 5.0
    if signal_type != "NEUTRAL" and not target_roe_met:
        setup += f" [Warning: TP1 ROE ({roe_tp1}%) < 5% target]"

    # Automated Email Alert Dispatch if signal is active
    if trigger_alert and signal_type != "NEUTRAL":
        try:
            from alert_notifier import send_sweep_alert
            send_sweep_alert(
                pair=pair,
                signal_type=signal_type,
                session_name=f"{session['emoji']} {session['name']} ({session['peak']})",
                live_price=close_price,
                entry=entry,
                stop_loss=stop_loss,
                tp1=tp1,
                tp2=tp2,
                roe_tp1=roe_tp1,
                box_levels=levels
            )
        except Exception as e:
            print(f"[Alert Dispatch Notice]: {e}")

    return {
        "timestamp": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
        "candle_evaluated": candle_label,
        "session": session,
        "session_name": f"{session['emoji']} {session['name']}",
        "is_prime_session": session["is_prime"],
        "is_us_open_candle": session["session_id"] == "NEW_YORK",
        "pair": pair,
        "signal": signal_type,
        "setup": setup,
        "entry": round_asset_price(entry, rh),
        "stop_loss": stop_loss,
        "tp1": tp1,
        "tp2": tp2,
        "crypto_qty": crypto_qty,
        "position_usd": round(position_usd, 2),
        "margin_inr": margin_inr,
        "leverage": leverage,
        "roe_tp1": roe_tp1,
        "roe_tp2": roe_tp2,
        "roe_sl": roe_sl,
        "target_roe_met": target_roe_met,
        "profit_tp1_inr": profit_tp1_inr,
        "profit_tp2_inr": profit_tp2_inr,
        "loss_sl_inr": loss_sl_inr,
        "levels": levels,
        "signal_kind": signal_kind,
        "trigger_zone": trigger_zone,
        "candle_ts": candle_ts
    }

def evaluate_715_pm_signal(pair="B-ETH_USDT", levels=None, margin_inr=100000, leverage=5, usd_inr=85.0):
    """
    Backwards compatibility alias for evaluate_tri_session_signal.
    """
    return evaluate_tri_session_signal(pair, levels, margin_inr, leverage, usd_inr)

def run_strategy_backtest(
    pair: str = "B-BTC_USDT",
    duration_days: int = 30,
    interval: str = "15m",
    margin_inr: float = 50000.0,
    leverage: int = 5,
    target_mode: str = "TP1 Midpoint",
    usd_inr: float = None,
    progress_callback = None,
    strategy_id: str = "box_theory",
    wallet_inr: float = None,
    exit_mode: str = "hybrid",
    box_time_stop_bars: int = 0,
    strategy_tuning: dict | None = None,
    apply_daily_loss_lock: bool = True,
) -> dict:
    """
    Executes a real-time historical simulation of any registered strategy (see strategies.py).
    Supports two active-trade exit modes:
      - exit_mode="hybrid" (Default): Book 50% at TP1 (nearer of MID or 15m 50 EMA for Box), then manage
        the remaining 50% runner with Trailing 15m H/L SL + Strategy 3 (>=20% Daily ATR 5m candle 30% pullback
        exit OR confirmed 2-candle 5m 9 EMA cross exit) instead of fixed TP2.
      - exit_mode="strategy3_full": Manage 100% of the trade with Trailing 15m H/L SL + Strategy 3
        (>=20% Daily ATR 5m candle 30% pullback exit OR confirmed 2-candle 5m 9 EMA cross exit).
    Discipline:
      - All previous daily trade-count and 10% win-lock caps removed.
      - STOP trading for the day if 5% of total futures wallet (`wallet_inr`, default `3 * margin_inr`) is lost including fees.
    """
    import strategies as _strategies
    if strategy_tuning is not None:
        with _strategies.strategy_tuning_override(strategy_tuning):
            return run_strategy_backtest(
                pair=pair, duration_days=duration_days, interval=interval, margin_inr=margin_inr,
                leverage=leverage, target_mode=target_mode, usd_inr=usd_inr, progress_callback=progress_callback,
                strategy_id=strategy_id, wallet_inr=wallet_inr, exit_mode=exit_mode,
                box_time_stop_bars=box_time_stop_bars, apply_daily_loss_lock=apply_daily_loss_lock,
            )
    strat = _strategies.get_strategy(strategy_id)
    if strat.id in getattr(_strategies, "MTF_EMA50_STRATEGIES", ()):
        return run_mtf_ema50_single_coin_backtest(
            pair=pair,
            duration_days=duration_days,
            margin_inr=margin_inr,
            leverage=leverage,
            usd_inr=usd_inr,
            wallet_inr=wallet_inr,
            progress_callback=progress_callback,
            strategy_id=strat.id,
        )

    if not usd_inr or usd_inr <= 0:
        usd_inr = get_coindcx_live_usdt_inr_rate()

    eff_wallet_inr = float(wallet_inr) if (wallet_inr and wallet_inr > 0) else (margin_inr / TRADE_ALLOCATION_FRACTION)
    max_daily_loss_inr = eff_wallet_inr * (_strategies.DAILY_WALLET_LOSS_STOP_PCT / 100.0)

    # 1. Fetch execution candles using multi-batch pagination (with 5d pre-window buffer on 15m for 200 EMA warmup)
    fetch_days_exec = (duration_days + 5) if interval == "15m" else duration_days
    df_exec_raw = fetch_historical_candles_paginated(
        pair=pair,
        interval=interval,
        duration_days=fetch_days_exec,
        progress_callback=progress_callback
    )
    if df_exec_raw.empty or len(df_exec_raw) < 20:
        return {"error": f"Insufficient historical candle data available for {pair} on {interval}."}
    if interval == "15m":
        cutoff_ms = int(df_exec_raw["timestamp"].iloc[-1]) - int(duration_days * 86400 * 1000)
        df_sub = df_exec_raw[df_exec_raw["timestamp"] >= cutoff_ms].copy().reset_index(drop=True)
        df = df_sub if len(df_sub) >= 20 else df_exec_raw.copy().reset_index(drop=True)
        df.attrs["df_full_15m"] = df_exec_raw.copy().reset_index(drop=True)
    else:
        df = df_exec_raw

    # 2. Fetch daily candles for daily box & ATR establishment
    df_daily = fetch_historical_candles_paginated(
        pair=pair,
        interval="1d",
        duration_days=duration_days + strat.daily_warmup_days
    )
    if df_daily.empty or len(df_daily) < 5:
        return {"error": f"Insufficient daily candle data for {pair}."}

    # 3. Fetch 5m candles for Strategy 3 (5m 9 EMA confirmed cross & >=20% ATR 30% pullback exit / retest entry)
    df_5m = fetch_historical_candles_paginated(
        pair=pair,
        interval="5m",
        duration_days=duration_days + 2
    )
    sub5_by_15m_ts = {}
    if df_5m is not None and not df_5m.empty:
        df_5m = df_5m.copy().reset_index(drop=True)
        df_5m["EMA9"] = df_5m["close"].ewm(span=9, adjust=False).mean()
        for r5 in df_5m.to_dict("records"):
            bucket = (int(r5["timestamp"]) // 900000) * 900000
            sub5_by_15m_ts.setdefault(bucket, []).append(r5)
        df.attrs["df_5m"] = df_5m

    df['dt_ist'] = pd.to_datetime(df['timestamp'], unit='ms').dt.tz_localize('UTC').dt.tz_convert(IST)
    # Box / daily-context day key = UTC date (daily candles open & close at 00:00 UTC = 05:30 AM IST).
    # Keying 15m candles by IST date leaked the still-forming daily candle into 00:00-05:29 IST entries.
    df['date_str'] = pd.to_datetime(df['timestamp'], unit='ms', utc=True).dt.strftime('%Y-%m-%d')

    df_daily['dt_ist'] = pd.to_datetime(df_daily['timestamp'], unit='ms').dt.tz_localize('UTC').dt.tz_convert(IST)
    df_daily['date_str'] = pd.to_datetime(df_daily['timestamp'], unit='ms', utc=True).dt.strftime('%Y-%m-%d')

    df.attrs["pair"] = pair
    strat_ctx = strat.prepare_backtest(df, df_daily)

    df_records = df.to_dict('records')
    trades = []
    active_trade = None
    last_exit_idx = -999
    initial_capital = margin_inr
    current_equity = initial_capital
    first_candle_time = df['dt_ist'].iloc[0].strftime("%Y-%m-%d %H:%M")
    equity_curve = [{"timestamp": first_candle_time, "equity_inr": initial_capital, "pnl_inr": 0.0}]

    taker_fee_rate = 0.0005 * 1.18  # 0.05% + 18% GST (Stop Loss / Market exit)
    maker_fee_rate = 0.0002 * 1.18  # 0.02% + 18% GST (Maker Limit Entry 1 & TP1 Limit Order)
    day_trade_count = {}
    day_realized_pnl = {}
    day_locked = set()

    for idx, candle in enumerate(df_records):
        c_date = candle['date_str']
        c_time = candle['dt_ist']
        c_box_day = get_box_trading_day_str(c_time)
        c_high = float(candle['high'])
        c_low = float(candle['low'])
        c_close = float(candle['close'])
        c_open = float(candle.get('open', c_close))
        c_ts = int(candle['timestamp'])

        if not strat.backtest_has_context(candle, strat_ctx):
            continue

        daily_atr = (
            float((strat_ctx.get("boxes", {}).get(c_date) or {}).get("ATR", 0.0))
            or float((strat_ctx.get("daily", {}).get(c_date) or {}).get("atr", 0.0))
            or float(((strat_ctx.get("ctx1", {}) or {}).get("boxes", {}).get(c_date) or {}).get("ATR", 0.0))
            or 0.0
        )

        if active_trade:
            pos_dir = active_trade["direction"]
            entry_p = active_trade["entry_price"]
            entry2_p = active_trade.get("entry2_sweep", 0.0)
            sl_p = active_trade["stop_loss"]
            tp1_p = active_trade["tp1"]
            tp2_p = active_trade["tp2"]
            qty = active_trade["quantity"]
            notional_inr = active_trade["notional_inr"]
            deployed_margin_inr = active_trade["deployed_margin_inr"]

            is_s3_active = (
                "Strategy 3" in str(active_trade.get("strategy", ""))
                or strategy_id == "ema9_retest"
            )
            use_full_s3_mode = (exit_mode == "strategy3_full") or (exit_mode == "smart_hybrid" and is_s3_active)

            # Trailing 15m Candle High/Low Stop Loss is used only in Strategy 3 full-runner mode;
            # Strategy 1 & 2 use Profit-Locked SL + Halfway-to-TP2 SL Ratchet + Fixed TP2 (no early runner choke).
            if use_full_s3_mode and idx > active_trade["entry_idx"]:
                prev_15m = df_records[idx - 1]
                prev_15m_l = float(prev_15m["low"])
                prev_15m_h = float(prev_15m["high"])
                prev_15m_c = float(prev_15m["close"])
                can_trail_15m = (
                    bool(active_trade.get("tp1_hit", False))
                    and ((pos_dir == "LONG" and prev_15m_c >= tp1_p) or (pos_dir == "SHORT" and prev_15m_c <= tp1_p))
                )
                if can_trail_15m:
                    if pos_dir == "LONG" and prev_15m_l > sl_p and prev_15m_l < prev_15m_c:
                        sl_p = prev_15m_l
                        active_trade["stop_loss"] = sl_p
                    elif pos_dir == "SHORT" and prev_15m_h < sl_p and prev_15m_h > prev_15m_c:
                        sl_p = prev_15m_h
                        active_trade["stop_loss"] = sl_p

            # Step A: If Tranche 2 (at SH/SL sweep level) has not filled yet and TP1 not hit yet, check if price swept into Entry 2
            # (Note: if price sweeps all the way to sl_p, it necessarily passes through entry2_p first!)
            if not active_trade.get("entry2_filled", False) and not active_trade.get("tp1_hit", False) and entry2_p > 0:
                if (pos_dir == "LONG" and c_low <= entry2_p) or (
                    pos_dir == "SHORT" and c_high >= entry2_p
                ):
                    new_avg_entry = (entry_p + entry2_p) / 2.0
                    full_margin_usd = margin_inr / usd_inr
                    full_pos_usd = full_margin_usd * leverage
                    new_qty = format_order_quantity(pair, full_pos_usd / new_avg_entry) if new_avg_entry > 0 else qty
                    tp1_dist_new = min(abs(tp1_p - new_avg_entry), new_avg_entry * 0.02)
                    new_tp1 = (new_avg_entry + tp1_dist_new) if pos_dir == "LONG" else (new_avg_entry - tp1_dist_new)

                    active_trade["entry_price"] = new_avg_entry
                    active_trade["quantity"] = new_qty
                    active_trade["tp1"] = new_tp1
                    active_trade["entry2_filled"] = True

                    entry_p = new_avg_entry
                    tp1_p = new_tp1
                    qty = new_qty

            # EMA Cross Trend: trail SL with the previous closed 15m 200 EMA (+/- 10 ticks), only in the trade's favour
            if active_trade.get("trail_ema200") and idx - 1 > active_trade["entry_idx"] and strat_ctx.get("ema200_15m"):
                _side_t = 1 if pos_dir == "LONG" else -1
                _new_sl = _strategies.ema_cross_trail_stop(pair, _side_t, strat_ctx["ema200_15m"][idx - 1])
                _prev_close_t = float(df_records[idx - 1]["close"])
                if _side_t * (_new_sl - sl_p) > 0 and _side_t * (_prev_close_t - _new_sl) > 0:
                    sl_p = _new_sl
                    active_trade["stop_loss"] = sl_p

            exit_triggered = False
            exit_price = None
            exit_reason = None
            has_e2 = float(active_trade.get("entry2_sweep", 0.0) or 0.0) > 0
            scale_tag = " [2-Entry Averaged]" if active_trade.get("entry2_filled") else (" [Entry 1]" if has_e2 else " [Single Entry]")

            sub5_list = sub5_by_15m_ts.get((c_ts // 900000) * 900000) or [
                {"open": c_open, "high": c_high, "low": c_low, "close": c_close, "EMA9": c_close}
            ]

            for s5 in sub5_list:
                s5_open = float(s5.get("open", c_open))
                s5_high = float(s5["high"])
                s5_low = float(s5["low"])
                s5_close = float(s5["close"])
                s5_ema9 = float(s5.get("EMA9", s5_close))
                s5_range = s5_high - s5_low

                is_fixed_rr_trade = bool(
                    active_trade.get("fixed_sl_no_trail")
                    or strategy_id in getattr(_strategies, "FIXED_SL_NO_TRAIL_STRATEGIES", ("box_fixed_rr",))
                )
                is_s3_trade = (
                    "Strategy 3" in str(active_trade.get("strategy", ""))
                    or strategy_id == "ema9_retest"
                )
                is_single_tp_box = bool(active_trade.get("single_tp_only", False))
                use_full_s3_runner = (not is_fixed_rr_trade) and (not is_single_tp_box) and ((exit_mode == "strategy3_full") or (exit_mode == "smart_hybrid" and is_s3_trade))
                if is_single_tp_box:
                    if (pos_dir == "LONG" and s5_low <= sl_p) or (pos_dir == "SHORT" and s5_high >= sl_p):
                        exit_triggered = True
                        exit_price = sl_p
                        exit_reason = f"Broken-Box Trail/Pre-Shift SL{scale_tag}"
                        break
                    if (pos_dir == "LONG" and tp2_p > 0 and s5_high >= tp2_p) or (pos_dir == "SHORT" and tp2_p > 0 and s5_low <= tp2_p):
                        exit_triggered = True
                        exit_price = tp2_p
                        active_trade["tp2_hit"] = True
                        exit_reason = f"Single 30d Broken-Box TP Hit (100%){scale_tag}"
                        break
                    if bool(_strategies.get_strategy_tuning().get("box_broken_trail_be_enabled", True)):
                        _new_bsl, _bstg = _strategies.compute_broken_box_trail_sl(
                            pos_dir == "LONG",
                            entry_p,
                            float(active_trade.get("initial_stop_loss", sl_p)),
                            sl_p,
                            s5_close,
                        )
                        if _bstg > 0 and _new_bsl != sl_p:
                            sl_p = _new_bsl
                            active_trade["stop_loss"] = sl_p
                elif is_fixed_rr_trade:
                    # Strategy #1 (Box Fixed 1:3 R:R): Strict fixed structural SL (SL-first tie-break)
                    # and fixed 100% 1:3 R:R TP — ZERO breakeven trail, ZERO TP1 partial book!
                    if (pos_dir == "LONG" and s5_low <= sl_p) or (pos_dir == "SHORT" and s5_high >= sl_p):
                        exit_triggered = True
                        exit_price = sl_p
                        exit_reason = f"Fixed Structural Stop Loss (No BE Trail){scale_tag}"
                        break
                    if (pos_dir == "LONG" and tp2_p > 0 and s5_high >= tp2_p) or (pos_dir == "SHORT" and tp2_p > 0 and s5_low <= tp2_p):
                        exit_triggered = True
                        exit_price = tp2_p
                        active_trade["tp2_hit"] = True
                        exit_reason = f"Fixed 1:3 R:R Target Hit (100%){scale_tag}"
                        break
                elif use_full_s3_runner:
                    # Variant 1: 100% of trade managed by Trailing 15m SL + Strategy 3 (20% ATR 30% Pullback / Confirmed 9 EMA Cross)
                    if (pos_dir == "LONG" and s5_low <= sl_p) or (pos_dir == "SHORT" and s5_high >= sl_p):
                        exit_triggered = True
                        exit_price = sl_p
                        r_lbl = (
                            "20% ATR 30% Pullback SL"
                            if active_trade.get("atr20_pb_armed")
                            else ("Trailing 15m SL" if active_trade.get("tp1_hit") else "Catastrophe Stop Loss")
                        )
                        exit_reason = f"100% {r_lbl}{scale_tag}"
                        break

                    if not active_trade.get("tp1_hit", False):
                        if (pos_dir == "LONG" and s5_high >= tp1_p) or (pos_dir == "SHORT" and s5_low <= tp1_p):
                            active_trade["tp1_hit"] = True
                            prev_c = df_records[idx - 1] if idx > 0 else candle
                            new_sl = compute_tp1_profit_lock_sl(
                                pair, pos_dir, entry_p, tp1_p,
                                prev_candle_high=float(prev_c["high"]), prev_candle_low=float(prev_c["low"]),
                            )
                            if (pos_dir == "LONG" and new_sl > sl_p) or (pos_dir == "SHORT" and new_sl < sl_p):
                                sl_p = new_sl
                                active_trade["stop_loss"] = sl_p

                    # Strategy 3 Rule A: >=20% Daily ATR 5m candle in our favour -> exit on 30% pullback
                    if daily_atr > 0 and s5_range >= 0.20 * daily_atr:
                        if pos_dir == "LONG" and s5_close > s5_open:
                            pb_lvl = s5_high - 0.30 * s5_range
                            if (s5_high - s5_close) >= 0.30 * s5_range and s5_close > entry_p:
                                exit_triggered = True
                                exit_price = max(s5_close, pb_lvl)
                                exit_reason = f"100% Exit: 5m >=20% ATR 30% Pullback{scale_tag}"
                                break
                            if pb_lvl > sl_p:
                                sl_p = pb_lvl
                                active_trade["stop_loss"] = sl_p
                                active_trade["atr20_pb_armed"] = True
                        elif pos_dir == "SHORT" and s5_close < s5_open:
                            pb_lvl = s5_low + 0.30 * s5_range
                            if (s5_close - s5_low) >= 0.30 * s5_range and s5_close < entry_p:
                                exit_triggered = True
                                exit_price = min(s5_close, pb_lvl)
                                exit_reason = f"100% Exit: 5m >=20% ATR 30% Pullback{scale_tag}"
                                break
                            if pb_lvl < sl_p:
                                sl_p = pb_lvl
                                active_trade["stop_loss"] = sl_p
                                active_trade["atr20_pb_armed"] = True

                    # Strategy 3 Rule B: Confirmed 5m 9 EMA cross (once price has reached TP1 profit zone)
                    if active_trade.get("tp1_hit", False):
                        if pos_dir == "LONG":
                            if s5_close > s5_ema9 and s5_close >= tp1_p:
                                active_trade["ema9_armed"] = True
                                active_trade["wrong_ema9_streak"] = 0
                            elif active_trade.get("ema9_armed", False) and s5_close < s5_ema9:
                                active_trade["wrong_ema9_streak"] = int(active_trade.get("wrong_ema9_streak", 0)) + 1
                                if active_trade["wrong_ema9_streak"] >= 2:
                                    exit_triggered = True
                                    exit_price = max(s5_close, sl_p)
                                    exit_reason = f"100% Exit: Confirmed 5m 9 EMA Cross{scale_tag}"
                                    break
                        else:
                            if s5_close < s5_ema9 and s5_close <= tp1_p:
                                active_trade["ema9_armed"] = True
                                active_trade["wrong_ema9_streak"] = 0
                            elif active_trade.get("ema9_armed", False) and s5_close > s5_ema9:
                                active_trade["wrong_ema9_streak"] = int(active_trade.get("wrong_ema9_streak", 0)) + 1
                                if active_trade["wrong_ema9_streak"] >= 2:
                                    exit_triggered = True
                                    exit_price = min(s5_close, sl_p)
                                    exit_reason = f"100% Exit: Confirmed 5m 9 EMA Cross{scale_tag}"
                                    break

                else:
                    # Variant 2 (Default Structural Runner): Book 50% at TP1, lock runner SL in profit
                    # (`compute_tp1_profit_lock_sl`), ratchet SL to TP1 halfway to TP2, and hold 50% runner for TP2
                    # (5m 9 EMA Cross & 20% ATR early runner chokes removed).
                    if not active_trade.get("tp1_hit", False):
                        if (pos_dir == "LONG" and s5_low <= sl_p) or (pos_dir == "SHORT" and s5_high >= sl_p):
                            exit_triggered = True
                            exit_price = sl_p
                            exit_reason = (f"Trailing 200 EMA SL{scale_tag}" if active_trade.get("trail_ema200") else f"Catastrophe Stop Loss{scale_tag}")
                            break
                        if (pos_dir == "LONG" and s5_high >= tp1_p) or (pos_dir == "SHORT" and s5_low <= tp1_p):
                            active_trade["tp1_hit"] = True
                            prev_c = df_records[idx - 1] if idx > 0 else candle
                            new_sl = compute_tp1_profit_lock_sl(
                                pair, pos_dir, entry_p, tp1_p,
                                prev_candle_high=float(prev_c["high"]), prev_candle_low=float(prev_c["low"]),
                            )
                            sl_p = new_sl
                            active_trade["stop_loss"] = sl_p
                            if (pos_dir == "LONG" and tp2_p > 0 and s5_high >= tp2_p) or (pos_dir == "SHORT" and tp2_p > 0 and s5_low <= tp2_p):
                                exit_triggered = True
                                exit_price = 0.5 * tp1_p + 0.5 * tp2_p
                                active_trade["tp2_hit"] = True
                                exit_reason = f"TP1 (50% Booked) + 50% TP2 Target Hit{scale_tag}"
                                break
                            if tp2_p > 0:
                                half_tp2 = 0.5 * (tp1_p + tp2_p)
                                if pos_dir == "LONG" and s5_high >= half_tp2 and tp1_p > sl_p:
                                    sl_p = tp1_p
                                    active_trade["stop_loss"] = sl_p
                                    active_trade["halfway_ratcheted"] = True
                                elif pos_dir == "SHORT" and s5_low <= half_tp2 and tp1_p < sl_p:
                                    sl_p = tp1_p
                                    active_trade["stop_loss"] = sl_p
                                    active_trade["halfway_ratcheted"] = True
                            continue
                    else:
                        # TP1 (50%) already booked; managing the remaining 50% Structural Runner
                        if (pos_dir == "LONG" and s5_low <= sl_p) or (pos_dir == "SHORT" and s5_high >= sl_p):
                            exit_triggered = True
                            exit_price = 0.5 * tp1_p + 0.5 * sl_p
                            r_lbl = "Runner Halfway-Ratchet SL" if active_trade.get("halfway_ratcheted") else "Runner Profit-Locked SL"
                            exit_reason = f"TP1 (50% Booked) + 50% {r_lbl}{scale_tag}"
                            break
                        if (pos_dir == "LONG" and tp2_p > 0 and s5_high >= tp2_p) or (pos_dir == "SHORT" and tp2_p > 0 and s5_low <= tp2_p):
                            exit_triggered = True
                            exit_price = 0.5 * tp1_p + 0.5 * tp2_p
                            active_trade["tp2_hit"] = True
                            exit_reason = f"TP1 (50% Booked) + 50% TP2 Target Hit{scale_tag}"
                            break
                        if tp2_p > 0:
                            half_tp2 = 0.5 * (tp1_p + tp2_p)
                            if pos_dir == "LONG" and s5_high >= half_tp2 and tp1_p > sl_p:
                                sl_p = tp1_p
                                active_trade["stop_loss"] = sl_p
                                active_trade["halfway_ratcheted"] = True
                            elif pos_dir == "SHORT" and s5_low <= half_tp2 and tp1_p < sl_p:
                                sl_p = tp1_p
                                active_trade["stop_loss"] = sl_p
                                active_trade["halfway_ratcheted"] = True

            if (not exit_triggered) and int(box_time_stop_bars or 0) > 0:
                is_box_active = ("Box" in str(active_trade.get("strategy_tag", "")) or "box" in str(strategy_id).lower())
                if (
                    is_box_active
                    and not active_trade.get("fixed_sl_no_trail", False)
                    and not active_trade.get("tp1_hit", False)
                    and not use_full_s3_mode
                    and (idx - int(active_trade.get("entry_idx", idx))) >= int(box_time_stop_bars)
                ):
                    exit_triggered = True
                    exit_price = c_close
                    exit_reason = f"6h Stagnant Box Time-Stop{scale_tag}"

            if exit_triggered:
                if pos_dir == "LONG":
                    gross_pnl_usd = (exit_price - entry_p) * qty
                else:
                    gross_pnl_usd = (entry_p - exit_price) * qty

                gross_pnl_inr = gross_pnl_usd * usd_inr
                entry_fee_inr = notional_inr * maker_fee_rate
                exit_notional_inr = (qty * exit_price) * usd_inr
                if active_trade.get("fixed_sl_no_trail", False):
                    exit_fee_inr = exit_notional_inr * (maker_fee_rate if active_trade.get("tp2_hit") else taker_fee_rate)
                elif active_trade.get("tp1_hit", False) and not use_full_s3_mode:
                    tp1_notional_inr = (0.5 * qty * tp1_p) * usd_inr
                    exit_fee_inr = (tp1_notional_inr * maker_fee_rate) + (max(0.0, exit_notional_inr - tp1_notional_inr) * taker_fee_rate)
                else:
                    exit_fee_inr = exit_notional_inr * taker_fee_rate
                total_fees_inr = entry_fee_inr + exit_fee_inr
                net_pnl_inr = gross_pnl_inr - total_fees_inr
                roe_pct = (net_pnl_inr / deployed_margin_inr) * 100.0 if deployed_margin_inr > 0 else 0.0

                current_equity += net_pnl_inr

                entry_box_day = active_trade.get("entry_box_day", c_box_day)
                day_realized_pnl[entry_box_day] = day_realized_pnl.get(entry_box_day, 0.0) + net_pnl_inr
                if c_box_day != entry_box_day:
                    day_realized_pnl[c_box_day] = day_realized_pnl.get(c_box_day, 0.0) + net_pnl_inr

                # Daily Lock resets with the 05:30 AM IST (00:00 UTC) Box refresh, not at midnight IST
                if active_trade.get("fixed_sl_no_trail", False):
                    day_locked.add(entry_box_day)
                    day_locked.add(c_box_day)
                else:
                    if day_realized_pnl.get(entry_box_day, 0.0) <= -max_daily_loss_inr:
                        day_locked.add(entry_box_day)
                    if day_realized_pnl.get(c_box_day, 0.0) <= -max_daily_loss_inr:
                        day_locked.add(c_box_day)

                trades.append({
                    "trade_id": len(trades) + 1,
                    "entry_time": active_trade["entry_time"],
                    "exit_time": c_time.strftime("%Y-%m-%d %H:%M"),
                    "entry_ts": int(active_trade.get("entry_ts", c_ts)),
                    "pair": pair,
                    "direction": pos_dir,
                    "session": active_trade["session"],
                    "entry_price": round_asset_price(entry_p, entry_p),
                    "exit_price": round_asset_price(exit_price, entry_p),
                    "stop_loss": round_asset_price(sl_p, entry_p),
                    "initial_stop_loss": round_asset_price(active_trade.get("initial_stop_loss", sl_p), entry_p),
                    "target_tp": round_asset_price(tp1_p, entry_p),
                    "exit_reason": exit_reason,
                    "quantity": qty,
                    "gross_pnl_inr": round(gross_pnl_inr, 2),
                    "fees_inr": round(total_fees_inr, 2),
                    "net_pnl_inr": round(net_pnl_inr, 2),
                    "roe_pct": round(roe_pct, 2),
                    "is_win": net_pnl_inr > 0,
                    "duration_candles": idx - active_trade["entry_idx"],
                    "strategy": active_trade.get("strategy_tag") or strat.name,
                    "trigger": active_trade.get("reason", ""),
                    "fixed_sl_no_trail": bool(active_trade.get("fixed_sl_no_trail", False)),
                    "tp2_hit": bool(active_trade.get("tp2_hit", False)),
                })

                equity_curve.append({
                    "timestamp": c_time.strftime("%Y-%m-%d %H:%M"),
                    "equity_inr": round(current_equity, 2),
                    "pnl_inr": round(net_pnl_inr, 2)
                })

                active_trade = None
                last_exit_idx = idx

        # Daily Discipline Gate: Lock until 05:30 AM IST Box refresh (00:00 UTC)
        if apply_daily_loss_lock and c_box_day in day_locked:
            continue

        # If no active trade, ask the strategy whether this closed candle is an entry
        if not active_trade and (idx - last_exit_idx >= 1):
            entry_sig = strat.backtest_entry(idx, candle, strat_ctx, df_records)
            if entry_sig and not _strategies.in_trade_window(int(candle["timestamp"])):
                entry_sig = None
            if entry_sig:
                trade_dir = entry_sig["direction"]
                entry_p = entry_sig["entry"]
                entry2_p = float(entry_sig.get("entry2_sweep", 0.0) or 0.0)
                sl_p = entry_sig["stop"]
                tp1_p = entry_sig["tp1"]
                tp2_p = entry_sig["tp2"]

                margin_usd = margin_inr / usd_inr
                pos_usd = margin_usd * leverage
                raw_qty = pos_usd / entry_p if entry_p > 0 else 0
                qty = format_order_quantity(pair, raw_qty)
                notional_inr = margin_inr * leverage

                sess_name = _strategies.backtest_session_name(c_time)

                active_trade = {
                    "direction": trade_dir,
                    "entry_time": c_time.strftime("%Y-%m-%d %H:%M"),
                    "entry_ts": int(c_ts),
                    "entry_date": c_date,
                    "entry_box_day": c_box_day,
                    "entry_idx": idx,
                    "trail_ema200": bool(entry_sig.get("trail_ema200")),
                    "entry_price": entry_p,
                    "entry2_sweep": entry2_p,
                    "entry2_filled": False,
                    "stop_loss": sl_p,
                    "initial_stop_loss": sl_p,
                    "tp1": tp1_p,
                    "tp2": tp2_p,
                    "quantity": qty,
                    "notional_inr": notional_inr,
                    "deployed_margin_inr": margin_inr,
                    "session": sess_name,
                    "tp1_hit": False,
                    "ema9_armed": False,
                    "wrong_ema9_streak": 0,
                    "atr20_pb_armed": False,
                    "tp1_label": entry_sig.get("tp1_label", "50% Book"),
                    "tp2_label": entry_sig.get("tp2_label", "50% Runner"),
                    "reason": entry_sig.get("reason", ""),
                    "strategy_tag": entry_sig.get("strategy_tag", strat.name),
                    "fixed_sl_no_trail": bool(entry_sig.get("fixed_sl_no_trail", False) or getattr(strat, "fixed_sl_no_trail", False)),
                    "single_tp_only": bool(entry_sig.get("single_tp_only", False)),
                }
                day_trade_count[c_date] = day_trade_count.get(c_date, 0) + 1

    # Summary Statistics Calculation
    total_trades = len(trades)
    if total_trades == 0:
        return {
            "total_trades": 0,
            "win_count": 0,
            "loss_count": 0,
            "win_rate_pct": 0.0,
            "net_profit_inr": 0.0,
            "total_roi_pct": 0.0,
            "profit_factor": 0.0,
            "max_drawdown_pct": 0.0,
            "total_gross_profit": 0.0,
            "total_gross_loss": 0.0,
            "avg_win_inr": 0.0,
            "avg_loss_inr": 0.0,
            "avg_duration_candles": 0.0,
            "candle_interval": interval,
            "trades_df": pd.DataFrame(),
            "monthly_df": pd.DataFrame(),
            "session_df": pd.DataFrame(),
            "equity_curve": equity_curve,
            "pair": pair,
            "duration_days": duration_days,
            "margin_inr": margin_inr,
            "leverage": leverage,
            "total_fees_paid_inr": 0.0,
            "strategy_id": strat.id,
            "strategy_name": strat.name
        }

    wins = [t for t in trades if t["is_win"]]
    losses = [t for t in trades if not t["is_win"]]
    longs = [t for t in trades if t["direction"] == "LONG"]
    shorts = [t for t in trades if t["direction"] == "SHORT"]

    win_count = len(wins)
    loss_count = len(losses)
    win_rate = round((win_count / total_trades) * 100.0, 1)

    long_wins = [t for t in longs if t["is_win"]]
    short_wins = [t for t in shorts if t["is_win"]]
    long_win_rate = round((len(long_wins) / len(longs) * 100.0), 1) if longs else 0.0
    short_win_rate = round((len(short_wins) / len(shorts) * 100.0), 1) if shorts else 0.0

    total_gross_profit = sum(t["net_pnl_inr"] for t in wins)
    total_gross_loss = abs(sum(t["net_pnl_inr"] for t in losses))
    net_profit = round(sum(t["net_pnl_inr"] for t in trades), 2)
    total_roi = round((net_profit / initial_capital) * 100.0, 2)

    profit_factor = round(total_gross_profit / total_gross_loss, 2) if total_gross_loss > 0 else (99.0 if total_gross_profit > 0 else 0.0)

    # Max Drawdown calculation from equity curve
    equity_series = [e["equity_inr"] for e in equity_curve]
    peak = equity_series[0]
    max_dd = 0.0
    for eq in equity_series:
        if eq > peak:
            peak = eq
        dd = ((peak - eq) / peak) * 100.0 if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd

    avg_win = round(total_gross_profit / win_count, 2) if win_count > 0 else 0.0
    avg_loss = round(total_gross_loss / loss_count, 2) if loss_count > 0 else 0.0
    avg_duration_candles = round(sum(t["duration_candles"] for t in trades) / total_trades, 1)
    total_fees_paid = round(sum(t["fees_inr"] for t in trades), 2)

    trades_df = pd.DataFrame(trades)

    # Compute Monthly Breakdown with requested columns:
    # Month, Number of Trades, Margin Used, Fees Paid, Profit or Loss, Win Rate, Overall Net Profit
    monthly_rows = []
    if not trades_df.empty:
        trades_df['ym'] = pd.to_datetime(trades_df['entry_time']).dt.strftime('%Y-%m')
        cum_net_pnl = 0.0

        for ym_str in sorted(trades_df['ym'].unique()):
            m_group = trades_df[trades_df['ym'] == ym_str]
            m_dt = pd.to_datetime(ym_str + "-01")
            month_label = m_dt.strftime('%b %Y')

            m_trades = len(m_group)
            m_wins = len(m_group[m_group['is_win']])
            m_losses = m_trades - m_wins
            m_wr = round((m_wins / m_trades) * 100.0, 1) if m_trades > 0 else 0.0

            m_margin_used = m_trades * margin_inr
            m_fees = round(m_group['fees_inr'].sum(), 2)
            m_net_pnl = round(m_group['net_pnl_inr'].sum(), 2)
            cum_net_pnl = round(cum_net_pnl + m_net_pnl, 2)

            monthly_rows.append({
                "Month": month_label,
                "Number of Trades": m_trades,
                "Margin Used": f"₹{m_margin_used:,.0f}",
                "Fees Paid": f"₹{m_fees:,.2f}",
                "Profit or Loss": f"{'+' if m_net_pnl >= 0 else ''}₹{m_net_pnl:,.2f}",
                "Win Rate": f"{m_wr:.1f}%",
                "Overall Net Profit": f"{'+' if cum_net_pnl >= 0 else ''}₹{cum_net_pnl:,.2f}"
            })

        # Summary total row
        monthly_rows.append({
            "Month": "🔥 TOTAL / SUMMARY",
            "Number of Trades": total_trades,
            "Margin Used": f"₹{(total_trades * margin_inr):,.0f}",
            "Fees Paid": f"₹{total_fees_paid:,.2f}",
            "Profit or Loss": f"{'+' if net_profit >= 0 else ''}₹{net_profit:,.2f}",
            "Win Rate": f"{win_rate:.1f}%",
            "Overall Net Profit": f"{'+' if net_profit >= 0 else ''}₹{net_profit:,.2f}"
        })
    monthly_df = pd.DataFrame(monthly_rows)

    # Compute Session Breakdown
    session_rows = []
    if not trades_df.empty:
        for sess_name, s_group in trades_df.groupby('session', sort=False):
            s_trades = len(s_group)
            s_wins = len(s_group[s_group['is_win']])
            s_wr = round((s_wins / s_trades) * 100.0, 1) if s_trades > 0 else 0.0
            s_pnl = round(s_group['net_pnl_inr'].sum(), 2)
            session_rows.append({
                "Institutional Session": sess_name,
                "Trades": s_trades,
                "Wins": s_wins,
                "Win Rate": f"{s_wr:.1f}%",
                "Net Profit (INR)": f"₹{s_pnl:,.2f}"
            })
    session_df = pd.DataFrame(session_rows)

    return {
        "strategy_id": strat.id,
        "strategy_name": strat.name,
        "pair": pair,
        "duration_days": duration_days,
        "margin_inr": margin_inr,
        "leverage": leverage,
        "target_mode": target_mode,
        "total_trades": total_trades,
        "win_count": win_count,
        "loss_count": loss_count,
        "win_rate_pct": win_rate,
        "long_trades": len(longs),
        "long_win_rate_pct": long_win_rate,
        "short_trades": len(shorts),
        "short_win_rate_pct": short_win_rate,
        "net_profit_inr": net_profit,
        "total_roi_pct": total_roi,
        "profit_factor": profit_factor,
        "max_drawdown_pct": round(max_dd, 2),
        "total_gross_profit": round(total_gross_profit, 2),
        "total_gross_loss": round(total_gross_loss, 2),
        "total_fees_paid_inr": total_fees_paid,
        "avg_win_inr": avg_win,
        "avg_loss_inr": avg_loss,
        "avg_duration_candles": avg_duration_candles,
        "candle_interval": interval,
        "trades_df": trades_df,
        "monthly_df": monthly_df,
        "session_df": session_df,
        "equity_curve": equity_curve
    }



_raw_def_wallet = float(os.getenv("DEFAULT_WALLET_INR", 30000.0))
DEFAULT_WALLET_INR = 30000.0 if _raw_def_wallet in (250000.0, 40569.80) else _raw_def_wallet
TRADE_ALLOCATION_FRACTION = 1.0  # Variation C (Row #2): 100% single-slot full futures wallet allocation
MAX_CONCURRENT_TRADES = 1  # Variation C (Row #2): 1 coin at a time @ 5x + 5% Daily Lock
DEFAULT_LEVERAGE = 5  # Variation C (Row #2): 5x leverage across Main LIVE & Staging PAPER

# Staging Paper Trading defaults (Fixed ₹3,00,000 Wallet • 3 Slots • 10x Leverage • Daily Flat-Only Refresh):
STAGING_DAILY_RESET_WALLET_INR = 300000.0
STAGING_MAX_CONCURRENT_TRADES = 3
STAGING_ALLOCATION_FRACTION = 1.0 / 3.0
STAGING_DEFAULT_LEVERAGE = 10


DEFAULT_DAILY_PROFIT_TARGET_PCT = 0.0   # Removed per user request (only Daily Loss Stop remains active)
DEFAULT_DAILY_LOSS_LIMIT_PCT = 5.0      # Close ALL AutoTrade trades & lock day when realized/wallet loss >= 5% of day-start wallet
DEFAULT_BOX_RISK_PCT = 2.0              # v40: Default fee-inclusive wallet risk % per Box AutoTrade (0 = fixed margin)
DEFAULT_BOX_BREAKOUT_BUF_PCT = 0.30     # v40: Default min displacement % past SH/SL for 2x30m broken-box rule


def get_effective_max_concurrent_trades(cfg: dict | None = None) -> int:
    """Returns Sidebar-configured `max_concurrent_trades` (1..10), defaulting to 1 across Main LIVE & Staging PAPER."""
    default_slots = STAGING_MAX_CONCURRENT_TRADES if is_staging_environment() else MAX_CONCURRENT_TRADES
    try:
        c = cfg if isinstance(cfg, dict) else get_autotrade_config()
        raw = c.get("max_concurrent_trades")
        if raw is not None and int(raw) > 0:
            return max(1, min(10, int(raw)))
    except Exception:
        pass
    return default_slots


def get_effective_allocation_fraction() -> float:
    """Returns 1.0 (100% Full Wallet) across Main LIVE & Staging PAPER (Variation C)."""
    return STAGING_ALLOCATION_FRACTION if is_staging_environment() else TRADE_ALLOCATION_FRACTION


def get_effective_default_leverage() -> int:
    """Returns 5x across Main LIVE & Staging PAPER (Variation C)."""
    return STAGING_DEFAULT_LEVERAGE if is_staging_environment() else DEFAULT_LEVERAGE
MAX_SAME_DIRECTION_TRADES = 2  # P1: Cap correlated same-direction trades across altcoins
DEFAULT_FIXED_RISK_PCT = 1.5  # P0: 1.5% wallet equity risk per trade based on SL distance
BTC_IMPULSE_1H_PCT = 1.0  # P0: Block altcoin Box fades when BTC moves >= 1.0% on 1H
BTC_IMPULSE_4H_PCT = 1.5  # P0: Block altcoin Box fades when BTC moves >= 1.5% over 4H
BOX_TIME_STOP_HOURS = 6.0  # Legacy reference duration when opt-in box_time_stop_hours > 0
DEFAULT_BOX_TIME_STOP_HOURS = 0.0  # Disabled by default after A/B showed 6h time-stop cuts 90d PF (1.30->1.09)
BOX_MIN_TP1_RR = 0.75  # P2: Minimum TP1 reward-to-risk floor for Box fades (Arm E: 30d PF 1.32, 90d DD 14.6%)
BOX_ROLLOVER_BLACKOUT_START_MIN = 4 * 60  # P1: 04:00 IST (22:30 UTC) pre-rollover blackout start
BOX_ROLLOVER_BLACKOUT_END_MIN = 6 * 60 + 30  # P1: 06:30 IST (01:00 UTC) post-rollover blackout end

_BTC_IMPULSE_CACHE = _PERSIST.setdefault("btc_impulse_cache", {"ts": 0.0, "1h_up": 0.0, "1h_dn": 0.0, "4h_pct": 0.0})


def is_in_box_rollover_blackout(dt_ist: datetime = None) -> bool:
    """Returns True during 04:00-06:30 IST (22:30-01:00 UTC) when daily Box levels reset."""
    now_ist = dt_ist or datetime.now(IST)
    mins = int(now_ist.hour) * 60 + int(now_ist.minute)
    return BOX_ROLLOVER_BLACKOUT_START_MIN <= mins < BOX_ROLLOVER_BLACKOUT_END_MIN


def compute_risk_based_margin_inr(
    wallet_inr: float,
    entry_px: float,
    sl_px: float,
    leverage: int = 10,
    risk_pct: float = DEFAULT_FIXED_RISK_PCT,
    max_slot_margin_inr: float | None = None,
    min_notional_inr: float = 2448.0,
) -> tuple[float, str]:
    """
    P0 Fixed Fractional Risk Sizing:
      margin = ((wallet * risk_pct / 100) / max(sl_dist_pct, 0.0035)) / leverage
    Capped at `max_slot_margin_inr`. Bumps to exchange minimum notional only if implied SL loss <= 2.5x risk budget.
    """
    if wallet_inr <= 0 or entry_px <= 0 or sl_px <= 0:
        return 0.0, "Invalid wallet, entry, or stop-loss price for fixed-risk sizing."
    sl_dist_pct = abs(float(entry_px) - float(sl_px)) / float(entry_px)
    if sl_dist_pct <= 0:
        return 0.0, "Zero stop-loss distance for fixed-risk sizing."
    lev = max(1, int(leverage or 10))
    risk_budget_inr = float(wallet_inr) * (max(0.1, float(risk_pct)) / 100.0)
    raw_notional = risk_budget_inr / max(sl_dist_pct, 0.0035)
    raw_margin = raw_notional / lev
    note = ""
    if max_slot_margin_inr is not None and max_slot_margin_inr > 0 and raw_margin > float(max_slot_margin_inr):
        raw_margin = float(max_slot_margin_inr)
        note = f"capped at slot max ₹{raw_margin:,.2f}"
    if (raw_margin * lev) < float(min_notional_inr):
        min_margin = float(min_notional_inr) / lev
        implied_sl_loss = float(min_notional_inr) * sl_dist_pct
        cap_ok = (max_slot_margin_inr is None) or (max_slot_margin_inr <= 0) or (min_margin <= float(max_slot_margin_inr))
        if cap_ok and implied_sl_loss <= (2.5 * risk_budget_inr):
            return round(min_margin, 2), f"bumped to CoinDCX min margin ₹{min_margin:,.2f} (SL risk ₹{implied_sl_loss:,.0f})"
        return 0.0, (
            f"Fixed Risk Guard ({risk_pct:.1f}% = ₹{risk_budget_inr:,.0f}): "
            f"SL {sl_dist_pct * 100.0:.2f}% requires margin ₹{raw_margin:,.0f} (< min ₹{min_margin:,.0f}; "
            f"min-lot SL loss ₹{implied_sl_loss:,.0f} > 2.5x budget)."
        )
    return round(raw_margin, 2), note


DEFAULT_BOX_FIXED_RISK_PCT = 1.0   # Strategy #1 single-trade risk (1.0% of wallet; 1:3 R:R backtest ~18-20% worst drawdown)
BOX_FIXED_MAX_RISK_PCT = 5.0       # Hard single-trade SL risk ceiling (<= 5.0% of wallet, incl. fees)


def compute_fixed_rr_risk_margin_inr(
    entry_px: float,
    sl_px: float,
    leverage: int = DEFAULT_LEVERAGE,
    wallet_inr: float = DEFAULT_WALLET_INR,
    risk_pct: float = DEFAULT_BOX_FIXED_RISK_PCT,
    max_margin_inr: float | None = None,
    min_notional_inr: float = 2448.0,
) -> tuple[float, str]:
    """
    Strategy #1 (Box Fixed 1:3 R:R) Fee-Aware Risk Sizing (Hard-Capped <= 5.0% of Wallet):
      risk_amt  = wallet_inr * min(5.0, max(0.5, risk_pct)) / 100
      rt_fee    = (0.0002 + 0.0005) * 1.18  (Maker entry + Taker SL exit + 18% GST)
      notional  = risk_amt / (sl_dist_pct + rt_fee)
      margin    = min(notional / leverage, max_margin_inr)
    NEVER bumps above the risk budget; returns 0.0 if resulting notional < CoinDCX ₹2,448 minimum.
    """
    if wallet_inr <= 0 or entry_px <= 0 or sl_px <= 0:
        return 0.0, "Invalid wallet, entry, or stop-loss price for Box Fixed 1:3 R:R risk sizing."
    sl_dist_pct = abs(float(entry_px) - float(sl_px)) / float(entry_px)
    if sl_dist_pct <= 0:
        return 0.0, "Zero stop-loss distance for Box Fixed 1:3 R:R risk sizing."
    lev = max(1, int(leverage or DEFAULT_LEVERAGE))
    eff_risk_pct = min(BOX_FIXED_MAX_RISK_PCT, max(0.5, float(risk_pct or DEFAULT_BOX_FIXED_RISK_PCT)))
    risk_amt = float(wallet_inr) * (eff_risk_pct / 100.0)
    rt_fee = (0.0002 + 0.0005) * 1.18
    raw_notional = risk_amt / (sl_dist_pct + rt_fee)
    raw_margin = raw_notional / lev
    note = f"Risk-sized {eff_risk_pct:.1f}% (₹{risk_amt:,.0f} max loss @ {sl_dist_pct * 100.0:.2f}% SL)"
    if max_margin_inr is not None and max_margin_inr > 0 and raw_margin > float(max_margin_inr):
        raw_margin = float(max_margin_inr)
        eff_loss = (raw_margin * lev) * (sl_dist_pct + rt_fee)
        note = f"Capped to usable margin ₹{raw_margin:,.2f} (SL risk ₹{eff_loss:,.0f} <= {eff_risk_pct:.1f}%)"
    if (raw_margin * lev) < float(min_notional_inr):
        return 0.0, (
            f"Box Fixed Risk Guard ({eff_risk_pct:.1f}% = ₹{risk_amt:,.0f}): "
            f"SL {sl_dist_pct * 100.0:.2f}% yields notional ₹{raw_margin * lev:,.0f} "
            f"(< CoinDCX ₹{min_notional_inr:,.0f} min)."
        )
    return round(raw_margin, 2), note


def check_btc_impulse_veto(
    pair: str,
    direction: str,
    strategy_id: str = "box_theory",
) -> tuple[bool, str]:
    """
    P0 Real-Time BTC Leader Impulse Veto (60s cached, fail-open on API error):
      - Blocks altcoin Box SHORTs when BTC 1H surge >= +1.0% OR BTC 4H surge >= +1.5%.
      - Blocks altcoin Box LONGs when BTC 1H drop <= -1.0% OR BTC 4H drop <= -1.5%.
    """
    if str(pair or "") == "B-BTC_USDT" or str(strategy_id or "box_theory") != "box_theory":
        return False, ""
    norm_dir = "LONG" if str(direction or "").upper() in ("LONG", "BUY") else "SHORT"
    now_t = time.time()
    if (now_t - float(_BTC_IMPULSE_CACHE.get("ts", 0.0) or 0.0)) > 60.0:
        try:
            now_s = int(now_t)
            resp = _get_public_http().get(
                "https://public.coindcx.com/market_data/candlesticks",
                params={"pair": "B-BTC_USDT", "from": now_s - 8 * 3600, "to": now_s + 60, "resolution": "60", "pcode": "f"},
                timeout=5,
            )
            if resp.status_code == 200:
                bars = (resp.json() or {}).get("data") or []
                if len(bars) >= 4:
                    bars = sorted(bars, key=lambda b: float(b.get("time", 0)))
                    o_cur, c_cur = float(bars[-1]["open"]), float(bars[-1]["close"])
                    o_prv, c_prv = float(bars[-2]["open"]), float(bars[-2]["close"])
                    o_4h = float(bars[-4]["open"])
                    chg_cur = ((c_cur - o_cur) / o_cur * 100.0) if o_cur > 0 else 0.0
                    chg_prv = ((c_prv - o_prv) / o_prv * 100.0) if o_prv > 0 else 0.0
                    chg_4h = ((c_cur - o_4h) / o_4h * 100.0) if o_4h > 0 else 0.0
                    _BTC_IMPULSE_CACHE.update({
                        "ts": now_t,
                        "1h_up": round(max(chg_cur, chg_prv), 3),
                        "1h_dn": round(min(chg_cur, chg_prv), 3),
                        "4h_pct": round(chg_4h, 3),
                    })
        except Exception:
            return False, ""

    u1 = float(_BTC_IMPULSE_CACHE.get("1h_up", 0.0) or 0.0)
    d1 = float(_BTC_IMPULSE_CACHE.get("1h_dn", 0.0) or 0.0)
    c4 = float(_BTC_IMPULSE_CACHE.get("4h_pct", 0.0) or 0.0)
    if norm_dir == "SHORT" and (u1 >= BTC_IMPULSE_1H_PCT or c4 >= BTC_IMPULSE_4H_PCT):
        return True, (
            f"BTC Impulse Veto: Blocking altcoin Box SHORT on {pair} "
            f"(BTC 1H +{u1:.2f}% / 4H {c4:+.2f}% >= +{BTC_IMPULSE_1H_PCT:.1f}%/+{BTC_IMPULSE_4H_PCT:.1f}% threshold)."
        )
    if norm_dir == "LONG" and (d1 <= -BTC_IMPULSE_1H_PCT or c4 <= -BTC_IMPULSE_4H_PCT):
        return True, (
            f"BTC Impulse Veto: Blocking altcoin Box LONG on {pair} "
            f"(BTC 1H {d1:+.2f}% / 4H {c4:+.2f}% <= -{BTC_IMPULSE_1H_PCT:.1f}%/-{BTC_IMPULSE_4H_PCT:.1f}% threshold)."
        )
    return False, ""


_BTC_1H_TREND_CACHE = _PERSIST.setdefault(
    "btc_1h_trend_cache",
    {"ts": 0.0, "trend": "NEUTRAL", "close": 0.0, "ema50": 0.0, "ema200": 0.0},
)


def check_btc_1h_ema_trend_gate(pair: str, direction: str) -> tuple[bool, str]:
    """Variant 5: Gate counter-trend trades using closed BTC 1H EMA50/EMA200 alignment.

    Blocks SHORT when BTC 1H is BULL (close > EMA50 > EMA200) and blocks LONG when
    BTC 1H is BEAR (close < EMA50 < EMA200). Allows both directions when NEUTRAL.
    Fails open on fetch/warmup errors.
    """
    norm_dir = str(direction or "").strip().upper()
    if norm_dir not in ("LONG", "SHORT"):
        return False, ""

    now_t = time.time()
    cached_ts = float(_BTC_1H_TREND_CACHE.get("ts", 0.0) or 0.0)
    if (now_t - cached_ts) < 60.0 and _BTC_1H_TREND_CACHE.get("trend") in ("BULL", "BEAR", "NEUTRAL"):
        trend = str(_BTC_1H_TREND_CACHE["trend"])
        c_val = float(_BTC_1H_TREND_CACHE.get("close", 0.0) or 0.0)
        e50_val = float(_BTC_1H_TREND_CACHE.get("ema50", 0.0) or 0.0)
        e200_val = float(_BTC_1H_TREND_CACHE.get("ema200", 0.0) or 0.0)
    else:
        trend = "NEUTRAL"
        c_val = e50_val = e200_val = 0.0
        try:
            df_btc_1h = fetch_coindcx_candles(
                pair="B-BTC_USDT", interval="1h", limit=260, sync_live_price=False
            )
            if (
                df_btc_1h is None
                or df_btc_1h.empty
                or "timestamp" not in df_btc_1h.columns
                or "close" not in df_btc_1h.columns
            ):
                return False, ""
            now_ms = int(now_t * 1000)
            df_closed = df_btc_1h[df_btc_1h["timestamp"].astype("int64") + 3600_000 <= now_ms]
            if df_closed.empty and len(df_btc_1h) > 1:
                df_closed = df_btc_1h.iloc[:-1]
            if len(df_closed) < 50:
                return False, ""
            closes = df_closed["close"].astype(float)
            e50_s = closes.ewm(span=50, adjust=False).mean()
            e200_s = closes.ewm(span=200, adjust=False).mean()
            c_val = float(closes.iloc[-1])
            e50_val = float(e50_s.iloc[-1])
            e200_val = float(e200_s.iloc[-1])
            if c_val > e50_val and e50_val > e200_val:
                trend = "BULL"
            elif c_val < e50_val and e50_val < e200_val:
                trend = "BEAR"
            _BTC_1H_TREND_CACHE.update(
                {
                    "ts": now_t,
                    "trend": trend,
                    "close": c_val,
                    "ema50": e50_val,
                    "ema200": e200_val,
                }
            )
        except Exception:
            return False, ""

    if trend == "BULL" and norm_dir == "SHORT":
        return True, (
            f"BTC 1H Trend Gate: Blocking {pair} SHORT against BTC 1H BULL "
            f"(BTC 1H close {c_val:,.1f} > EMA50 {e50_val:,.1f} > EMA200 {e200_val:,.1f})."
        )
    if trend == "BEAR" and norm_dir == "LONG":
        return True, (
            f"BTC 1H Trend Gate: Blocking {pair} LONG against BTC 1H BEAR "
            f"(BTC 1H close {c_val:,.1f} < EMA50 {e50_val:,.1f} < EMA200 {e200_val:,.1f})."
        )
    return False, ""

# High-Volatility / High-Movement Crypto Futures Universe (Verified Profitable at 10x Leverage: 67.2% WR, +407% 30d ROI)
HIGH_VOL_FUTURES_UNIVERSE = [
    "B-INJ_USDT",
    "B-RENDER_USDT",
    "B-FET_USDT",
    "B-APT_USDT",
    "B-SUI_USDT",
    "B-NEAR_USDT",
    "B-DOGE_USDT",
    "B-AVAX_USDT",
    "B-XRP_USDT",
    "B-SOL_USDT",
    "B-ETH_USDT",
    "B-BTC_USDT",
]

_VOL_MOVERS_CACHE = {"timestamp": 0.0, "movers": []}
AUTOTRADE_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache", "autotrade_config.json")


def fetch_top_volatility_movers(candidate_pairs: list[str] = None, top_n: int = 12, force_refresh: bool = False) -> list[dict]:
    """
    Scans the high-liquidity futures universe and ranks pairs by 24h Range Volatility %
    ((high_24h - low_24h) / last_price * 100) and 24h directional momentum.
    Uses Binance 24hr ticker with automatic fallback to CoinDCX public ticker (/exchange/ticker)
    so Streamlit Cloud (where Binance is geo-blocked) always gets real live prices & ranges.
    """
    now = time.time()
    if not force_refresh and _VOL_MOVERS_CACHE["movers"] and (now - _VOL_MOVERS_CACHE["timestamp"] < 180):
        return _VOL_MOVERS_CACHE["movers"][:top_n]

    pool = candidate_pairs or HIGH_VOL_FUTURES_UNIVERSE
    sym_map = {p.replace("B-", "").replace("I-", "").replace("_", ""): p for p in pool}
    movers = []

    # 1. Fast Shared CoinDCX Public Ticker Map (0ms when warm, always accessible on Streamlit Cloud)
    try:
        t_map = _get_coindcx_ticker_map(ttl=5.0)
        for mkt, item in t_map.items():
            if mkt in sym_map:
                pair = sym_map[mkt]
                last_p = float(item.get("last_price", 0.0) or 0.0)
                high_p = float(item.get("high", last_p) or last_p)
                low_p = float(item.get("low", last_p) or last_p)
                chg_pct = float(item.get("change_24_hour", 0.0) or 0.0)
                vol = float(item.get("volume", 0.0) or 0.0)
                if last_p > 0:
                    range_pct = round(((high_p - low_p) / last_p) * 100.0, 2)
                    vol_score = round(range_pct * 0.7 + abs(chg_pct) * 0.3, 2)
                    movers.append({
                        "pair": pair,
                        "symbol": mkt.replace("USDT", ""),
                        "last_price": round_asset_price(last_p),
                        "change_24h_pct": round(chg_pct, 2),
                        "range_24h_pct": range_pct,
                        "volatility_score": vol_score,
                        "quote_volume_usd": round(vol, 0),
                    })
    except Exception as e:
        print(f"[Volatility Scanner CoinDCX Notice]: {e}")

    if not movers:
        for idx, p in enumerate(pool):
            movers.append({
                "pair": p,
                "symbol": p.replace("B-", "").replace("_USDT", ""),
                "last_price": 0.0,
                "change_24h_pct": 0.0,
                "range_24h_pct": round(6.5 - idx * 0.25, 2),
                "volatility_score": round(6.5 - idx * 0.25, 2),
                "quote_volume_usd": 0.0,
            })
    else:
        movers.sort(key=lambda x: x["volatility_score"], reverse=True)

    _VOL_MOVERS_CACHE["timestamp"] = now
    _VOL_MOVERS_CACHE["movers"] = movers
    return movers[:top_n]


def get_high_volatility_watchlist(top_n: int = 12) -> list[str]:
    """Returns ordered list of high-volatility futures pairs (plus SOL/ETH/BTC guaranteed)."""
    movers = fetch_top_volatility_movers(top_n=top_n)
    ordered = [m["pair"] for m in movers]
    for core in ("B-SOL_USDT", "B-ETH_USDT", "B-BTC_USDT"):
        if core not in ordered:
            ordered.append(core)
    return ordered


_MARKET_REGIME_CACHE = _PERSIST.setdefault("market_regime_cache", {"ts": 0.0, "data": None})
_REGIME_REFRESH_LOCK = _PERSIST.setdefault("market_regime_refresh_lock", _threading.Lock())


def classify_universe_regime_from_stats(
    bull_frac: float,
    bear_frac: float,
    r14: float,
    r5: float,
    r2: float,
) -> str:
    """
    Zero-lookahead 2-Year Verified Market Trend Classifier across the 12-coin High-Volatility Universe:
      - STRONG_UPTREND   : >=50% Bullish Daily Bias AND 14d median >= +2.5% AND 5d >= -1.0% AND 2d >= -1.5%
      - STRONG_DOWNTREND : >=50% Bearish Daily Bias AND 14d median <= -3.5% AND 5d <= +0.5% AND 2d <= +1.0%
      - RANGING_CHOP     : Mixed breadth, flat 14d momentum, or multi-day post-crash/rally consolidation
                           (e.g. 2d median bounce > +1.0% in Bear or pullback < -1.5% in Bull).
    """
    if bull_frac >= 0.50 and r14 >= 2.5 and r5 >= -1.0 and r2 >= -1.5:
        return "STRONG_UPTREND"
    if bear_frac >= 0.50 and r14 <= -3.5 and r5 <= 0.5 and r2 <= 1.0:
        return "STRONG_DOWNTREND"
    return "RANGING_CHOP"


def _format_regime_metadata(regime: str, bull_frac: float, bear_frac: float, r14: float, r5: float, r2: float) -> dict:
    b_pct = round(bull_frac * 100.0, 0)
    br_pct = round(bear_frac * 100.0, 0)
    if regime == "STRONG_UPTREND":
        emoji, label = "🟢", "STRONG UPTREND"
        routing = "Box Sweep (L+S) + Bull 15m 50/200 EMA (LONG)"
    elif regime == "STRONG_DOWNTREND":
        emoji, label = "🔴", "STRONG DOWNTREND"
        routing = "Box Sweep (L+S) + Bear 15m 50/200 EMA (SHORT)"
    else:
        emoji, label = "🟡", "RANGING / CHOP"
        routing = "Box Theory Sweep ONLY (15m 50/200 EMA Auto-Paused in Chop)"
    summary = (
        f"{emoji} {label} — Breadth: {b_pct:.0f}% Bull / {br_pct:.0f}% Bear | "
        f"14d: {r14:+.1f}% • 5d: {r5:+.1f}% • 2d: {r2:+.1f}% -> {routing}"
    )
    return {
        "regime": regime,
        "emoji": emoji,
        "label": label,
        "active_routing": routing,
        "bull_breadth_pct": round(bull_frac * 100.0, 1),
        "bear_breadth_pct": round(bear_frac * 100.0, 1),
        "median_14d_pct": round(r14, 2),
        "median_5d_pct": round(r5, 2),
        "median_2d_pct": round(r2, 2),
        "summary": summary,
    }


def compute_market_regime(pairs: list[str] = None, force_refresh: bool = False) -> dict:
    """
    Computes the live zero-lookahead Market Trend Regime across HIGH_VOL_FUTURES_UNIVERSE
    using completed daily candles (cached 5 minutes so UI & 24/7 scanner calls take 0ms when warm).
    """
    now = time.time()
    cached = _MARKET_REGIME_CACHE.get("data")
    if not force_refresh and isinstance(cached, dict):
        age = now - float(_MARKET_REGIME_CACHE.get("ts", 0.0))
        if age < 300.0:
            return dict(cached)
        # UI threads: serve the last regime (< 1h old) and refresh it in the background instead of blocking the
        # page on 12 sequential daily-candle downloads. The 24/7 daemon thread still recomputes synchronously.
        if age < 3600.0 and not _threading.current_thread().name.startswith("CryptoTradeAssistantDaemon"):
            if _REGIME_REFRESH_LOCK.acquire(blocking=False):
                def _bg_regime_refresh():
                    try:
                        compute_market_regime(pairs=pairs, force_refresh=True)
                    finally:
                        _REGIME_REFRESH_LOCK.release()
                _threading.Thread(target=_bg_regime_refresh, daemon=True, name="MarketRegimeRefresh").start()
            return dict(cached)

    pool = list(pairs or HIGH_VOL_FUTURES_UNIVERSE)
    now_ms = int(now * 1000)
    bull_cnt, bear_cnt, valid_cnt = 0, 0, 0
    r14_list, r5_list, r2_list = [], [], []

    for p in pool:
        try:
            df_d = fetch_coindcx_candles(pair=p, interval="1d", limit=260, sync_live_price=False)
            if df_d is None or df_d.empty or len(df_d) < 20:
                continue
            closed_d = df_d[df_d["timestamp"] + 86400000 <= now_ms].reset_index(drop=True)
            if len(closed_d) < 16:
                closed_d = df_d.iloc[:-1].reset_index(drop=True)
            if len(closed_d) < 16:
                continue
            closes = closed_d["close"]
            e50 = float(closes.ewm(span=50, adjust=False).mean().iloc[-1])
            e200 = float(closes.ewm(span=200, adjust=False).mean().iloc[-1])
            c_last = float(closes.iloc[-1])
            valid_cnt += 1
            if c_last > e50 and c_last > e200:
                bull_cnt += 1
            elif c_last < e50 and c_last < e200:
                bear_cnt += 1
            r14_list.append((c_last / float(closes.iloc[-15]) - 1.0) * 100.0)
            r5_list.append((c_last / float(closes.iloc[-6]) - 1.0) * 100.0)
            r2_list.append((c_last / float(closes.iloc[-3]) - 1.0) * 100.0)
        except Exception:
            continue

    if valid_cnt == 0:
        fallback = _format_regime_metadata("RANGING_CHOP", 0.0, 0.0, 0.0, 0.0, 0.0)
        return fallback

    r14_med = float(pd.Series(r14_list).median()) if r14_list else 0.0
    r5_med = float(pd.Series(r5_list).median()) if r5_list else 0.0
    r2_med = float(pd.Series(r2_list).median()) if r2_list else 0.0
    bull_f = bull_cnt / valid_cnt
    bear_f = bear_cnt / valid_cnt
    reg = classify_universe_regime_from_stats(bull_f, bear_f, r14_med, r5_med, r2_med)
    out = _format_regime_metadata(reg, bull_f, bear_f, r14_med, r5_med, r2_med)
    _MARKET_REGIME_CACHE["data"] = dict(out)
    _MARKET_REGIME_CACHE["ts"] = now
    return out


def build_historical_regime_map(pairs: list[str] = None, duration_days: int = 30, warmup_days: int = 1000) -> dict[str, str]:
    """
    Builds a date_str -> ('STRONG_UPTREND' | 'STRONG_DOWNTREND' | 'RANGING_CHOP') lookup across the
    12-coin universe for historical backtests (strictly using prior completed daily candles, zero lookahead).
    """
    pool = list(pairs or HIGH_VOL_FUTURES_UNIVERSE)
    bias_by_d: dict[str, list[str]] = {}
    r14_by_d: dict[str, list[float]] = {}
    r5_by_d: dict[str, list[float]] = {}
    r2_by_d: dict[str, list[float]] = {}
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for p in pool:
        try:
            df_d = fetch_historical_candles_paginated(pair=p, interval="1d", duration_days=duration_days + warmup_days)
            if df_d is None or df_d.empty or len(df_d) < 20:
                continue
            df_d = df_d.copy().reset_index(drop=True)
            df_d["dt_ist"] = pd.to_datetime(df_d["timestamp"], unit="ms").dt.tz_localize("UTC").dt.tz_convert(IST)
            df_d["date_str"] = pd.to_datetime(df_d["timestamp"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")
            if str(df_d["date_str"].iloc[-1]) < today_str:
                nxt = df_d.iloc[[-1]].copy()
                nxt["timestamp"] = int(df_d["timestamp"].iloc[-1]) + 86400000
                nxt["date_str"] = today_str
                df_d = pd.concat([df_d, nxt], ignore_index=True)

            e50_s = df_d["close"].ewm(span=50, adjust=False).mean().tolist()
            e200_s = df_d["close"].ewm(span=200, adjust=False).mean().tolist()
            closes = df_d["close"].tolist()
            dates = df_d["date_str"].tolist()
            for i in range(16, len(closes)):
                cur_d = dates[i]
                pc, pe50, pe200 = float(closes[i - 1]), float(e50_s[i - 1]), float(e200_s[i - 1])
                b = "BULLISH" if (pc > pe50 and pc > pe200) else ("BEARISH" if (pc < pe50 and pc < pe200) else "NEUTRAL")
                bias_by_d.setdefault(cur_d, []).append(b)
                r14_by_d.setdefault(cur_d, []).append((pc / float(closes[i - 15]) - 1.0) * 100.0)
                r5_by_d.setdefault(cur_d, []).append((pc / float(closes[i - 6]) - 1.0) * 100.0)
                r2_by_d.setdefault(cur_d, []).append((pc / float(closes[i - 3]) - 1.0) * 100.0)
        except Exception:
            continue

    reg_map: dict[str, str] = {}
    for d_k, b_list in bias_by_d.items():
        nb = max(1, len(b_list))
        bull_f = sum(1 for x in b_list if x == "BULLISH") / nb
        bear_f = sum(1 for x in b_list if x == "BEARISH") / nb
        r14_m = float(pd.Series(r14_by_d.get(d_k, [0.0])).median())
        r5_m = float(pd.Series(r5_by_d.get(d_k, [0.0])).median())
        r2_m = float(pd.Series(r2_by_d.get(d_k, [0.0])).median())
        reg_map[d_k] = classify_universe_regime_from_stats(bull_f, bear_f, r14_m, r5_m, r2_m)
    _PERSIST["backtest_regime_map"] = reg_map
    return reg_map


def _get_active_locks_map(cfg: dict = None) -> dict[str, dict]:
    """Returns a normalized {lock_key: lock_dict} map combining multi-pair/multi-strategy `active_trade_locks` and legacy `active_trade_lock`."""
    cfg = cfg if isinstance(cfg, dict) else get_autotrade_config()
    out: dict[str, dict] = {}
    raw_map = cfg.get("active_trade_locks")
    if isinstance(raw_map, dict):
        for raw_k, lk in raw_map.items():
            if isinstance(lk, dict) and lk.get("pair"):
                _lk_key = str(lk.get("lock_key") or (raw_k if "::" in str(raw_k) else lk["pair"]))
                out[_lk_key] = dict(lk)
    legacy = cfg.get("active_trade_lock")
    if isinstance(legacy, dict) and legacy.get("pair"):
        lp = str(legacy.get("lock_key") or legacy["pair"])
        if lp not in out:
            out[lp] = dict(legacy)
    return out


def get_open_entry_limit_orders(
    open_orders: list[dict] = None,
    live_positions: list[dict] = None,
    cfg: dict = None,
) -> list[dict]:
    """
    Returns resting Entry Limit Orders on CoinDCX (excluding bracket `tpsl_exit` triggers and excluding
    opposite-side `TP1` partial-take-profit reduce limit orders on already-open positions).
    """
    ords = open_orders if isinstance(open_orders, list) else (fetch_coindcx_open_orders() or [])
    pos_dir_by_pair = {
        str(p.get("pair")): str(p.get("direction", "LONG")).upper()
        for p in (live_positions or [])
        if isinstance(p, dict) and p.get("pair")
    }
    entry_ords = []
    for o in ords:
        if not isinstance(o, dict):
            continue
        o_pair = str(o.get("pair") or "").strip()
        if not o_pair:
            continue
        if str(o.get("stage") or "").lower() == "tpsl_exit":
            continue
        o_type = str(o.get("order_type") or "").lower()
        if "limit" not in o_type:
            continue
        o_status = str(o.get("status") or "open").lower()
        if o_status not in ("open", "partially_filled", "init", "untriggered", ""):
            continue
        if o_pair in pos_dir_by_pair:
            pos_long = pos_dir_by_pair[o_pair] in ("LONG", "BUY")
            o_side = str(o.get("side") or "").upper()
            # Opposite-side limit order on an open position is our 50% TP1 partial exit, not a new slot entry
            if (pos_long and o_side == "SELL") or ((not pos_long) and o_side == "BUY"):
                continue
        entry_ords.append(o)
    return entry_ords


def count_open_ema50_200_slots(
    live_positions: list[dict] = None,
    cfg: dict = None,
    open_orders: list[dict] = None,
) -> int:
    """
    Counts how many currently active portfolio trades (both filled positions AND resting Entry 1 limit orders)
    were opened by Strategy 4 (`ema50_200`), so AutoTrade caps correlated EMA trend positions at
    MAX_EMA_CONCURRENT_TRADES (2) and keeps >=1 slot for Box Sweep.
    """
    cfg = cfg if isinstance(cfg, dict) else get_autotrade_config()
    locks_map = _get_active_locks_map(cfg)
    records = list(locks_map.values())
    for h in (cfg.get("history") or []):
        if isinstance(h, dict) and h.get("pair"):
            records.append(h)

    now_ts = time.time()
    active_pairs: list[str] = []
    if live_positions is not None:
        for pos in live_positions:
            p_name = pos.get("pair") if isinstance(pos, dict) else None
            if p_name and p_name not in active_pairs:
                active_pairs.append(str(p_name))
        if isinstance(open_orders, list):
            for eo in get_open_entry_limit_orders(open_orders=open_orders, live_positions=live_positions, cfg=cfg):
                ep = eo.get("pair")
                if ep and ep not in active_pairs:
                    active_pairs.append(str(ep))
        for lp, lk in locks_map.items():
            if bool(lk.get("entry1_pending")) and (now_ts - float(lk.get("opened_ts", 0.0) or 0.0)) < ENTRY1_LIMIT_EXPIRY_SEC:
                if lp not in active_pairs:
                    active_pairs.append(lp)

        ema_cnt = 0
        for p_name in active_pairs:
            matched_rec = next(
                (
                    r for r in records
                    if r.get("pair") == p_name
                    and not r.get("closed")
                    and (now_ts - float(r.get("opened_ts", 0.0) or 0.0)) < 7 * 86400
                ),
                None,
            )
            if matched_rec and str(matched_rec.get("strategy_id", "")) == "ema50_200":
                ema_cnt += 1
        return ema_cnt

    return sum(1 for lk in locks_map.values() if str(lk.get("strategy_id", "")) == "ema50_200")


_AUTOTRADE_CFG_MEM_CACHE = _PERSIST.setdefault("autotrade_cfg_cache", {"mtime": 0.0, "data": None})


# Keys that must survive a Streamlit Cloud restart (persisted per deployment to the Google Sheet)
_DURABLE_AUTOTRADE_KEYS = (
    "enabled",
    "box_autotrade_enabled",
    "manual_trade_enabled",
    "gcp_daemon_auto_update",
    "recommended_autotrade_v3_migrated",
    "mtf_ema50_v2_eth_solo_migrated",
    "v37_clean_ui_migrated",
    "v39_box_auto_rules_migrated",
    "v40_box_hardening_migrated",
    "v41_mtf_auto_v40_manual_migrated",
    "v42_v1a_rule_ab_migrated",
    "v43_dual_autotrade_migrated",
    "v46_parity_and_upgrades_migrated",
    "v47_active_manager_opt2_migrated",
    "v48_leverage_sync_and_canary_migrated",
    "v49_rec_b_sl_reduction_migrated",
    "v50_b1_1h200_all12_7x_migrated",
    "applied_strategy_version",
    "mtf_sl_streak_state",
    "max_concurrent_trades",
    "daily_profit_target_pct",
    "daily_loss_limit_pct",
    "strategy_tuning",
    "one_trade_per_day",
    "daily_session_enabled",
    "daily_target_pct",
    "daily_loss_pct",
    "session_risk_frac",
    "paper_autotrade_enabled",
    "email_alerts_enabled",
    "autotrade_strategy_mode",
    "regime_mode_migrated_v33",
    "fixed_risk_sizing_enabled",
    "fixed_risk_pct",
    "box_fixed_risk_pct",
    "box_time_stop_hours",
    "single_trade_margin_inr",
    "user_custom_margin",
    "leverage",
    "daily_start_wallet",
    "daily_loss_stop_hit",
    "daily_session_locked_day",
    "daily_session_locked_reason",
    "paper_wallet_inr",
    "paper_starting_wallet_inr",
    "paper_daily_start_wallet",
    "paper_realized_pnl_inr",
    "paper_withdrawn_inr",
    "paper_topups_inr",
    "paper_last_reset_date",
    "paper_pending_morning_reset",
    "staging_row2_30k_5x_migrated",
    "staging_3lakh_3slot_10x_migrated",
    "main_row2_1coin_5x_migrated",
    "main_box_fixed_rr_v1_migrated",
    "synced_from_main_at",
    "active_trade_lock",
    "active_trade_locks",
)


def get_git_branch_name() -> str:
    """Returns the active git branch / deployment name ('Experiment', 'staging', 'main', etc.) in both local and cloud runs."""
    env_id = str(os.getenv("APP_DEPLOYMENT_ID", "") or os.getenv("STREAMLIT_BRANCH", "") or "").strip()
    if env_id:
        return env_id
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(here, ".git", "HEAD"), "r", encoding="utf-8") as fh:
            head = fh.read().strip()
        if head.startswith("ref: refs/heads/"):
            return head.split("ref: refs/heads/", 1)[1].strip()
    except Exception:
        pass
    return ""


def is_experiment_environment() -> bool:
    """
    True when running on the `Experiment` branch or Experiment deployment.
    On Experiment, Live CoinDCX orders and 24/7 background AutoTrade/Emails are disabled by default;
    it mirrors Main's live setup strictly for testing new changes and full-parity backtesting.
    """
    app_env = str(os.getenv("APP_ENV", "") or "").strip().lower()
    if app_env == "experiment":
        return True
    if app_env in ("staging", "main", "production"):
        return False
    branch = get_git_branch_name().lower()
    if branch == "experiment" or "experiment" in branch:
        return True
    host = str(os.getenv("HOSTNAME", "") or os.getenv("STREAMLIT_SERVER_ADDRESS", "") or os.getenv("APP_WEB_URL", "") or "").lower()
    if "experiment" in host:
        return True
    return False


def is_staging_environment() -> bool:
    """
    True when running on the `staging` branch or staging deployment (`np-shiv-prakash-trade-assistant`).
    On staging, Live CoinDCX AutoTrade is disabled and AutoTrade executes strictly as Paper Trading
    on live market data (mirroring Main's Funds, Margin, Leverage, Strategy & 5% SL Threshold).
    """
    app_env = str(os.getenv("APP_ENV", "") or "").strip().lower()
    if app_env == "staging":
        return True
    if app_env in ("experiment", "main", "production"):
        return False
    if is_experiment_environment():
        return False
    branch = get_git_branch_name().lower()
    if branch == "staging" or "staging" in branch:
        return True
    host = str(os.getenv("HOSTNAME", "") or os.getenv("STREAMLIT_SERVER_ADDRESS", "") or "").lower()
    if "np-shiv-prakash" in host or "staging" in host:
        return True
    return False


def get_environment_tier() -> str:
    """Returns the active 3-tier deployment role: 'experiment', 'staging', or 'main'."""
    if is_experiment_environment():
        return "experiment"
    if is_staging_environment():
        return "staging"
    return "main"


def get_paper_wallet_snapshot(cfg: dict | None = None, live_wallet: dict | None = None) -> dict:
    """
    Returns Staging's live-market Paper Trading wallet snapshot with exact CoinDCX wallet keys
    (`total_inr`, `available_inr`, `locked_inr`, `starting_inr`, `net_pnl_inr`, `withdrawn_inr`,
    `topups_inr`, `is_live_api=True`), accounting for locked margin in open paper trades,
    realized PnL, and daily morning ₹30,000 profit-skim / top-up rebalances.
    """
    c = dict(cfg) if isinstance(cfg, dict) else get_autotrade_config()
    pw = float(c.get("paper_wallet_inr", 0.0) or 0.0)
    if pw <= 0:
        if is_staging_environment():
            pw = STAGING_DAILY_RESET_WALLET_INR
        else:
            lw_tot = float((live_wallet or {}).get("total_inr", 0.0) or 0.0) if isinstance(live_wallet, dict) else 0.0
            pw = lw_tot if lw_tot > 0 else float(c.get("wallet_balance_inr", 47287.18) or 47287.18)
    start_pw = float(c.get("paper_starting_wallet_inr", 0.0) or 0.0) or pw
    withdrawn_inr = round(float(c.get("paper_withdrawn_inr", 0.0) or 0.0), 2)
    topups_inr = round(float(c.get("paper_topups_inr", 0.0) or 0.0), 2)
    locks_map = _get_active_locks_map(c)
    locked_inr = round(
        sum(
            float(lk.get("margin_inr", 0.0) or 0.0)
            for lk in locks_map.values()
            if isinstance(lk, dict) and not lk.get("is_live_exchange")
        ),
        2,
    )
    avail_inr = round(max(0.0, pw - locked_inr), 2)
    net_pnl = round((pw + withdrawn_inr) - (start_pw + topups_inr), 2)
    return {
        "total_inr": round(pw, 2),
        "available_inr": avail_inr,
        "inr_cash": avail_inr,
        "locked_inr": locked_inr,
        "usdt_cash": 0.0,
        "available_usdt": 0.0,
        "locked_margin_usd": 0.0,
        "cross_user_margin_usd": 0.0,
        "starting_inr": round(start_pw, 2),
        "withdrawn_inr": withdrawn_inr,
        "topups_inr": topups_inr,
        "peak_out_of_pocket_inr": round(start_pw + topups_inr, 2),
        "daily_reset_target_inr": STAGING_DAILY_RESET_WALLET_INR,
        "last_reset_date": str(c.get("paper_last_reset_date") or ""),
        "pending_morning_reset": bool(c.get("paper_pending_morning_reset", False)),
        "net_pnl_inr": net_pnl,
        "live_usd_inr": float((live_wallet or {}).get("live_usd_inr", 0.0) or 0.0) or get_coindcx_live_usdt_inr_rate(),
        "is_live_api": True,
        "is_paper_wallet": True,
        "source": f"Staging Paper Wallet (v{_REQUIRED_DAEMON_VERSION} {_AUTOTRADE_SHORT_NAME} • ₹{int(STAGING_DAILY_RESET_WALLET_INR):,} Daily Reset)",
    }


def get_staging_paper_positions(cfg: dict | None = None) -> list[dict]:
    """
    Returns strictly open Paper Trading positions (`not is_live_exchange`) valued at LIVE public
    CoinDCX/Binance market prices (`fetch_live_ticker`). Makes ZERO signed CoinDCX account calls.
    """
    c = cfg if isinstance(cfg, dict) else get_autotrade_config()
    locks = _get_active_locks_map(c)
    out: list[dict] = []
    for l_key, lk in sorted(locks.items(), key=lambda kv: float(kv[1].get("opened_ts", 0.0) or 0.0), reverse=True):
        if bool(lk.get("is_live_exchange", False)):
            continue
        pair = str(lk.get("pair") or str(l_key).split("::")[0])
        direction = str(lk.get("direction", "LONG")).upper()
        is_long = direction in ("LONG", "BUY")
        entry_p = float(lk.get("entry", 0.0) or 0.0)
        m_inr = float(lk.get("margin_inr", 0.0) or 0.0)
        lev_v = max(1, int(lk.get("leverage_used") or lk.get("leverage") or STAGING_DEFAULT_LEVERAGE))
        qty_v = float(lk.get("qty1", 0.0) or 0.0)
        tp1_p = float(lk.get("tp1", 0.0) or 0.0)
        tp2_p = float(lk.get("tp2", tp1_p) or tp1_p)
        sl_p = float(lk.get("stop_loss", 0.0) or 0.0)
        sid = str(lk.get("strategy_id") or "box_theory")
        tk = fetch_live_ticker(pair) or {}
        mark_p = float(tk.get("last_price", 0.0) or 0.0) or entry_p
        raw_pct = ((mark_p - entry_p) / entry_p) if (is_long and entry_p > 0) else (((entry_p - mark_p) / entry_p) if entry_p > 0 else 0.0)
        if lk.get("tp1_hit") and sid not in ("ema9_retest", "box_fixed_rr") and entry_p > 0:
            half_px = float(lk.get("mtf_scale_out_px") or tp1_p or 0.0) if sid == "mtf_ema50_1d_4h_1h" else tp1_p
            if half_px > 0:
                tp1_pct = ((half_px - entry_p) / entry_p) if is_long else ((entry_p - half_px) / entry_p)
                raw_pct = 0.5 * tp1_pct + 0.5 * raw_pct
        fee_rt = ((0.0005 + 0.0005) * 1.18 + 0.0010) if sid == "mtf_ema50_1d_4h_1h" else (
            ((0.0004 if raw_pct > 0 else 0.0007) * 1.18) if sid == "box_fixed_rr" else 0.0118 / lev_v
        )
        roe_pct = round(((raw_pct - fee_rt) * lev_v) * 100.0, 2)
        pnl_inr = round(m_inr * (roe_pct / 100.0), 2)
        out.append({
            "lock_key": str(lk.get("lock_key") or l_key),
            "pair": pair,
            "direction": "LONG" if is_long else "SHORT",
            "strategy_id": sid,
            "entry_price": entry_p,
            "mark_price": mark_p,
            "quantity": qty_v,
            "locked_margin_inr": m_inr,
            "leverage": lev_v,
            "stop_loss": sl_p,
            "tp1": tp1_p,
            "tp2": tp2_p,
            "tp1_hit": bool(lk.get("tp1_hit", False)),
            "tp1_order_id": str(lk.get("tp1_order_id") or ""),
            "opened_at": str(lk.get("opened_at") or ""),
            "opened_ts": float(lk.get("opened_ts", 0.0) or 0.0),
            "pnl_inr": pnl_inr,
            "roe_pct": roe_pct,
            "is_paper": True,
        })
    return out


def close_staging_paper_position(lock_key: str, exit_reason: str = "Manual Paper Close") -> tuple[bool, str, float]:
    """
    Closes strictly ONE Staging Paper position at the LIVE public market price (`fetch_live_ticker`),
    settles `paper_wallet_inr` + `paper_realized_pnl_inr`, logs to `Staging_Trades`, and clears ONLY
    that paper lock. Makes ZERO signed CoinDCX API calls.
    """
    cfg = get_autotrade_config()
    locks = _get_active_locks_map(cfg)
    lk = locks.get(str(lock_key))
    if not isinstance(lk, dict):
        return False, f"Paper lock '{lock_key}' not found.", 0.0
    if bool(lk.get("is_live_exchange", False)):
        return False, "Refused: lock is a live CoinDCX position, not a paper trade.", 0.0
    pair = str(lk.get("pair") or str(lock_key).split("::")[0])
    direction = str(lk.get("direction", "LONG")).upper()
    is_long = direction in ("LONG", "BUY")
    entry_p = float(lk.get("entry", 0.0) or 0.0)
    m_inr = float(lk.get("margin_inr", 0.0) or 0.0)
    lev_v = max(1, int(lk.get("leverage_used") or lk.get("leverage") or STAGING_DEFAULT_LEVERAGE))
    sid = str(lk.get("strategy_id") or "box_theory")
    tp1_p = float(lk.get("tp1", 0.0) or 0.0)
    tp2_p = float(lk.get("tp2", tp1_p) or tp1_p)
    sl_p = float(lk.get("stop_loss", 0.0) or 0.0)
    tk = fetch_live_ticker(pair) or {}
    exit_p = float(tk.get("last_price", 0.0) or 0.0) or entry_p
    raw_pct = ((exit_p - entry_p) / entry_p) if (is_long and entry_p > 0) else (((entry_p - exit_p) / entry_p) if entry_p > 0 else 0.0)
    if lk.get("tp1_hit") and sid not in ("ema9_retest", "box_fixed_rr") and entry_p > 0:
        half_px = float(lk.get("mtf_scale_out_px") or tp1_p or 0.0) if sid == "mtf_ema50_1d_4h_1h" else tp1_p
        if half_px > 0:
            tp1_pct = ((half_px - entry_p) / entry_p) if is_long else ((entry_p - half_px) / entry_p)
            raw_pct = 0.5 * tp1_pct + 0.5 * raw_pct
    fee_rt = ((0.0005 + 0.0005) * 1.18 + 0.0010) if sid == "mtf_ema50_1d_4h_1h" else (
        ((0.0004 if raw_pct > 0 else 0.0007) * 1.18) if sid == "box_fixed_rr" else 0.0118 / lev_v
    )
    roe_v = round(((raw_pct - fee_rt) * lev_v) * 100.0, 2)
    net_inr = round(m_inr * (roe_v / 100.0), 2)
    pw_snap = get_paper_wallet_snapshot(cfg)
    cur_pw = float(pw_snap.get("total_inr", 0.0) or 0.0)
    pw_after = round(max(0.0, cur_pw + net_inr), 2)
    tot_real_pnl = round(float(cfg.get("paper_realized_pnl_inr", 0.0) or 0.0) + net_inr, 2)
    today_p = get_box_trading_day_str()
    p_ds = cfg.get("paper_daily_start_wallet")
    if not (isinstance(p_ds, dict) and p_ds.get("date") == today_p and float(p_ds.get("inr", 0.0) or 0.0) > 0):
        p_ds = {"date": today_p, "inr": round(cur_pw, 2)}
    save_autotrade_config({
        "paper_wallet_inr": pw_after,
        "paper_starting_wallet_inr": float(cfg.get("paper_starting_wallet_inr", 0.0) or cur_pw),
        "paper_daily_start_wallet": p_ds,
        "paper_realized_pnl_inr": tot_real_pnl,
    }, sync_sheet=True)
    try:
        import sheets_logger as _sl_cp
        outcome_lbl = "PAPER_WIN" if net_inr >= 0 else "PAPER_LOSS"
        _v_tag_cp = f"v{_REQUIRED_DAEMON_VERSION}"
        _sl_cp.log_trade_closed({
            "entry_time": str(lk.get("opened_at") or ""),
            "exit_time": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            "pair": pair,
            "direction": "LONG" if is_long else "SHORT",
            "entry_price": entry_p,
            "stop_loss": sl_p,
            "tp1": tp1_p,
            "tp2": tp2_p,
            "qty": float(lk.get("qty1", 0.0) or 0.0),
            "margin_inr": m_inr,
            "leverage": lev_v,
            "strategy_name": (
                f"v{_REQUIRED_DAEMON_VERSION} {_AUTOTRADE_SHORT_NAME} (Staging Paper)"
                if sid == "mtf_ema50_1d_4h_1h"
                else f"v{_MANUAL_BOX_VERSION} {_MANUAL_SHORT_NAME} (Staging Paper)"
            ),
            "exit_price": exit_p,
            "exit_reason": f"[STAGING PAPER | {_v_tag_cp}] {exit_reason}",
            "net_pnl_inr": net_inr,
            "roe_pct": roe_v,
            "paper_wallet_after_inr": pw_after,
            "is_staging_paper": True,
            "update_live_sheet_status": f"{outcome_lbl} ({roe_v:+.2f}% ROE | {'+' if net_inr >= 0 else '-'}Rs.{abs(net_inr):,.0f} @ ${exit_p})",
        })
    except Exception as _lce:
        print(f"[Paper Close Log Notice]: {_lce}")
    clear_autotrade_active_lock(str(lock_key), sync_sheet=True)
    _rb_note = ""
    try:
        if is_staging_environment():
            _rb_ran, _rb_msg, _rb_cfg = rebalance_staging_paper_wallet_if_due()
            if _rb_ran:
                pw_after = float(_rb_cfg.get("paper_wallet_inr", pw_after) or pw_after)
                _rb_note = f" | Daily Reset: {_rb_msg}"
    except Exception:
        pass
    return True, f"Paper {pair} closed @ ${exit_p:,.4f} | Net {'+' if net_inr >= 0 else ''}₹{net_inr:,.2f} ({roe_v:+.2f}% ROE) | Wallet ₹{pw_after:,.2f}{_rb_note}", net_inr


def reset_staging_paper_wallet_fresh(
    target_inr: float = STAGING_DAILY_RESET_WALLET_INR,
    sync_sheet: bool = True,
) -> dict:
    """
    Resets Staging Paper Trading cleanly to Fixed ₹3,00,000 Paper Wallet • 3 Slots • 10x Leverage:
      - Clears all open paper trade locks (`active_trade_lock` / `active_trade_locks`)
      - Sets paper wallet to ₹3,00,000 and single-trade margin to ₹1,00,000 (1/3rd per slot)
      - Sets max_concurrent_trades=3, leverage=10x, fixed_risk_sizing_enabled=False
      - Resets withdrawn/topups/realized PnL to ₹0 and clears any daily loss lock.
    """
    today = get_box_trading_day_str()
    tgt = round(float(target_inr or STAGING_DAILY_RESET_WALLET_INR), 2)
    slot_margin = round(tgt * STAGING_ALLOCATION_FRACTION, 2)
    updates = {
        "enabled": False,
        "paper_autotrade_enabled": True,
        "box_autotrade_enabled": False,
        "paper_only": True,
        "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
        "regime_mode_migrated_v33": True,
        "fixed_risk_sizing_enabled": False,
        "max_concurrent_trades": STAGING_MAX_CONCURRENT_TRADES,
        "wallet_balance_inr": tgt,
        "single_trade_margin_inr": slot_margin,
        "user_custom_margin": False,
        "leverage": STAGING_DEFAULT_LEVERAGE,
        "paper_wallet_inr": tgt,
        "paper_starting_wallet_inr": tgt,
        "paper_daily_start_wallet": {"date": today, "inr": tgt},
        "paper_realized_pnl_inr": 0.0,
        "paper_withdrawn_inr": 0.0,
        "paper_topups_inr": 0.0,
        "paper_last_reset_date": today,
        "paper_pending_morning_reset": False,
        "daily_loss_stop_hit": "",
        "daily_session_locked_day": "",
        "daily_session_locked_reason": "",
        "active_trade_lock": None,
        "active_trade_locks": {},
        "staging_row2_30k_5x_migrated": True,
        "staging_3lakh_3slot_10x_migrated": True,
    }
    saved = save_autotrade_config(updates, sync_sheet=sync_sheet)
    if sync_sheet:
        try:
            import sheets_logger as _sl_rst
            _sl_rst.log_staging_wallet_reset({
                "reset_date": today,
                "wallet_before_inr": round(float(get_autotrade_config().get("paper_wallet_inr", tgt) or tgt), 2),
                "wallet_after_inr": tgt,
                "skimmed_inr": 0.0,
                "topup_inr": 0.0,
                "withdrawn_total_inr": 0.0,
                "topups_total_inr": 0.0,
                "net_pnl_inr": 0.0,
                "max_slots": STAGING_MAX_CONCURRENT_TRADES,
                "leverage": STAGING_DEFAULT_LEVERAGE,
                "notes": "Fresh Manual Reset",
            })
        except Exception:
            pass
    return saved


def migrate_staging_row2_fresh_start_if_needed() -> tuple[bool, dict]:
    """
    Legacy one-time Staging migration marker preserved for backward compatibility.
    Superseded on Staging by `migrate_staging_3lakh_3slot_10x_if_needed()`.
    """
    if not is_staging_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("staging_row2_30k_5x_migrated"):
        return False, cfg
    saved = reset_staging_paper_wallet_fresh(STAGING_DAILY_RESET_WALLET_INR, sync_sheet=True)
    return True, saved


def migrate_staging_3lakh_3slot_10x_if_needed() -> tuple[bool, dict]:
    """
    One-time idempotent Staging migration to fixed ₹3,00,000 Paper Wallet • 3 Slots • 10x Leverage:
      - If NO paper positions are open: immediately refreshes wallet to ₹3,00,000, sets 3 slots / 10x / ₹1,00,000 margin,
        clears daily locks, sets `paper_last_reset_date = today`, and logs to `Staging_Wallet_Resets`.
      - If ANY paper position is open: keeps open paper positions & current wallet intact and queues
        `paper_pending_morning_reset = True` so the wallet refreshes to ₹3,00,000 as soon as all positions close.
    """
    if not is_staging_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("staging_3lakh_3slot_10x_migrated"):
        return False, cfg
    today = get_box_trading_day_str()
    tgt = round(float(STAGING_DAILY_RESET_WALLET_INR), 2)
    slot_margin = round(tgt * STAGING_ALLOCATION_FRACTION, 2)
    locks_map = _get_active_locks_map(cfg)
    open_paper_locks = [
        p for p, lk in locks_map.items()
        if isinstance(lk, dict) and not lk.get("is_live_exchange")
    ]
    updates = {
        "enabled": False,
        "paper_only": True,
        "max_concurrent_trades": STAGING_MAX_CONCURRENT_TRADES,
        "leverage": STAGING_DEFAULT_LEVERAGE,
        "user_custom_margin": False,
        "single_trade_margin_inr": slot_margin,
        "paper_starting_wallet_inr": tgt,
        "staging_3lakh_3slot_10x_migrated": True,
    }
    if open_paper_locks:
        updates["paper_pending_morning_reset"] = True
        saved = save_autotrade_config(updates, sync_sheet=True)
        return True, saved

    cur_pw = round(float(cfg.get("paper_wallet_inr", tgt) or tgt), 2)
    withdrawn = round(float(cfg.get("paper_withdrawn_inr", 0.0) or 0.0), 2)
    topups = round(float(cfg.get("paper_topups_inr", 0.0) or 0.0), 2)
    updates.update({
        "paper_wallet_inr": tgt,
        "wallet_balance_inr": tgt,
        "paper_daily_start_wallet": {"date": today, "inr": tgt},
        "paper_last_reset_date": today,
        "paper_pending_morning_reset": False,
        "daily_loss_stop_hit": "",
        "daily_session_locked_day": "",
        "daily_session_locked_reason": "",
    })
    saved = save_autotrade_config(updates, sync_sheet=True)
    try:
        import sheets_logger as _sl_mig
        _sl_mig.log_staging_wallet_reset({
            "reset_date": today,
            "wallet_before_inr": cur_pw,
            "wallet_after_inr": tgt,
            "skimmed_inr": round(cur_pw - tgt, 2) if cur_pw > tgt else 0.0,
            "topup_inr": round(tgt - cur_pw, 2) if cur_pw < tgt else 0.0,
            "withdrawn_total_inr": withdrawn,
            "topups_total_inr": topups,
            "net_pnl_inr": round((tgt + withdrawn) - (tgt + topups), 2),
            "max_slots": STAGING_MAX_CONCURRENT_TRADES,
            "leverage": STAGING_DEFAULT_LEVERAGE,
            "notes": "Initial Migration to ₹3,00,000 / 3-Slot / 10x",
        })
    except Exception:
        pass
    return True, saved


def clean_staging_paper_journal_and_stats(clear_resets: bool = True) -> tuple[bool, str]:
    """
    Staging-only cleanup helper:
      1. Clears all previous paper trade rows from `Staging_Trades` (and optionally `Staging_Wallet_Resets`).
      2. Resets cumulative paper stats (Realized PnL, Withdrawn Vault, Top-Ups) to ₹0.
      3. If flat (0 open paper positions), refreshes Paper Wallet to ₹3,00,000; otherwise preserves
         open paper positions & current wallet and sets `paper_pending_morning_reset = True`.
    """
    if not is_staging_environment():
        return False, "Blocked: Paper journal cleanup is permitted on Staging only."
    import sheets_logger as _sl_cln
    ok_cln, msg_cln = _sl_cln.clear_staging_paper_journal(clear_resets=clear_resets, return_details=True)
    if not ok_cln:
        return False, f"Google Sheet cleanup failed: {msg_cln}"

    cfg = get_autotrade_config()
    today = get_box_trading_day_str()
    tgt = round(float(STAGING_DAILY_RESET_WALLET_INR), 2)
    locks_map = _get_active_locks_map(cfg)
    open_paper_locks = [
        p for p, lk in locks_map.items()
        if isinstance(lk, dict) and not lk.get("is_live_exchange")
    ]
    updates = {
        "paper_realized_pnl_inr": 0.0,
        "paper_withdrawn_inr": 0.0,
        "paper_topups_inr": 0.0,
        "paper_starting_wallet_inr": tgt,
    }
    if open_paper_locks:
        updates["paper_pending_morning_reset"] = True
        save_autotrade_config(updates, sync_sheet=True)
        return True, f"{msg_cln} Paper stats reset to ₹0; wallet reset to ₹{tgt:,.0f} queued until open paper positions close."

    updates.update({
        "paper_wallet_inr": tgt,
        "wallet_balance_inr": tgt,
        "paper_daily_start_wallet": {"date": today, "inr": tgt},
        "paper_last_reset_date": today,
        "paper_pending_morning_reset": False,
        "daily_loss_stop_hit": "",
        "daily_session_locked_day": "",
        "daily_session_locked_reason": "",
    })
    if not cfg.get("user_custom_margin"):
        updates["single_trade_margin_inr"] = round(tgt * STAGING_ALLOCATION_FRACTION, 2)
    save_autotrade_config(updates, sync_sheet=True)
    return True, f"{msg_cln} Paper stats reset to ₹0 and wallet refreshed to ₹{tgt:,.0f}."


def migrate_main_row2_1coin_5x_if_needed(live_wallet: dict | None = None) -> tuple[bool, dict]:
    """
    One-time LIVE Main migration to Variation C ('Row #2 • 1-Coin Full Wallet @ 5x + 5% Daily Lock'):
      - Upgrades leverage to 5x, disables fixed-risk shrink, sets user_custom_margin=False so
        single_trade_margin_inr tracks 100% of Live Futures Wallet (98% CoinDCX fee-safe cap).
      - Preserves the user's current `enabled` (AutoTrade ON/OFF) switch and NEVER clears active live
        CoinDCX positions or locks!
    """
    if is_staging_environment() or is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("main_row2_1coin_5x_migrated"):
        return False, cfg
    w_src = live_wallet if isinstance(live_wallet, dict) else (_WALLET_BALANCE_CACHE.get("data") or _WALLET_BALANCE_CACHE.get("last_good_live") or {})
    w_tot = float((w_src or {}).get("total_inr", 0.0) or 0.0)
    if w_tot <= 0:
        w_tot = float(cfg.get("wallet_balance_inr", DEFAULT_WALLET_INR) or DEFAULT_WALLET_INR)
    updates = {
        "leverage": DEFAULT_LEVERAGE,
        "user_custom_margin": False,
        "wallet_balance_inr": round(w_tot, 2),
        "single_trade_margin_inr": round(w_tot * TRADE_ALLOCATION_FRACTION, 2),
        "fixed_risk_sizing_enabled": False,
        "autotrade_strategy_mode": "box_plus_ema50_200_regime",
        "regime_mode_migrated_v33": True,
        "main_row2_1coin_5x_migrated": True,
    }
    saved = save_autotrade_config(updates, sync_sheet=True)
    return True, saved


def migrate_recommended_autotrade_v3_if_needed() -> tuple[bool, dict]:
    """
    One-time switch (Main LIVE & Staging Paper) to the backtest-recommended AutoTrade setup:
      EMA Cross Trend (7d trend + 50/200 cross -> first 50 EMA bounce, trailing 200 EMA SL) with Daily Session ON:
      stop for the day at -3% / +6% of the day-start wallet (unlimited trades) and 1% wallet risk per trade
      (1/3 of the 3% daily loss limit). Preserves `enabled`, margin, leverage and any open trade locks.
    """
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("recommended_autotrade_v3_migrated"):
        return False, cfg
    updates = {
        "autotrade_strategy_mode": "ema_cross_trend",
        "daily_session_enabled": True,
        "daily_loss_pct": 3.0,
        "daily_target_pct": 6.0,
        "session_risk_frac": round(1.0 / 3.0, 6),
        "one_trade_per_day": False,
        "recommended_autotrade_v3_migrated": True,
    }
    return True, save_autotrade_config(updates, sync_sheet=not is_staging_environment())


def migrate_mtf_ema50_v2_if_needed() -> tuple[bool, dict]:
    """
    One-time idempotent migration for `staging` (Paper AutoTrade) and `main` (Live AutoTrade)
    activating the validated MTF 50 EMA v2 ETH Solo setup (daemon v37):
      - Strategy Mode: `mtf_ema50_1d_4h_1h` (1D Bias + Chop • 4H Pullback & 50% Exit • 1H Sniper)
      - AutoTrade Coin Scope: `eth_solo` (`B-ETH_USDT` only, 1-Slot)
      - Risk Sizing: `2.0%` wallet risk per trade + Dynamic Leverage (`5x/3x/2x`)
      - 4H Swing SL Buffer: `0.50x 4H ATR14`, Exact Spec Any-4H scale-out (`mtf_scale_out_profit_only=False`)
      - Preserves user's `enabled` / `paper_autotrade_enabled` switch, custom margin,
        and NEVER clears or modifies any currently open live/paper positions or locks!
    """
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("mtf_ema50_v2_eth_solo_migrated"):
        return False, cfg
    cur_tuning = dict(cfg.get("strategy_tuning") or {})
    cur_tuning.update({
        "mtf_adx_min": 18.0,
        "mtf_exit_mode": "split_4h_1d_be",
        "mtf_scale_out_profit_only": False,
        "mtf_risk_pct": 2.0,
        "mtf_cost_mode": "realism",
        "mtf_sl_atr_buf": 0.50,
        "mtf_autotrade_universe": "eth_solo",
    })
    updates = {
        "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
        "manual_trade_enabled": bool(cfg.get("manual_trade_enabled", False)),
        "leverage": DEFAULT_LEVERAGE,
        "daily_session_enabled": False,
        "one_trade_per_day": False,
        "strategy_tuning": cur_tuning,
        "mtf_ema50_v2_eth_solo_migrated": True,
    }
    return True, save_autotrade_config(updates, sync_sheet=True)


def migrate_v37_clean_ui_if_needed() -> tuple[bool, dict]:
    """
    One-time idempotent migration for `staging` and `main` enforcing the clean dual-mode layout:
      - AutoTrade strictly locked to All-Weather `v37` (`mtf_ema50_1d_4h_1h`), coin scope in (`eth_solo`, `top4_highbeta`)
      - Manual Trade (`v23` Box Theory Sweep ONLY) defaults OFF (`manual_trade_enabled=False`)
      - Strictly preserves `enabled` / `paper_autotrade_enabled`, custom margin, and all open live/paper locks.
    """
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("v37_clean_ui_migrated"):
        return False, cfg
    cur_tuning = dict(cfg.get("strategy_tuning") or {})
    if str(cur_tuning.get("mtf_autotrade_universe", "eth_solo")).strip().lower() not in ("eth_solo", "top4_highbeta"):
        cur_tuning["mtf_autotrade_universe"] = "eth_solo"
    updates = {
        "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
        "manual_trade_enabled": False,
        "strategy_tuning": cur_tuning,
        "v37_clean_ui_migrated": True,
    }
    return True, save_autotrade_config(updates, sync_sheet=True)


def migrate_v39_box_auto_rules_if_needed() -> tuple[bool, dict]:
    """
    One-time idempotent migration for `staging` and `main` activating the upgraded v23 Box Sweep AutoTrade:
      - Switches `autotrade_strategy_mode` -> `box_theory` (Daily 50 EMA touch disabled, broken-box = 2x closed
        30m closes beyond SH/SL, single TP at next 30d sweep/rejection level, SL 0.5% from pre-shift RH/RL).
      - Initializes editable Sidebar controls (`max_concurrent_trades=1`, `daily_profit_target_pct=10.0`,
        `daily_loss_limit_pct=5.0`) if unset.
      - Strictly preserves `enabled` / `paper_autotrade_enabled`, `single_trade_margin_inr`, `leverage`,
        `email_alerts_enabled`, and all open live/paper locks. (Previous MTF v38 preserved on `backup/mtf-v38`.)
    """
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("v39_box_auto_rules_migrated"):
        return False, cfg
    cur_tuning = dict(cfg.get("strategy_tuning") or {})
    cur_tuning["box_disable_daily_ema50_touch"] = True
    updates = {
        "autotrade_strategy_mode": "box_theory",
        "strategy_tuning": cur_tuning,
        "v39_box_auto_rules_migrated": True,
    }
    if not cfg.get("max_concurrent_trades"):
        updates["max_concurrent_trades"] = 1
    if not cfg.get("daily_profit_target_pct"):
        updates["daily_profit_target_pct"] = DEFAULT_DAILY_PROFIT_TARGET_PCT
    if not cfg.get("daily_loss_limit_pct"):
        updates["daily_loss_limit_pct"] = DEFAULT_DAILY_LOSS_LIMIT_PCT
    return True, save_autotrade_config(updates, sync_sheet=True)


def migrate_v40_box_hardening_if_needed() -> tuple[bool, dict]:
    """
    One-time idempotent migration activating v40 Box Sweep Hardening on `staging` (and `main` once merged):
      1. Trailing/BE step-trail on broken-box trades (`box_broken_trail_be_enabled=True`).
      2. Fee-inclusive risk sizing w/ dynamic 5x/3x/2x leverage (`box_risk_pct=2.0%`).
      3. Minimum 2x30m breakout displacement buffer (`box_breakout_buf_pct=0.30%`).
      4. Enforce Daily 50/200 EMA bias on broken-box retests (`box_broken_respect_daily_bias=True`).
    Preserves `enabled`, `paper_autotrade_enabled`, custom margin, leverage, and all open locks.
    """
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("v40_box_hardening_migrated"):
        return False, cfg
    cur_tuning = dict(cfg.get("strategy_tuning") or {})
    cur_tuning["box_disable_daily_ema50_touch"] = True
    cur_tuning["box_breakout_buf_pct"] = DEFAULT_BOX_BREAKOUT_BUF_PCT
    cur_tuning["box_broken_respect_daily_bias"] = True
    cur_tuning["box_broken_trail_be_enabled"] = True
    cur_tuning["box_risk_pct"] = DEFAULT_BOX_RISK_PCT
    updates = {
        "autotrade_strategy_mode": "box_theory",
        "strategy_tuning": cur_tuning,
        "v40_box_hardening_migrated": True,
    }
    return True, save_autotrade_config(updates, sync_sheet=True)


def migrate_v41_mtf_auto_v40_manual_if_needed() -> tuple[bool, dict]:
    """
    One-time idempotent migration for `staging` and `main`:
      - Restores proven All-Weather `mtf_ema50_1d_4h_1h` (v37/v38 MTF 50 EMA 1D/4H/1H) as AutoTrade.
      - Keeps `v40` Hardened Box Sweep (`box_theory`: +1R BE/+1.5R/+2R trail, 2% risk + dyn lev,
        0.30% breakout buf, Daily EMA bias enforced, no 2.2 touch) strictly for Manual Trade ONLY.
      - Preserves `enabled`, `paper_autotrade_enabled`, `manual_trade_enabled`, custom margin, leverage,
        and all open live/paper locks.
    """
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("v41_mtf_auto_v40_manual_migrated"):
        return False, cfg
    cur_tuning = dict(cfg.get("strategy_tuning") or {})
    cur_tuning["box_disable_daily_ema50_touch"] = True
    cur_tuning["box_v23_manual_mode"] = False
    cur_tuning.setdefault("box_breakout_buf_pct", DEFAULT_BOX_BREAKOUT_BUF_PCT)
    cur_tuning["box_broken_respect_daily_bias"] = True
    cur_tuning["box_broken_trail_be_enabled"] = True
    cur_tuning.setdefault("box_risk_pct", DEFAULT_BOX_RISK_PCT)
    if str(cur_tuning.get("mtf_autotrade_universe", "eth_solo") or "eth_solo").strip().lower() not in ("eth_solo", "top4_highbeta"):
        cur_tuning["mtf_autotrade_universe"] = "eth_solo"
    cur_tuning.setdefault("mtf_risk_pct", 2.0)
    cur_tuning.setdefault("mtf_sl_atr_buf", 0.50)
    updates = {
        "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
        "strategy_tuning": cur_tuning,
        "v41_mtf_auto_v40_manual_migrated": True,
    }
    return True, save_autotrade_config(updates, sync_sheet=True)


def migrate_v42_v1a_rule_ab_if_needed() -> tuple[bool, dict]:
    """
    One-time idempotent migration activating v42 V1a + Rule A/B on `staging` & `main`:
      - AutoTrade (`mtf_ema50_1d_4h_1h`): V1a (4H Supertrend(10,3.0) 50% scale-out + 1D 50 EMA runner +
        1D ADX>=20) on `top4_highbeta` (ETH, SOL, DOGE, XRP), 3-Slot, max 2 same-dir, 1.5% risk/trade,
        Rule A (`mtf_ext_atr_cap=2.5`) + Rule B (`mtf_sl_cooldown_days=5.0`).
      - Manual-Only (`box_theory` v40): adds Rule A (`box_ext_atr_override=2.5`) + Wyckoff vol (`box_broken_vol_mult=1.25`).
      - Preserves `enabled`, `paper_autotrade_enabled`, `manual_trade_enabled`, custom margin, leverage, and open locks.
    """
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("v42_v1a_rule_ab_migrated"):
        return False, cfg
    cur_tuning = dict(cfg.get("strategy_tuning") or {})
    cur_tuning.update({
        "mtf_autotrade_universe": "top4_highbeta",
        "mtf_risk_pct": 1.5,
        "mtf_adx_min": 20.0,
        "mtf_sl_atr_buf": 0.50,
        "mtf_scale_out_mode": "supertrend_4h",
        "mtf_ext_atr_cap": 2.5,
        "mtf_sl_cooldown_days": 5.0,
        "mtf_max_same_dir_slots": 2.0,
        "box_disable_daily_ema50_touch": True,
        "box_v23_manual_mode": False,
        "box_breakout_buf_pct": float(cur_tuning.get("box_breakout_buf_pct", DEFAULT_BOX_BREAKOUT_BUF_PCT) if cur_tuning.get("box_breakout_buf_pct") is not None else DEFAULT_BOX_BREAKOUT_BUF_PCT),
        "box_broken_respect_daily_bias": True,
        "box_broken_trail_be_enabled": True,
        "box_risk_pct": float(cur_tuning.get("box_risk_pct", DEFAULT_BOX_RISK_PCT) if cur_tuning.get("box_risk_pct") is not None else DEFAULT_BOX_RISK_PCT),
        "box_ext_atr_override": 2.5,
        "box_broken_vol_mult": 1.25,
    })
    updates = {
        "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
        "max_concurrent_trades": 3,
        "strategy_tuning": cur_tuning,
        "v42_v1a_rule_ab_migrated": True,
    }
    return True, save_autotrade_config(updates, sync_sheet=True)


def migrate_v43_dual_autotrade_if_needed() -> tuple[bool, dict]:
    """
    One-time idempotent migration enabling dual AutoTrade controls (MTF V1a + Box Sweep):
      - Shared pool of `max_concurrent_trades = 3` (first-come first-served, no Box slot cap).
      - Removes the old +10% daily profit exit guard (`daily_profit_target_pct = 0.0`).
      - Box Sweep AutoTrade (`box_autotrade_enabled`, all-12 coins, 2.0% risk/trade):
          * `staging` (Paper): ON (`True`)
          * `main` (Live): OFF (`False`)
      - Preserves `enabled`, `paper_autotrade_enabled`, `manual_trade_enabled`, custom margin, leverage, and open locks.
    """
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("v43_dual_autotrade_migrated"):
        return False, cfg
    cur_tuning = dict(cfg.get("strategy_tuning") or {})
    cur_tuning["box_risk_pct"] = 2.0
    updates = {
        "box_autotrade_enabled": bool(is_staging_environment()),
        "daily_profit_target_pct": 0.0,
        "max_concurrent_trades": 3,
        "strategy_tuning": cur_tuning,
        "v43_dual_autotrade_migrated": True,
    }
    return True, save_autotrade_config(updates, sync_sheet=True)


def migrate_v46_parity_and_upgrades_if_needed() -> tuple[bool, dict]:
    """
    One-time idempotent v46 migration enforcing 100% Main/Staging strategy parity + v46 upgrades:
      - Sets `box_autotrade_enabled = False` by default on BOTH `staging` (Paper) and `main` (Live)
        so both deployments run the exact same strategy (`MTF V1a` only unless user explicitly toggles Box ON).
      - Seeds v46 tuning defaults (`mtf_ema200_filter = True`, `box_sweep_vol_mult = 1.35`,
        `box_max_adx_for_fade = 22.0`, `box_funding_filter_enabled = True`, `box_min_tp1_r = 1.2`).
      - Strictly preserves `enabled`, `paper_autotrade_enabled`, `manual_trade_enabled`, custom margin,
        leverage, and all open live/paper `active_trade_locks`.
    """
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("v46_parity_and_upgrades_migrated"):
        return False, cfg
    cur_tuning = dict(cfg.get("strategy_tuning") or {})
    cur_tuning.update({
        "mtf_ema200_filter": True,
        "box_sweep_vol_mult": 1.35,
        "box_max_adx_for_fade": 22.0,
        "box_funding_filter_enabled": True,
        "box_min_tp1_r": 1.2,
    })
    updates = {
        "box_autotrade_enabled": False,
        "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
        "strategy_tuning": cur_tuning,
        "v46_parity_and_upgrades_migrated": True,
    }
    return True, save_autotrade_config(updates, sync_sheet=True)


def migrate_v47_active_manager_and_capital_opt2_if_needed() -> tuple[bool, dict]:
    """
    One-time idempotent v47 migration activating:
      1. Active Structure & Reversal Manager (`sr_break_or_bail_enabled=True`,
         `pre_tp1_reversal_guard_enabled=True`, `mtf_max_sl_cap_pct=3.5`, `box_max_sl_cap_pct=3.5`).
      2. Option 2 Dedicated-Wallet Capital Utilization (`mtf_risk_pct=3.0`, `mtf_slot_margin_pct=45.0`
         via auto-stepped 2x-4x leverage) + Post-Scale-Out Structural Reload (`mtf_structural_reload_enabled=True`).
      Strictly preserves `enabled`, `box_autotrade_enabled`, `paper_autotrade_enabled`, `manual_trade_enabled`,
      custom margin, leverage, and all open live/paper `active_trade_locks`.
    """
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("v47_active_manager_opt2_migrated"):
        return False, cfg
    cur_tuning = dict(cfg.get("strategy_tuning") or {})
    cur_tuning.update({
        "mtf_risk_pct": 3.0,
        "mtf_slot_margin_pct": 45.0,
        "mtf_max_sl_cap_pct": 3.5,
        "box_max_sl_cap_pct": 3.5,
        "sr_break_or_bail_enabled": True,
        "pre_tp1_reversal_guard_enabled": True,
        "mtf_structural_reload_enabled": True,
    })
    updates = {
        "strategy_tuning": cur_tuning,
        "v47_active_manager_opt2_migrated": True,
    }
    return True, save_autotrade_config(updates, sync_sheet=True)


def migrate_v48_leverage_sync_and_live_canary_if_needed() -> tuple[bool, dict]:
    """
    One-time idempotent v48 migration ensuring 100% Main/Staging AutoTrade Coin Scope & Box Risk parity:
      - Restores `mtf_autotrade_universe = "top4_highbeta"` and `box_risk_pct = 2.0` on Staging/Main
        where legacy UI fallback had drifted Staging to `eth_solo` / `5.0%`.
      - Strictly preserves `enabled`, `box_autotrade_enabled`, `paper_autotrade_enabled`,
        `manual_trade_enabled`, custom margin, leverage, and all open live/paper `active_trade_locks`.
    """
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("v48_leverage_sync_and_canary_migrated"):
        return False, cfg
    cur_tuning = dict(cfg.get("strategy_tuning") or {})
    cur_tuning["mtf_autotrade_universe"] = "top4_highbeta"
    if float(cur_tuning.get("box_risk_pct", 2.0) or 2.0) == 5.0:
        cur_tuning["box_risk_pct"] = 2.0
    updates = {
        "strategy_tuning": cur_tuning,
        "v48_leverage_sync_and_canary_migrated": True,
    }
    return True, save_autotrade_config(updates, sync_sheet=True)


def migrate_v49_rec_b_sl_reduction_if_needed() -> tuple[bool, dict]:
    """
    One-time idempotent v49 (REC B) SL-Reduction migration activating:
      1. Relaxed MTF Far-SL Cap (`mtf_max_sl_cap_pct = 4.5%`, preventing artificial 3.5% chokes inside 4H swings
         while keeping wallet risk strictly fixed at 3.0%).
      2. Pre-TP1 Tier-0 Risk-Cut (`pre_tp1_tier0_r = 0.50`, `pre_tp1_tier0_sl_r = 0.55`: +0.50R excursion cuts
         SL risk to -0.55R before Tier-1 +0.85R -> -0.40R).
      3. Earlier Pre-TP1 Fee-Protected Breakeven Lock (`pre_tp1_be_r = 1.25`: +1.25R excursion locks +0.28% BE).
      Strictly preserves `enabled`, `box_autotrade_enabled`, `paper_autotrade_enabled`,
      `manual_trade_enabled`, custom margin, leverage, and all open live/paper `active_trade_locks`.
    """
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("v49_rec_b_sl_reduction_migrated"):
        return False, cfg
    cur_tuning = dict(cfg.get("strategy_tuning") or {})
    cur_tuning.update({
        "mtf_max_sl_cap_pct": 4.5,
        "pre_tp1_tier0_r": 0.50,
        "pre_tp1_tier0_sl_r": 0.55,
        "pre_tp1_be_r": 1.25,
    })
    updates = {
        "strategy_tuning": cur_tuning,
        "v49_rec_b_sl_reduction_migrated": True,
    }
    return True, save_autotrade_config(updates, sync_sheet=True)


_ACTIVE_AUTOTRADE_SYNC_KEYS = (
    "mtf_entry_engine",
    "mtf_1h_adx_min",
    "mtf_1h_e50_slope_pct",
    "mtf_1h_e200_touch_atr",
    "mtf_1h_e200_reclaim_atr",
    "mtf_1h_e200_max_ext_atr",
    "mtf_autotrade_universe",
    "mtf_max_leverage",
    "mtf_slot_margin_pct",
    "mtf_max_same_dir_slots",
    "mtf_risk_pct",
    "mtf_max_sl_cap_pct",
    "pre_tp1_tier0_r",
    "pre_tp1_tier0_sl_r",
    "pre_tp1_be_r",
)


def sync_autotrade_version_defaults_if_needed() -> tuple[bool, dict]:
    """
    Reusable version-driven config sync: whenever `_REQUIRED_DAEMON_VERSION` increments,
    applies active `STRATEGY_TUNING_DEFAULTS` from `strategies.py` once without requiring
    a new hardcoded `migrate_vXX_...` function per release. Preserves `enabled`,
    `box_autotrade_enabled`, `paper_autotrade_enabled`, `manual_trade_enabled`, and open locks.
    """
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if int(cfg.get("applied_strategy_version", 0) or 0) >= int(_REQUIRED_DAEMON_VERSION):
        return False, cfg
    import strategies as _st_defs
    defs = _st_defs.STRATEGY_TUNING_DEFAULTS
    cur_tuning = dict(cfg.get("strategy_tuning") or {})
    for k in _ACTIVE_AUTOTRADE_SYNC_KEYS:
        if k in defs:
            cur_tuning[k] = defs[k]
    updates = {
        "strategy_tuning": cur_tuning,
        "applied_strategy_version": int(_REQUIRED_DAEMON_VERSION),
        "v50_b1_1h200_all12_7x_migrated": True,
    }
    return True, save_autotrade_config(updates, sync_sheet=True)


def migrate_v50_b1_1h200_all12_7x_if_needed() -> tuple[bool, dict]:
    """Thin backward-compatible alias reading strictly from `strategies.STRATEGY_TUNING_DEFAULTS`."""
    if is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("v50_b1_1h200_all12_7x_migrated"):
        return False, cfg
    import strategies as _st_defs
    defs = _st_defs.STRATEGY_TUNING_DEFAULTS
    cur_tuning = dict(cfg.get("strategy_tuning") or {})
    for k in _ACTIVE_AUTOTRADE_SYNC_KEYS:
        if k in defs:
            cur_tuning[k] = defs[k]
    updates = {
        "strategy_tuning": cur_tuning,
        "v50_b1_1h200_all12_7x_migrated": True,
        "applied_strategy_version": max(int(cfg.get("applied_strategy_version", 0) or 0), 50),
    }
    return True, save_autotrade_config(updates, sync_sheet=True)


def check_mtf_sl_cooldown(
    pair: str,
    direction: str,
    cfg: dict | None = None,
    now_ts: float | None = None,
) -> tuple[bool, str]:
    """Rule B (Clenow/Carver): returns `(is_paused, reason)` if pair+direction hit 2 consecutive full SLs within cooldown."""
    import strategies as _st_cd
    cd_days = float(_st_cd.get_strategy_tuning().get("mtf_sl_cooldown_days", 5.0) or 0.0)
    if cd_days <= 0:
        return False, ""
    c = cfg if isinstance(cfg, dict) else get_autotrade_config()
    state = dict(c.get("mtf_sl_streak_state") or {})
    pause_map = dict(state.get("pause_until") or {})
    key = f"{str(pair).upper()}|{str(direction).upper()}"
    until = float(pause_map.get(key, 0.0) or 0.0)
    now_v = float(time.time() if now_ts is None else now_ts)
    if until > now_v:
        rem_h = (until - now_v) / 3600.0
        return True, (
            f"Rule B Cooldown ({pair} {str(direction).upper()}): 2 consecutive full SLs hit — "
            f"paused for {rem_h:.1f}h more ({cd_days:g}d cooldown)."
        )
    return False, ""


def record_mtf_trade_outcome(
    pair: str,
    direction: str,
    is_full_sl: bool,
    is_win: bool = False,
    cooldown_days: float | None = None,
    now_ts: float | None = None,
) -> dict:
    """Persists Rule B 2-SL same-direction streak & pause_until timestamp durably across restarts."""
    import strategies as _st_cd
    cd_days = float(
        _st_cd.get_strategy_tuning().get("mtf_sl_cooldown_days", 5.0)
        if cooldown_days is None
        else cooldown_days
    )
    cfg = get_autotrade_config()
    state = dict(cfg.get("mtf_sl_streak_state") or {})
    streaks = dict(state.get("streaks") or {})
    pauses = dict(state.get("pause_until") or {})
    key = f"{str(pair).upper()}|{str(direction).upper()}"
    now_v = float(time.time() if now_ts is None else now_ts)
    if is_full_sl and cd_days > 0:
        cnt = int(streaks.get(key, 0) or 0) + 1
        if cnt >= 2:
            pauses[key] = now_v + cd_days * 86400.0
            streaks[key] = 0
        else:
            streaks[key] = cnt
    elif is_win:
        streaks[key] = 0
    new_state = {"streaks": streaks, "pause_until": pauses}
    save_autotrade_config({"mtf_sl_streak_state": new_state}, sync_sheet=True)
    return new_state


def migrate_main_box_fixed_rr_if_needed() -> tuple[bool, dict]:
    """
    One-time LIVE Main migration to Strategy #1 ('Box Fixed 1:3 R:R'):
      - Switches AutoTrade strategy mode on `main` to `box_fixed_rr` (Daily 50/200 EMA Bias +
        Pure 2-Candle RH/RL Box Sweep + Fixed Structural SH/SL + Zero BE Trail + Fixed 100% 1:3 R:R TP +
        3.0% Default / <=5% Max Risk Sizing + Daily TP/SL Lock).
      - Strictly PRESERVES the user's current `enabled` (AutoTrade ON/OFF) switch, custom margin,
        and NEVER clears or modifies any currently open live CoinDCX positions or locks!
    """
    if is_staging_environment() or is_experiment_environment():
        return False, get_autotrade_config()
    cfg = get_autotrade_config()
    if cfg.get("main_box_fixed_rr_v1_migrated"):
        return False, cfg
    updates = {
        "autotrade_strategy_mode": "box_fixed_rr",
        "box_fixed_risk_pct": DEFAULT_BOX_FIXED_RISK_PCT,
        "leverage": DEFAULT_LEVERAGE,
        "fixed_risk_sizing_enabled": False,
        "main_box_fixed_rr_v1_migrated": True,
    }
    saved = save_autotrade_config(updates, sync_sheet=True)
    return True, saved


def rebalance_staging_paper_wallet_if_due(
    target_inr: float = STAGING_DAILY_RESET_WALLET_INR,
    today_override: str | None = None,
    force_now: bool = False,
) -> tuple[bool, str, dict]:
    """
    Daily Morning Paper Wallet Rebalance (05:30 AM IST / 00:00 UTC Box trading day rollover) for Staging Variation C:
      - Triggered when Box day rolls over (`paper_last_reset_date != today`), when a deferred reset is pending
        (`paper_pending_morning_reset == True`), or when `force_now=True`.
      - If any Staging paper trade lock is open (e.g. held overnight), sets `paper_pending_morning_reset=True`
        and defers rebalance until the trade closes so locked margin is never corrupted.
      - When flat (0 open paper locks):
          * Surplus (`pw > target_inr`): skims profit into `paper_withdrawn_inr` (Profit Vault).
          * Shortfall (`pw < target_inr`): adds top-up into `paper_topups_inr` (Top-Ups Added).
          * Resets `paper_wallet_inr = target_inr`, `paper_daily_start_wallet = {"date": today, "inr": target_inr}`,
            clears `daily_loss_stop_hit`, and updates `paper_last_reset_date = today`.
    """
    if not is_staging_environment():
        return False, "Not staging environment", get_autotrade_config()
    cfg = get_autotrade_config()
    today = str(today_override or get_box_trading_day_str())
    last_reset = str(cfg.get("paper_last_reset_date") or "")
    pending = bool(cfg.get("paper_pending_morning_reset", False))
    tgt = round(float(target_inr or STAGING_DAILY_RESET_WALLET_INR), 2)

    if not last_reset and not pending and not force_now:
        saved = save_autotrade_config({"paper_last_reset_date": today})
        return False, f"Initialized paper_last_reset_date={today}", saved

    due = bool(force_now or pending or (last_reset and last_reset != today))
    if not due:
        return False, "Already rebalanced today", cfg

    locks_map = _get_active_locks_map(cfg)
    open_paper_locks = [
        p for p, lk in locks_map.items()
        if isinstance(lk, dict) and not lk.get("is_live_exchange")
    ]
    if open_paper_locks:
        if not pending:
            cfg = save_autotrade_config({"paper_pending_morning_reset": True}, sync_sheet=True)
        return (
            False,
            f"Deferred morning ₹{tgt:,.0f} reset until open paper trade(s) close: {', '.join(open_paper_locks)}",
            cfg,
        )

    cur_pw = round(float(cfg.get("paper_wallet_inr", tgt) or tgt), 2)
    withdrawn = round(float(cfg.get("paper_withdrawn_inr", 0.0) or 0.0), 2)
    topups = round(float(cfg.get("paper_topups_inr", 0.0) or 0.0), 2)
    diff = round(cur_pw - tgt, 2)
    skimmed_today = 0.0
    topup_today = 0.0
    action_note = f"Wallet already at ₹{tgt:,.2f}"
    if diff > 0.01:
        skimmed_today = diff
        withdrawn = round(withdrawn + diff, 2)
        action_note = f"Morning skim: withdrew +₹{diff:,.2f} profit -> Vault ₹{withdrawn:,.2f}; wallet reset to ₹{tgt:,.2f}"
    elif diff < -0.01:
        add_amt = round(-diff, 2)
        topup_today = add_amt
        topups = round(topups + add_amt, 2)
        action_note = f"Morning top-up: added ₹{add_amt:,.2f} -> Total Top-Ups ₹{topups:,.2f}; wallet reset to ₹{tgt:,.2f}"

    eff_slots = int(cfg.get("max_concurrent_trades") or STAGING_MAX_CONCURRENT_TRADES)
    eff_lev = int(cfg.get("leverage") or STAGING_DEFAULT_LEVERAGE)
    updates = {
        "paper_wallet_inr": tgt,
        "wallet_balance_inr": tgt,
        "paper_daily_start_wallet": {"date": today, "inr": tgt},
        "paper_withdrawn_inr": withdrawn,
        "paper_topups_inr": topups,
        "paper_last_reset_date": today,
        "paper_pending_morning_reset": False,
        "max_concurrent_trades": eff_slots,
        "leverage": eff_lev,
        "daily_loss_stop_hit": "",
        "daily_session_locked_day": "",
        "daily_session_locked_reason": "",
    }
    if not cfg.get("user_custom_margin"):
        updates["single_trade_margin_inr"] = round(tgt * STAGING_ALLOCATION_FRACTION, 2)
    saved = save_autotrade_config(updates, sync_sheet=True)
    try:
        import sheets_logger as _sl_rb
        start_pw = round(float(cfg.get("paper_starting_wallet_inr", tgt) or tgt), 2)
        _sl_rb.log_staging_wallet_reset({
            "reset_date": today,
            "wallet_before_inr": cur_pw,
            "wallet_after_inr": tgt,
            "skimmed_inr": skimmed_today,
            "topup_inr": topup_today,
            "withdrawn_total_inr": withdrawn,
            "topups_total_inr": topups,
            "net_pnl_inr": round((tgt + withdrawn) - (start_pw + topups), 2),
            "max_slots": eff_slots,
            "leverage": eff_lev,
            "notes": action_note,
        })
    except Exception:
        pass
    return True, action_note, saved


def sync_setup_from_main(reset_paper_wallet: bool = False) -> tuple[bool, str, dict]:
    """
    Mirrors Main's exact live setup (Funds/Wallet Balance, Single-Trade Margin, Leverage, and
    Strategy Mode) from the shared Google Sheet into Experiment (Backtest Lab).
    Staging is strictly isolated with a fixed ₹3,00,000 Paper Wallet (3 slots • 10x) and never syncs from Main.
    """
    if is_staging_environment():
        return (
            False,
            "Staging uses a fixed ₹3,00,000 Paper Wallet (3 slots • 10x) and does not sync from Main live wallet.",
            get_autotrade_config(),
        )
    try:
        import sheets_logger as _sl
        main_setup = _sl.load_main_live_setup_from_sheet(force_refresh=True)
        if not isinstance(main_setup, dict):
            return False, "Could not load Main live setup from Google Sheet (`_AutoTrade_State` / `_Live_Account_Sync`).", {}
        cfg = get_autotrade_config()
        today = get_box_trading_day_str()
        now_s = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
        m_wallet = float(main_setup.get("wallet_balance_inr", 0.0) or 0.0)
        m_margin = float(main_setup.get("single_trade_margin_inr", 0.0) or 0.0)
        m_custom = bool(main_setup.get("user_custom_margin", False))
        m_lev = int(main_setup.get("leverage", 10) or 10)
        m_mode = str(main_setup.get("autotrade_strategy_mode") or "box_plus_ema50_200_regime")

        updates = {
            "autotrade_strategy_mode": m_mode,
            "leverage": m_lev,
            "user_custom_margin": m_custom,
            "synced_from_main_at": now_s,
        }
        if m_wallet > 0:
            updates["wallet_balance_inr"] = round(m_wallet, 2)
        if m_margin > 0:
            updates["single_trade_margin_inr"] = round(m_margin, 2)
        elif m_wallet > 0:
            updates["single_trade_margin_inr"] = round(m_wallet * TRADE_ALLOCATION_FRACTION, 2)

        cur_pw = float(cfg.get("paper_wallet_inr", 0.0) or 0.0)
        if m_wallet > 0 and (reset_paper_wallet or cur_pw <= 0):
            updates["paper_wallet_inr"] = round(m_wallet, 2)
            updates["paper_starting_wallet_inr"] = round(m_wallet, 2)
            updates["paper_daily_start_wallet"] = {"date": today, "inr": round(m_wallet, 2)}
            updates["paper_realized_pnl_inr"] = 0.0
            updates["daily_loss_stop_hit"] = ""
            updates["daily_session_locked_day"] = ""
            updates["daily_session_locked_reason"] = ""

        saved = save_autotrade_config(updates)
        return True, (
            f"Synced from Main: Wallet ₹{m_wallet:,.2f} | Margin ₹{updates.get('single_trade_margin_inr', m_margin):,.2f} "
            f"@ {m_lev}x | Mode `{m_mode}`"
        ), saved
    except Exception as e:
        return False, f"Sync from Main failed: {e}", {}


def _get_deployment_id() -> str:
    """
    Identifies this deployment ('main' / 'staging' / 'Experiment') so tiers never share AutoTrade state.
    Only active on Streamlit Cloud (/mount/src/...) so local runs and tests never touch the shared Google Sheet.
    """
    env_id = str(os.getenv("APP_DEPLOYMENT_ID", "") or "").strip()
    if env_id:
        return env_id
    here = os.path.dirname(os.path.abspath(__file__))
    if not here.replace("\\", "/").startswith("/mount/src/"):
        return ""
    return get_git_branch_name()


def _restore_autotrade_state_once() -> None:
    """On a fresh container (no local config file yet), restore durable AutoTrade state from the Google Sheet once."""
    if _PERSIST.get("autotrade_state_restore_done"):
        return
    _PERSIST["autotrade_state_restore_done"] = True
    dep_id = _get_deployment_id()
    if not dep_id or os.path.exists(AUTOTRADE_CONFIG_FILE):
        return
    try:
        import sheets_logger as _sl
        saved = _sl.load_autotrade_state_from_sheet(dep_id)
        if isinstance(saved, dict) and saved:
            restored = {k: saved[k] for k in _DURABLE_AUTOTRADE_KEYS if k in saved}
            if restored:
                os.makedirs(os.path.dirname(AUTOTRADE_CONFIG_FILE), exist_ok=True)
                with open(AUTOTRADE_CONFIG_FILE, "w", encoding="utf-8") as fh:
                    json.dump(restored, fh, indent=2)
                print(f"[AutoTrade State] Restored from Google Sheet for '{dep_id}': {restored}")
    except Exception as e:
        print(f"[AutoTrade State Restore Notice]: {e}")


_AUTOTRADE_STATE_PERSIST_LOCK = _threading.Lock()
_AUTOTRADE_STATE_PENDING: dict[str, dict] = {}


def _persist_autotrade_state_bg(cfg: dict, sync: bool = False) -> None:
    """Writes durable AutoTrade keys for this deployment to the Google Sheet (serialized latest-snapshot)."""
    dep_id = _get_deployment_id()
    if not dep_id:
        return
    state = {k: cfg.get(k) for k in _DURABLE_AUTOTRADE_KEYS if k in cfg}
    _AUTOTRADE_STATE_PENDING[dep_id] = state

    def _worker():
        with _AUTOTRADE_STATE_PERSIST_LOCK:
            latest = _AUTOTRADE_STATE_PENDING.get(dep_id)
            if latest is None:
                return
            try:
                import sheets_logger as _sl
                _sl.save_autotrade_state_to_sheet(dep_id, latest)
            except Exception:
                pass

    if sync:
        _worker()
    else:
        _threading.Thread(target=_worker, daemon=True, name="AutoTradeStatePersist").start()


_UI_SYNCED_AUTOTRADE_KEYS = (
    "enabled",
    "box_autotrade_enabled",
    "manual_trade_enabled",
    "gcp_daemon_auto_update",
    "email_alerts_enabled",
    "autotrade_strategy_mode",
    "max_concurrent_trades",
    "daily_profit_target_pct",
    "daily_loss_limit_pct",
    "strategy_tuning",
    "one_trade_per_day",
    "daily_session_enabled",
    "daily_target_pct",
    "daily_loss_pct",
    "session_risk_frac",
    "fixed_risk_sizing_enabled",
    "fixed_risk_pct",
    "box_fixed_risk_pct",
    "box_time_stop_hours",
    "single_trade_margin_inr",
    "user_custom_margin",
    "leverage",
    "daily_loss_stop_hit",
    "daily_session_locked_day",
    "daily_session_locked_reason",
)


def sync_durable_config_from_sheet(deployment_id: str | None = None, force: bool = False) -> dict:
    """
    Pulls UI-controlled AutoTrade settings (`enabled`, `manual_trade_enabled`, `strategy_tuning`,
    `email_alerts_enabled`, margin/leverage) from `_AutoTrade_State[deployment_id]` into local config
    while safely merging missing/newer remote active locks without clobbering active daemon locks or
    resurrecting locks this process just closed.
    Used by the 24/7 external GCP VM daemon (`signal_scanner.py`) so Streamlit sidebar toggles and
    failover locks take effect on the GCP VM within one 60-second scan cycle.
    """
    dep_id = str(deployment_id or _get_deployment_id() or "").strip()
    local_cfg = get_autotrade_config()
    if not dep_id:
        return local_cfg
    now_t = time.time()
    last_sync_ts = float(_PERSIST.get("last_sheet_cfg_pull_ts", 0.0) or 0.0)
    if not force and (now_t - last_sync_ts) < 45.0:
        return local_cfg
    _PERSIST["last_sheet_cfg_pull_ts"] = now_t
    try:
        import sheets_logger as _sl
        remote = _sl.load_autotrade_state_from_sheet(dep_id)
        if not isinstance(remote, dict) or not remote:
            return local_cfg
        updates = {}
        for k in _UI_SYNCED_AUTOTRADE_KEYS:
            if k in remote and remote.get(k) != local_cfg.get(k):
                updates[k] = remote.get(k)
        # Safely merge remote active_trade_locks without ever wiping local daemon locks
        # or resurrecting a lock that this process just closed/cancelled.
        local_locks = _get_active_locks_map(local_cfg)
        rem_locks = _get_active_locks_map(remote)
        if rem_locks:
            recently_cleared = _PERSIST.setdefault("recently_cleared_locks", {})
            merged_locks = {k: dict(v) for k, v in local_locks.items()}
            locks_changed = False
            for rk, rlk in rem_locks.items():
                if not isinstance(rlk, dict) or not rlk.get("pair"):
                    continue
                rem_ts = float(rlk.get("opened_ts", 0.0) or 0.0)
                if rk not in merged_locks:
                    clr_ts = float(recently_cleared.get(rk, 0.0) or 0.0)
                    if clr_ts > 0.0 and rem_ts > 0.0 and rem_ts <= (clr_ts + 2.0):
                        continue
                    merged_locks[rk] = dict(rlk)
                    locks_changed = True
                else:
                    loc_lk = merged_locks[rk]
                    loc_ts = float(loc_lk.get("opened_ts", 0.0) or 0.0)
                    loc_pair = str(loc_lk.get("pair") or str(rk).split("::")[0])
                    rem_pair = str(rlk.get("pair") or str(rk).split("::")[0])
                    loc_dir = str(loc_lk.get("direction", "")).upper()
                    rem_dir = str(rlk.get("direction", "")).upper()
                    if loc_pair == rem_pair and loc_dir == rem_dir and (loc_ts <= 0 or rem_ts <= 0 or abs(loc_ts - rem_ts) < 60.0):
                        # Only advance state forward (pending->filled or initial TP/SL False->True); never regress.
                        rem_progressed = (
                            (bool(loc_lk.get("entry1_pending", False)) and not bool(rlk.get("entry1_pending", False)))
                            or (loc_lk.get("initial_sl_set") is False and rlk.get("initial_sl_set") is True)
                            or (loc_lk.get("initial_tp_set") is False and rlk.get("initial_tp_set") is True)
                        )
                        if rem_progressed:
                            merged_locks[rk] = dict(rlk)
                            locks_changed = True
            if locks_changed and merged_locks:
                updates["active_trade_locks"] = merged_locks
                updates["active_trade_lock"] = max(merged_locks.values(), key=lambda x: float(x.get("opened_ts", 0.0) or 0.0))
        if updates:
            # Write directly to local cache without echoing back to Sheet (prevents ping-pong writes)
            merged = dict(local_cfg)
            merged.update(updates)
            merged["updated_at"] = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
            os.makedirs(os.path.dirname(AUTOTRADE_CONFIG_FILE), exist_ok=True)
            with open(AUTOTRADE_CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(merged, f, indent=2)
            _AUTOTRADE_CFG_MEM_CACHE["data"] = dict(merged)
            _AUTOTRADE_CFG_MEM_CACHE["mtime"] = os.path.getmtime(AUTOTRADE_CONFIG_FILE)
            return merged
    except Exception as _sc_e:
        print(f"[Sheet Config Pull Notice] ({dep_id}): {_sc_e}")
    return local_cfg


def reconcile_local_locks_from_sheet_if_flat(deployment_id: str | None = None) -> list[str]:
    """
    Reconciles local UI live AutoTrade locks against remote `_AutoTrade_State[deployment_id]`
    without writing back to Google Sheets:
      1. If CoinDCX positions (fresh < 120s) AND remote `_AutoTrade_State` confirm 0 open positions/locks,
         clears stale non-manual live locks older than 90s locally.
      2. If remote `_AutoTrade_State` holds a filled/updated lock (`entry1_pending=False` or initial TP/SL set)
         where local UI still holds a stale pending lock, syncs the progressed lock locally.
      3. Drops stale non-manual local locks removed by the GCP VM (when not present in CoinDCX positions & >=90s)
         and hydrates missing non-manual live locks created by the GCP VM so the UI banner stays in sync.
    """
    if is_staging_environment() or is_experiment_environment():
        return []
    dep_id = str(deployment_id or _get_deployment_id() or "main").strip()
    if not dep_id:
        return []
    local_cfg = get_autotrade_config()
    locks_map = _get_active_locks_map(local_cfg)
    cached_pos = _ACTIVE_POSITIONS_CACHE.get("data")
    last_ok_ts = float(_ACTIVE_POSITIONS_CACHE.get("last_ok_ts", 0.0) or 0.0)
    if not (isinstance(cached_pos, list) and (time.time() - last_ok_ts) < 120.0):
        return []
    try:
        import sheets_logger as _sl
        remote = _sl.load_autotrade_state_from_sheet(dep_id)
    except Exception as _rec_err:
        print(f"[Lock Reconcile Sheet Load Error] ({dep_id}): {_rec_err}")
        return []
    if not isinstance(remote, dict):
        return []
    rem_locks = _get_active_locks_map(remote)
    if not locks_map and not rem_locks:
        return []
    if not rem_locks:
        if len(cached_pos) != 0:
            return []
        now_r = time.time()
        cleared: list[str] = []
        for l_key, lk in list(locks_map.items()):
            if not isinstance(lk, dict):
                continue
            is_manual_lk = bool(lk.get("is_manual", False)) or ("manual" in str(lk.get("mode") or "").lower())
            if not bool(lk.get("is_live_exchange", False)) or is_manual_lk:
                continue
            lk_ts = float(lk.get("opened_ts", 0.0) or 0.0)
            if lk_ts > 0 and (now_r - lk_ts) >= 90.0:
                clear_autotrade_active_lock(l_key, sync_sheet=False, persist_sheet=False)
                cleared.append(str(l_key))
        return cleared

    now_r = time.time()
    cached_pos_pairs = {str(p.get("pair")) for p in cached_pos if isinstance(p, dict) and p.get("pair")}
    updated_keys: list[str] = []
    merged_locks = {k: dict(v) for k, v in locks_map.items()}

    # 1. Remove local non-manual live locks already closed/cancelled on GCP VM, or advance stale pending locks
    for l_key, lk in list(locks_map.items()):
        if not isinstance(lk, dict):
            continue
        is_manual_lk = bool(lk.get("is_manual", False)) or ("manual" in str(lk.get("mode") or "").lower())
        if not bool(lk.get("is_live_exchange", False)) or is_manual_lk:
            continue
        loc_pair = str(lk.get("pair") or str(l_key).split("::")[0])
        rem_lk = rem_locks.get(l_key)
        if not isinstance(rem_lk, dict):
            lk_ts = float(lk.get("opened_ts", 0.0) or 0.0)
            if loc_pair not in cached_pos_pairs and lk_ts > 0 and (now_r - lk_ts) >= 90.0:
                merged_locks.pop(l_key, None)
                updated_keys.append(str(l_key))
            continue
        rem_pair = str(rem_lk.get("pair") or str(l_key).split("::")[0])
        loc_dir = str(lk.get("direction", "")).upper()
        rem_dir = str(rem_lk.get("direction", "")).upper()
        if loc_pair == rem_pair and loc_dir == rem_dir:
            rem_progressed = (
                (bool(lk.get("entry1_pending", False)) and not bool(rem_lk.get("entry1_pending", False)))
                or (lk.get("initial_sl_set") is False and rem_lk.get("initial_sl_set") is True)
                or (lk.get("initial_tp_set") is False and rem_lk.get("initial_tp_set") is True)
            )
            if rem_progressed:
                merged_locks[l_key] = dict(rem_lk)
                updated_keys.append(str(l_key))

    # 2. Hydrate missing non-manual live locks created by the GCP VM into local UI state
    for r_key, r_lk in rem_locks.items():
        if r_key in merged_locks or not isinstance(r_lk, dict) or not r_lk.get("pair"):
            continue
        r_is_manual = bool(r_lk.get("is_manual", False)) or ("manual" in str(r_lk.get("mode") or "").lower())
        if bool(r_lk.get("is_live_exchange", False)) and not r_is_manual:
            merged_locks[r_key] = dict(r_lk)
            updated_keys.append(str(r_key))

    if updated_keys:
        next_primary = (
            max(merged_locks.values(), key=lambda x: float(x.get("opened_ts", 0.0) or 0.0))
            if merged_locks else None
        )
        save_autotrade_config(
            {"active_trade_lock": next_primary, "active_trade_locks": merged_locks},
            sync_sheet=False,
            persist_sheet=False,
        )
    return updated_keys


def get_autotrade_config() -> dict:
    """
    Loads persistent AutoTrade & Single-Trade Margin settings shared between the Streamlit UI
    and the 24/7 background monitor daemon in 0ms (never makes network or recursive balance calls).
    Immediately terminates any obsolete pre-v3 background daemon threads from earlier @st.cache_resource runs.
    On a fresh Streamlit Cloud container, durable keys (AutoTrade ON/OFF etc.) are restored once from the Google Sheet.
    """
    _check_and_kill_obsolete_daemon()
    _restore_autotrade_state_once()

    _is_stg = is_staging_environment()
    _is_exp = is_experiment_environment()
    _eff_alloc = get_effective_allocation_fraction()
    default_cfg = {
        "enabled": False,
        "box_autotrade_enabled": False,
        "manual_trade_enabled": False,
        "gcp_daemon_auto_update": True,
        "paper_autotrade_enabled": True if _is_stg else False,
        "email_alerts_enabled": False if (_is_stg or _is_exp) else True,
        "paper_only": (_is_stg or _is_exp),
        "autotrade_strategy_mode": "box_plus_ema50_200_regime",
        "fixed_risk_sizing_enabled": False,
        "fixed_risk_pct": DEFAULT_FIXED_RISK_PCT,
        "box_fixed_risk_pct": DEFAULT_BOX_FIXED_RISK_PCT,
        "daily_session_locked_day": "",
        "daily_session_locked_reason": "",
        "max_concurrent_trades": STAGING_MAX_CONCURRENT_TRADES if _is_stg else MAX_CONCURRENT_TRADES,
        "daily_profit_target_pct": DEFAULT_DAILY_PROFIT_TARGET_PCT,
        "daily_loss_limit_pct": DEFAULT_DAILY_LOSS_LIMIT_PCT,
        "box_time_stop_hours": DEFAULT_BOX_TIME_STOP_HOURS,
        "daily_session_enabled": False,
        "one_trade_per_day": False,
        "daily_target_pct": DEFAULT_DAILY_TARGET_PCT,
        "daily_loss_pct": DEFAULT_DAILY_LOSS_PCT,
        "session_risk_frac": DEFAULT_SESSION_RISK_FRAC,
        "wallet_balance_inr": STAGING_DAILY_RESET_WALLET_INR if _is_stg else DEFAULT_WALLET_INR,
        "single_trade_margin_inr": round(STAGING_DAILY_RESET_WALLET_INR * _eff_alloc, 2) if _is_stg else round(DEFAULT_WALLET_INR * _eff_alloc, 2),
        "user_custom_margin": False,
        "leverage": STAGING_DEFAULT_LEVERAGE if _is_stg else DEFAULT_LEVERAGE,
        "one_crypto_at_a_time": True,
        "high_vol_scan_enabled": True,
        "active_trade_lock": None,
        "active_trade_locks": {},
        "history": [],
        "updated_at": "",
    }
    if _is_stg:
        default_cfg["paper_wallet_inr"] = STAGING_DAILY_RESET_WALLET_INR
        default_cfg["paper_starting_wallet_inr"] = STAGING_DAILY_RESET_WALLET_INR
        default_cfg["paper_withdrawn_inr"] = 0.0
        default_cfg["paper_topups_inr"] = 0.0
    try:
        if os.path.exists(AUTOTRADE_CONFIG_FILE):
            mtime = os.path.getmtime(AUTOTRADE_CONFIG_FILE)
            cached_data = _AUTOTRADE_CFG_MEM_CACHE.get("data")
            if isinstance(cached_data, dict) and _AUTOTRADE_CFG_MEM_CACHE.get("mtime") == mtime:
                res = dict(default_cfg)
                res.update(cached_data)
                res["paper_only"] = (_is_stg or _is_exp)
                sm_c = float(res.get("single_trade_margin_inr", 0) or 0)
                if _is_stg:
                    wb_c = float(res.get("paper_wallet_inr", 0.0) or res.get("wallet_balance_inr", STAGING_DAILY_RESET_WALLET_INR) or STAGING_DAILY_RESET_WALLET_INR)
                    if sm_c <= 0 or not res.get("user_custom_margin"):
                        res["single_trade_margin_inr"] = round(wb_c * _eff_alloc, 2)
                else:
                    wb_c = float(res.get("wallet_balance_inr", DEFAULT_WALLET_INR) or DEFAULT_WALLET_INR)
                    if sm_c <= 0 or sm_c in (15762.39, 250000.0, 100000.0) or not res.get("user_custom_margin"):
                        res["single_trade_margin_inr"] = round(wb_c * _eff_alloc, 2)
                return res
            with open(AUTOTRADE_CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                if isinstance(saved, dict):
                    _AUTOTRADE_CFG_MEM_CACHE["data"] = dict(saved)
                    _AUTOTRADE_CFG_MEM_CACHE["mtime"] = mtime
                    default_cfg.update(saved)
                    default_cfg["paper_only"] = (_is_stg or _is_exp)
                    sm_val = float(default_cfg.get("single_trade_margin_inr", 0) or 0)
                    if _is_stg:
                        wb = float(default_cfg.get("paper_wallet_inr", 0.0) or default_cfg.get("wallet_balance_inr", STAGING_DAILY_RESET_WALLET_INR) or STAGING_DAILY_RESET_WALLET_INR)
                        if sm_val <= 0 or not default_cfg.get("user_custom_margin"):
                            default_cfg["single_trade_margin_inr"] = round(wb * _eff_alloc, 2)
                    else:
                        wb = float(default_cfg.get("wallet_balance_inr", DEFAULT_WALLET_INR) or DEFAULT_WALLET_INR)
                        if sm_val <= 0 or sm_val in (15762.39, 250000.0, 100000.0) or not default_cfg.get("user_custom_margin"):
                            default_cfg["single_trade_margin_inr"] = round(wb * _eff_alloc, 2)
    except Exception:
        pass
    return default_cfg


def save_autotrade_config(updates: dict, sync_sheet: bool = False, persist_sheet: bool = True) -> dict:
    """Saves updated AutoTrade settings to .cache/autotrade_config.json without triggering any API calls."""
    cfg = get_autotrade_config()
    updates = dict(updates or {})
    if "active_trade_lock" in updates and "active_trade_locks" not in updates:
        lk_upd = updates.get("active_trade_lock")
        if isinstance(lk_upd, dict) and lk_upd.get("pair"):
            cur_map = dict(_get_active_locks_map(cfg))
            _lk_map_key = str(lk_upd.get("lock_key") or lk_upd["pair"])
            cur_map[_lk_map_key] = dict(lk_upd)
            updates["active_trade_locks"] = cur_map
        # Note: passing active_trade_lock=None without active_trade_locks must NOT wipe multi-slot active_trade_locks
        # (use clear_autotrade_active_lock() to remove individual/all locks safely).
    durable_changed = bool(persist_sheet) and any(k in updates and updates.get(k) != cfg.get(k) for k in _DURABLE_AUTOTRADE_KEYS)
    cfg.update(updates)
    if durable_changed:
        _persist_autotrade_state_bg(cfg, sync=bool(sync_sheet))
    cfg["updated_at"] = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    try:
        os.makedirs(os.path.dirname(AUTOTRADE_CONFIG_FILE), exist_ok=True)
        with open(AUTOTRADE_CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        _AUTOTRADE_CFG_MEM_CACHE["data"] = dict(cfg)
        _AUTOTRADE_CFG_MEM_CACHE["mtime"] = os.path.getmtime(AUTOTRADE_CONFIG_FILE)
    except Exception as e:
        print(f"[AutoTrade Config Save Notice]: {e}")
    return cfg


def clear_autotrade_active_lock(pair: str = None, sync_sheet: bool = False, persist_sheet: bool = True) -> dict:
    """Clears `pair` from `active_trade_locks` (or clears ALL active locks when `pair` is None)."""
    try:
        cfg = get_autotrade_config()
        locks_map = _get_active_locks_map(cfg)
        hist = list(cfg.get("history") or [])
        target_pairs = [str(pair)] if pair else list(locks_map.keys())
        recently_cleared = _PERSIST.setdefault("recently_cleared_locks", {})
        for p_pair in target_pairs:
            prev_lock = locks_map.pop(p_pair, None)
            p_ts = float((prev_lock or {}).get("opened_ts", 0.0) or 0.0)
            if persist_sheet:
                recently_cleared[str(p_pair)] = max(
                    float(recently_cleared.get(str(p_pair), 0.0) or 0.0),
                    p_ts if p_ts > 0 else time.time(),
                )
            for h in hist:
                if isinstance(h, dict) and h.get("pair") == p_pair:
                    if p_ts <= 0 or abs(float(h.get("opened_ts", 0.0) or 0.0) - p_ts) < 5.0:
                        h["closed"] = True
            try:
                if "::" not in str(p_pair):
                    import signal_monitor as _sm_clr
                    _sm_clr.clear_mtf_position_state(p_pair)
            except Exception:
                pass
        next_primary = (
            max(locks_map.values(), key=lambda x: float(x.get("opened_ts", 0.0) or 0.0))
            if locks_map else None
        )
        return save_autotrade_config({
            "active_trade_lock": next_primary,
            "active_trade_locks": locks_map,
            "history": hist[:30],
        }, sync_sheet=bool(sync_sheet), persist_sheet=bool(persist_sheet))
    except Exception:
        pass
    return save_autotrade_config(
        {"active_trade_lock": None, "active_trade_locks": {}},
        sync_sheet=bool(sync_sheet),
        persist_sheet=bool(persist_sheet),
    )


_CANCEL_SENTINEL_OIDS = {
    "",
    "CONFIRMED",
    "DAEMON_50PCT_REDUCE_AT_TP1",
    "BOX_SINGLE_TP_ONLY",
    "MTF_SPLIT_4H_1D",
    "FIXED_RR_FULL_TP2",
    "STRATEGY3_FULL_RUNNER_SL_RATCHET",
    "FULL_RUNNER_SL_RATCHET_AT_TP1",
}


def cancel_coindcx_open_entry_orders(
    pair: str,
    order_id: str = None,
    side: str = None,
    cancel_all_for_pair: bool = False,
) -> int:
    """
    Cancels CoinDCX resting order(s) for `pair` WITHOUT accidentally sweeping unrelated manual orders:
      - If `order_id` is explicitly provided (not None) and `cancel_all_for_pair=False`:
          * Empty string or daemon sentinel (e.g. unused `entry2_order_id == ""`) -> safe NO-OP (returns 0).
          * Real CoinDCX order ID -> cancels ONLY that exact `order_id` (NEVER sweeps other open limit orders!).
      - Only sweeps open limit orders on `pair` when `cancel_all_for_pair=True` (e.g. position exit)
        or `order_id is None` (explicit AutoTrade sweep).
    """
    if _is_paper_only_env():
        return 0
    cancelled = 0
    side_filter = str(side).lower().strip() if side else None
    try:
        if order_id is not None and not cancel_all_for_pair:
            oid_clean = str(order_id).strip()
            if oid_clean in _CANCEL_SENTINEL_OIDS:
                return 0
            res, _ = _send_coindcx_signed_request(
                "POST",
                "https://api.coindcx.com/exchange/v1/derivatives/futures/orders/cancel",
                {"id": oid_clean, "timestamp": int(round(time.time() * 1000))},
            )
            if res is not None and res.status_code == 200:
                cancelled += 1
                _bump_open_orders_version()
            return cancelled

        if order_id is not None:
            oid_clean = str(order_id).strip()
            if oid_clean and oid_clean not in _CANCEL_SENTINEL_OIDS:
                res, _ = _send_coindcx_signed_request(
                    "POST",
                    "https://api.coindcx.com/exchange/v1/derivatives/futures/orders/cancel",
                    {"id": oid_clean, "timestamp": int(round(time.time() * 1000))},
                )
                if res is not None and res.status_code == 200:
                    cancelled += 1

        open_orders = fetch_coindcx_open_orders() or []
        for o in open_orders:
            o_id = o.get("id")
            o_pair = o.get("pair")
            o_stage = o.get("stage", "")
            o_side = str(o.get("side", "")).lower().strip()
            o_type = str(o.get("order_type", "")).lower()
            if o_id and o_pair == pair and (cancel_all_for_pair or (o_stage != "tpsl_exit" and "limit" in o_type)):
                if side_filter and o_side and o_side != side_filter:
                    continue
                res, _ = _send_coindcx_signed_request(
                    "POST",
                    "https://api.coindcx.com/exchange/v1/derivatives/futures/orders/cancel",
                    {"id": str(o_id), "timestamp": int(round(time.time() * 1000))},
                )
                if res is not None and res.status_code == 200:
                    cancelled += 1
    except Exception as e:
        print(f"[Cancel Unfilled Entry 2 Notice]: {e}")
    if cancelled > 0:
        _bump_open_orders_version()
    return cancelled


def normalize_two_entry_runner_levels(
    pair: str,
    direction: str,
    entry1_px: float,
    entry2_px: float = None,
    tp1_px: float = None,
    tp2_px: float = None,
    sl_px: float = None,
    live_px: float = None,
    levels: dict = None,
) -> dict:
    """
    Guarantees that Entry 1, Entry 2 @ Sweep, TP1 (50% Book), TP2 (50% Runner), and Catastrophe SL
    are strictly on the valid side of both Entry 1 and current live market price so CoinDCX
    never rejects `create_tpsl` or resting Limit Orders when price is outside prior-day [SL, SH].
    """
    is_long = str(direction).upper() in ("BUY", "LONG")
    e1 = float(entry1_px or live_px or 0.0)
    cur_p = float(live_px or e1)
    if e1 <= 0:
        e1 = cur_p
    has_explicit_e2 = (entry2_px is not None) and (float(entry2_px or 0.0) > 0.0)

    if is_long:
        high_ref = max(e1, cur_p) if cur_p > 0 else e1
        low_ref = min(e1, cur_p) if cur_p > 0 else e1

        has_box_ctx = isinstance(levels, dict) and bool(levels.get("SL") or levels.get("MID"))
        use_sweep_anchor = has_explicit_e2 or has_box_ctx
        sl_sweep_ref = float(entry2_px if has_explicit_e2 else ((levels.get("SL") if levels else 0.0) or 0.0))
        if use_sweep_anchor and (sl_sweep_ref <= 0 or sl_sweep_ref >= low_ref * 0.9992):
            sl_sweep_ref = low_ref * 0.992
        cand_e2 = sl_sweep_ref if has_explicit_e2 else 0.0

        cand_sl = float(sl_px or 0.0)
        min_long_anchor = min(low_ref, sl_sweep_ref) if (use_sweep_anchor and sl_sweep_ref > 0) else low_ref
        if cand_sl <= 0 or cand_sl >= min_long_anchor * 0.999:
            cand_sl = (min_long_anchor if use_sweep_anchor else low_ref * 0.992) * 0.995

        cand_tp2 = float(tp2_px or (levels.get("RH") if levels else 0.0) or 0.0)
        cand_tp1 = float(tp1_px or 0.0)
        if isinstance(levels, dict) and levels.get("MID"):
            _m = float(levels.get("MID", 0.0) or 0.0)
            _e50 = float(levels.get("EMA50_15m") or _get_live_15m_ema50(pair, _m))
            _rh = cand_tp2 if cand_tp2 > high_ref * 1.008 else float(levels.get("RH", high_ref * 1.02) or (high_ref * 1.02))
            _smart_tp1, _ = _select_smart_hybrid_box_tp1("BUY", high_ref, _m, _e50, _rh)
            if cand_tp1 <= high_ref * 1.0059:
                cand_tp1 = _smart_tp1
        elif cand_tp1 <= high_ref * 1.0059:
            cand_tp1 = (high_ref + cand_tp2) / 2.0 if cand_tp2 > high_ref * 1.012 else high_ref * 1.012

        if cand_tp2 <= cand_tp1 * 1.002:
            cand_tp2 = max(cand_tp1 * 1.012, high_ref * 1.024)
    else:
        low_ref = min(e1, cur_p) if cur_p > 0 else e1
        high_ref = max(e1, cur_p) if cur_p > 0 else e1

        has_box_ctx = isinstance(levels, dict) and bool(levels.get("SH") or levels.get("MID"))
        use_sweep_anchor = has_explicit_e2 or has_box_ctx
        sh_sweep_ref = float(entry2_px if has_explicit_e2 else ((levels.get("SH") if levels else 0.0) or 0.0))
        if use_sweep_anchor and (sh_sweep_ref <= 0 or sh_sweep_ref <= high_ref * 1.0008):
            sh_sweep_ref = high_ref * 1.008
        cand_e2 = sh_sweep_ref if has_explicit_e2 else 0.0

        cand_sl = float(sl_px or 0.0)
        max_short_anchor = max(high_ref, sh_sweep_ref) if (use_sweep_anchor and sh_sweep_ref > 0) else high_ref
        if cand_sl <= 0 or cand_sl <= max_short_anchor * 1.001:
            cand_sl = (max_short_anchor if use_sweep_anchor else high_ref * 1.008) * 1.005

        cand_tp2 = float(tp2_px or (levels.get("RL") if levels else 0.0) or 0.0)
        cand_tp1 = float(tp1_px or 0.0)
        if isinstance(levels, dict) and levels.get("MID"):
            _m = float(levels.get("MID", 0.0) or 0.0)
            _e50 = float(levels.get("EMA50_15m") or _get_live_15m_ema50(pair, _m))
            _rl = cand_tp2 if (0 < cand_tp2 < low_ref * 0.992) else float(levels.get("RL", low_ref * 0.98) or (low_ref * 0.98))
            _smart_tp1, _ = _select_smart_hybrid_box_tp1("SELL", low_ref, _m, _e50, _rl)
            if cand_tp1 <= 0 or cand_tp1 >= low_ref * 0.9941:
                cand_tp1 = _smart_tp1
        elif cand_tp1 <= 0 or cand_tp1 >= low_ref * 0.9941:
            cand_tp1 = (low_ref + cand_tp2) / 2.0 if (0 < cand_tp2 < low_ref * 0.988) else low_ref * 0.988

        if cand_tp2 <= 0 or cand_tp2 >= cand_tp1 * 0.998:
            cand_tp2 = min(cand_tp1 * 0.988, low_ref * 0.976)

    return {
        "entry": round_asset_price(e1),
        "entry2_sweep": round_asset_price(cand_e2, e1) if cand_e2 > 0 else 0.0,
        "tp1": round_asset_price(cand_tp1, e1),
        "tp2": round_asset_price(cand_tp2, e1),
        "stop_loss": round_asset_price(cand_sl, e1),
    }


def sync_full_2entry_runner_to_position(
    pair: str,
    direction: str = None,
    entry1_px: float = None,
    entry2_px: float = None,
    tp1_px: float = None,
    tp2_px: float = None,
    sl_px: float = None,
    total_margin_inr: float = 20000.0,
    leverage: int = 10,
    usd_inr: float = None,
    strategy_id: str = "box_theory",
    set_sl: bool = True,
    is_manual: bool = False,
    register_lock: bool = True,
    single_tp_only: bool = False,
    matched_pos_override: dict | None = None,
) -> tuple[bool, str, dict]:
    """
    Synchronizes all components of the Smart Hybrid setup onto an active CoinDCX position:
      1. Position Bracket TP = TP2 (Runner) & SL = Catastrophe SL via `update_coindcx_position_tpsl`.
      2. TP1 50% Partial Book resting opposite-side Limit Order (`0.5 * pos_qty` @ `tp1_px`) for Strategy 1 & 2
         (Strategy 3 `ema9_retest` keeps 100% Full Runner and ratchets SL at TP1).
      3. Entry 2 / Trade 2 resting same-side Limit Order (`50%` of `total_margin_inr` @ `entry2_px`) for Strategy 1
         (Strategy 2 & 3 use Single Entry with `entry2_px == 0`).
      4. App Trade Lock registration so the 24/7 daemon manages TP1 -> Cancel Entry 2 -> Ratchet SL -> Smart Hybrid Runner.
    """
    u_inr = float(usd_inr or get_coindcx_live_usdt_inr_rate())
    positions = fetch_coindcx_active_positions(force_refresh=True)
    matched_pos = next((p for p in positions if p.get("pair") == pair), None)
    if (not matched_pos or not matched_pos.get("id")) and isinstance(matched_pos_override, dict) and matched_pos_override.get("id"):
        matched_pos = matched_pos_override
    if not matched_pos or not matched_pos.get("id"):
        return False, f"No active position found on CoinDCX for {pair} yet.", {}

    pos_id = matched_pos["id"]
    pos_dir = str(direction or matched_pos.get("direction", "LONG")).upper()
    is_long = pos_dir in ("LONG", "BUY")
    side = "BUY" if is_long else "SELL"
    opp_side = "SELL" if is_long else "BUY"
    pos_qty = float(matched_pos.get("quantity", 0.0) or 0.0)
    pos_entry = float(matched_pos.get("entry_price", 0.0) or entry1_px or 0.0)
    pos_mark = float(matched_pos.get("mark_price", pos_entry) or pos_entry)
    pos_lev = int(round(float(matched_pos.get("leverage") or leverage or 10)))

    strat_id = str(strategy_id or "box_theory").strip() or "box_theory"
    is_fixed_rr = (strat_id == "box_fixed_rr")
    is_mtf_split = (strat_id == "mtf_ema50_1d_4h_1h")
    is_single_tp_box = bool(single_tp_only) and (not is_fixed_rr) and (not is_mtf_split)
    has_second_entry = (strat_id == "box_theory") and (not is_single_tp_box) and (entry2_px is not None and float(entry2_px or 0.0) > 0.0)
    use_full_s3_runner = (strat_id == "ema9_retest")

    levels = None
    if strat_id == "box_theory" and not is_single_tp_box:
        try:
            levels = calculate_daily_box_levels(pair)
        except Exception:
            pass

    if (is_mtf_split or is_single_tp_box) and sl_px and float(sl_px) > 0 and (tp2_px or tp1_px):
        e1_val = format_order_price(pair, pos_entry)
        e2_val = 0.0
        sl_val = format_order_price(pair, float(sl_px))
        tp2_val = format_order_price(pair, float(tp2_px or tp1_px))
        tp1_val = tp2_val if is_single_tp_box else format_order_price(pair, float(tp1_px or tp2_val))
        norm = {"entry": e1_val, "entry2_sweep": 0.0, "tp1": tp1_val, "tp2": tp2_val, "stop_loss": sl_val}
    elif is_fixed_rr:
        e1_val = format_order_price(pair, pos_entry)
        e2_val = 0.0
        _raw_sl = float(sl_px or 0.0)
        _valid_sl = (_raw_sl > 0) and ((_raw_sl < pos_entry) if is_long else (_raw_sl > pos_entry))
        if _valid_sl:
            sl_val = format_order_price(pair, _raw_sl)
            _sl_d = abs(pos_entry - sl_val)
            import strategies as _strat_rr
            _rr_live = float(getattr(_strat_rr, "BOX_FIXED_RR_MULT", 3.0) or 3.0)
            _tp_raw = (pos_entry + _rr_live * _sl_d) if is_long else max(1e-8, pos_entry - _rr_live * _sl_d)
            tp2_val = format_order_price(pair, _tp_raw)
            tp1_val = tp2_val
        else:
            norm_fb = normalize_two_entry_runner_levels(
                pair=pair, direction=pos_dir, entry1_px=pos_entry, entry2_px=None,
                tp1_px=tp1_px, tp2_px=tp2_px, sl_px=sl_px, live_px=pos_mark, levels=None,
            )
            sl_val = norm_fb["stop_loss"]
            tp2_val = format_order_price(pair, float(tp2_px or norm_fb["tp2"]))
            tp1_val = tp2_val
        norm = {"entry": e1_val, "entry2_sweep": 0.0, "tp1": tp1_val, "tp2": tp2_val, "stop_loss": sl_val}
    else:
        norm = normalize_two_entry_runner_levels(
            pair=pair,
            direction=pos_dir,
            entry1_px=pos_entry,
            entry2_px=entry2_px if has_second_entry else None,
            tp1_px=tp1_px,
            tp2_px=tp2_px,
            sl_px=sl_px,
            live_px=pos_mark,
            levels=levels,
        )
        e1_val = norm["entry"]
        e2_val = norm["entry2_sweep"] if has_second_entry else 0.0
        tp1_val = norm["tp1"]
        tp2_val = norm["tp2"]
        sl_val = format_order_price(pair, float(sl_px)) if (not has_second_entry and sl_px and float(sl_px) > 0) else norm["stop_loss"]

    status_parts = []
    details = {"normalized_levels": norm}

    # 1. Attach Position TP (TP2 Runner) and initial SL ONCE on the active position
    _sl_to_send = sl_val if set_sl else None
    tpsl_ok, tpsl_msg = update_coindcx_position_tpsl(pos_id, tp_price=tp2_val, sl_price=_sl_to_send, pair=pair)
    details["tpsl_ok"] = tpsl_ok
    details["tpsl_msg"] = tpsl_msg
    if set_sl:
        status_parts.append(f"Bracket TP2=${tp2_val} & SL=${sl_val}: {'Set' if tpsl_ok else tpsl_msg}")
    else:
        status_parts.append(f"Bracket TP2=${tp2_val} (Initial SL already set once): {'Set' if tpsl_ok else tpsl_msg}")

    # Inspect existing open limit orders for this pair so we don't duplicate
    open_orders = fetch_coindcx_open_orders() or []
    existing_same_side_limit = None
    existing_opp_side_limit = None
    for o in open_orders:
        if o.get("pair") == pair and o.get("stage") != "tpsl_exit" and "limit" in str(o.get("order_type", "")).lower():
            o_side = str(o.get("side", "")).upper()
            if o_side == side and not existing_same_side_limit:
                existing_same_side_limit = o
            elif o_side == opp_side and not existing_opp_side_limit:
                existing_opp_side_limit = o

    # 2. Place TP1 (50% Partial Book) opposite-side Limit Order if not already open (Strategy 3, Box Fixed 1:3 R:R, Single-TP Broken Box & MTF Split managed dynamically)
    tp1_order_id = ""
    _skip_tp1_lim = use_full_s3_runner or is_fixed_rr or is_mtf_split or is_single_tp_box
    tp1_qty = format_order_quantity(pair, pos_qty * 0.5) if (not _skip_tp1_lim) else 0.0
    if (not _skip_tp1_lim) and (tp1_qty * tp1_val * u_inr) < 2448.0 and (pos_qty * tp1_val * u_inr) >= 2448.0:
        tp1_qty = min(pos_qty, format_order_quantity(pair, (2500.0 / u_inr) / tp1_val))

    if is_mtf_split:
        tp1_order_id = "MTF_SPLIT_4H_1D"
        status_parts.append(f"MTF 4H/1D Split Exit Armed (50% on 2x4H 50 EMA Cross + BE -> 50% on 1D 50 EMA | 4H Swing SL ${sl_val})")
    elif is_single_tp_box:
        tp1_order_id = "BOX_SINGLE_TP_ONLY"
        status_parts.append(f"Broken-Box Single 100% TP @ ${tp2_val} (Next 30d Level • Pre-Shift 0.5% SL @ ${sl_val}, No Partial TP1)")
    elif is_fixed_rr:
        tp1_order_id = "FIXED_RR_FULL_TP2"
        status_parts.append(f"Fixed 1:3 R:R 100% Bracket TP @ ${tp2_val} (No TP1 Partial • Fixed SL @ ${sl_val}, No BE Trail)")
    elif use_full_s3_runner:
        tp1_order_id = "STRATEGY3_FULL_RUNNER_SL_RATCHET"
        status_parts.append(f"TP1 SL-Ratchet Armed @ ${tp1_val} (100% S3 Runner)")
    elif existing_opp_side_limit:
        tp1_order_id = str(existing_opp_side_limit.get("id", ""))
        status_parts.append(f"TP1 Limit ({existing_opp_side_limit.get('total_quantity')} @ ${existing_opp_side_limit.get('price')}): Already Open")
    elif tp1_qty > 0 and (tp1_qty * tp1_val * u_inr) >= 2448.0:
        ok_tp1, msg_tp1, extra_tp1 = place_coindcx_futures_order(
            pair=pair,
            side=opp_side,
            quantity=tp1_qty,
            leverage=pos_lev,
            order_type="limit_order",
            price=tp1_val,
            margin_currency="INR",
            post_only=False,
        )
        details["tp1_order"] = extra_tp1
        if ok_tp1:
            tp1_order_id = str((extra_tp1 or {}).get("order_id", ""))
            status_parts.append(f"TP1 50% Limit ({opp_side} {tp1_qty} @ ${tp1_val}): Placed")
        else:
            tp1_order_id = "DAEMON_50PCT_REDUCE_AT_TP1"
            status_parts.append(f"TP1 Limit (Daemon 50% Market Reduce Armed @ ${tp1_val})")
    else:
        tp1_order_id = "DAEMON_50PCT_REDUCE_AT_TP1"
        status_parts.append(f"TP1 (Daemon 50% Reduce Armed @ ${tp1_val})")

    # 3. Place Entry 2 / Trade 2 (50% Sweep Scale-In) same-side Limit Order if Strategy 1 (has_second_entry)
    e2_order_id = ""
    tranche_m_inr = max(float(total_margin_inr or 20000.0) * 0.5, float(matched_pos.get("locked_margin_inr", 10000.0) or 10000.0))
    qty2 = format_order_quantity(pair, ((tranche_m_inr * pos_lev) / u_inr) / e2_val) if (has_second_entry and e2_val > 0) else 0.0
    already_full_2entry_sized = bool(
        has_second_entry
        and total_margin_inr
        and float(total_margin_inr) > 0
        and (pos_qty * pos_entry * u_inr) >= (float(total_margin_inr) * pos_lev * 0.80)
    )

    if not has_second_entry:
        status_parts.append("Single Entry (100% Margin on Entry 1)")
    elif already_full_2entry_sized:
        status_parts.append("Entry 2 Sweep Limit: Already Filled in Position")
    elif existing_same_side_limit:
        e2_order_id = str(existing_same_side_limit.get("id", ""))
        status_parts.append(f"Entry 2 Limit ({existing_same_side_limit.get('total_quantity')} @ ${existing_same_side_limit.get('price')}): Already Open")
    elif qty2 > 0 and (qty2 * e2_val * u_inr) >= 2448.0:
        ok_e2, msg_e2, extra_e2 = place_coindcx_futures_order(
            pair=pair,
            side=side,
            quantity=qty2,
            leverage=pos_lev,
            order_type="limit_order",
            price=e2_val,
            margin_currency="INR",
            post_only=False,
        )
        details["entry2_order"] = extra_e2
        if ok_e2:
            e2_order_id = str((extra_e2 or {}).get("order_id", ""))
            status_parts.append(f"Entry 2 Sweep Limit ({side} {qty2} @ ${e2_val}): Placed")
        else:
            status_parts.append(f"Entry 2 Notice: {msg_e2}")

    # 4. Register/Update App Trade Lock ONLY for AutoTrade-managed trades (never hijack manual orders!)
    _sl_attached = bool((not set_sl) or tpsl_ok or ("SL=OK" in str(tpsl_msg)) or matched_pos.get("stop_loss") is not None)
    _tp_attached = bool(tpsl_ok or ("TP=OK" in str(tpsl_msg)) or matched_pos.get("take_profit") is not None)
    details["sl_attached"] = _sl_attached
    details["tp_attached"] = _tp_attached
    if register_lock and not is_manual:
        _sync_mode_lbl = (
            "App/API Live Execution (TP1/TP2/SL Synced)"
            if (_sl_attached and _tp_attached)
            else "App/API Live Execution (TP/SL Pending Retry)"
        )
        lock_info = register_app_trade_lock(
            pair=pair,
            direction="LONG" if is_long else "SHORT",
            entry=e1_val,
            stop_loss=sl_val,
            tp1=tp1_val,
            tp2=tp2_val,
            entry2_sweep=e2_val,
            margin_inr=float(total_margin_inr or (tranche_m_inr * 2.0 if has_second_entry else tranche_m_inr)),
            leverage=pos_lev,
            qty1=pos_qty,
            qty2=qty2,
            mode=_sync_mode_lbl,
            is_live_exchange=True,
            entry2_order_id=e2_order_id,
            tp1_order_id=tp1_order_id or "DAEMON_50PCT_REDUCE_AT_TP1",
            strategy_id=strat_id,
            entry1_pending=False,
            entry2_filled=already_full_2entry_sized,
            initial_sl_set=_sl_attached,
            initial_tp_set=_tp_attached,
            last_tpsl_error="" if (_sl_attached and _tp_attached) else str(tpsl_msg)[:200],
            is_manual=False,
        )
        details["lock"] = lock_info
    else:
        details["lock"] = None
    _invalidate_active_positions_cache()
    return True, " | ".join(status_parts), details


def register_app_trade_lock(
    pair: str,
    direction: str,
    entry: float,
    stop_loss: float,
    tp1: float,
    tp2: float = 0.0,
    entry2_sweep: float = 0.0,
    margin_inr: float = 0.0,
    leverage: int = 10,
    qty1: float = 0.0,
    qty2: float = 0.0,
    mode: str = "App/API Executed Trade",
    is_live_exchange: bool = False,
    entry2_order_id: str = "",
    tp1_order_id: str = "",
    strategy_id: str = "box_theory",
    entry1_order_id: str = "",
    entry1_pending: bool = False,
    entry2_filled: bool = False,
    initial_sl_set: bool | None = None,
    initial_tp_set: bool | None = None,
    last_tpsl_error: str = "",
    is_manual: bool = False,
    near_sr_level: float = 0.0,
) -> dict:
    """
    Registers an active 1-Crypto-at-a-Time lock strictly for trades executed via our App/API.
    Manual trades (`is_manual=True` or placed outside AutoTrade) are NEVER auto-cancelled or modified by the daemon.
    """
    now_str = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    _init_sl_flag = (not bool(entry1_pending)) if initial_sl_set is None else bool(initial_sl_set)
    _init_tp_flag = (not bool(entry1_pending)) if initial_tp_set is None else bool(initial_tp_set)
    _is_manual_flag = bool(is_manual) or ("manual" in str(mode or "").lower())
    now_ts_reg = time.time()
    lock_info = {
        "pair": pair,
        "direction": str(direction).upper(),
        "strategy_id": str(strategy_id or "box_theory"),
        "is_manual": _is_manual_flag,
        "entry": float(entry or 0.0),
        "orig_entry": float(entry or 0.0),
        "near_sr_level": float(near_sr_level or 0.0),
        "sr_checked": False,
        "be_locked": False,
        "mtf_reloaded": False,
        "entry1_order_id": str(entry1_order_id or ""),
        "entry1_pending": bool(entry1_pending),
        "initial_sl_set": _init_sl_flag,
        "initial_tp_set": _init_tp_flag,
        "last_tpsl_error": str(last_tpsl_error or "")[:200],
        "entry2_sweep": float(entry2_sweep or 0.0),
        "entry2_filled": bool(entry2_filled),
        "entry2_cancelled": False,
        "entry2_order_id": str(entry2_order_id or ""),
        "tp1_order_id": str(tp1_order_id or ""),
        "tp1": float(tp1 or 0.0),
        "tp2": float(tp2 or tp1 or 0.0),
        "tp1_hit": False,
        "scaled_out": False,
        "runner_be_price": 0.0,
        "runner_halfway_ratcheted": False,
        "stop_loss": float(stop_loss or 0.0),
        "initial_sl": float(stop_loss or 0.0),
        "qty1": float(qty1 or 0.0),
        "target_qty1": float(qty1 or 0.0),
        "qty2": float(qty2 or 0.0),
        "margin_inr": float(margin_inr or 0.0),
        "leverage": int(leverage or 10),
        "leverage_used": int(leverage or 10),
        "opened_at": now_str,
        "opened_ts": now_ts_reg,
        "entry_ts": now_ts_reg,
        "mode": mode,
        "is_live_exchange": bool(is_live_exchange),
    }
    if str(strategy_id or "") == "mtf_ema50_1d_4h_1h" or str(tp1_order_id or "") == "MTF_SPLIT_4H_1D":
        try:
            import signal_monitor as _sm_reg
            _prev_mtf = _sm_reg.get_mtf_position_state(pair)
            if (
                isinstance(_prev_mtf, dict)
                and str(_prev_mtf.get("direction", "")).upper() == lock_info["direction"]
                and float(_prev_mtf.get("entry_price", 0.0) or 0.0) > 0
                and lock_info["entry"] > 0
                and abs(float(_prev_mtf["entry_price"]) - lock_info["entry"]) / lock_info["entry"] < 0.005
            ):
                lock_info["scaled_out"] = bool(_prev_mtf.get("scaled_out", False))
                lock_info["tp1_hit"] = bool(_prev_mtf.get("scaled_out", False))
                lock_info["runner_be_price"] = float(_prev_mtf.get("runner_be_price", 0.0) or 0.0)
                if float(_prev_mtf.get("initial_sl", 0.0) or 0.0) > 0:
                    lock_info["initial_sl"] = float(_prev_mtf["initial_sl"])
                if lock_info["scaled_out"] and lock_info["runner_be_price"] > 0:
                    lock_info["stop_loss"] = lock_info["runner_be_price"]
                if float(_prev_mtf.get("entry_ts", 0.0) or 0.0) > 0:
                    lock_info["entry_ts"] = float(_prev_mtf["entry_ts"])
                    lock_info["opened_ts"] = float(_prev_mtf["entry_ts"])
            _sm_reg.save_mtf_position_state(
                pair,
                scaled_out=bool(lock_info["scaled_out"]),
                runner_be_price=float(lock_info["runner_be_price"]),
                initial_sl=float(lock_info["initial_sl"]),
                leverage_used=int(lock_info["leverage_used"]),
                entry_ts=float(lock_info["entry_ts"]),
                direction=lock_info["direction"],
                entry_price=lock_info["entry"],
            )
        except Exception:
            pass
    cfg = get_autotrade_config()
    locks_map = _get_active_locks_map(cfg)
    is_paper_autotrade = ("Paper AutoTrade" in str(mode)) or (not is_live_exchange and is_staging_environment())
    lock_key = str(pair)
    if is_paper_autotrade and str(pair) in locks_map:
        _ex_lk = locks_map[str(pair)]
        if (
            str(_ex_lk.get("strategy_id") or "box_theory") != str(lock_info["strategy_id"])
            and str(_ex_lk.get("direction") or "").upper() == lock_info["direction"]
        ):
            lock_key = f"{pair}::{lock_info['strategy_id']}"
    prev_lock = locks_map.get(lock_key) or cfg.get("active_trade_lock") or {}
    if lock_key in locks_map and float(locks_map[lock_key].get("target_qty1", 0.0) or 0.0) > float(lock_info["target_qty1"]):
        lock_info["target_qty1"] = float(locks_map[lock_key]["target_qty1"])
    lock_info["lock_key"] = lock_key
    should_log_sheet = bool(
        (is_live_exchange or is_paper_autotrade)
        and (
            prev_lock.get("pair") != pair
            or str(prev_lock.get("strategy_id") or "") != str(lock_info["strategy_id"])
            or str(prev_lock.get("direction", "")).upper() != str(direction).upper()
            or (time.time() - float(prev_lock.get("opened_ts", 0.0) or 0.0)) > 600
        )
    )
    locks_map[lock_key] = lock_info
    recently_cleared = _PERSIST.setdefault("recently_cleared_locks", {})
    recently_cleared.pop(str(lock_key), None)
    recently_cleared.pop(str(pair), None)
    hist = cfg.get("history", [])
    hist.insert(0, {**lock_info, "status": "APP_API_LOCK_SET"})
    save_autotrade_config(
        {"active_trade_lock": lock_info, "active_trade_locks": locks_map, "history": hist[:30]},
        sync_sheet=bool(is_paper_autotrade or is_live_exchange),
    )

    if should_log_sheet:
        _strat_map = {
            "mtf_ema50_1d_4h_1h": f"v{_REQUIRED_DAEMON_VERSION} {_AUTOTRADE_SHORT_NAME} (1D/4H/1H)",
            "box_theory": f"v{_MANUAL_BOX_VERSION} {_MANUAL_SHORT_NAME}",
            "atr_reversal": "Strategy 2: 1-Candle 25% ATR Reversal",
            "ema9_retest": "Strategy 3: 9 EMA Touch & Confirm",
            "ema50_200": "Strategy 4: 15m 50/200 EMA Pullback",
        }
        _base_strat = _strat_map.get(str(strategy_id or "box_theory"), f"v{_MANUAL_BOX_VERSION} {_MANUAL_SHORT_NAME}")
        _tag_suffix = "Staging Paper AutoTrade" if not is_live_exchange else "App Live Order"
        _sheet_strat_name = f"{_base_strat} ({_tag_suffix})"
        _sheet_status = "PAPER_AUTOTRADE_OPEN" if not is_live_exchange else "LOGGED_PENDING"
        _v_tag = f"v{_REQUIRED_DAEMON_VERSION}"

        def _async_sheet_log():
            try:
                import sheets_logger
                e_f = float(entry or 0.0)
                tp1_f = float(tp1 or 0.0)
                sl_f = float(stop_loss or 0.0)
                m_f = float(margin_inr or 20000.0)
                lev_f = int(leverage or 10)
                proj_tp1 = round(abs(tp1_f - e_f) / e_f * m_f * lev_f, 2) if e_f > 0 else 0.0
                proj_sl = round(-abs(e_f - sl_f) / e_f * m_f * lev_f, 2) if e_f > 0 else 0.0
                _pw_snap = get_paper_wallet_snapshot(cfg) if is_paper_autotrade else {}
                _open_payload = {
                    "timestamp": now_str,
                    "pair": pair,
                    "signal": str(direction).upper(),
                    "entry": e_f,
                    "stop_loss": sl_f,
                    "tp1": tp1_f,
                    "tp2": float(tp2 or tp1 or 0.0),
                    "crypto_qty": round(float(qty1 or 0.0) + float(qty2 or 0.0), 4),
                    "margin_inr": m_f,
                    "leverage": lev_f,
                    "profit_tp1_inr": proj_tp1,
                    "loss_sl_inr": proj_sl,
                    "status": _sheet_status,
                    "strategy_name": _sheet_strat_name,
                    "trigger_reason": f"[{_v_tag}] {mode} | E1: ${e_f}, E2: ${float(entry2_sweep or 0.0)}",
                    "is_staging_paper": bool(is_paper_autotrade),
                    "worksheet_name": "Staging_Trades" if is_paper_autotrade else "Live_Trades",
                    "paper_wallet_inr": _pw_snap.get("total_inr", "") if is_paper_autotrade else "",
                }
                for _attempt_o in range(2):
                    if sheets_logger.log_trade_to_google_sheet(_open_payload):
                        break
                    if _attempt_o == 0:
                        time.sleep(0.5)
            except Exception as _se:
                print(f"[Auto Sheet Log Notice]: {_se}")

        if is_paper_autotrade:
            _async_sheet_log()
        else:
            _threading.Thread(target=_async_sheet_log, daemon=True).start()

    return lock_info


def compute_tp1_profit_lock_sl(
    pair: str,
    direction: str,
    entry_px: float,
    tp1_px: float,
    prev_candle_high: float = None,
    prev_candle_low: float = None,
) -> float:
    """
    Computes the optimal profit-preserving Stop Loss once TP1 (50% Partial Book) is reached (Strategy 3B/3C):
      - Locks at least 50% of the Entry 1 -> TP1 profit distance (`entry +/- 0.5 * |tp1 - entry|`),
        and never worse than Breakeven + fee buffer (`0.18%`).
      - If the previous 15m candle's structure (`prev_candle_low` for LONG, `prev_candle_high` for SHORT)
        tightens the stop even further into profit without exceeding `tp1_px`, uses that tighter level!
    """
    is_long = str(direction).upper() in ("LONG", "BUY")
    e_px = float(entry_px or 0.0)
    t1_px = float(tp1_px or e_px)
    if e_px <= 0:
        return 0.0

    # Base profit lock: 50% of Entry -> TP1 distance, minimum +0.18% fee-covered breakeven
    if is_long:
        be_plus = e_px * 1.0018
        half_tp1 = e_px + 0.5 * max(0.0, t1_px - e_px)
        target_sl = max(be_plus, half_tp1)
        if prev_candle_low and float(prev_candle_low) > target_sl and float(prev_candle_low) < t1_px:
            target_sl = float(prev_candle_low)
    else:
        be_plus = e_px * 0.9982
        half_tp1 = e_px - 0.5 * max(0.0, e_px - t1_px)
        target_sl = min(be_plus, half_tp1)
        if prev_candle_high and float(prev_candle_high) < target_sl and float(prev_candle_high) > t1_px:
            target_sl = float(prev_candle_high)

    return format_order_price(pair, target_sl)


def _check_recent_15m_tp1_touch_and_prev_hl(pair: str, is_long: bool, tp1_px: float, opened_ts: float = 0.0) -> tuple[bool, float | None, float | None]:
    """
    Checks 15m candles that opened AT OR AFTER `opened_ts` to detect whether price wicked through `tp1_px`
    between daemon ticks, and returns `(touched_tp1, prev_15m_high, prev_15m_low)`.
    CRITICAL: Never look back before `opened_ts` (no `- 900.0` offset and no `tail(3)` fallback when `opened_ts <= 0`),
    so pre-entry wicks on candles prior to trade entry can never falsely trigger TP1!
    """
    touched = False
    prev_h = None
    prev_l = None
    try:
        df_15m = fetch_coindcx_candles(pair, interval="15m", limit=6, sync_live_price=True)
        if df_15m is not None and not df_15m.empty:
            if len(df_15m) >= 2:
                prev_row = df_15m.iloc[-2]
                prev_h = float(prev_row["high"])
                prev_l = float(prev_row["low"])
            if tp1_px > 0 and opened_ts > 0:
                cutoff_ms = float(opened_ts) * 1000.0
                recent_df = df_15m[df_15m["timestamp"] >= cutoff_ms]
                if not recent_df.empty:
                    if is_long and float(recent_df["high"].max()) >= tp1_px:
                        touched = True
                    elif (not is_long) and float(recent_df["low"].min()) <= tp1_px:
                        touched = True
    except Exception:
        pass
    return touched, prev_h, prev_l


def _evaluate_smart_hybrid_runner_step(
    pair: str,
    is_long: bool,
    entry_p: float,
    tp1_p: float,
    cur_sl: float,
    opened_ts: float = 0.0,
    strategy_id: str = "box_theory",
) -> tuple[bool, float, str]:
    """
    Evaluates post-TP1 runner rules (matching `run_strategy_backtest`):
      - For Strategy 1 (`box_theory`) and Strategy 2 (`atr_reversal`):
        5m 9 EMA Cross & 20% ATR early runner chokes are REMOVED (proven +24.1% higher 30d net profit,
        PF 1.33 -> 1.49, TP2 hits 10 -> 19). The 50% runner holds with Profit-Locked SL + Halfway-to-TP2
        SL Ratchet (`SL -> TP1`) + Fixed CoinDCX `TP2` Target.
      - For Strategy 3 (`ema9_retest` 100% Full Runner):
        Evaluates 15m Closed-Candle Low/High Trail + 20% Daily ATR 30% Pullback + Confirmed 5m 9 EMA Cross.
    Returns `(should_market_exit, tightened_sl, reason)`.
    """
    new_sl = float(cur_sl or 0.0)
    if entry_p <= 0 or opened_ts <= 0:
        return False, new_sl, ""
    if str(strategy_id or "box_theory").strip() != "ema9_retest":
        return False, new_sl, ""
    now_ms = int(time.time() * 1000)
    cutoff_ms = float(opened_ts) * 1000.0
    min_long_profit_sl = entry_p * 1.0018
    max_short_profit_sl = entry_p * 0.9982

    # 1. Trailing 15m closed-candle Low/High Stop Loss (strictly post-entry closed candles & strictly in profit)
    try:
        df15 = fetch_coindcx_candles(pair, interval="15m", limit=6, sync_live_price=False)
        if df15 is not None and not df15.empty:
            c15 = df15[(df15["timestamp"] + 900000 <= now_ms) & (df15["timestamp"] >= cutoff_ms)]
            if not c15.empty:
                prev_15m = c15.iloc[-1]
                p15_l = float(prev_15m["low"])
                p15_h = float(prev_15m["high"])
                p15_c = float(prev_15m["close"])
                if is_long and p15_c >= tp1_p and p15_l > min_long_profit_sl and p15_l < p15_c and (new_sl <= 0 or p15_l > new_sl):
                    new_sl = format_order_price(pair, p15_l)
                elif (not is_long) and p15_c <= tp1_p and p15_h < max_short_profit_sl and p15_h > p15_c and (new_sl <= 0 or p15_h < new_sl):
                    new_sl = format_order_price(pair, p15_h)
    except Exception:
        pass

    # 2. 14d Daily ATR for Strategy 3 Rule A (20% ATR 5m candle + 30% pullback)
    daily_atr = 0.0
    try:
        df_d = fetch_coindcx_candles(pair, interval="1d", limit=20, sync_live_price=False)
        if df_d is not None and len(df_d) >= 5:
            d_closed = df_d.iloc[:-1] if len(df_d) > 1 else df_d
            daily_atr = float((d_closed["high"] - d_closed["low"]).tail(14).mean() or 0.0)
    except Exception:
        pass

    # 3. Closed 5m candles strictly since `opened_ts` (never fall back to pre-entry candles!)
    try:
        df5 = fetch_coindcx_candles(pair, interval="5m", limit=40, sync_live_price=False)
        if df5 is not None and not df5.empty:
            c5 = df5[df5["timestamp"] + 300000 <= now_ms].copy()
            if not c5.empty:
                c5["EMA9"] = c5["close"].ewm(span=9, adjust=False).mean()
                recent_5m = c5[c5["timestamp"] >= cutoff_ms]
                if not recent_5m.empty:
                    ema9_armed = False
                    wrong_streak = 0
                    for idx_5, r5 in recent_5m.iterrows():
                        s5_o = float(r5["open"])
                        s5_h = float(r5["high"])
                        s5_l = float(r5["low"])
                        s5_c = float(r5["close"])
                        s5_e9 = float(r5["EMA9"])
                        s5_rng = s5_h - s5_l
                        is_last_bar = (idx_5 == recent_5m.index[-1])

                        if daily_atr > 0 and s5_rng >= 0.20 * daily_atr:
                            if is_long and s5_c > s5_o:
                                pb_lvl = format_order_price(pair, s5_h - 0.30 * s5_rng)
                                if is_last_bar and (s5_h - s5_c) >= 0.30 * s5_rng and s5_c > max(min_long_profit_sl, new_sl):
                                    return True, new_sl, "Runner 5m >=20% ATR 30% Pullback"
                                if pb_lvl > min_long_profit_sl and (new_sl <= 0 or pb_lvl > new_sl):
                                    new_sl = pb_lvl
                            elif (not is_long) and s5_c < s5_o:
                                pb_lvl = format_order_price(pair, s5_l + 0.30 * s5_rng)
                                if is_last_bar and (s5_c - s5_l) >= 0.30 * s5_rng and (new_sl <= 0 or s5_c < min(max_short_profit_sl, new_sl)):
                                    return True, new_sl, "Runner 5m >=20% ATR 30% Pullback"
                                if pb_lvl < max_short_profit_sl and (new_sl <= 0 or pb_lvl < new_sl):
                                    new_sl = pb_lvl

                        if is_long:
                            if s5_c > s5_e9 and s5_c >= tp1_p:
                                ema9_armed = True
                                wrong_streak = 0
                            elif ema9_armed and s5_c < s5_e9:
                                wrong_streak += 1
                        else:
                            if s5_c < s5_e9 and s5_c <= tp1_p:
                                ema9_armed = True
                                wrong_streak = 0
                            elif ema9_armed and s5_c > s5_e9:
                                wrong_streak += 1

                    if ema9_armed and wrong_streak >= 2:
                        return True, new_sl, "Runner Confirmed 5m 9 EMA Cross"
    except Exception:
        pass

    return False, new_sl, ""


def _find_matching_app_trade_record(pos: dict) -> dict | None:
    """
    Returns the matching App/AutoTrade lock or unclosed recent history record (opened within 8h)
    if `pos` was originated by our App/AutoTrade.
    Returns `None` for manual positions opened directly by the user on CoinDCX.
    """
    pair = str(pos.get("pair", "") or "").strip()
    if not pair:
        return None
    direction = str(pos.get("direction", "LONG")).upper()
    is_long = direction in ("LONG", "BUY")
    entry_p = float(pos.get("entry_price", 0.0) or 0.0)
    now_ts = time.time()

    cfg = get_autotrade_config()
    locks_map = _get_active_locks_map(cfg)
    lock = locks_map.get(pair)
    if isinstance(lock, dict) and lock.get("pair") == pair:
        if bool(lock.get("is_manual", False)) or ("manual" in str(lock.get("mode") or "").lower()):
            return None
        l_dir = str(lock.get("direction", "LONG")).upper()
        if (l_dir in ("LONG", "BUY")) == is_long:
            return lock

    for h in (cfg.get("history") or [])[:15]:
        if not isinstance(h, dict) or h.get("pair") != pair:
            continue
        if bool(h.get("is_manual", False)) or ("manual" in str(h.get("mode") or "").lower()):
            continue
        if h.get("closed") or not bool(h.get("is_live_exchange", False)):
            continue
        h_ts = float(h.get("opened_ts", 0.0) or 0.0)
        if h_ts <= 0 or (now_ts - h_ts) > 8 * 3600:
            continue
        h_dir = str(h.get("direction", "LONG")).upper()
        if (h_dir in ("LONG", "BUY")) != is_long:
            continue
        h_entry = float(h.get("entry", 0.0) or 0.0)
        if entry_p > 0 and h_entry > 0 and abs(entry_p - h_entry) / entry_p <= 0.005:
            return h
    return None


def _recover_orphan_autotrade_position_tpsl(pos: dict, cfg: dict | None = None) -> dict | None:
    """
    Orphan-Fill Safety Net: if a live CoinDCX position appears with NO exchange SL and NO exchange TP
    and has NO active lock in `active_trade_locks`, checks recent non-manual AutoTrade `history`
    (most-recent matching pair+direction within 6h).
    ONLY recovers if the most-recent matching record had `initial_sl_set is False` (i.e. initial SL
    was NEVER attached — e.g. a pending Maker Limit filled after a lock/cancel race).
    STRICTLY preserves manual-trade immunity AND never re-attaches SL if initial SL was already set
    once (`initial_sl_set is True`) and later removed by the user on CoinDCX.
    """
    if _is_paper_only_env() or not isinstance(pos, dict):
        return None
    pid = pos.get("id")
    pair = str(pos.get("pair") or "").strip()
    if not pid or not pair:
        return None
    if pos.get("stop_loss") is not None or pos.get("take_profit") is not None:
        return None
    direction = str(pos.get("direction", "LONG")).upper()
    is_long = direction in ("LONG", "BUY")
    entry_p = float(pos.get("entry_price", 0.0) or 0.0)
    mark_p = float(pos.get("mark_price", entry_p) or entry_p)
    if entry_p <= 0:
        return None

    cur_cfg = cfg if isinstance(cfg, dict) else get_autotrade_config()
    now_ts = time.time()
    hist = list(cur_cfg.get("history") or [])
    matched_idx = None
    matched_rec = None
    for idx_h, h in enumerate(hist[:20]):
        if not isinstance(h, dict) or str(h.get("pair") or "") != pair:
            continue
        if bool(h.get("is_manual", False)) or ("manual" in str(h.get("mode") or "").lower()):
            return None
        if not bool(h.get("is_live_exchange", False)):
            continue
        h_ts = float(h.get("opened_ts", 0.0) or 0.0)
        if h_ts <= 0 or (now_ts - h_ts) > 6 * 3600:
            continue
        h_dir = str(h.get("direction", "")).upper()
        if (h_dir in ("LONG", "BUY")) != is_long:
            continue
        h_entry = float(h.get("entry", 0.0) or 0.0)
        if h_entry > 0 and abs(entry_p - h_entry) / entry_p > 0.015:
            continue
        # Most-recent matching record for this pair+direction decides eligibility:
        # if initial SL was ALREADY set once (or already recovered), never touch it!
        if h.get("initial_sl_set") is not False or bool(h.get("orphan_tpsl_recovered", False)):
            return None
        matched_idx = idx_h
        matched_rec = h
        break

    if matched_rec is None:
        return None

    h_sl = float(matched_rec.get("stop_loss", 0.0) or 0.0)
    h_tp1 = float(matched_rec.get("tp1", 0.0) or 0.0)
    h_tp2 = float(matched_rec.get("tp2", 0.0) or h_tp1 or 0.0)
    h_e2 = float(matched_rec.get("entry2_sweep", 0.0) or 0.0)
    h_strat = str(matched_rec.get("strategy_id") or "box_theory")
    h_single_tp = str(matched_rec.get("tp1_order_id") or "") == "BOX_SINGLE_TP_ONLY"
    h_margin = float(matched_rec.get("margin_inr", 20000.0) or 20000.0)
    h_lev = int(matched_rec.get("leverage", 5) or 5)

    if matched_idx is not None:
        hist[matched_idx] = {**matched_rec, "orphan_tpsl_recovered": True}
        save_autotrade_config({"history": hist[:30]}, sync_sheet=True)

    # Emergency breach check: if naked orphan already breached its planned SL, exit immediately
    if h_sl > 0 and mark_p > 0 and ((mark_p <= h_sl) if is_long else (mark_p >= h_sl)):
        ex_ok, ex_msg = exit_coindcx_position(str(pid), pair=pair)
        print(f"[Orphan AutoTrade Recovery] {pair}: naked orphan breached SL ${h_sl} (mark ${mark_p}) -> emergency exit ok={ex_ok}: {ex_msg}")
        return None

    ok_rec, msg_rec, det_rec = sync_full_2entry_runner_to_position(
        pair=pair,
        direction="LONG" if is_long else "SHORT",
        entry1_px=entry_p,
        entry2_px=h_e2,
        tp1_px=h_tp1,
        tp2_px=h_tp2,
        sl_px=h_sl,
        total_margin_inr=h_margin,
        leverage=h_lev,
        strategy_id=h_strat,
        set_sl=True,
        is_manual=False,
        register_lock=True,
        single_tp_only=h_single_tp,
        matched_pos_override=pos,
    )
    print(f"[Orphan AutoTrade Recovery] {pair}: recovered pending AutoTrade & attached SL/TP (ok={ok_rec}): {msg_rec}")
    rec_lock = (det_rec or {}).get("lock")
    return rec_lock if isinstance(rec_lock, dict) else None


def _auto_protect_live_position_tp1_sl(pos: dict) -> None:
    """
    Manages in-profit SL ratchets (80% TP1 breakeven, TP1 profit-lock, halfway-to-TP2 runner)
    for App/AutoTrade positions while NEVER reinforcing/re-attaching SL on open positions:
      1. MANUAL COINDCX TRADES (`_find_matching_app_trade_record(pos) is None`):
         - NEVER touch, attach, overwrite, or reinforce TP or SL (even if `cur_sl <= 0`).
         - NEVER cancel open orders or market-exit a manual trade.
      2. APP / AUTOTRADE POSITIONS (`app_rec is not None`):
         - Initial SL is set strictly ONCE at entry/fill — NEVER auto-heal or re-attach catastrophe SL
           if the user later modifies or removes SL on CoinDCX.
         - Still performs in-profit ratchets (80% TP1 breakeven, TP1 profit-lock, halfway-to-TP2)
           once per profit milestone, never clamping `runner_sl` onto the losing side of `entry_p`.
    """
    try:
        pid = pos.get("id")
        pair = pos.get("pair")
        if not pid or not pair:
            return
        direction = str(pos.get("direction", "LONG")).upper()
        is_long = direction in ("LONG", "BUY")
        entry_p = float(pos.get("entry_price", 0.0) or 0.0)
        mark_p = float(pos.get("mark_price", entry_p) or entry_p)
        cur_sl = float(pos.get("stop_loss", 0.0) or 0.0)
        cur_tp = float(pos.get("take_profit", 0.0) or 0.0)
        pos_qty = float(pos.get("quantity", 0.0) or 0.0)
        if entry_p <= 0:
            return

        app_rec = _find_matching_app_trade_record(pos)

        # CRITICAL GUARD 1: Manual CoinDCX Trade -> NEVER touch, attach, or reinforce user's TP or SL!
        if app_rec is None:
            return
        # CRITICAL GUARD 1B: Box Fixed 1:3 R:R & MTF Split-Exit manage SL via their own dedicated lifecycle rules
        if str(app_rec.get("strategy_id") or "") in ("box_fixed_rr", "mtf_ema50_1d_4h_1h"):
            return

        _ratchet_sent_map = _PERSIST.setdefault("autoprotect_ratchet_sent", {})
        _sent_milestones = _ratchet_sent_map.setdefault(str(pid), set())

        # App/AutoTrade-originated position management
        opened_ts = float(app_rec.get("opened_ts", 0.0) or 0.0)
        rec_tp1 = float(app_rec.get("tp1", 0.0) or 0.0)
        rec_tp2 = float(app_rec.get("tp2", 0.0) or 0.0)
        init_qty1 = float(app_rec.get("qty1", 0.0) or 0.0)

        min_profit_sl = format_order_price(pair, entry_p * (1.0018 if is_long else 0.9982))
        already_in_profit_sl = (cur_sl >= min_profit_sl) if (is_long and cur_sl > 0) else ((cur_sl <= min_profit_sl) if (not is_long and cur_sl > 0) else False)

        levels = None
        try:
            levels = calculate_daily_box_levels(pair)
        except Exception:
            pass
        norm = normalize_two_entry_runner_levels(
            pair=pair,
            direction=direction,
            entry1_px=entry_p,
            tp1_px=rec_tp1 if rec_tp1 > 0 else None,
            tp2_px=cur_tp if cur_tp > 0 else (rec_tp2 if rec_tp2 > 0 else None),
            sl_px=cur_sl if cur_sl > 0 else None,
            live_px=entry_p,
            levels=levels,
        )
        eff_tp1_px = rec_tp1 if rec_tp1 > 0 else float(norm["tp1"])
        tp2_px = float(cur_tp if cur_tp > 0 else (rec_tp2 if rec_tp2 > 0 else norm["tp2"]))

        # Only detect partial TP1 fill by comparing live crypto quantity against recorded App trade qty1 (never INR margin)
        partial_tp1_filled = (init_qty1 > 0 and pos_qty > 0 and pos_qty <= init_qty1 * 0.68)

        hit_tp1 = already_in_profit_sl or partial_tp1_filled or ((mark_p >= eff_tp1_px) if is_long else (mark_p <= eff_tp1_px))
        wicked_tp1, prev_h, prev_l = _check_recent_15m_tp1_touch_and_prev_hl(pair, is_long, eff_tp1_px, opened_ts=opened_ts)
        if hit_tp1 or wicked_tp1:
            entry_side = "buy" if is_long else "sell"
            cancel_coindcx_open_entry_orders(pair, str(app_rec.get("entry2_order_id", "") or ""), side=entry_side)
            base_sl = compute_tp1_profit_lock_sl(
                pair=pair,
                direction=direction,
                entry_px=entry_p,
                tp1_px=eff_tp1_px,
                prev_candle_high=prev_h,
                prev_candle_low=prev_l,
            )
            if cur_sl > 0 and already_in_profit_sl:
                base_sl = max(base_sl, cur_sl) if is_long else min(base_sl, cur_sl)

            should_exit, runner_sl, _ = _evaluate_smart_hybrid_runner_step(
                pair=pair,
                is_long=is_long,
                entry_p=entry_p,
                tp1_p=eff_tp1_px,
                cur_sl=base_sl,
                opened_ts=opened_ts,
                strategy_id=str(app_rec.get("strategy_id") or "box_theory"),
            )
            if should_exit:
                exit_coindcx_position(pid, pair=pair)
                return

            mid_runner = 0.5 * (eff_tp1_px + tp2_px)
            reached_halfway = (is_long and mark_p >= mid_runner) or ((not is_long) and mark_p <= mid_runner)
            if is_long and mark_p >= mid_runner and runner_sl < eff_tp1_px:
                runner_sl = format_order_price(pair, eff_tp1_px)
            elif (not is_long) and mark_p <= mid_runner and runner_sl > eff_tp1_px:
                runner_sl = format_order_price(pair, eff_tp1_px)

            # CRITICAL GUARD 2: Never clamp runner_sl onto the losing side of entry_p,
            # and NEVER reinforce SL if the user removed it after this milestone already fired!
            milestone_key = "halfway" if reached_halfway else "tp1"
            milestone_already_done = (milestone_key in _sent_milestones) or (
                milestone_key == "tp1" and bool(app_rec.get("tp1_hit"))
            ) or (
                milestone_key == "halfway" and bool(app_rec.get("runner_halfway_ratcheted"))
            )
            in_profit = (runner_sl >= min_profit_sl) if is_long else (runner_sl <= min_profit_sl)
            valid_side = (runner_sl < mark_p * 0.999) if is_long else (runner_sl > mark_p * 1.001)
            strictly_better = (cur_sl > 0) and ((runner_sl > cur_sl) if is_long else (runner_sl < cur_sl))
            new_milestone_set = (cur_sl <= 0) and (not milestone_already_done)
            if in_profit and valid_side and (strictly_better or new_milestone_set) and runner_sl > 0:
                update_coindcx_position_tpsl(pid, tp_price=tp2_px, sl_price=runner_sl, pair=pair)
                _sent_milestones.add(milestone_key)
                if milestone_key == "halfway":
                    _sent_milestones.add("tp1")
        else:
            # Early 80% TP1 Breakeven SL Ratchet (only for App-originated trades, fires at most ONCE)
            tp1_dist80 = 0.80 * abs(eff_tp1_px - entry_p)
            reached_80pct_tp1 = (mark_p >= (entry_p + tp1_dist80)) if is_long else (mark_p <= (entry_p - tp1_dist80))
            be_already_done = ("be80" in _sent_milestones) or bool(app_rec.get("tp1_80pct_be_ratcheted"))
            if reached_80pct_tp1 and tp1_dist80 > 0 and not be_already_done:
                be_sl = min_profit_sl
                be_valid = (be_sl < mark_p * 0.999) if is_long else (be_sl > mark_p * 1.001)
                be_better = (cur_sl <= 0) or ((be_sl > cur_sl) if is_long else (be_sl < cur_sl))
                if be_valid and be_better and be_sl > 0:
                    update_coindcx_position_tpsl(pid, tp_price=tp2_px, sl_price=be_sl, pair=pair)
                    _sent_milestones.add("be80")
                    return
            # NEVER reinforce or re-attach catastrophe SL when cur_sl <= 0 (SL is set only once at entry)
    except Exception:
        pass


def get_active_portfolio_trade_status(manage_exchange: bool = True) -> dict:
    """
    Checks whether an App/API-originated crypto trade is currently open across the portfolio AND
    (when manage_exchange=True from the 24/7 daemon) automatically manages the 3-stage 50/50 Runner lifecycle:
      - Stage 1 (Price hits TP1 without hitting Entry 2):
          1. Cancels the unfilled resting Entry 2 limit order at SL/SH.
          2. Books 50% of the open Entry 1 position at TP1 (if not already filled by resting TP1 limit order).
          3. Ratchets Stop Loss into profit (Entry 1 +/- 50% of TP1 distance) while holding the remaining 50% for TP2.
      - Stage 2 (Price reaches halfway between TP1 and TP2):
          Ratchets Stop Loss to TP1 (MID).
      - Stage 3 (Price hits TP2 or hits the Stop Loss):
          Cancels any remaining resting orders and releases the 1-Crypto-at-a-Time App Lock.
    """
    _is_stg_env = is_staging_environment()
    _max_slots_eff = get_effective_max_concurrent_trades()
    if _is_stg_env and manage_exchange:
        try:
            rebalance_staging_paper_wallet_if_due()
        except Exception:
            pass
    cfg = get_autotrade_config()
    locks_map = _get_active_locks_map(cfg)
    if _is_stg_env:
        locks_map = {
            p: lk for p, lk in locks_map.items()
            if isinstance(lk, dict) and not lk.get("is_live_exchange")
        }
    if not manage_exchange and not _is_stg_env and locks_map and _PERSIST.get("session_verified"):
        _cached_p = _ACTIVE_POSITIONS_CACHE.get("data")
        _last_ok_p = float(_ACTIVE_POSITIONS_CACHE.get("last_ok_ts", 0.0))
        if isinstance(_cached_p, list) and (time.time() - _last_ok_p) < 120.0:
            _now_ui = time.time()
            _ext_lead_ok, _ = get_cached_external_daemon_status(max_age_sec=240.0, deployment="main")
            for _lp_k, _lk_v in list(locks_map.items()):
                _lk_pair = str(_lk_v.get("pair") or str(_lp_k).split("::")[0])
                _lk_ts = float(_lk_v.get("opened_ts", 0.0) or 0.0)
                _lk_is_manual = bool(_lk_v.get("is_manual", False)) or ("manual" in str(_lk_v.get("mode") or "").lower())
                _lk_is_pend = bool(_lk_v.get("entry1_pending", False))
                # Never clear an entry1_pending lock in UI fast-path unless the external GCP VM daemon is leading
                # (when Streamlit is leading, only `manage_exchange=True` with verified CoinDCX cancellation may clear it).
                if _lk_is_pend and not _ext_lead_ok:
                    continue
                _lk_min_age = ENTRY1_LIMIT_EXPIRY_SEC if _lk_is_pend else 90.0
                if (
                    bool(_lk_v.get("is_live_exchange", False))
                    and not _lk_is_manual
                    and _lk_ts > 0
                    and (_now_ui - _lk_ts) >= _lk_min_age
                    and not any(isinstance(p, dict) and p.get("pair") == _lk_pair for p in _cached_p)
                ):
                    clear_autotrade_active_lock(_lp_k, persist_sheet=False if _lk_is_pend else (not _ext_lead_ok))
                    locks_map.pop(_lp_k, None)
            if not locks_map and len(_cached_p) == 0:
                return {"is_occupied": False, "has_active_trade": False, "active_pair": None, "active_pairs": [], "count": 0, "max_slots": _max_slots_eff, "source": "Slot Free (App Trade Closed on Exchange)"}

    sorted_locks = sorted(
        [(p, dict(lk)) for p, lk in locks_map.items() if isinstance(lk, dict) and lk.get("pair")],
        key=lambda item: float(item[1].get("opened_ts", 0.0) or 0.0),
    )
    if sorted_locks:
        # Fast-path for UI rendering: return lock status immediately in <1ms without blocking on exchange API calls
        if not manage_exchange:
            lock = sorted_locks[-1][1]
            l_pair = lock["pair"]
            l_dir = str(lock.get("direction", "LONG")).upper()
            l_entry = float(lock.get("entry", 0.0) or 0.0)
            l_entry2 = float(lock.get("entry2_sweep", 0.0) or 0.0)
            l_tp1 = float(lock.get("tp1", 0.0) or 0.0)
            l_tp2 = float(lock.get("tp2", 0.0) or l_tp1 or 0.0)
            l_sl = float(lock.get("stop_loss", 0.0) or 0.0)
            tp1_already_hit = bool(lock.get("tp1_hit", False))
            e1_pending = bool(lock.get("entry1_pending", False))
            _c_pos = [] if _is_stg_env else (_ACTIVE_POSITIONS_CACHE.get("data") or [])
            _act_pairs = list(dict.fromkeys(
                [p.get("pair") for p in _c_pos if isinstance(p, dict) and p.get("pair")]
                + [p for p, _ in sorted_locks]
            ))
            _cnt = max(1, len(_act_pairs))
            return {
                "is_occupied": _cnt >= _max_slots_eff,
                "has_active_trade": True,
                "active_pair": l_pair,
                "active_pairs": _act_pairs,
                "active_direction": l_dir,
                "entry_price": l_entry,
                "entry1_pending": e1_pending,
                "entry2_sweep": l_entry2,
                "tp1": l_tp1,
                "tp2": l_tp2,
                "tp1_hit": tp1_already_hit,
                "entry2_cancelled": bool(lock.get("entry2_cancelled", False)),
                "stop_loss": l_sl,
                "source": lock.get("mode", "App/API Active Trade"),
                "count": _cnt,
                "max_slots": _max_slots_eff,
            }

        any_live_lock = any(bool(lk.get("is_live_exchange")) for _, lk in sorted_locks)
        live_positions = None
        if any_live_lock:
            # CRITICAL: Always use synchronous live fetch (_fetch_coindcx_active_positions_sync) here,
            # NEVER the UI's non-blocking cold-cache fetch_coindcx_active_positions(force_refresh=False),
            # which returns [] when cold and previously caused active_trade_lock to be falsely cleared!
            try:
                live_positions = _fetch_coindcx_active_positions_sync(return_none_on_error=True)
            except Exception:
                live_positions = None

        # Daily +10% Unrealized Profit Exit & -5% Realized/Overall Wallet Loss Exit Guard:
        # Runs every daemon tick (`manage_exchange=True`) and closes ALL non-manual AutoTrade positions
        # immediately when triggered, locking AutoTrade for the remainder of the UTC Box day (05:30 IST reset).
        try:
            _dl_w_mgr = (
                get_paper_wallet_snapshot(cfg)
                if _is_stg_env
                else fetch_coindcx_futures_balance(force_refresh=False)
            )
            _dg_hit, _dg_msg, _dg_info = check_live_daily_loss_stop(_dl_w_mgr, live_positions=live_positions)
            if _dg_hit and _dg_info.get("daily_loss_hit"):
                _has_auto_lock = any(
                    not (bool(lk.get("is_manual", False)) or ("manual" in str(lk.get("mode") or "").lower()))
                    for _, lk in sorted_locks
                )
                if _has_auto_lock:
                    _dg_type = "SL"
                    close_all_autotrade_positions_for_daily_guard(
                        reason=_dg_msg,
                        lock_type=_dg_type,
                        wallet=_dl_w_mgr,
                        live_positions=live_positions,
                    )
                    return {
                        "is_occupied": True,
                        "has_active_trade": False,
                        "active_pair": None,
                        "active_pairs": [],
                        "count": 0,
                        "max_slots": _max_slots_eff,
                        "source": f"Daily {_dg_type} Guard Closed All AutoTrade Trades ({_dg_msg[:80]})",
                    }
        except Exception as _dg_e:
            print(f"[Daily Profit/Loss Exit Guard Notice]: {_dg_e}")

        cached_open_orders = None
        cached_open_orders_fetched = False
        managed_locks: dict[str, dict] = {}
        closed_notes: list[str] = []

        for l_key, lock in sorted_locks:
            l_pair = str(lock.get("pair") or l_key.split("::")[0])
            try:
                l_dir = str(lock.get("direction", "LONG")).upper()
                l_entry = float(lock.get("entry", 0.0) or 0.0)
                l_entry2 = float(lock.get("entry2_sweep", 0.0) or 0.0)
                l_tp1 = float(lock.get("tp1", 0.0) or 0.0)
                l_tp2 = float(lock.get("tp2", 0.0) or l_tp1 or 0.0)
                l_sl = float(lock.get("stop_loss", 0.0) or 0.0)
                l_ts = float(lock.get("opened_ts", 0.0) or 0.0)
                is_live_ex = bool(lock.get("is_live_exchange", False))
                tp1_already_hit = bool(lock.get("tp1_hit", False))
                e1_pending = bool(lock.get("entry1_pending", False))
                e1_oid = str(lock.get("entry1_order_id", "") or "")
                is_manual_lock = bool(lock.get("is_manual", False)) or ("manual" in str(lock.get("mode") or "").lower())
                is_fixed_rr_lock = (
                    str(lock.get("strategy_id", "")) == "box_fixed_rr"
                    or str(lock.get("tp1_order_id", "")) == "FIXED_RR_FULL_TP2"
                )
                is_single_tp_lock = str(lock.get("tp1_order_id", "")) == "BOX_SINGLE_TP_ONLY"
                # Daily Session ON: the day stops only at the -loss% / +target% wallet limits (unlimited trade count)
                _day_lock_after_trade = (not get_daily_session_settings(cfg)["enabled"]) and (
                    is_fixed_rr_lock or bool(cfg.get("one_trade_per_day"))
                    or str(cfg.get("autotrade_strategy_mode") or "") == "weekly_auto_router"
                )

                matched_live_pos = None
                if is_live_ex and live_positions is not None:
                    matched_live_pos = next((p for p in live_positions if p.get("pair") == l_pair), None)

                # MANUAL-TRADE IMMUNITY: Daemon must NEVER cancel, expire, rewrite TP/SL, or auto-close a manual lock!
                if is_manual_lock:
                    if is_live_ex and live_positions is not None and matched_live_pos is None and l_ts > 0 and (time.time() - l_ts) >= 90:
                        if cached_open_orders is None:
                            cached_open_orders = fetch_coindcx_open_orders() or []
                        _has_manual_open = any(o.get("pair") == l_pair for o in cached_open_orders)
                        if not _has_manual_open:
                            miss_cnt = int(lock.get("missing_count", 0)) + 1
                            if miss_cnt >= 2:
                                clear_autotrade_active_lock(l_pair)
                                closed_notes.append(f"{l_pair} manual lock cleared (no live pos/orders)")
                                continue
                            lock["missing_count"] = miss_cnt
                            save_autotrade_config({"active_trade_lock": lock})
                        elif lock.get("missing_count", 0) > 0:
                            lock["missing_count"] = 0
                            save_autotrade_config({"active_trade_lock": lock})
                    managed_locks[l_key] = lock
                    continue

                # Never silently evict an open filled paper trade (or verified open live position) after 8h!
                if l_ts > 0 and (time.time() - l_ts) > 8 * 3600:
                    if is_live_ex:
                        if live_positions is not None and matched_live_pos is None:
                            for _exp_oid in (e1_oid, str(lock.get("entry2_order_id", "") or ""), str(lock.get("tp1_order_id", "") or "")):
                                if _exp_oid:
                                    cancel_coindcx_open_entry_orders(l_pair, _exp_oid)
                            if _day_lock_after_trade and not e1_pending:
                                _exp_px = float((fetch_live_ticker(l_pair) or {}).get("last_price", 0.0) or 0.0)
                                _exp_win = (_exp_px >= l_entry) if (l_dir in ("LONG", "BUY") and _exp_px > 0 and l_entry > 0) else ((_exp_px <= l_entry) if (_exp_px > 0 and l_entry > 0) else False)
                                set_daily_session_lock("Daily Target Hit (1:3 R:R TP)" if _exp_win else "Daily Stop Loss Hit (Fixed SH/SL)", pair=l_pair)
                            clear_autotrade_active_lock(l_pair)
                            closed_notes.append(f"{l_pair} expired (>8h, no live pos)")
                            continue
                    elif e1_pending:
                        clear_autotrade_active_lock(l_pair, sync_sheet=True)
                        closed_notes.append(f"{l_pair} pending paper order expired (>8h)")
                        continue

                if is_live_ex and live_positions is not None:
                    if matched_live_pos and matched_live_pos.get("id"):
                        if e1_pending:
                            _pos_qty_now = float(matched_live_pos.get("quantity", 0.0) or 0.0)
                            _tgt_qty1 = float(lock.get("target_qty1") or lock.get("qty1") or 0.0)
                            _age_e1 = (time.time() - l_ts) if l_ts > 0 else 999.0
                            if _tgt_qty1 > 0 and _pos_qty_now < (_tgt_qty1 * 0.50) and _age_e1 < 180.0:
                                # Dust partial fill: attach initial SL/TP2 strictly ONCE (never reinforce if user later removes SL), keep entry1_pending=True until >=50% fills (or 180s)
                                if not lock.get("initial_sl_set") and (matched_live_pos.get("stop_loss") is None or matched_live_pos.get("take_profit") is None):
                                    _dust_tp = l_tp2 if matched_live_pos.get("take_profit") is None else None
                                    _dust_sl = l_sl if matched_live_pos.get("stop_loss") is None else None
                                    _dust_ok, _ = update_coindcx_position_tpsl(matched_live_pos["id"], tp_price=_dust_tp, sl_price=_dust_sl, pair=l_pair)
                                    if _dust_ok or matched_live_pos.get("stop_loss") is not None:
                                        lock["initial_sl_set"] = True
                                        save_autotrade_config({"active_trade_lock": lock})
                            else:
                                _sync_ok_p, _sync_msg_p, _sync_det_p = sync_full_2entry_runner_to_position(
                                    pair=l_pair,
                                    direction=l_dir,
                                    entry1_px=float(matched_live_pos.get("entry_price") or l_entry),
                                    entry2_px=l_entry2,
                                    tp1_px=l_tp1,
                                    tp2_px=l_tp2,
                                    sl_px=l_sl,
                                    total_margin_inr=float(lock.get("margin_inr", 20000.0) or 20000.0),
                                    leverage=int(lock.get("leverage", 10) or 10),
                                    strategy_id=str(lock.get("strategy_id", "box_theory") or "box_theory"),
                                    set_sl=not bool(lock.get("initial_sl_set")),
                                    single_tp_only=is_single_tp_lock,
                                    matched_pos_override=matched_live_pos,
                                )
                                if _sync_ok_p and isinstance((_sync_det_p or {}).get("lock"), dict):
                                    lock = _sync_det_p["lock"]
                                else:
                                    lock["entry1_pending"] = False
                                    if not bool(lock.get("initial_sl_set")):
                                        lock["initial_sl_set"] = False
                                    if not bool(lock.get("initial_tp_set")):
                                        lock["initial_tp_set"] = False
                                    lock["mode"] = "App/API Live Execution (TP/SL Pending Retry)"
                                    lock["last_tpsl_error"] = str(_sync_msg_p or "Initial fill sync failed")[:200]
                                    save_autotrade_config({"active_trade_lock": lock}, sync_sheet=True)
                                e1_pending = False
                                l_entry = float(lock.get("entry", l_entry) or l_entry)
                                l_tp1 = float(lock.get("tp1", l_tp1) or l_tp1)
                                l_tp2 = float(lock.get("tp2", l_tp2) or l_tp2)
                                l_sl = float(lock.get("stop_loss", l_sl) or l_sl)
                        elif not tp1_already_hit and not is_fixed_rr_lock:
                            _pos_qty_now2 = float(matched_live_pos.get("quantity", 0.0) or 0.0)
                            _synced_q1 = float(lock.get("qty1", 0.0) or 0.0)
                            if _synced_q1 > 0 and _pos_qty_now2 > (_synced_q1 * 1.35) and str(lock.get("strategy_id", "box_theory")) != "ema9_retest":
                                _opp_r = "SELL" if l_dir in ("LONG", "BUY") else "BUY"
                                _old_tp1_oid = str(lock.get("tp1_order_id", "") or "")
                                if _old_tp1_oid and not _old_tp1_oid.startswith(("DAEMON_", "FULL_", "STRATEGY", "FIXED_RR")):
                                    cancel_coindcx_open_entry_orders(l_pair, _old_tp1_oid, side=_opp_r.lower())
                                _new_tp1_q = format_order_quantity(l_pair, _pos_qty_now2 * 0.5)
                                _r_lev = int(round(float(matched_live_pos.get("leverage") or lock.get("leverage", 10) or 10)))
                                if _new_tp1_q > 0:
                                    _ok_r1, _, _ext_r1 = place_coindcx_futures_order(
                                        pair=l_pair, side=_opp_r, quantity=_new_tp1_q, leverage=_r_lev,
                                        order_type="limit_order", price=l_tp1, margin_currency="INR", post_only=False,
                                    )
                                    if _ok_r1:
                                        lock["tp1_order_id"] = str((_ext_r1 or {}).get("order_id", "DAEMON_50PCT_REDUCE_AT_TP1"))
                                lock["qty1"] = _pos_qty_now2
                                save_autotrade_config({"active_trade_lock": lock})
                        if lock.get("missing_count", 0) > 0:
                            lock["missing_count"] = 0
                            save_autotrade_config({"active_trade_lock": lock})

                        # Auto-heal too-near TP1 (<0.59% from Entry 1) OR attach resting TP1 limit order once a Limit Entry 1 fills
                        # (NEVER runs for Box Fixed 1:3 R:R, Single-TP Broken Box, or MTF 1D/4H/1H Split Exit!)
                        _cur_tp1_oid = str(lock.get("tp1_order_id", "") or "")
                        _is_mtf_lock_early = (
                            str(lock.get("strategy_id", "")) == "mtf_ema50_1d_4h_1h"
                            or _cur_tp1_oid == "MTF_SPLIT_4H_1D"
                        )
                        _skip_tp1_auto_heal = is_fixed_rr_lock or _is_mtf_lock_early or is_single_tp_lock
                        _needs_tp1_limit_attach = (_cur_tp1_oid in ("", "DAEMON_50PCT_REDUCE_AT_TP1")) and (str(lock.get("strategy_id", "box_theory")) != "ema9_retest") and (not _skip_tp1_auto_heal)
                        _tp1_too_near = (not _skip_tp1_auto_heal) and (l_entry > 0 and abs(l_tp1 - l_entry) / l_entry < 0.0059)
                        if not _skip_tp1_auto_heal and not tp1_already_hit and (_tp1_too_near or _needs_tp1_limit_attach):
                            try:
                                _box_lvls = calculate_daily_box_levels(l_pair)
                            except Exception:
                                _box_lvls = None
                            _actual_e1 = float(matched_live_pos.get("entry_price") or l_entry)
                            _fix_norm = normalize_two_entry_runner_levels(
                                pair=l_pair,
                                direction=l_dir,
                                entry1_px=_actual_e1,
                                entry2_px=l_entry2,
                                tp1_px=None if _tp1_too_near else l_tp1,
                                tp2_px=l_tp2,
                                sl_px=l_sl,
                                live_px=_actual_e1,
                                levels=_box_lvls,
                            )
                            _new_tp1 = float(_fix_norm["tp1"])
                            if abs(_new_tp1 - l_tp1) > 1e-6 or _needs_tp1_limit_attach:
                                _opp_s = "SELL" if l_dir in ("LONG", "BUY") else "BUY"
                                if _cur_tp1_oid and not _cur_tp1_oid.startswith(("DAEMON_", "FULL_", "STRATEGY")):
                                    cancel_coindcx_open_entry_orders(l_pair, _cur_tp1_oid, side=_opp_s.lower())
                                _pos_q = float(matched_live_pos.get("quantity", 0.0) or 0.0)
                                _tp1_q = format_order_quantity(l_pair, _pos_q * 0.5)
                                _pos_lev = int(round(float(matched_live_pos.get("leverage") or lock.get("leverage", 10) or 10)))
                                if _tp1_q > 0 and str(lock.get("strategy_id", "box_theory")) != "ema9_retest":
                                    _ok_tp1, _, _ext_tp1 = place_coindcx_futures_order(
                                        pair=l_pair,
                                        side=_opp_s,
                                        quantity=_tp1_q,
                                        leverage=_pos_lev,
                                        order_type="limit_order",
                                        price=_new_tp1,
                                        margin_currency="INR",
                                        post_only=False,
                                    )
                                    if _ok_tp1:
                                        lock["tp1_order_id"] = str((_ext_tp1 or {}).get("order_id", "DAEMON_50PCT_REDUCE_AT_TP1"))
                                l_tp1 = _new_tp1
                                lock["tp1"] = _new_tp1
                                lock["entry"] = _actual_e1
                                save_autotrade_config({"active_trade_lock": lock})

                        # Initial SL/TP Retry Guard: strictly ONLY when initial attachment previously failed
                        # (`initial_sl_set is False` / `initial_tp_set is False`). Once attached (`True`),
                        # never auto-heal or re-attach if the user later removes SL/TP on CoinDCX.
                        if (not is_manual_lock) and (not e1_pending):
                            _need_init_sl = (lock.get("initial_sl_set") is False)
                            _need_init_tp = (lock.get("initial_tp_set") is False)
                            if _need_init_sl or _need_init_tp:
                                _lk_dirty_tpsl = False
                                if _need_init_sl and matched_live_pos.get("stop_loss") is not None:
                                    lock["initial_sl_set"] = True
                                    _need_init_sl = False
                                    _lk_dirty_tpsl = True
                                if _need_init_tp and matched_live_pos.get("take_profit") is not None:
                                    lock["initial_tp_set"] = True
                                    _need_init_tp = False
                                    _lk_dirty_tpsl = True
                                if _need_init_sl or _need_init_tp:
                                    _pos_mark_rt = float(matched_live_pos.get("mark_price") or (fetch_live_ticker(l_pair) or {}).get("last_price") or 0.0)
                                    _is_long_rt = l_dir in ("LONG", "BUY")
                                    _sl_breached_naked = (
                                        _need_init_sl and l_sl > 0 and _pos_mark_rt > 0
                                        and ((_pos_mark_rt <= l_sl) if _is_long_rt else (_pos_mark_rt >= l_sl))
                                    )
                                    if _sl_breached_naked:
                                        _ex_ok, _ex_msg = exit_coindcx_position(matched_live_pos["id"], pair=l_pair)
                                        if _ex_ok:
                                            clear_autotrade_active_lock(l_key, sync_sheet=True)
                                            closed_notes.append(f"{l_pair} emergency-closed (initial SL never attached & mark breached SL)")
                                            continue
                                        lock["last_tpsl_error"] = f"Emergency close failed (mark ${_pos_mark_rt} breached SL ${l_sl}): {str(_ex_msg)[:140]}"
                                        lock["mode"] = "App/API Live Execution (TP/SL Pending Retry)"
                                        _lk_dirty_tpsl = True
                                    else:
                                        _rt_tp = l_tp2 if (_need_init_tp and l_tp2 > 0) else None
                                        _rt_sl = l_sl if (_need_init_sl and l_sl > 0) else None
                                        if _rt_tp or _rt_sl:
                                            _rt_ok, _rt_msg = update_coindcx_position_tpsl(
                                                matched_live_pos["id"], tp_price=_rt_tp, sl_price=_rt_sl, pair=l_pair
                                            )
                                            if _need_init_sl and (_rt_ok or "SL=OK" in str(_rt_msg)):
                                                lock["initial_sl_set"] = True
                                                _need_init_sl = False
                                            if _need_init_tp and (_rt_ok or "TP=OK" in str(_rt_msg)):
                                                lock["initial_tp_set"] = True
                                                _need_init_tp = False
                                            lock["last_tpsl_error"] = "" if (not _need_init_sl and not _need_init_tp) else str(_rt_msg)[:200]
                                            _lk_dirty_tpsl = True
                                if _lk_dirty_tpsl:
                                    if (not _need_init_sl) and (not _need_init_tp):
                                        lock["last_tpsl_error"] = ""
                                        lock["mode"] = "App/API Live Execution (TP1/TP2/SL Synced)"
                                    save_autotrade_config({"active_trade_lock": lock}, sync_sheet=True)

                        # SL is set strictly once at entry/fill — NEVER auto-heal or reinforce missing SL on open positions.
                        # (TP1 Profit-Lock / 80% TP1 Breakeven / Halfway-to-TP2 ratchets still run below when in profit.)
                    elif e1_pending:
                        _pend_px = float(fetch_live_ticker(l_pair).get("last_price", 0.0) or 0.0)
                        _is_long_p = l_dir in ("LONG", "BUY")
                        _want_side = "BUY" if _is_long_p else "SELL"
                        _ran_to_tp1 = (_pend_px >= l_tp1) if (_is_long_p and _pend_px > 0 and l_tp1 > 0) else ((_pend_px <= l_tp1) if (not _is_long_p and _pend_px > 0 and l_tp1 > 0) else False)
                        _broke_sl = (_pend_px <= l_sl) if (_is_long_p and _pend_px > 0 and l_sl > 0) else ((_pend_px >= l_sl) if (not _is_long_p and _pend_px > 0 and l_sl > 0) else False)
                        _expired_e1 = (l_ts > 0 and (time.time() - l_ts) >= ENTRY1_LIMIT_EXPIRY_SEC)
                        if _ran_to_tp1 or _broke_sl or _expired_e1:
                            _c_cnt = cancel_coindcx_open_entry_orders(l_pair, e1_oid or None)
                            if _c_cnt == 0 and e1_oid:
                                cancel_coindcx_open_entry_orders(l_pair, order_id=None, side=_want_side.lower())
                            # Fail-closed verification: NEVER clear a pending lock until CoinDCX confirms BOTH
                            # that the resting order is absent AND that no live position opened in a fill/cancel race!
                            _oo_after = fetch_coindcx_open_orders(return_none_on_error=True)
                            _pos_after = _fetch_coindcx_active_positions_sync(return_none_on_error=True)
                            _filled_in_race = (
                                next((p for p in _pos_after if isinstance(p, dict) and p.get("pair") == l_pair), None)
                                if isinstance(_pos_after, list) else None
                            )
                            if _filled_in_race and _filled_in_race.get("id"):
                                _rc_ok, _rc_msg, _rc_det = sync_full_2entry_runner_to_position(
                                    pair=l_pair,
                                    direction=l_dir,
                                    entry1_px=float(_filled_in_race.get("entry_price") or l_entry),
                                    entry2_px=l_entry2,
                                    tp1_px=l_tp1,
                                    tp2_px=l_tp2,
                                    sl_px=l_sl,
                                    total_margin_inr=float(lock.get("margin_inr", 20000.0) or 20000.0),
                                    leverage=int(lock.get("leverage", 10) or 10),
                                    strategy_id=str(lock.get("strategy_id", "box_theory") or "box_theory"),
                                    set_sl=not bool(lock.get("initial_sl_set")),
                                    single_tp_only=is_single_tp_lock,
                                    matched_pos_override=_filled_in_race,
                                )
                                print(f"[Cancel-Race Fill Recovered] {l_pair}: filled before cancel; attached TP/SL (ok={_rc_ok}): {_rc_msg}")
                                if _rc_ok and isinstance((_rc_det or {}).get("lock"), dict):
                                    lock = _rc_det["lock"]
                                else:
                                    lock["entry1_pending"] = False
                                    lock["initial_sl_set"] = False
                                    lock["initial_tp_set"] = False
                                    lock["mode"] = "App/API Live Execution (TP/SL Pending Retry)"
                                    save_autotrade_config({"active_trade_lock": lock}, sync_sheet=True)
                                managed_locks[l_key] = lock
                                continue
                            _still_open_after = (
                                _oo_after is None
                                or _pos_after is None
                                or any(
                                    o.get("pair") == l_pair
                                    and o.get("stage") != "tpsl_exit"
                                    and str(o.get("side", "")).upper() == _want_side
                                    and (not e1_oid or str(o.get("id", "")) == e1_oid)
                                    for o in _oo_after
                                )
                            )
                            if _still_open_after:
                                print(f"[Cancel Verify Hold] {l_pair}: order still open or unverified after cancel attempt; keeping lock active.")
                                managed_locks[l_key] = lock
                                continue
                            clear_autotrade_active_lock(l_key, sync_sheet=True)
                            _why_c = "TP1 Reached Before Fill" if _ran_to_tp1 else ("SL Breached" if _broke_sl else "45m Limit Expired")
                            closed_notes.append(f"{l_pair} cancelled ({_why_c})")
                            continue

                        if l_ts > 0 and (time.time() - l_ts) >= 90 and fetch_coindcx_futures_balance().get("is_live_api"):
                            if not cached_open_orders_fetched:
                                cached_open_orders = fetch_coindcx_open_orders(return_none_on_error=True)
                                cached_open_orders_fetched = True
                            if cached_open_orders is None:
                                # Fail closed on transient open-orders API error: never drop a live pending lock!
                                managed_locks[l_key] = lock
                                continue
                            _still_open = any(
                                o.get("pair") == l_pair
                                and str(o.get("side", "")).upper() == _want_side
                                and (not e1_oid or str(o.get("id", "")) == e1_oid)
                                for o in cached_open_orders
                            )
                            if _still_open:
                                if lock.get("missing_count", 0) > 0:
                                    lock["missing_count"] = 0
                                    save_autotrade_config({"active_trade_lock": lock})
                            else:
                                miss_cnt = int(lock.get("missing_count", 0)) + 1
                                if miss_cnt >= 2:
                                    _pos_mchk = _fetch_coindcx_active_positions_sync(return_none_on_error=True)
                                    if _pos_mchk is None:
                                        managed_locks[l_key] = lock
                                        continue
                                    _filled_mchk = next((p for p in _pos_mchk if isinstance(p, dict) and p.get("pair") == l_pair), None)
                                    if _filled_mchk and _filled_mchk.get("id"):
                                        _rm_ok, _rm_msg, _rm_det = sync_full_2entry_runner_to_position(
                                            pair=l_pair,
                                            direction=l_dir,
                                            entry1_px=float(_filled_mchk.get("entry_price") or l_entry),
                                            entry2_px=l_entry2,
                                            tp1_px=l_tp1,
                                            tp2_px=l_tp2,
                                            sl_px=l_sl,
                                            total_margin_inr=float(lock.get("margin_inr", 20000.0) or 20000.0),
                                            leverage=int(lock.get("leverage", 10) or 10),
                                            strategy_id=str(lock.get("strategy_id", "box_theory") or "box_theory"),
                                            set_sl=not bool(lock.get("initial_sl_set")),
                                            single_tp_only=is_single_tp_lock,
                                            matched_pos_override=_filled_mchk,
                                        )
                                        print(f"[Missing-Order Fill Recovered] {l_pair}: filled before missing-order clear (ok={_rm_ok}): {_rm_msg}")
                                        if _rm_ok and isinstance((_rm_det or {}).get("lock"), dict):
                                            lock = _rm_det["lock"]
                                        managed_locks[l_key] = lock
                                        continue
                                    cancel_coindcx_open_entry_orders(l_pair, e1_oid or "")
                                    clear_autotrade_active_lock(l_key, sync_sheet=True)
                                    closed_notes.append(f"{l_pair} Entry 1 Limit cancelled on exchange")
                                    continue
                                lock["missing_count"] = miss_cnt
                                save_autotrade_config({"active_trade_lock": lock})
                        managed_locks[l_key] = lock
                        continue
                    elif l_ts > 0 and (time.time() - l_ts) >= 90 and fetch_coindcx_futures_balance().get("is_live_api"):
                        # Require 2 consecutive confirmed 200-OK missing position checks for THIS pair before releasing lock
                        miss_cnt = int(lock.get("missing_count", 0)) + 1
                        if miss_cnt >= 2:
                            cancel_coindcx_open_entry_orders(l_pair, lock.get("entry2_order_id", ""))
                            if _day_lock_after_trade:
                                _miss_px = float((fetch_live_ticker(l_pair) or {}).get("last_price", 0.0) or 0.0)
                                _miss_win = (_miss_px >= l_entry) if (l_dir in ("LONG", "BUY") and _miss_px > 0 and l_entry > 0) else ((_miss_px <= l_entry) if (_miss_px > 0 and l_entry > 0) else False)
                                set_daily_session_lock(
                                    "Daily Target Hit (1:3 R:R TP)" if _miss_win else "Daily Stop Loss Hit (Fixed SH/SL)",
                                    pair=l_pair,
                                )
                            clear_autotrade_active_lock(l_key, sync_sheet=True)
                            closed_notes.append(f"{l_pair} closed on exchange")
                            continue
                        else:
                            lock["missing_count"] = miss_cnt
                            save_autotrade_config({"active_trade_lock": lock})

                # Manage active position (Live or Staging Paper) via live ticker price
                if l_ts > 0 and (time.time() - l_ts) >= 15 and not e1_pending:
                    tk = fetch_live_ticker(l_pair)
                    px = float(tk.get("last_price", 0.0) or 0.0)
                    if px > 0:
                        is_long = l_dir in ("LONG", "BUY")
                        entry_side = "buy" if is_long else "sell"

                        if not tp1_already_hit and not lock.get("entry2_filled") and l_entry2 > 0:
                            swept_e2 = (px <= l_entry2 and px > l_sl) if is_long else (px >= l_entry2 and px < l_sl)
                            if swept_e2:
                                avg_e = round_asset_price((l_entry + l_entry2) / 2.0, l_entry)
                                tp1_d = min(abs(l_tp1 - avg_e), avg_e * 0.02)
                                new_tp1 = round_asset_price((avg_e + tp1_d) if is_long else (avg_e - tp1_d), l_entry)
                                lock["entry"] = avg_e
                                lock["tp1"] = new_tp1
                                lock["entry2_filled"] = True
                                l_entry = avg_e
                                l_tp1 = new_tp1
                                save_autotrade_config({"active_trade_lock": lock}, sync_sheet=not is_live_ex)

                        try:
                            import strategies as _strat_trail
                            if str(lock.get("strategy_id") or "") in _strat_trail.TRAIL_EMA200_STRATEGIES:
                                _trail_sl = round_asset_price(_strat_trail.live_ema200_trail_sl(l_pair, is_long), l_entry)
                                _tr_improves = (_trail_sl > l_sl) if is_long else (l_sl <= 0 or _trail_sl < l_sl)
                                _tr_valid = (_trail_sl < px * 0.999) if is_long else (_trail_sl > px * 1.001)
                                if _trail_sl > 0 and _tr_improves and _tr_valid:
                                    lock["stop_loss"] = _trail_sl
                                    l_sl = _trail_sl
                                    save_autotrade_config({"active_trade_lock": lock}, sync_sheet=not is_live_ex)
                                    if is_live_ex and matched_live_pos and matched_live_pos.get("id"):
                                        update_coindcx_position_tpsl(matched_live_pos["id"], tp_price=l_tp2, sl_price=_trail_sl, pair=l_pair)
                        except Exception as _tr_e:
                            print(f"[EMA200 Trail Notice] {l_pair}: {_tr_e}")
                        hit_tp2 = (px >= l_tp2) if (is_long and l_tp2 > 0) else ((px <= l_tp2) if (not is_long and l_tp2 > 0) else False)
                        hit_sl = (px <= l_sl) if (is_long and l_sl > 0) else ((px >= l_sl) if (not is_long and l_sl > 0) else False)

                        def _log_paper_close(
                            exit_p: float,
                            reason_str: str,
                            _lock_snap=dict(lock),
                            _l_pair=l_pair,
                            _l_dir=l_dir,
                            _is_long=is_long,
                            _l_tp1=l_tp1,
                            _l_tp2=l_tp2,
                            _l_sl=l_sl,
                            _is_live=is_live_ex,
                        ):
                            if _is_live:
                                return
                            e_p = float(_lock_snap.get("entry", 0.0) or 0.0)
                            m_inr = float(_lock_snap.get("margin_inr", 20000.0) or 20000.0)
                            lev_v = int(_lock_snap.get("leverage", 10) or 10)
                            raw_pct = ((exit_p - e_p) / e_p) if (_is_long and e_p > 0) else (((e_p - exit_p) / e_p) if e_p > 0 else 0.0)
                            # If TP1 was already hit on a 50/50 strategy, blend 50% at TP1/scale-out + 50% at exit_p
                            _sid_p = str(_lock_snap.get("strategy_id", ""))
                            is_s3_p = (_sid_p == "ema9_retest")
                            is_fx_p = (_sid_p == "box_fixed_rr")
                            is_mtf_p = (_sid_p == "mtf_ema50_1d_4h_1h")
                            if _lock_snap.get("tp1_hit") and not is_s3_p and not is_fx_p and e_p > 0:
                                _half_px = float(_lock_snap.get("mtf_scale_out_px") or _l_tp1 or 0.0) if is_mtf_p else _l_tp1
                                if _half_px > 0:
                                    tp1_pct = ((_half_px - e_p) / e_p) if _is_long else ((e_p - _half_px) / e_p)
                                    raw_pct = 0.5 * tp1_pct + 0.5 * raw_pct
                            if is_fx_p:
                                _fx_fee_rt = (0.0004 if raw_pct > 0 else 0.0007) * 1.18
                                roe_v = round(((raw_pct - _fx_fee_rt) * lev_v) * 100.0, 2)
                            elif is_mtf_p:
                                _mtf_fee_rt = (0.0005 + 0.0005) * 1.18 + 0.0010
                                roe_v = round(((raw_pct - _mtf_fee_rt) * lev_v) * 100.0, 2)
                            else:
                                roe_v = round((raw_pct * lev_v - 0.0118) * 100.0, 2)
                            net_inr = round(m_inr * (roe_v / 100.0), 2)

                            # Synchronously settle Staging Paper Wallet & flush durable state to Google Sheet
                            pw_after = 0.0
                            try:
                                cur_cfg_p = get_autotrade_config()
                                pw_snap_before = get_paper_wallet_snapshot(cur_cfg_p)
                                cur_pw = float(pw_snap_before.get("total_inr", 0.0) or 0.0)
                                pw_after = round(max(0.0, cur_pw + net_inr), 2)
                                tot_real_pnl = round(float(cur_cfg_p.get("paper_realized_pnl_inr", 0.0) or 0.0) + net_inr, 2)
                                today_p = get_box_trading_day_str()
                                p_ds = cur_cfg_p.get("paper_daily_start_wallet")
                                if not (isinstance(p_ds, dict) and p_ds.get("date") == today_p and float(p_ds.get("inr", 0.0) or 0.0) > 0):
                                    p_ds = {"date": today_p, "inr": round(cur_pw, 2)}
                                save_autotrade_config({
                                    "paper_wallet_inr": pw_after,
                                    "paper_starting_wallet_inr": float(cur_cfg_p.get("paper_starting_wallet_inr", 0.0) or cur_pw),
                                    "paper_daily_start_wallet": p_ds,
                                    "paper_realized_pnl_inr": tot_real_pnl,
                                }, sync_sheet=True)
                                check_live_daily_loss_stop(get_paper_wallet_snapshot())
                            except Exception as _pwe:
                                print(f"[Paper Wallet Settle Notice]: {_pwe}")

                            outcome_lbl = "PAPER_WIN" if net_inr >= 0 else "PAPER_LOSS"
                            sign_s = "+" if net_inr >= 0 else "-"
                            status_cell = f"{outcome_lbl} ({'+' if roe_v >= 0 else ''}{roe_v:.2f}% ROE | {sign_s}Rs.{abs(net_inr):,.0f} @ ${exit_p})"
                            _strat_names_p = {
                                "mtf_ema50_1d_4h_1h": "MTF 50 EMA Trend 1D/4H/1H (Paper AutoTrade)",
                                "box_fixed_rr": "Box Fixed 1:3 R:R (AutoTrade)",
                                "box_theory": "Strategy 1: Box Theory Sweep (Staging Paper AutoTrade)",
                                "ema50_200": "Strategy 4: 15m 50/200 EMA Pullback (Staging Paper AutoTrade)",
                                "ema9_retest": "Strategy 3: 9 EMA Touch & Confirm (Staging Paper AutoTrade)",
                            }
                            _s_name_p = _strat_names_p.get(str(_lock_snap.get("strategy_id", "box_theory")), "Staging Paper AutoTrade")
                            _v_tag_c = f"v{_REQUIRED_DAEMON_VERSION}"

                            _close_payload = {
                                "entry_time": _lock_snap.get("opened_at", ""),
                                "exit_time": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
                                "pair": _l_pair,
                                "direction": _l_dir,
                                "entry_price": e_p,
                                "stop_loss": _l_sl,
                                "tp1": _l_tp1,
                                "tp2": _l_tp2,
                                "qty": round(float(_lock_snap.get("qty1", 0.0) or 0.0) + float(_lock_snap.get("qty2", 0.0) or 0.0), 4),
                                "margin_inr": m_inr,
                                "leverage": lev_v,
                                "strategy_name": _s_name_p,
                                "exit_price": exit_p,
                                "exit_reason": f"[STAGING PAPER | {_v_tag_c}] {reason_str}",
                                "net_pnl_inr": net_inr,
                                "roe_pct": roe_v,
                                "paper_wallet_after_inr": pw_after,
                                "is_staging_paper": True,
                                "update_live_sheet_status": status_cell,
                            }
                            try:
                                import sheets_logger
                                for _attempt_c, _delay_c in enumerate((0.5, 1.0, 0.0)):
                                    try:
                                        if sheets_logger.log_trade_closed(_close_payload):
                                            return True
                                    except Exception as _ce_inner:
                                        print(f"[Paper Close Log Retry {_attempt_c + 1}]: {_ce_inner}")
                                    if _delay_c > 0:
                                        time.sleep(_delay_c)
                            except Exception as _ce:
                                print(f"[Paper Close Log Notice]: {_ce}")
                            return False

                        # Full Exit at TP2 or Stop Loss (Catastrophe SL or Ratcheted Runner SL)
                        is_mtf_split_lock = (
                            str(lock.get("strategy_id") or "") == "mtf_ema50_1d_4h_1h"
                            or str(lock.get("tp1_order_id") or "") == "MTF_SPLIT_4H_1D"
                        )
                        if hit_tp2 or hit_sl:
                            if is_live_ex:
                                cancel_coindcx_open_entry_orders(l_pair, lock.get("entry2_order_id", ""))
                                if live_positions is None or matched_live_pos is not None:
                                    # Fail-closed: NEVER clear the active lock if live positions couldn't be verified
                                    # OR while the CoinDCX position is STILL OPEN on the exchange!
                                    if matched_live_pos is not None:
                                        print(
                                            f"[Live Lock Preserved] {l_pair}: price ${px:,.4f} crossed "
                                            f"{'TP2' if hit_tp2 else 'SL'} (${l_tp2 if hit_tp2 else l_sl:,.4f}) "
                                            f"but CoinDCX position is still open — retaining lock until exchange confirms close."
                                        )
                                    if not is_mtf_split_lock:
                                        managed_locks[l_key] = lock
                                        continue
                                    # For MTF split locks, fall through so 4H scale-out / 1D 50 EMA runner exit stays active.
                                else:
                                    if _day_lock_after_trade and not is_mtf_split_lock:
                                        _trade_won = hit_tp2 or ((l_sl >= l_entry) if is_long else (0 < l_sl <= l_entry))
                                        set_daily_session_lock(
                                            ("Daily Target Hit (1:3 R:R TP)" if hit_tp2 else "Daily Stop Loss Hit (Fixed SH/SL)") if is_fixed_rr_lock
                                            else ("Daily Win: trade closed in profit" if _trade_won else "Daily Loss: trade stopped out"),
                                            pair=l_pair,
                                            sync_sheet=True,
                                        )
                                    if is_mtf_split_lock:
                                        _is_w_mtf = hit_tp2 or ((l_sl >= l_entry) if is_long else (0 < l_sl <= l_entry))
                                        record_mtf_trade_outcome(l_pair, l_dir, is_full_sl=(hit_sl and not tp1_already_hit), is_win=_is_w_mtf)
                                    clear_autotrade_active_lock(l_key, sync_sheet=True)
                                    closed_notes.append(f"{l_pair} completed ({'TP2' if hit_tp2 else 'SL'})")
                                    continue
                            else:
                                if is_fixed_rr_lock:
                                    _exit_r = "Fixed 1:3 R:R Target Hit (100%)" if hit_tp2 else "Fixed Structural Stop Loss Hit"
                                elif is_mtf_split_lock:
                                    _exit_r = "MTF Runner BE SL Hit" if (hit_sl and tp1_already_hit) else ("MTF Initial 4H Swing SL Hit" if hit_sl else "MTF Far TP2 Hit")
                                elif is_single_tp_lock:
                                    _exit_r = "Broken-Box Single 30d TP Hit" if hit_tp2 else ("Broken-Box Trailing/BE SL Hit" if lock.get("be_ratcheted") else "Broken-Box Initial SL Hit")
                                else:
                                    _exit_r = "TP2 Target Hit" if hit_tp2 else ("Profit-Locked SL Hit" if tp1_already_hit else ("80% TP1 Breakeven SL Hit" if lock.get("tp1_80pct_be_ratcheted") else "Stop Loss Hit"))
                                _log_paper_close(l_sl if (is_mtf_split_lock and hit_sl and l_sl > 0) else px, _exit_r)
                                if is_mtf_split_lock:
                                    _is_w_mtf_p = hit_tp2 or ((l_sl >= l_entry) if is_long else (0 < l_sl <= l_entry))
                                    record_mtf_trade_outcome(l_pair, l_dir, is_full_sl=(hit_sl and not tp1_already_hit), is_win=_is_w_mtf_p)
                                if _day_lock_after_trade and not is_mtf_split_lock:
                                    _trade_won = hit_tp2 or ((l_sl >= l_entry) if is_long else (0 < l_sl <= l_entry))
                                    set_daily_session_lock(
                                        ("Daily Target Hit (1:3 R:R TP)" if hit_tp2 else "Daily Stop Loss Hit (Fixed SH/SL)") if is_fixed_rr_lock
                                        else ("Daily Win: trade closed in profit" if _trade_won else "Daily Loss: trade stopped out"),
                                        pair=l_pair,
                                        sync_sheet=True,
                                    )
                                clear_autotrade_active_lock(l_key, sync_sheet=True)
                                closed_notes.append(f"{l_pair} completed ({'TP2' if hit_tp2 else 'SL'})")
                                continue

                        # Box Fixed 1:3 R:R: STRICTLY NO TP1 50% partial book, NO breakeven trail, NO runner ratchet.
                        if is_fixed_rr_lock:
                            managed_locks[l_key] = lock
                            continue

                        # v40 Broken-Box Single-TP (`BOX_SINGLE_TP_ONLY`): NO partial TP1, but monotonic step-trail
                        # (+1.0R -> BE +0.25%, +1.5R -> +0.5R, +2.0R -> +1.0R) prevents round-trip givebacks!
                        if is_single_tp_lock:
                            try:
                                import strategies as _strat_brk
                                _brk_trail_on = bool(_strat_brk.get_strategy_tuning().get("box_broken_trail_be_enabled", True))
                                if _brk_trail_on and l_entry > 0 and l_sl > 0 and px > 0:
                                    _init_sl_brk = float(lock.get("initial_sl") or l_sl)
                                    _next_brk_sl, _brk_stage = _strat_brk.compute_broken_box_trail_sl(
                                        is_long=is_long,
                                        entry=l_entry,
                                        initial_sl=_init_sl_brk,
                                        cur_sl=l_sl,
                                        px=px,
                                        fee_be_pct=0.0025,
                                    )
                                    if _brk_stage > 0 and _next_brk_sl > 0:
                                        _valid_live_sl = (_next_brk_sl < px * 0.999) if is_long else (_next_brk_sl > px * 1.001)
                                        _sl_applied = True
                                        if is_live_ex:
                                            if matched_live_pos and matched_live_pos.get("id") and _valid_live_sl:
                                                _sl_applied, _ = update_coindcx_position_tpsl(
                                                    matched_live_pos["id"], tp_price=l_tp2, sl_price=_next_brk_sl, pair=l_pair
                                                )
                                            else:
                                                _sl_applied = False
                                        if _sl_applied:
                                            lock["initial_sl"] = _init_sl_brk
                                            lock["stop_loss"] = _next_brk_sl
                                            lock["be_ratcheted"] = True
                                            lock["trail_stage"] = max(int(lock.get("trail_stage", 0) or 0), int(_brk_stage))
                                            l_sl = _next_brk_sl
                                            save_autotrade_config({"active_trade_lock": lock}, sync_sheet=True)
                                            closed_notes.append(f"{l_pair} broken-box SL trailed (stage {_brk_stage}) -> ${_next_brk_sl}")
                            except Exception as _be_err:
                                print(f"[v{_MANUAL_BOX_VERSION} Broken-Box Trail Notice] {l_pair}: {_be_err}")
                            managed_locks[l_key] = lock
                            continue

                        if is_mtf_split_lock:
                            # MTF 1D/4H/1H Split Trailing Exit (v2 Restart-Safe):
                            #   - Hydrates persisted `scaled_out`, `runner_be_price`, `initial_sl`, `leverage_used`, `entry_ts`
                            #     from disk JSON so an app restart NEVER double-scales or drops runner trailing logic.
                            try:
                                import strategies as _strat_mtf
                                _persisted_mtf = None
                                try:
                                    import signal_monitor as _sm_mtf
                                    _persisted_mtf = _sm_mtf.get_mtf_position_state(l_pair)
                                except Exception:
                                    _sm_mtf = None
                                _eff_scaled_out = bool(
                                    tp1_already_hit
                                    or lock.get("scaled_out", False)
                                    or ((_persisted_mtf or {}).get("scaled_out", False))
                                )
                                _init_sl_val = float(
                                    lock.get("initial_sl")
                                    or (_persisted_mtf or {}).get("initial_sl")
                                    or l_sl
                                    or 0.0
                                )
                                _lev_used_val = int(
                                    lock.get("leverage_used")
                                    or (_persisted_mtf or {}).get("leverage_used")
                                    or lock.get("leverage", 5)
                                    or 5
                                )
                                _entry_ts_val = float(
                                    lock.get("entry_ts")
                                    or (_persisted_mtf or {}).get("entry_ts")
                                    or l_ts
                                    or time.time()
                                )
                                _runner_be_val = float(
                                    lock.get("runner_be_price")
                                    or (_persisted_mtf or {}).get("runner_be_price")
                                    or 0.0
                                )
                                if _eff_scaled_out and not tp1_already_hit:
                                    lock["tp1_hit"] = True
                                    lock["scaled_out"] = True
                                    tp1_already_hit = True
                                    if float((_persisted_mtf or {}).get("scale_out_px", 0.0) or 0.0) > 0:
                                        lock["mtf_scale_out_px"] = float(_persisted_mtf["scale_out_px"])
                                    if _runner_be_val > 0:
                                        lock["runner_be_price"] = _runner_be_val
                                        lock["stop_loss"] = _runner_be_val
                                        l_sl = _runner_be_val
                                    save_autotrade_config({"active_trade_lock": lock}, sync_sheet=not is_live_ex)
                                lock.setdefault("initial_sl", _init_sl_val)
                                lock.setdefault("leverage_used", _lev_used_val)
                                lock.setdefault("entry_ts", _entry_ts_val)
                                lock.setdefault("scaled_out", _eff_scaled_out)
                                lock.setdefault("runner_be_price", _runner_be_val)

                                _mtf_chk = _strat_mtf.live_mtf_ema50_exit_check(
                                    pair=l_pair,
                                    is_long=is_long,
                                    entry_px=l_entry,
                                    opened_ts=_entry_ts_val,
                                    already_scaled_out=_eff_scaled_out,
                                )

                                # v47 Active Structure & Reversal Manager (45m-1h PDH/PDL Break-or-Bail + Pre-Scale +0.85R/+1.4R Guard)
                                if (not _eff_scaled_out) and (not _mtf_chk.get("full_exit_1d")):
                                    _act_mtf = _strat_mtf.evaluate_active_structure_and_reversal_guard(
                                        pair=l_pair,
                                        is_long=is_long,
                                        entry_px=float(lock.get("orig_entry") or l_entry),
                                        avg_entry_px=l_entry,
                                        init_sl_px=_init_sl_val,
                                        cur_sl_px=l_sl,
                                        opened_ts=_entry_ts_val,
                                        near_sr_level=float(lock.get("near_sr_level", 0.0) or 0.0),
                                        sr_checked=bool(lock.get("sr_checked", False)),
                                        already_scaled_out=False,
                                        strategy_id="mtf_ema50_1d_4h_1h",
                                        live_px=px,
                                    )
                                    _meta_dirty = False
                                    if float(_act_mtf.get("near_sr_level", 0.0) or 0.0) > 0 and not float(lock.get("near_sr_level", 0.0) or 0.0):
                                        lock["near_sr_level"] = float(_act_mtf["near_sr_level"])
                                        _meta_dirty = True
                                    if _act_mtf.get("sr_checked") and not lock.get("sr_checked"):
                                        lock["sr_checked"] = True
                                        _meta_dirty = True
                                    if _act_mtf.get("early_exit") and not _mtf_chk.get("scale_out_50"):
                                        if is_live_ex and matched_live_pos and matched_live_pos.get("id"):
                                            exit_coindcx_position(matched_live_pos["id"], pair=l_pair)
                                        elif not is_live_ex:
                                            _log_paper_close(px, f"MTF Active Guard Exit ({_act_mtf.get('reason', '')})")
                                        if _sm_mtf is not None:
                                            try:
                                                _sm_mtf.clear_mtf_position_state(l_pair)
                                            except Exception:
                                                pass
                                        clear_autotrade_active_lock(l_key, sync_sheet=True)
                                        closed_notes.append(f"{l_pair} MTF active S/R reversal exited")
                                        continue
                                    _new_act_sl = float(_act_mtf.get("new_sl", 0.0) or 0.0)
                                    _is_act_be = bool(_act_mtf.get("be_locked"))
                                    _act_tier = str(_act_mtf.get("ratchet_tier") or ("be" if _is_act_be else "085r"))
                                    _tier_unratcheted = (
                                        (not lock.get("be_locked"))
                                        if (_is_act_be or _act_tier == "be")
                                        else (
                                            (not lock.get("pre_tp1_085r_ratcheted") and not lock.get("be_locked"))
                                            if _act_tier == "085r"
                                            else (not lock.get("pre_tp1_tier0_ratcheted") and not lock.get("pre_tp1_085r_ratcheted") and not lock.get("be_locked"))
                                        )
                                    )
                                    _allow_act_ratchet = (
                                        (not _mtf_chk.get("scale_out_50"))
                                        and _new_act_sl > 0
                                        and _tier_unratcheted
                                    )
                                    if _allow_act_ratchet:
                                        lock["stop_loss"] = _new_act_sl
                                        l_sl = _new_act_sl
                                        lock["pre_tp1_tier0_ratcheted"] = True
                                        if _is_act_be or _act_tier == "be":
                                            lock["pre_tp1_085r_ratcheted"] = True
                                            lock["be_locked"] = True
                                            lock["runner_be_price"] = _new_act_sl
                                        elif _act_tier == "085r":
                                            lock["pre_tp1_085r_ratcheted"] = True
                                        save_autotrade_config({"active_trade_lock": lock}, sync_sheet=True)
                                        if is_live_ex and matched_live_pos and matched_live_pos.get("id"):
                                            update_coindcx_position_tpsl(matched_live_pos["id"], tp_price=l_tp2, sl_price=_new_act_sl, pair=l_pair)
                                    elif _meta_dirty:
                                        save_autotrade_config({"active_trade_lock": lock}, sync_sheet=False)
                                if _mtf_chk.get("full_exit_1d"):
                                    if is_live_ex and matched_live_pos and matched_live_pos.get("id"):
                                        exit_coindcx_position(matched_live_pos["id"], pair=l_pair)
                                    elif not is_live_ex:
                                        _r_lbl = "MTF Split 50% 4H + 50% 1D 50 EMA Exit" if _eff_scaled_out else f"MTF 1D 50 EMA Exit ({_mtf_chk.get('reason', '')})"
                                        _log_paper_close(px, _r_lbl)
                                    if _sm_mtf is not None:
                                        try:
                                            _sm_mtf.clear_mtf_position_state(l_pair)
                                        except Exception:
                                            pass
                                    clear_autotrade_active_lock(l_key, sync_sheet=True)
                                    closed_notes.append(f"{l_pair} MTF 1D 50 EMA runner exited")
                                    continue
                                if _mtf_chk.get("scale_out_50") and not _eff_scaled_out:
                                    _scale_exec_ok = True
                                    _small_lot_full_runner = False
                                    if is_live_ex and matched_live_pos:
                                        _op_qty = float(matched_live_pos.get("quantity", 0.0) or 0.0)
                                        _init_q = float(lock.get("qty1", _op_qty) or _op_qty)
                                        if _op_qty > 0 and _op_qty >= _init_q * 0.72:
                                            _u_inr_sc = float(get_coindcx_live_usdt_inr_rate() or 85.0)
                                            _full_notional_inr = _op_qty * px * _u_inr_sc
                                            _half_q = format_order_quantity(l_pair, _op_qty * 0.5)
                                            _half_notional_inr = _half_q * px * _u_inr_sc
                                            _p_lev = int(round(float(matched_live_pos.get("leverage", _lev_used_val) or _lev_used_val)))
                                            if _half_notional_inr < 2448.0:
                                                if _full_notional_inr >= 4950.0 and px > 0 and _u_inr_sc > 0:
                                                    _min_q_2500 = format_order_quantity(l_pair, (2500.0 / _u_inr_sc) / px)
                                                    _rem_notional = max(0.0, (_op_qty - _min_q_2500) * px * _u_inr_sc)
                                                    if 0 < _min_q_2500 < _op_qty and _rem_notional >= 2448.0:
                                                        _half_q = _min_q_2500
                                                    else:
                                                        _small_lot_full_runner = True
                                                        _half_q = 0.0
                                                else:
                                                    _small_lot_full_runner = True
                                                    _half_q = 0.0
                                            if _half_q > 0 and not _small_lot_full_runner:
                                                _ok_sc, _msg_sc, _ = place_coindcx_futures_order(
                                                    pair=l_pair,
                                                    side="SELL" if is_long else "BUY",
                                                    quantity=_half_q,
                                                    leverage=_p_lev,
                                                    order_type="market_order",
                                                    margin_currency="INR",
                                                )
                                                if not _ok_sc:
                                                    _scale_exec_ok = False
                                                    print(f"[MTF 4H Scale-Out Retry Pending] {l_pair}: {_msg_sc}")
                                    if _scale_exec_ok:
                                        _be_sl = float(_mtf_chk.get("be_sl", 0.0) or 0.0)
                                        _be_ok = (
                                            _be_sl > 0
                                            and ((_be_sl > l_sl and _be_sl < px * 0.999) if is_long else ((l_sl <= 0 or _be_sl < l_sl) and _be_sl > px * 1.001))
                                        )
                                        lock["tp1_hit"] = True
                                        lock["scaled_out"] = True
                                        lock["mtf_scale_out_px"] = px
                                        lock["initial_sl"] = _init_sl_val
                                        lock["leverage_used"] = _lev_used_val
                                        lock["entry_ts"] = _entry_ts_val
                                        if _be_ok:
                                            lock["stop_loss"] = _be_sl
                                            lock["runner_be_price"] = _be_sl
                                            l_sl = _be_sl
                                        else:
                                            lock["runner_be_price"] = _runner_be_val
                                        _sc_tag = (
                                            f"[Small-Lot <₹4,950: Full Runner @ ${px:,.4f}"
                                            if _small_lot_full_runner
                                            else f"[50% 4H Scaled Out @ ${px:,.4f}"
                                        )
                                        lock["mode"] = f"{lock.get('mode', 'MTF Trade')} {_sc_tag}" + (f" -> BE SL ${l_sl:,.4f}]" if _be_ok else "]")
                                        save_autotrade_config({"active_trade_lock": lock}, sync_sheet=True)
                                        if _sm_mtf is not None:
                                            _sm_mtf.save_mtf_position_state(
                                                l_pair,
                                                scaled_out=True,
                                                runner_be_price=float(lock.get("runner_be_price", 0.0) or 0.0),
                                                initial_sl=_init_sl_val,
                                                leverage_used=_lev_used_val,
                                                entry_ts=_entry_ts_val,
                                                direction=l_dir,
                                                entry_price=l_entry,
                                                scale_out_px=px,
                                            )
                                        if _be_ok and is_live_ex and matched_live_pos and matched_live_pos.get("id"):
                                            update_coindcx_position_tpsl(matched_live_pos["id"], tp_price=l_tp2, sl_price=_be_sl, pair=l_pair)
                                elif _eff_scaled_out and not bool(lock.get("mtf_reloaded", False)):
                                    # v47 Post-Scale-Out Structural Reload (Zero-Giveback Pyramid: only when natural 4H Swing SL > new blended entry + fees)
                                    _u_inr_rl = float(get_coindcx_live_usdt_inr_rate() or 85.0)
                                    if is_live_ex:
                                        _w_rl = fetch_coindcx_futures_balance(force_refresh=False) or {}
                                        _avail_rl = float(_w_rl.get("available_inr", 0.0) or 0.0)
                                        _open_q_rl = float((matched_live_pos or {}).get("quantity", 0.0) or 0.0)
                                    else:
                                        _w_rl = get_paper_wallet_snapshot(cfg)
                                        _avail_rl = float(_w_rl.get("available_inr", 0.0) or 0.0)
                                        _open_q_rl = float(lock.get("open_qty_after_scale") or (float(lock.get("qty1", 0.0) or 0.0) * 0.5))
                                    _rl_chk = _strat_mtf.evaluate_mtf_structural_reload(
                                        pair=l_pair,
                                        is_long=is_long,
                                        orig_entry_px=float(lock.get("orig_entry") or l_entry),
                                        cur_avg_entry_px=l_entry,
                                        init_sl_px=_init_sl_val,
                                        open_qty=_open_q_rl,
                                        leverage_used=_lev_used_val,
                                        already_scaled_out=True,
                                        already_reloaded=False,
                                        avail_inr=_avail_rl,
                                        usd_inr=_u_inr_rl,
                                        opened_ts=_entry_ts_val,
                                    )
                                    if _rl_chk.get("reload"):
                                        _rl_ok = True
                                        if is_live_ex:
                                            _rl_ok, _rl_msg, _ = place_coindcx_futures_order(
                                                pair=l_pair,
                                                side="BUY" if is_long else "SELL",
                                                quantity=float(_rl_chk["add_qty"]),
                                                leverage=_lev_used_val,
                                                order_type="market_order",
                                                margin_currency="INR",
                                            )
                                            if not _rl_ok:
                                                print(f"[MTF Structural Reload Notice] {l_pair}: {_rl_msg}")
                                        if _rl_ok:
                                            lock["orig_entry"] = float(lock.get("orig_entry") or l_entry)
                                            lock["entry"] = float(_rl_chk["new_avg_entry"])
                                            lock["qty1"] = format_order_quantity(l_pair, _open_q_rl + float(_rl_chk["add_qty"]))
                                            lock["margin_inr"] = round(float(lock.get("margin_inr", 0.0) or 0.0) + float(_rl_chk["add_margin_inr"]), 2)
                                            lock["stop_loss"] = float(_rl_chk["new_sl"])
                                            lock["runner_be_price"] = float(_rl_chk["new_sl"])
                                            lock["mtf_reloaded"] = True
                                            l_entry = float(_rl_chk["new_avg_entry"])
                                            l_sl = float(_rl_chk["new_sl"])
                                            lock["mode"] = (
                                                f"{lock.get('mode', 'MTF Trade')} "
                                                f"[50% Reloaded @ ${_rl_chk['reload_px']:,.4f} -> Blended ${l_entry:,.4f} | 4H SL ${l_sl:,.4f}]"
                                            )
                                            save_autotrade_config({"active_trade_lock": lock}, sync_sheet=True)
                                            if _sm_mtf is not None:
                                                _sm_mtf.save_mtf_position_state(
                                                    l_pair,
                                                    scaled_out=True,
                                                    runner_be_price=l_sl,
                                                    initial_sl=_init_sl_val,
                                                    leverage_used=_lev_used_val,
                                                    entry_ts=_entry_ts_val,
                                                    direction=l_dir,
                                                    entry_price=l_entry,
                                                    scale_out_px=float(lock.get("mtf_scale_out_px", px) or px),
                                                )
                                            if is_live_ex and matched_live_pos and matched_live_pos.get("id"):
                                                update_coindcx_position_tpsl(matched_live_pos["id"], tp_price=l_tp2, sl_price=l_sl, pair=l_pair)
                            except Exception as _mtf_e:
                                print(f"[MTF Split Exit Notice] {l_pair}: {_mtf_e}")
                            managed_locks[l_key] = lock
                            continue

                        # Stage 1: Price reaches TP1 -> Book 50%, Cancel Entry 2, Ratchet SL to Profit Lock
                        hit_tp1 = (px >= l_tp1) if (is_long and l_tp1 > 0) else ((px <= l_tp1) if (not is_long and l_tp1 > 0) else False)
                        partial_tp1_already_filled = False
                        if is_live_ex and matched_live_pos and not tp1_already_hit:
                            open_pos_qty_chk = float(matched_live_pos.get("quantity", 0.0) or 0.0)
                            init_qty1_chk = float(lock.get("qty1", open_pos_qty_chk) or open_pos_qty_chk)
                            if init_qty1_chk > 0 and open_pos_qty_chk > 0 and open_pos_qty_chk <= init_qty1_chk * 0.68:
                                partial_tp1_already_filled = True
                                hit_tp1 = True

                        prev_15m_h, prev_15m_l = None, None
                        if not tp1_already_hit and l_tp1 > 0:
                            wicked_tp1, prev_15m_h, prev_15m_l = _check_recent_15m_tp1_touch_and_prev_hl(l_pair, is_long, l_tp1, l_ts)
                            if wicked_tp1:
                                hit_tp1 = True

                        if hit_tp1 and not tp1_already_hit:
                            if is_live_ex and not lock.get("entry2_filled"):
                                cancel_coindcx_open_entry_orders(l_pair, lock.get("entry2_order_id", ""), side=entry_side)
                                lock["entry2_cancelled"] = True

                            is_s3_lock = (str(lock.get("strategy_id", "")) == "ema9_retest") or (str(lock.get("tp1_order_id", "")) == "STRATEGY3_FULL_RUNNER_SL_RATCHET")
                            _tp1_exec_ok = True
                            _tp1_small_lot_runner = False
                            if is_live_ex and matched_live_pos and not is_s3_lock:
                                open_pos_qty = float(matched_live_pos.get("quantity", 0.0) or 0.0)
                                init_qty1 = float(lock.get("qty1", open_pos_qty) or open_pos_qty)
                                tp1_oid = str(lock.get("tp1_order_id", ""))
                                if not partial_tp1_already_filled and open_pos_qty >= init_qty1 * 0.75:
                                    if tp1_oid and tp1_oid != "DAEMON_50PCT_REDUCE_AT_TP1":
                                        cancel_coindcx_open_entry_orders(l_pair, tp1_oid, side="sell" if is_long else "buy")
                                    _u_inr_tp1 = float(get_coindcx_live_usdt_inr_rate() or 85.0)
                                    _full_notional_tp1 = open_pos_qty * px * _u_inr_tp1
                                    half_pos_qty = format_order_quantity(l_pair, open_pos_qty * 0.5)
                                    _half_notional_tp1 = half_pos_qty * px * _u_inr_tp1
                                    pos_lev = int(round(float(matched_live_pos.get("leverage", lock.get("leverage", 10)) or 10)))
                                    opp_side = "SELL" if is_long else "BUY"
                                    if _half_notional_tp1 < 2448.0:
                                        if _full_notional_tp1 >= 4950.0 and px > 0 and _u_inr_tp1 > 0:
                                            _min_q_tp1 = format_order_quantity(l_pair, (2500.0 / _u_inr_tp1) / px)
                                            _rem_notional_tp1 = max(0.0, (open_pos_qty - _min_q_tp1) * px * _u_inr_tp1)
                                            if 0 < _min_q_tp1 < open_pos_qty and _rem_notional_tp1 >= 2448.0:
                                                half_pos_qty = _min_q_tp1
                                            else:
                                                _tp1_small_lot_runner = True
                                                half_pos_qty = 0.0
                                        else:
                                            _tp1_small_lot_runner = True
                                            half_pos_qty = 0.0
                                    if half_pos_qty > 0 and not _tp1_small_lot_runner:
                                        _ok_tp1_o, _msg_tp1_o, _ = place_coindcx_futures_order(
                                            pair=l_pair,
                                            side=opp_side,
                                            quantity=half_pos_qty,
                                            leverage=pos_lev,
                                            order_type="market_order",
                                            margin_currency="INR",
                                        )
                                        if not _ok_tp1_o:
                                            _tp1_exec_ok = False
                                            print(f"[TP1 50% Scale-Out Retry Pending] {l_pair}: {_msg_tp1_o}")

                            if _tp1_exec_ok:
                                ratcheted_sl = compute_tp1_profit_lock_sl(
                                    pair=l_pair,
                                    direction=l_dir,
                                    entry_px=l_entry,
                                    tp1_px=l_tp1,
                                    prev_candle_high=prev_15m_h,
                                    prev_candle_low=prev_15m_l,
                                )
                                lock["tp1_hit"] = True
                                lock["stop_loss"] = ratcheted_sl
                                _tp1_lbl_m = (
                                    f"[TP1 Small-Lot <₹4,950 Full Runner -> SL Profit-Locked @ ${ratcheted_sl}]"
                                    if _tp1_small_lot_runner
                                    else f"[TP1 50% Booked -> SL Profit-Locked @ ${ratcheted_sl}]"
                                )
                                lock["mode"] = f"{lock.get('mode', 'App Trade')} {_tp1_lbl_m}"
                                l_sl = ratcheted_sl
                                _hist_tp1 = list(cfg.get("history") or [])
                                for _hh in _hist_tp1:
                                    if isinstance(_hh, dict) and _hh.get("pair") == l_pair and abs(float(_hh.get("opened_ts", 0.0) or 0.0) - l_ts) < 5.0:
                                        _hh["tp1_hit"] = True
                                save_autotrade_config({"active_trade_lock": lock, "history": _hist_tp1[:30]}, sync_sheet=True)

                                min_prof_sl = round_asset_price(l_entry * (1.0018 if is_long else 0.9982), l_entry)
                                r_in_prof = (ratcheted_sl >= min_prof_sl) if is_long else (ratcheted_sl <= min_prof_sl)
                                r_valid_px = (ratcheted_sl < px * 0.999) if is_long else (ratcheted_sl > px * 1.001)
                                if is_live_ex and matched_live_pos and matched_live_pos.get("id") and r_in_prof and r_valid_px:
                                    update_coindcx_position_tpsl(matched_live_pos["id"], tp_price=l_tp2, sl_price=ratcheted_sl, pair=l_pair)

                        # Stage 2 (Structural Runner): Halfway-to-TP2 SL Ratchet -> TP2 Target
                        elif tp1_already_hit and l_tp1 > 0:
                            should_exit_r, next_runner_sl, _ = _evaluate_smart_hybrid_runner_step(
                                pair=l_pair,
                                is_long=is_long,
                                entry_p=l_entry,
                                tp1_p=l_tp1,
                                cur_sl=l_sl,
                                opened_ts=l_ts,
                                strategy_id=str(lock.get("strategy_id") or "box_theory"),
                            )
                            if should_exit_r:
                                if is_live_ex and matched_live_pos and matched_live_pos.get("id"):
                                    exit_coindcx_position(matched_live_pos["id"], pair=l_pair)
                                elif not is_live_ex:
                                    _log_paper_close(px, "Smart Hybrid Runner Exit (9 EMA / 20% ATR Pullback)")
                                clear_autotrade_active_lock(l_key, sync_sheet=True)
                                closed_notes.append(f"{l_pair} runner exited")
                                continue

                            if l_tp2 > 0:
                                mid_runner = 0.5 * (l_tp1 + l_tp2)
                                hit_mid_runner = (px >= mid_runner) if is_long else (px <= mid_runner)
                                if hit_mid_runner:
                                    lock["runner_halfway_ratcheted"] = True
                                    if is_long and next_runner_sl < l_tp1:
                                        next_runner_sl = l_tp1
                                    elif (not is_long) and (next_runner_sl <= 0 or next_runner_sl > l_tp1):
                                        next_runner_sl = l_tp1

                            min_prof_sl = round_asset_price(l_entry * (1.0018 if is_long else 0.9982), l_entry)
                            nr_in_prof = (next_runner_sl >= min_prof_sl) if is_long else (next_runner_sl <= min_prof_sl)
                            nr_valid_px = (next_runner_sl < px * 0.999) if is_long else (next_runner_sl > px * 1.001)
                            sl_improved = (l_sl <= 0) or ((next_runner_sl > l_sl) if is_long else (next_runner_sl < l_sl))
                            if next_runner_sl > 0 and nr_in_prof and nr_valid_px and sl_improved:
                                lock["stop_loss"] = next_runner_sl
                                l_sl = next_runner_sl
                                save_autotrade_config({"active_trade_lock": lock}, sync_sheet=not is_live_ex)
                                if is_live_ex and matched_live_pos and matched_live_pos.get("id"):
                                    update_coindcx_position_tpsl(matched_live_pos["id"], tp_price=l_tp2, sl_price=next_runner_sl, pair=l_pair)

                        # Pre-TP1 Stage: v47 Active S/R Break-or-Bail & Reversal Guard + Early 80% TP1 Breakeven SL Ratchet + Stagnant Box Time-Stop
                        elif not tp1_already_hit and l_tp1 > 0 and l_entry > 0:
                            _cand_pre_sls = []  # list of (sl_price, tag) merged into ONE single tightest exchange update per tick
                            try:
                                import strategies as _strat_bx_act
                                _act_bx = _strat_bx_act.evaluate_active_structure_and_reversal_guard(
                                    pair=l_pair,
                                    is_long=is_long,
                                    entry_px=float(lock.get("orig_entry") or l_entry),
                                    avg_entry_px=l_entry,
                                    init_sl_px=float(lock.get("initial_sl") or l_sl),
                                    cur_sl_px=l_sl,
                                    opened_ts=l_ts,
                                    near_sr_level=float(lock.get("near_sr_level", 0.0) or 0.0),
                                    sr_checked=bool(lock.get("sr_checked", False)),
                                    already_scaled_out=False,
                                    strategy_id=str(lock.get("strategy_id") or "box_theory"),
                                    single_tp_only=(str(lock.get("tp1_order_id", "")) == "BOX_SINGLE_TP_ONLY"),
                                    live_px=px,
                                )
                                if _act_bx.get("sr_checked") and not lock.get("sr_checked"):
                                    lock["sr_checked"] = True
                                if _act_bx.get("early_exit"):
                                    if is_live_ex:
                                        if matched_live_pos and matched_live_pos.get("id"):
                                            exit_coindcx_position(matched_live_pos["id"], pair=l_pair)
                                        cancel_coindcx_open_entry_orders(l_pair, lock.get("entry2_order_id", ""))
                                    else:
                                        _log_paper_close(px, f"Active S/R Reversal Exit ({_act_bx.get('reason', '')})")
                                    clear_autotrade_active_lock(l_key, sync_sheet=True)
                                    closed_notes.append(f"{l_pair} active S/R reversal exited")
                                    continue
                                _new_bx_sl = float(_act_bx.get("new_sl", 0.0) or 0.0)
                                _bx_is_be = bool(_act_bx.get("be_locked"))
                                _bx_tier = str(_act_bx.get("ratchet_tier") or ("be" if _bx_is_be else "085r"))
                                if _new_bx_sl > 0:
                                    if (_bx_is_be or _bx_tier == "be") and not lock.get("be_locked") and not lock.get("tp1_80pct_be_ratcheted"):
                                        _cand_pre_sls.append((_new_bx_sl, "be"))
                                    elif _bx_tier == "085r" and not lock.get("pre_tp1_085r_ratcheted") and not lock.get("tp1_80pct_be_ratcheted"):
                                        _cand_pre_sls.append((_new_bx_sl, "085r"))
                                    elif _bx_tier == "tier0" and not lock.get("pre_tp1_tier0_ratcheted") and not lock.get("pre_tp1_085r_ratcheted") and not lock.get("tp1_80pct_be_ratcheted"):
                                        _cand_pre_sls.append((_new_bx_sl, "tier0"))
                            except Exception:
                                pass
                            dist80 = 0.80 * abs(l_tp1 - l_entry)
                            hit_80pct = (px >= (l_entry + dist80)) if is_long else (px <= (l_entry - dist80))
                            if hit_80pct and not lock.get("tp1_80pct_be_ratcheted"):
                                be_sl = round_asset_price(l_entry * (1.0018 if is_long else 0.9982), l_entry)
                                be_valid_px = (be_sl < px * 0.999) if is_long else (be_sl > px * 1.001)
                                be_improved = (l_sl <= 0) or ((be_sl > l_sl) if is_long else (be_sl < l_sl))
                                if be_valid_px and be_improved and be_sl > 0:
                                    _cand_pre_sls.append((be_sl, "be80"))
                            if _cand_pre_sls:
                                _best_sl, _ = max(_cand_pre_sls, key=lambda t: t[0]) if is_long else min(_cand_pre_sls, key=lambda t: t[0])
                                _tags = {t[1] for t in _cand_pre_sls}
                                lock["stop_loss"] = _best_sl
                                l_sl = _best_sl
                                lock["pre_tp1_tier0_ratcheted"] = True
                                if "085r" in _tags or "be" in _tags or "be80" in _tags:
                                    lock["pre_tp1_085r_ratcheted"] = True
                                if "be" in _tags:
                                    lock["be_locked"] = True
                                    lock["tp1_80pct_be_ratcheted"] = True
                                if "be80" in _tags:
                                    lock["tp1_80pct_be_ratcheted"] = True
                                save_autotrade_config({"active_trade_lock": lock}, sync_sheet=(not is_live_ex) or ("be" in _tags))
                                if is_live_ex and matched_live_pos and matched_live_pos.get("id"):
                                    update_coindcx_position_tpsl(matched_live_pos["id"], tp_price=l_tp2, sl_price=_best_sl, pair=l_pair)
                            _ts_hrs_cfg = float(cfg.get("box_time_stop_hours", DEFAULT_BOX_TIME_STOP_HOURS) or 0.0)
                            if (
                                _ts_hrs_cfg > 0.0
                                and str(lock.get("strategy_id") or "box_theory") == "box_theory"
                                and not lock.get("tp1_80pct_be_ratcheted")
                                and l_ts > 0
                                and (time.time() - l_ts) >= (_ts_hrs_cfg * 3600.0)
                            ):
                                if is_live_ex:
                                    if matched_live_pos and matched_live_pos.get("id"):
                                        exit_coindcx_position(matched_live_pos["id"], pair=l_pair)
                                    cancel_coindcx_open_entry_orders(l_pair, lock.get("entry2_order_id", ""))
                                else:
                                    _log_paper_close(px, f"{_ts_hrs_cfg:g}h Stagnant Box Time-Stop")
                                clear_autotrade_active_lock(l_key, sync_sheet=not is_live_ex)
                                closed_notes.append(f"{l_pair} closed ({_ts_hrs_cfg:g}h Stagnant Box Time-Stop)")
                                continue

                managed_locks[l_key] = lock
            except Exception as _mlk_e:
                print(f"[Active Lock Manage Error] {l_pair}: {_mlk_e}")
                managed_locks[l_key] = lock

        # Safeguard any OTHER live CoinDCX positions that don't have a local lock entry
        # (never re-process a pair that was already handled/closed in `sorted_locks` during this tick!)
        if any_live_lock and live_positions:
            _managed_base_pairs = {str(lk.get("pair") or k.split("::")[0]) for k, lk in managed_locks.items()}
            _handled_base_pairs = _managed_base_pairs | {str(lk.get("pair") or k.split("::")[0]) for k, lk in sorted_locks}
            for other_pos in live_positions:
                o_pair = other_pos.get("pair")
                if not o_pair or o_pair in _handled_base_pairs:
                    continue
                try:
                    _rec_lk = _recover_orphan_autotrade_position_tpsl(other_pos, get_autotrade_config())
                    if isinstance(_rec_lk, dict) and _rec_lk.get("pair"):
                        managed_locks[str(_rec_lk.get("lock_key") or o_pair)] = _rec_lk
                        _handled_base_pairs.add(o_pair)
                        continue
                    _auto_protect_live_position_tp1_sl(other_pos)
                except Exception as _op_e:
                    print(f"[Other Live Pos Safeguard Error] {o_pair}: {_op_e}")

        if managed_locks:
            primary_lock = max(managed_locks.values(), key=lambda x: float(x.get("opened_ts", 0.0) or 0.0))
            p_pair = primary_lock["pair"]
            _eo_pairs = [] if _is_stg_env else [
                eo.get("pair")
                for eo in (get_open_entry_limit_orders(open_orders=cached_open_orders, live_positions=live_positions, cfg=cfg) if cached_open_orders else [])
                if eo.get("pair")
            ]
            _pos_src = [] if _is_stg_env else (live_positions if isinstance(live_positions, list) else (_ACTIVE_POSITIONS_CACHE.get("data") or []))
            _slot_keys = list(dict.fromkeys(
                [p.get("pair") for p in _pos_src if isinstance(p, dict) and p.get("pair")]
                + _eo_pairs
                + list(managed_locks.keys())
            ))
            _act_pairs2 = list(dict.fromkeys(
                [str(k).split("::")[0] for k in _slot_keys]
            ))
            _cnt2 = max(1, len(_slot_keys))
            return {
                "is_occupied": _cnt2 >= _max_slots_eff,
                "has_active_trade": True,
                "active_pair": p_pair,
                "active_pairs": _act_pairs2,
                "active_direction": str(primary_lock.get("direction", "LONG")).upper(),
                "entry_price": float(primary_lock.get("entry", 0.0) or 0.0),
                "entry1_pending": bool(primary_lock.get("entry1_pending", False)),
                "entry2_sweep": float(primary_lock.get("entry2_sweep", 0.0) or 0.0),
                "tp1": float(primary_lock.get("tp1", 0.0) or 0.0),
                "tp2": float(primary_lock.get("tp2", 0.0) or 0.0),
                "tp1_hit": bool(primary_lock.get("tp1_hit", False)),
                "entry2_cancelled": bool(primary_lock.get("entry2_cancelled", False)),
                "stop_loss": float(primary_lock.get("stop_loss", 0.0) or 0.0),
                "source": primary_lock.get("mode", "App/API Active Trade"),
                "count": _cnt2,
                "max_slots": _max_slots_eff,
            }
        if closed_notes:
            if _is_stg_env:
                try:
                    if get_autotrade_config().get("paper_pending_morning_reset"):
                        rebalance_staging_paper_wallet_if_due()
                except Exception:
                    pass
            return {"is_occupied": False, "has_active_trade": False, "active_pair": None, "active_pairs": [], "count": 0, "max_slots": _max_slots_eff, "source": f"Slot Free ({'; '.join(closed_notes)})"}

    # Fallback: if local lock file was cleared or container restarted, check live CoinDCX active positions directly
    # (Skip on Staging so Main's live CoinDCX positions NEVER block Staging's 1 paper slot!)
    if not _is_stg_env:
        try:
            live_pos = (
                _fetch_coindcx_active_positions_sync(return_none_on_error=False)
                if manage_exchange
                else (fetch_coindcx_active_positions() or [])
            ) or []
            if live_pos:
                if manage_exchange:
                    for lp_item in live_pos:
                        _rec_fb = _recover_orphan_autotrade_position_tpsl(lp_item, cfg)
                        if not _rec_fb:
                            _auto_protect_live_position_tp1_sl(lp_item)
                first_p = live_pos[0]
                _act_pairs3 = [p.get("pair") for p in live_pos if p.get("pair")]
                return {
                    "is_occupied": len(live_pos) >= _max_slots_eff,
                    "has_active_trade": True,
                    "active_pair": first_p.get("pair"),
                    "active_pairs": _act_pairs3,
                    "active_direction": first_p.get("direction", "LONG"),
                    "entry_price": float(first_p.get("entry_price", 0.0) or 0.0),
                    "stop_loss": float(first_p.get("stop_loss", 0.0) or 0.0),
                    "source": "CoinDCX Live Active Position",
                    "count": len(live_pos),
                    "max_slots": _max_slots_eff,
                }
        except Exception:
            pass

    return {"is_occupied": False, "has_active_trade": False, "active_pair": None, "active_pairs": [], "count": 0, "max_slots": _max_slots_eff, "source": f"Slots Free (0/{_max_slots_eff} Active)"}


def get_box_trading_day_str(dt: datetime | None = None) -> str:
    """
    Returns the UTC trading day key (`YYYY-MM-DD`) aligned with the 05:30 AM IST (00:00 UTC)
    Daily Box refresh so the Daily Loss Stop does not reset prematurely at 12:00 AM IST.
    """
    if dt is None:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if dt.tzinfo is None:
        dt = IST.localize(dt)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")


def box_trading_day_from_ist_str(ts_str: str) -> str:
    """Maps an IST timestamp string (`YYYY-MM-DD HH:MM[ IST]`) to its 05:30 AM IST Box trading day key."""
    s = str(ts_str or "").replace(" IST", "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt_naive = datetime.strptime(s[:19], fmt)
            return IST.localize(dt_naive).astimezone(timezone.utc).strftime("%Y-%m-%d")
        except Exception:
            pass
    return s[:10]


def set_daily_session_lock(
    reason: str,
    pair: str = "",
    day_str: str | None = None,
    sync_sheet: bool = True,
) -> dict:
    """
    Records a Daily TP/SL Lock for the active UTC Box trading day (resets automatically at 05:30 AM IST / 00:00 UTC).
    Used by Strategy #1 (`box_fixed_rr`) to stop AutoTrade for the rest of the day once either TP or SL hits.
    """
    day = str(day_str or get_box_trading_day_str())
    full_reason = f"{reason} ({pair})" if pair else str(reason)
    return save_autotrade_config(
        {"daily_session_locked_day": day, "daily_session_locked_reason": full_reason},
        sync_sheet=sync_sheet,
    )


def unlock_autotrade_daily_loss_stop(wallet: dict | None = None) -> dict:
    """
    Unlocks AutoTrade from the Sidebar when blocked by the 5% Daily Loss Stop OR Strategy #1 Daily TP/SL Lock
    by syncing today's start-wallet baseline to the current wallet balance and clearing both daily lock flags.
    """
    today = get_box_trading_day_str()
    is_stg = is_staging_environment()
    if is_stg and not (isinstance(wallet, dict) and wallet.get("is_live_api") and not wallet.get("is_paper_wallet")):
        w = wallet if isinstance(wallet, dict) else get_paper_wallet_snapshot()
        cur = float((w or {}).get("total_inr", 0.0) or 0.0)
        if cur <= 0:
            cur = float(get_autotrade_config().get("paper_wallet_inr", 0.0) or get_autotrade_config().get("wallet_balance_inr", 0.0) or 0.0)
        ds = {"date": today, "inr": round(cur, 2)}
        save_autotrade_config({
            "paper_daily_start_wallet": ds, "daily_start_wallet": ds,
            "daily_loss_stop_hit": "", "daily_session_locked_day": "", "daily_session_locked_reason": "",
        })
        return ds

    w = wallet if isinstance(wallet, dict) else fetch_coindcx_futures_balance()
    cur = float((w or {}).get("total_inr", 0.0) or 0.0)
    if cur <= 0:
        cur = float(get_autotrade_config().get("wallet_balance_inr", 0.0) or 0.0)
    ds = {"date": today, "inr": round(cur, 2)}
    save_autotrade_config({
        "daily_start_wallet": ds, "daily_loss_stop_hit": "",
        "daily_session_locked_day": "", "daily_session_locked_reason": "",
    })
    return ds


# Daily Session mode (opt-in): risk-sized entries + daily profit target / loss limit on the Box trading day
DEFAULT_DAILY_TARGET_PCT = 6.0   # stop for the day at +6% of day-start wallet (1:2 with the 3% loss limit)
DEFAULT_DAILY_LOSS_PCT = 3.0     # stop for the day at -3% of day-start wallet
DEFAULT_SESSION_RISK_FRAC = 1.0  # 1.0 = one full SL uses the whole daily loss limit; 0.5 = two attempts
SESSION_MAX_LEVERAGE = 5
SESSION_ROUND_TRIP_FEE_PCT = (0.0002 + 0.0005) * 1.18  # maker entry + taker SL exit (incl. 18% GST)


def _session_target_hit(session: dict, start: float, cur: float, label: str) -> tuple[bool, str]:
    if not session.get("enabled") or session.get("target_pct", 0.0) <= 0 or start <= 0:
        return False, ""
    gain = cur - start
    target = start * session["target_pct"] / 100.0
    if gain >= target:
        return True, (
            f"Daily Session Target Hit ({label}): +₹{gain:,.2f} today (start ₹{start:,.2f}, target "
            f"+{session['target_pct']:.1f}% = ₹{target:,.2f}). New trades paused until 05:30 AM IST Box refresh (00:00 UTC)."
        )
    return False, ""


def get_daily_session_settings(cfg: dict | None = None) -> dict:
    """Returns the Daily Session settings (enabled, target %, loss %, risk fraction) from the AutoTrade config."""
    c = cfg if isinstance(cfg, dict) else get_autotrade_config()
    return {
        "enabled": bool(c.get("daily_session_enabled", False)),
        "target_pct": max(0.0, float(c.get("daily_target_pct", DEFAULT_DAILY_TARGET_PCT) or 0.0)),
        "loss_pct": max(0.1, float(c.get("daily_loss_pct", DEFAULT_DAILY_LOSS_PCT) or DEFAULT_DAILY_LOSS_PCT)),
        "risk_frac": min(1.0, max(0.0, float(DEFAULT_SESSION_RISK_FRAC if c.get("session_risk_frac") is None else c.get("session_risk_frac")))),
    }


def compute_session_risk_margin_inr(
    entry_px: float,
    sl_px: float,
    leverage: int,
    day_start_inr: float,
    day_loss_inr: float,
    session: dict,
) -> tuple[float, str]:
    """Margin so that a full SL (+ round-trip fees) loses at most `risk_frac` x the remaining daily loss budget."""
    if entry_px <= 0 or sl_px <= 0 or day_start_inr <= 0:
        return 0.0, "Daily Session sizing: missing entry/SL/day-start wallet"
    limit = day_start_inr * session["loss_pct"] / 100.0
    remaining = limit - max(0.0, day_loss_inr)
    risk_amt = min(limit * session["risk_frac"], remaining)
    if risk_amt <= 0:
        return 0.0, f"Daily Session: daily loss budget ₹{limit:,.2f} already used"
    sl_pct = abs(entry_px - sl_px) / entry_px
    notional = risk_amt / (sl_pct + SESSION_ROUND_TRIP_FEE_PCT)
    margin = notional / max(1, int(leverage))
    return round(margin, 2), (
        f"Daily Session sizing: risk ₹{risk_amt:,.2f} ({session['risk_frac'] * 100:.0f}% of ₹{limit:,.2f} day limit) / "
        f"SL {sl_pct * 100:.2f}% -> notional ₹{notional:,.0f} (margin ₹{margin:,.2f} @ {leverage}x)"
    )


def _compute_autotrade_unrealized_pnl_inr(
    cfg: dict,
    live_positions: list | None = None,
    is_paper: bool = False,
) -> float:
    """Sums current unrealized PnL (INR) strictly across open non-manual AutoTrade positions."""
    locks_map = _get_active_locks_map(cfg)
    auto_locks = {
        p: lk for p, lk in locks_map.items()
        if isinstance(lk, dict)
        and not (bool(lk.get("is_manual", False)) or ("manual" in str(lk.get("mode") or "").lower()))
        and not bool(lk.get("entry1_pending", False))
    }
    if is_paper:
        total_u = 0.0
        for p_k, lk in auto_locks.items():
            if lk.get("is_live_exchange"):
                continue
            entry_p = float(lk.get("entry", 0.0) or 0.0)
            margin_v = float(lk.get("margin_inr", 0.0) or 0.0)
            lev_v = int(lk.get("leverage", 5) or 5)
            if entry_p <= 0 or margin_v <= 0:
                continue
            tk = fetch_live_ticker(p_k) or {}
            px = float(tk.get("last_price", 0.0) or 0.0)
            if px <= 0:
                continue
            is_l = str(lk.get("direction", "LONG")).upper() in ("LONG", "BUY")
            raw_pct = ((px - entry_p) / entry_p) if is_l else ((entry_p - px) / entry_p)
            total_u += margin_v * raw_pct * lev_v
        return round(total_u, 2)

    pos_list = live_positions if isinstance(live_positions, list) else (_ACTIVE_POSITIONS_CACHE.get("data") or [])
    if not pos_list:
        return 0.0
    total_u = 0.0
    live_auto_pairs = {p for p, lk in auto_locks.items() if lk.get("is_live_exchange")}
    for pos in pos_list:
        if not isinstance(pos, dict):
            continue
        p_pair = str(pos.get("pair") or "")
        # Count positions belonging to non-manual AutoTrade locks (if locks exist), never manual-only trades
        if live_auto_pairs and p_pair not in live_auto_pairs:
            continue
        if p_pair in locks_map:
            lk_p = locks_map[p_pair]
            if bool(lk_p.get("is_manual", False)) or ("manual" in str(lk_p.get("mode") or "").lower()):
                continue
        if not live_auto_pairs:
            continue
        total_u += float(pos.get("pnl_inr", 0.0) or 0.0)
    return round(total_u, 2)


def close_all_autotrade_positions_for_daily_guard(
    reason: str,
    lock_type: str = "TP",
    wallet: dict | None = None,
    live_positions: list | None = None,
) -> tuple[int, list[str]]:
    """
    Exits ALL open non-manual AutoTrade positions (live CoinDCX or Staging Paper), cancels any
    pending non-manual AutoTrade entry orders, sets the daily lock for the UTC Box day (resets 05:30 IST),
    and sends a summary email if `email_alerts_enabled` is ON. NEVER touches manual trades/orders.
    """
    cfg = get_autotrade_config()
    is_stg = is_staging_environment()
    today = get_box_trading_day_str()
    locks_map = _get_active_locks_map(cfg)
    closed_pairs: list[str] = []

    auto_locks = {
        p: lk for p, lk in locks_map.items()
        if isinstance(lk, dict)
        and not (bool(lk.get("is_manual", False)) or ("manual" in str(lk.get("mode") or "").lower()))
    }

    if is_stg:
        total_net_pnl = 0.0
        for p_k, lk in list(auto_locks.items()):
            if lk.get("is_live_exchange"):
                continue
            if lk.get("entry1_pending"):
                clear_autotrade_active_lock(p_k, sync_sheet=True)
                closed_pairs.append(p_k)
                continue
            entry_p = float(lk.get("entry", 0.0) or 0.0)
            margin_v = float(lk.get("margin_inr", 0.0) or 0.0)
            lev_v = int(lk.get("leverage", 5) or 5)
            is_l = str(lk.get("direction", "LONG")).upper() in ("LONG", "BUY")
            tk = fetch_live_ticker(p_k) or {}
            px = float(tk.get("last_price", entry_p) or entry_p)
            raw_pct = ((px - entry_p) / entry_p) if (is_l and entry_p > 0) else (((entry_p - px) / entry_p) if entry_p > 0 else 0.0)
            fee_rt = (0.0002 + 0.0005) * 1.18
            roe_v = round((raw_pct - fee_rt) * lev_v * 100.0, 2)
            net_inr = round(margin_v * (roe_v / 100.0), 2)
            total_net_pnl += net_inr
            try:
                import sheets_logger as _sl
                _sl.log_trade_closed({
                    "entry_time": lk.get("opened_at", ""),
                    "exit_time": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
                    "pair": p_k,
                    "direction": str(lk.get("direction", "LONG")).upper(),
                    "entry_price": entry_p,
                    "exit_price": px,
                    "net_pnl_inr": net_inr,
                    "roe_pct": roe_v,
                    "exit_reason": f"[STAGING PAPER | v{_REQUIRED_DAEMON_VERSION}] Daily {lock_type} Guard: {reason[:120]}",
                    "is_staging_paper": True,
                })
            except Exception:
                pass
            clear_autotrade_active_lock(p_k, sync_sheet=True)
            closed_pairs.append(p_k)
        if total_net_pnl != 0.0:
            cur_cfg = get_autotrade_config()
            pw_now = float(cur_cfg.get("paper_wallet_inr", STAGING_DAILY_RESET_WALLET_INR) or STAGING_DAILY_RESET_WALLET_INR)
            r_pnl = float(cur_cfg.get("paper_realized_pnl_inr", 0.0) or 0.0)
            save_autotrade_config({
                "paper_wallet_inr": round(max(0.0, pw_now + total_net_pnl), 2),
                "paper_realized_pnl_inr": round(r_pnl + total_net_pnl, 2),
            }, sync_sheet=True)
        try:
            rebalance_staging_paper_wallet_if_due()
        except Exception:
            pass
    else:
        pos_list = live_positions if isinstance(live_positions, list) else (_fetch_coindcx_active_positions_sync(return_none_on_error=True) or [])
        pos_by_pair = {str(p.get("pair")): p for p in pos_list if isinstance(p, dict) and p.get("pair")}
        for p_k, lk in list(auto_locks.items()):
            if not lk.get("is_live_exchange"):
                continue
            if lk.get("entry1_pending"):
                for _oid in (lk.get("entry1_order_id"), lk.get("entry2_order_id")):
                    if _oid:
                        cancel_coindcx_open_entry_orders(p_k, str(_oid))
                clear_autotrade_active_lock(p_k, sync_sheet=True)
                closed_pairs.append(p_k)
                continue
            m_pos = pos_by_pair.get(p_k)
            if m_pos and m_pos.get("id"):
                ok_x, _ = exit_coindcx_position(str(m_pos["id"]), pair=p_k)
                if ok_x:
                    closed_pairs.append(p_k)
            else:
                clear_autotrade_active_lock(p_k, sync_sheet=True)
                closed_pairs.append(p_k)

    # Lock AutoTrade for the rest of the UTC Box trading day (resets automatically at 05:30 AM IST)
    upd = {
        "daily_session_locked_day": today,
        "daily_session_locked_reason": str(reason)[:240],
    }
    if str(lock_type).upper() == "SL":
        upd["daily_loss_stop_hit"] = today
    save_autotrade_config(upd, sync_sheet=True)

    # Best-effort email alert summary when 24/7 Email Alerts are enabled
    if bool(cfg.get("email_alerts_enabled", False if is_stg else True)):
        try:
            import email_notifier as _en
            _en.send_trade_email(
                pair=closed_pairs[0] if closed_pairs else "PORTFOLIO",
                direction="EXIT",
                entry=0.0, stop_loss=0.0, tp1=0.0, tp2=0.0,
                margin_inr=0.0, leverage=1,
                zone=f"Daily {lock_type} Guard",
                kind="DAILY_LOCK",
                note=f"Closed {len(closed_pairs)} AutoTrade position(s): {', '.join(closed_pairs) or 'none'}. {reason}",
                strategy_name=f"Box Theory Sweep (v{_REQUIRED_DAEMON_VERSION} AutoTrade)",
                strategy_id="box_theory",
                trigger_reason=reason,
            )
        except Exception:
            pass
    return len(closed_pairs), closed_pairs


def check_live_daily_loss_stop(wallet: dict | None = None, live_positions: list | None = None) -> tuple[bool, str, dict]:
    """
    Live & Staging-Paper Daily Discipline Guard (Box trading day 05:30 AM IST -> 05:30 AM IST / 00:00 UTC):
      1. Daily Profit Target (`daily_profit_target_pct`, default 10.0%): exits ALL AutoTrade positions &
         locks AutoTrade for the day when unrealized PnL >= +X% of day's Futures wallet.
      2. Daily Loss Stop (`daily_loss_limit_pct`, default 5.0%): closes ALL AutoTrade positions &
         locks AutoTrade for the day when realized/overall wallet loss >= X% of day's Futures wallet.
      3. Strategy #1 (`box_fixed_rr`) & `box_theory` Daily Lock: blocks new AutoTrades until 05:30 AM IST
         (or manual Sidebar Unlock) once locked for the day.
    """
    import strategies as _strategies
    today = get_box_trading_day_str()
    cfg = get_autotrade_config()
    session = get_daily_session_settings(cfg)
    _default_loss_pct = float(getattr(_strategies, "DAILY_WALLET_LOSS_STOP_PCT", DEFAULT_DAILY_LOSS_LIMIT_PCT) or DEFAULT_DAILY_LOSS_LIMIT_PCT)
    _raw_loss_p = cfg.get("daily_loss_limit_pct")
    loss_pct = float(_default_loss_pct if _raw_loss_p is None else _raw_loss_p)
    loss_pct = max(0.0, min(50.0, loss_pct))
    _raw_prof_p = cfg.get("daily_profit_target_pct")
    profit_pct = float(DEFAULT_DAILY_PROFIT_TARGET_PCT if _raw_prof_p is None else _raw_prof_p)
    profit_pct = max(0.0, min(100.0, profit_pct))
    if session["enabled"]:
        loss_pct = session["loss_pct"]

    auto_mode = _strategies.resolve_autotrade_mode(cfg.get("autotrade_strategy_mode"))
    sess_locked_day = str(cfg.get("daily_session_locked_day") or "")
    if sess_locked_day and sess_locked_day != today:
        save_autotrade_config({"daily_session_locked_day": "", "daily_session_locked_reason": ""})
        sess_locked_day = ""
    _day_lock_mode = (not session["enabled"]) and (
        auto_mode in ("box_theory", "box_fixed_rr", getattr(_strategies, "ROUTER_MODE_ID", "weekly_auto_router")) or bool(cfg.get("one_trade_per_day"))
    )
    if _day_lock_mode and sess_locked_day == today:
        lock_reason = str(cfg.get("daily_session_locked_reason") or "Daily TP/SL Limit Hit")
        is_tp_lock = ("TP" in lock_reason.upper()) or ("PROFIT" in lock_reason.upper()) or ("TARGET" in lock_reason.upper())
        _hdr = "Daily Profit Target Lock" if is_tp_lock else "Daily Loss Stop Lock"
        return True, (
            f"{_hdr} ({lock_reason}): AutoTrade is locked for {today} until 05:30 AM IST Box refresh (00:00 UTC) "
            f"(or click 'Unlock AutoTrade' in sidebar)."
        ), {
            "date": today,
            "daily_session_locked": True,
            "lock_type": "TP" if is_tp_lock else "SL",
            "lock_reason": lock_reason,
            "profit_pct": profit_pct,
            "loss_pct": loss_pct,
        }
    is_stg_paper = (
        isinstance(wallet, dict) and bool(wallet.get("is_paper_wallet"))
    ) or (
        is_staging_environment() and (wallet is None or not bool((wallet or {}).get("is_live_api")))
    ) or (
        is_staging_environment() and float(cfg.get("paper_wallet_inr", 0.0) or 0.0) > 0
    )

    if is_stg_paper:
        pw_snap = wallet if (isinstance(wallet, dict) and wallet.get("is_paper_wallet")) else get_paper_wallet_snapshot(cfg, wallet)
        cur = float((pw_snap or {}).get("total_inr", 0.0) or 0.0)
        if cur <= 0:
            return False, "Staging daily loss stop: paper wallet unavailable", {}
        ds = cfg.get("paper_daily_start_wallet")
        if not (isinstance(ds, dict) and ds.get("date") == today and float(ds.get("inr", 0) or 0) > 0):
            ds = {"date": today, "inr": round(cur, 2)}
            save_autotrade_config({"paper_daily_start_wallet": ds, "daily_loss_stop_hit": ""})
        start = float(ds["inr"])
        loss = start - cur
        limit = start * loss_pct / 100.0
        profit_limit = start * profit_pct / 100.0
        unreal_pnl = _compute_autotrade_unrealized_pnl_inr(cfg, live_positions=None, is_paper=True)
        info = {
            "date": today, "day_start_inr": start, "current_inr": cur,
            "loss_inr": round(loss, 2), "limit_inr": round(limit, 2),
            "unrealized_pnl_inr": unreal_pnl, "profit_limit_inr": round(profit_limit, 2),
            "loss_pct": loss_pct, "profit_pct": profit_pct, "is_paper_wallet": True,
        }
        _tgt_hit, _tgt_msg = _session_target_hit(session, start, cur, "Staging Paper")
        if _tgt_hit:
            return True, _tgt_msg, {**info, "daily_target_hit": True, "lock_type": "TP"}
        if loss_pct > 0 and loss >= limit:
            if cfg.get("daily_loss_stop_hit") != today:
                save_autotrade_config({"daily_loss_stop_hit": today})
            return True, (
                f"{loss_pct:g}% Daily Loss Stop (Staging Paper): paper wallet down ₹{loss:,.2f} today "
                f"(start ₹{start:,.2f} -> now ₹{cur:,.2f}, limit ₹{limit:,.2f}). "
                f"Closing all AutoTrade trades & locked until 05:30 AM IST Box refresh (00:00 UTC) (or click 'Unlock AutoTrade' in sidebar)."
            ), {**info, "daily_loss_hit": True, "lock_type": "SL"}
        if cfg.get("daily_loss_stop_hit") == today:
            save_autotrade_config({"daily_loss_stop_hit": ""})
        return False, f"Staging paper daily loss ₹{max(loss, 0):,.2f}/₹{limit:,.2f} | unreal ₹{unreal_pnl:+,.2f}/₹{profit_limit:,.2f}", info

    w = wallet if isinstance(wallet, dict) else fetch_coindcx_futures_balance()
    if not (isinstance(w, dict) and w.get("is_live_api")):
        return False, "Daily loss stop: live wallet not verified (not enforced this tick)", {}
    cur = float(w.get("total_inr", 0.0) or 0.0)
    if cur <= 0:
        return False, "Daily loss stop: wallet balance unavailable", {}
    ds = cfg.get("daily_start_wallet")
    if not (isinstance(ds, dict) and ds.get("date") == today and float(ds.get("inr", 0) or 0) > 0):
        ds = {"date": today, "inr": round(cur, 2)}
        save_autotrade_config({"daily_start_wallet": ds, "daily_loss_stop_hit": ""})
    start = float(ds["inr"])
    loss = start - cur
    limit = start * loss_pct / 100.0
    profit_limit = start * profit_pct / 100.0
    unreal_pnl = _compute_autotrade_unrealized_pnl_inr(cfg, live_positions=live_positions, is_paper=False)
    info = {
        "date": today, "day_start_inr": start, "current_inr": cur,
        "loss_inr": round(loss, 2), "limit_inr": round(limit, 2),
        "unrealized_pnl_inr": unreal_pnl, "profit_limit_inr": round(profit_limit, 2),
        "loss_pct": loss_pct, "profit_pct": profit_pct,
    }
    _tgt_hit, _tgt_msg = _session_target_hit(session, start, cur, "Live")
    if _tgt_hit:
        return True, _tgt_msg, {**info, "daily_target_hit": True, "lock_type": "TP"}
    if loss_pct > 0 and loss >= limit:
        if cfg.get("daily_loss_stop_hit") != today:
            save_autotrade_config({"daily_loss_stop_hit": today})
        return True, (
            f"{loss_pct:g}% Daily Loss Stop: wallet down ₹{loss:,.2f} today (start ₹{start:,.2f} -> now ₹{cur:,.2f}, "
            f"limit ₹{limit:,.2f}). Closing all AutoTrade trades & locked until 05:30 AM IST Box refresh (00:00 UTC) — click 'Unlock AutoTrade' in the sidebar if you transferred funds out."
        ), {**info, "daily_loss_hit": True, "lock_type": "SL"}
    if cfg.get("daily_loss_stop_hit") == today:
        save_autotrade_config({"daily_loss_stop_hit": ""})
    return False, f"Daily loss ₹{max(loss, 0):,.2f}/₹{limit:,.2f} | unreal ₹{unreal_pnl:+,.2f}/₹{profit_limit:,.2f}", info


def compute_wallet_capped_margin(
    margin_inr: float,
    leverage: int,
    wallet: dict | None = None,
    max_slots: int | None = None,
    honor_custom_margin: bool = False,
) -> tuple[float, str]:
    """
    Caps the per-trade margin to what the live futures wallet can actually fund:
      - Default (`honor_custom_margin=False`): `per_slot = total / slots`
      - Custom Sidebar Margin (`honor_custom_margin=True`): honors the exact Sidebar `Single-Trade Margin (INR)`
        up to `total * 0.98` (without dividing by 3 slots).
    Returns `(effective_margin_inr, note)`. Unverified wallet -> returns the setting unchanged.
    """
    w = wallet if isinstance(wallet, dict) else fetch_coindcx_futures_balance()
    slots = max(1, int(max_slots or get_effective_max_concurrent_trades()))
    if not (isinstance(w, dict) and w.get("is_live_api")):
        return float(margin_inr), ""
    is_paper_w = bool(w.get("is_paper_wallet"))
    avail_factor = 1.0 if is_paper_w else 0.97
    total = float(w.get("total_inr", 0.0) or 0.0)
    avail = float(w.get("available_inr", total) or 0.0)
    if total > 0:
        per_slot = (total * avail_factor) if honor_custom_margin else (total / slots)
    else:
        per_slot = float(margin_inr)
    eff = max(0.0, min(float(margin_inr), per_slot, avail * avail_factor))
    note = ""
    if eff + 0.01 < float(margin_inr):
        if honor_custom_margin:
            note = (
                f"Margin capped to ₹{eff:,.2f} (Sidebar ₹{float(margin_inr):,.2f}; wallet ₹{total:,.2f}; "
                f"free ₹{avail:,.2f})"
            )
        else:
            note = (
                f"Margin capped to ₹{eff:,.2f} (setting ₹{float(margin_inr):,.2f}; wallet ₹{total:,.2f} / {slots} slots = "
                f"₹{per_slot:,.2f}; free ₹{avail:,.2f})"
            )
    return round(eff, 2), note


def execute_autotrade_two_entry_signal(
    pair: str,
    sig: dict,
    single_trade_margin_inr: float = None,
    leverage: int = None,
    usd_inr: float = None,
) -> tuple[bool, str, dict]:
    """
    Executes the 100% Single-Slot Maker Limit + 50/50 Structural Runner setup:
      - On Main: 3-slot accounting across filled positions + resting Entry 1 Limit Orders @ 10x.
      - On Staging (Variation C): 1-slot accounting on ₹30k daily-reset Paper Wallet @ 5x.
      - Honors Sidebar Single-Trade Margin (`user_custom_margin`) and skips when free margin < 90% of target slot.
      - Rejects Maker Limit placement if live price has drifted within < 0.35% of Stop Loss.
    """
    cfg = get_autotrade_config()
    if (not bool(sig.get("manual_override"))) and (bool(sig.get("is_box_flip")) or bool(sig.get("manual_only"))):
        return False, (
            f"Manual-Only Continuation/Flip Guard: {sig.get('strategy_id') or 'box_theory'} shifted-box flip on {pair} "
            f"is restricted to Manual Trading (Execute / Chart / Signals) and excluded from AutoTrade."
        ), {"strategy_id": sig.get("strategy_id") or "box_theory", "manual_only": True}
    raw_requested_margin = float(single_trade_margin_inr or cfg.get("single_trade_margin_inr", 30000.0))
    honor_custom_margin = bool(cfg.get("user_custom_margin", False))
    lev = int(leverage or cfg.get("leverage") or get_effective_default_leverage())
    u_inr = float(usd_inr or get_coindcx_live_usdt_inr_rate())

    max_slots = int(cfg.get("max_concurrent_trades") or get_effective_max_concurrent_trades())
    is_exp_env = is_experiment_environment()
    staging_paper_only = is_staging_environment() or is_exp_env or bool(cfg.get("paper_only", False))

    # Live & Staging-Paper 5% Daily Loss Stop + wallet-aware sizing (never sync live wallet on Staging!)
    _wallet_now = (
        get_paper_wallet_snapshot(cfg)
        if is_staging_environment()
        else fetch_coindcx_futures_balance()
    )
    _stop_hit, _stop_msg, _stop_info = check_live_daily_loss_stop(_wallet_now)
    if _stop_hit:
        return False, _stop_msg, {"daily_loss_stop": _stop_info}

    # Anti-Crumb Free-Margin Guard (enforced on BOTH Main Live Wallet AND Staging Paper Wallet!):
    # never downsize a full slot into a leftover-cash dust trade!
    _enforce_free_margin = isinstance(_wallet_now, dict) and (
        (_wallet_now.get("is_live_api") and not staging_paper_only)
        or bool(_wallet_now.get("is_paper_wallet"))
    )
    if _enforce_free_margin:
        _avail_mult = 1.0 if bool(_wallet_now.get("is_paper_wallet")) else 0.97
        _tot_w = float(_wallet_now.get("total_inr", 0.0) or 0.0)
        _avail_w = float(_wallet_now.get("available_inr", _tot_w) or 0.0)
        _target_slot_m = (
            min(raw_requested_margin, (_tot_w * _avail_mult if honor_custom_margin else (_tot_w / max(1, max_slots))))
            if _tot_w > 0 else raw_requested_margin
        )
        if _target_slot_m >= 2500.0 and (_avail_w * _avail_mult) < (_target_slot_m * 0.90):
            # For risk-sized AutoTrade strategies, compare free margin against the estimated risk-sized
            # margin instead of the full Sidebar cap so setting Sidebar Margin = full wallet doesn't
            # block slots 2 & 3 when risk sizing only needs ~₹2,000-₹3,500 per trade.
            _req_sid_pre = str(sig.get("strategy_id") or "box_theory")
            _pre_e = float(sig.get("entry") or 0.0)
            _pre_sl = float(sig.get("stop_loss") or 0.0)
            _block_free_m = True
            _req_floor_m = _target_slot_m
            if (not bool(sig.get("manual_override"))) and _tot_w > 0 and _pre_e > 0 and _pre_sl > 0:
                import strategies as _strat_pre
                _tun_pre = _strat_pre.get_strategy_tuning()
                _rpct_pre = 0.0
                _rt_fee_pre = 0.0
                if _req_sid_pre in getattr(_strat_pre, "MTF_EMA50_STRATEGIES", ("mtf_ema50_1d_4h_1h",)):
                    _rpct_pre = min(5.0, max(0.5, float(_tun_pre.get("mtf_risk_pct", 2.0) or 2.0)))
                    _rt_fee_pre = (0.0005 + 0.0005) * 1.18 + 0.0010
                elif _req_sid_pre == "box_theory":
                    _raw_br_pre = float(_tun_pre.get("box_risk_pct", DEFAULT_BOX_RISK_PCT) or 0.0)
                    if _raw_br_pre > 0:
                        _rpct_pre = min(5.0, max(0.5, _raw_br_pre))
                        _rt_fee_pre = (0.0002 + 0.0005) * 1.18 + 0.0010
                if _rpct_pre > 0:
                    _sl_dist_pre = abs(_pre_e - _pre_sl) / max(_pre_e, 1e-12)
                    _dyn_lev_pre, _ = _strat_pre.mtf_dynamic_leverage(_sl_dist_pre * 100.0, max_leverage=min(5, lev))
                    if _dyn_lev_pre > 0 and _sl_dist_pre > 0:
                        _est_risk_slot_m = min(
                            _target_slot_m,
                            ((_tot_w * (_rpct_pre / 100.0)) / (_sl_dist_pre + _rt_fee_pre)) / max(1, _dyn_lev_pre),
                        )
                        _min_floor_m = 2448.0 / max(1, _dyn_lev_pre)
                        _req_floor_m = _est_risk_slot_m
                        _block_free_m = (_est_risk_slot_m >= _min_floor_m) and ((_avail_w * _avail_mult) < (_est_risk_slot_m * 0.90))
                    else:
                        # Wide SL exceeds liquidation cap; let downstream Liquidation Guard report it cleanly.
                        _block_free_m = False
            if _block_free_m:
                return False, (
                    f"Insufficient Free Margin Guard: Free Futures margin ₹{_avail_w:,.2f} is below 90% of target slot margin "
                    f"₹{_req_floor_m:,.2f} (Sidebar ₹{raw_requested_margin:,.2f}). Skipping {pair} instead of placing an under-sized dust order."
                ), {"wallet": _wallet_now, "target_slot_margin_inr": round(_req_floor_m, 2)}

    margin_inr, _cap_note = compute_wallet_capped_margin(
        raw_requested_margin, lev, _wallet_now, max_slots, honor_custom_margin=honor_custom_margin
    )
    if (margin_inr * lev) < 2448.0:
        return False, (
            f"Insufficient Futures Wallet: usable margin ₹{margin_inr:,.2f} x {lev}x = ₹{margin_inr * lev:,.2f} notional "
            f"is below CoinDCX's ₹2,448 minimum. {_cap_note}"
        ), {"wallet": _wallet_now}

    direction = str(sig.get("signal") or sig.get("direction", "LONG")).upper()
    norm_dir = "LONG" if direction in ("LONG", "BUY") else "SHORT"
    _req_strat_id = str(sig.get("strategy_id") or "box_theory")

    def _same_pair_lock_check(lock_map: dict, live_pos_list: list | None = None) -> tuple[bool, str]:
        _same_dir_diff_strat = False
        _existing_strats: list[str] = []
        for _lk_k, _lk_v in lock_map.items():
            if bool(_lk_v.get("is_live_exchange")) != (not staging_paper_only):
                continue
            _lk_pair = str(_lk_v.get("pair") or str(_lk_k).split("::")[0])
            if _lk_pair != pair:
                continue
            if not staging_paper_only and (time.time() - float(_lk_v.get("opened_ts", 0.0) or 0.0)) >= ENTRY1_LIMIT_EXPIRY_SEC:
                continue
            _lk_dir = "LONG" if str(_lk_v.get("direction", "")).upper() in ("LONG", "BUY") else "SHORT"
            _lk_sid = str(_lk_v.get("strategy_id") or "box_theory")
            if _lk_dir != norm_dir:
                return True, (
                    f"Opposite-Direction Hedge Guard: {pair} already has an open {_lk_dir} ({_lk_sid}); "
                    f"blocking opposite {norm_dir} ({_req_strat_id})."
                )
            if _lk_sid == _req_strat_id:
                return True, f"Duplicate Pair Guard: {pair} already has an active {_req_strat_id} {norm_dir} trade/order."
            _same_dir_diff_strat = True
            _existing_strats.append(_lk_sid)
        if not staging_paper_only and live_pos_list:
            for _lp_c in live_pos_list:
                if isinstance(_lp_c, dict) and str(_lp_c.get("pair") or "") == pair:
                    _lp_dir = "LONG" if str(_lp_c.get("direction", "")).upper() in ("LONG", "BUY") else "SHORT"
                    if _lp_dir != norm_dir:
                        return True, f"Opposite-Direction Hedge Guard: Live CoinDCX already holds {_lp_dir} on {pair}; blocking {norm_dir}."
                    if _same_dir_diff_strat:
                        return True, (
                            f"CoinDCX One-Way Netting Guard: Live {pair} already holds a {_lp_dir} position "
                            f"(shared position-level SL/TP); blocking 2nd live strategy ({_req_strat_id}) to protect existing SL/TP."
                        )
                    return True, f"Duplicate Pair Guard: CoinDCX already has an open {_lp_dir} position on {pair}. Skipping duplicate {pair} order."
        if _same_dir_diff_strat:
            _env_lbl_net = "Staging Paper" if staging_paper_only else "Live"
            return True, (
                f"CoinDCX One-Way Netting Guard: {_env_lbl_net} {pair} already has an active {', '.join(_existing_strats)} "
                f"{norm_dir} trade/order (1 position per coin Main/Staging parity); blocking {_req_strat_id}."
            )
        return False, ""

    slot = get_active_portfolio_trade_status()
    slot_pairs = list(slot.get("active_pairs") or ([slot.get("active_pair")] if slot.get("active_pair") else []))
    _blk_dup_0, _msg_dup_0 = _same_pair_lock_check(_get_active_locks_map(cfg), None)
    if _blk_dup_0:
        return False, _msg_dup_0, {"slot_status": slot}
    if slot.get("is_occupied"):
        act_p = slot.get("active_pair") or ", ".join(slot_pairs[:max_slots])
        slot_cnt = int(slot.get("count", len(slot_pairs)) or 1)
        if slot_cnt >= max_slots:
            return False, (
                f"Portfolio Slot Guard ({slot_cnt}/{max_slots} active): Active trades/orders already open on {act_p} ({slot.get('source')}). "
                f"Skipping {pair}."
            ), {"slot_status": slot}

    # Mandatory synchronous live CoinDCX position + resting open-order check (Main live only;
    # on Staging Paper-Only, only count Staging's own paper locks so Main's live positions never block Staging's paper slots!)
    live_ex_pos = None if staging_paper_only else _fetch_coindcx_active_positions_sync(return_none_on_error=True)
    if live_ex_pos is None and os.getenv("COINDCX_API_KEY") and not staging_paper_only:
        return False, (
            f"Portfolio Safety Guard: Could not verify live CoinDCX positions right now; "
            f"blocking {pair} AutoTrade until exchange positions are verified."
        ), {"live_ex_pos": None}

    open_entry_orders = None
    occupied_slots: list[str] = []
    if not staging_paper_only:
        for _lp in (live_ex_pos or []):
            _p_n = _lp.get("pair") if isinstance(_lp, dict) else None
            if _p_n and _p_n not in occupied_slots:
                occupied_slots.append(str(_p_n))
        if isinstance(_wallet_now, dict) and _wallet_now.get("is_live_api"):
            try:
                open_entry_orders = get_open_entry_limit_orders(live_positions=live_ex_pos, cfg=cfg)
                for _eo in (open_entry_orders or []):
                    _ep = _eo.get("pair")
                    if _ep and _ep not in occupied_slots:
                        occupied_slots.append(str(_ep))
            except Exception:
                open_entry_orders = None
    _now_chk = time.time()
    for _lkp, _lkv in _get_active_locks_map(cfg).items():
        if bool(_lkv.get("is_live_exchange")) == (not staging_paper_only):
            if staging_paper_only or (_now_chk - float(_lkv.get("opened_ts", 0.0) or 0.0)) < ENTRY1_LIMIT_EXPIRY_SEC:
                if _lkp not in occupied_slots:
                    occupied_slots.append(str(_lkp))

    _blk_dup_1, _msg_dup_1 = _same_pair_lock_check(_get_active_locks_map(cfg), live_ex_pos)
    if _blk_dup_1:
        return False, _msg_dup_1, {"live_ex_pos": live_ex_pos, "occupied_slots": occupied_slots}
    if len(occupied_slots) >= max_slots:
        open_names = ", ".join(occupied_slots[:max_slots])
        _guard_src = "Staging Paper" if staging_paper_only else "CoinDCX"
        return False, (
            f"{max_slots}-Slot Wallet Guard ({len(occupied_slots)}/{max_slots} active, incl. resting limit orders): "
            f"{_guard_src} already has {len(occupied_slots)} active trades/orders ({open_names}). "
            f"Skipping {pair} (max {max_slots} concurrent trades)."
        ), {"live_ex_pos": live_ex_pos, "occupied_pairs": occupied_slots}

    # Hard Daily 50 & 200 EMA Bias Guard before placing any AutoTrade order
    # Always verify against fresh compute_market_bias(pair) if sig_levels is missing or to prevent stale signals
    sig_levels = sig.get("levels") if isinstance(sig.get("levels"), dict) else {}
    daily_bias = str(sig_levels.get("trend_bias") or sig_levels.get("bias") or "").upper()
    try:
        mb = compute_market_bias(pair)
        live_mb_bias = str(mb.get("bias", "")).upper()
        if live_mb_bias:
            daily_bias = live_mb_bias
    except Exception:
        pass

    if "BULLISH" in daily_bias:
        daily_bias = "BULLISH"
    elif "BEARISH" in daily_bias:
        daily_bias = "BEARISH"
    else:
        daily_bias = "NEUTRAL"

    # AutoTrade Strategy Enforcement: supports `box_fixed_rr` (Strategy #1), `box_theory` (Strategy 1), and `ema50_200` (Strategy 4)
    # per the configured `autotrade_strategy_mode`.
    # Manual-only strategies (e.g. `ema9_vwap_15m`) are strictly blocked for AutoTrade and allowed
    # ONLY when `manual_override=True` (explicit manual click from UI).
    import strategies as _strat_mod
    auto_mode = _strat_mod.resolve_autotrade_mode(cfg.get("autotrade_strategy_mode"))
    sig_strat_id = str(sig.get("strategy_id") or "box_theory")
    allow_mode_override = bool(sig.get("manual_override", False))
    _allowed_exec_strats = (
        ("mtf_ema50_1d_4h_1h", "box_fixed_rr", "box_theory", "ema50_200", "ema9_vwap_15m", "ema_cross_trend") if allow_mode_override
        else ("mtf_ema50_1d_4h_1h", "box_fixed_rr", "box_theory", "ema50_200", "ema_cross_trend")
    )
    if sig_strat_id not in _allowed_exec_strats:
        return False, (
            f"AutoTrade Strategy Guard: AutoTrade only executes MTF 50 EMA, Box Fixed 1:3 R:R, Box Theory Sweep, 15m 50/200 EMA Pullback, or EMA Cross Trend; "
            f"skipping {sig_strat_id} on {pair}."
        ), {"strategy_id": sig_strat_id}
    if not allow_mode_override:
        if auto_mode == "mtf_ema50_1d_4h_1h" and sig_strat_id != "mtf_ema50_1d_4h_1h":
            _box_auto_on = bool(cfg.get("box_autotrade_enabled", False))
            if not (sig_strat_id == "box_theory" and _box_auto_on):
                return False, (
                    f"AutoTrade Mode Guard: Sidebar AutoTrade Strategy is MTF 50 EMA (1D/4H/1H) "
                    f"(Box Sweep AutoTrade is OFF); skipping {sig_strat_id} on {pair}."
                ), {"strategy_id": sig_strat_id, "mode": auto_mode}
        if sig_strat_id == "mtf_ema50_1d_4h_1h":
            _mtf_allowed = _strat_mod.mtf_allowed_autotrade_pairs()
            if pair not in _mtf_allowed:
                return False, (
                    f"MTF AutoTrade Universe Guard ({_strat_mod.get_strategy_tuning().get('mtf_autotrade_universe', 'top4_highbeta')}): "
                    f"MTF AutoTrade is scoped to {', '.join(_mtf_allowed)}; skipping {pair}."
                ), {"strategy_id": sig_strat_id, "pair": pair, "allowed_pairs": list(_mtf_allowed)}
            _cd_hit, _cd_msg = check_mtf_sl_cooldown(pair, norm_dir, cfg=cfg)
            if _cd_hit:
                return False, _cd_msg, {"mtf_sl_cooldown": True, "pair": pair, "direction": norm_dir}
            _max_sd = int(round(float(_strat_mod.get_strategy_tuning().get("mtf_max_same_dir_slots", 2.0) or 0)))
            if _max_sd > 0:
                _same_dir_pairs = set()
                for _lk_p, _lk_v in _get_active_locks_map(cfg).items():
                    if bool(_lk_v.get("is_live_exchange")) == (not staging_paper_only) and not bool(_lk_v.get("is_manual", False)):
                        if str(_lk_v.get("direction", "")).upper() in (("LONG", "BUY") if norm_dir == "LONG" else ("SHORT", "SELL")):
                            _same_dir_pairs.add(str(_lk_p))
                if not staging_paper_only and live_ex_pos:
                    for _lp_sd in live_ex_pos:
                        _lp_p = str(_lp_sd.get("pair") or "")
                        _lp_lk = _get_active_locks_map(cfg).get(_lp_p) or {}
                        if _lp_p and not bool(_lp_lk.get("is_manual", False)):
                            if str(_lp_sd.get("direction", "")).upper() in (("LONG", "BUY") if norm_dir == "LONG" else ("SHORT", "SELL")):
                                _same_dir_pairs.add(_lp_p)
                if len(_same_dir_pairs) >= _max_sd:
                    return False, (
                        f"MTF Same-Direction Slot Cap ({len(_same_dir_pairs)}/{_max_sd} {norm_dir} active): "
                        f"skipping correlated {norm_dir} on {pair}."
                    ), {"mtf_max_same_dir_slots": _max_sd, "same_dir_pairs": sorted(_same_dir_pairs)}
        if auto_mode == "box_fixed_rr" and sig_strat_id != "box_fixed_rr":
            return False, (
                f"AutoTrade Mode Guard: Sidebar AutoTrade Strategy is Box Fixed 1:3 R:R Only; skipping {sig_strat_id} on {pair}."
            ), {"strategy_id": sig_strat_id, "mode": auto_mode}
        if auto_mode == "box_theory" and sig_strat_id != "box_theory":
            return False, (
                f"AutoTrade Mode Guard: Sidebar AutoTrade Strategy is Box Sweep Only; skipping {sig_strat_id} on {pair}."
            ), {"strategy_id": sig_strat_id, "mode": auto_mode}
        if auto_mode == "ema50_200" and sig_strat_id != "ema50_200":
            return False, (
                f"AutoTrade Mode Guard: Sidebar AutoTrade Strategy is 15m 50/200 EMA Only; skipping {sig_strat_id} on {pair}."
            ), {"strategy_id": sig_strat_id, "mode": auto_mode}
        if auto_mode == "box_plus_ema50_200_bear" and sig_strat_id == "ema50_200" and norm_dir != "SHORT":
            return False, (
                f"AutoTrade Mode Guard: Bear-Only 15m 50/200 EMA mode skips {norm_dir} EMA entries on {pair} "
                f"(switch to Combo: Regime-Adaptive or Bull & Bear EMA to enable Bullish EMA Longs)."
            ), {"strategy_id": sig_strat_id, "mode": auto_mode, "direction": norm_dir}
        if auto_mode == getattr(_strat_mod, "ROUTER_MODE_ID", "weekly_auto_router"):
            _rt_ok, _rt_why = _strat_mod.router_allows(sig_strat_id, pair)
            if not _rt_ok:
                return False, f"Weekly Auto Router Guard: {_rt_why}; skipping {pair}.", {"strategy_id": sig_strat_id, "mode": auto_mode}
        if auto_mode in getattr(_strat_mod, "WEEKLY_MODES", ()):
            _wk_ok, _wk_why = _strat_mod.weekly_mode_allows(auto_mode, sig_strat_id, pair, norm_dir)
            if not _wk_ok:
                return False, f"Weekly Trend Mode Guard: {_wk_why}; skipping {pair}.", {"strategy_id": sig_strat_id, "mode": auto_mode}
        if auto_mode == "box_plus_ema50_200_regime" and sig_strat_id == "ema50_200":
            # Daemon v33 Regime-Adaptive: Box Sweep active in all 3 regimes; 15m 50/200 EMA gated by regime
            reg_info = compute_market_regime()
            cur_reg = str(reg_info.get("regime", "RANGING_CHOP"))
            if cur_reg == "RANGING_CHOP":
                return False, (
                    f"Market Regime Guard ({reg_info.get('label', 'RANGING / CHOP')}): Market is ranging "
                    f"(2d median {reg_info.get('median_2d_pct', 0.0):+.2f}%), auto-pausing 15m 50/200 EMA on {pair} "
                    f"and trading Box Theory Sweep only."
                ), {"strategy_id": sig_strat_id, "mode": auto_mode, "regime": cur_reg}
            if cur_reg == "STRONG_DOWNTREND" and norm_dir != "SHORT":
                return False, (
                    f"Market Regime Guard (STRONG DOWNTREND): Blocking counter-regime {norm_dir} EMA entry on {pair}."
                ), {"strategy_id": sig_strat_id, "mode": auto_mode, "regime": cur_reg}
            if cur_reg == "STRONG_UPTREND" and norm_dir != "LONG":
                return False, (
                    f"Market Regime Guard (STRONG UPTREND): Blocking counter-regime {norm_dir} EMA entry on {pair}."
                ), {"strategy_id": sig_strat_id, "mode": auto_mode, "regime": cur_reg}
        if sig_strat_id == "ema50_200":
            open_ema_cnt = count_open_ema50_200_slots(
                live_positions=live_ex_pos if live_ex_pos is not None else [],
                cfg=cfg,
                open_orders=open_entry_orders,
            )
            if open_ema_cnt >= MAX_EMA_CONCURRENT_TRADES:
                return False, (
                    f"EMA Slot Cap ({open_ema_cnt}/{MAX_EMA_CONCURRENT_TRADES} EMA slots active): "
                    f"Reserving final portfolio slot for Box Theory Sweep; skipping correlated EMA trade on {pair}."
                ), {"strategy_id": sig_strat_id, "open_ema_slots": open_ema_cnt}
    _is_mtf_split_sig = sig_strat_id in getattr(_strat_mod, "MTF_EMA50_STRATEGIES", ("mtf_ema50_1d_4h_1h",))
    _is_single_tp_sig = bool(sig.get("single_tp_only")) or str(sig.get("signal_kind") or "") == "BROKEN_BOX_RETEST"
    _respect_brk_bias = bool(_strat_mod.get_strategy_tuning().get("box_broken_respect_daily_bias", True))
    _box_ext_cap = float(_strat_mod.get_strategy_tuning().get("box_ext_atr_override", 2.5) or 0.0)
    _sig_ext_val = sig.get("ext_1d_atr")
    if _sig_ext_val is None:
        _sig_ext_val = sig_levels.get("EXT_1D_ATR")
    try:
        _sig_ext_1d_atr = float(_sig_ext_val or 0.0)
    except Exception:
        _sig_ext_1d_atr = 0.0
    _rule_a_box_override_ok = (
        sig_strat_id == "box_theory"
        and _box_ext_cap > 0.0
        and bool(sig.get("rule_a_bias_override", False))
        and (
            (daily_bias == "BEARISH" and norm_dir == "LONG" and _sig_ext_1d_atr < -_box_ext_cap)
            or (daily_bias == "BULLISH" and norm_dir == "SHORT" and _sig_ext_1d_atr > _box_ext_cap)
        )
    )
    if _rule_a_box_override_ok:
        _ra_note = f"Rule A Override ({daily_bias} ext {_sig_ext_1d_atr:+.2f}x 1D ATR -> NEUTRAL)"
        _cap_note = f"{_cap_note} | {_ra_note}" if _cap_note else _ra_note
    _enforce_daily_bias_guard = (
        (not _is_mtf_split_sig)
        and (not _rule_a_box_override_ok)
        and (_respect_brk_bias or (not _is_single_tp_sig))
    )
    if _enforce_daily_bias_guard and ((daily_bias == "BEARISH" and norm_dir != "SHORT") or (daily_bias == "BULLISH" and norm_dir != "LONG")):
        return False, (
            f"Daily Bias Guard: {pair} Daily Bias is {daily_bias}, blocking counter-trend {norm_dir} AutoTrade."
        ), {"daily_bias": daily_bias, "direction": norm_dir}
    _sig_candle_ms = int(sig.get("candle_ts") or (time.time() // 900 * 900 - 900) * 1000)
    if (not allow_mode_override) and not _strat_mod.in_trade_window(_sig_candle_ms):
        return False, (
            f"Trade Window Guard: signal candle is outside the AutoTrade entry window "
            f"({_strat_mod.get_strategy_tuning().get('trade_window_utc')} UTC); skipping {pair}."
        ), {"trade_window_utc": _strat_mod.get_strategy_tuning().get("trade_window_utc")}
    if (not allow_mode_override) and _strat_mod.get_strategy_tuning().get("btc_1h_trend_gate"):
        _btc_blocked, _btc_msg = check_btc_1h_ema_trend_gate(pair, norm_dir)
        if _btc_blocked:
            return False, _btc_msg, {"btc_1h_trend_gate": True, "direction": norm_dir}

    side = "BUY" if norm_dir == "LONG" else "SELL"
    opp_side = "SELL" if side == "BUY" else "BUY"
    is_fixed_rr_strat = bool(
        sig_strat_id in getattr(_strat_mod, "FIXED_SL_NO_TRAIL_STRATEGIES", ("box_fixed_rr",))
        or sig.get("fixed_sl_no_trail")
    )
    _min_sl_gap = float(getattr(_strat_mod, "BOX_FIXED_MIN_SL_PCT", 0.002) or 0.002) if is_fixed_rr_strat else 0.0035
    live_tk_obj = fetch_live_ticker(pair)
    live_tk_px = float((live_tk_obj or {}).get("last_price", 0.0) or 0.0)
    # EMA Cross Trend keeps its tighter 200 EMA stop (backtested min distance), other strategies keep 0.35%
    _min_sl_gap = (float(getattr(_strat_mod, "EMA_CROSS_MIN_SL_PCT", 0.15)) / 100.0) if sig_strat_id == "ema_cross_trend" else 0.0035
    raw_sig_sl = float(sig.get("stop_loss") or 0.0)
    # Pre-Normalization SL Price-Drift Guard:
    # Never let `normalize_two_entry_runner_levels` silently widen SL when live market price has already
    # drifted into or past the signal's structural Stop Loss!
    if raw_sig_sl > 0 and live_tk_px > 0:
        _pre_bad_side = (live_tk_px <= raw_sig_sl) if norm_dir == "LONG" else (live_tk_px >= raw_sig_sl)
        _pre_gap_pct = abs(raw_sig_sl - live_tk_px) / live_tk_px
        if _pre_bad_side or _pre_gap_pct < _min_sl_gap:
            return False, (
                f"Price Drift Guard: Live price ${live_tk_px} has drifted within {_pre_gap_pct * 100.0:.2f}% of "
                f"(or beyond) Signal Stop Loss ${raw_sig_sl} (< {_min_sl_gap * 100.0:.2f}% minimum buffer). Aborting {pair} to prevent instant stop-out."
            ), {"live_px": live_tk_px, "signal_sl_px": raw_sig_sl}

    raw_e2 = float(sig.get("entry2_sweep") or 0.0)
    has_second_entry = False  # Entry 2 removed: 100% Single-Slot Maker Limit sizing on Entry 1
    if is_fixed_rr_strat or _is_mtf_split_sig or _is_single_tp_sig:
        entry1_px = format_order_price(pair, float(sig["entry"]))
        entry2_px = 0.0
        sl_px = format_order_price(pair, float(sig["stop_loss"]))
        tp2_px = format_order_price(pair, float(sig.get("tp2") or sig["tp1"]))
        tp1_px = format_order_price(pair, float(sig["tp1"])) if _is_mtf_split_sig else tp2_px
    else:
        norm = normalize_two_entry_runner_levels(
            pair=pair,
            direction=direction,
            entry1_px=float(sig["entry"]),
            entry2_px=None,
            tp1_px=float(sig["tp1"]),
            tp2_px=float(sig["tp2"]),
            sl_px=float(sig["stop_loss"]),
            live_px=live_tk_px if live_tk_px > 0 else float(sig["entry"]),
            levels=sig.get("levels") if (sig_strat_id == "box_theory" and not sig.get("sweep_candle_sl")) else None,
        )
        entry1_px = norm["entry"]
        entry2_px = 0.0
        tp1_px = norm["tp1"]
        tp2_px = norm["tp2"]
        sl_px = norm["stop_loss"]

    _use_mtf_taker_entry = bool(_is_mtf_split_sig and not bool(sig.get("manual_override")))
    if _use_mtf_taker_entry:
        # v46 MTF V1a Taker Execution: execute 1H Sniper immediately at market (matching Staging Paper & 0.059% Taker backtest model)
        _sig_e_ref = float(sig["entry"])
        if live_tk_px > 0 and _sig_e_ref > 0:
            _adv_slip = (
                ((live_tk_px - _sig_e_ref) / _sig_e_ref)
                if norm_dir == "LONG"
                else ((_sig_e_ref - live_tk_px) / _sig_e_ref)
            )
            if _adv_slip > 0.012:
                return False, (
                    f"MTF Slippage Guard: Live price ${live_tk_px} moved {_adv_slip * 100.0:.2f}% past 1H Sniper entry "
                    f"${_sig_e_ref} (> 1.20% max chase). Skipping {pair}."
                ), {"live_px": live_tk_px, "signal_entry_px": _sig_e_ref}
            if abs(live_tk_px - _sig_e_ref) / _sig_e_ref <= 0.03:
                entry1_px = format_order_price(pair, live_tk_px)
    else:
        # Price Entry 1 strictly as a non-crossing Maker Limit Order (0.0236% Maker fee vs 0.059% Market Taker fee)
        maker_e1_px = compute_maker_limit_entry_price(
            pair=pair,
            direction=norm_dir,
            desired_entry_px=entry1_px,
            live_ticker=live_tk_obj,
            nudge_ticks=0,
            sl_px=sl_px,
            entry2_px=entry2_px,
            tp1_px=tp1_px,
        )
        if maker_e1_px > 0:
            entry1_px = maker_e1_px

    # Recompute exact 1:3 R:R TP from actual Maker Limit entry and fixed structural SH/SL stop loss
    if is_fixed_rr_strat and entry1_px > 0 and sl_px > 0:
        _rr_m = float(getattr(_strat_mod, "BOX_FIXED_RR_MULT", 3.0) or 3.0)
        _sl_d_fx = abs(sl_px - entry1_px)
        _tp_fx = format_order_price(
            pair,
            (entry1_px + _rr_m * _sl_d_fx) if norm_dir == "LONG" else max(1e-8, entry1_px - _rr_m * _sl_d_fx),
        )
        tp1_px = _tp_fx
        tp2_px = _tp_fx

    # Option A (Staging AutoTrade): 5.0% Disaster SL Cap for 15m 50/200 EMA Pullback
    # Normal setups (200 EMA <= 5.0%) remain 100% untouched; extreme blown-out 50-200 EMA gaps cap at 5.0%
    if sig_strat_id == "ema50_200" and entry1_px > 0 and sl_px > 0:
        _max_ema_sl = float(getattr(_strat_mod, "EMA50_200_MAX_SL_DIST_PCT", 5.0) or 5.0) / 100.0
        if norm_dir == "SHORT" and sl_px > entry1_px * (1.0 + _max_ema_sl):
            sl_px = round_asset_price(entry1_px * (1.0 + _max_ema_sl), entry1_px)
        elif norm_dir == "LONG" and sl_px < entry1_px * (1.0 - _max_ema_sl):
            sl_px = round_asset_price(entry1_px * (1.0 - _max_ema_sl), entry1_px)

    # v47/v49 Far-SL Tightener for MTF V1a (`mtf_max_sl_cap_pct`, default 4.5%) & Box Sweep (`box_max_sl_cap_pct`, default 3.5%)
    if not bool(sig.get("manual_override")) and entry1_px > 0 and sl_px > 0:
        _tun_sl_cap = _strat_mod.get_strategy_tuning()
        _cap_sl_pct_v = (
            float(_tun_sl_cap.get("mtf_max_sl_cap_pct", 4.5) if _tun_sl_cap.get("mtf_max_sl_cap_pct") is not None else 4.5)
            if _is_mtf_split_sig
            else (float(_tun_sl_cap.get("box_max_sl_cap_pct", 3.5) or 0.0) if sig_strat_id == "box_theory" else 0.0)
        )
        if _cap_sl_pct_v > 0:
            _cap_frac = _cap_sl_pct_v / 100.0
            if norm_dir == "SHORT" and sl_px > entry1_px * (1.0 + _cap_frac):
                sl_px = format_order_price(pair, entry1_px * (1.0 + _cap_frac))
            elif norm_dir == "LONG" and sl_px < entry1_px * (1.0 - _cap_frac):
                sl_px = format_order_price(pair, entry1_px * (1.0 - _cap_frac))

    # Post-Nudge SL Price-Drift Guard: abort if live market drifted right up against Stop Loss
    if sl_px > 0 and entry1_px > 0:
        _sl_bad_side = (entry1_px <= sl_px) if norm_dir == "LONG" else (entry1_px >= sl_px)
        _sl_gap_pct = abs(sl_px - entry1_px) / entry1_px
        if _sl_bad_side or _sl_gap_pct < _min_sl_gap:
            return False, (
                f"Price Drift Guard: Live Maker Limit ${entry1_px} is within {_sl_gap_pct * 100.0:.2f}% of Stop Loss ${sl_px} "
                f"(< {_min_sl_gap * 100.0:.2f}% minimum buffer). Aborting {pair} to prevent instant stop-out."
            ), {"entry1_px": entry1_px, "sl_px": sl_px}

    # Strategy #1 (Box Fixed 1:3 R:R) Risk Sizing: strictly cap single-trade SL loss at box_fixed_risk_pct
    # (3.0% default, hard capped <= 5.0% of wallet, fee-inclusive) and never exceed wallet-capped usable margin!
    _wallet_total_for_risk = float((_wallet_now or {}).get("total_inr", 0.0) or 0.0) if isinstance(_wallet_now, dict) else 0.0
    if _wallet_total_for_risk <= 0:
        _wallet_total_for_risk = float(cfg.get("wallet_balance_inr", 0.0) or margin_inr)
    _box_risk_pct = float(cfg.get("box_fixed_risk_pct", DEFAULT_BOX_FIXED_RISK_PCT) or DEFAULT_BOX_FIXED_RISK_PCT)
    _max_usable_margin_before_risk = float(margin_inr)
    if is_fixed_rr_strat and entry1_px > 0 and sl_px > 0:
        lev = max(1, min(5, int(lev or DEFAULT_LEVERAGE)))
        _fx_m, _fx_note = compute_fixed_rr_risk_margin_inr(
            entry_px=entry1_px,
            sl_px=sl_px,
            leverage=lev,
            wallet_inr=_wallet_total_for_risk,
            risk_pct=_box_risk_pct,
            max_margin_inr=_max_usable_margin_before_risk,
        )
        if _fx_m <= 0:
            return False, _fx_note, {"wallet": _wallet_now, "entry1_px": entry1_px, "sl_px": sl_px, "risk_pct": _box_risk_pct}
        margin_inr = _fx_m
        _cap_note = f"{_cap_note} | {_fx_note}".strip(" |") if _cap_note else _fx_note

    if _is_mtf_split_sig and not bool(sig.get("manual_override")) and entry1_px > 0 and sl_px > 0:
        _mtf_tun_exec = _strat_mod.get_strategy_tuning()
        _mtf_rpct = min(5.0, max(0.5, float(_mtf_tun_exec.get("mtf_risk_pct", 3.0) or 3.0)))
        _mtf_slot_pct = max(0.0, float(_mtf_tun_exec.get("mtf_slot_margin_pct", 30.0) or 0.0))
        _mtf_max_lev_cfg = max(2, min(10, int(round(float(_mtf_tun_exec.get("mtf_max_leverage", 7.0) or 7.0)))))
        _w_ref_mtf = float(
            (_wallet_now or {}).get("total_inr")
            or (cfg.get("paper_wallet_inr") if staging_paper_only else cfg.get("wallet_balance_inr"))
            or _wallet_total_for_risk
            or margin_inr
            or 30000.0
        )
        _avail_ref_mtf = float((_wallet_now or {}).get("available_inr") or _w_ref_mtf)
        _sl_dist_m = abs(entry1_px - sl_px) / max(entry1_px, 1e-12)
        _lev_cap_for_dyn = _mtf_max_lev_cfg if _mtf_slot_pct > 0 else min(5, lev)
        _dyn_lev, _est_liq_pct = _strat_mod.mtf_dynamic_leverage(_sl_dist_m * 100.0, max_leverage=_lev_cap_for_dyn)
        if _dyn_lev <= 0:
            return False, (
                f"MTF Liquidation Protection Guard: SL distance {_sl_dist_m * 100.0:.2f}% exceeds "
                f"allowed cap (<=12.0% & <=50% est. liq dist {_est_liq_pct:.1f}%); skipping {pair}."
            ), {"sl_dist_pct": round(_sl_dist_m * 100.0, 2), "est_liq_dist_pct": _est_liq_pct}
        _rt_fee_m = (0.0005 + 0.0005) * 1.18 + 0.0010
        if _sl_dist_m > 0 and _w_ref_mtf > 0:
            if _mtf_slot_pct > 0:
                _opt2_m, _opt2_notional, _opt2_lev = _strat_mod.compute_reverse_leverage_slot_sizing(
                    wallet_inr=_w_ref_mtf,
                    avail_inr=_avail_ref_mtf,
                    sl_dist_frac=_sl_dist_m,
                    rt_cost_frac=_rt_fee_m,
                    risk_pct=_mtf_rpct,
                    slot_margin_pct=_mtf_slot_pct,
                    max_lev=min(_mtf_max_lev_cfg, _dyn_lev),
                )
                if honor_custom_margin and raw_requested_margin > 0 and _opt2_m > raw_requested_margin:
                    _opt2_m = round(min(raw_requested_margin, _avail_ref_mtf * 0.96), 2)
                    _opt2_notional = round(_opt2_m * _opt2_lev, 2)
                if _opt2_notional < 2448.0:
                    return False, (
                        f"MTF Option-2 Sizing ({_mtf_rpct:.1f}% risk, {_mtf_slot_pct:g}% slot @ {_sl_dist_m * 100.0:.2f}% SL, {_opt2_lev}x lev): "
                        f"notional ₹{_opt2_notional:,.2f} < CoinDCX ₹2,448 minimum; skipping {pair}."
                    ), {"mtf_risk_pct": _mtf_rpct, "leverage_used": _opt2_lev}
                lev = _opt2_lev
                margin_inr = _opt2_m
                _mtf_note = f"MTF {_mtf_rpct:.1f}% risk / {_mtf_slot_pct:g}% slot (₹{margin_inr:,.0f} @ {lev}x lev)"
                _cap_note = _mtf_note
            else:
                lev = _dyn_lev
                _mtf_notional = (_w_ref_mtf * (_mtf_rpct / 100.0)) / (_sl_dist_m + _rt_fee_m)
                _mtf_margin = round(min(margin_inr, _mtf_notional / max(1, lev)), 2)
                if (_mtf_margin * lev) < 2448.0:
                    return False, (
                        f"MTF Risk Sizing ({_mtf_rpct:.1f}% risk @ {_sl_dist_m * 100.0:.2f}% SL, {lev}x dyn lev): "
                        f"notional ₹{_mtf_margin * lev:,.2f} < CoinDCX ₹2,448 minimum; skipping {pair}."
                    ), {"mtf_risk_pct": _mtf_rpct, "leverage_used": lev}
                margin_inr = _mtf_margin
                _mtf_note = f"MTF {_mtf_rpct:.1f}% risk-sized (₹{margin_inr:,.0f} @ {lev}x dyn lev)"
                _cap_note = f"{_cap_note} | {_mtf_note}" if _cap_note else _mtf_note

    # v40 Hardened Box Sweep Risk Sizing + Dynamic Leverage (5x/3x/2x): caps single-trade SL loss
    # at `box_risk_pct`% of wallet (fee+slippage inclusive) and steps down leverage on wide pre-shift SLs.
    _box_v40_rpct = float(_strat_mod.get_strategy_tuning().get("box_risk_pct", DEFAULT_BOX_RISK_PCT) or 0.0)
    if (
        sig_strat_id == "box_theory"
        and _box_v40_rpct > 0
        and not bool(sig.get("manual_override"))
        and not is_fixed_rr_strat
        and not _is_mtf_split_sig
        and entry1_px > 0
        and sl_px > 0
    ):
        _box_v40_rpct = min(5.0, max(0.5, _box_v40_rpct))
        _w_ref_b = float(
            (_wallet_now or {}).get("total_inr")
            or (cfg.get("paper_wallet_inr") if staging_paper_only else cfg.get("wallet_balance_inr"))
            or _wallet_total_for_risk
            or margin_inr
            or 30000.0
        )
        _sl_dist_b = abs(entry1_px - sl_px) / max(entry1_px, 1e-12)
        _dyn_lev_b, _est_liq_b = _strat_mod.mtf_dynamic_leverage(_sl_dist_b * 100.0, max_leverage=min(5, lev))
        if _dyn_lev_b <= 0:
            return False, (
                f"v{_MANUAL_BOX_VERSION} {_MANUAL_SHORT_NAME} Liquidation Guard: SL distance {_sl_dist_b * 100.0:.2f}% exceeds "
                f"allowed cap (<=12.0% & <=50% est. liq dist {_est_liq_b:.1f}%); skipping {pair}."
            ), {"sl_dist_pct": round(_sl_dist_b * 100.0, 2), "est_liq_dist_pct": _est_liq_b}
        lev = _dyn_lev_b
        _rt_fee_b = (0.0002 + 0.0005) * 1.18 + 0.0010
        if _sl_dist_b > 0 and _w_ref_b > 0:
            _box_notional = (_w_ref_b * (_box_v40_rpct / 100.0)) / (_sl_dist_b + _rt_fee_b)
            _box_margin = round(min(margin_inr, _box_notional / max(1, lev)), 2)
            if (_box_margin * lev) < 2448.0:
                return False, (
                    f"v{_MANUAL_BOX_VERSION} {_MANUAL_SHORT_NAME} Risk Sizing ({_box_v40_rpct:.1f}% risk @ {_sl_dist_b * 100.0:.2f}% SL, {lev}x dyn lev): "
                    f"notional ₹{_box_margin * lev:,.2f} < CoinDCX ₹2,448 minimum; skipping {pair}."
                ), {"box_risk_pct": _box_v40_rpct, "leverage_used": lev}
            margin_inr = _box_margin
            _box_note = f"v{_MANUAL_BOX_VERSION} {_box_v40_rpct:.1f}% risk-sized (₹{margin_inr:,.0f} @ {lev}x dyn lev)"
            _cap_note = f"{_cap_note} | {_box_note}" if _cap_note else _box_note

    _session = get_daily_session_settings(cfg)
    if _session["enabled"] and float(_session.get("risk_frac") or 0.0) > 0 and not bool(sig.get("manual_override")) and not is_fixed_rr_strat and not _is_mtf_split_sig and not (sig_strat_id == "box_theory" and _box_v40_rpct > 0):
        lev = min(lev, SESSION_MAX_LEVERAGE)
        _sess_m, _sess_note = compute_session_risk_margin_inr(
            entry1_px, sl_px, lev,
            float((_stop_info or {}).get("day_start_inr") or (_wallet_now or {}).get("total_inr") or 0.0),
            float((_stop_info or {}).get("loss_inr") or 0.0),
            _session,
        )
        margin_inr = min(margin_inr, _sess_m)
        if (margin_inr * lev) < 2448.0:
            return False, (
                f"{_sess_note}. Risk-sized notional ₹{margin_inr * lev:,.2f} is below CoinDCX's ₹2,448 minimum; skipping {pair}."
            ), {"daily_session": _session}
        _cap_note = f"{_cap_note} | {_sess_note}" if _cap_note else _sess_note

    # Sizing: 100% Single-Slot Maker Limit margin
    tranche_margin_inr = (margin_inr * 0.5) if has_second_entry else margin_inr
    tranche_notional_usd = (tranche_margin_inr * lev) / u_inr
    qty1 = format_order_quantity(pair, tranche_notional_usd / entry1_px) if entry1_px > 0 else 0.0
    qty2 = format_order_quantity(pair, tranche_notional_usd / entry2_px) if (has_second_entry and entry2_px > 0) else 0.0

    # If 50% tranche is below CoinDCX Rs.2,448 minimum notional, use full margin on Entry 1 or bump notional
    if (qty1 * entry1_px * u_inr) < 2448.0 and (margin_inr * lev) >= 2448.0:
        qty1 = format_order_quantity(pair, ((margin_inr * lev) / u_inr) / entry1_px)

    # 50% of Entry 1 quantity to book at TP1 (remaining 50% of Entry 1 rides to TP2)
    qty1_tp1_half = 0.0 if (is_fixed_rr_strat or _is_mtf_split_sig or _is_single_tp_sig) else format_order_quantity(pair, qty1 * 0.5)
    _default_tp1_oid = (
        "MTF_SPLIT_4H_1D"
        if _is_mtf_split_sig
        else (
            "BOX_SINGLE_TP_ONLY"
            if _is_single_tp_sig
            else (
                "FIXED_RR_FULL_TP2"
                if is_fixed_rr_strat
                else ("STRATEGY3_FULL_RUNNER_SL_RATCHET" if sig_strat_id == "ema9_retest" else "DAEMON_50PCT_REDUCE_AT_TP1")
            )
        )
    )

    _sig_near_sr = float(sig.get("near_sr_level", 0.0) or 0.0)
    if staging_paper_only:
        # Staging Environment: NEVER place live CoinDCX orders; execute strictly as Live-Market Paper AutoTrade!
        lock_info = register_app_trade_lock(
            pair=pair, direction=direction, entry=entry1_px, stop_loss=sl_px,
            tp1=tp1_px, tp2=tp2_px, entry2_sweep=entry2_px, margin_inr=margin_inr,
            leverage=lev, qty1=qty1, qty2=qty2,
            mode="Staging Paper AutoTrade (Live Market)", is_live_exchange=False,
            tp1_order_id=_default_tp1_oid,
            strategy_id=sig_strat_id,
            near_sr_level=_sig_near_sr,
        )
        return True, (
            f"Staging Paper AutoTrade Executed: {norm_dir} {pair} ({sig_strat_id}) | "
            f"Entry 1 Limit: ${entry1_px} ({qty1}) | TP1: ${tp1_px} | TP2: ${tp2_px} | SL: ${sl_px} @ {lev}x"
            + (f" | {_cap_note}" if _cap_note else "")
        ), {"lock": lock_info, "paper_mode": True, "rule_a_bias_override": _rule_a_box_override_ok}

    wallet = fetch_coindcx_futures_balance()
    api_key_now, api_secret_now = _get_coindcx_credentials()
    has_live_creds = bool(api_key_now and api_secret_now)

    if wallet.get("is_live_api") or has_live_creds:
        if _use_mtf_taker_entry:
            # v46 MTF V1a Taker Market Order -> immediate fill + immediate 4H Swing SL & TP2 attachment
            ok1, msg1, extra1 = place_coindcx_futures_order(
                pair=pair,
                side=side,
                quantity=qty1,
                leverage=lev,
                order_type="market_order",
                price=None,
                margin_currency="INR",
                tp_price=None,
                sl_price=None,
                post_only=False,
            )
            if ok1:
                eff_mkt_lev = int((extra1 or {}).get("leverage_used") or lev)
                eff_mkt_m = round((margin_inr * lev) / max(1, eff_mkt_lev), 2) if eff_mkt_lev != lev else margin_inr
                e1_order_id = str((extra1 or {}).get("order_id") or (extra1 or {}).get("id") or "")
                sync_ok, sync_msg, sync_details = sync_full_2entry_runner_to_position(
                    pair=pair,
                    direction=direction,
                    entry1_px=entry1_px,
                    entry2_px=0.0,
                    tp1_px=tp1_px,
                    tp2_px=tp2_px,
                    sl_px=sl_px,
                    total_margin_inr=eff_mkt_m,
                    leverage=eff_mkt_lev,
                    usd_inr=u_inr,
                    strategy_id=sig_strat_id,
                    single_tp_only=False,
                )
                if not sync_ok:
                    time.sleep(0.6)
                    sync_ok, sync_msg, sync_details = sync_full_2entry_runner_to_position(
                        pair=pair,
                        direction=direction,
                        entry1_px=entry1_px,
                        entry2_px=0.0,
                        tp1_px=tp1_px,
                        tp2_px=tp2_px,
                        sl_px=sl_px,
                        total_margin_inr=eff_mkt_m,
                        leverage=eff_mkt_lev,
                        usd_inr=u_inr,
                        strategy_id=sig_strat_id,
                        single_tp_only=False,
                    )
                lock_obj = (sync_details or {}).get("lock")
                if not lock_obj:
                    lock_obj = register_app_trade_lock(
                        pair=pair,
                        direction=direction,
                        entry=entry1_px,
                        stop_loss=sl_px,
                        tp1=tp1_px,
                        tp2=tp2_px,
                        entry2_sweep=0.0,
                        margin_inr=eff_mkt_m,
                        leverage=eff_mkt_lev,
                        qty1=qty1,
                        qty2=0.0,
                        mode="App/API Live MTF Taker (TP/SL Pending Retry)",
                        is_live_exchange=True,
                        tp1_order_id=_default_tp1_oid,
                        strategy_id=sig_strat_id,
                        entry1_order_id=e1_order_id,
                        entry1_pending=False,
                        initial_sl_set=False,
                        initial_tp_set=False,
                        near_sr_level=_sig_near_sr,
                    )
                    sync_msg = f"MTF Market Order Filled -> Initial SL (${sl_px}) & TP2 (${tp2_px}) Queued for Daemon Retry"
                return True, (
                    f"Live MTF Taker Market AutoTrade Executed on {pair}! Entry 1 Market ({qty1} @ ~${entry1_px}) | {sync_msg}"
                    + (f" | {_cap_note}" if _cap_note else "")
                ), {
                    "entry1_order": extra1,
                    "sync_details": sync_details,
                    "lock": lock_obj,
                    "mtf_taker_market": True,
                }
            # v48 Resilience: if CoinDCX rejects `market_order` (e.g. market-order liquidity collar / HTTP 4xx),
            # fall back automatically to the proven `limit_order` lifecycle below instead of dropping the trade!
            if "401" in str(msg1 or "") or "Connection error" in str(msg1 or ""):
                return False, f"CoinDCX Live MTF Market AutoTrade Error on {pair}: {msg1}", {"entry1_order": extra1}
            _fb_tk = fetch_live_ticker(pair)
            _fb_px = compute_maker_limit_entry_price(
                pair=pair,
                direction=norm_dir,
                desired_entry_px=entry1_px,
                live_ticker=_fb_tk,
                nudge_ticks=0,
                sl_px=sl_px,
                entry2_px=0.0,
                tp1_px=tp1_px,
            )
            if _fb_px > 0:
                entry1_px = _fb_px
                _cap_note = f"{_cap_note} | Limit Fallback after Market reject ({str(msg1)[:80]})".strip(" |")

        # Leg 1: Entry 1 (100% Slot Margin = qty1) as a Maker Limit Order for Box / Fixed R:R / EMA setups
        ok1, msg1, extra1 = place_coindcx_futures_order(
            pair=pair,
            side=side,
            quantity=qty1,
            leverage=lev,
            order_type="limit_order",
            price=entry1_px,
            margin_currency="INR",
            tp_price=None,
            sl_price=None,
            post_only=False,
        )
        # If price moved 1-2 ticks during HTTP transit, refresh live ticker and retry strictly as a Maker Limit Order
        if not ok1:
            _TICKER_MAP_CACHE["ts"] = 0.0
            fresh_tk = fetch_live_ticker(pair)
            retry_e1_px = compute_maker_limit_entry_price(
                pair=pair,
                direction=norm_dir,
                desired_entry_px=entry1_px,
                live_ticker=fresh_tk,
                nudge_ticks=3,
                sl_px=sl_px,
                entry2_px=entry2_px,
                tp1_px=tp1_px,
            )
            if retry_e1_px > 0 and retry_e1_px != entry1_px:
                if sl_px > 0 and (
                    ((retry_e1_px <= sl_px) if norm_dir == "LONG" else (retry_e1_px >= sl_px))
                    or (abs(sl_px - retry_e1_px) / retry_e1_px) < _min_sl_gap
                ):
                    return False, (
                        f"Price Drift Guard: Retry Maker Limit ${retry_e1_px} drifted within {_min_sl_gap * 100.0:.2f}% of Stop Loss ${sl_px}. "
                        f"Aborting {pair} to prevent instant stop-out."
                    ), {"entry1_px": retry_e1_px, "sl_px": sl_px}
                entry1_px = retry_e1_px
                if is_fixed_rr_strat and sl_px > 0:
                    _rr_m2 = float(getattr(_strat_mod, "BOX_FIXED_RR_MULT", 3.0) or 3.0)
                    _sl_d_fx2 = abs(sl_px - entry1_px)
                    _tp_fx2 = format_order_price(
                        pair,
                        (entry1_px + _rr_m2 * _sl_d_fx2) if norm_dir == "LONG" else max(1e-8, entry1_px - _rr_m2 * _sl_d_fx2),
                    )
                    tp1_px = _tp_fx2
                    tp2_px = _tp_fx2
                    _fx_m2, _fx_note2 = compute_fixed_rr_risk_margin_inr(
                        entry_px=entry1_px, sl_px=sl_px, leverage=lev,
                        wallet_inr=_wallet_total_for_risk, risk_pct=_box_risk_pct,
                        max_margin_inr=_max_usable_margin_before_risk,
                    )
                    if _fx_m2 <= 0:
                        return False, _fx_note2, {"entry1_px": entry1_px, "sl_px": sl_px}
                    margin_inr = _fx_m2
                    tranche_margin_inr = margin_inr
                    tranche_notional_usd = (tranche_margin_inr * lev) / u_inr
                qty1 = format_order_quantity(pair, tranche_notional_usd / entry1_px)
                if (qty1 * entry1_px * u_inr) < 2448.0 and (margin_inr * lev) >= 2448.0:
                    qty1 = format_order_quantity(pair, ((margin_inr * lev) / u_inr) / entry1_px)
                ok1, msg1, extra1 = place_coindcx_futures_order(
                    pair=pair,
                    side=side,
                    quantity=qty1,
                    leverage=lev,
                    order_type="limit_order",
                    price=entry1_px,
                    margin_currency="INR",
                    tp_price=None,
                    sl_price=None,
                    post_only=False,
                )
        if ok1:
            e1_order_id = str((extra1 or {}).get("order_id") or (extra1 or {}).get("id") or "")
            # Check if Entry 1 Limit Order already filled into an active position
            sync_ok, sync_msg, sync_details = sync_full_2entry_runner_to_position(
                pair=pair,
                direction=direction,
                entry1_px=entry1_px,
                entry2_px=entry2_px,
                tp1_px=tp1_px,
                tp2_px=tp2_px,
                sl_px=sl_px,
                total_margin_inr=margin_inr,
                leverage=lev,
                usd_inr=u_inr,
                strategy_id=sig_strat_id,
                single_tp_only=_is_single_tp_sig,
            )
            if not sync_ok:
                time.sleep(0.6)
                sync_ok, sync_msg, sync_details = sync_full_2entry_runner_to_position(
                    pair=pair,
                    direction=direction,
                    entry1_px=entry1_px,
                    entry2_px=entry2_px,
                    tp1_px=tp1_px,
                    tp2_px=tp2_px,
                    sl_px=sl_px,
                    total_margin_inr=margin_inr,
                    leverage=lev,
                    usd_inr=u_inr,
                    strategy_id=sig_strat_id,
                    single_tp_only=_is_single_tp_sig,
                )
            lock_obj = (sync_details or {}).get("lock")
            if not lock_obj:
                # Entry 1 Limit Order is resting on the order book waiting for a Maker fill:
                # Also place Entry 2 Sweep Limit Order upfront so fast liquidity wicks fill both Maker legs,
                # and mark entry1_pending=True so the 24/7 daemon attaches TP2/SL + TP1 Limit the instant Entry 1 fills!
                e2_oid_pending = ""
                e2_note = ""
                if has_second_entry and qty2 > 0 and (qty2 * entry2_px * u_inr) >= 2448.0:
                    ok2_p, _, extra2_p = place_coindcx_futures_order(
                        pair=pair,
                        side=side,
                        quantity=qty2,
                        leverage=lev,
                        order_type="limit_order",
                        price=entry2_px,
                        margin_currency="INR",
                        post_only=False,
                    )
                    if ok2_p:
                        e2_oid_pending = str((extra2_p or {}).get("order_id") or (extra2_p or {}).get("id") or "")
                        e2_note = f" + Entry 2 Limit ({qty2} @ ${entry2_px}) Resting"
                lock_obj = register_app_trade_lock(
                    pair=pair,
                    direction=direction,
                    entry=entry1_px,
                    stop_loss=sl_px,
                    tp1=tp1_px,
                    tp2=tp2_px,
                    entry2_sweep=entry2_px,
                    margin_inr=margin_inr,
                    leverage=lev,
                    qty1=qty1,
                    qty2=qty2,
                    mode="App/API Live AutoTrade (Entry 1 Limit Resting)",
                    is_live_exchange=True,
                    entry2_order_id=e2_oid_pending,
                    tp1_order_id=_default_tp1_oid,
                    strategy_id=sig_strat_id,
                    entry1_order_id=e1_order_id,
                    entry1_pending=True,
                )
                sync_msg = (
                    f"Entry 1 Maker Limit Resting -> Auto-Attaches Fixed 1:3 R:R TP (${tp2_px}) & Fixed SL (${sl_px}) on Fill"
                    if is_fixed_rr_strat
                    else f"Entry 1 Maker Limit Resting{e2_note} -> Auto-Attaches TP1/TP2/SL on Fill"
                )
            return True, (
                f"Live Maker Limit AutoTrade Placed on {pair}! Entry 1 Limit ({qty1} @ ${entry1_px}) | {sync_msg}"
                + (f" | {_cap_note}" if _cap_note else "")
            ), {
                "entry1_order": extra1,
                "sync_details": sync_details,
                "lock": lock_obj,
                "rule_a_bias_override": _rule_a_box_override_ok,
            }
        return False, f"CoinDCX Live AutoTrade Error on {pair}: {msg1}", {"entry1_order": extra1}
    else:
        # Paper / Simulated AutoTrade Lock when live CoinDCX API key is offline/expired
        lock_info = register_app_trade_lock(
            pair=pair, direction=direction, entry=entry1_px, stop_loss=sl_px,
            tp1=tp1_px, tp2=tp2_px, entry2_sweep=entry2_px, margin_inr=margin_inr,
            leverage=lev, qty1=qty1, qty2=qty2,
            mode="App/API Simulated AutoTrade (100% Maker Limit Armed)", is_live_exchange=False,
            tp1_order_id=_default_tp1_oid,
            strategy_id=sig_strat_id,
        )
        if is_fixed_rr_strat:
            return True, (
                f"AutoTrade Armed (Simulated): {direction} {pair} | Box Fixed 1:3 R:R "
                f"Entry Limit: ${entry1_px} ({qty1}) | Fixed SL: ${sl_px} | Fixed 1:3 TP: ${tp2_px} @ {lev}x"
            ), {"lock": lock_info}
        return True, (
            f"AutoTrade Armed (Simulated): {direction} {pair} | "
            f"Entry 1 (100% Slot Maker Limit): ${entry1_px} ({qty1}) -> 50% books at TP1 ${tp1_px} ({qty1_tp1_half}) & 50% rides to TP2 ${tp2_px} @ {lev}x"
            + (f" | {_cap_note}" if _cap_note else "")
        ), {"lock": lock_info, "rule_a_bias_override": _rule_a_box_override_ok}


def _collect_fixed_rr_portfolio_candidates(
    pair: str,
    rank: int,
    duration_days: int,
    margin_inr: float,
    leverage: int,
    usd_inr: float,
    strategy_id: str,
) -> tuple[list[dict], dict]:
    """
    Live-daemon-parity candidate scanner for Strategy #1 (`box_fixed_rr`).
    Avoids per-coin serialized ghost-trade blinding by evaluating every closed 15m bar's valid signal
    independently and resolving its exact SL-first fixed exit so the 1-slot portfolio loop sees the
    exact same signals the live 24/7 daemon sees whenever the portfolio slot is free.
    """
    import strategies as _strategies
    strat = _strategies.get_strategy(strategy_id)
    u_inr = float(usd_inr or get_coindcx_live_usdt_inr_rate())
    df_exec_raw = fetch_historical_candles_paginated(pair=pair, interval="15m", duration_days=duration_days + 5)
    if df_exec_raw is None or df_exec_raw.empty or len(df_exec_raw) < 20:
        return [], {"pair": pair, "Trades": 0, "Wins": 0, "Losses": 0, "Win_Rate_%": 0.0, "Net_Profit_INR": 0.0, "ROI_Pct": 0.0, "Profit_Factor": 0.0}
    cutoff_ms = int(df_exec_raw["timestamp"].iloc[-1]) - int(duration_days * 86400 * 1000)
    df_sub = df_exec_raw[df_exec_raw["timestamp"] >= cutoff_ms].copy().reset_index(drop=True)
    df = df_sub if len(df_sub) >= 20 else df_exec_raw.copy().reset_index(drop=True)
    df.attrs["df_full_15m"] = df_exec_raw.copy().reset_index(drop=True)
    df.attrs["pair"] = pair

    df_daily = fetch_historical_candles_paginated(pair=pair, interval="1d", duration_days=duration_days + strat.daily_warmup_days)
    if df_daily is None or df_daily.empty or len(df_daily) < 5:
        return [], {"pair": pair, "Trades": 0, "Wins": 0, "Losses": 0, "Win_Rate_%": 0.0, "Net_Profit_INR": 0.0, "ROI_Pct": 0.0, "Profit_Factor": 0.0}

    df["dt_ist"] = pd.to_datetime(df["timestamp"], unit="ms").dt.tz_localize("UTC").dt.tz_convert(IST)
    df["date_str"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")
    df_daily["dt_ist"] = pd.to_datetime(df_daily["timestamp"], unit="ms").dt.tz_localize("UTC").dt.tz_convert(IST)
    df_daily["date_str"] = pd.to_datetime(df_daily["timestamp"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")

    strat_ctx = strat.prepare_backtest(df, df_daily)
    df_records = df.to_dict("records")
    n = len(df_records)
    hi_arr = df["high"].astype(float).to_numpy()
    lo_arr = df["low"].astype(float).to_numpy()
    cl_arr = df["close"].astype(float).to_numpy()
    ts_arr = df["timestamp"].astype("int64").to_numpy()
    ist_str_arr = df["dt_ist"].dt.strftime("%Y-%m-%d %H:%M").tolist()

    maker_fee_rate = 0.0002 * 1.18
    taker_fee_rate = 0.0005 * 1.18
    notional_inr = float(margin_inr) * float(leverage)

    cands: list[dict] = []
    for idx in range(1, n - 1):
        candle = df_records[idx]
        if not strat.backtest_has_context(candle, strat_ctx):
            continue
        entry_sig = strat.backtest_entry(idx, candle, strat_ctx, df_records)
        if not entry_sig:
            continue
        c_ts = int(ts_arr[idx])
        if hasattr(_strategies, "in_trade_window") and not _strategies.in_trade_window(c_ts):
            continue
        pos_dir = entry_sig["direction"]
        entry_p = float(entry_sig["entry"])
        sl_p = float(entry_sig["stop"])
        tp_p = float(entry_sig["tp2"] or entry_sig["tp1"])
        if entry_p <= 0 or sl_p <= 0 or tp_p <= 0:
            continue

        # Conservative SL-first tie-break forward scan
        fut_hi = hi_arr[idx + 1:]
        fut_lo = lo_arr[idx + 1:]
        if pos_dir == "LONG":
            sl_mask = fut_lo <= sl_p
            tp_mask = fut_hi >= tp_p
        else:
            sl_mask = fut_hi >= sl_p
            tp_mask = fut_lo <= tp_p

        has_sl = bool(sl_mask.any())
        has_tp = bool(tp_mask.any())
        sl_off = int(sl_mask.argmax()) if has_sl else n
        tp_off = int(tp_mask.argmax()) if has_tp else n

        if not has_sl and not has_tp:
            exit_idx = n - 1
            exit_p = float(cl_arr[exit_idx])
            tp2_hit = False
            exit_reason = "End of Backtest Window [Single Entry]"
        elif sl_off <= tp_off:
            exit_idx = idx + 1 + sl_off
            exit_p = sl_p
            tp2_hit = False
            exit_reason = "Fixed Structural Stop Loss [Single Entry]"
        else:
            exit_idx = idx + 1 + tp_off
            exit_p = tp_p
            tp2_hit = True
            exit_reason = "Fixed 1:3 R:R Target Hit (100%) [Single Entry]"

        raw_qty = (notional_inr / u_inr) / entry_p if (entry_p > 0 and u_inr > 0) else 0.0
        qty = format_order_quantity(pair, raw_qty)
        if qty <= 0:
            continue
        mv = ((exit_p - entry_p) / entry_p) if pos_dir == "LONG" else ((entry_p - exit_p) / entry_p)
        gross_pnl_inr = notional_inr * mv
        entry_fee_inr = notional_inr * maker_fee_rate
        exit_notional_inr = notional_inr * (exit_p / entry_p)
        exit_fee_inr = exit_notional_inr * (maker_fee_rate if tp2_hit else taker_fee_rate)
        total_fees_inr = entry_fee_inr + exit_fee_inr
        net_pnl_inr = gross_pnl_inr - total_fees_inr
        roe_pct = (net_pnl_inr / margin_inr) * 100.0 if margin_inr > 0 else 0.0

        cands.append({
            "trade_id": len(cands) + 1,
            "entry_time": ist_str_arr[idx],
            "exit_time": ist_str_arr[exit_idx],
            "entry_ts": c_ts,
            "pair": pair,
            "direction": pos_dir,
            "session": _strategies.backtest_session_name(candle["dt_ist"]),
            "entry_price": round_asset_price(entry_p, entry_p),
            "exit_price": round_asset_price(exit_p, entry_p),
            "stop_loss": round_asset_price(sl_p, entry_p),
            "initial_stop_loss": round_asset_price(sl_p, entry_p),
            "target_tp": round_asset_price(tp_p, entry_p),
            "exit_reason": exit_reason,
            "quantity": qty,
            "gross_pnl_inr": round(gross_pnl_inr, 2),
            "fees_inr": round(total_fees_inr, 2),
            "net_pnl_inr": round(net_pnl_inr, 2),
            "roe_pct": round(roe_pct, 2),
            "is_win": net_pnl_inr > 0,
            "duration_candles": int(exit_idx - idx),
            "strategy": entry_sig.get("strategy_tag") or strat.name,
            "trigger": entry_sig.get("reason", ""),
            "fixed_sl_no_trail": True,
            "tp2_hit": tp2_hit,
            "vol_rank": rank,
        })

    # Compute standalone per-coin stats using non-overlapping daily-locked execution on this coin
    st_trades = []
    st_busy_until = ""
    st_locked = set()
    for c in cands:
        if st_busy_until and c["entry_time"] <= st_busy_until:
            continue
        ed = box_trading_day_from_ist_str(c["entry_time"])
        if ed in st_locked:
            continue
        st_trades.append(c)
        st_busy_until = c["exit_time"]
        st_locked.add(ed)
        st_locked.add(box_trading_day_from_ist_str(c["exit_time"]))
    st_tot = len(st_trades)
    st_wins = sum(1 for x in st_trades if x["is_win"])
    st_losses = st_tot - st_wins
    st_wr = round((st_wins / st_tot) * 100.0, 1) if st_tot else 0.0
    st_gw = sum(x["net_pnl_inr"] for x in st_trades if x["net_pnl_inr"] > 0)
    st_gl = abs(sum(x["net_pnl_inr"] for x in st_trades if x["net_pnl_inr"] <= 0))
    st_net = round(sum(x["net_pnl_inr"] for x in st_trades), 2)
    st_pf = round(st_gw / st_gl, 2) if st_gl > 0 else (99.0 if st_gw > 0 else 0.0)
    st_roi = round((st_net / margin_inr) * 100.0, 2) if margin_inr > 0 else 0.0
    return cands, {
        "pair": pair, "Trades": st_tot, "Wins": st_wins, "Losses": st_losses,
        "Win_Rate_%": st_wr, "Net_Profit_INR": st_net, "ROI_Pct": st_roi, "Profit_Factor": st_pf,
    }


MTF_TOP5_MAJORS = [
    "B-BTC_USDT",
    "B-ETH_USDT",
    "B-SOL_USDT",
    "B-XRP_USDT",
    "B-DOGE_USDT",
]
MTF_TOP4_HIGHBETA = [
    "B-ETH_USDT",
    "B-SOL_USDT",
    "B-DOGE_USDT",
    "B-XRP_USDT",
]


def _load_mtf_coin_frames(
    pair: str,
    duration_days: int,
    adx_min: float = 18.0,
    progress_callback=None,
) -> dict | None:
    """
    Loads causal 1H, 4H, and 1D candle frames for `mtf_ema50_1d_4h_1h` with zero lookahead.
    Prefers native 1H candles (resampled cleanly into exact UTC 4H candles) and falls back
    to 15m resampling if a test or cache only provides 15m data.
    """
    import numpy as np
    import strategies as _strategies
    df1h = fetch_historical_candles_paginated(
        pair=pair, interval="1h", duration_days=int(duration_days) + 25, progress_callback=progress_callback,
    )
    if df1h is None or df1h.empty or len(df1h) < 80:
        df15 = fetch_historical_candles_paginated(
            pair=pair, interval="15m", duration_days=int(duration_days) + 25, progress_callback=progress_callback,
        )
        if df15 is None or df15.empty or len(df15) < 320:
            return None
        df1h = _strategies.mtf_resample_ohlcv(df15, 3600_000)
        df4h = _strategies.mtf_resample_ohlcv(df15, 14400_000)
    else:
        df1h = df1h.sort_values("timestamp").drop_duplicates(subset=["timestamp"]).reset_index(drop=True)
        df4h = _strategies.mtf_resample_ohlcv(df1h, 14400_000)

    df1d = fetch_historical_candles_paginated(
        pair=pair, interval="1d", duration_days=int(duration_days) + 250,
    )
    if df1d is None or df1d.empty or len(df1d) < 60 or df4h is None or len(df4h) < 60 or len(df1h) < 70:
        return None
    df1d = df1d.sort_values("timestamp").drop_duplicates(subset=["timestamp"]).reset_index(drop=True)

    bias_1d, e50_1d, adx_1d, _ = _strategies.mtf_daily_bias_series(df1d, adx_min=float(adx_min))
    cl_1d_arr = df1d["close"].to_numpy(float)
    atr_1d = _strategies.mtf_calc_atr(df1d, 14)
    ext_1d_atr = np.where(atr_1d > 0, (cl_1d_arr - e50_1d) / np.maximum(atr_1d, 1e-12), 0.0)
    e50_4h = df4h["close"].astype(float).ewm(span=50, adjust=False).mean().to_numpy(float)
    atr_4h = _strategies.mtf_calc_atr(df4h, 14)
    st_dir_4h, st_line_4h = _strategies.mtf_calc_supertrend(df4h, 10, 3.0)
    cl_1h_s = df1h["close"].astype(float)
    hi_1h_s = df1h["high"].astype(float)
    lo_1h_s = df1h["low"].astype(float)
    e50_1h = cl_1h_s.ewm(span=50, adjust=False).mean().to_numpy(float)
    e200_1h = cl_1h_s.ewm(span=200, adjust=False).mean().to_numpy(float)
    atr_1h = _strategies.mtf_calc_atr(df1h, 14)
    adx_1h = _strategies.mtf_calc_adx(df1h, 14)
    s5_e50_1h = np.zeros_like(e50_1h)
    if len(e50_1h) > 5:
        s5_e50_1h[5:] = (e50_1h[5:] - e50_1h[:-5]) / np.maximum(e50_1h[:-5], 1e-12) * 100.0
    hi24 = hi_1h_s.rolling(24, min_periods=4).max().to_numpy(float)
    lo24 = lo_1h_s.rolling(24, min_periods=4).min().to_numpy(float)
    cl_prev24 = cl_1h_s.shift(24).fillna(cl_1h_s.iloc[0]).to_numpy(float)
    cl_1h_np = cl_1h_s.to_numpy(float)
    rng_24h = (hi24 - lo24) / np.maximum(cl_1h_np, 1e-12) * 100.0
    chg_24h = (cl_1h_np - cl_prev24) / np.maximum(cl_prev24, 1e-12) * 100.0
    live_vol_score = 0.7 * rng_24h + 0.3 * np.abs(chg_24h)

    ts_1d = df1d["timestamp"].to_numpy(np.int64)
    ts_4h = df4h["timestamp"].to_numpy(np.int64)
    ts_1h = df1h["timestamp"].to_numpy(np.int64)
    close_ts_1d = ts_1d + 86400_000
    close_ts_4h = ts_4h + 14400_000
    close_ts_1h = ts_1h + 3600_000

    d_ptr = np.searchsorted(close_ts_1d, close_ts_1h, side="right") - 1
    f_ptr = np.searchsorted(close_ts_4h, close_ts_1h, side="right") - 1
    idx_by_close_ts = {int(ct): idx for idx, ct in enumerate(close_ts_1h)}

    return {
        "pair": pair,
        "ts_1d": ts_1d,
        "hi_1d": df1d["high"].to_numpy(float),
        "lo_1d": df1d["low"].to_numpy(float),
        "cl_1d": cl_1d_arr,
        "e50_1d": e50_1d,
        "atr_1d": atr_1d,
        "ext_1d_atr": ext_1d_atr,
        "adx_1d": adx_1d,
        "bias_1d": bias_1d,
        "ts_4h": ts_4h,
        "hi_4h": df4h["high"].to_numpy(float),
        "lo_4h": df4h["low"].to_numpy(float),
        "cl_4h": df4h["close"].to_numpy(float),
        "e50_4h": e50_4h,
        "atr_4h": atr_4h,
        "st_dir_4h": st_dir_4h,
        "st_line_4h": st_line_4h,
        "ts_1h": ts_1h,
        "close_ts_1h": close_ts_1h,
        "op_1h": df1h["open"].to_numpy(float),
        "hi_1h": df1h["high"].to_numpy(float),
        "lo_1h": df1h["low"].to_numpy(float),
        "cl_1h": df1h["close"].to_numpy(float),
        "e50_1h": e50_1h,
        "e200_1h": e200_1h,
        "atr_1h": atr_1h,
        "adx_1h": adx_1h,
        "s5_e50_1h": s5_e50_1h,
        "live_vol_score": live_vol_score,
        "d_ptr": d_ptr,
        "f_ptr": f_ptr,
        "idx_by_close_ts": idx_by_close_ts,
    }


def _simulate_mtf_sync_portfolio(
    loaded_frames: dict[str, dict],
    universe: list[str],
    duration_days: int,
    wallet_start: float,
    leverage: int,
    usd_inr: float,
    max_slots: int,
    adx_min: float = 18.0,
    exit_mode: str = "split_4h_1d_be",
    scale_out_profit_only: bool = False,
    risk_pct: float = 3.0,
    cost_mode: str = "realism",
    sl_atr_buf: float | None = None,
    max_same_dir_slots: int | None = None,
    use_dynamic_leverage: bool = True,
    scale_out_mode: str | None = None,
    ext_atr_cap: float | None = None,
    sl_cooldown_days: float | None = None,
) -> dict:
    """
    True synchronous hour-by-hour multi-coin MTF 1D/4H/1H simulator (v46 Live-Parity Hardened):
      - Strictly closed-candle 1D (+1 UTC day, incl. 1D EMA50 vs EMA200 filter) and 4H pointers (zero lookahead).
      - Pessimistic intra-bar ordering: Isolated Liquidation -> Initial/BE SL -> 4H 50% Scale-Out (true post-entry 4H ST(10,3) flip or 2x 4H EMA50) + Dynamic BE -> 1D Exit.
      - Rule A (`mtf_ext_atr_cap`) overextension guard & Rule B (`mtf_sl_cooldown_days`) 2-SL same-direction cooldown.
      - Dynamic Leverage Cap (5x <=7% SL, 3x <=10% SL, 2x <=12% SL, reject >12% or >50% est. liq dist).
      - Configurable Execution Cost & Funding Model (`baseline` / `realism` / `severe`).
      - Optional correlated directional cap (`max_same_dir_slots`).
    """
    import numpy as np
    import strategies as _strategies

    _sim_tuning = _strategies.get_strategy_tuning()
    eff_scale_mode = str(
        _sim_tuning.get("mtf_scale_out_mode", "supertrend_4h") if scale_out_mode is None else scale_out_mode
    ).strip().lower()
    eff_ext_cap = float(
        _sim_tuning.get("mtf_ext_atr_cap", 2.5) if ext_atr_cap is None else ext_atr_cap
    )
    eff_cd_days = float(
        _sim_tuning.get("mtf_sl_cooldown_days", 5.0) if sl_cooldown_days is None else sl_cooldown_days
    )
    eff_max_sl_cap_pct = float(_sim_tuning.get("mtf_max_sl_cap_pct", 4.5) if _sim_tuning.get("mtf_max_sl_cap_pct") is not None else 4.5)
    eff_slot_margin_pct = float(_sim_tuning.get("mtf_slot_margin_pct", 30.0) or 0.0)
    _defs_sim = _strategies.STRATEGY_TUNING_DEFAULTS
    eff_entry_engine = str(_sim_tuning.get("mtf_entry_engine", _defs_sim["mtf_entry_engine"]) or _defs_sim["mtf_entry_engine"]).strip().lower()
    eff_mtf_max_lev = max(2, min(10, int(round(float(_sim_tuning.get("mtf_max_leverage", _defs_sim["mtf_max_leverage"]) or _defs_sim["mtf_max_leverage"])))))
    eff_1h_adx_min = float(_sim_tuning.get("mtf_1h_adx_min", _defs_sim["mtf_1h_adx_min"]) or 0.0)
    eff_1h_slope_min = float(_sim_tuning.get("mtf_1h_e50_slope_pct", _defs_sim["mtf_1h_e50_slope_pct"]) or 0.0)
    eff_1h_touch_atr = float(_sim_tuning.get("mtf_1h_e200_touch_atr", _defs_sim["mtf_1h_e200_touch_atr"]) or 0.50)
    eff_1h_reclaim_atr = float(_sim_tuning.get("mtf_1h_e200_reclaim_atr", _defs_sim["mtf_1h_e200_reclaim_atr"]) or 0.35)
    eff_1h_max_ext_atr = float(_sim_tuning.get("mtf_1h_e200_max_ext_atr", _defs_sim["mtf_1h_e200_max_ext_atr"]) or 2.50)
    eff_sr_bail = bool(_sim_tuning.get("sr_break_or_bail_enabled", True))
    eff_pre_rev_guard = bool(_sim_tuning.get("pre_tp1_reversal_guard_enabled", True))
    eff_tier0_r = float(_sim_tuning.get("pre_tp1_tier0_r", 0.50) if _sim_tuning.get("pre_tp1_tier0_r") is not None else 0.50)
    eff_tier0_sl_r = float(_sim_tuning.get("pre_tp1_tier0_sl_r", 0.55) if _sim_tuning.get("pre_tp1_tier0_sl_r") is not None else 0.55)
    eff_pre_be_r = float(_sim_tuning.get("pre_tp1_be_r", 1.25) if _sim_tuning.get("pre_tp1_be_r") is not None else 1.25)
    eff_struct_reload = bool(_sim_tuning.get("mtf_structural_reload_enabled", True))

    cm_key = str(cost_mode or "realism").strip().lower()
    cost_map = getattr(_strategies, "MTF_COST_MODE_PARAMS", {})
    cm_cfg = cost_map.get(cm_key, cost_map.get("realism", {
        "entry_fee": 0.0005 * 1.18, "exit_fee": 0.0005 * 1.18, "slip_per_side": 0.0005, "funding_8h": 0.0001,
    }))
    entry_fee = float(cm_cfg["entry_fee"])
    exit_fee = float(cm_cfg["exit_fee"])
    slip_per_side = float(cm_cfg["slip_per_side"])
    funding_8h = float(cm_cfg["funding_8h"])
    exch_rt_fee = entry_fee + exit_fee
    rt_slip = 2.0 * slip_per_side
    rt_exec_cost = exch_rt_fee + rt_slip
    maint_buf = float(getattr(_strategies, "MTF_MAINT_MARGIN_BUF", 0.006))

    zone_atr = float(getattr(_strategies, "MTF_ZONE_ATR_MULT", 0.50))
    zone_lb = int(getattr(_strategies, "MTF_ZONE_LOOKBACK_4H", 3))
    max_ext = float(getattr(_strategies, "MTF_MAX_EXT_ATR_4H", 2.0))
    sl_sw = int(getattr(_strategies, "MTF_SL_SWING_4H", 4))
    eff_sl_buf = float(getattr(_strategies, "MTF_SL_ATR_BUF", 0.25)) if sl_atr_buf is None else float(sl_atr_buf)
    min_sl_frac = float(getattr(_strategies, "MTF_MIN_SL_PCT", 0.5)) / 100.0
    max_sl_frac = float(getattr(_strategies, "MTF_MAX_SL_PCT", 12.0)) / 100.0
    far_tp_frac = float(getattr(_strategies, "MTF_FAR_TP_PCT", 35.0)) / 100.0

    valid_pairs = [p for p in universe if p in loaded_frames]
    # Ensure v50 1H 200 EMA / ATR / ADX / Slope / 24h Volatility Score arrays exist even if a test passed custom frames
    for _vp in valid_pairs:
        _vf = loaded_frames[_vp]
        if "e200_1h" not in _vf:
            _cl_s = pd.Series(_vf["cl_1h"], dtype=float)
            _hi_s = pd.Series(_vf["hi_1h"], dtype=float)
            _lo_s = pd.Series(_vf["lo_1h"], dtype=float)
            _vf["e200_1h"] = _cl_s.ewm(span=200, adjust=False).mean().to_numpy(float)
            _df1_t = pd.DataFrame({"high": _vf["hi_1h"], "low": _vf["lo_1h"], "close": _vf["cl_1h"]})
            _vf["atr_1h"] = _strategies.mtf_calc_atr(_df1_t, 14)
            _vf["adx_1h"] = _strategies.mtf_calc_adx(_df1_t, 14)
            _s5 = np.zeros_like(_vf["e50_1h"])
            if len(_s5) > 5:
                _s5[5:] = (_vf["e50_1h"][5:] - _vf["e50_1h"][:-5]) / np.maximum(_vf["e50_1h"][:-5], 1e-12) * 100.0
            _vf["s5_e50_1h"] = _s5
            _rng24 = (_hi_s.rolling(24, min_periods=4).max().to_numpy(float) - _lo_s.rolling(24, min_periods=4).min().to_numpy(float)) / np.maximum(_vf["cl_1h"], 1e-12) * 100.0
            _chg24 = (_vf["cl_1h"] - _cl_s.shift(24).fillna(_cl_s.iloc[0]).to_numpy(float)) / np.maximum(_cl_s.shift(24).fillna(_cl_s.iloc[0]).to_numpy(float), 1e-12) * 100.0
            _vf["live_vol_score"] = 0.7 * _rng24 + 0.3 * np.abs(_chg24)
    if not valid_pairs:
        return {
            "trades": [], "ending_wallet_inr": round(wallet_start, 2),
            "max_drawdown_pct": 0.0, "equity_curve": [],
            "blocked_slot": 0, "blocked_margin": 0, "blocked_same_dir": 0,
            "blocked_liq_guard": 0, "liquidations": 0,
            "cost_mode": cm_key, "sl_atr_buf": eff_sl_buf,
        }

    global_end_ts = max(int(loaded_frames[p]["ts_1h"][-1]) for p in valid_pairs)
    window_start_ts = global_end_ts - int(duration_days) * 86400_000

    all_ts_set = set()
    for p in valid_pairs:
        f = loaded_frames[p]
        s_idx = max(60, int(np.searchsorted(f["ts_1h"], window_start_ts, side="left")))
        if s_idx < len(f["close_ts_1h"]):
            all_ts_set.update(int(x) for x in f["close_ts_1h"][s_idx:])
    timeline = sorted(all_ts_set)

    eq = float(wallet_start)
    peak = float(wallet_start)
    max_dd = 0.0
    open_pos: dict[str, dict] = {}
    last_exit_i: dict[str, int] = {}
    trades: list[dict] = []
    equity_curve: list[dict] = []
    blocked_slot = 0
    blocked_margin = 0
    blocked_same_dir = 0
    blocked_liq_guard = 0
    blocked_rule_a = 0
    blocked_rule_b = 0
    liquidations = 0
    sl_streaks: dict[tuple[str, int], int] = {}
    cd_until_ms: dict[tuple[str, int], int] = {}
    max_lev_cap = max(1, int(leverage or 5))
    eff_risk_pct = min(5.0, max(0.5, float(risk_pct or 3.0)))
    u_inr = float(usd_inr or 85.0)
    eff_same_dir_cap = int(max_same_dir_slots) if (max_same_dir_slots is not None and int(max_same_dir_slots) > 0) else 0

    def _finalize_trade(p_sym: str, pos: dict) -> None:
        nonlocal eq, peak, max_dd
        notional = pos["notional_inr"]
        side = pos["side"]
        exch_fee_inr = round(notional * exch_rt_fee, 2)
        slip_inr = round(notional * rt_slip, 2)
        fees_inr = round(exch_fee_inr + slip_inr, 2)
        funding_inr = round(notional * pos["funding_ret"], 2)
        gross_pnl = round(notional * pos["gross_ret"], 2)
        if pos.get("liquidated"):
            net_ret = pos["realized_ret"]
            net_pnl = round(notional * net_ret, 2)
        else:
            net_ret = pos["realized_ret"] - pos["funding_ret"]
            net_pnl = round(notional * net_ret, 2)
        eq = max(0.0, eq + net_pnl)
        if eq > peak:
            peak = eq
        if peak > 0:
            dd = (peak - eq) / peak * 100.0
            if dd > max_dd:
                max_dd = dd
        ent_dt = datetime.fromtimestamp(pos["entry_ts"] / 1000.0, tz=IST)
        ext_dt = datetime.fromtimestamp(pos["exit_ts"] / 1000.0, tz=IST)
        sess_info = get_current_session_info(ent_dt)
        qty_est = round((notional / max(u_inr, 1.0)) / max(pos["entry"], 1e-12), 6)
        t_lev = int(pos["leverage_used"])
        roe_pct = round((net_pnl / max(pos["margin_inr"], 1.0)) * 100.0, 2)
        trades.append({
            "pair": p_sym,
            "direction": "LONG" if side == 1 else "SHORT",
            "entry_time": ent_dt.strftime("%Y-%m-%d %H:%M"),
            "exit_time": ext_dt.strftime("%Y-%m-%d %H:%M"),
            "entry_ts": pos["entry_ts"],
            "exit_ts": pos["exit_ts"],
            "entry_price": round(pos["entry"], 6),
            "stop_loss": round(pos["init_sl"], 6),
            "runner_be_price": round(float(pos.get("runner_be_price", 0.0) or 0.0), 6),
            "tp1": round(pos.get("tp1_hit_px") or pos["tp1_ref"], 6),
            "tp2": round(pos["tp2_far"], 6),
            "exit_price": round(pos["exit_px_w"], 6),
            "sl_dist_pct": round(pos["sl_dist"] * 100.0, 2),
            "leverage_used": t_lev,
            "est_liq_dist_pct": round(pos["est_liq_dist_pct"], 2),
            "liquidated": bool(pos.get("liquidated", False)),
            "quantity": qty_est,
            "margin_inr": round(pos["margin_inr"], 2),
            "notional_inr": round(notional, 2),
            "gross_pnl_inr": gross_pnl,
            "exchange_fees_inr": exch_fee_inr,
            "slippage_inr": slip_inr,
            "fees_inr": fees_inr,
            "funding_inr": funding_inr,
            "net_pnl_inr": net_pnl,
            "roe_pct": roe_pct,
            "r_mult": round(net_ret / max(pos["sl_dist"] + rt_exec_cost, 1e-9), 2),
            "is_win": net_pnl > 0,
            "scaled_out": bool(pos["scaled_out"]),
            "exit_reason": pos["exit_reason"],
            "strategy": "MTF 50 EMA (1D/4H/1H)",
            "duration_candles": int(max(1, pos["exit_idx"] - pos["entry_idx"])),
            "hold_days": round(max(1.0, (pos["exit_ts"] - pos["entry_ts"]) / 3600_000.0) / 24.0, 2),
            "session": f"{sess_info['emoji']} {sess_info['name']}",
        })
        equity_curve.append({
            "exit_time": ext_dt.strftime("%Y-%m-%d %H:%M"),
            "exit_ts": pos["exit_ts"],
            "wallet_inr": round(eq, 2),
            "cum_pnl_inr": round(eq - wallet_start, 2),
            "pair": p_sym,
        })
        # Rule B (2-SL same-direction cooldown state update, identical to record_mtf_trade_outcome)
        _rb_key = (p_sym, int(side))
        _is_full_sl = (not bool(pos["scaled_out"])) and (
            pos.get("liquidated") or pos.get("exit_reason") == "Initial 4H Swing SL"
        )
        if _is_full_sl and eff_cd_days > 0:
            _cnt = int(sl_streaks.get(_rb_key, 0)) + 1
            if _cnt >= 2:
                cd_until_ms[_rb_key] = int(pos["exit_ts"] + eff_cd_days * 86400_000)
                sl_streaks[_rb_key] = 0
            else:
                sl_streaks[_rb_key] = _cnt
        elif net_pnl > 0:
            sl_streaks[_rb_key] = 0

    for ct in timeline:
        # 1. Manage open positions FIRST on this hour (Funding -> Liquidation -> SL -> 4H Scale-Out -> 1D Exit)
        for p in list(open_pos.keys()):
            f = loaded_frames[p]
            i = f["idx_by_close_ts"].get(ct)
            if i is None:
                continue
            di = int(f["d_ptr"][i])
            fi = int(f["f_ptr"][i])
            if di < 55 or fi < 55:
                continue
            new_4h = (i > 0) and (fi > int(f["f_ptr"][i - 1]))
            new_1d = (i > 0) and (di > int(f["d_ptr"][i - 1]))

            pos = open_pos[p]
            side = pos["side"]
            sl = pos["sl"]
            rem_frac = pos["rem_frac"]

            # 1A. Deduct accrued 8-hour funding on remaining open notional
            if funding_8h > 0.0:
                n_ticks = int(max(0, ct - pos["entry_ts"]) // (8 * 3600_000))
                if n_ticks > pos["funding_ticks"]:
                    d_ticks = n_ticks - pos["funding_ticks"]
                    pos["funding_ticks"] = n_ticks
                    pos["funding_ret"] += rem_frac * d_ticks * funding_8h
                    pos["accrued_fund_per_unit"] += d_ticks * funding_8h

            # 1B. Isolated Liquidation check (adjusted for accrued funding; ALWAYS evaluated BEFORE SL & exits!)
            eff_liq_dist = max(0.001, (1.0 / pos["leverage_used"]) - maint_buf - pos["accrued_fund_per_unit"])
            liq_px = pos["entry"] * (1.0 - eff_liq_dist) if side == 1 else pos["entry"] * (1.0 + eff_liq_dist)
            op_px = float(f["op_1h"][i])
            lo_px = float(f["lo_1h"][i])
            hi_px = float(f["hi_1h"][i])

            gap_liq = (op_px <= liq_px) if side == 1 else (op_px >= liq_px)
            intrabar_liq = ((lo_px <= liq_px) and (liq_px >= sl)) if side == 1 else ((hi_px >= liq_px) and (liq_px <= sl))
            hit_sl = (lo_px <= sl) if side == 1 else (hi_px >= sl)

            if gap_liq or intrabar_liq:
                exit_px = liq_px
                leg_gross = side * (exit_px - pos["entry"]) / pos["entry"]
                pos["gross_ret"] += rem_frac * leg_gross
                pos["realized_ret"] -= rem_frac * (1.0 / pos["leverage_used"])
                pos["exit_px_w"] += rem_frac * exit_px
                pos["liquidated"] = True
                pos["exit_reason"] = "Isolated Liquidation"
                pos["exit_ts"] = ct
                pos["exit_idx"] = i
                pos["rem_frac"] = 0.0
                liquidations += 1
            elif hit_sl:
                # 1C. Pessimistic SL-first check (ALWAYS BEFORE any favorable 4H scale-out or 1D exit on this bar!)
                exit_px = min(sl, op_px) if side == 1 else max(sl, op_px)
                sl_breached_liq = (exit_px <= liq_px) if side == 1 else (exit_px >= liq_px)
                if sl_breached_liq:
                    leg_gross = side * (liq_px - pos["entry"]) / pos["entry"]
                    pos["gross_ret"] += rem_frac * leg_gross
                    pos["realized_ret"] -= rem_frac * (1.0 / pos["leverage_used"])
                    pos["exit_px_w"] += rem_frac * liq_px
                    pos["liquidated"] = True
                    pos["exit_reason"] = "Isolated Liquidation"
                    pos["exit_ts"] = ct
                    pos["exit_idx"] = i
                    pos["rem_frac"] = 0.0
                    liquidations += 1
                else:
                    leg_gross = side * (exit_px - pos["entry"]) / pos["entry"]
                    pos["gross_ret"] += rem_frac * leg_gross
                    pos["realized_ret"] += rem_frac * (leg_gross - rt_exec_cost)
                    pos["exit_px_w"] += rem_frac * exit_px
                    pos["exit_reason"] = "Runner BE SL Hit" if pos["scaled_out"] else "Initial 4H Swing SL"
                    pos["exit_ts"] = ct
                    pos["exit_idx"] = i
                    pos["rem_frac"] = 0.0
            else:
                cl_1h_now = float(f["cl_1h"][i])
                # 1C-2 (v47): 45m-1h S/R Break-or-Bail Watchdog on 1st 1H bar when entered near PDH/PDL
                if eff_sr_bail and (not pos.get("sr_checked", False)) and (ct - pos["entry_ts"]) <= 3600_000 and float(pos.get("near_sr_lvl", 0.0) or 0.0) > 0:
                    pos["sr_checked"] = True
                    _sr_l = float(pos["near_sr_lvl"])
                    _broke_sr = (cl_1h_now > _sr_l * 1.0015) if side == 1 else (cl_1h_now < _sr_l * 0.9985)
                    _rej_sr = (not _broke_sr) and (
                        (cl_1h_now < op_px and cl_1h_now < pos["entry"] * 0.998)
                        if side == 1
                        else (cl_1h_now > op_px and cl_1h_now > pos["entry"] * 1.002)
                    )
                    if _rej_sr:
                        leg_gross = side * (cl_1h_now - pos["entry"]) / pos["entry"]
                        pos["gross_ret"] += rem_frac * leg_gross
                        pos["realized_ret"] += rem_frac * (leg_gross - rt_exec_cost)
                        pos["exit_px_w"] += rem_frac * cl_1h_now
                        pos["rem_frac"] = 0.0
                        pos["exit_reason"] = "45m-1h Major S/R Rejection Bail"
                        pos["exit_ts"] = ct
                        pos["exit_idx"] = i
                    elif _broke_sr:
                        _be_sr = pos["entry"] * (1.0 + side * 0.0025)
                        if (side == 1 and _be_sr > pos["sl"] and _be_sr < cl_1h_now) or (
                            side == -1 and _be_sr < pos["sl"] and _be_sr > cl_1h_now
                        ):
                            pos["sl"] = _be_sr
                            pos["runner_be_price"] = _be_sr

                # 1C-3 (v47/v49 REC B): Pre-Scale Tier-0 (+0.50R -> -0.55R), Tier-1 (+0.85R -> -0.40R) & +1.25R Fee-Protected BE Lock
                if pos["rem_frac"] > 1e-9 and eff_pre_rev_guard and (not pos["scaled_out"]):
                    _r1_d = abs(pos["orig_entry"] - pos["init_sl"])
                    _fav_h = (hi_px - pos["orig_entry"]) if side == 1 else (pos["orig_entry"] - lo_px)
                    if _r1_d > 0 and eff_pre_be_r > 0 and _fav_h >= eff_pre_be_r * _r1_d:
                        _be14 = pos["entry"] * (1.0 + side * 0.0028)
                        if (side == 1 and _be14 > pos["sl"] and _be14 < cl_1h_now) or (
                            side == -1 and _be14 < pos["sl"] and _be14 > cl_1h_now
                        ):
                            pos["sl"] = _be14
                            pos["runner_be_price"] = _be14
                    elif _r1_d > 0 and _fav_h >= 0.85 * _r1_d:
                        _half_r_sl = pos["orig_entry"] - side * 0.40 * _r1_d
                        if (side == 1 and _half_r_sl > pos["sl"] and _half_r_sl < cl_1h_now) or (
                            side == -1 and _half_r_sl < pos["sl"] and _half_r_sl > cl_1h_now
                        ):
                            pos["sl"] = _half_r_sl
                    elif _r1_d > 0 and eff_tier0_r > 0 and _fav_h >= eff_tier0_r * _r1_d:
                        _t0_r_sl = pos["orig_entry"] - side * eff_tier0_sl_r * _r1_d
                        if (side == 1 and _t0_r_sl > pos["sl"] and _t0_r_sl < cl_1h_now) or (
                            side == -1 and _t0_r_sl < pos["sl"] and _t0_r_sl > cl_1h_now
                        ):
                            pos["sl"] = _t0_r_sl

                # 1D. Step 4A: 4H 50% Scale-Out on post-entry 4H Supertrend(10,3.0) flip OR 2x 4H close across 4H 50 EMA
                if pos["rem_frac"] > 1e-9 and new_4h and (not pos["scaled_out"]) and exit_mode in ("split_4h_1d", "split_4h_1d_be", "pure_4h"):
                    if "st_dir_4h" in f and fi < len(f["st_dir_4h"]) and int(f["st_dir_4h"][fi]) == side:
                        pos["st_aligned"] = True
                    if fi >= 1 and int(f["ts_4h"][fi - 1]) >= pos["entry_ts"] - 14400_000:
                        if eff_scale_mode == "supertrend_4h" and "st_dir_4h" in f and fi < len(f["st_dir_4h"]):
                            scale_hit_4h = bool(pos.get("st_aligned", False) and int(f["st_dir_4h"][fi]) == -side)
                            pure4_lbl = "4H Supertrend(10,3) Flip Exit (100%)"
                        else:
                            scale_hit_4h = (
                                (f["cl_4h"][fi] < f["e50_4h"][fi] and f["cl_4h"][fi - 1] < f["e50_4h"][fi - 1])
                                if side == 1
                                else (f["cl_4h"][fi] > f["e50_4h"][fi] and f["cl_4h"][fi - 1] > f["e50_4h"][fi - 1])
                            )
                            pure4_lbl = "4H 2-Close 50 EMA Exit (100%)"
                        cur_in_prof = (side * (f["cl_1h"][i] - pos["entry"]) > 0)
                        if scale_hit_4h and (not scale_out_profit_only or cur_in_prof):
                            exit_px = float(f["cl_1h"][i])
                            leg_gross = side * (exit_px - pos["entry"]) / pos["entry"]
                            close_frac = 1.0 if exit_mode == "pure_4h" else 0.5
                            pos["gross_ret"] += close_frac * leg_gross
                            pos["realized_ret"] += close_frac * (leg_gross - rt_exec_cost)
                            pos["exit_px_w"] += close_frac * exit_px
                            pos["rem_frac"] -= close_frac
                            pos["scaled_out"] = True
                            pos["tp1_hit_px"] = exit_px
                            if exit_mode == "pure_4h":
                                pos["exit_reason"] = pure4_lbl
                                pos["exit_ts"] = ct
                                pos["exit_idx"] = i
                            elif exit_mode == "split_4h_1d_be":
                                # v2 Runner BE offset: max(+0.25%, rt_exec_cost + accrued_funding + 0.05%)
                                be_off = _strategies.mtf_runner_be_offset_frac(
                                    rt_cost_frac=rt_exec_cost,
                                    accrued_funding_frac=pos["accrued_fund_per_unit"],
                                )
                                be_sl = pos["entry"] * (1.0 + side * be_off)
                                if (side == 1 and be_sl > pos["sl"] and be_sl < exit_px) or (
                                    side == -1 and be_sl < pos["sl"] and be_sl > exit_px
                                ):
                                    pos["sl"] = be_sl
                                    pos["runner_be_price"] = be_sl

                # 1D-2 (v47): Post-Scale-Out Structural Reload (only when natural 4H Swing SL > new blended avg entry + fees)
                if (
                    eff_struct_reload
                    and pos["rem_frac"] > 1e-9
                    and pos["scaled_out"]
                    and (not pos.get("reloaded", False))
                    and i >= 1
                ):
                    _e50_4r, _atr_4r = float(f["e50_4h"][fi]), float(f["atr_4h"][fi])
                    _e1c_r, _e1p_r = float(f["e50_1h"][i]), float(f["e50_1h"][i - 1])
                    _cl1_r = float(f["cl_1h"][i])
                    _ok1_r = (
                        ((f["cl_1h"][i - 1] <= _e1p_r or f["lo_1h"][i] <= _e1c_r) and _cl1_r > _e1c_r and _cl1_r > op_px)
                        if side == 1
                        else ((f["cl_1h"][i - 1] >= _e1p_r or f["hi_1h"][i] >= _e1c_r) and _cl1_r < _e1c_r and _cl1_r < op_px)
                    )
                    _r1_orig = abs(pos["orig_entry"] - pos["init_sl"])
                    _rl_trend_ok = (
                        (int(f["bias_1d"][di]) == side)
                        if (not pos.get("counter_1d", False))
                        else (
                            (f["e50_1h"][i] > f["e200_1h"][i] and f["s5_e50_1h"][i] > 0)
                            if side == 1
                            else (f["e50_1h"][i] < f["e200_1h"][i] and f["s5_e50_1h"][i] < 0)
                        )
                    )
                    if (
                        _rl_trend_ok
                        and _ok1_r
                        and _atr_4r > 0
                        and abs(_cl1_r - _e50_4r) <= 1.0 * _atr_4r
                        and (side * (_cl1_r - pos["orig_entry"])) > 1.0 * _r1_orig
                    ):
                        _cur_open_n = pos["notional_inr"] * pos["rem_frac"]
                        _avail_r = max(0.0, eq - sum(x["margin_inr"] * x["rem_frac"] for x in open_pos.values()))
                        _add_n = min(_cur_open_n, _avail_r * 0.50 * pos["leverage_used"])
                        if _add_n >= 2448.0:
                            _q1_r = _cur_open_n / pos["entry"]
                            _q2_r = _add_n / _cl1_r
                            _new_avg_r = (_q1_r * pos["entry"] + _q2_r * _cl1_r) / (_q1_r + _q2_r)
                            _sw_sr = max(0, fi - sl_sw + 1)
                            _struct_sl_r = (
                                (float(np.min(f["lo_4h"][_sw_sr:fi + 1])) - 0.35 * _atr_4r)
                                if side == 1
                                else (float(np.max(f["hi_4h"][_sw_sr:fi + 1])) + 0.35 * _atr_4r)
                            )
                            _safe_be_r = _new_avg_r * (1.0 + side * 0.0025)
                            _valid_rl_sl = (
                                (_struct_sl_r >= _safe_be_r and (_cl1_r - _struct_sl_r) / _cl1_r >= 0.008)
                                if side == 1
                                else (_struct_sl_r <= _safe_be_r and (_struct_sl_r - _cl1_r) / _cl1_r >= 0.008)
                            )
                            if _valid_rl_sl:
                                _add_frac = _add_n / max(pos["notional_inr"], 1e-9)
                                pos["entry"] = _new_avg_r
                                pos["rem_frac"] += _add_frac
                                pos["sl"] = _struct_sl_r
                                pos["runner_be_price"] = _struct_sl_r
                                pos["reloaded"] = True

                # 1E. Step 4B: Runner Exit — Counter-1D trails 2x 4H 50 EMA until 1D aligns, then upgrades to 1D 50 EMA!
                if pos["rem_frac"] > 1e-9:
                    if pos.get("counter_1d", False):
                        if (side == 1 and f["cl_1d"][di] > f["e50_1d"][di]) or (side == -1 and f["cl_1d"][di] < f["e50_1d"][di]):
                            pos["counter_1d"] = False
                        elif new_4h and fi >= 1 and int(f["ts_4h"][fi - 1]) >= pos["entry_ts"]:
                            cross_4h_c1d = (
                                (f["cl_4h"][fi] < f["e50_4h"][fi] and f["cl_4h"][fi - 1] < f["e50_4h"][fi - 1])
                                if side == 1
                                else (f["cl_4h"][fi] > f["e50_4h"][fi] and f["cl_4h"][fi - 1] > f["e50_4h"][fi - 1])
                            )
                            if cross_4h_c1d:
                                exit_px = float(f["cl_1h"][i])
                                leg_gross = side * (exit_px - pos["entry"]) / pos["entry"]
                                pos["gross_ret"] += pos["rem_frac"] * leg_gross
                                pos["realized_ret"] += pos["rem_frac"] * (leg_gross - rt_exec_cost)
                                pos["exit_px_w"] += pos["rem_frac"] * exit_px
                                pos["rem_frac"] = 0.0
                                pos["exit_reason"] = "Counter-1D 2x4H 50EMA Runner Exit"
                                pos["exit_ts"] = ct
                                pos["exit_idx"] = i
                    if pos["rem_frac"] > 1e-9 and (not pos.get("counter_1d", False)) and new_1d:
                        daily_cross = (f["cl_1d"][di] < f["e50_1d"][di]) if side == 1 else (f["cl_1d"][di] > f["e50_1d"][di])
                        if daily_cross:
                            exit_px = float(f["cl_1h"][i])
                            leg_gross = side * (exit_px - pos["entry"]) / pos["entry"]
                            pos["gross_ret"] += pos["rem_frac"] * leg_gross
                            pos["realized_ret"] += pos["rem_frac"] * (leg_gross - rt_exec_cost)
                            pos["exit_px_w"] += pos["rem_frac"] * exit_px
                            pos["rem_frac"] = 0.0
                            pos["exit_reason"] = (
                                "Split: 50% 4H + 50% 1D 50 EMA Exit" if pos["scaled_out"] else "1D 50 EMA Close Exit (100%)"
                            )
                            pos["exit_ts"] = ct
                            pos["exit_idx"] = i

            if pos["rem_frac"] <= 1e-9:
                _finalize_trade(p, pos)
                last_exit_i[p] = i
                del open_pos[p]

        if eq < 600.0:
            break

        # 2. Evaluate new entries on flat coins (sorted by causal Live 24h Volatility Score for 100% Live/Daemon parity!)
        ordered_pairs_ct = valid_pairs
        if len(valid_pairs) > 1 and eff_entry_engine == "b1_1h200_e50slope":
            def _pair_vol_key(psym: str) -> float:
                _fp = loaded_frames[psym]
                _ip = _fp["idx_by_close_ts"].get(ct)
                if _ip is None or "live_vol_score" not in _fp:
                    return -1.0
                return float(_fp["live_vol_score"][_ip])
            ordered_pairs_ct = sorted(valid_pairs, key=_pair_vol_key, reverse=True)

        _min_i_req = 205 if eff_entry_engine == "b1_1h200_e50slope" else 60
        for p in ordered_pairs_ct:
            if p in open_pos:
                continue
            f = loaded_frames[p]
            i = f["idx_by_close_ts"].get(ct)
            if i is None or i < _min_i_req:
                continue
            if i - last_exit_i.get(p, -10) < 2:
                continue
            di = int(f["d_ptr"][i])
            fi = int(f["f_ptr"][i])
            if di < 55 or fi < 55:
                continue

            entry_px = float(f["cl_1h"][i])
            e50_4 = float(f["e50_4h"][fi])
            atr_4 = float(f["atr_4h"][fi])
            if atr_4 <= 0 or e50_4 <= 0:
                continue

            counter_1d = False
            if eff_entry_engine == "b1_1h200_e50slope":
                e50_1c = float(f["e50_1h"][i])
                e200_1c = float(f["e200_1h"][i])
                e200_1p = float(f["e200_1h"][i - 1])
                atr_1c = float(f["atr_1h"][i])
                adx_1c = float(f["adx_1h"][i])
                s5_1c = float(f["s5_e50_1h"][i])
                if atr_1c <= 0 or adx_1c < eff_1h_adx_min:
                    continue
                if e50_1c > e200_1c and s5_1c > eff_1h_slope_min:
                    side = 1
                elif e50_1c < e200_1c and s5_1c < -eff_1h_slope_min:
                    side = -1
                else:
                    continue
                touched_200 = False
                for k in range(max(0, i - 2), i + 1):
                    ek2, ak1 = float(f["e200_1h"][k]), float(f["atr_1h"][k])
                    if side == 1 and f["lo_1h"][k] <= ek2 + eff_1h_touch_atr * ak1 and f["hi_1h"][k] >= ek2 - 1.50 * ak1:
                        touched_200 = True
                        break
                    if side == -1 and f["hi_1h"][k] >= ek2 - eff_1h_touch_atr * ak1 and f["lo_1h"][k] <= ek2 + 1.50 * ak1:
                        touched_200 = True
                        break
                if not touched_200:
                    continue
                ext_200 = side * (entry_px - e200_1c) / atr_1c
                if ext_200 < 0.0 or ext_200 > eff_1h_max_ext_atr:
                    continue
                if side == 1:
                    ok_1h = (f["cl_1h"][i - 1] <= e200_1p + eff_1h_reclaim_atr * atr_1c or f["lo_1h"][i] <= e200_1c + eff_1h_reclaim_atr * atr_1c) and (entry_px > e200_1c) and (entry_px > f["op_1h"][i])
                else:
                    ok_1h = (f["cl_1h"][i - 1] >= e200_1p - eff_1h_reclaim_atr * atr_1c or f["hi_1h"][i] >= e200_1c - eff_1h_reclaim_atr * atr_1c) and (entry_px < e200_1c) and (entry_px < f["op_1h"][i])
                if not ok_1h:
                    continue
                b1d_now = int(f["bias_1d"][di])
                counter_1d = (b1d_now != side)
                if (not counter_1d) and eff_ext_cap > 0 and "ext_1d_atr" in f and di < len(f["ext_1d_atr"]):
                    _ext_1d_v = float(f["ext_1d_atr"][di])
                    if (side == 1 and _ext_1d_v > eff_ext_cap) or (side == -1 and _ext_1d_v < -eff_ext_cap):
                        blocked_rule_a += 1
                        continue
                if eff_cd_days > 0 and ct < cd_until_ms.get((p, int(side)), 0):
                    blocked_rule_b += 1
                    continue
            else:
                # Classic v49 Step 1: Daily 1D Macro Bias & Chop Filter (strictly completed 1D candles)
                side = int(f["bias_1d"][di])
                if side == 0:
                    continue

                # Step 1B (v42/v46 Rule A): Veto late entries overextended > eff_ext_cap * 1D ATR14 past 1D 50 EMA
                if eff_ext_cap > 0 and "ext_1d_atr" in f and di < len(f["ext_1d_atr"]):
                    _ext_1d_v = float(f["ext_1d_atr"][di])
                    if (side == 1 and _ext_1d_v > eff_ext_cap) or (side == -1 and _ext_1d_v < -eff_ext_cap):
                        blocked_rule_a += 1
                        continue

                # Step 1C (v42/v46 Rule B): Same-direction 2-SL cooldown check
                if eff_cd_days > 0 and ct < cd_until_ms.get((p, int(side)), 0):
                    blocked_rule_b += 1
                    continue

                # Step 2: 4H 50 EMA Pullback Zone & Anti-Chase Filter (strictly completed 4H candles)
                zone_touched = False
                for k in range(max(0, fi - zone_lb + 1), fi + 1):
                    ek = float(f["e50_4h"][k])
                    ak = float(f["atr_4h"][k])
                    if side == 1:
                        if f["lo_4h"][k] <= ek + zone_atr * ak and f["hi_4h"][k] >= ek - 1.5 * ak:
                            zone_touched = True
                            break
                    else:
                        if f["hi_4h"][k] >= ek - zone_atr * ak and f["lo_4h"][k] <= ek + 1.5 * ak:
                            zone_touched = True
                            break
                if not zone_touched:
                    continue

                ext_atr = side * (entry_px - e50_4) / atr_4
                if ext_atr > max_ext or ext_atr < -1.5:
                    continue

                # Step 3: 1H Sniper Precision Trigger
                e1_cur = float(f["e50_1h"][i])
                e1_prv = float(f["e50_1h"][i - 1])
                if side == 1:
                    ok_1h = (f["cl_1h"][i - 1] <= e1_prv or f["lo_1h"][i] <= e1_cur) and (entry_px > e1_cur) and (entry_px > f["op_1h"][i])
                else:
                    ok_1h = (f["cl_1h"][i - 1] >= e1_prv or f["hi_1h"][i] >= e1_cur) and (entry_px < e1_cur) and (entry_px < f["op_1h"][i])
                if not ok_1h:
                    continue

            # Step 2B: Tight 4H Structural Swing SL + configurable 4H ATR buffer + v47 Far-SL Tightener
            sw_s = max(0, fi - sl_sw + 1)
            if side == 1:
                sw_4h = float(np.min(f["lo_4h"][sw_s:fi + 1]))
                rec_1h = float(np.min(f["lo_1h"][max(0, i - 3):i + 1]))
                init_sl = min(sw_4h, rec_1h) - eff_sl_buf * atr_4
                sl_dist = (entry_px - init_sl) / entry_px
                if eff_max_sl_cap_pct > 0 and sl_dist > eff_max_sl_cap_pct / 100.0:
                    sl_dist = eff_max_sl_cap_pct / 100.0
                    init_sl = entry_px * (1.0 - sl_dist)
            else:
                sw_4h = float(np.max(f["hi_4h"][sw_s:fi + 1]))
                rec_1h = float(np.max(f["hi_1h"][max(0, i - 3):i + 1]))
                init_sl = max(sw_4h, rec_1h) + eff_sl_buf * atr_4
                sl_dist = (init_sl - entry_px) / entry_px
                if eff_max_sl_cap_pct > 0 and sl_dist > eff_max_sl_cap_pct / 100.0:
                    sl_dist = eff_max_sl_cap_pct / 100.0
                    init_sl = entry_px * (1.0 + sl_dist)
            if init_sl <= 0 or sl_dist < min_sl_frac or sl_dist > max_sl_frac:
                blocked_liq_guard += 1
                continue

            # v2/v50 Dynamic Leverage Cap & Liquidation Distance Gate (sl_dist <= 0.50 * est_liq_dist)
            _sim_lev_cap = eff_mtf_max_lev if eff_slot_margin_pct > 0 else min(5, max_lev_cap)
            if use_dynamic_leverage:
                trade_lev, est_liq_pct = _strategies.mtf_dynamic_leverage(sl_dist * 100.0, max_leverage=_sim_lev_cap)
            else:
                trade_lev = max_lev_cap
                est_liq_pct = max(0.0, ((1.0 / trade_lev) - maint_buf) * 100.0)
                if (sl_dist * 100.0) > 0.50 * est_liq_pct:
                    trade_lev = 0
            if trade_lev <= 0:
                blocked_liq_guard += 1
                continue

            if len(open_pos) >= max_slots:
                blocked_slot += 1
                continue

            if eff_same_dir_cap > 0:
                same_dir_open = sum(1 for x in open_pos.values() if x["side"] == side)
                if same_dir_open >= eff_same_dir_cap:
                    blocked_same_dir += 1
                    continue

            locked_m = sum(x["margin_inr"] * x["rem_frac"] for x in open_pos.values())
            avail_m = max(0.0, eq - locked_m)
            if eff_slot_margin_pct > 0 and use_dynamic_leverage:
                margin_v, notional, trade_lev = _strategies.compute_reverse_leverage_slot_sizing(
                    wallet_inr=eq,
                    avail_inr=avail_m,
                    sl_dist_frac=sl_dist,
                    rt_cost_frac=rt_exec_cost,
                    risk_pct=eff_risk_pct,
                    slot_margin_pct=eff_slot_margin_pct,
                    max_lev=min(eff_mtf_max_lev, trade_lev),
                )
                est_liq_pct = max(0.0, ((1.0 / trade_lev) - maint_buf) * 100.0)
            else:
                risk_amt = eq * (eff_risk_pct / 100.0)
                notional = risk_amt / (sl_dist + rt_exec_cost)
                margin_v = min(notional / trade_lev, avail_m * 0.98)
                notional = margin_v * trade_lev
            if notional < 2448.0:
                blocked_margin += 1
                continue

            _near_sr_bt = 0.0
            if "hi_1d" in f and "lo_1d" in f and di < len(f["hi_1d"]):
                _pdh_b, _pdl_b = float(f["hi_1d"][di]), float(f["lo_1d"][di])
                if side == -1 and _pdl_b > 0 and -0.002 <= ((entry_px - _pdl_b) / entry_px) <= 0.008:
                    _near_sr_bt = _pdl_b
                elif side == 1 and _pdh_b > 0 and -0.002 <= ((_pdh_b - entry_px) / entry_px) <= 0.008:
                    _near_sr_bt = _pdh_b

            open_pos[p] = {
                "side": side,
                "counter_1d": counter_1d,
                "entry": entry_px,
                "orig_entry": entry_px,
                "near_sr_lvl": _near_sr_bt,
                "sr_checked": False,
                "reloaded": False,
                "entry_ts": ct,
                "entry_idx": i,
                "sl": init_sl,
                "init_sl": init_sl,
                "runner_be_price": 0.0,
                "sl_dist": sl_dist,
                "leverage_used": trade_lev,
                "est_liq_dist_pct": est_liq_pct,
                "tp1_ref": entry_px + side * 2.0 * abs(entry_px - init_sl),
                "tp2_far": max(1e-8, entry_px * (1.0 + side * far_tp_frac)),
                "margin_inr": margin_v,
                "notional_inr": notional,
                "rem_frac": 1.0,
                "scaled_out": False,
                "st_aligned": bool("st_dir_4h" in f and fi < len(f["st_dir_4h"]) and int(f["st_dir_4h"][fi]) == side),
                "liquidated": False,
                "funding_ticks": 0,
                "funding_ret": 0.0,
                "accrued_fund_per_unit": 0.0,
                "gross_ret": 0.0,
                "realized_ret": 0.0,
                "exit_px_w": 0.0,
                "exit_reason": "",
                "exit_ts": 0,
                "exit_idx": i,
            }

    # Mark-to-market any open runners still riding a multi-week trend at the end of the backtest window
    for p in list(open_pos.keys()):
        f = loaded_frames[p]
        pos = open_pos[p]
        side = pos["side"]
        last_i = len(f["cl_1h"]) - 1
        exit_px = float(f["cl_1h"][last_i])
        exit_ts = int(f["close_ts_1h"][last_i])
        rem_frac = pos["rem_frac"]
        if funding_8h > 0.0:
            n_ticks = int(max(0, exit_ts - pos["entry_ts"]) // (8 * 3600_000))
            if n_ticks > pos["funding_ticks"]:
                d_ticks = n_ticks - pos["funding_ticks"]
                pos["funding_ticks"] = n_ticks
                pos["funding_ret"] += rem_frac * d_ticks * funding_8h
                pos["accrued_fund_per_unit"] += d_ticks * funding_8h
        leg_gross = side * (exit_px - pos["entry"]) / pos["entry"]
        pos["gross_ret"] += rem_frac * leg_gross
        pos["realized_ret"] += rem_frac * (leg_gross - rt_exec_cost)
        pos["exit_px_w"] += rem_frac * exit_px
        pos["exit_reason"] = "End of Window (MTM)"
        pos["exit_ts"] = exit_ts
        pos["exit_idx"] = last_i
        pos["rem_frac"] = 0.0
        _finalize_trade(p, pos)

    return {
        "trades": trades,
        "ending_wallet_inr": round(eq, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "equity_curve": equity_curve,
        "blocked_slot": blocked_slot,
        "blocked_margin": blocked_margin,
        "blocked_same_dir": blocked_same_dir,
        "blocked_liq_guard": blocked_liq_guard,
        "liquidations": liquidations,
        "cost_mode": cm_key,
        "sl_atr_buf": eff_sl_buf,
    }


def _mtf_extra_metrics(trades: list[dict], wallet_roi_pct: float, max_dd_pct: float, duration_days: int) -> dict:
    """Computes v2 realism telemetry: fees, funding, avg hold days, avg SL dist, leverage split, and Calmar ratio."""
    tot = len(trades)
    total_exch_fees = round(sum(float(t.get("exchange_fees_inr", 0.0) or 0.0) for t in trades), 2)
    total_slip = round(sum(float(t.get("slippage_inr", 0.0) or 0.0) for t in trades), 2)
    total_fees = round(sum(float(t.get("fees_inr", 0.0) or 0.0) for t in trades), 2)
    total_funding = round(sum(float(t.get("funding_inr", 0.0) or 0.0) for t in trades), 2)
    avg_hold_days = round(sum(float(t.get("hold_days", 0.0) or 0.0) for t in trades) / tot, 2) if tot else 0.0
    avg_sl_pct = round(sum(float(t.get("sl_dist_pct", 0.0) or 0.0) for t in trades) / tot, 2) if tot else 0.0
    lev_5x_pct = round(sum(1 for t in trades if int(t.get("leverage_used", 0)) >= 5) / tot * 100.0, 1) if tot else 0.0
    lev_3x_pct = round(sum(1 for t in trades if int(t.get("leverage_used", 0)) == 3) / tot * 100.0, 1) if tot else 0.0
    lev_2x_pct = round(sum(1 for t in trades if int(t.get("leverage_used", 0)) <= 2) / tot * 100.0, 1) if tot else 0.0
    years = max(1.0 / 365.0, float(duration_days or 365) / 365.0)
    mult = max(0.0, 1.0 + (wallet_roi_pct / 100.0))
    ann_roi_pct = round(((mult ** (1.0 / years)) - 1.0) * 100.0, 2) if mult > 0 else -100.0
    calmar = round(ann_roi_pct / max_dd_pct, 2) if max_dd_pct > 0 else (99.0 if ann_roi_pct > 0 else 0.0)
    return {
        "total_exchange_fees_inr": total_exch_fees,
        "total_slippage_inr": total_slip,
        "total_fees_paid_inr": total_fees,
        "total_funding_paid_inr": total_funding,
        "avg_hold_days": avg_hold_days,
        "avg_sl_dist_pct": avg_sl_pct,
        "lev_5x_pct": lev_5x_pct,
        "lev_3x_pct": lev_3x_pct,
        "lev_2x_pct": lev_2x_pct,
        "annualized_roi_pct": ann_roi_pct,
        "calmar_ratio": calmar,
    }


def run_mtf_ema50_single_coin_backtest(
    pair: str = "B-ETH_USDT",
    duration_days: int = 365,
    margin_inr: float = 30000.0,
    leverage: int = 5,
    usd_inr: float = None,
    wallet_inr: float = None,
    progress_callback=None,
    strategy_id: str = "mtf_ema50_1d_4h_1h",
    cost_mode: str | None = None,
    sl_atr_buf: float | None = None,
    use_dynamic_leverage: bool = True,
) -> dict:
    """Zero-lookahead single-coin backtest for `mtf_ema50_1d_4h_1h` (v2 Realism + Dynamic Leverage + Zero-Liq Audit)."""
    import strategies as _strategies
    strat = _strategies.get_strategy(strategy_id)
    tuning = _strategies.get_strategy_tuning()
    u_inr = float(usd_inr or get_coindcx_live_usdt_inr_rate())
    eff_wallet = float(wallet_inr) if (wallet_inr and wallet_inr > 0) else float(margin_inr or DEFAULT_WALLET_INR)

    adx_min = float(tuning.get("mtf_adx_min", 18.0))
    exit_mode = str(tuning.get("mtf_exit_mode") or "split_4h_1d_be")
    profit_only = bool(tuning.get("mtf_scale_out_profit_only", False))
    risk_pct = float(tuning.get("mtf_risk_pct", 3.0))
    eff_cost_mode = str(cost_mode or tuning.get("mtf_cost_mode") or "realism").strip().lower()
    eff_sl_buf = float(tuning.get("mtf_sl_atr_buf", getattr(_strategies, "MTF_SL_ATR_BUF", 0.25))) if sl_atr_buf is None else float(sl_atr_buf)

    frame = _load_mtf_coin_frames(pair, duration_days=duration_days, adx_min=adx_min, progress_callback=progress_callback)
    if not frame:
        return {"error": f"Insufficient 1H/4H/1D historical candle data available for {pair}."}

    sim = _simulate_mtf_sync_portfolio(
        loaded_frames={pair: frame},
        universe=[pair],
        duration_days=duration_days,
        wallet_start=eff_wallet,
        leverage=leverage,
        usd_inr=u_inr,
        max_slots=1,
        adx_min=adx_min,
        exit_mode=exit_mode,
        scale_out_profit_only=profit_only,
        risk_pct=risk_pct,
        cost_mode=eff_cost_mode,
        sl_atr_buf=eff_sl_buf,
        use_dynamic_leverage=use_dynamic_leverage,
    )
    trades = sim["trades"]
    trades_df = pd.DataFrame(trades) if trades else pd.DataFrame()
    tot = len(trades)
    wins = [t for t in trades if t["is_win"]]
    losses = [t for t in trades if not t["is_win"]]
    longs = [t for t in trades if t["direction"] == "LONG"]
    shorts = [t for t in trades if t["direction"] == "SHORT"]
    gp = sum(t["net_pnl_inr"] for t in wins)
    gl = abs(sum(t["net_pnl_inr"] for t in losses))
    net_profit = round(sum(t["net_pnl_inr"] for t in trades), 2)
    pf = round(gp / gl, 2) if gl > 0 else (99.0 if gp > 0 else 0.0)
    wr = round((len(wins) / tot) * 100.0, 1) if tot else 0.0
    wallet_roi = round(((sim["ending_wallet_inr"] - eff_wallet) / eff_wallet) * 100.0, 2) if eff_wallet > 0 else 0.0
    extra = _mtf_extra_metrics(trades, wallet_roi, sim["max_drawdown_pct"], duration_days)

    monthly_rows = []
    session_rows = []
    if not trades_df.empty:
        trades_df["month"] = trades_df["entry_time"].astype(str).str.slice(0, 7)
        for m_k, grp in trades_df.groupby("month"):
            m_tr = len(grp)
            m_w = int((grp["is_win"] == True).sum())
            monthly_rows.append({
                "Month": m_k, "Trades": m_tr, "Wins": m_w,
                "Win Rate": f"{(m_w / m_tr * 100.0):.1f}%",
                "Net Profit (INR)": f"₹{float(grp['net_pnl_inr'].sum()):,.2f}",
            })
        for s_k, grp in trades_df.groupby("session"):
            s_tr = len(grp)
            s_w = int((grp["is_win"] == True).sum())
            session_rows.append({
                "Institutional Session": s_k, "Trades": s_tr, "Wins": s_w,
                "Win Rate": f"{(s_w / s_tr * 100.0):.1f}%",
                "Net Profit (INR)": f"₹{float(grp['net_pnl_inr'].sum()):,.2f}",
            })

    return {
        "strategy_id": strat.id,
        "strategy_name": strat.name,
        "pair": pair,
        "duration_days": duration_days,
        "margin_inr": margin_inr,
        "leverage": leverage,
        "target_mode": f"Split 4H+1D ({exit_mode} | {eff_cost_mode})",
        "cost_mode": eff_cost_mode,
        "sl_atr_buf": eff_sl_buf,
        "liquidations": int(sim["liquidations"]),
        "total_trades": tot,
        "win_count": len(wins),
        "loss_count": len(losses),
        "win_rate_pct": wr,
        "long_trades": len(longs),
        "long_win_rate_pct": round(sum(1 for t in longs if t["is_win"]) / len(longs) * 100.0, 1) if longs else 0.0,
        "short_trades": len(shorts),
        "short_win_rate_pct": round(sum(1 for t in shorts if t["is_win"]) / len(shorts) * 100.0, 1) if shorts else 0.0,
        "net_profit_inr": net_profit,
        "total_roi_pct": wallet_roi,
        "profit_factor": pf,
        "max_drawdown_pct": sim["max_drawdown_pct"],
        "total_gross_profit": round(gp, 2),
        "total_gross_loss": round(gl, 2),
        **extra,
        "avg_win_inr": round(gp / len(wins), 2) if wins else 0.0,
        "avg_loss_inr": round(-gl / len(losses), 2) if losses else 0.0,
        "avg_duration_candles": round(sum(t["duration_candles"] for t in trades) / tot, 1) if tot else 0.0,
        "candle_interval": "1h",
        "starting_wallet_inr": round(eff_wallet, 2),
        "ending_wallet_inr": sim["ending_wallet_inr"],
        "wallet_roi_pct": wallet_roi,
        "trades_df": trades_df,
        "monthly_df": pd.DataFrame(monthly_rows),
        "session_df": pd.DataFrame(session_rows),
        "equity_curve": sim["equity_curve"],
    }


def run_mtf_ema50_portfolio_backtest(
    pairs: list[str] = None,
    duration_days: int = 365,
    margin_inr: float = 30000.0,
    leverage: int = 5,
    usd_inr: float = 85.0,
    strategy_id: str = "mtf_ema50_1d_4h_1h",
    wallet_inr: float = None,
    max_concurrent_trades: int = MAX_CONCURRENT_TRADES,
    daily_loss_stop_pct: float = None,
    strategy_tuning: dict | None = None,
    cost_mode: str | None = None,
    sl_atr_buf: float | None = None,
    max_same_dir_slots: int | None = None,
    use_dynamic_leverage: bool = True,
) -> dict:
    """
    True synchronous hour-by-hour multi-coin portfolio backtest for `mtf_ema50_1d_4h_1h` (v2 Realism Hardened).
    Computes BOTH the true un-blinded synchronous portfolio AND per-coin standalone metrics.
    """
    import strategies as _strategies
    if strategy_tuning is not None:
        with _strategies.strategy_tuning_override(strategy_tuning):
            return run_mtf_ema50_portfolio_backtest(
                pairs=pairs, duration_days=duration_days, margin_inr=margin_inr,
                leverage=leverage, usd_inr=usd_inr, strategy_id=strategy_id,
                wallet_inr=wallet_inr, max_concurrent_trades=max_concurrent_trades,
                daily_loss_stop_pct=daily_loss_stop_pct,
                cost_mode=cost_mode, sl_atr_buf=sl_atr_buf,
                max_same_dir_slots=max_same_dir_slots,
                use_dynamic_leverage=use_dynamic_leverage,
            )

    tuning = _strategies.get_strategy_tuning()
    adx_min = float(tuning.get("mtf_adx_min", 18.0))
    exit_mode = str(tuning.get("mtf_exit_mode") or "split_4h_1d_be")
    profit_only = bool(tuning.get("mtf_scale_out_profit_only", False))
    risk_pct = float(tuning.get("mtf_risk_pct", 3.0))
    eff_cost_mode = str(cost_mode or tuning.get("mtf_cost_mode") or "realism").strip().lower()
    eff_sl_buf = float(tuning.get("mtf_sl_atr_buf", getattr(_strategies, "MTF_SL_ATR_BUF", 0.25))) if sl_atr_buf is None else float(sl_atr_buf)

    eff_wallet = float(wallet_inr) if (wallet_inr and wallet_inr > 0) else (margin_inr / TRADE_ALLOCATION_FRACTION)
    dl_stop_pct = float(_strategies.DAILY_WALLET_LOSS_STOP_PCT) if daily_loss_stop_pct is None else max(0.0, float(daily_loss_stop_pct))
    universe = list(pairs or HIGH_VOL_FUTURES_UNIVERSE)
    max_slots = max(1, int(max_concurrent_trades or MAX_CONCURRENT_TRADES))

    loaded_frames: dict[str, dict] = {}
    for p in universe:
        fr = _load_mtf_coin_frames(p, duration_days=duration_days, adx_min=adx_min)
        if fr:
            loaded_frames[p] = fr

    sim = _simulate_mtf_sync_portfolio(
        loaded_frames=loaded_frames,
        universe=universe,
        duration_days=duration_days,
        wallet_start=eff_wallet,
        leverage=leverage,
        usd_inr=usd_inr,
        max_slots=max_slots,
        adx_min=adx_min,
        exit_mode=exit_mode,
        scale_out_profit_only=profit_only,
        risk_pct=risk_pct,
        cost_mode=eff_cost_mode,
        sl_atr_buf=eff_sl_buf,
        max_same_dir_slots=max_same_dir_slots,
        use_dynamic_leverage=use_dynamic_leverage,
    )

    standalone_rows = []
    for p in universe:
        if p not in loaded_frames:
            standalone_rows.append({
                "pair": p, "Trades": 0, "Wins": 0, "Losses": 0,
                "Win_Rate_%": 0.0, "Net_Profit_INR": 0.0, "ROI_Pct": 0.0, "Profit_Factor": 0.0,
            })
            continue
        if len(universe) == 1:
            st_sim = sim
        else:
            st_sim = _simulate_mtf_sync_portfolio(
                loaded_frames={p: loaded_frames[p]},
                universe=[p],
                duration_days=duration_days,
                wallet_start=eff_wallet,
                leverage=leverage,
                usd_inr=usd_inr,
                max_slots=1,
                adx_min=adx_min,
                exit_mode=exit_mode,
                scale_out_profit_only=profit_only,
                risk_pct=risk_pct,
                cost_mode=eff_cost_mode,
                sl_atr_buf=eff_sl_buf,
                use_dynamic_leverage=use_dynamic_leverage,
            )
        st_tr = st_sim["trades"]
        st_tot = len(st_tr)
        st_w = sum(1 for t in st_tr if t["is_win"])
        st_l = st_tot - st_w
        st_gp = sum(t["net_pnl_inr"] for t in st_tr if t["net_pnl_inr"] > 0)
        st_gl = abs(sum(t["net_pnl_inr"] for t in st_tr if t["net_pnl_inr"] <= 0))
        st_net = round(sum(t["net_pnl_inr"] for t in st_tr), 2)
        standalone_rows.append({
            "pair": p,
            "Trades": st_tot,
            "Wins": st_w,
            "Losses": st_l,
            "Win_Rate_%": round((st_w / st_tot) * 100.0, 1) if st_tot else 0.0,
            "Net_Profit_INR": st_net,
            "ROI_Pct": round((st_net / eff_wallet) * 100.0, 2) if eff_wallet > 0 else 0.0,
            "Profit_Factor": round(st_gp / st_gl, 2) if st_gl > 0 else (99.0 if st_gp > 0 else 0.0),
        })
    standalone_df = pd.DataFrame(standalone_rows)
    if not standalone_df.empty:
        standalone_df = standalone_df.sort_values(by="Net_Profit_INR", ascending=False).reset_index(drop=True)

    wallet_roi_pct = round(((sim["ending_wallet_inr"] - eff_wallet) / eff_wallet) * 100.0, 2) if eff_wallet > 0 else 0.0
    accepted = sim["trades"]
    extra = _mtf_extra_metrics(accepted, wallet_roi_pct, sim["max_drawdown_pct"], duration_days)

    guards_audit = {
        "starting_wallet_inr": round(eff_wallet, 2),
        "ending_wallet_inr": sim["ending_wallet_inr"],
        "wallet_roi_pct": wallet_roi_pct,
        "max_drawdown_pct": sim["max_drawdown_pct"],
        "daily_loss_stop_pct": dl_stop_pct,
        "days_locked_by_sl_threshold": 0,
        "locked_dates": [],
        "blocked_by_sl_threshold": 0,
        "blocked_by_slot_cap": sim["blocked_slot"],
        "blocked_by_dup_pair": 0,
        "blocked_by_ema_cap": 0,
        "blocked_by_free_margin": sim["blocked_margin"],
        "blocked_by_4h_zone_lock": 0,
        "blocked_by_daily_target": 0,
        "days_daily_target_hit": 0,
        "blocked_by_btc_impulse": 0,
        "blocked_by_btc_1h_trend": 0,
        "blocked_by_same_dir": sim["blocked_same_dir"],
        "blocked_by_liq_guard": sim["blocked_liq_guard"],
        "blocked_by_rollover_blackout": 0,
        "blocked_by_min_rr": 0,
        "blocked_by_risk_floor": 0,
        "time_stop_exits": 0,
        "liquidations": int(sim["liquidations"]),
        "use_fixed_risk_sizing": True,
        "fixed_risk_pct": risk_pct,
        "mtf_exit_mode": exit_mode,
        "mtf_adx_min": adx_min,
        "mtf_scale_out_profit_only": profit_only,
        "mtf_cost_mode": eff_cost_mode,
        "mtf_sl_atr_buf": eff_sl_buf,
        "max_same_dir_slots": max_same_dir_slots,
    }

    if not accepted:
        return {
            "total_trades": 0, "win_count": 0, "loss_count": 0, "win_rate_pct": 0.0,
            "net_profit_inr": 0.0, "total_roi_pct": 0.0, "profit_factor": 0.0,
            "total_gross_profit": 0.0, "total_gross_loss": 0.0,
            "liquidations": int(sim["liquidations"]), "cost_mode": eff_cost_mode, "sl_atr_buf": eff_sl_buf,
            **extra,
            "trades_df": pd.DataFrame(), "coin_summary_df": pd.DataFrame(),
            "standalone_summary_df": standalone_df, "strategy_id": strategy_id,
            "strategy_breakdown": {}, "margin_inr": margin_inr, "leverage": leverage,
            "duration_days": duration_days,
            "starting_wallet_inr": round(eff_wallet, 2),
            "ending_wallet_inr": sim["ending_wallet_inr"],
            "wallet_roi_pct": wallet_roi_pct,
            "max_drawdown_pct": sim["max_drawdown_pct"],
            "guards_audit": guards_audit,
            "equity_curve": sim["equity_curve"],
        }

    pdf = pd.DataFrame(accepted)
    wins = pdf[pdf["is_win"] == True]
    losses = pdf[pdf["is_win"] == False]
    tot = len(pdf)
    wr = round(len(wins) / tot * 100.0, 1) if tot else 0.0
    net_pnl = round(float(pdf["net_pnl_inr"].sum()), 2)
    gp = float(wins["net_pnl_inr"].sum()) if not wins.empty else 0.0
    gl = abs(float(losses["net_pnl_inr"].sum())) if not losses.empty else 0.0
    pf = round(gp / gl, 2) if gl > 0 else (99.0 if gp > 0 else 0.0)

    coin_grp = (
        pdf.groupby("pair", as_index=False)
        .agg(
            Trades=("is_win", "count"),
            Wins=("is_win", lambda s: int(s.sum())),
            Net_Profit_INR=("net_pnl_inr", lambda s: round(float(s.sum()), 2)),
            Avg_ROE_Pct=("roe_pct", lambda s: round(float(s.mean()), 2)),
        )
    )
    existing_pairs = set(coin_grp["pair"].tolist()) if not coin_grp.empty else set()
    missing_rows = [
        {"pair": p, "Trades": 0, "Wins": 0, "Net_Profit_INR": 0.0, "Avg_ROE_Pct": 0.0}
        for p in universe if p not in existing_pairs
    ]
    if missing_rows:
        coin_grp = pd.concat([coin_grp, pd.DataFrame(missing_rows)], ignore_index=True)
    coin_grp["Losses"] = (coin_grp["Trades"] - coin_grp["Wins"]).astype(int)
    coin_grp["Win_Rate_%"] = coin_grp.apply(
        lambda r: round((float(r["Wins"]) / float(r["Trades"])) * 100.0, 1) if r["Trades"] > 0 else 0.0,
        axis=1,
    )
    coin_grp["ROI_Pct"] = coin_grp["Net_Profit_INR"].apply(
        lambda x: round((float(x) / eff_wallet) * 100.0, 2) if eff_wallet > 0 else 0.0
    )
    coin_grp = coin_grp.sort_values(by=["Net_Profit_INR", "Trades"], ascending=[False, False]).reset_index(drop=True)
    coin_grp = coin_grp[["pair", "Trades", "Wins", "Losses", "Win_Rate_%", "Net_Profit_INR", "ROI_Pct", "Avg_ROE_Pct"]]

    strategy_breakdown = {
        f"MTF 50 EMA ({exit_mode} | {eff_cost_mode})": {
            "trades": tot, "wins": int(len(wins)), "losses": int(len(losses)),
            "win_rate_pct": wr, "net_pnl_inr": net_pnl,
        }
    }

    return {
        "total_trades": tot,
        "win_count": int(len(wins)),
        "loss_count": int(len(losses)),
        "win_rate_pct": wr,
        "net_profit_inr": net_pnl,
        "total_roi_pct": wallet_roi_pct,
        "profit_factor": pf,
        "total_gross_profit": round(gp, 2),
        "total_gross_loss": round(gl, 2),
        "liquidations": int(sim["liquidations"]),
        "cost_mode": eff_cost_mode,
        "sl_atr_buf": eff_sl_buf,
        **extra,
        "trades_df": pdf,
        "coin_summary_df": coin_grp,
        "standalone_summary_df": standalone_df,
        "strategy_id": strategy_id,
        "strategy_breakdown": strategy_breakdown,
        "margin_inr": margin_inr,
        "leverage": leverage,
        "duration_days": duration_days,
        "starting_wallet_inr": round(eff_wallet, 2),
        "ending_wallet_inr": sim["ending_wallet_inr"],
        "wallet_roi_pct": wallet_roi_pct,
        "max_drawdown_pct": sim["max_drawdown_pct"],
        "guards_audit": guards_audit,
        "equity_curve": sim["equity_curve"],
    }


def run_portfolio_single_slot_backtest(
    pairs: list[str] = None,
    duration_days: int = 30,
    margin_inr: float = 100000.0,
    leverage: int = 10,
    usd_inr: float = 85.0,
    strategy_id: str = "box_theory",
    wallet_inr: float = None,
    exit_mode: str = "smart_hybrid",
    max_concurrent_trades: int = MAX_CONCURRENT_TRADES,
    daily_loss_stop_pct: float = None,
    enforce_free_margin_guard: bool = True,
    use_fixed_risk_sizing: bool = False,
    fixed_risk_pct: float = DEFAULT_FIXED_RISK_PCT,
    box_fixed_risk_pct: float = None,
    enforce_btc_impulse_veto: bool = False,
    enforce_same_dir_guard: bool = False,
    enforce_rollover_blackout: bool = False,
    enforce_box_time_stop: bool = False,
    min_box_tp1_rr: float = 0.0,
    enforce_btc_1h_trend_gate: bool = False,
    enforce_4h_ema_zone_lock: bool = False,
    strategy_tuning: dict | None = None,
    session_target_pct: float = 0.0,
    session_risk_frac: float = 0.0,
    one_trade_per_day: bool = False,
    cost_mode: str | None = None,
    sl_atr_buf: float | None = None,
    max_same_dir_slots: int | None = None,
    use_dynamic_leverage: bool = True,
) -> dict:
    """
    Simulates the exact Daemon v33 Main Live Portfolio Engine across the High-Volatility Futures Universe:
      - Enforces Max Concurrent Portfolio Slots (default 3, 1 per coin) & Max 2 EMA Slots.
      - Uses full v33 Single-Slot Margin by default (optional Arm E / Variant 5 guards remain opt-in).
      - Enforces 05:30 AM IST Daily 5% Loss Stop & <90% Free-Margin Anti-Crumb Guard.
    """
    import strategies as _strategies
    if strategy_tuning is not None:
        with _strategies.strategy_tuning_override(strategy_tuning):
            return run_portfolio_single_slot_backtest(
                pairs=pairs, duration_days=duration_days, margin_inr=margin_inr, leverage=leverage, usd_inr=usd_inr,
                strategy_id=strategy_id, wallet_inr=wallet_inr, exit_mode=exit_mode,
                max_concurrent_trades=max_concurrent_trades, daily_loss_stop_pct=daily_loss_stop_pct,
                enforce_free_margin_guard=enforce_free_margin_guard, use_fixed_risk_sizing=use_fixed_risk_sizing,
                fixed_risk_pct=fixed_risk_pct, box_fixed_risk_pct=box_fixed_risk_pct,
                enforce_btc_impulse_veto=enforce_btc_impulse_veto,
                enforce_same_dir_guard=enforce_same_dir_guard, enforce_rollover_blackout=enforce_rollover_blackout,
                enforce_box_time_stop=enforce_box_time_stop, min_box_tp1_rr=min_box_tp1_rr,
                enforce_btc_1h_trend_gate=enforce_btc_1h_trend_gate, enforce_4h_ema_zone_lock=enforce_4h_ema_zone_lock,
                session_target_pct=session_target_pct, session_risk_frac=session_risk_frac,
                one_trade_per_day=one_trade_per_day,
                cost_mode=cost_mode, sl_atr_buf=sl_atr_buf, max_same_dir_slots=max_same_dir_slots,
                use_dynamic_leverage=use_dynamic_leverage,
            )
    # Same opt-in BTC 1H trend gate as the live daemon (strategy_tuning["btc_1h_trend_gate"])
    enforce_btc_1h_trend_gate = bool(enforce_btc_1h_trend_gate or _strategies.get_strategy_tuning().get("btc_1h_trend_gate"))
    eff_wallet_inr = float(wallet_inr) if (wallet_inr and wallet_inr > 0) else (margin_inr / TRADE_ALLOCATION_FRACTION)
    dl_stop_pct = (
        float(_strategies.DAILY_WALLET_LOSS_STOP_PCT)
        if daily_loss_stop_pct is None
        else max(0.0, float(daily_loss_stop_pct))
    )

    universe = list(pairs or HIGH_VOL_FUTURES_UNIVERSE)
    if str(strategy_id) in getattr(_strategies, "MTF_EMA50_STRATEGIES", ()):
        return run_mtf_ema50_portfolio_backtest(
            pairs=universe,
            duration_days=duration_days,
            margin_inr=margin_inr,
            leverage=leverage,
            usd_inr=usd_inr,
            strategy_id=strategy_id,
            wallet_inr=eff_wallet_inr,
            max_concurrent_trades=max_concurrent_trades,
            daily_loss_stop_pct=daily_loss_stop_pct,
            cost_mode=cost_mode,
            sl_atr_buf=sl_atr_buf,
            max_same_dir_slots=max_same_dir_slots,
            use_dynamic_leverage=use_dynamic_leverage,
        )
    if strategy_id == "box_plus_ema50_200_regime":
        build_historical_regime_map(pairs=universe, duration_days=duration_days)
    ts_bars = int(BOX_TIME_STOP_HOURS * 4) if enforce_box_time_stop else 0
    is_fixed_rr_mode = str(strategy_id) in getattr(_strategies, "FIXED_SL_NO_TRAIL_STRATEGIES", ("box_fixed_rr",))
    eff_box_risk_pct = min(
        BOX_FIXED_MAX_RISK_PCT,
        max(0.5, float(box_fixed_risk_pct if box_fixed_risk_pct is not None else DEFAULT_BOX_FIXED_RISK_PCT)),
    )
    all_candidates = []
    standalone_rows = []
    for rank, p in enumerate(universe):
        if is_fixed_rr_mode:
            _fx_cands, _fx_st = _collect_fixed_rr_portfolio_candidates(
                pair=p, rank=rank, duration_days=duration_days,
                margin_inr=margin_inr, leverage=leverage, usd_inr=usd_inr, strategy_id=strategy_id,
            )
            standalone_rows.append(_fx_st)
            all_candidates.extend(_fx_cands)
            continue
        res = run_strategy_backtest(
            pair=p, duration_days=duration_days, interval="15m",
            margin_inr=margin_inr, leverage=leverage, usd_inr=usd_inr,
            strategy_id=strategy_id, wallet_inr=eff_wallet_inr, exit_mode=exit_mode,
            box_time_stop_bars=ts_bars,
            # The portfolio enforces the wallet-level daily loss stop itself (like the live daemon), so the
            # per-coin simulation must not drop candidates with its own fixed-wallet daily lock.
            apply_daily_loss_lock=False,
        )
        st_tot = int(res.get("total_trades", 0) or 0)
        st_wins = int(res.get("win_count", 0) or 0)
        st_losses = int(res.get("loss_count", 0) or 0)
        st_wr = float(res.get("win_rate_pct", 0.0) or 0.0)
        st_net = round(float(res.get("net_profit_inr", 0.0) or 0.0), 2)
        st_roi = round((st_net / margin_inr) * 100.0, 2) if margin_inr > 0 else 0.0
        st_pf = float(res.get("profit_factor", 0.0) or 0.0)
        standalone_rows.append({
            "pair": p,
            "Trades": st_tot,
            "Wins": st_wins,
            "Losses": st_losses,
            "Win_Rate_%": round(st_wr, 1),
            "Net_Profit_INR": st_net,
            "ROI_Pct": st_roi,
            "Profit_Factor": round(st_pf, 2),
        })
        tdf = res.get("trades_df")
        if tdf is not None and not tdf.empty:
            for _, row in tdf.iterrows():
                d = row.to_dict()
                d["vol_rank"] = rank
                all_candidates.append(d)

    standalone_df = pd.DataFrame(standalone_rows)
    if not standalone_df.empty:
        standalone_df = standalone_df.sort_values(by="Net_Profit_INR", ascending=False).reset_index(drop=True)

    empty_guards = {
        "starting_wallet_inr": round(eff_wallet_inr, 2),
        "ending_wallet_inr": round(eff_wallet_inr, 2),
        "wallet_roi_pct": 0.0,
        "max_drawdown_pct": 0.0,
        "daily_loss_stop_pct": dl_stop_pct,
        "days_locked_by_sl_threshold": 0,
        "locked_dates": [],
        "days_locked_by_tp_target": 0,
        "tp_locked_dates": [],
        "blocked_by_sl_threshold": 0,
        "blocked_by_tp_target": 0,
        "blocked_by_slot_cap": 0,
        "blocked_by_dup_pair": 0,
        "blocked_by_ema_cap": 0,
        "blocked_by_free_margin": 0,
        "blocked_by_4h_zone_lock": 0,
        "blocked_by_btc_impulse": 0,
        "blocked_by_btc_1h_trend": 0,
        "blocked_by_same_dir": 0,
        "blocked_by_rollover_blackout": 0,
        "blocked_by_min_rr": 0,
        "blocked_by_risk_floor": 0,
        "blocked_by_daily_target": 0,
        "days_daily_target_hit": 0,
        "time_stop_exits": 0,
        "use_fixed_risk_sizing": bool(use_fixed_risk_sizing or is_fixed_rr_mode),
        "fixed_risk_pct": float(eff_box_risk_pct if is_fixed_rr_mode else fixed_risk_pct),
        "box_fixed_risk_pct": float(eff_box_risk_pct),
    }
    if not all_candidates:
        return {
            "total_trades": 0, "win_count": 0, "loss_count": 0, "win_rate_pct": 0.0,
            "net_profit_inr": 0.0, "total_roi_pct": 0.0, "profit_factor": 0.0,
            "total_fees_paid_inr": 0.0, "trades_df": pd.DataFrame(),
            "coin_summary_df": pd.DataFrame(), "standalone_summary_df": standalone_df,
            "strategy_id": strategy_id, "strategy_breakdown": {},
            "starting_wallet_inr": round(eff_wallet_inr, 2),
            "ending_wallet_inr": round(eff_wallet_inr, 2),
            "wallet_roi_pct": 0.0,
            "max_drawdown_pct": 0.0,
            "guards_audit": empty_guards,
            "equity_curve": [],
        }

    df_all = pd.DataFrame(all_candidates).sort_values(by=["entry_time", "vol_rank"]).reset_index(drop=True)
    accepted = []
    active_open_trades = []
    max_slots = 1 if is_fixed_rr_mode else max(1, int(max_concurrent_trades or MAX_CONCURRENT_TRADES))
    day_counts = {}
    day_pnl = {}
    day_start_wallet: dict[str, float] = {}
    locked_days = set()
    target_days: set = set()
    blocked_target = 0
    sess_target = max(0.0, float(session_target_pct or 0.0))
    _one_per_day = bool(one_trade_per_day) or str(strategy_id) == getattr(_strategies, "ROUTER_MODE_ID", "weekly_auto_router")
    _pct_day_stops = sess_target > 0  # Daily Session: stop at -loss% / +target% of day-start wallet, unlimited trades
    sess_risk = min(1.0, max(0.0, float(session_risk_frac or 0.0)))

    current_wallet_inr = float(eff_wallet_inr)
    peak_wallet_inr = float(eff_wallet_inr)
    max_drawdown_pct = 0.0
    equity_curve: list[dict] = []

    blocked_sl = 0
    blocked_tp = 0
    blocked_slot = 0
    blocked_dup = 0
    blocked_ema = 0
    blocked_margin = 0
    blocked_zone = 0
    blocked_btc = 0
    blocked_same_dir = 0
    blocked_rollover = 0
    blocked_min_rr = 0
    blocked_risk_floor = 0

    # Causal BTC 15m impulse lookup for altcoin Box fades (`entry_ts` -> (u1, d1, c4))
    btc_impulse_by_ts: dict[int, tuple[float, float, float]] = {}
    if enforce_btc_impulse_veto and any(str(c.get("pair", "")) != "B-BTC_USDT" and c.get("entry_ts") for c in all_candidates):
        try:
            df_btc_15 = fetch_historical_candles_paginated("B-BTC_USDT", "15m", duration_days=duration_days + 5)
            if df_btc_15 is not None and len(df_btc_15) >= 16:
                bts = df_btc_15["timestamp"].astype("int64").to_list()
                bop = df_btc_15["open"].astype(float).to_list()
                bcl = df_btc_15["close"].astype(float).to_list()
                for k_i in range(15, len(bts)):
                    c1_a = ((bcl[k_i] - bop[k_i - 3]) / bop[k_i - 3] * 100.0) if bop[k_i - 3] > 0 else 0.0
                    c1_b = ((bcl[k_i - 4] - bop[k_i - 7]) / bop[k_i - 7] * 100.0) if bop[k_i - 7] > 0 else 0.0
                    c4 = ((bcl[k_i] - bop[k_i - 15]) / bop[k_i - 15] * 100.0) if bop[k_i - 15] > 0 else 0.0
                    btc_impulse_by_ts[int(bts[k_i])] = (max(c1_a, c1_b), min(c1_a, c1_b), c4)
        except Exception:
            btc_impulse_by_ts = {}

    # Variant 5: Causal BTC 1H EMA50/EMA200 intraday trend gate
    import bisect as _bisect
    blocked_btc_1h_trend = 0
    btc_1h_close_ts: list[int] = []
    btc_1h_trends: list[str] = []
    if enforce_btc_1h_trend_gate and any(c.get("entry_ts") for c in all_candidates):
        try:
            df_btc_1h = fetch_historical_candles_paginated("B-BTC_USDT", "1h", duration_days=duration_days + 20)
            if df_btc_1h is not None and len(df_btc_1h) >= 50:
                b1h_c = df_btc_1h["close"].astype(float)
                b1h_e50 = b1h_c.ewm(span=50, adjust=False).mean()
                b1h_e200 = b1h_c.ewm(span=200, adjust=False).mean()
                b1h_cts = df_btc_1h["timestamp"].astype("int64") + 3600_000
                for idx_1h in range(49, len(df_btc_1h)):
                    cv = float(b1h_c.iloc[idx_1h])
                    e50v = float(b1h_e50.iloc[idx_1h])
                    e200v = float(b1h_e200.iloc[idx_1h])
                    tr_lbl = "BULL" if (cv > e50v and e50v > e200v) else ("BEAR" if (cv < e50v and e50v < e200v) else "NEUTRAL")
                    btc_1h_close_ts.append(int(b1h_cts.iloc[idx_1h]))
                    btc_1h_trends.append(tr_lbl)
        except Exception:
            btc_1h_close_ts = []
            btc_1h_trends = []

    def _settle_closed_trades(up_to_time: str):
        nonlocal active_open_trades, current_wallet_inr, peak_wallet_inr, max_drawdown_pct
        still_open = []
        # Sort closing trades chronologically by exit_time so daily SL threshold triggers at exact close time
        closing = [t for t in active_open_trades if str(t["exit_time"]) <= up_to_time]
        for t in active_open_trades:
            if str(t["exit_time"]) > up_to_time:
                still_open.append(t)
        closing.sort(key=lambda x: str(x["exit_time"]))
        for t in closing:
            t_ent_day = box_trading_day_from_ist_str(str(t["entry_time"]))
            t_ext_day = box_trading_day_from_ist_str(str(t["exit_time"]))
            if t_ext_day not in day_start_wallet:
                day_start_wallet[t_ext_day] = max(1.0, current_wallet_inr)
            if t_ent_day not in day_start_wallet:
                day_start_wallet[t_ent_day] = max(1.0, current_wallet_inr)
            pnl_v = float(t["net_pnl_inr"])
            current_wallet_inr = round(max(0.0, current_wallet_inr + pnl_v), 2)
            if current_wallet_inr > peak_wallet_inr:
                peak_wallet_inr = current_wallet_inr
            if peak_wallet_inr > 0:
                dd_pct = ((peak_wallet_inr - current_wallet_inr) / peak_wallet_inr) * 100.0
                if dd_pct > max_drawdown_pct:
                    max_drawdown_pct = dd_pct
            day_pnl[t_ext_day] = day_pnl.get(t_ext_day, 0.0) + pnl_v
            if t_ent_day != t_ext_day:
                day_pnl[t_ent_day] = day_pnl.get(t_ent_day, 0.0) + pnl_v
            if sess_target > 0 and day_pnl.get(t_ext_day, 0.0) >= day_start_wallet[t_ext_day] * (sess_target / 100.0):
                target_days.add(t_ext_day)
            if (is_fixed_rr_mode or bool(t.get("fixed_sl_no_trail")) or _one_per_day) and not _pct_day_stops:
                if pnl_v > 0 or bool(t.get("tp2_hit")):
                    target_days.add(t_ext_day)
                    target_days.add(t_ent_day)
                else:
                    locked_days.add(t_ext_day)
                    locked_days.add(t_ent_day)
            elif dl_stop_pct > 0:
                lim_ext = day_start_wallet[t_ext_day] * (dl_stop_pct / 100.0)
                lim_ent = day_start_wallet[t_ent_day] * (dl_stop_pct / 100.0)
                if day_pnl.get(t_ext_day, 0.0) <= -lim_ext:
                    locked_days.add(t_ext_day)
                if day_pnl.get(t_ent_day, 0.0) <= -lim_ent:
                    locked_days.add(t_ent_day)
            equity_curve.append({
                "time": str(t["exit_time"]),
                "pair": str(t.get("pair", "")),
                "pnl_inr": round(pnl_v, 2),
                "equity_inr": current_wallet_inr,
                "day_locked": (t_ext_day in locked_days) or (t_ext_day in target_days),
            })
        active_open_trades = still_open

    last_ema_zone_by_pair: dict[str, tuple] = {}
    for _, tr in df_all.iterrows():
        ent_t = str(tr["entry_time"])
        day_str = box_trading_day_from_ist_str(ent_t)
        _settle_closed_trades(ent_t)
        if day_str not in day_start_wallet:
            day_start_wallet[day_str] = max(1.0, current_wallet_inr)
        if day_str in target_days:
            blocked_tp += 1
            continue
        if day_str in locked_days:
            blocked_sl += 1
            continue
        if day_str in target_days:
            blocked_target += 1
            continue
        # Only 1 active trade per coin at a time, and at most `max_slots` (3) concurrent trades across the wallet
        if any(t.get("pair") == tr["pair"] for t in active_open_trades):
            blocked_dup += 1
            continue
        if len(active_open_trades) >= max_slots:
            blocked_slot += 1
            continue

        tr_pair = str(tr["pair"])
        tr_dir = str(tr.get("direction", "")).upper()
        is_ema_tr = "50/200 EMA" in str(tr.get("strategy", ""))
        is_box_tr = ("Box" in str(tr.get("strategy", ""))) or ((not is_ema_tr) and ("Strategy 1" in str(tr.get("strategy", "")) or str(strategy_id) == "box_theory"))

        # P1-1: Correlated Same-Direction Cap (max 2 same-dir trades open)
        if enforce_same_dir_guard and tr_dir in ("LONG", "SHORT"):
            same_dir_open = sum(1 for t in active_open_trades if str(t.get("direction", "")).upper() == tr_dir)
            if same_dir_open >= MAX_SAME_DIRECTION_TRADES:
                blocked_same_dir += 1
                continue

        # P1-2: Box Pre-UTC-Rollover Blackout (04:00-06:30 IST / 22:30-01:00 UTC)
        if enforce_rollover_blackout and is_box_tr and len(ent_t) >= 16:
            _hm_str = ent_t[11:16]
            if "04:00" <= _hm_str < "06:30":
                blocked_rollover += 1
                continue

        # P0-2: Historical Causal BTC 1H/4H Impulse Veto on counter-impulse altcoin Box fades
        if enforce_btc_impulse_veto and btc_impulse_by_ts and is_box_tr and tr_pair != "B-BTC_USDT":
            _ets = tr.get("entry_ts")
            if _ets is not None and not pd.isna(_ets):
                _imp = btc_impulse_by_ts.get(int(_ets))
                if _imp is not None:
                    _u1, _d1, _c4 = _imp
                    if tr_dir == "SHORT" and (_u1 >= BTC_IMPULSE_1H_PCT or _c4 >= BTC_IMPULSE_4H_PCT):
                        blocked_btc += 1
                        continue
                    if tr_dir == "LONG" and (_d1 <= -BTC_IMPULSE_1H_PCT or _c4 <= -BTC_IMPULSE_4H_PCT):
                        blocked_btc += 1
                        continue

        # Variant 5: Historical Causal BTC 1H EMA50/200 Intraday Trend Gate
        if enforce_btc_1h_trend_gate and btc_1h_close_ts and tr_dir in ("LONG", "SHORT"):
            _ets_1h = tr.get("entry_ts")
            if _ets_1h is not None and not pd.isna(_ets_1h):
                _b1h_pos = _bisect.bisect_right(btc_1h_close_ts, int(_ets_1h) + 900_000) - 1
                if _b1h_pos >= 0:
                    _b1h_tr = btc_1h_trends[_b1h_pos]
                    if (_b1h_tr == "BULL" and tr_dir == "SHORT") or (_b1h_tr == "BEAR" and tr_dir == "LONG"):
                        blocked_btc_1h_trend += 1
                        continue

        # P2-1: Box TP1 R:R Floor (>= 0.75)
        ent_px_bt = float(tr.get("entry_price", 0.0) or 0.0)
        init_sl_bt = float(tr.get("initial_stop_loss", tr.get("stop_loss", 0.0)) or 0.0)
        tp1_px_bt = float(tr.get("target_tp", 0.0) or 0.0)
        if min_box_tp1_rr > 0 and is_box_tr and ent_px_bt > 0 and init_sl_bt > 0 and tp1_px_bt > 0:
            _sl_d_bt = abs(init_sl_bt - ent_px_bt)
            _tp1_d_bt = abs(tp1_px_bt - ent_px_bt)
            if _sl_d_bt > 0 and (_tp1_d_bt / _sl_d_bt) < float(min_box_tp1_rr):
                blocked_min_rr += 1
                continue

        # Compute fixed-risk trade margin (or fixed slot margin) before free-margin & slot commit
        eff_trade_margin = float(margin_inr)
        if is_fixed_rr_mode and ent_px_bt > 0 and init_sl_bt > 0 and current_wallet_inr > 0:
            locked_m_fx = sum(float(t.get("_bt_margin_inr", margin_inr) or margin_inr) for t in active_open_trades)
            avail_m_fx = max(0.0, current_wallet_inr - locked_m_fx)
            day_base_w_fx = float(day_start_wallet.get(day_str, current_wallet_inr) or current_wallet_inr)
            slot_cap_fx = (avail_m_fx * 0.98) if (margin_inr >= eff_wallet_inr * 0.90) else min(float(margin_inr), avail_m_fx * 0.98)
            _rm_fx, _ = compute_fixed_rr_risk_margin_inr(
                entry_px=ent_px_bt,
                sl_px=init_sl_bt,
                leverage=leverage,
                wallet_inr=day_base_w_fx,
                risk_pct=eff_box_risk_pct,
                max_margin_inr=slot_cap_fx,
            )
            if _rm_fx <= 0:
                blocked_risk_floor += 1
                continue
            eff_trade_margin = _rm_fx
        elif use_fixed_risk_sizing and ent_px_bt > 0 and init_sl_bt > 0 and current_wallet_inr > 0:
            slot_cap_bt = max(float(margin_inr), round(current_wallet_inr / max(1, max_slots), 2)) if float(wallet_inr or 0.0) > 0 else float(margin_inr)
            slot_cap_bt = min(float(margin_inr), slot_cap_bt) if float(margin_inr) > 0 else slot_cap_bt
            _rm, _ = compute_risk_based_margin_inr(
                wallet_inr=current_wallet_inr,
                entry_px=ent_px_bt,
                sl_px=init_sl_bt,
                leverage=leverage,
                risk_pct=fixed_risk_pct,
                max_slot_margin_inr=slot_cap_bt,
            )
            if _rm <= 0:
                blocked_risk_floor += 1
                continue
            eff_trade_margin = _rm

        # Daily Session risk sizing (same formula as live compute_session_risk_margin_inr)
        if sess_risk > 0 and dl_stop_pct > 0 and ent_px_bt > 0 and init_sl_bt > 0:
            _sess_m, _ = compute_session_risk_margin_inr(
                ent_px_bt, init_sl_bt, leverage, day_start_wallet[day_str],
                max(0.0, -day_pnl.get(day_str, 0.0)),
                {"loss_pct": dl_stop_pct, "risk_frac": sess_risk},
            )
            if _sess_m <= 0:
                blocked_sl += 1
                continue
            eff_trade_margin = min(eff_trade_margin, _sess_m)

        # Main-Parity <90% Free-Margin Anti-Crumb Guard against running wallet equity. Like the daemon
        # (execute_autotrade_two_entry_signal + compute_wallet_capped_margin), the target slot is capped to what the
        # running wallet can fund, so a drawdown shrinks the trade size instead of blocking every later trade.
        locked_m = sum(float(t.get("_bt_margin_inr", margin_inr) or margin_inr) for t in active_open_trades)
        avail_m = max(0.0, current_wallet_inr - locked_m)
        per_slot_m = current_wallet_inr / max(1, max_slots) if current_wallet_inr > 0 else eff_trade_margin
        target_slot_m = min(eff_trade_margin, per_slot_m)
        if (not is_fixed_rr_mode) and enforce_free_margin_guard and target_slot_m >= 2500.0 and (avail_m * 0.98) < (target_slot_m * 0.90):
            blocked_margin += 1
            continue
        eff_trade_margin = round(max(0.0, min(target_slot_m, avail_m * 0.98)), 2)
        if (eff_trade_margin * leverage) < 2448.0:
            blocked_margin += 1
            continue
        if is_ema_tr:
            open_ema_bt = sum(1 for t in active_open_trades if "50/200 EMA" in str(t.get("strategy", "")))
            if open_ema_bt >= MAX_EMA_CONCURRENT_TRADES:
                blocked_ema += 1
                continue
            prev_z = last_ema_zone_by_pair.get(tr_pair) if enforce_4h_ema_zone_lock else None
            cur_ep = float(tr.get("entry_price", 0.0) or 0.0)
            cur_dt = pd.to_datetime(ent_t)
            if prev_z and cur_ep > 0:
                prev_dt, prev_dir, prev_ep, prev_win = prev_z
                zone_lock_sec = 3600 if prev_win else (4 * 3600)
                if (
                    prev_dir == tr_dir
                    and (cur_dt - prev_dt).total_seconds() < zone_lock_sec
                    and abs(cur_ep - prev_ep) / cur_ep < 0.008
                ):
                    blocked_zone += 1
                    continue
        tr_dict = tr.to_dict()
        if margin_inr > 0 and eff_trade_margin != float(margin_inr):
            _scale = eff_trade_margin / float(margin_inr)
            tr_dict["net_pnl_inr"] = round(float(tr_dict.get("net_pnl_inr", 0.0) or 0.0) * _scale, 2)
            tr_dict["gross_pnl_inr"] = round(float(tr_dict.get("gross_pnl_inr", 0.0) or 0.0) * _scale, 2)
            tr_dict["fees_inr"] = round(float(tr_dict.get("fees_inr", 0.0) or 0.0) * _scale, 2)
            tr_dict["quantity"] = round(float(tr_dict.get("quantity", 0.0) or 0.0) * _scale, 6)
        tr_dict["_bt_margin_inr"] = float(eff_trade_margin)
        if is_ema_tr:
            last_ema_zone_by_pair[str(tr["pair"])] = (
                pd.to_datetime(ent_t),
                str(tr.get("direction", "")),
                float(tr.get("entry_price", 0.0) or 0.0),
                bool(tr.get("is_win", False)),
            )
        accepted.append(tr_dict)
        active_open_trades.append(tr_dict)
        day_counts[day_str] = day_counts.get(day_str, 0) + 1

    # Settle any remaining open trades chronologically at end of simulation
    _settle_closed_trades("9999-12-31 23:59:59")

    wallet_roi_pct = round(((current_wallet_inr - eff_wallet_inr) / eff_wallet_inr) * 100.0, 2) if eff_wallet_inr > 0 else 0.0
    time_stop_exits = sum(1 for t in accepted if "Time-Stop" in str(t.get("exit_reason", "")))
    guards_audit = {
        "starting_wallet_inr": round(eff_wallet_inr, 2),
        "ending_wallet_inr": round(current_wallet_inr, 2),
        "wallet_roi_pct": wallet_roi_pct,
        "max_drawdown_pct": round(max_drawdown_pct, 2),
        "daily_loss_stop_pct": dl_stop_pct,
        "days_locked_by_sl_threshold": len(locked_days),
        "locked_dates": sorted(locked_days),
        "days_locked_by_tp_target": len(target_days),
        "tp_locked_dates": sorted(target_days),
        "blocked_by_sl_threshold": blocked_sl,
        "blocked_by_tp_target": blocked_tp,
        "blocked_by_slot_cap": blocked_slot,
        "blocked_by_dup_pair": blocked_dup,
        "blocked_by_ema_cap": blocked_ema,
        "blocked_by_free_margin": blocked_margin,
        "blocked_by_4h_zone_lock": blocked_zone,
        "blocked_by_daily_target": blocked_target,
        "days_daily_target_hit": len(target_days),
        "blocked_by_btc_impulse": blocked_btc,
        "blocked_by_btc_1h_trend": blocked_btc_1h_trend,
        "blocked_by_same_dir": blocked_same_dir,
        "blocked_by_rollover_blackout": blocked_rollover,
        "blocked_by_min_rr": blocked_min_rr,
        "blocked_by_risk_floor": blocked_risk_floor,
        "time_stop_exits": time_stop_exits,
        "use_fixed_risk_sizing": bool(use_fixed_risk_sizing or is_fixed_rr_mode),
        "fixed_risk_pct": float(eff_box_risk_pct if is_fixed_rr_mode else fixed_risk_pct),
        "box_fixed_risk_pct": float(eff_box_risk_pct),
    }

    if not accepted:
        return {
            "total_trades": 0, "win_count": 0, "loss_count": 0, "win_rate_pct": 0.0,
            "net_profit_inr": 0.0, "total_roi_pct": 0.0, "profit_factor": 0.0,
            "total_fees_paid_inr": 0.0, "total_gross_profit": 0.0, "total_gross_loss": 0.0,
            "trades_df": pd.DataFrame(), "coin_summary_df": pd.DataFrame(),
            "standalone_summary_df": standalone_df, "strategy_id": strategy_id,
            "strategy_breakdown": {}, "margin_inr": margin_inr, "leverage": leverage,
            "duration_days": duration_days,
            "starting_wallet_inr": round(eff_wallet_inr, 2),
            "ending_wallet_inr": round(current_wallet_inr, 2),
            "wallet_roi_pct": wallet_roi_pct,
            "max_drawdown_pct": round(max_drawdown_pct, 2),
            "guards_audit": guards_audit,
            "equity_curve": equity_curve,
        }

    pdf = pd.DataFrame(accepted)
    wins = pdf[pdf["is_win"] == True]
    losses = pdf[pdf["is_win"] == False]
    tot = len(pdf)
    wr = round(len(wins) / tot * 100.0, 1) if tot else 0.0
    net_pnl = round(float(pdf["net_pnl_inr"].sum()), 2)
    fees = round(float(pdf["fees_inr"].sum()), 2)
    gp = float(wins["net_pnl_inr"].sum()) if not wins.empty else 0.0
    gl = abs(float(losses["net_pnl_inr"].sum())) if not losses.empty else 0.0
    pf = round(gp / gl, 2) if gl > 0 else (99.0 if gp > 0 else 0.0)

    coin_grp = (
        pdf.groupby("pair", as_index=False)
        .agg(
            Trades=("is_win", "count"),
            Wins=("is_win", lambda s: int(s.sum())),
            Net_Profit_INR=("net_pnl_inr", lambda s: round(float(s.sum()), 2)),
            Avg_ROE_Pct=("roe_pct", lambda s: round(float(s.mean()), 2)),
        )
    )
    # Ensure all pairs in universe are represented so no coin is silently omitted
    existing_pairs = set(coin_grp["pair"].tolist()) if not coin_grp.empty else set()
    missing_rows = [
        {"pair": p, "Trades": 0, "Wins": 0, "Net_Profit_INR": 0.0, "Avg_ROE_Pct": 0.0}
        for p in universe if p not in existing_pairs
    ]
    if missing_rows:
        coin_grp = pd.concat([coin_grp, pd.DataFrame(missing_rows)], ignore_index=True)

    coin_grp["Losses"] = (coin_grp["Trades"] - coin_grp["Wins"]).astype(int)
    coin_grp["Win_Rate_%"] = coin_grp.apply(
        lambda r: round((float(r["Wins"]) / float(r["Trades"])) * 100.0, 1) if r["Trades"] > 0 else 0.0,
        axis=1,
    )
    coin_grp["ROI_Pct"] = coin_grp["Net_Profit_INR"].apply(
        lambda x: round((float(x) / margin_inr) * 100.0, 2) if margin_inr > 0 else 0.0
    )
    coin_grp = coin_grp.sort_values(by=["Net_Profit_INR", "Trades"], ascending=[False, False]).reset_index(drop=True)
    coin_grp = coin_grp[["pair", "Trades", "Wins", "Losses", "Win_Rate_%", "Net_Profit_INR", "ROI_Pct", "Avg_ROE_Pct"]]

    strategy_breakdown = {}
    if not pdf.empty and "strategy" in pdf.columns:
        for s_lbl, grp in pdf.groupby("strategy"):
            s_tr = int(len(grp))
            s_w = int((grp["is_win"] == True).sum())
            s_l = s_tr - s_w
            s_net = round(float(grp["net_pnl_inr"].sum()), 2)
            s_wr = round((s_w / s_tr) * 100.0, 1) if s_tr > 0 else 0.0
            strategy_breakdown[str(s_lbl)] = {
                "trades": s_tr, "wins": s_w, "losses": s_l,
                "win_rate_pct": s_wr, "net_pnl_inr": s_net,
            }

    return {
        "total_trades": tot,
        "win_count": int(len(wins)),
        "loss_count": int(len(losses)),
        "win_rate_pct": wr,
        "net_profit_inr": net_pnl,
        "total_roi_pct": round((net_pnl / margin_inr) * 100.0, 2) if margin_inr > 0 else 0.0,
        "profit_factor": pf,
        "total_fees_paid_inr": fees,
        "total_gross_profit": round(gp, 2),
        "total_gross_loss": round(gl, 2),
        "trades_df": pdf,
        "coin_summary_df": coin_grp,
        "standalone_summary_df": standalone_df,
        "strategy_id": strategy_id,
        "strategy_breakdown": strategy_breakdown,
        "margin_inr": margin_inr,
        "leverage": leverage,
        "duration_days": duration_days,
        "starting_wallet_inr": round(eff_wallet_inr, 2),
        "ending_wallet_inr": round(current_wallet_inr, 2),
        "wallet_roi_pct": wallet_roi_pct,
        "max_drawdown_pct": round(max_drawdown_pct, 2),
        "guards_audit": guards_audit,
        "equity_curve": equity_curve,
    }


def _isolate_latest_iphone_notification(raw_text: str) -> str:
    """
    Given full-screen iPhone OCR text (which may contain the iPhone status bar at the very top,
    the LATEST notification banner / top Notification Center card first, and older notifications
    or the background Safari Trade Pro app below it), isolates ONLY the single latest notification.
    """
    import re as _re
    import urllib.parse as _urlparse

    txt = str(raw_text or "").strip()
    if "%" in txt and ("20" in txt or "0A" in txt or "3A" in txt):
        try:
            txt = _urlparse.unquote(txt)
        except Exception:
            pass

    # 1. Strip out any background Trade Pro Terminal UI text if the screenshot was taken over Safari
    app_ui_markers = (
        "SWITCH CRYPTO ASSET",
        "1-TAP SWITCH ASSET",
        "PRO TERMINAL SETUP",
        "FUTURES WALLET",
        "SINGLE-TRADE MARGIN",
        "SMART HYBRID EXECUTION TICKET",
        "TRADE EXECUTION TICKET",
        "ORDER SETUP",
        "SELECT TICKET",
        "CATASTROPHE SL",
        "COINDCX IPHONE AIR NOTIFICATION READER",
        "HIGH-VOLATILITY WATCHLIST MATRIX",
        "ACTIVE CONFIRMED SIGNALS",
    )
    up_full = txt.upper()
    cut_idx = len(txt)
    for marker in app_ui_markers:
        pos = up_full.find(marker)
        if pos != -1 and pos < cut_idx:
            cut_idx = pos
    txt = txt[:cut_idx].strip()

    # 2. Strip iPhone status bar prefixes at the very start (carrier, 5G/WiFi, clock)
    txt = _re.sub(
        r"^\s*(?:JIO|AIRTEL|VI|BSNL|5G|LTE|WIFI|WI-FI|\d{1,2}:\d{2}\s*(?:AM|PM)?|\d{1,3}%|[\s•|·-])+\s*",
        "",
        txt,
        flags=_re.IGNORECASE,
    ).strip()

    # 3. If 'CoinDCX' header appears in Notification Center, isolate ONLY the FIRST (top-most = latest) CoinDCX card!
    #    In iOS Notification Center, notifications are ordered strictly newest-at-top -> oldest-at-bottom.
    coindcx_matches = list(_re.finditer(r"\bCOINDCX\b", txt, flags=_re.IGNORECASE))
    if coindcx_matches:
        start_pos = coindcx_matches[0].start()
        # End at the 2nd 'CoinDCX' notification card (if multiple CoinDCX notifications are stacked)
        end_pos = coindcx_matches[1].start() if len(coindcx_matches) > 1 else len(txt)
        snippet = txt[start_pos:end_pos].strip()
    else:
        snippet = txt

    # 4. Also stop if another app's notification card or older timestamp header starts below the first notification
    other_card_split = _re.search(
        r"\b(?:NOTIFICATION CENTER|OLDER NOTIFICATIONS|GMAIL\s+\d|MESSAGES\s+\d|WHATSAPP\s+\d|TELEGRAM\s+\d|-\s*BOX THEORY SWEEP\s*-\s*TRADE NOTIFICATION)\b",
        snippet[25:],
        flags=_re.IGNORECASE,
    )
    if other_card_split:
        snippet = snippet[: 25 + other_card_split.start()].strip()

    # Cap to the top notification card (~260 chars max) so older cards further down the screen are never read
    return snippet[:260].strip() or txt[:260].strip()


def parse_coindcx_notification_text(
    raw_text: str,
    margin_inr: float = 20000.0,
    leverage: int = 10,
    usd_inr: float = None,
) -> dict:
    """
    Parses ONLY the latest (top-most) CoinDCX mobile push notification from iPhone Air Shortcut OCR
    and constructs a full Smart Hybrid 2-Entry + Runner trade setup:
      1. Isolates the top-most notification card (ignoring older notifications below it or background app UI).
      2. Identifies the FIRST (earliest-occurring) Futures Pair in that latest notification.
      3. Detects direction (LONG/BUY vs SHORT/SELL) strictly from that latest notification.
      4. Extracts any explicit Entry / TP / SL numbers in the latest notification, or computes fresh
         Smart Hybrid 2-Entry + Runner + Daily Box levels at the live market price.
    """
    import re as _re
    full_txt = str(raw_text or "").strip()
    if not full_txt:
        return {"ok": False, "error": "Empty notification text"}

    txt = _isolate_latest_iphone_notification(full_txt)
    u_inr = float(usd_inr or get_coindcx_live_usdt_inr_rate())
    up_txt = txt.upper()

    # 1. Detect Crypto Symbol -> CoinDCX Futures Pair by EARLIEST position in the latest notification!
    #    (Never loop in fixed BTC/ETH array order, which previously matched older notifications lower on screen.)
    candidates = []
    for p in GLOBAL_FUTURES_PAIRS:
        sym = p.replace("B-", "").replace("_USDT", "")
        # Explicit pair forms (e.g. SOL/USDT, SOLUSDT, SOL-USDT, B-SOL_USDT)
        for pat in (rf"\b{_re.escape(p)}\b", rf"\b{_re.escape(sym)}\s*[/\-_]?\s*USDT\b", rf"\b{_re.escape(sym)}\s*[/\-_]?\s*INR\b"):
            m = _re.search(pat, up_txt)
            if m:
                candidates.append((m.start(), 0, p))
                break
        # Standalone ticker symbol word boundary (e.g. 'SOL', 'RENDER', 'INJ', 'DOGE')
        m_sym = _re.search(rf"\b{_re.escape(sym)}\b", up_txt)
        if m_sym:
            candidates.append((m_sym.start(), 1, p))

    name_map = {
        "BITCOIN": "B-BTC_USDT", "ETHEREUM": "B-ETH_USDT", "SOLANA": "B-SOL_USDT",
        "RIPPLE": "B-XRP_USDT", "DOGECOIN": "B-DOGE_USDT", "AVALANCHE": "B-AVAX_USDT",
        "INJECTIVE": "B-INJ_USDT", "APTOS": "B-APT_USDT", "FETCH": "B-FET_USDT",
        "CARDANO": "B-ADA_USDT", "CHAINLINK": "B-LINK_USDT", "POLKADOT": "B-DOT_USDT",
        "LITECOIN": "B-LTC_USDT", "TONCOIN": "B-TON_USDT", "UNISWAP": "B-UNI_USDT",
    }
    for cname, cpair in name_map.items():
        m_name = _re.search(rf"\b{cname}\b", up_txt)
        if m_name:
            candidates.append((m_name.start(), 1, cpair))

    if not candidates:
        return {
            "ok": False,
            "error": "Could not detect a supported Futures coin symbol (e.g. SOL, RENDER, INJ, ETH, BTC) in the latest notification.",
            "raw_text": txt,
        }

    # Pick the coin that appears EARLIEST (top-most) in the latest notification card
    candidates.sort(key=lambda item: (item[0], item[1]))
    matched_pair = candidates[0][2]
    first_coin_pos = candidates[0][0]
    # Narrow analysis window to the text around this first coin (up to 180 chars after it)
    up_txt = up_txt[max(0, first_coin_pos - 40) : first_coin_pos + 180]

    # 2. Fetch live price, Daily Box levels, and Daily 50/200 EMA bias
    tk = fetch_live_ticker(matched_pair)
    live_px = float(tk.get("last_price", 0.0) or 0.0)
    levels = calculate_daily_box_levels(matched_pair) or {}
    bias_info = compute_market_bias(matched_pair, live_px)
    daily_bias = str(bias_info.get("bias", "NEUTRAL / RANGE")).upper()

    # 3. Detect Direction (LONG vs SHORT) from notification text
    bull_words = ("LONG", "BUY", "BULLISH", "BREAKOUT", "SURGE", "SURGED", "SURGING", "PUMP", "RALLY", "GAIN", "GAINED", "UP ", "HIGHER", "OVERSOLD", "SUPPORT", "BOUNCE")
    bear_words = ("SHORT", "SELL", "BEARISH", "BREAKDOWN", "DROP", "DROPPED", "DROPPING", "DUMP", "CRASH", "FALL", "FELL", "DOWN ", "LOWER", "OVERBOUGHT", "RESISTANCE", "REJECTION")
    bull_hits = sum(1 for w in bull_words if w in up_txt)
    bear_hits = sum(1 for w in bear_words if w in up_txt)

    # Also check signed percentage e.g. "+6.5%" vs "-5.2%"
    pct_matches = _re.findall(r"([+-]\d+(?:\.\d+)?)\s*%", up_txt)
    for pm in pct_matches:
        try:
            pv = float(pm)
            if pv >= 1.5:
                bull_hits += 2
            elif pv <= -1.5:
                bear_hits += 2
        except Exception:
            pass

    if bull_hits > bear_hits:
        direction = "LONG"
        dir_source = "Notification Bullish Signal"
    elif bear_hits > bull_hits:
        direction = "SHORT"
        dir_source = "Notification Bearish Signal"
    else:
        if "BEARISH" in daily_bias:
            direction = "SHORT"
            dir_source = f"Daily Bias ({daily_bias})"
        elif "BULLISH" in daily_bias:
            direction = "LONG"
            dir_source = f"Daily Bias ({daily_bias})"
        else:
            chg_24h = float(tk.get("change_24h", 0.0) or 0.0)
            direction = "LONG" if chg_24h >= 0 else "SHORT"
            dir_source = f"24h Momentum ({chg_24h:+.2f}%)"

    trade_dir = "BUY" if direction == "LONG" else "SELL"

    # 4. Extract any explicit Entry / TP / SL numbers if CoinDCX notification includes them
    def _extract_labeled_price(pattern: str) -> float | None:
        m = _re.search(pattern, up_txt)
        if m:
            try:
                val = float(m.group(1).replace(",", ""))
                if val > 0:
                    return val
            except Exception:
                pass
        return None

    exp_entry = _extract_labeled_price(r"(?:ENTRY|BUY AT|SELL AT|PRICE)[:\s@\$]*([0-9]+(?:\.[0-9]+)?)")
    exp_tp1 = _extract_labeled_price(r"(?:TP1|TARGET 1|TARGET|TAKE PROFIT)[:\s@\$]*([0-9]+(?:\.[0-9]+)?)")
    exp_tp2 = _extract_labeled_price(r"(?:TP2|TARGET 2)[:\s@\$]*([0-9]+(?:\.[0-9]+)?)")
    exp_sl = _extract_labeled_price(r"(?:SL|STOP LOSS|STOPLOSS|STOP)[:\s@\$]*([0-9]+(?:\.[0-9]+)?)")

    ref_e1 = exp_entry if (exp_entry and exp_entry > 0) else (live_px if live_px > 0 else float(levels.get("MID", 100.0) or 100.0))
    norm = normalize_two_entry_runner_levels(
        pair=matched_pair,
        direction=trade_dir,
        entry1_px=ref_e1,
        entry2_px=None,
        tp1_px=exp_tp1,
        tp2_px=exp_tp2,
        sl_px=exp_sl,
        live_px=live_px if live_px > 0 else ref_e1,
        levels=levels if levels else None,
    )

    e1 = norm["entry"]
    e2 = norm["entry2_sweep"]
    tp1 = norm["tp1"]
    tp2 = norm["tp2"]
    sl = norm["stop_loss"]

    pos_usd = (float(margin_inr) * int(leverage)) / u_inr
    qty = format_order_quantity(matched_pair, pos_usd / e1) if e1 > 0 else 0.0
    roe_tp1 = round((abs(tp1 - e1) / e1) * int(leverage) * 100.0, 2) if e1 > 0 else 0.0
    roe_tp2 = round((abs(tp2 - e1) / e1) * int(leverage) * 100.0, 2) if e1 > 0 else 0.0
    roe_sl = round((abs(e1 - sl) / e1) * int(leverage) * 100.0, 2) if e1 > 0 else 0.0

    sym_clean = matched_pair.replace("B-", "").replace("_USDT", "")
    summary = f"📲 CoinDCX Push ({sym_clean} {direction} via {dir_source})"

    return {
        "ok": True,
        "pair": matched_pair,
        "symbol": sym_clean,
        "signal": direction,
        "direction": trade_dir,
        "entry": e1,
        "entry2_sweep": e2,
        "tp1": tp1,
        "tp2": tp2,
        "stop_loss": sl,
        "crypto_qty": qty,
        "margin_inr": float(margin_inr),
        "leverage": int(leverage),
        "roe_tp1": roe_tp1,
        "roe_tp2": roe_tp2,
        "roe_sl": roe_sl,
        "profit_tp1_inr": round(abs(tp1 - e1) * qty * u_inr, 2),
        "profit_tp2_inr": round(abs(tp2 - e1) * qty * u_inr, 2),
        "loss_sl_inr": round(abs(e1 - sl) * qty * u_inr, 2),
        "daily_bias": daily_bias,
        "levels": levels,
        "strategy_id": "box_theory",
        "strategy_name": "Box Theory Sweep (CoinDCX Push Alert)",
        "signal_kind": "COINDCX_PUSH_NOTIFICATION",
        "trigger_zone": f"CoinDCX iPhone Alert ({dir_source})",
        "trigger_reason": f"{summary}: {txt[:140]}",
        "summary": summary,
        "raw_text": txt,
        "timestamp": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
    }


def record_coindcx_push_notification(
    raw_text: str,
    margin_inr: float = 20000.0,
    leverage: int = 10,
    usd_inr: float = None,
) -> dict:
    """
    Parses an incoming CoinDCX notification from the user's iPhone Air Shortcut, stores it in
    in-memory `_PERSIST['coindcx_push_alerts']` for instant UI display, and logs it asynchronously
    to the `CoinDCX_Notifications` tab in `Crypto_Trades_Journal`.
    """
    parsed = parse_coindcx_notification_text(raw_text, margin_inr=margin_inr, leverage=leverage, usd_inr=usd_inr)
    parsed["push_id"] = int(time.time() * 1000)
    alerts_list = _PERSIST.setdefault("coindcx_push_alerts", [])
    isolated_txt = parsed.get("raw_text") or str(raw_text).strip()
    if not alerts_list or alerts_list[0].get("raw_text") != isolated_txt:
        alerts_list.insert(0, parsed)
        del alerts_list[20:]

        def _bg_log():
            try:
                import sheets_logger as _sl
                _sl.log_coindcx_notification_to_sheet(isolated_txt, parsed)
            except Exception:
                pass

        _threading.Thread(target=_bg_log, daemon=True, name="CoinDCXPushSheetLog").start()
    else:
        alerts_list[0] = parsed
    return parsed


def get_recent_coindcx_notifications(limit: int = 10) -> list[dict]:
    """Returns recent CoinDCX push notifications from memory or Google Sheets."""
    mem = _PERSIST.get("coindcx_push_alerts") or []
    if mem:
        return list(mem[:limit])
    try:
        import sheets_logger as _sl
        rows = _sl.fetch_coindcx_notifications_from_sheet(limit=limit)
        out = []
        for r in rows:
            out.append({
                "ok": bool(r.get("Parsed Pair")),
                "timestamp": r.get("Timestamp (IST)", ""),
                "raw_text": r.get("Raw Notification Text", ""),
                "pair": r.get("Parsed Pair", ""),
                "direction": r.get("Direction", "BUY"),
                "signal": "LONG" if str(r.get("Direction", "BUY")).upper() in ("LONG", "BUY") else "SHORT",
                "entry": float(r.get("Entry ($)") or 0.0),
                "entry2_sweep": float(r.get("Entry 2 Sweep ($)") or 0.0),
                "tp1": float(r.get("TP1 ($)") or 0.0),
                "tp2": float(r.get("TP2 ($)") or 0.0),
                "stop_loss": float(r.get("Stop Loss ($)") or 0.0),
                "daily_bias": r.get("Daily Bias", ""),
                "summary": r.get("Source / Summary", "iPhone Air Shortcut"),
            })
        if out:
            _PERSIST["coindcx_push_alerts"] = out
        return out
    except Exception:
        return []


def get_rotational_margin_inr(leverage: int = None) -> dict:
    """
    Rotational capital sizing:
      - Main: 1/3rd of live CoinDCX Futures wallet equity per trade @ 10x.
      - Staging (Variation C): 100% of ₹30,000 daily-reset Paper Wallet @ 5x.
    Uses cached wallet equity in 0ms without blocking or recursing.
    """
    _check_and_kill_obsolete_daemon()
    lev = int(leverage or get_effective_default_leverage())
    alloc_frac = get_effective_allocation_fraction()
    if is_staging_environment():
        pw_snap = get_paper_wallet_snapshot()
        equity = float(pw_snap.get("total_inr", STAGING_DAILY_RESET_WALLET_INR) or STAGING_DAILY_RESET_WALLET_INR)
        margin = round(equity * alloc_frac, 2)
        return {
            "wallet_equity_inr": equity,
            "margin_inr": margin,
            "leverage": lev,
            "notional_inr": margin * lev,
            "is_live_api": True,
            "is_paper_wallet": True,
        }
    equity, live = DEFAULT_WALLET_INR, False
    try:
        bal = _WALLET_BALANCE_CACHE.get("data") or _WALLET_BALANCE_CACHE.get("last_good_live")
        if isinstance(bal, dict) and float(bal.get("total_inr", 0)) > 0:
            equity, live = float(bal["total_inr"]), bool(bal.get("is_live_api", True))
        else:
            equity, live = _get_saved_wallet_balance_default(), True
    except Exception as e:
        print(f"[Wallet Sizing Fallback]: {e}")
    margin = round(equity * alloc_frac, 2)
    return {"wallet_equity_inr": equity, "margin_inr": margin, "leverage": lev,
            "notional_inr": margin * lev, "is_live_api": live}


def _upgrade_all_in_memory_functions_and_disarm():
    """
    1. Immediately disarms AutoTrade ('enabled': False) once on v5 reload so no background or cached scan can place trades.
    2. Forces hot-reload of strategies and signal_monitor in sys.modules even when no browser tab is open.
    3. Upgrades __code__ on any older in-memory function objects held by stale threads so they immediately hit _check_and_kill_obsolete_daemon().
    """
    _sys.__dict__["_active_daemon_version"] = _REQUIRED_DAEMON_VERSION
    try:
        import gc
        import types
        target_fns = {
            "_check_and_kill_obsolete_daemon": _check_and_kill_obsolete_daemon,
            "_get_coindcx_credentials": _get_coindcx_credentials,
            "_probe_session_coindcx_ip": _probe_session_coindcx_ip,
            "_pin_coindcx_nat_session": _pin_coindcx_nat_session,
            "_fetch_coindcx_futures_balance_sync": _fetch_coindcx_futures_balance_sync,
            "_fetch_coindcx_active_positions_sync": _fetch_coindcx_active_positions_sync,
            "fetch_coindcx_open_orders": fetch_coindcx_open_orders,
            "sync_durable_config_from_sheet": sync_durable_config_from_sheet,
            "reconcile_local_locks_from_sheet_if_flat": reconcile_local_locks_from_sheet_if_flat,
            "_recover_orphan_autotrade_position_tpsl": _recover_orphan_autotrade_position_tpsl,
            "get_autotrade_config": get_autotrade_config,
            "get_rotational_margin_inr": get_rotational_margin_inr,
            "get_coindcx_live_usdt_inr_rate": get_coindcx_live_usdt_inr_rate,
            "_send_coindcx_signed_request": _send_coindcx_signed_request,
            "place_coindcx_futures_order": place_coindcx_futures_order,
            "cancel_coindcx_open_entry_orders": cancel_coindcx_open_entry_orders,
            "compute_maker_limit_entry_price": compute_maker_limit_entry_price,
            "sync_full_2entry_runner_to_position": sync_full_2entry_runner_to_position,
            "execute_autotrade_two_entry_signal": execute_autotrade_two_entry_signal,
            "get_active_portfolio_trade_status": get_active_portfolio_trade_status,
            "compute_tp1_profit_lock_sl": compute_tp1_profit_lock_sl,
            "_check_recent_15m_tp1_touch_and_prev_hl": _check_recent_15m_tp1_touch_and_prev_hl,
            "_evaluate_smart_hybrid_runner_step": _evaluate_smart_hybrid_runner_step,
            "_find_matching_app_trade_record": _find_matching_app_trade_record,
            "_auto_protect_live_position_tp1_sl": _auto_protect_live_position_tp1_sl,
            "get_box_trading_day_str": get_box_trading_day_str,
            "box_trading_day_from_ist_str": box_trading_day_from_ist_str,
            "get_effective_max_concurrent_trades": get_effective_max_concurrent_trades,
            "get_effective_allocation_fraction": get_effective_allocation_fraction,
            "get_effective_default_leverage": get_effective_default_leverage,
            "get_paper_wallet_snapshot": get_paper_wallet_snapshot,
            "reset_staging_paper_wallet_fresh": reset_staging_paper_wallet_fresh,
            "migrate_staging_row2_fresh_start_if_needed": migrate_staging_row2_fresh_start_if_needed,
            "migrate_staging_3lakh_3slot_10x_if_needed": migrate_staging_3lakh_3slot_10x_if_needed,
            "clean_staging_paper_journal_and_stats": clean_staging_paper_journal_and_stats,
            "migrate_main_row2_1coin_5x_if_needed": migrate_main_row2_1coin_5x_if_needed,
            "migrate_main_box_fixed_rr_if_needed": migrate_main_box_fixed_rr_if_needed,
            "migrate_recommended_autotrade_v3_if_needed": migrate_recommended_autotrade_v3_if_needed,
            "migrate_mtf_ema50_v2_if_needed": migrate_mtf_ema50_v2_if_needed,
            "migrate_v37_clean_ui_if_needed": migrate_v37_clean_ui_if_needed,
            "run_mtf_ema50_single_coin_backtest": run_mtf_ema50_single_coin_backtest,
            "run_mtf_ema50_portfolio_backtest": run_mtf_ema50_portfolio_backtest,
            "compute_fixed_rr_risk_margin_inr": compute_fixed_rr_risk_margin_inr,
            "set_daily_session_lock": set_daily_session_lock,
            "_collect_fixed_rr_portfolio_candidates": _collect_fixed_rr_portfolio_candidates,
            "rebalance_staging_paper_wallet_if_due": rebalance_staging_paper_wallet_if_due,
            "sync_setup_from_main": sync_setup_from_main,
            "check_live_daily_loss_stop": check_live_daily_loss_stop,
            "unlock_autotrade_daily_loss_stop": unlock_autotrade_daily_loss_stop,
            "classify_universe_regime_from_stats": classify_universe_regime_from_stats,
            "compute_market_regime": compute_market_regime,
            "build_historical_regime_map": build_historical_regime_map,
            "count_open_ema50_200_slots": count_open_ema50_200_slots,
            "_get_active_locks_map": _get_active_locks_map,
            "get_open_entry_limit_orders": get_open_entry_limit_orders,
            "compute_wallet_capped_margin": compute_wallet_capped_margin,
            "save_autotrade_config": save_autotrade_config,
            "clear_autotrade_active_lock": clear_autotrade_active_lock,
            "register_app_trade_lock": register_app_trade_lock,
            "fetch_coindcx_spot_balances": fetch_coindcx_spot_balances,
            "fetch_coindcx_futures_wallet_transactions": fetch_coindcx_futures_wallet_transactions,
            "compute_futures_funds_summary": compute_futures_funds_summary,
            "parse_coindcx_statement_csv": parse_coindcx_statement_csv,
            "fetch_live_funding_rate": fetch_live_funding_rate,
            "calculate_daily_box_levels": calculate_daily_box_levels,
            "migrate_v46_parity_and_upgrades_if_needed": migrate_v46_parity_and_upgrades_if_needed,
            "migrate_v47_active_manager_and_capital_opt2_if_needed": migrate_v47_active_manager_and_capital_opt2_if_needed,
            "migrate_v48_leverage_sync_and_live_canary_if_needed": migrate_v48_leverage_sync_and_live_canary_if_needed,
            "migrate_v49_rec_b_sl_reduction_if_needed": migrate_v49_rec_b_sl_reduction_if_needed,
            "migrate_v50_b1_1h200_all12_7x_if_needed": migrate_v50_b1_1h200_all12_7x_if_needed,
            "sync_autotrade_version_defaults_if_needed": sync_autotrade_version_defaults_if_needed,
            "fetch_coindcx_raw_pair_position_record": fetch_coindcx_raw_pair_position_record,
            "sync_coindcx_pair_leverage_before_order": sync_coindcx_pair_leverage_before_order,
            "run_live_order_canary_test": run_live_order_canary_test,
            "build_external_daemon_heartbeat": build_external_daemon_heartbeat,
            "publish_external_daemon_heartbeat": publish_external_daemon_heartbeat,
            "is_external_daemon_active": is_external_daemon_active,
            "get_cached_external_daemon_status": get_cached_external_daemon_status,
            "_trigger_bg_sheet_account_publish": _trigger_bg_sheet_account_publish,
            "get_git_commit_sha": get_git_commit_sha,
            "_load_mtf_coin_frames": _load_mtf_coin_frames,
            "_simulate_mtf_sync_portfolio": _simulate_mtf_sync_portfolio,
            "run_strategy_backtest": run_strategy_backtest,
        }
        cur_globals = globals()
        for obj in gc.get_objects():
            if isinstance(obj, types.FunctionType):
                fname = getattr(obj, "__name__", "")
                if fname in target_fns and obj is not target_fns[fname]:
                    try:
                        g = getattr(obj, "__globals__", None)
                        if isinstance(g, dict):
                            g.update(cur_globals)
                        obj.__code__ = target_fns[fname].__code__
                    except Exception:
                        pass
    except Exception:
        pass

    _PERSIST.pop("git_commit_sha_short", None)
    _PERSIST.pop("git_commit_sha_full", None)
    if _PERSIST.get("emergency_disarm_version") != _REQUIRED_DAEMON_VERSION:
        _PERSIST["emergency_disarm_version"] = _REQUIRED_DAEMON_VERSION
        _PERSIST["lock"] = _threading.Lock()
        _PERSIST["nat_pin_lock"] = _threading.Lock()
        global _COINDCX_SIGN_LOCK, _NAT_PIN_LOCK
        _COINDCX_SIGN_LOCK = _PERSIST["lock"]
        _NAT_PIN_LOCK = _PERSIST["nat_pin_lock"]
        _WALLET_BALANCE_CACHE["refreshing"] = False
        _ACTIVE_POSITIONS_CACHE["refreshing"] = False
        _PERSIST["last_nat_probe_ts"] = 0.0
        if not _PERSIST.get("session_verified"):
            _PERSIST["seen_coindcx_ips"] = []
            _WALLET_BALANCE_CACHE["data"] = None
            _WALLET_BALANCE_CACHE["last_good_live"] = None
            _ACTIVE_POSITIONS_CACHE["data"] = None
            _ACTIVE_POSITIONS_CACHE["last_ok_ts"] = 0.0
            # NEVER wipe active_trade_locks on cold import / version bump!
            # Pending CoinDCX limit orders and open live/paper positions rely on their locks
            # surviving restarts so post-fill TP/SL attachment and trailing exits never get orphaned.

    # Proactively warm live positions & wallet balance in background if not yet verified (Main live only),
    # or immediately publish verified live account state to Crypto_Trades_Journal so peer deployments stay synced!
    if not _is_paper_only_env():
        if _PERSIST.get("session_verified") and not _PERSIST.get("using_sheet_bridge"):
            _trigger_bg_sheet_account_publish(
                wallet_data=_WALLET_BALANCE_CACHE.get("data"),
                positions_data=_ACTIVE_POSITIONS_CACHE.get("data"),
            )
        if not _PERSIST.get("session_verified") or not _ACTIVE_POSITIONS_CACHE.get("data"):
            _trigger_bg_wallet_refresh()
            _trigger_bg_positions_refresh()

    try:
        import importlib as _il
        if "sheets_logger" in _sys.modules:
            _il.reload(_sys.modules["sheets_logger"])
        if "strategies" in _sys.modules:
            _il.reload(_sys.modules["strategies"])
        if "signal_monitor" in _sys.modules:
            _il.reload(_sys.modules["signal_monitor"])
    except Exception as _rel_e:
        print(f"[Module Hot-Reload Notice]: {_rel_e}")


_upgrade_all_in_memory_functions_and_disarm()
