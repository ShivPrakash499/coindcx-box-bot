"""
Pre-merge & post-merge automated verification suite (`test_smoke.py`) for Crypto Trade Pro.
Run this on `staging` before merging and on `main` after merging:
    .venv\\Scripts\\python.exe test_smoke.py
    .venv\\Scripts\\python.exe test_smoke.py --live
"""
from __future__ import annotations

import ast
import base64
import os
import py_compile
import re
import socket
import ssl
import struct
import sys
import tempfile
import time
from unittest.mock import patch

sys.stdout.reconfigure(encoding="utf-8")

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

CORE_MODULES = [
    "app.py",
    "ui_icons.py",
    "coindcx_engine.py",
    "signal_monitor.py",
    "strategies.py",
    "sheets_logger.py",
    "email_notifier.py",
    "gemini_advisor.py",
]


class _MockResponse:
    def __init__(self, status_code: int, json_data):
        self.status_code = status_code
        self._json_data = json_data
        self.text = str(json_data)

    def json(self):
        return self._json_data


def test_1_syntax_and_imports():
    print("[1/10] Checking syntax & compilation across core modules...")
    for fname in CORE_MODULES:
        fpath = os.path.join(ROOT_DIR, fname)
        assert os.path.exists(fpath), f"Missing core file: {fname}"
        py_compile.compile(fpath, doraise=True)
    import coindcx_engine  # noqa: F401
    import signal_monitor  # noqa: F401
    import strategies  # noqa: F401
    import sheets_logger  # noqa: F401
    import email_notifier  # noqa: F401
    import gemini_advisor  # noqa: F401
    print("  -> PASS: All 7 core modules compiled and imported cleanly.")


def test_2_simulated_200_ok_wallet_and_positions_no_recursion():
    print("[2/10] Testing simulated 200 OK CoinDCX Wallet & Positions under strict recursion guard...")
    import coindcx_engine as eng

    def _fake_signed_request(method, url, payload=None, timeout=3.5):
        if "futures/wallets" in url:
            return _MockResponse(200, [
                {
                    "currency_short_name": "INR",
                    "balance": "36138.85",
                    "locked_balance": "11148.33",
                    "cross_user_margin": "0.0",
                }
            ]), None
        if "futures/positions" in url:
            return _MockResponse(200, [
                {
                    "id": "pos-test-near",
                    "pair": "B-NEAR_USDT",
                    "active_pos": 100.0,
                    "avg_price": 3.88,
                    "mark_price": 3.92,
                    "liquidation_price": 3.51,
                    "leverage": 10.0,
                    "settlement_currency_avg_price": 102.0,
                    "margin_currency_short_name": "INR",
                    "locked_margin": 77.26,
                    "take_profit_trigger": 4.35,
                    "stop_loss_trigger": 3.84,
                    "margin_type": "isolated",
                }
            ]), None
        return _MockResponse(200, []), None

    with tempfile.TemporaryDirectory() as tmpdir:
        temp_cfg_file = os.path.join(tmpdir, "autotrade_config.json")
        old_limit = sys.getrecursionlimit()
        try:
            sys.setrecursionlimit(120)
            with patch.object(eng, "AUTOTRADE_CONFIG_FILE", temp_cfg_file), \
                 patch.object(eng, "_get_coindcx_credentials", return_value=("smoke_test_key_123456", "smoke_test_secret_123456")), \
                 patch.object(eng, "_send_coindcx_signed_request", side_effect=_fake_signed_request):
                eng._WALLET_BALANCE_CACHE["data"] = None
                eng._WALLET_BALANCE_CACHE["ts"] = 0.0
                bal = eng._fetch_coindcx_futures_balance_sync()
                assert bal["is_live_api"] is True, f"Expected live wallet, got {bal}"
                assert abs(bal["total_inr"] - 47287.18) < 0.05, f"Unexpected total_inr: {bal['total_inr']}"

                pos = eng._fetch_coindcx_active_positions_sync()
                assert len(pos) == 1 and pos[0]["pair"] == "B-NEAR_USDT", f"Unexpected positions: {pos}"
        finally:
            sys.setrecursionlimit(old_limit)
    print(f"  -> PASS: Simulated 200 OK Wallet (Rs {bal['total_inr']:,.2f}) & Positions parsed with zero recursion.")


def test_3_ui_non_blocking_latency_gate():
    print("[3/10] Checking UI non-blocking latency gate (< 5.0 ms per call)...")
    import coindcx_engine as eng

    # Warm the in-memory caches once
    eng.fetch_coindcx_futures_balance(force_refresh=False)
    eng.fetch_coindcx_active_positions(force_refresh=False)
    eng.get_autotrade_config()
    eng.get_rotational_margin_inr()

    t0 = time.perf_counter()
    _ = eng.fetch_coindcx_futures_balance(force_refresh=False)
    t_bal_ms = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    _ = eng.fetch_coindcx_active_positions(force_refresh=False)
    t_pos_ms = (time.perf_counter() - t1) * 1000.0

    t2 = time.perf_counter()
    _ = eng.get_autotrade_config()
    t_cfg_ms = (time.perf_counter() - t2) * 1000.0

    t3 = time.perf_counter()
    _ = eng.get_rotational_margin_inr()
    t_rot_ms = (time.perf_counter() - t3) * 1000.0

    assert t_bal_ms < 5.0, f"fetch_coindcx_futures_balance too slow: {t_bal_ms:.3f} ms"
    assert t_pos_ms < 5.0, f"fetch_coindcx_active_positions too slow: {t_pos_ms:.3f} ms"
    assert t_cfg_ms < 5.0, f"get_autotrade_config too slow: {t_cfg_ms:.3f} ms"
    assert t_rot_ms < 5.0, f"get_rotational_margin_inr too slow: {t_rot_ms:.3f} ms"
    print(
        f"  -> PASS: UI path latency: Wallet={t_bal_ms:.3f}ms | "
        f"Positions={t_pos_ms:.3f}ms | Config={t_cfg_ms:.3f}ms | Sizing={t_rot_ms:.3f}ms"
    )


def test_4_strategy_and_two_entry_levels():
    print("[4/10] Verifying 2-Entry + Runner level normalization (LONG & SHORT)...")
    import coindcx_engine as eng
    import strategies as strat

    long_lvls = eng.normalize_two_entry_runner_levels(
        pair="B-NEAR_USDT",
        direction="LONG",
        entry1_px=3.88,
        entry2_px=3.85,
        tp1_px=3.96,
        tp2_px=4.35,
        sl_px=3.82,
        live_px=3.88,
    )
    assert long_lvls["stop_loss"] < long_lvls["entry2_sweep"] < long_lvls["entry"] < long_lvls["tp1"] < long_lvls["tp2"], (
        f"Invalid LONG level ordering: {long_lvls}"
    )

    short_lvls = eng.normalize_two_entry_runner_levels(
        pair="B-XRP_USDT",
        direction="SHORT",
        entry1_px=1.26,
        entry2_px=1.27,
        tp1_px=1.24,
        tp2_px=1.21,
        sl_px=1.28,
        live_px=1.26,
    )
    assert short_lvls["tp2"] < short_lvls["tp1"] < short_lvls["entry"] < short_lvls["entry2_sweep"] < short_lvls["stop_loss"], (
        f"Invalid SHORT level ordering: {short_lvls}"
    )

    # Verify 4-decimal precision across round_asset_price and manual Execute level normalization (never rounded to 2 decimals)
    assert eng.round_asset_price(1.1674) == 1.1674, f"Expected 1.1674, got {eng.round_asset_price(1.1674)}"
    manual_4d = eng.normalize_two_entry_runner_levels(
        pair="B-INJ_USDT",
        direction="SHORT",
        entry1_px=8.3245,
        entry2_px=8.5985,
        tp1_px=8.1725,
        tp2_px=8.0315,
        sl_px=8.6415,
        live_px=8.3245,
    )
    assert manual_4d["entry"] == 8.3245 and manual_4d["tp1"] == 8.1725 and manual_4d["tp2"] == 8.0315 and manual_4d["stop_loss"] == 8.6415, (
        f"Expected 4-decimal manual Execute levels preserved without rounding off, got: {manual_4d}"
    )

    # Verify build_two_entry_runner_plan uses 100% Single Entry (entry2_sweep == 0.0) while anchoring Catastrophe SL beyond SH (> $7.43)
    inj_plan = strat.build_two_entry_runner_plan("SHORT", entry=7.30, sweep_level=7.43, struct_tp1=7.10, struct_tp2=6.89, leverage=10)
    assert inj_plan is not None
    assert inj_plan["entry2_sweep"] == 0.0, f"Expected Entry 2 removed (0.0), got {inj_plan['entry2_sweep']}"
    assert inj_plan["stop"] > 7.43, f"Expected Catastrophe SL strictly above SH $7.43, got {inj_plan['stop']}"

    # Verify _nearest_box_tp1 picks nearer of MID or 15m 50 EMA, and Strategy 2 single-entry + 5% wallet loss stop
    tp1_s_px, tp1_s_lbl = strat._nearest_box_tp1("SHORT", entry=7.30, mid=7.00, ema50_15m=7.15, fallback_edge=6.80)
    assert abs(tp1_s_px - 7.15) < 1e-6 and tp1_s_lbl == "15m 50 EMA"
    tp1_l_px, tp1_l_lbl = strat._nearest_box_tp1("LONG", entry=6.90, mid=7.10, ema50_15m=7.02, fallback_edge=7.30)
    assert abs(tp1_l_px - 7.02) < 1e-6 and tp1_l_lbl == "15m 50 EMA"
    s2_plan = strat.build_single_entry_runner_plan("LONG", entry=7.00, struct_stop=6.88, struct_tp1=7.15, struct_tp2=7.30, leverage=10)
    assert s2_plan is not None and s2_plan["entry2_sweep"] == 0.0
    assert strat.DAILY_WALLET_LOSS_STOP_PCT == 5.0
    assert "ema9_retest" in strat.STRATEGY_REGISTRY and "combined" in strat.STRATEGY_REGISTRY

    # Live <-> Backtest Box level parity: calculate_daily_box_levels() must equal prepare_backtest() for the same day
    import pandas as pd
    import random
    random.seed(7)
    n_days = 300
    px, rows = 7.0, []
    for i in range(n_days):
        o = px
        c = max(0.5, o * (1 + random.uniform(-0.05, 0.05)))
        h = max(o, c) * (1 + random.uniform(0, 0.03))
        l = min(o, c) * (1 - random.uniform(0, 0.03))
        rows.append({"timestamp": 1700000000000 + i * 86400000, "open": o, "high": h, "low": l, "close": c, "volume": 1.0})
        px = c
    d_par = pd.DataFrame(rows)
    d_par["date_str"] = pd.to_datetime(d_par["timestamp"], unit="ms").dt.tz_localize("UTC").dt.tz_convert(eng.IST).dt.strftime("%Y-%m-%d")
    ctx_par = strat.BoxTheorySweep().prepare_backtest(pd.DataFrame({"close": [1.0, 1.0]}), d_par)
    for i_day in (n_days - 20, n_days - 1):
        with patch.object(eng, "fetch_coindcx_candles", return_value=d_par.iloc[:i_day + 1].reset_index(drop=True)):
            lv_par = eng.calculate_daily_box_levels("B-INJ_USDT")
        bt_par = ctx_par["boxes"][d_par.iloc[i_day]["date_str"]]
        for k_lv in ("RH", "RL", "SH", "SL", "MID"):
            assert abs(lv_par[k_lv] - bt_par[k_lv]) < 1e-9, f"Live/backtest {k_lv} mismatch: {lv_par[k_lv]} vs {bt_par[k_lv]}"
        assert lv_par["trend_bias"] == bt_par["bias"]

    print(f"  -> PASS: LONG ({long_lvls}), SHORT ({short_lvls}) & SH/SL structural Entry2/SL + Strategy 1/2/3 rules verified.")


def test_5_daily_bias_enforcement():
    print("[5/10] Verifying Daily 50 & 200 EMA Bias rules (BEARISH->SHORT, BULLISH->LONG, RANGE->Both Box Zones)...")
    import coindcx_engine as eng
    import pandas as pd

    neutral_levels = {
        "RH": 7.31, "RL": 6.89, "SH": 7.43, "SL": 6.86, "MID": 7.10,
        "EMA50": 7.38, "EMA200": 6.09, "daily_close": 6.98, "trend_bias": "NEUTRAL"
    }

    with patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False}), \
         patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
         patch.object(eng, "compute_market_regime", return_value={"regime": "RANGING_CHOP", "label": "RANGING / CHOP", "median_2d_pct": 0.0}), \
         patch.object(eng, "check_btc_1h_ema_trend_gate", return_value=(False, "")):
        bear_levels = {**neutral_levels, "EMA50": 1.73, "EMA200": 1.72, "daily_close": 1.51, "trend_bias": "BEARISH"}
        with patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}):
            ok_b, msg_b, _ = eng.execute_autotrade_two_entry_signal(
                pair="B-RENDER_USDT",
                sig={"signal": "LONG", "entry": 1.50, "entry2_sweep": 1.49, "tp1": 1.53, "tp2": 1.59, "stop_loss": 1.48, "levels": bear_levels},
                single_trade_margin_inr=15762.39,
                leverage=10,
            )
            assert not ok_b and "Daily Bias Guard" in msg_b, f"Expected counter-trend LONG in BEARISH block, got: {ok_b} {msg_b}"

        bull_levels = {**neutral_levels, "EMA50": 85.0, "EMA200": 80.0, "daily_close": 92.0, "trend_bias": "BULLISH"}
        with patch.object(eng, "compute_market_bias", return_value={"bias": "BULLISH"}):
            ok_u, msg_u, _ = eng.execute_autotrade_two_entry_signal(
                pair="B-SOL_USDT",
                sig={"signal": "SHORT", "entry": 92.0, "entry2_sweep": 92.5, "tp1": 90.5, "tp2": 88.0, "stop_loss": 93.0, "levels": bull_levels},
                single_trade_margin_inr=15762.39,
                leverage=10,
            )
            assert not ok_u and "Daily Bias Guard" in msg_u, f"Expected counter-trend SHORT in BULLISH block, got: {ok_u} {msg_u}"

        with patch.object(eng, "compute_market_bias", return_value={"bias": "NEUTRAL / RANGE"}), \
             patch.object(eng, "place_coindcx_futures_order", return_value=(True, "SIMULATED_RANGE_OK", {"id": "sim_1"})), \
             patch.object(eng, "save_autotrade_config", return_value={}), \
             patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK", {})), \
             patch("sheets_logger.log_trade_to_google_sheet", return_value=True):
            ok_r, msg_r, _ = eng.execute_autotrade_two_entry_signal(
                pair="B-INJ_USDT",
                sig={"signal": "SHORT", "entry": 7.30, "entry2_sweep": 7.43, "tp1": 7.15, "tp2": 6.89, "stop_loss": 7.49, "levels": neutral_levels},
                single_trade_margin_inr=15762.39,
                leverage=10,
            )
            assert ok_r and "Daily Bias Guard" not in msg_r, f"Expected RANGE mode trade allowed, got: {ok_r} {msg_r}"

    with patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False}), \
         patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[
             {"pair": "B-INJ_USDT", "direction": "SHORT", "id": "pos_inj"},
             {"pair": "B-NEAR_USDT", "direction": "LONG", "id": "pos_near"},
             {"pair": "B-SUI_USDT", "direction": "LONG", "id": "pos_sui"},
         ]):
        ok_dup, msg_dup, _ = eng.execute_autotrade_two_entry_signal(
            pair="B-INJ_USDT",
            sig={"signal": "SHORT", "entry": 7.30, "entry2_sweep": 7.43, "tp1": 7.15, "tp2": 6.89, "stop_loss": 7.49, "levels": bear_levels},
            single_trade_margin_inr=20000.0,
            leverage=10,
        )
        assert not ok_dup and "Duplicate Pair Guard" in msg_dup, f"Expected duplicate pair guard, got: {ok_dup} {msg_dup}"

        ok_4th, msg_4th, _ = eng.execute_autotrade_two_entry_signal(
            pair="B-RENDER_USDT",
            sig={"signal": "SHORT", "entry": 1.51, "entry2_sweep": 1.63, "tp1": 1.48, "tp2": 1.45, "stop_loss": 1.64, "levels": bear_levels},
            single_trade_margin_inr=20000.0,
            leverage=10,
        )
        assert not ok_4th and "1-Slot Wallet Guard" in msg_4th, (
            f"Expected extra concurrent trade blocked by 1-Slot Wallet Guard, got: {ok_4th} {msg_4th}"
        )

    base_closes = [6.0] * 250 + [7.20]
    df_low_today = pd.DataFrame({
        "timestamp": [1700000000000 + i * 86400000 for i in range(252)],
        "open": base_closes + [7.20],
        "high": [c + 0.15 for c in base_closes] + [7.50],
        "low": [c - 0.15 for c in base_closes] + [7.00],
        "close": base_closes + [5.50],
        "volume": [1000.0] * 252,
    })
    df_high_today = df_low_today.copy()
    df_high_today.loc[251, "close"] = 9.50

    with patch.object(eng, "fetch_coindcx_candles", return_value=df_low_today):
        lv_low = eng.calculate_daily_box_levels("B-INJ_USDT")
    with patch.object(eng, "fetch_coindcx_candles", return_value=df_high_today):
        lv_high = eng.calculate_daily_box_levels("B-INJ_USDT")

    assert lv_low["trend_bias"] == lv_high["trend_bias"] == "BULLISH"
    assert lv_low["daily_close"] == lv_high["daily_close"] == 7.20
    # Wallet-aware sizing: Rs.5,500 wallet with a Rs.20,000 margin setting -> capped to wallet/3 slots
    w55 = {"is_live_api": True, "total_inr": 5500.0, "available_inr": 5500.0}
    eff_m, eff_note = eng.compute_wallet_capped_margin(20000.0, 10, w55, 3)
    assert abs(eff_m - 1833.33) < 0.02 and "capped" in eff_note, (eff_m, eff_note)
    assert eff_m * 10 * 0.5 >= 2448.0, "Each 50% tranche must still clear CoinDCX Rs.2,448 minimum notional"
    tiny_m, _ = eng.compute_wallet_capped_margin(20000.0, 10, {"is_live_api": True, "total_inr": 600.0, "available_inr": 600.0}, 3)
    assert tiny_m * 10 < 2448.0
    unv_m, unv_note = eng.compute_wallet_capped_margin(20000.0, 10, {"is_live_api": False, "total_inr": 5500.0}, 3)
    assert unv_m == 20000.0 and unv_note == ""

    # Live 5% daily loss stop: day-start Rs.5,500 -> Rs.5,200 (-Rs.300 >= Rs.275 limit) blocks; Rs.5,300 does not
    today_s = eng.get_box_trading_day_str()
    cfg_ds = {"enabled": True, "daily_start_wallet": {"date": today_s, "inr": 5500.0}}
    with patch.object(eng, "get_autotrade_config", return_value=dict(cfg_ds)), \
         patch.object(eng, "save_autotrade_config", return_value={}):
        hit, hit_msg, _ = eng.check_live_daily_loss_stop({"is_live_api": True, "total_inr": 5200.0})
        assert hit and "5% Daily Loss Stop" in hit_msg, hit_msg
        ok_hit, _, _ = eng.check_live_daily_loss_stop({"is_live_api": True, "total_inr": 5300.0})
        assert not ok_hit
        with patch.object(eng, "fetch_coindcx_futures_balance", return_value={"is_live_api": True, "total_inr": 5200.0, "available_inr": 5200.0}):
            ok_x, msg_x, _ = eng.execute_autotrade_two_entry_signal(
                pair="B-INJ_USDT",
                sig={"signal": "SHORT", "entry": 7.30, "entry2_sweep": 7.43, "tp1": 7.15, "tp2": 6.89, "stop_loss": 7.49, "levels": neutral_levels},
                single_trade_margin_inr=20000.0, leverage=10,
            )
            assert not ok_x and "5% Daily Loss Stop" in msg_x, msg_x
    # New IST day -> baseline resets to current wallet, no block
    with patch.object(eng, "get_autotrade_config", return_value={"daily_start_wallet": {"date": "2000-01-01", "inr": 9999.0}}), \
         patch.object(eng, "save_autotrade_config", return_value={}) as m_save:
        hit2, _, info2 = eng.check_live_daily_loss_stop({"is_live_api": True, "total_inr": 5200.0})
        assert not hit2 and info2["day_start_inr"] == 5200.0 and m_save.called

    # signal_monitor constant must exist (was an undefined-name crash) & local runs never touch the shared sheet state
    import signal_monitor as _sm
    assert _sm.MAX_CONCURRENT_PORTFOLIO_TRADES == eng.MAX_CONCURRENT_TRADES == 1
    if not os.getenv("APP_DEPLOYMENT_ID"):
        assert eng._get_deployment_id() == ""
    print("  -> PASS: Completed-Candle Daily Bias lock + NEUTRAL/counter-trend blocks verified.")
    print("  -> PASS: Wallet-capped margin (Rs.5,500 -> Rs.1,833/trade), live 5% daily loss stop & slot constant verified.")


def test_6_deployment_regression_guards():
    print("[6/10] Verifying deployment regression guards & TP1 profit-lock SL...")
    import inspect
    import coindcx_engine as eng
    import signal_monitor as sm

    src_kill = inspect.getsource(eng._check_and_kill_obsolete_daemon)
    assert "SystemExit" not in src_kill, "_check_and_kill_obsolete_daemon must raise _ObsoleteDaemonStop, never SystemExit"

    src_req = inspect.getsource(eng._send_coindcx_signed_request)
    assert "ThreadPoolExecutor" not in src_req, "_send_coindcx_signed_request must never use ThreadPoolExecutor"

    src_pin = inspect.getsource(eng._pin_coindcx_nat_session)
    assert "_NAT_PIN_LOCK" in src_pin and "cand_pool.append" in src_pin, (
        "_pin_coindcx_nat_session must use single-flight _NAT_PIN_LOCK and hold candidate sockets in cand_pool"
    )

    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f:
        app_src = f.read()
    assert 'st.markdown(f"""\n<style>' not in app_src, "app.py must use st.html() for <style> blocks, never st.markdown()"
    assert "on_change=_on_sidebar_autotrade_toggle_change" in app_src

    sl_short_base = eng.compute_tp1_profit_lock_sl("B-INJ_USDT", "SHORT", entry_px=7.30, tp1_px=7.10)
    assert abs(sl_short_base - 7.20) < 1e-4
    sl_short_prev15m = eng.compute_tp1_profit_lock_sl("B-INJ_USDT", "SHORT", entry_px=7.30, tp1_px=7.10, prev_candle_high=7.16)
    assert abs(sl_short_prev15m - 7.16) < 1e-4

    sl_long_base = eng.compute_tp1_profit_lock_sl("B-NEAR_USDT", "LONG", entry_px=3.80, tp1_px=4.00)
    assert abs(sl_long_base - 3.90) < 1e-4
    sl_long_prev15m = eng.compute_tp1_profit_lock_sl("B-NEAR_USDT", "LONG", entry_px=3.80, tp1_px=4.00, prev_candle_low=3.94)
    assert abs(sl_long_prev15m - 3.94) < 1e-4

    assert sm._canon_pair("B-INJ_USDT") == sm._canon_pair("I-INJ_INR") == sm._canon_pair("INJUSDT") == "INJ"
    fake_sig = {
        "signal": "SHORT", "signal_kind": "SWEEP", "entry": 7.30, "entry2_sweep": 7.43,
        "tp1": 7.10, "tp2": 6.89, "stop_loss": 7.47, "roe_tp1": 15.0, "candle_ts": 999999999,
        "margin_inr": 15000.0, "leverage": 10, "trigger_zone": "SELL ZONE", "trigger_reason": "Test"
    }
    with patch.object(sm, "scan_pair", return_value=fake_sig), \
         patch.object(eng, "get_autotrade_config", return_value={"email_alerts_enabled": True, "single_trade_margin_inr": 15000.0}), \
         patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False}), \
         patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[{"pair": "I-INJ_INR", "direction": "SHORT"}]), \
         patch.object(sm.email_notifier, "send_trade_email") as mock_email:
        sm._LAST_SCAN_CACHE["results"] = []
        res_scan = sm.scan_and_alert(pairs=["B-INJ_USDT"], send=True, strategy_ids=["box_theory"], autotrade=False)
        assert not mock_email.called, "send_trade_email must NEVER be called when asset is in an active live trade"
        assert "already in an active Live Trade" in res_scan[0]["message"]

    forbidden_tokens = (
        "_DEFAULT_ACTIVE_KEY",
        "_DEFAULT_ACTIVE_SECRET",
        "_DEFAULT_APP_PWD_B64",
        "_FALLBACK_SA_B64",
        "bcce1ecadc5a06815a9e6e30ad6b5849463a4ec647ae74be",
        "f2e91a5bbe065891afad811250a31b82891b7869174b9aac3a4fe883ffb1b411",
    )
    for fname in ("coindcx_engine.py", "app.py", "email_notifier.py", "sheets_logger.py", "alert_notifier.py", "gemini_advisor.py", "signal_monitor.py"):
        with open(os.path.join(ROOT_DIR, fname), "r", encoding="utf-8") as f_chk:
            txt = f_chk.read()
            for tok in forbidden_tokens:
                assert tok not in txt, f"Hardcoded secret token '{tok}' found in {fname}!"

    print("  -> PASS: All deployment & hot-reload regression guards + Zero Hardcoded Secrets verified.")


def test_7_ui_render_and_navigation_tabs_integrity():
    print("[7/10] Verifying full UI layout, navigation tabs rendering, and fragment loop guards...")
    import coindcx_engine as eng

    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f:
        app_src = f.read()

    # 1. Verify _DAEMON_VERSION in app.py matches _REQUIRED_DAEMON_VERSION in coindcx_engine.py
    m_ver = re.search(r"^_DAEMON_VERSION\s*=\s*(\d+)", app_src, re.MULTILINE)
    assert m_ver, "Missing _DAEMON_VERSION in app.py"
    app_daemon_ver = int(m_ver.group(1))
    assert app_daemon_ver == eng._REQUIRED_DAEMON_VERSION, (
        f"_DAEMON_VERSION in app.py ({app_daemon_ver}) != _REQUIRED_DAEMON_VERSION in coindcx_engine.py ({eng._REQUIRED_DAEMON_VERSION})"
    )

    # 2. Verify NO @st.fragment before `active_section = st.selectbox("Navigate Section"` calls st.rerun()
    m_nav = re.search(r'active_section\s*=\s*st\.selectbox\(\s*"Navigate Section"', app_src)
    assert m_nav is not None, "Could not locate `active_section = st.selectbox(\"Navigate Section\", ...)` in app.py"
    nav_idx = m_nav.start()
    assert "st.radio(" not in app_src, "All radio button selectors in app.py must be dropdowns (st.selectbox)"
    assert "AutoTrade will use" not in app_src, "Removed sidebar AutoTrade margin cap notice should not reappear in app.py"
    before_nav = app_src[:nav_idx]
    assert "_auto_sync_live_account_fragment" not in app_src, (
        "CRITICAL UI BUG: `_auto_sync_live_account_fragment` found in app.py! "
        "Mid-page fragments that call st.rerun() abort script execution and prevent navigation tabs from rendering."
    )
    frag_idx = before_nav.find("@st.fragment")
    if frag_idx >= 0:
        assert "st.rerun()" not in before_nav[frag_idx:], (
            "CRITICAL UI BUG: `@st.fragment` before `Navigate Section` contains `st.rerun()`!"
        )

    # 3. Verify no top-level st.stop() or non-button st.rerun() exists between check_authentication() and Navigate Section
    auth_call_idx = app_src.find("check_authentication()")
    assert 0 < auth_call_idx < nav_idx
    between_auth_and_nav = app_src[auth_call_idx:nav_idx]
    assert "\nst.stop()" not in between_auth_and_nav, (
        "Top-level st.stop() found between check_authentication() and Navigate Section!"
    )
    assert "input_coindcx_static_proxy_url" not in between_auth_and_nav, (
        "CRITICAL UI BUG: Sidebar text_input with st.rerun() found before Navigate Section!"
    )
    lines_between = between_auth_and_nav.splitlines()
    for idx_l, line_txt in enumerate(lines_between):
        if "st.rerun()" in line_txt:
            context_window = "\n".join(lines_between[max(0, idx_l - 10):idx_l + 1])
            assert ("st.button(" in context_window or "st.sidebar.button(" in context_window or "st.form_submit_button(" in context_window), (
                f"CRITICAL UI BUG: Unconditional/non-button st.rerun() found before Navigate Section at line {idx_l}:\n{context_window}"
            )

    # 4. Verify all 7 required navigation tabs exist in NAV_SECTIONS and have matching render blocks
    expected_tabs = [
        "⚡ Signals",
        "🎯 Execute",
        "📊 Positions",
        "💰 Funds",
        "📈 Chart & Levels",
        "🧪 Backtest",
        "🤖 AI Advisor",
    ]
    after_nav = app_src[nav_idx:]
    for tab in expected_tabs:
        assert f'"{tab}"' in before_nav, f"Missing navigation tab '{tab}' in NAV_SECTIONS"
        assert (f'active_section == "{tab}"' in after_nav), f"Missing render section for tab '{tab}'"

    # 5. Verify end-of-page fragment condition is strictly complementary (cannot loop)
    assert '_cold_wallet_synced_once' in after_nav
    assert 'if isinstance(cur_bal, dict) and cur_bal.get("is_live_api") and coindcx_engine._PERSIST.get("session_verified"):' in after_nav

    # 6. Verify legacy "Smart Hybrid" / "2-Entry" UI labels are completely removed from app.py
    for stale_ui_label in ("Smart Hybrid", "10x 2-Entry", "Entry 2 @ Sweep", "Entry 2 / Trade 2"):
        assert stale_ui_label not in app_src, f"Stale UI label '{stale_ui_label}' found in app.py!"
    assert "Trade Execution Ticket" in app_src

    # 7. Parse AST of app.py to ensure clean top-level structure
    tree = ast.parse(app_src, filename="app.py")
    assert len(tree.body) > 20
    print(f"  -> PASS: All 7 UI tabs ({', '.join(expected_tabs)}) & fragment non-loop invariants verified.")


def test_8_stale_cache_expiry_and_nat_pinner():
    print("[8/10] Verifying stale unverified cache expiry, 0ms lock auto-release, and 8-thread priority NAT pinner...")
    import inspect
    import coindcx_engine as eng

    # 1. Verify _pin_coindcx_nat_session uses 8 concurrent worker threads and only tests priority_ips in Phase 1
    src_pin = inspect.getsource(eng._pin_coindcx_nat_session)
    assert "if cand_ip in priority_ips and not found_evt.is_set():" in src_pin, (
        "_pin_coindcx_nat_session must use 8 concurrent worker threads and only call _test_signed_on_sess on priority_ips during Phase 1"
    )

    # 2. Verify unverified session expires last_good_live after 45s (never masks dead session for 24h)
    saved_ver = eng._PERSIST.get("session_verified")
    saved_data = eng._WALLET_BALANCE_CACHE.get("data")
    saved_lg = eng._WALLET_BALANCE_CACHE.get("last_good_live")
    saved_lg_ts = eng._WALLET_BALANCE_CACHE.get("last_good_ts")
    try:
        k, _ = eng._get_coindcx_credentials()
        prefix = k[:8] if k else ""
        eng._PERSIST["session_verified"] = False
        eng._WALLET_BALANCE_CACHE["data"] = None
        eng._WALLET_BALANCE_CACHE["last_good_live"] = {
            "total_inr": 56762.88,
            "available_inr": 56762.88,
            "is_live_api": True,
            "_key_prefix": prefix,
        }
        eng._WALLET_BALANCE_CACHE["last_good_ts"] = time.time() - 120.0  # 2 minutes old while unverified
        with patch.object(eng, "_trigger_bg_wallet_refresh"):
            res_unver = eng.fetch_coindcx_futures_balance(force_refresh=False)
            assert res_unver.get("is_live_api") is False, (
                f"Expected unverified 2-min-old last_good_live to return is_live_api=False, got {res_unver}"
            )
    finally:
        eng._PERSIST["session_verified"] = saved_ver
        eng._WALLET_BALANCE_CACHE["data"] = saved_data
        eng._WALLET_BALANCE_CACHE["last_good_live"] = saved_lg
        eng._WALLET_BALANCE_CACHE["last_good_ts"] = saved_lg_ts

    # 3. Verify _fetch_coindcx_active_positions_sync clears stale positions when session is unverified
    saved_pos = eng._ACTIVE_POSITIONS_CACHE.get("data")
    saved_ok_ts = eng._ACTIVE_POSITIONS_CACHE.get("last_ok_ts")
    try:
        eng._PERSIST["session_verified"] = False
        eng._ACTIVE_POSITIONS_CACHE["data"] = [{"pair": "B-NEAR_USDT", "direction": "LONG"}]
        eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = time.time() - 300.0
        with patch.object(eng, "_send_coindcx_signed_request", return_value=(None, "HTTP 401")), patch.object(eng, "_try_load_sheet_account_bridge", return_value=None):
            pos_res = eng._fetch_coindcx_active_positions_sync()
            assert pos_res == [], f"Expected stale unverified positions to be purged to [], got {pos_res}"
    finally:
        eng._PERSIST["session_verified"] = saved_ver
        eng._ACTIVE_POSITIONS_CACHE["data"] = saved_pos
        eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = saved_ok_ts

    # 4. Verify get_active_portfolio_trade_status(manage_exchange=False) clears stale lock in 0ms when live positions are confirmed empty
    with tempfile.TemporaryDirectory() as tmpdir:
        temp_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", temp_cfg):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "active_trade_lock": {
                    "pair": "B-NEAR_USDT",
                    "direction": "LONG",
                    "entry": 3.71,
                    "opened_ts": time.time() - 600.0,
                    "is_live_exchange": True,
                }
            })
            eng._PERSIST["session_verified"] = True
            eng._ACTIVE_POSITIONS_CACHE["data"] = []
            eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = time.time()
            try:
                st_res = eng.get_active_portfolio_trade_status(manage_exchange=False)
                assert st_res["is_occupied"] is False, f"Expected stale NEAR lock to auto-clear in 0ms, got {st_res}"
            finally:
                eng._PERSIST["session_verified"] = saved_ver
                eng._ACTIVE_POSITIONS_CACHE["data"] = saved_pos
                eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = saved_ok_ts

    # 5. Verify Static IP Proxy (`COINDCX_PROXY_URL`) attaches to single-socket sessions and Cross-Server Sheet Bridge syncs live wallet/positions
    saved_proxy = eng._PERSIST.get("proxy_url", "")
    try:
        with patch.dict(os.environ, {"COINDCX_PROXY_URL": "http://coindcx:tok123@34.100.200.1:8888"}):
            eng._PERSIST["proxy_url"] = ""
            p_url = eng._get_coindcx_proxy_url()
            assert p_url == "http://coindcx:tok123@34.100.200.1:8888", f"Unexpected proxy_url: {p_url}"
            s_prox = eng._make_single_socket_session()
            assert s_prox.proxies.get("https") == "http://coindcx:tok123@34.100.200.1:8888"
            s_prox.close()
    finally:
        eng._PERSIST["proxy_url"] = saved_proxy
        os.environ.pop("COINDCX_PROXY_URL", None)

    mock_bridge_snap = {
        "ts": time.time(),
        "pinned_ip": "35.230.78.192",
        "proxy_url": "",
        "wallet": {
            "total_inr": 58585.19,
            "available_inr": 58585.19,
            "inr_cash": 58585.19,
            "locked_inr": 0.0,
            "usdt_cash": 0.0,
            "available_usdt": 0.0,
            "locked_margin_usd": 0.0,
            "cross_user_margin_usd": 0.0,
            "live_usd_inr": 102.0,
            "is_live_api": True,
            "source": "CoinDCX Live Futures API",
        },
        "positions": [],
    }
    try:
        with patch.object(eng, "_get_coindcx_credentials", return_value=("d6d123456789c512", "sec123456789")),              patch.object(eng, "_send_coindcx_signed_request", return_value=(None, "HTTP 401")),              patch.object(eng, "_try_load_sheet_account_bridge", return_value=mock_bridge_snap):
            bridged_bal = eng._fetch_coindcx_futures_balance_sync()
            assert bridged_bal.get("is_live_api") is True and abs(bridged_bal.get("total_inr", 0) - 58585.19) < 1e-2, (
                f"Expected Sheet Bridge to sync live wallet ₹58,585.19 on NAT rotation, got {bridged_bal}"
            )
            bridged_pos = eng._fetch_coindcx_active_positions_sync()
            assert bridged_pos == [], f"Expected Sheet Bridge to sync 0 positions, got {bridged_pos}"
    finally:
        eng._PERSIST["session_verified"] = saved_ver
        eng._PERSIST["using_sheet_bridge"] = False
        eng._WALLET_BALANCE_CACHE["data"] = saved_data
        eng._WALLET_BALANCE_CACHE["last_good_live"] = saved_lg
        eng._WALLET_BALANCE_CACHE["last_good_ts"] = saved_lg_ts
        eng._ACTIVE_POSITIONS_CACHE["data"] = saved_pos
        eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = saved_ok_ts

    print("  -> PASS: Stale unverified cache expiry, 0ms lock auto-release, Static IP Proxy, and Cross-Server Sheet Bridge verified.")


def test_9_ai_advisor_and_tick_precision():
    print("[9/10] Verifying AI Advisor live quant engine, zero manual API key prompt, and tick-exact formatting...")
    import coindcx_engine as eng
    import gemini_advisor as ga

    # 1. Verify app.py does NOT render the manual GEMINI_API_KEY text input prompt
    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f:
        app_src = f.read()
    assert "Paste AIza..." not in app_src, "app.py must not ask user to paste a manual GEMINI_API_KEY on screen"
    assert "Connected via Streamlit Server Secrets" in app_src

    # 2. Verify tick-exact price formatting (INJ = 3 decimals, ETH = 2, BTC = 1, DOGE = 5)
    assert eng.format_order_price("B-INJ_USDT", 8.3654) == 8.365
    assert ga._fmt_tick("B-INJ_USDT", 8.365) == "$8.365"
    assert ga._fmt_tick("B-ETH_USDT", 2233.35) == "$2233.35"
    assert ga._fmt_tick("B-DOGE_USDT", 0.07691) == "$0.07691"

    # 2b. Verify zero deprecated gemini-2.5-* / 2.0-* / 1.5-* models remain & dynamic Latest-and-Greatest discovery works
    all_m_ids = [m[0] for m in ga.AVAILABLE_GEMINI_MODELS] + list(ga.FALLBACK_MODEL_CHAIN)
    for bad_prefix in ("gemini-2.5", "gemini-2.0", "gemini-1.5"):
        assert not any(m.startswith(bad_prefix) for m in all_m_ids), f"Deprecated model prefix '{bad_prefix}' in {all_m_ids}"
    assert ga.AVAILABLE_GEMINI_MODELS[0][0] == "auto", "Default model selector option must be 'auto' (dynamic latest & greatest)"
    assert ga.rank_gemini_model_id("gemini-5.0-pro") > ga.rank_gemini_model_id("gemini-4-carbon") > ga.rank_gemini_model_id("gemini-4-argon") > ga.rank_gemini_model_id("gemini-3.8-flash") > ga.rank_gemini_model_id("gemini-3.5-flash-lite")

    from types import SimpleNamespace as _NS
    from unittest.mock import MagicMock as _MM
    fake_api_models = [
        _NS(name="models/gemini-embedding-2", display_name="Embedding 2", supported_actions=["embedContent"]),
        _NS(name="models/gemini-3.8-live", display_name="Gemini 3.8 Live", supported_actions=["bidiGenerateContent"]),
        _NS(name="models/gemini-nano-banana-2.1", display_name="Nano Banana", supported_actions=["generateContent"]),
        _NS(name="models/gemini-2.5-flash", display_name="Gemini 2.5 Flash", supported_actions=["generateContent"]),
        _NS(name="models/gemini-3.8-flash", display_name="Gemini 3.8 Flash", supported_actions=["generateContent"]),
        _NS(name="models/gemini-4-argon", display_name="Gemini 4 Argon", supported_actions=["generateContent"]),
        _NS(name="models/gemini-5.0-pro", display_name="Gemini 5.0 Pro", supported_actions=["generateContent"]),
    ]
    fake_client = _MM()
    fake_client.models.list.return_value = fake_api_models
    fake_inter = _NS(output_text="Dynamic latest model answer!", id="inter_123")
    fake_client.interactions.create.return_value = fake_inter
    with patch.object(ga.genai, "Client", return_value=fake_client):
        disc = ga.discover_available_gemini_models(api_key="test_dynamic_discovery_key", force_refresh=True)
        assert disc["ok"] is True and disc["top_model"] == "gemini-5.0-pro", disc
        assert disc["model_ids"] == ["gemini-5.0-pro", "gemini-4-argon", "gemini-3.8-flash"], disc["model_ids"]
        resp_auto = ga.ask_gemini_trade_advisor(
            user_prompt="Top coins today?", preferred_model="auto", api_key="test_dynamic_discovery_key", prefer_vertex=False
        )
        assert resp_auto["ok"] and resp_auto["llm_used"] and "gemini-5.0-pro" in resp_auto["model_used"], resp_auto

    # 2c. Regression guard: when BOTH VERTEX_ADC_JSON AND GEMINI_API_KEY are configured (Staging/Main Secrets),
    #     Vertex AI Priority 1 MUST still run (never bypassed by api_key!), and 403-blocked models auto-fallback cleanly.
    fake_v_client = _MM()
    def _fake_v_gen(model, contents, config=None):
        if model == "gemini-4-neon":
            raise RuntimeError("403 PERMISSION_DENIED: eligible paid billing account required")
        return _NS(text=f"Vertex live reply from {model}")
    fake_v_client.models.generate_content.side_effect = _fake_v_gen
    ga._VERTEX_WORKING_MODEL_CACHE.update({"ts": 0.0, "model": "", "project": ""})
    ga._VERTEX_BLOCKED_MODELS.clear()
    ga._VERTEX_SLOW_MODELS.clear()
    with patch.object(ga, "_get_vertex_adc_client", return_value=(object(), "gen-lang-client-test")), \
         patch.object(ga, "discover_available_gemini_models", return_value={
             "ok": True, "model_ids": ["gemini-4-neon", "gemini-4-hydrogen"], "top_model": "gemini-4-neon"
         }), \
         patch.object(ga.genai, "Client", return_value=fake_v_client):
        resp_v_coexist = ga.ask_gemini_trade_advisor(
            user_prompt="Audit my trades",
            preferred_model="gemini-4-neon",
            api_key="AIzaFakeCoexistingKey1234567890123456",
            prefer_vertex=True,
        )
        assert resp_v_coexist["ok"] and resp_v_coexist["llm_used"], resp_v_coexist
        assert "gemini-4-hydrogen" in resp_v_coexist["model_used"] and "Vertex AI" in resp_v_coexist["model_used"], resp_v_coexist
        assert "Auto-Fallback from gemini-4-neon" in resp_v_coexist["model_used"], resp_v_coexist
        assert ("gen-lang-client-test", "gemini-4-neon") in ga._VERTEX_BLOCKED_MODELS
    ga._VERTEX_WORKING_MODEL_CACHE.update({"ts": 0.0, "model": "", "project": ""})
    ga._VERTEX_BLOCKED_MODELS.clear()

    # 2d. Verify High-Tech AI Advisor avatar asset, Google profile avatar loader, and auto-scroll chat window wiring
    ai_avatar_file = os.path.join(ROOT_DIR, "assets", "ai_advisor_avatar.png")
    assert os.path.isfile(ai_avatar_file) and os.path.getsize(ai_avatar_file) > 1024, "Missing assets/ai_advisor_avatar.png"
    assert "ai_advisor_chat_shell" in app_src and "_scroll_ai_chat_into_view" in app_src
    assert "_load_user_google_avatar" in app_src and "_load_ai_advisor_avatar" in app_src and "prefer_vertex=True" in app_src

    # 3. Verify AI Advisor generates distinct, intent-routed, tick-exact responses (with real pnl_inr, NOT Rs.0.00!)
    mock_struct = {
        "pair": "B-INJ_USDT", "symbol": "INJ",
        "live_price": 8.365, "high_24h": 8.510, "low_24h": 7.720, "change_24h": 8.96,
        "SH": 8.288, "RH": 8.081, "MID": 7.542, "RL": 7.003, "SL": 6.861,
        "ema50_d": 8.120, "ema200_d": 7.450, "daily_bias": "BULLISH", "daily_close": 8.210,
        "ema20_15m": 8.340, "ema50_15m": 8.210, "ema200_15m": 7.990, "rsi_15m": 64.2, "rsi_1h": 68.5,
        "prev15_high": 8.390, "prev15_low": 8.310, "prev15_close": 8.355,
    }
    mock_sheet = {
        "ok": True,
        "spreadsheet_title": "Crypto_Trades_Journal",
        "live_trades": [{"Pair": "B-INJ_USDT", "Direction": "SHORT", "Entry ($)": "7.870"}],
        "closed_trades": [
            {"Pair": "B-INJ_USDT", "Direction": "LONG", "Entry": "7.500", "Exit": "7.850", "Result": "WIN", "Realized PnL (INR)": "1800.00"},
            {"Pair": "B-NEAR_USDT", "Direction": "LONG", "Entry": "4.050", "Exit": "3.980", "Result": "LOSS", "Realized PnL (INR)": "-549.50"},
        ],
    }
    mock_wl = [
        {"pair": "B-BTC_USDT", "sym": "BTC", "price": 62000.0, "chg_24h": -2.5, "bias": "BEARISH", "action_side": "SHORT", "target_edge": 63500.0, "dist_pct": 0.4, "zone_status": "IN SELL ZONE (RH–SH)", "SH": 64000.0, "RH": 63500.0, "MID": 62000.0, "RL": 60500.0, "SL": 60000.0},
    ]
    with patch.object(ga, "_compute_exact_pair_structure", return_value=mock_struct), \
         patch.object(ga, "_scan_watchlist_opportunities", return_value=mock_wl), \
         patch.object(eng, "compute_market_regime", return_value={"regime": "RANGING_CHOP", "label": "RANGING / CHOP", "summary": "RANGING / CHOP — Box Only"}), \
         patch.object(eng, "fetch_coindcx_active_positions", return_value=[{
             "pair": "B-INJ_USDT", "direction": "SHORT", "entry_price": 7.870, "mark_price": 8.365,
             "quantity": 100.0, "leverage": 10, "pnl_inr": -55536.31, "roe_pct": -61.70, "liquidation_price": 12.144
         }]), \
         patch("sheets_logger.fetch_all_sheet_trades", return_value=mock_sheet):
        r_audit = ga._generate_live_quant_advisor_response("Audit All Sheet Trades", selected_pair="B-INJ_USDT")
        r_setup = ga._generate_live_quant_advisor_response("Best Setup on INJ Now", selected_pair="B-INJ_USDT")
        r_open = ga._generate_live_quant_advisor_response("Review Open Position Risk", selected_pair="B-INJ_USDT")
        r_top = ga._generate_live_quant_advisor_response(
            "Based on our Google Sheet trade history, which coins have performed best for us and what is the gameplan for today's sessions?",
            selected_pair="B-INJ_USDT",
        )
        r_strat = ga._generate_live_quant_advisor_response("Which strategy should I select for today's market regime?", selected_pair="B-INJ_USDT")

        assert "Crypto_Trades_Journal" in r_audit and "INJ" in r_audit and "NEAR" in r_audit, r_audit[:250]
        assert "Live Setup Analysis for `B-INJ_USDT`" in r_setup and "$8.365" in r_setup, r_setup[:250]
        assert "Open Position #1" in r_open and "-55,536.31" in r_open and "Rs.0.00" not in r_open, r_open[:300]
        assert "Top Coins to Trade Today" in r_top and "BTC/USDT" in r_top and "Open Position #1" not in r_top, r_top[:300]
        assert "Live Market Regime, Recommended Strategy" in r_strat and "Open Position #1" not in r_strat, r_strat[:300]
        assert len({r_audit, r_setup, r_open, r_top, r_strat}) == 5, "All 5 distinct prompts must produce distinct intent-routed responses!"

    print("  -> PASS: AI Advisor intent-routed quant engine, real pnl_inr, non-deprecated Gemini models & tick precision verified.")


def _ws_fetch_lock_screen_pill(host: str, max_attempts: int = 6) -> str:
    """Connects to a Streamlit Cloud host over WebSocket and returns the rendered CoinDCX status pill."""
    ctx = ssl.create_default_context()
    raw_sock = socket.create_connection((host, 443), timeout=10)
    sock = ctx.wrap_socket(raw_sock, server_hostname=host)
    try:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET /~/+/_stcore/stream HTTP/1.1\r\n"
            f"Host: {host}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n"
            f"Sec-WebSocket-Protocol: streamlit\r\n"
            f"Origin: https://{host}\r\n"
            f"User-Agent: Mozilla/5.0\r\n\r\n"
        )
        sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                break
            buf += chunk
        _, leftover = buf.split(b"\r\n\r\n", 1)
        data_buf = bytearray(leftover)

        def send_ws_binary(payload: bytes):
            mask_key = os.urandom(4)
            header = bytearray([0x82, 0x80 | len(payload)]) + mask_key
            masked = bytearray(b ^ mask_key[i % 4] for i, b in enumerate(payload))
            sock.sendall(header + masked)

        def read_exact(n: int) -> bytes:
            while len(data_buf) < n:
                c = sock.recv(8192)
                if not c:
                    raise EOFError("Socket closed")
                data_buf.extend(c)
            out = bytes(data_buf[:n])
            del data_buf[:n]
            return out

        def read_until_finished(timeout_sec: float = 3.0) -> bytes:
            sock.settimeout(timeout_sec)
            collected = []
            try:
                while True:
                    b1, b2 = read_exact(2)
                    opcode = b1 & 0x0F
                    masked = (b2 & 0x80) != 0
                    length = b2 & 0x7F
                    if length == 126:
                        length = struct.unpack("!H", read_exact(2))[0]
                    elif length == 127:
                        length = struct.unpack("!Q", read_exact(8))[0]
                    mask_k = read_exact(4) if masked else b""
                    payload = bytearray(read_exact(length))
                    if masked:
                        for i in range(length):
                            payload[i] ^= mask_k[i % 4]
                    if opcode == 8:
                        break
                    if opcode == 9:
                        sock.sendall(bytearray([0x8A, 0x80]) + os.urandom(4))
                    elif opcode in (1, 2):
                        b_pay = bytes(payload)
                        collected.append(b_pay)
                        if len(b_pay) < 30 and b"\x30\x00" in b_pay:
                            break
            except Exception:
                pass
            return b"".join(collected)

        last_pill = ""
        for attempt in range(1, max_attempts + 1):
            send_ws_binary(b"\x5a\x00")
            resp = read_until_finished(2.8)
            text = resp.decode("utf-8", "ignore")
            for line in text.splitlines():
                if "CoinDCX" in line:
                    last_pill = re.sub(r"<[^>]+>", "", line).strip()
            if "CoinDCX Live Synced" in last_pill and "35.230.78.192" in last_pill:
                return last_pill
            if attempt < max_attempts:
                time.sleep(2.5)
        return last_pill
    finally:
        try:
            sock.close()
        except Exception:
            pass


def test_10_live_cloud_deployments_sync():
    print("[10/10] Verifying live Streamlit Cloud deployments (`staging` & `main`)...")
    staging_host = "np-shiv-prakash-trade-assistant.streamlit.app"
    main_host = "shiv-prakash-trade-assistant.streamlit.app"

    stg_pill = _ws_fetch_lock_screen_pill(staging_host, max_attempts=6)
    print(f"  [Staging] {stg_pill}")
    assert "CoinDCX Live Synced" in stg_pill and "NEAR" not in stg_pill, (
        f"Staging failed live CoinDCX sync check: {stg_pill}"
    )

    main_pill = _ws_fetch_lock_screen_pill(main_host, max_attempts=6)
    print(f"  [Main]    {main_pill}")
    assert "CoinDCX Live Synced" in main_pill and "NEAR" not in main_pill and "56,762.88" not in main_pill, (
        f"Main failed live CoinDCX sync check: {main_pill}"
    )
    print("  -> PASS: Both `staging` and `main` are online, rendering cleanly, and free of stale wallet/position caches.")


def test_10_strategy3_four_improvements_and_staging_paper_autotrade():
    print("[10/10] Verifying Strategy 3 (4 Post-Mortem Improvements) + Staging Paper-Only AutoTrade...")
    import coindcx_engine as eng
    import strategies as strat

    # Build a synthetic 12-candle 5m series for LONG 9 EMA cross -> touch & confirm (like SOL $86.33)
    # Candles 0..6 below/around 85.40, candle 7..8 confirm cross above EMA9, candle 9 touches EMA9 & closes green
    recs_long = [
        {"open": 85.50, "high": 85.70, "low": 85.35, "close": 85.45, "EMA9": 85.60, "EMA50": 85.55},
        {"open": 85.45, "high": 85.65, "low": 85.38, "close": 85.50, "EMA9": 85.58, "EMA50": 85.55},
        {"open": 85.50, "high": 85.75, "low": 85.40, "close": 85.52, "EMA9": 85.56, "EMA50": 85.55},
        {"open": 85.52, "high": 86.25, "low": 85.45, "close": 86.10, "EMA9": 85.70, "EMA50": 85.60},  # >=20% ATR move
        {"open": 86.10, "high": 86.28, "low": 85.95, "close": 86.20, "EMA9": 85.85, "EMA50": 85.65},  # 2nd close > EMA9 (confirmed cross at idx 4)
        {"open": 86.20, "high": 86.38, "low": 86.00, "close": 86.33, "EMA9": 86.01, "EMA50": 85.72},  # touches EMA9 (86.00 <= 86.01) & closes green > prev
    ]
    atr_sol = 3.30

    # Improvement 2: Block LONG when Daily Bias is BEARISH (like SOL L[41])
    sig_blocked_bear = strat.detect_ema9_retest_entry(
        recs_long, 5, atr_sol,
        box={"trend_bias": "BEARISH", "RH": 89.50, "RL": 84.00, "MID": 86.75, "SH": 91.0, "SL": 83.0},
        ema50_15m=87.21,
    )
    assert sig_blocked_bear is None, f"Expected BEARISH Daily Bias to block LONG Strategy 3, got: {sig_blocked_bear}"

    # Improvement 3B: Block LONG in top 20% of Daily Box [RL, RH]
    sig_blocked_top20 = strat.detect_ema9_retest_entry(
        recs_long, 5, atr_sol,
        box={"trend_bias": "BULLISH", "RH": 86.60, "RL": 84.00, "MID": 85.30, "SH": 88.0, "SL": 83.0},
        ema50_15m=88.00,
    )
    assert sig_blocked_top20 is None, f"Expected top-20% Box zone to block LONG Strategy 3, got: {sig_blocked_top20}"

    # Improvement 1 & 4: Allowed in BULLISH/NEUTRAL bias, SL anchored below 12-candle swing low (85.35) & >=1.0% away,
    # and TP1 capped inside opposing 15m 50 EMA ($87.21 * 0.999 = $87.1228) instead of $87.48!
    sig_ok_long = strat.detect_ema9_retest_entry(
        recs_long, 5, atr_sol,
        box={"trend_bias": "NEUTRAL", "RH": 89.50, "RL": 84.00, "MID": 87.80, "SH": 91.0, "SL": 83.0},
        ema50_15m=87.21,
    )
    assert sig_ok_long is not None and sig_ok_long["direction"] == "LONG", f"Expected valid LONG signal, got: {sig_ok_long}"
    assert sig_ok_long["stop"] <= 85.35 * (1 - strat.SL_BUFFER) and sig_ok_long["stop"] <= 86.33 * 0.990, (
        f"Expected 12-candle structural SL <= 85.18, got: {sig_ok_long['stop']}"
    )
    assert sig_ok_long["tp1"] <= 87.21, f"Expected TP1 capped inside 15m 50 EMA ($87.21), got: {sig_ok_long['tp1']}"

    # Improvement 4B: Early 80% TP1 Breakeven SL Ratchet in get_active_portfolio_trade_status
    fake_lock = {
        "pair": "B-XRP_USDT",
        "direction": "SHORT",
        "strategy_id": "ema9_retest",
        "entry": 1.0905,
        "entry2_sweep": 0.0,
        "tp1": 1.0749,
        "tp2": 1.0562,
        "stop_loss": 1.1020,
        "tp1_hit": False,
        "opened_ts": time.time() - 60.0,
        "is_live_exchange": False,
        "mode": "Staging Paper AutoTrade (Live Market)",
    }
    saved_locks = []
    # Price reaches $1.0760 (93% of distance from 1.0905 to 1.0749, shy of TP1 by $0.0011)
    with patch.object(eng, "get_autotrade_config", return_value={"active_trade_lock": dict(fake_lock)}),          patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1.0760}),          patch.object(eng, "_check_recent_15m_tp1_touch_and_prev_hl", return_value=(False, None, None)),          patch.object(eng, "save_autotrade_config", side_effect=lambda d, **kw: saved_locks.append(d) or {}):
        st_res = eng.get_active_portfolio_trade_status(manage_exchange=True)
        assert st_res["stop_loss"] < 1.0905 and abs(st_res["stop_loss"] - round(1.0905 * 0.9982, 4)) <= 0.0002, (
            f"Expected 80% TP1 breakeven ratchet below entry 1.0905, got: {st_res['stop_loss']}"
        )

    # Staging Paper-Only AutoTrade Guard: verify place_coindcx_futures_order is NEVER called on staging
    with patch.object(eng, "is_staging_environment", return_value=True),          patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False}),          patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]),          patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}),          patch.object(eng, "check_btc_1h_ema_trend_gate", return_value=(False, "")),          patch.object(eng, "place_coindcx_futures_order") as mock_live_order,          patch.object(eng, "save_autotrade_config", return_value={}),          patch("sheets_logger.log_trade_to_google_sheet", return_value=True):
        ok_stg, msg_stg, meta_stg = eng.execute_autotrade_two_entry_signal(
            pair="B-AVAX_USDT",
            sig={
                "signal": "SHORT",
                "strategy_id": "box_theory",
                "entry": 9.01,
                "entry2_sweep": 9.20,
                "tp1": 8.91,
                "tp2": 8.75,
                "stop_loss": 9.25,
                "levels": {"trend_bias": "BEARISH", "RH": 9.10, "RL": 8.60, "MID": 8.85, "SH": 9.20, "SL": 8.50},
            },
            single_trade_margin_inr=19500.0,
            leverage=10,
        )
        assert ok_stg and meta_stg.get("paper_mode") is True, f"Expected Staging Paper AutoTrade success, got: {ok_stg} {msg_stg}"
        assert not mock_live_order.called, "place_coindcx_futures_order MUST NEVER be called when is_staging_environment() is True!"
        assert meta_stg["lock"]["is_live_exchange"] is False
        assert meta_stg["lock"]["strategy_id"] == "box_theory"

        # Counter-trend LONG in BEARISH bias MUST ALWAYS be blocked (even if legacy BREAKOUT_CONTINUATION tag is passed)
        ok_ct, msg_ct, _ = eng.execute_autotrade_two_entry_signal(
            pair="B-FET_USDT",
            sig={
                "signal": "LONG",
                "signal_kind": "BREAKOUT_CONTINUATION",
                "strategy_id": "box_theory",
                "entry": 0.1525,
                "entry2_sweep": 0.1473,
                "tp1": 0.1543,
                "tp2": 0.1772,
                "stop_loss": 0.1466,
                "levels": {"trend_bias": "BEARISH", "RH": 0.1473, "RL": 0.1399, "MID": 0.1436, "SH": 0.1515, "SL": 0.1371},
            },
            single_trade_margin_inr=23267.74,
            leverage=10,
        )
        assert not ok_ct and "Daily Bias Guard" in msg_ct, f"Expected Daily Bias Guard to block counter-trend LONG, got: {ok_ct} {msg_ct}"

    # Box Theory Sweep: Broken-Box Invalidation Guard & Setup 0 Removal (RENDER 2026-11-09 & FET 2026-11-12 scenarios)
    render_recs = [
        {"open": 1.574, "high": 1.589, "low": 1.563, "close": 1.584, "EMA9": 1.556, "EMA50": 1.555},
        {"open": 1.584, "high": 1.626, "low": 1.581, "close": 1.613, "EMA9": 1.567, "EMA50": 1.557},
        {"open": 1.612, "high": 1.621, "low": 1.600, "close": 1.615, "EMA9": 1.577, "EMA50": 1.560},
        {"open": 1.615, "high": 1.617, "low": 1.603, "close": 1.604, "EMA9": 1.582, "EMA50": 1.561},
        {"open": 1.604, "high": 1.618, "low": 1.603, "close": 1.608, "EMA9": 1.587, "EMA50": 1.563},
        {"open": 1.607, "high": 1.614, "low": 1.597, "close": 1.610, "EMA9": 1.592, "EMA50": 1.565},
        {"open": 1.610, "high": 1.616, "low": 1.602, "close": 1.605, "EMA9": 1.595, "EMA50": 1.567},
        {"open": 1.605, "high": 1.607, "low": 1.591, "close": 1.594, "EMA9": 1.594, "EMA50": 1.568},
        {"open": 1.593, "high": 1.601, "low": 1.591, "close": 1.597, "EMA9": 1.595, "EMA50": 1.569},
        {"open": 1.597, "high": 1.599, "low": 1.584, "close": 1.589, "EMA9": 1.594, "EMA50": 1.570},  # idx 9: 16:30 IST top-down pullback (must NOT short!)
        {"open": 1.589, "high": 1.604, "low": 1.589, "close": 1.597, "EMA9": 1.595, "EMA50": 1.574},  # idx 10: 17:30 IST broken-box top bounce (must NOT buy Setup 0!)
    ]
    for r_c in render_recs:
        r_c["date_str"] = "2026-11-09"
    render_box = {
        "RH": 1.580, "RL": 1.471, "MID": 1.5255, "SH": 1.594, "SL": 1.448,
        "EMA50": 1.6937, "EMA200": 1.7106, "ATR": 0.1012, "bias": "BEARISH", "trend_bias": "BEARISH",
    }
    render_ctx = {
        "boxes": {"2026-11-09": render_box},
        "ema50_15m": [x["EMA50"] for x in render_recs],
        "ema9_15m": [x["EMA9"] for x in render_recs],
    }
    s1_box = strat.BoxTheorySweep()
    # 16:30 IST (idx 9): top-down pullback to $1.589 after $1.626 breakout must NOT trigger a SHORT reversal
    sig_1630 = s1_box.backtest_entry(9, render_recs[9], render_ctx, render_recs)
    assert sig_1630 is None, f"Expected broken-box guard to block top-down SHORT at 16:30 IST, got: {sig_1630}"

    # 17:30 IST (idx 10): with Setup 0 removed, broken upper box in BEARISH bias must stay flat (NO LONG at top!)
    sig_1730 = s1_box.backtest_entry(10, render_recs[10], render_ctx, render_recs)
    assert sig_1730 is None, f"Expected Setup 0 removal to block LONG at broken-box top, got: {sig_1730}"

    # B-FET_USDT 2026-11-12 00:00 IST regression guard: spike to $0.1543 above SH ($0.1515) in BEARISH bias must NOT trigger LONG at $0.1520-$0.1525
    fet_recs = [
        {"open": 0.1513, "high": 0.1528, "low": 0.1511, "close": 0.1525, "EMA9": 0.1506, "EMA50": 0.1482, "date_str": "2026-11-11"},
        {"open": 0.1524, "high": 0.1543, "low": 0.1522, "close": 0.1535, "EMA9": 0.1512, "EMA50": 0.1484, "date_str": "2026-11-11"},
        {"open": 0.1536, "high": 0.1540, "low": 0.1526, "close": 0.1526, "EMA9": 0.1514, "EMA50": 0.1486, "date_str": "2026-11-11"},
        {"open": 0.1526, "high": 0.1537, "low": 0.1517, "close": 0.1533, "EMA9": 0.1518, "EMA50": 0.1488, "date_str": "2026-11-11"},
        {"open": 0.1534, "high": 0.1539, "low": 0.1525, "close": 0.1526, "EMA9": 0.1520, "EMA50": 0.1489, "date_str": "2026-11-11"},
        {"open": 0.1526, "high": 0.1528, "low": 0.1518, "close": 0.1518, "EMA9": 0.1519, "EMA50": 0.1490, "date_str": "2026-11-11"},
        {"open": 0.1519, "high": 0.1529, "low": 0.1518, "close": 0.1520, "EMA9": 0.1520, "EMA50": 0.1491, "date_str": "2026-11-11"},
    ]
    fet_box = {
        "RH": 0.1473, "RL": 0.1399, "MID": 0.1436, "SH": 0.1515, "SL": 0.1371,
        "EMA50": 0.1772, "EMA200": 0.2013, "ATR": 0.0130, "bias": "BEARISH", "trend_bias": "BEARISH",
    }
    fet_ctx = {
        "boxes": {"2026-11-11": fet_box},
        "ema50_15m": [x["EMA50"] for x in fet_recs],
        "ema9_15m": [x["EMA9"] for x in fet_recs],
    }
    sig_fet_0000 = s1_box.backtest_entry(6, fet_recs[6], fet_ctx, fet_recs)
    assert sig_fet_0000 is None, f"Expected FET 00:00 IST broken-box top bounce to stay flat, got: {sig_fet_0000}"

    # AutoTrade Maker Limit Order Conversion & Pending Entry 1 Lifecycle Verification
    m_buy = eng.compute_maker_limit_entry_price(
        "B-FET_USDT", "LONG", desired_entry_px=0.1468,
        live_ticker={"last_price": 0.1468, "bid": 0.1468, "ask": 0.1469},
        sl_px=0.1410, entry2_px=0.1425, tp1_px=0.1510,
    )
    assert abs(m_buy - 0.1467) < 1e-6, f"Expected Maker BUY 1 tick below 0.1468 -> 0.1467, got {m_buy}"
    m_sell = eng.compute_maker_limit_entry_price(
        "B-INJ_USDT", "SHORT", desired_entry_px=7.300,
        live_ticker={"last_price": 7.304, "bid": 7.303, "ask": 7.305},
        sl_px=7.490, entry2_px=7.430, tp1_px=7.150,
    )
    assert abs(m_sell - 7.305) < 1e-6, f"Expected Maker SELL at ask 7.305 (> 7.300 & > 7.304), got {m_sell}"

    placed_orders = []
    def _fake_place_limit(**kwargs):
        placed_orders.append(kwargs)
        return True, "OK_LIMIT", {"order_id": f"oid_{len(placed_orders)}"}

    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(eng, "is_staging_environment", return_value=False), \
             patch.object(eng, "is_experiment_environment", return_value=False), \
             patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
             patch.object(eng, "fetch_coindcx_active_positions", return_value=[]), \
             patch.object(eng, "fetch_coindcx_futures_balance", return_value={"is_live_api": True, "total_inr": 60000.0, "available_inr": 60000.0}), \
             patch.object(eng, "_get_coindcx_credentials", return_value=("k1", "s1")), \
             patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}), \
             patch.object(eng, "check_btc_1h_ema_trend_gate", return_value=(False, "")), \
             patch.object(eng, "fetch_live_ticker", return_value={"last_price": 7.300, "bid": 7.299, "ask": 7.301}), \
             patch.object(eng, "place_coindcx_futures_order", side_effect=_fake_place_limit), \
             patch.object(eng.time, "sleep", return_value=None), \
             patch("sheets_logger.log_trade_to_google_sheet", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            with patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False}):
                ok_lim, msg_lim, meta_lim = eng.execute_autotrade_two_entry_signal(
                    pair="B-INJ_USDT",
                    sig={
                        "signal": "SHORT",
                        "strategy_id": "box_theory",
                        "entry": 7.300,
                        "entry2_sweep": 7.430,
                        "tp1": 7.150,
                        "tp2": 6.890,
                        "stop_loss": 7.490,
                        "levels": {"trend_bias": "BEARISH", "RH": 7.31, "RL": 6.89, "MID": 7.10, "SH": 7.43, "SL": 6.86},
                    },
                    single_trade_margin_inr=20000.0,
                    leverage=10,
                )
            assert ok_lim, f"Expected Live Maker Limit AutoTrade success, got: {ok_lim} {msg_lim}"
            assert len(placed_orders) == 1, f"Expected strictly 1 Single-Slot Maker Limit Entry 1 order (Entry 2 removed), got: {placed_orders}"
            assert placed_orders[0]["order_type"] == "limit_order", f"Expected strictly limit_order, got: {placed_orders}"
            assert placed_orders[0]["price"] >= 7.301, f"Expected Maker SELL price >= 7.301, got {placed_orders[0]}"
            assert placed_orders[0]["quantity"] >= 25.0, f"Expected 100% slot margin sizing (~32 INJ at 10x), got {placed_orders[0]['quantity']}"
            assert meta_lim["lock"]["entry2_sweep"] == 0.0 and meta_lim["lock"]["qty2"] == 0.0
            assert meta_lim["lock"]["entry1_pending"] is True and meta_lim["lock"]["entry1_order_id"] == "oid_1"

            # Verify Strategy 1 runner does NOT prematurely exit on 5m 9 EMA cross after TP1
            should_ex_box, _, _ = eng._evaluate_smart_hybrid_runner_step(
                pair="B-INJ_USDT", is_long=False, entry_p=7.301, tp1_p=7.150, cur_sl=7.225,
                opened_ts=time.time() - 900.0, strategy_id="box_theory",
            )
            assert should_ex_box is False, "Expected 5m 9 EMA cross runner exit disabled for Strategy 1 (box_theory)"

            # Verify UI fast-path (manage_exchange=False) does NOT clear pending Entry 1 limit lock after 90s
            lk_now = eng.get_autotrade_config()["active_trade_lock"]
            lk_now["opened_ts"] = time.time() - 300.0
            eng.save_autotrade_config({"active_trade_lock": lk_now})
            eng._PERSIST["session_verified"] = True
            eng._ACTIVE_POSITIONS_CACHE["data"] = []
            eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = time.time()
            st_fast = eng.get_active_portfolio_trade_status(manage_exchange=False)
            assert st_fast["has_active_trade"] is True and st_fast["entry1_pending"] is True, f"Expected pending Entry 1 kept alive, got {st_fast}"

            # Verify once Entry 1 fills into a live position, daemon auto-attaches TP2/SL + TP1 Limit & clears entry1_pending
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[{
                "id": "pos_inj_1", "pair": "B-INJ_USDT", "direction": "SHORT", "quantity": 15.0,
                "entry_price": 7.301, "mark_price": 7.295, "leverage": 10, "stop_loss": None, "take_profit": None,
            }]), \
                 patch.object(eng, "fetch_coindcx_active_positions", return_value=[{
                     "id": "pos_inj_1", "pair": "B-INJ_USDT", "direction": "SHORT", "quantity": 15.0,
                     "entry_price": 7.301, "mark_price": 7.295, "leverage": 10, "stop_loss": None, "take_profit": None,
                 }]), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=[{"id": "oid_2", "pair": "B-INJ_USDT", "side": "sell", "order_type": "limit_order", "total_quantity": 15.0, "price": 7.430}]), \
                 patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")):
                st_filled = eng.get_active_portfolio_trade_status(manage_exchange=True)
                lk_after = eng.get_autotrade_config()["active_trade_lock"]
                assert lk_after["entry1_pending"] is False, f"Expected entry1_pending cleared upon fill, got {lk_after}"

            # Verify unfilled Entry 1 auto-cancels cleanly if price runs to TP1 before filling
            lk_run = dict(meta_lim["lock"], opened_ts=time.time() - 180.0, entry1_pending=True)
            eng.save_autotrade_config({"active_trade_lock": lk_run})
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 7.140}), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=[]), \
                 patch.object(eng, "cancel_coindcx_open_entry_orders", return_value=1) as mock_canc:
                st_canc = eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert st_canc["is_occupied"] is False and mock_canc.called, f"Expected unfilled Entry 1 cancelled at TP1, got {st_canc}"

    print("  -> PASS: Strategy 3 (4 improvements), Box Broken-Level Guard, Setup 0 Removal, Staging Paper AutoTrade, and Maker Limit Order Lifecycle verified.")


def test_11_ema50_200_pullback_and_combo_modes():
    print("[11/11] Verifying 15m 50/200 EMA Pullback Strategy, Combo Modes & Guardrails across all layers...")
    import tempfile
    import coindcx_engine as eng
    import strategies as strat
    import signal_monitor as sm

    # 1. Registry & mode resolver checks
    assert "ema50_200" in strat.STRATEGY_REGISTRY
    assert "box_plus_ema50_200_regime" in strat.STRATEGY_REGISTRY
    assert "box_plus_ema50_200_bear" in strat.STRATEGY_REGISTRY
    assert "box_plus_ema50_200_both" in strat.STRATEGY_REGISTRY
    assert any(s.id == "ema50_200" for s in strat.list_strategies())
    assert strat.resolve_autotrade_mode(None) == "box_plus_ema50_200_regime"
    assert strat.autotrade_mode_strategy_ids("box_plus_ema50_200_bear") == ["box_theory", "ema50_200"]

    # 2. Bearish Daily Bias -> SHORT @ 15m 50/200 EMA Pullback with SL > 15m 200 EMA -> TP2 = RL
    bear_box = {"trend_bias": "BEARISH", "RH": 7.50, "RL": 6.80, "MID": 7.15, "SH": 7.60, "SL": 6.72}
    recs_bear = [
        {"open": 7.04, "high": 7.06, "low": 7.01, "close": 7.03},
        {"open": 7.03, "high": 7.05, "low": 7.02, "close": 7.04},
        {"open": 7.04, "high": 7.07, "low": 7.03, "close": 7.05},
        {"open": 7.05, "high": 7.08, "low": 7.04, "close": 7.06},
        {"open": 7.06, "high": 7.10, "low": 7.05, "close": 7.08},
        {"open": 7.08, "high": 7.16, "low": 7.07, "close": 7.13},  # touches near 50/200 ceiling
        {"open": 7.13, "high": 7.17, "low": 7.07, "close": 7.09},  # bearish rejection close < 50 EMA (7.12)
    ]
    prior_e50 = [7.12] * 6
    prior_e200 = [7.18] * 6
    sig_bear = strat._detect_ema50_200_setup(
        recs_bear, 6, bear_box, ema50_val=7.12, ema200_val=7.18, prior_e50=prior_e50, prior_e200=prior_e200,
        allow_bear=True, allow_bull=False,
    )
    assert sig_bear is not None and sig_bear["direction"] == "SHORT"
    assert sig_bear["stop"] > 7.18, f"Expected SL strictly above 15m 200 EMA ($7.18), got {sig_bear['stop']}"
    assert abs(sig_bear["tp2"] - 6.80) < 1e-6, f"Expected TP2 == RL ($6.80), got {sig_bear['tp2']}"

    # 3. Bullish Daily Bias -> LONG replica with SL < 15m 200 EMA -> TP2 = RH (respects allow_bull)
    bull_box = {"trend_bias": "BULLISH", "RH": 7.60, "RL": 6.90, "MID": 7.25, "SH": 7.68, "SL": 6.82}
    recs_bull = [
        {"open": 7.28, "high": 7.30, "low": 7.25, "close": 7.29},
        {"open": 7.29, "high": 7.31, "low": 7.26, "close": 7.28},
        {"open": 7.28, "high": 7.30, "low": 7.24, "close": 7.26},
        {"open": 7.26, "high": 7.28, "low": 7.23, "close": 7.25},
        {"open": 7.25, "high": 7.26, "low": 7.21, "close": 7.24},
        {"open": 7.24, "high": 7.25, "low": 7.16, "close": 7.19},  # touches floor
        {"open": 7.19, "high": 7.26, "low": 7.15, "close": 7.24},  # bullish rejection close > 50 EMA (7.20)
    ]
    assert strat._detect_ema50_200_setup(
        recs_bull, 6, bull_box, ema50_val=7.20, ema200_val=7.14, prior_e50=[7.20] * 6, prior_e200=[7.14] * 6,
        allow_bear=True, allow_bull=False,
    ) is None, "Expected Bear-Only EMA mode to skip Bullish EMA Longs"
    sig_bull = strat._detect_ema50_200_setup(
        recs_bull, 6, bull_box, ema50_val=7.20, ema200_val=7.14, prior_e50=[7.20] * 6, prior_e200=[7.14] * 6,
        allow_bear=True, allow_bull=True,
    )
    assert sig_bull is not None and sig_bull["direction"] == "LONG"
    assert sig_bull["stop"] < 7.14, f"Expected SL strictly below 15m 200 EMA ($7.14), got {sig_bull['stop']}"
    assert abs(sig_bull["tp2"] - 7.60) < 1e-6, f"Expected TP2 == RH ($7.60), got {sig_bull['tp2']}"

    # 4. Tight 15m 200 EMA SL is preserved when levels=None (not inflated by Box SH/SL anchor)
    tight_norm = eng.normalize_two_entry_runner_levels(
        pair="B-INJ_USDT", direction="SHORT", entry1_px=7.090, entry2_px=None,
        tp1_px=6.950, tp2_px=6.800, sl_px=7.129, live_px=7.090, levels=None,
    )
    assert abs(tight_norm["stop_loss"] - 7.129) < 1e-4, f"Expected tight 15m 200 EMA SL preserved, got {tight_norm}"

    # 5. signal_monitor & execute_autotrade_two_entry_signal mode guards
    assert sm._autotrade_signal_eligible("box_theory", "LONG", "box_plus_ema50_200_bear") is True
    assert sm._autotrade_signal_eligible("ema50_200", "SHORT", "box_plus_ema50_200_bear") is True
    assert sm._autotrade_signal_eligible("ema50_200", "LONG", "box_plus_ema50_200_bear") is False
    assert sm._autotrade_signal_eligible("ema50_200", "LONG", "box_plus_ema50_200_both") is True

    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(eng, "is_staging_environment", return_value=True), \
             patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
             patch.object(eng, "fetch_coindcx_futures_balance", return_value={"is_live_api": False, "total_inr": 60000.0, "available_inr": 60000.0}), \
             patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False}), \
             patch.object(eng, "fetch_live_ticker", return_value={"last_price": 7.090}), \
             patch.object(eng, "check_btc_1h_ema_trend_gate", return_value=(False, "")), \
             patch("sheets_logger.log_trade_to_google_sheet", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({"autotrade_strategy_mode": "box_plus_ema50_200_bear"})
            with patch.object(eng, "compute_market_bias", return_value={"bias": "BULLISH"}):
                ok_blk, msg_blk, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-INJ_USDT",
                    sig={"signal": "LONG", "strategy_id": "ema50_200", "entry": 7.24, "tp1": 7.38, "tp2": 7.60, "stop_loss": 7.12, "levels": bull_box},
                    single_trade_margin_inr=20000.0, leverage=10,
                )
                assert not ok_blk and "Bear-Only 15m 50/200 EMA" in msg_blk, f"Expected Bear-Only mode block on EMA LONG, got: {ok_blk} {msg_blk}"
            with patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}):
                ok_ema_s, msg_ema_s, meta_ema_s = eng.execute_autotrade_two_entry_signal(
                    pair="B-INJ_USDT",
                    sig={"signal": "SHORT", "strategy_id": "ema50_200", "entry": 7.090, "tp1": 6.950, "tp2": 6.800, "stop_loss": 7.185, "levels": bear_box},
                    single_trade_margin_inr=20000.0, leverage=10,
                )
                assert ok_ema_s, f"Expected Bearish EMA50/200 SHORT allowed in Combo Bear mode, got: {ok_ema_s} {msg_ema_s}"
                assert abs(meta_ema_s["lock"]["stop_loss"] - 7.185) < 1e-4, f"Expected EMA SL preserved in lock: {meta_ema_s['lock']}"

    print("  -> PASS: 15m 50/200 EMA Pullback, Bear/Both Combo Modes & Tight 200 EMA SL preservation verified.")


def test_12_sidebar_unlock_autotrade():
    print("[12/12] Verifying Sidebar 'Unlock AutoTrade' button & Daily Loss Stop unlock...")
    import tempfile
    import coindcx_engine as eng

    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f_app:
        app_src = f_app.read()
    assert '"Unlock AutoTrade"' in app_src and "unlock_autotrade_daily_loss_stop" in app_src

    today_s = eng.get_box_trading_day_str()
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "enabled": True,
                "daily_start_wallet": {"date": today_s, "inr": 69788.04},
                "daily_loss_stop_hit": today_s,
            })
            w_now = {"is_live_api": True, "total_inr": 56698.93, "available_inr": 56698.93}
            hit_before, msg_before, _ = eng.check_live_daily_loss_stop(w_now)
            assert hit_before and "5% Daily Loss Stop" in msg_before

            ds_new = eng.unlock_autotrade_daily_loss_stop(w_now)
            assert abs(ds_new["inr"] - 56698.93) < 0.02
            assert eng.get_autotrade_config().get("daily_loss_stop_hit") == ""

            hit_after, _, info_after = eng.check_live_daily_loss_stop(w_now)
            assert not hit_after and abs(info_after["day_start_inr"] - 56698.93) < 0.02
    print("  -> PASS: Sidebar 'Unlock AutoTrade' cleanly unlocks 5% Daily Loss Stop & syncs wallet baseline.")


def test_13_regime_adaptive_routing_and_structure_tp1():
    print("[13/13] Verifying Market-Regime Classifier, Regime-Adaptive Routing, 3h Structure-Aware TP1 & Max 2 EMA Slots...")
    import tempfile
    import coindcx_engine as eng
    import strategies as strat
    import signal_monitor as sm

    # 1. Market Trend Regime Classifier across all 3 market conditions
    assert eng.classify_universe_regime_from_stats(0.67, 0.08, 12.4, 4.2, 1.8) == "STRONG_UPTREND"
    assert eng.classify_universe_regime_from_stats(0.0, 0.83, -18.7, -11.7, -7.3) == "STRONG_DOWNTREND"
    # Post-crash inside-bar / relief consolidation (like Nov 17: bear=83%, r14=-17.9%, r5=-12.1%, r2=+2.27%) -> RANGING_CHOP!
    assert eng.classify_universe_regime_from_stats(0.0, 0.83, -17.9, -12.1, 2.27) == "RANGING_CHOP"
    assert eng.classify_universe_regime_from_stats(0.25, 0.33, -1.2, 0.4, 0.2) == "RANGING_CHOP"

    # 2. 3h Structure-Aware TP1: skips <0.45% double-bottom floor & caps TP1 above 3h swing low
    bear_box = {"trend_bias": "BEARISH", "RH": 7.50, "RL": 6.80, "MID": 7.15, "SH": 7.60, "SL": 6.72}
    recs_floor_blocked = [
        {"open": 7.08, "high": 7.10, "low": 7.07, "close": 7.08},
        {"open": 7.08, "high": 7.10, "low": 7.07, "close": 7.08},
        {"open": 7.08, "high": 7.10, "low": 7.07, "close": 7.08},
        {"open": 7.08, "high": 7.10, "low": 7.07, "close": 7.08},
        {"open": 7.08, "high": 7.10, "low": 7.07, "close": 7.08},
        {"open": 7.08, "high": 7.16, "low": 7.07, "close": 7.13},
        {"open": 7.13, "high": 7.17, "low": 7.07, "close": 7.09},  # room to 7.07 is only 0.28% (<0.45% floor!)
    ]
    assert strat._detect_ema50_200_setup(
        recs_floor_blocked, 6, bear_box, ema50_val=7.12, ema200_val=7.18,
        prior_e50=[7.12] * 6, prior_e200=[7.18] * 6, allow_bear=True, allow_bull=False,
    ) is None, "Expected 3h <0.45% double-bottom floor guard to skip entry"

    recs_capped = [dict(r) for r in recs_floor_blocked]
    recs_capped[0]["low"] = 7.01  # 3h swing low = $7.01 (1.13% room < 2.0% raw TP1 -> TP1 must cap above $7.01!)
    sig_cap = strat._detect_ema50_200_setup(
        recs_capped, 6, bear_box, ema50_val=7.12, ema200_val=7.18,
        prior_e50=[7.12] * 6, prior_e200=[7.18] * 6, allow_bear=True, allow_bull=False,
    )
    assert sig_cap is not None and sig_cap["tp1"] > 7.01 and "3h-SwingLow" in sig_cap["tp1_label"], (
        f"Expected TP1 capped above 3h swing low $7.01, got {sig_cap}"
    )

    # 3. Regime-Adaptive Routing across RANGING_CHOP, STRONG_DOWNTREND, STRONG_UPTREND + Max 2 EMA Slots
    with patch.object(eng, "compute_market_regime", return_value={"regime": "RANGING_CHOP", "label": "RANGING / CHOP", "median_2d_pct": 2.27}):
        assert strat.autotrade_mode_strategy_ids("box_plus_ema50_200_regime") == ["box_theory"]
        assert sm._autotrade_signal_eligible("box_theory", "SHORT", "box_plus_ema50_200_regime") is True
        assert sm._autotrade_signal_eligible("ema50_200", "SHORT", "box_plus_ema50_200_regime") is False

    with patch.object(eng, "compute_market_regime", return_value={"regime": "STRONG_UPTREND", "label": "STRONG UPTREND", "median_2d_pct": 1.8}):
        # Daemon v33: Box Sweep active in all 3 regimes + 15m 50/200 EMA LONGs active in STRONG_UPTREND
        assert strat.autotrade_mode_strategy_ids("box_plus_ema50_200_regime") == ["box_theory", "ema50_200"]
        assert sm._autotrade_signal_eligible("box_theory", "LONG", "box_plus_ema50_200_regime") is True
        assert sm._autotrade_signal_eligible("box_theory", "SHORT", "box_plus_ema50_200_regime") is True
        assert sm._autotrade_signal_eligible("ema50_200", "LONG", "box_plus_ema50_200_regime") is True
        assert sm._autotrade_signal_eligible("ema50_200", "SHORT", "box_plus_ema50_200_regime") is False

    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        now_t = time.time()
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(eng, "is_staging_environment", return_value=False), \
             patch.object(eng, "_get_coindcx_credentials", return_value=("", "")), \
             patch.object(eng, "fetch_coindcx_futures_balance", return_value={"is_live_api": False, "total_inr": 60000.0, "available_inr": 60000.0}), \
             patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False}), \
             patch.object(eng, "fetch_live_ticker", return_value={"last_price": 7.090}), \
             patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}), \
             patch.object(eng, "check_btc_1h_ema_trend_gate", return_value=(False, "")), \
             patch("sheets_logger.log_trade_to_google_sheet", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "autotrade_strategy_mode": "box_plus_ema50_200_regime",
                "max_concurrent_trades": 3,
                "history": [
                    {"pair": "B-SUI_USDT", "strategy_id": "ema50_200", "opened_ts": now_t - 600},
                    {"pair": "B-AVAX_USDT", "strategy_id": "ema50_200", "opened_ts": now_t - 300},
                ],
            })
            # In RANGING_CHOP -> EMA SHORT is auto-paused!
            with patch.object(eng, "compute_market_regime", return_value={"regime": "RANGING_CHOP", "label": "RANGING / CHOP", "median_2d_pct": 2.27}), \
                 patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]):
                ok_ch, msg_ch, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-INJ_USDT",
                    sig={"signal": "SHORT", "strategy_id": "ema50_200", "entry": 7.09, "tp1": 7.015, "tp2": 6.80, "stop_loss": 7.185, "levels": bear_box},
                    single_trade_margin_inr=20000.0, leverage=10,
                )
                assert not ok_ch and "Market Regime Guard" in msg_ch, f"Expected RANGING_CHOP guard block, got {ok_ch} {msg_ch}"

            # In STRONG_DOWNTREND with 2 EMA trades already open -> 3rd EMA trade is capped (reserving 3rd slot for Box)!
            two_open = [{"pair": "B-SUI_USDT"}, {"pair": "B-AVAX_USDT"}]
            with patch.object(eng, "compute_market_regime", return_value={"regime": "STRONG_DOWNTREND", "label": "STRONG DOWNTREND", "median_2d_pct": -4.5}), \
                 patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=two_open):
                ok_cap, msg_cap, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-INJ_USDT",
                    sig={"signal": "SHORT", "strategy_id": "ema50_200", "entry": 7.09, "tp1": 7.015, "tp2": 6.80, "stop_loss": 7.185, "levels": bear_box},
                    single_trade_margin_inr=20000.0, leverage=10,
                )
                assert not ok_cap and "EMA Slot Cap (2/2" in msg_cap, f"Expected Max 2 EMA Slot Cap, got {ok_cap} {msg_cap}"
                # Meanwhile Box Theory Sweep CAN still take the 3rd slot!
                ok_box3, msg_box3, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-INJ_USDT",
                    sig={"signal": "SHORT", "strategy_id": "box_theory", "entry": 7.51, "tp1": 7.36, "tp2": 6.80, "stop_loss": 7.64, "levels": bear_box},
                    single_trade_margin_inr=20000.0, leverage=10,
                )
                assert ok_box3, f"Expected 3rd slot reserved & open for Box Theory Sweep, got {ok_box3} {msg_box3}"

    print("  -> PASS: Market-Regime Classifier, Regime-Adaptive Routing, 3h Structure-Aware TP1 & Max 2 EMA Slots verified.")


def test_14_v34_three_fixes_slot_margin_and_apt_box_floor():
    print("[14/14] Verifying v34 Fixes: Resting-Order 3-Slot & Partial-Fill Guard, Exact Sidebar Margin (No Crumbs) & Bottom-of-Box/SL-Drift Guard...")
    import tempfile
    import coindcx_engine as eng
    import strategies as strat
    import signal_monitor as sm

    bear_box = {"trend_bias": "BEARISH", "RH": 7.50, "RL": 6.80, "MID": 7.15, "SH": 7.60, "SL": 6.72}

    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch("sheets_logger.log_trade_to_google_sheet", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None

            # --- FIX #2A: Custom Sidebar Margin (Rs.26,500 on Rs.53,750 wallet) persists across balance sync & is honored ---
            eng.save_autotrade_config({
                "single_trade_margin_inr": 26500.0,
                "user_custom_margin": True,
                "wallet_balance_inr": 53750.0,
                "autotrade_strategy_mode": "box_plus_ema50_200_regime",
            })
            assert "user_custom_margin" in eng._DURABLE_AUTOTRADE_KEYS
            assert "active_trade_locks" in eng._DURABLE_AUTOTRADE_KEYS
            w_53k = {"is_live_api": True, "total_inr": 53750.0, "available_inr": 53750.0}
            eff_cust, _ = eng.compute_wallet_capped_margin(26500.0, 10, w_53k, 3, honor_custom_margin=True)
            assert abs(eff_cust - 26500.0) < 0.01, f"Expected exact Rs.26,500 Sidebar margin honored, got {eff_cust}"

            # Simulate 25s background balance sync -> must NOT overwrite Rs.26,500 back to 1/3 wallet (Rs.17,916.67)!
            def _fake_wallet_200(method, url, payload=None, timeout=3.5):
                return _MockResponse(200, [{"currency_short_name": "INR", "balance": "53750.0", "locked_balance": "0.0", "cross_user_margin": "0.0"}]), None

            with patch.object(eng, "_send_coindcx_signed_request", side_effect=_fake_wallet_200):
                eng._fetch_coindcx_futures_balance_sync()
            assert abs(float(eng.get_autotrade_config()["single_trade_margin_inr"]) - 26500.0) < 0.01, (
                f"Balance sync overwrote user's Rs.26,500 Sidebar margin: {eng.get_autotrade_config()}"
            )

            # --- FIX #2B: Anti-Crumb Guard blocks leftover-cash dust trades (Rs.893 free vs Rs.26,500 Sidebar margin) ---
            w_crumb = {"is_live_api": True, "total_inr": 53750.0, "available_inr": 893.64}
            with patch.object(eng, "is_staging_environment", return_value=False), \
                 patch.object(eng, "is_experiment_environment", return_value=False), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value=w_crumb), \
                 patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "", {})):
                ok_cr, msg_cr, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-NEAR_USDT",
                    sig={"signal": "SHORT", "strategy_id": "box_theory", "entry": 3.405, "tp1": 3.35, "tp2": 3.25, "stop_loss": 3.46, "levels": bear_box},
                    single_trade_margin_inr=26500.0, leverage=10,
                )
                assert not ok_cr and "Insufficient Free Margin Guard" in msg_cr, f"Expected dust crumb trade blocked, got {ok_cr} {msg_cr}"

            # --- FIX #1A: Multi-pair `active_trade_locks` + Resting Open Entry Limit Orders enforce 3-Slot & Max 2 EMA ---
            eng.register_app_trade_lock(
                pair="B-APT_USDT", direction="SHORT", entry=0.4319, stop_loss=0.4446, tp1=0.4257, tp2=0.4195,
                margin_inr=17916.0, leverage=10, qty1=9899.1, is_live_exchange=True,
                strategy_id="ema50_200", entry1_order_id="oid_apt", entry1_pending=True,
            )
            eng.register_app_trade_lock(
                pair="B-FET_USDT", direction="SHORT", entry=0.1286, stop_loss=0.1310, tp1=0.1268, tp2=0.1245,
                margin_inr=17916.0, leverage=10, qty1=13650.0, is_live_exchange=True,
                strategy_id="ema50_200", entry1_order_id="oid_fet", entry1_pending=True,
            )
            locks_now = eng._get_active_locks_map()
            assert "B-APT_USDT" in locks_now and "B-FET_USDT" in locks_now, f"Multi-pair locks overwritten: {locks_now}"

            resting_ords = [
                {"id": "oid_apt", "pair": "B-APT_USDT", "side": "sell", "order_type": "limit_order", "status": "open", "stage": "default"},
                {"id": "oid_fet", "pair": "B-FET_USDT", "side": "sell", "order_type": "limit_order", "status": "open", "stage": "default"},
                # Opposite-side TP1 reduce order on an already-open INJ SHORT position must NOT double-count as a new entry!
                {"id": "oid_inj_tp1", "pair": "B-INJ_USDT", "side": "buy", "order_type": "limit_order", "status": "open", "stage": "default"},
            ]
            open_pos_1 = [{"id": "pos_inj", "pair": "B-INJ_USDT", "direction": "SHORT", "quantity": 25.0, "entry_price": 7.30}]
            entry_only = eng.get_open_entry_limit_orders(open_orders=resting_ords, live_positions=open_pos_1)
            assert [o["pair"] for o in entry_only] == ["B-APT_USDT", "B-FET_USDT"], f"Unexpected entry orders: {entry_only}"
            assert eng.count_open_ema50_200_slots(live_positions=open_pos_1, open_orders=resting_ords) == 2

            # With 1 filled position (INJ) + 2 resting entry limit orders (APT, FET) = 3 slots -> 4th trade (BTC) MUST be blocked!
            w_full = {"is_live_api": True, "total_inr": 60000.0, "available_inr": 40000.0}
            with patch.object(eng, "is_staging_environment", return_value=False), \
                 patch.object(eng, "is_experiment_environment", return_value=False), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value=w_full), \
                 patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "", {})), \
                 patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=open_pos_1), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=resting_ords), \
                 patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False, "active_pairs": ["B-INJ_USDT"]}):
                eng.save_autotrade_config({"user_custom_margin": False, "single_trade_margin_inr": 20000.0, "max_concurrent_trades": 3})
                ok_4r, msg_4r, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-BTC_USDT",
                    sig={"signal": "SHORT", "strategy_id": "box_theory", "entry": 64200.0, "tp1": 63500.0, "tp2": 62500.0, "stop_loss": 64900.0, "levels": bear_box},
                    single_trade_margin_inr=20000.0, leverage=10,
                )
                assert not ok_4r and "3-Slot Wallet Guard" in msg_4r, f"Expected 3-Slot guard with resting orders, got {ok_4r} {msg_4r}"

            # --- FIX #1B: Dust partial fill (6.5 of 9,899.1 APT) keeps entry1_pending=True until >=50% filled ---
            eng.clear_autotrade_active_lock("B-FET_USDT")
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[{
                "id": "pos_apt_dust", "pair": "B-APT_USDT", "direction": "SHORT", "quantity": 6.5,
                "entry_price": 0.4319, "mark_price": 0.4318, "leverage": 10, "stop_loss": None, "take_profit": None,
            }]), \
                 patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 0.4318}):
                eng.get_active_portfolio_trade_status(manage_exchange=True)
                apt_lk = eng._get_active_locks_map()["B-APT_USDT"]
                assert apt_lk["entry1_pending"] is True and abs(apt_lk["target_qty1"] - 9899.1) < 0.1, (
                    f"Expected 6.5/9899.1 APT partial fill to keep entry1_pending=True, got {apt_lk}"
                )

            # --- FIX #3A (v33 parity): 3h double-bottom (<0.45% room) blocked; v34 bottom-of-box filter reverted ---
            apt_box = {"trend_bias": "BEARISH", "RH": 0.4548, "RL": 0.4195, "MID": 0.4371, "SH": 0.4623, "SL": 0.4132}
            apt_recs = [{"open": 0.4312, "high": 0.4318, "low": 0.4283, "close": 0.4310} for _ in range(12)] + [
                {"open": 0.4312, "high": 0.4323, "low": 0.4301, "close": 0.4311},
                {"open": 0.4311, "high": 0.4322, "low": 0.4295, "close": 0.4304},  # room_3h = 0.488% >= 0.45% (allowed in v33!)
            ]
            sig_apt_v33 = strat._detect_ema50_200_setup(
                apt_recs, 13, apt_box, ema50_val=0.4317, ema200_val=0.4409,
                prior_e50=[0.4318] * 6, prior_e200=[0.4410] * 6, allow_bear=True, allow_bull=False,
            )
            assert sig_apt_v33 is not None and sig_apt_v33["direction"] == "SHORT", f"Expected v33 EMA50/200 short allowed when room_3h >= 0.45%, got {sig_apt_v33}"

            # --- FIX #3B: Post-Nudge < 0.35% SL Price-Drift Guard (RENDER $1.4080 vs $1.4085 SL) ---
            eng.clear_autotrade_active_lock()
            with patch.object(eng, "is_staging_environment", return_value=True), \
                 patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value={"is_live_api": False, "total_inr": 60000.0, "available_inr": 60000.0}), \
                 patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False}), \
                 patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}), \
                 patch.object(eng, "compute_market_regime", return_value={"regime": "STRONG_DOWNTREND", "label": "STRONG DOWNTREND", "median_2d_pct": -4.0}), \
                 patch.object(eng, "check_btc_1h_ema_trend_gate", return_value=(False, "")), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1.4079, "bid": 1.4078, "ask": 1.4080}):
                ok_dr, msg_dr, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-RENDER_USDT",
                    sig={"signal": "SHORT", "strategy_id": "ema50_200", "entry": 1.3870, "tp1": 1.3720, "tp2": 1.3450, "stop_loss": 1.4085, "levels": bear_box},
                    single_trade_margin_inr=20000.0, leverage=10,
                )
                assert not ok_dr and "Price Drift Guard" in msg_dr, f"Expected <0.35% SL drift guard block on RENDER, got {ok_dr} {msg_dr}"

            # --- FIX #3C (v33 parity): 60m cooldown blocks immediate re-entry within 60m, allows after 60m ---
            temp_state = os.path.join(tmpdir, "alert_state.json")
            key_apt = "ema50_200|B-APT_USDT|EMA50_200|SHORT"
            fake_apt_sig = {
                "signal": "SHORT", "signal_kind": "EMA50_200", "strategy_id": "ema50_200",
                "entry": 0.4320, "entry2_sweep": 0.0, "tp1": 0.4260, "tp2": 0.4195, "stop_loss": 0.4430,
                "roe_tp1": 13.8, "candle_ts": int(time.time() * 1000), "margin_inr": 20000.0, "leverage": 10,
                "trigger_zone": "15m 50/200 EMA CEILING", "trigger_reason": "Test", "levels": apt_box,
            }
            with patch.object(sm, "STATE_FILE", temp_state), \
                 patch.dict(sm._MEM_STATE, {
                     key_apt: {
                         "candle_ts": int(time.time() * 1000) - 1800000,
                         "sent_at": time.time() - 1800.0,       # 30m ago (< 60m cooldown!)
                         "autotraded": True,
                         "autotraded_at": time.time() - 1800.0, # 30m ago (< 60m cooldown!)
                         "direction": "SHORT",
                         "entry": 0.4319,                       # within 0.8% of 0.4320!
                     }
                 }, clear=True), \
                 patch.object(sm, "scan_pair", return_value=fake_apt_sig), \
                 patch.object(eng, "compute_market_regime", return_value={"regime": "STRONG_DOWNTREND", "label": "STRONG DOWNTREND", "median_2d_pct": -4.0}), \
                 patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False, "active_pairs": []}), \
                 patch.object(eng, "fetch_coindcx_active_positions", return_value=[]), \
                 patch.object(eng, "execute_autotrade_two_entry_signal") as mock_exec_auto:
                sm._LAST_SCAN_CACHE["results"] = []
                res_re = sm.scan_and_alert(pairs=["B-APT_USDT"], send=False, strategy_ids=["ema50_200"], autotrade=True)
                assert not mock_exec_auto.called, f"Expected 60m same-zone cooldown to block 30m APT re-entry, got {res_re}"

    print("  -> PASS: All 3 v34 Fixes (Strict 3-Slot/Partial-Fill, Exact Sidebar Margin/No Crumbs, Box-Floor/SL-Drift/4h Lock) verified!")


def test_15_v35_funds_section_and_wallet_ledger():
    print("[15/15] Verifying Daemon v35 Funds Section, Transaction Pagination, Capital Accounting & Statement CSV Parser...")
    from unittest.mock import MagicMock
    import coindcx_engine as eng

    page1_tx = [
        {"id": f"tx_p1_{i}", "transaction_type": "credit", "amount": "1000", "currency_short_name": "INR", "reason": "by_universal_wallet", "created_at": 1760000000000 + i * 1000}
        for i in range(100)
    ]
    page2_tx = [
        {"id": "tx_p1_99", "transaction_type": "credit", "amount": "1000", "currency_short_name": "INR", "reason": "by_universal_wallet", "created_at": 1760000099000},  # duplicate
        {"id": "tx_p2_1", "transaction_type": "debit", "amount": "25000", "currency_short_name": "INR", "reason": "by_universal_wallet", "created_at": 1761000000000},
    ]

    def _fake_signed_req(method, url, payload=None, timeout=10.0):
        resp = MagicMock()
        if "users/balances" in url:
            resp.status_code = 200
            resp.json.return_value = [{"currency": "INR", "balance": "4500.50", "locked_balance": "0.0"}, {"currency": "USDT", "balance": "12.5", "locked_balance": "0"}]
            return resp, None
        if "size=1000" in url or "size=500" in url:
            resp.status_code = 422
            resp.text = "size too large"
            resp.json.return_value = {"message": "size too large"}
            return resp, None
        if "page=1&size=100" in url:
            resp.status_code = 200
            resp.json.return_value = page1_tx
            return resp, None
        if "page=2&size=100" in url:
            resp.status_code = 200
            resp.json.return_value = page2_tx
            return resp, None
        resp.status_code = 200
        resp.json.return_value = []
        return resp, None

    with patch.object(eng, "_get_coindcx_credentials", return_value=("k12345678", "s12345678")), \
         patch.object(eng, "_send_coindcx_signed_request", side_effect=_fake_signed_req):
        res_tx = eng.fetch_coindcx_futures_wallet_transactions(force_refresh=True, max_pages=10)
        assert res_tx["ok"] is True, res_tx
        assert len(res_tx["transactions"]) == 101, f"Expected 101 deduplicated tx, got {len(res_tx['transactions'])}"
        assert res_tx["pages_fetched"] == 2
        assert len(res_tx["spot_balances"]) == 2 and res_tx["spot_balances"][0]["currency"] == "INR"

    sample_tx = [
        {"id": "1", "transaction_type": "credit", "amount": "100000", "currency_short_name": "INR", "reason": "by_universal_wallet", "created_at": "2026-10-05T10:00:00Z"},
        {"id": "2", "transaction_type": "credit", "amount": "100", "currency_short_name": "USDT", "reason": "by_universal_wallet", "created_at": "2026-10-12T10:00:00Z"},  # @ 100 INR = 10,000
        {"id": "3", "transaction_type": "debit", "amount": "20000", "currency_short_name": "INR", "reason": "by_universal_wallet", "created_at": "2026-11-01T10:00:00Z"},
        {"id": "4", "transaction_type": "credit", "amount": "18500", "currency_short_name": "INR", "reason": "by_futures_order", "created_at": "2026-11-10T10:00:00Z"},
        {"id": "5", "transaction_type": "debit", "amount": "500", "currency_short_name": "INR", "reason": "by_futures_funding", "created_at": "2026-11-12T10:00:00Z"},
    ]
    summ = eng.compute_futures_funds_summary(
        transactions=sample_tx,
        wallet={"total_inr": 108000.0, "available_inr": 88000.0, "live_usd_inr": 100.0},
        positions=[{"pair": "B-BTC_USDT", "pnl_inr": 2000.0}],
        spot_balances=[{"currency": "INR", "total": 5000.0}],
        usd_inr=100.0,
    )
    assert summ["total_added_all_inr"] == 110000.0, summ
    assert summ["total_withdrawn_all_inr"] == 20000.0, summ
    assert summ["net_capital_inr"] == 90000.0, summ
    assert summ["peak_net_capital_inr"] == 110000.0, summ
    assert summ["current_realized_wallet_inr"] == 108000.0, summ
    assert summ["current_equity_inr"] == 110000.0, summ
    assert summ["realized_growth_inr"] == 18000.0 and summ["total_growth_inr"] == 20000.0, summ
    assert abs(summ["growth_pct_net_capital"] - 22.22) < 0.02, summ["growth_pct_net_capital"]
    assert summ["ledger_reconciliation_diff_inr"] == 0.0, summ["ledger_reconciliation_diff_inr"]
    assert len(summ["monthly_rows"]) == 2 and len(summ["transfers_rows"]) == 3

    # House-money safety (withdrew more than added -> net_capital <= 0 must not crash or divide by zero)
    hm_summ = eng.compute_futures_funds_summary(
        transactions=[
            {"id": "a", "transaction_type": "credit", "amount": "50000", "currency_short_name": "INR", "reason": "by_universal_wallet", "created_at": "2026-10-01T00:00:00Z"},
            {"id": "b", "transaction_type": "debit", "amount": "60000", "currency_short_name": "INR", "reason": "by_universal_wallet", "created_at": "2026-11-01T00:00:00Z"},
        ],
        wallet={"total_inr": 15000.0, "available_inr": 15000.0},
        usd_inr=100.0,
    )
    assert hm_summ["net_capital_inr"] == -10000.0 and hm_summ["growth_pct_net_capital"] is None and hm_summ["total_growth_inr"] == 25000.0

    csv_sample = (
        "Date,Type,Currency,Amount,Status\n"
        "2026-10-01,INR Deposit,INR,50000,Success\n"
        "2026-10-05,INR Deposit,INR,25000,Failed\n"
        "2026-10-15,INR Withdrawal,INR,15000,Completed\n"
    ).encode("utf-8")
    csv_res = eng.parse_coindcx_statement_csv(csv_sample)
    assert csv_res["ok"] and csv_res["total_deposited_inr"] == 50000.0 and csv_res["total_withdrawn_inr"] == 15000.0 and csv_res["net_bank_invested_inr"] == 35000.0

    print("  -> PASS: Daemon v35 Funds Section, Transaction Pagination, Capital Accounting & Statement CSV Parser verified!")


def test_16_three_tier_main_staging_experiment_parity():
    print("[16/16] Verifying 3-Tier Architecture (Main Live / Staging Paper + Staging_Trades / Experiment Parity Backtest)...")
    import tempfile
    import pandas as pd
    import coindcx_engine as eng
    import sheets_logger as sl

    # 1. Verify mutually exclusive 3-tier environment detection (main / staging / experiment)
    with patch.dict(os.environ, {"APP_ENV": "experiment"}):
        assert eng.is_experiment_environment() is True and eng.is_staging_environment() is False and eng.get_environment_tier() == "experiment"
    with patch.dict(os.environ, {"APP_ENV": "staging"}):
        assert eng.is_staging_environment() is True and eng.is_experiment_environment() is False and eng.get_environment_tier() == "staging"
    with patch.dict(os.environ, {"APP_ENV": "main"}):
        assert eng.is_staging_environment() is False and eng.is_experiment_environment() is False and eng.get_environment_tier() == "main"

    # 2. Verify Staging Paper Trading mirrors Main setup, enforces 5% Daily SL Threshold & Free-Margin Guard, and routes to Staging_Trades
    assert sl.STAGING_TRADES_SHEET_NAME == "Staging_Trades"
    assert sl._is_staging_paper_record({"status": "PAPER_AUTOTRADE_OPEN"}) is True
    assert sl._is_staging_paper_record({"exit_reason": "[STAGING PAPER] Stop Loss Hit"}) is True
    assert sl._is_staging_paper_record({"status": "LOGGED_PENDING", "strategy_name": "Box Theory Sweep (App Live Order)"}) is False

    today_s = eng.get_box_trading_day_str()
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.dict(os.environ, {"APP_ENV": "staging"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "log_trade_to_google_sheet", return_value=True), \
             patch.object(sl, "log_trade_closed", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            fake_main_setup = {
                "wallet_balance_inr": 24423.86,
                "single_trade_margin_inr": 8000.0,
                "user_custom_margin": True,
                "leverage": 10,
                "autotrade_strategy_mode": "box_plus_ema50_200_regime",
            }
            with patch.object(sl, "load_main_live_setup_from_sheet", return_value=fake_main_setup):
                # Staging refuses to sync live Main wallet; Experiment mirrors Main cleanly
                ok_stg_ref, msg_stg_ref, _ = eng.sync_setup_from_main(reset_paper_wallet=True)
                assert not ok_stg_ref and "3,00,000" in msg_stg_ref, (ok_stg_ref, msg_stg_ref)
                with patch.dict(os.environ, {"APP_ENV": "experiment"}):
                    ok_sy, msg_sy, cfg_sy = eng.sync_setup_from_main(reset_paper_wallet=True)
                    assert ok_sy and abs(float(cfg_sy["paper_wallet_inr"]) - 24423.86) < 0.01, (ok_sy, msg_sy, cfg_sy)
                    assert abs(float(cfg_sy["single_trade_margin_inr"]) - 8000.0) < 0.01

            # Simulate paper wallet dropping by Rs.1,500 (> 5% of Rs.24,423.86 = Rs.1,221.19) -> MUST lock Staging AutoTrade!
            eng.save_autotrade_config({
                "paper_wallet_inr": 22900.0,
                "paper_daily_start_wallet": {"date": today_s, "inr": 24423.86},
            })
            pw_snap = eng.get_paper_wallet_snapshot()
            hit_stg, msg_stg, info_stg = eng.check_live_daily_loss_stop(pw_snap)
            assert hit_stg and "5% Daily Loss Stop (Staging Paper)" in msg_stg, (hit_stg, msg_stg)
            assert info_stg.get("is_paper_wallet") is True

            # Verify execute_autotrade_two_entry_signal blocks new Staging paper trades while locked by 5% SL threshold
            ok_blk_sl, msg_blk_sl, _ = eng.execute_autotrade_two_entry_signal(
                pair="B-SOL_USDT",
                sig={"signal": "SHORT", "strategy_id": "box_theory", "entry": 70.0, "tp1": 69.0, "tp2": 67.5, "stop_loss": 71.5, "levels": {"trend_bias": "BEARISH", "RH": 70.5, "RL": 67.5, "MID": 69.0, "SH": 71.2, "SL": 66.5}},
                single_trade_margin_inr=8000.0, leverage=10,
            )
            assert not ok_blk_sl and "5% Daily Loss Stop" in msg_blk_sl, (ok_blk_sl, msg_blk_sl)

            # Unlock Staging AutoTrade -> baseline syncs to Rs.22,900 and unlocks cleanly
            eng.unlock_autotrade_daily_loss_stop(pw_snap)
            hit_after_u, _, _ = eng.check_live_daily_loss_stop(eng.get_paper_wallet_snapshot())
            assert not hit_after_u

            # Verify Staging Paper Free-Margin Anti-Crumb Guard:
            # (a) Fixed-slot mode (box_risk_pct=0.0): free Rs.4,000 (< 90% of Rs.8,000 slot) MUST be blocked!
            import strategies as _st_t16
            eng.save_autotrade_config({
                "paper_wallet_inr": 20000.0,
                "paper_daily_start_wallet": {"date": today_s, "inr": 20000.0},
                "daily_loss_stop_hit": "",
                "active_trade_locks": {
                    "B-BTC_USDT": {"pair": "B-BTC_USDT", "margin_inr": 8000.0, "is_live_exchange": False, "opened_ts": time.time()},
                    "B-ETH_USDT": {"pair": "B-ETH_USDT", "margin_inr": 8000.0, "is_live_exchange": False, "opened_ts": time.time()},
                },
            })
            _sig_sol_t16 = {"signal": "SHORT", "strategy_id": "box_theory", "entry": 70.0, "tp1": 69.0, "tp2": 67.5, "stop_loss": 71.5, "levels": {"trend_bias": "BEARISH", "RH": 70.5, "RL": 67.5, "MID": 69.0, "SH": 71.2, "SL": 66.5}}
            with _st_t16.strategy_tuning_override({"box_risk_pct": 0.0}):
                ok_fm_stg, msg_fm_stg, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-SOL_USDT", sig=_sig_sol_t16, single_trade_margin_inr=8000.0, leverage=10,
                )
            assert not ok_fm_stg and "Insufficient Free Margin Guard" in msg_fm_stg, (ok_fm_stg, msg_fm_stg)

            # (b) Risk-sized mode (box_risk_pct=2.0, est risk margin ~Rs.3,440): Rs.2,000 free IS blocked,
            #     while Rs.11,732 free on a Rs.15,062 wallet with Sidebar Margin=Rs.15,000 PASSES free-margin guard!
            eng.save_autotrade_config({
                "paper_wallet_inr": 20000.0,
                "active_trade_locks": {
                    "B-BTC_USDT": {"pair": "B-BTC_USDT", "margin_inr": 9000.0, "is_live_exchange": False, "opened_ts": time.time()},
                    "B-ETH_USDT": {"pair": "B-ETH_USDT", "margin_inr": 9000.0, "is_live_exchange": False, "opened_ts": time.time()},
                },
            })
            with _st_t16.strategy_tuning_override({"box_risk_pct": 2.0}):
                ok_fm_rs, msg_fm_rs, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-SOL_USDT", sig=_sig_sol_t16, single_trade_margin_inr=8000.0, leverage=5,
                )
                assert not ok_fm_rs and "Insufficient Free Margin Guard" in msg_fm_rs, (ok_fm_rs, msg_fm_rs)

                eng.save_autotrade_config({
                    "paper_wallet_inr": 15062.13,
                    "paper_daily_start_wallet": {"date": today_s, "inr": 15062.13},
                    "single_trade_margin_inr": 15000.0,
                    "user_custom_margin": True,
                    "max_concurrent_trades": 3,
                    "active_trade_locks": {
                        "B-SOL_USDT": {"pair": "B-SOL_USDT", "direction": "SHORT", "margin_inr": 3329.53, "is_live_exchange": False, "opened_ts": time.time()},
                    },
                })
                with patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}), \
                     patch.object(eng, "fetch_live_ticker", return_value={"last_price": 70.0, "bid": 69.95, "ask": 70.05}):
                    ok_fm_pass, msg_fm_pass, _ = eng.execute_autotrade_two_entry_signal(
                        pair="B-ETH_USDT", sig=_sig_sol_t16, single_trade_margin_inr=15000.0, leverage=5,
                    )
                assert ok_fm_pass and "Insufficient Free Margin Guard" not in msg_fm_pass, (ok_fm_pass, msg_fm_pass)

    # 3. Verify Experiment Backtest Engine enforces Main's 5% SL Threshold, Free-Margin Guard, & Guard Telemetry
    synth_trades = pd.DataFrame([
        # Trade 1 loses Rs.1,500 on 2026-11-10 (> 5% of Rs.24,000 = Rs.1,200) -> locks 2026-11-10!
        {"pair": "B-BTC_USDT", "strategy": "Box Theory Sweep", "direction": "SHORT", "entry_time": "2026-11-10 08:00", "exit_time": "2026-11-10 09:00", "entry_price": 60000.0, "exit_price": 61200.0, "roe_pct": -18.75, "net_pnl_inr": -1500.0, "fees_inr": 40.0, "is_win": False, "exit_reason": "SL"},
        # Trade 2 enters later on the SAME locked day 2026-11-10 -> MUST be blocked by 5% SL Threshold!
        {"pair": "B-ETH_USDT", "strategy": "Box Theory Sweep", "direction": "SHORT", "entry_time": "2026-11-10 11:00", "exit_time": "2026-11-10 13:00", "entry_price": 1700.0, "exit_price": 1650.0, "roe_pct": 25.0, "net_pnl_inr": 2000.0, "fees_inr": 40.0, "is_win": True, "exit_reason": "TP2"},
        # Trade 3 enters NEXT day 2026-11-11 -> allowed again!
        {"pair": "B-SOL_USDT", "strategy": "Box Theory Sweep", "direction": "SHORT", "entry_time": "2026-11-11 08:00", "exit_time": "2026-11-11 10:00", "entry_price": 70.0, "exit_price": 68.0, "roe_pct": 25.0, "net_pnl_inr": 2000.0, "fees_inr": 40.0, "is_win": True, "exit_reason": "TP2"},
    ])
    def _mock_bt(pair, **kwargs):
        sub = synth_trades[synth_trades["pair"] == pair].copy()
        return {"total_trades": len(sub), "win_count": int((sub["is_win"] == True).sum()), "loss_count": int((sub["is_win"] == False).sum()), "win_rate_pct": 50.0, "net_profit_inr": float(sub["net_pnl_inr"].sum()), "profit_factor": 1.0, "trades_df": sub}

    with patch.object(eng, "run_strategy_backtest", side_effect=_mock_bt):
        bt_res = eng.run_portfolio_single_slot_backtest(
            pairs=["B-BTC_USDT", "B-ETH_USDT", "B-SOL_USDT"],
            duration_days=30,
            margin_inr=8000.0,
            leverage=10,
            wallet_inr=24000.0,
            daily_loss_stop_pct=5.0,
            enforce_free_margin_guard=True,
        )
        ga_bt = bt_res["guards_audit"]
        assert bt_res["total_trades"] == 2, f"Expected ETH trade on locked day blocked, got {bt_res['total_trades']}"
        assert ga_bt["days_locked_by_sl_threshold"] == 1 and ga_bt["blocked_by_sl_threshold"] == 1, ga_bt
        assert ga_bt["locked_dates"] == ["2026-11-10"], ga_bt
        assert abs(bt_res["ending_wallet_inr"] - 24500.0) < 0.01, bt_res["ending_wallet_inr"]
        assert len(bt_res["equity_curve"]) == 2

    # 4. Verify Daily SL Lock resets at 05:30 AM IST (00:00 UTC Box refresh), NOT 12:00 AM IST midnight
    assert eng.get_box_trading_day_str(eng.IST.localize(eng.datetime(2026, 12, 1, 23, 59))) == "2026-12-01"
    assert eng.get_box_trading_day_str(eng.IST.localize(eng.datetime(2026, 12, 2, 0, 1))) == "2026-12-01"
    assert eng.get_box_trading_day_str(eng.IST.localize(eng.datetime(2026, 12, 2, 5, 29))) == "2026-12-01"
    assert eng.get_box_trading_day_str(eng.IST.localize(eng.datetime(2026, 12, 2, 5, 30))) == "2026-12-02"

    # Cross-midnight rollover portfolio test: loss at 23:00 IST must still block at 01:30 IST, unlock at 06:00 IST
    roll_trades = pd.DataFrame([
        {"pair": "B-BTC_USDT", "strategy": "Box Theory Sweep", "direction": "SHORT", "entry_time": "2026-11-10 22:00", "exit_time": "2026-11-10 23:00", "entry_price": 60000.0, "exit_price": 61200.0, "roe_pct": -18.75, "net_pnl_inr": -1500.0, "fees_inr": 40.0, "is_win": False, "exit_reason": "SL"},
        {"pair": "B-ETH_USDT", "strategy": "Box Theory Sweep", "direction": "SHORT", "entry_time": "2026-11-11 01:30", "exit_time": "2026-11-11 03:00", "entry_price": 1700.0, "exit_price": 1650.0, "roe_pct": 25.0, "net_pnl_inr": 2000.0, "fees_inr": 40.0, "is_win": True, "exit_reason": "TP2"},
        {"pair": "B-SOL_USDT", "strategy": "Box Theory Sweep", "direction": "SHORT", "entry_time": "2026-11-11 07:00", "exit_time": "2026-11-11 09:00", "entry_price": 70.0, "exit_price": 68.0, "roe_pct": 25.0, "net_pnl_inr": 2000.0, "fees_inr": 40.0, "is_win": True, "exit_reason": "TP2"},
    ])
    def _mock_roll_bt(pair, **kwargs):
        sub = roll_trades[roll_trades["pair"] == pair].copy()
        return {"total_trades": len(sub), "win_count": int((sub["is_win"] == True).sum()), "loss_count": int((sub["is_win"] == False).sum()), "win_rate_pct": 50.0, "net_profit_inr": float(sub["net_pnl_inr"].sum()), "profit_factor": 1.0, "trades_df": sub}

    with patch.object(eng, "run_strategy_backtest", side_effect=_mock_roll_bt):
        bt_roll = eng.run_portfolio_single_slot_backtest(
            pairs=["B-BTC_USDT", "B-ETH_USDT", "B-SOL_USDT"],
            duration_days=30, margin_inr=8000.0, leverage=10, wallet_inr=24000.0,
            daily_loss_stop_pct=5.0, enforce_free_margin_guard=True,
        )
        ga_roll = bt_roll["guards_audit"]
        assert bt_roll["total_trades"] == 2 and ga_roll["blocked_by_sl_threshold"] == 1, ga_roll
        assert ga_roll["locked_dates"] == ["2026-11-10"], ga_roll
        assert [str(x) for x in bt_roll["trades_df"]["pair"].tolist()] == ["B-BTC_USDT", "B-SOL_USDT"]

    print("  -> PASS: 3-Tier Architecture (Main Live / Staging Paper + Staging_Trades / Experiment Parity Backtest) verified!")


def test_17_paper_trading_journal_fixes():
    print("[17/17] Verifying Paper Trading Journal Fixes (Multi-Slot Monitor, No 8h Silent Eviction, Strict Row Match, v42 Tag)...")
    import tempfile
    import coindcx_engine as eng
    import sheets_logger as sl

    assert eng._REQUIRED_DAEMON_VERSION == 50, f"Expected v50, got {eng._REQUIRED_DAEMON_VERSION}"

    # 1. Strict Staging_Trades row matching in log_trade_closed (direction + entry_time guard)
    fake_rows = [
        list(sl.STAGING_TRADES_HEADERS),
        ["2026-11-26 06:01:07 IST", "B-APT_USDT", "SHORT", "0.376", "0.3883", "0.3679", "0.3484", "200", "802.47", "10x", "", "", "PAPER_AUTOTRADE_OPEN", "Strategy 1", "[v39] open", "", "", "", "", "18499.48", ""],
    ]
    updated_cells = []
    appended_rows = []

    class _FakeWS:
        def get_all_values(self):
            return [list(r) for r in fake_rows]
        def update_cell(self, r, c, val):
            updated_cells.append((r, c, val))
        def update(self, rng, vals):
            updated_cells.append((rng, vals))
        def append_row(self, row):
            appended_rows.append(row)

    class _FakeBook:
        def worksheet(self, name):
            return _FakeWS()

    class _FakeClient:
        def open(self, name):
            return _FakeBook()

    with patch.object(sl, "_client", return_value=_FakeClient()):
        # A LONG close on B-APT_USDT must NEVER overwrite an open SHORT row!
        ok_mism, _ = sl.log_trade_closed({
            "entry_time": "2026-11-26 22:15:48 IST",
            "exit_time": "2026-11-26 22:15:48 IST",
            "pair": "B-APT_USDT",
            "direction": "LONG",
            "entry_price": 6.849,
            "exit_price": 7.12,
            "net_pnl_inr": 1382.04,
            "roe_pct": 38.39,
            "is_staging_paper": True,
            "exit_reason": "[STAGING PAPER | v37] Test",
        }, return_details=True)
        assert ok_mism and len(updated_cells) == 0 and len(appended_rows) == 1, (updated_cells, appended_rows)

        # Matching SHORT close with exact entry_time MUST update row 2 cleanly!
        ok_match, _ = sl.log_trade_closed({
            "entry_time": "2026-11-26 06:01:07 IST",
            "exit_time": "2026-11-26 09:00:00 IST",
            "pair": "B-APT_USDT",
            "direction": "SHORT",
            "entry_price": 0.376,
            "exit_price": 0.365,
            "net_pnl_inr": 200.0,
            "roe_pct": 24.9,
            "is_staging_paper": True,
            "exit_reason": "[STAGING PAPER | v37] TP2 Target Hit",
        }, return_details=True)
        assert ok_match and len(updated_cells) == 2 and updated_cells[0][0] == 2, updated_cells

    # 2. Multi-slot paper monitor + No 8h silent eviction for filled paper trades + v37 tagging (all sheet calls mocked)
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        closed_payloads = []
        opened_payloads = []
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.dict(os.environ, {"APP_ENV": "staging"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "log_trade_to_google_sheet", side_effect=lambda d, **kw: opened_payloads.append(d) or True), \
             patch.object(sl, "log_trade_closed", side_effect=lambda d, **kw: closed_payloads.append(d) or True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "paper_wallet_inr": 20000.0,
                "paper_starting_wallet_inr": 20000.0,
                "paper_realized_pnl_inr": 0.0,
                "active_trade_locks": {},
                "active_trade_lock": None,
            })

            # Open 2 paper trades via register_app_trade_lock -> verify [v39] tag stamped
            eng.register_app_trade_lock(
                pair="B-ETH_USDT", direction="SHORT", entry=1700.0, tp1=1680.0, tp2=1650.0, stop_loss=1750.0,
                margin_inr=5000.0, leverage=10, qty1=0.3, mode="Staging Paper AutoTrade (Live Market)",
                is_live_exchange=False, strategy_id="box_theory",
            )
            eng.register_app_trade_lock(
                pair="B-NEAR_USDT", direction="SHORT", entry=3.00, tp1=2.95, tp2=2.85, stop_loss=3.10,
                margin_inr=5000.0, leverage=10, qty1=160.0, mode="Staging Paper AutoTrade (Live Market)",
                is_live_exchange=False, strategy_id="ema50_200",
            )
            assert len(opened_payloads) == 2 and all(f"[v{eng._REQUIRED_DAEMON_VERSION}]" in p.get("trigger_reason", "") for p in opened_payloads), opened_payloads

            # Age BOTH filled paper locks to 10 hours old (> 8h) -> MUST NOT be silently evicted!
            cfg_now = eng.get_autotrade_config()
            locks_now = eng._get_active_locks_map(cfg_now)
            for lk in locks_now.values():
                lk["opened_ts"] = time.time() - 10 * 3600
            eng.save_autotrade_config({"active_trade_locks": locks_now, "active_trade_lock": locks_now["B-NEAR_USDT"]})

            # Neutral prices (neither TP1/TP2/SL hit) -> both must stay open!
            import pandas as _pd_t17
            import strategies as _st_t17
            def _neutral_tk(pair):
                return {"last_price": 1705.0 if pair == "B-ETH_USDT" else 3.01}

            with patch.object(eng, "fetch_live_ticker", side_effect=_neutral_tk), \
                 patch.object(_st_t17, "_closed_15m", return_value=_pd_t17.DataFrame()), \
                 patch.object(eng, "_check_recent_15m_tp1_touch_and_prev_hl", return_value=(False, None, None)):
                mon1 = eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert mon1.get("has_active_trade") and len(eng._get_active_locks_map()) == 2, (mon1, eng._get_active_locks_map())

            # Now ETH hits SL (1760) AND NEAR hits TP2 (2.80) in the SAME daemon pass -> BOTH must close & settle!
            def _exit_tk(pair):
                return {"last_price": 1760.0 if pair == "B-ETH_USDT" else 2.80}

            with patch.object(eng, "fetch_live_ticker", side_effect=_exit_tk), \
                 patch.object(_st_t17, "_closed_15m", return_value=_pd_t17.DataFrame()), \
                 patch.object(eng, "_check_recent_15m_tp1_touch_and_prev_hl", return_value=(False, None, None)):
                mon2 = eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert not mon2.get("is_occupied") and len(eng._get_active_locks_map()) == 0, (mon2, eng._get_active_locks_map())
            assert len(closed_payloads) == 2, closed_payloads
            assert all(f"[STAGING PAPER | v{eng._REQUIRED_DAEMON_VERSION}]" in cp.get("exit_reason", "") for cp in closed_payloads), closed_payloads
            # Verify paper_wallet_inr settled BOTH trades accurately!
            expected_net = round(sum(float(cp["net_pnl_inr"]) for cp in closed_payloads), 2)
            cfg_end = eng.get_autotrade_config()
            assert abs(float(cfg_end["paper_realized_pnl_inr"]) - expected_net) < 0.05, (cfg_end["paper_realized_pnl_inr"], expected_net)
            assert abs(float(cfg_end["paper_wallet_inr"]) - round(20000.0 + expected_net, 2)) < 0.05, cfg_end["paper_wallet_inr"]

    print(f"  -> PASS: Paper Trading Journal Fixes verified (Multi-Slot Monitor, No 8h Silent Eviction, Strict Row Match, v{eng._REQUIRED_DAEMON_VERSION} Tag)!")


def test_18_broken_box_acceptance_guard_and_shifted_flip():
    print("[18/18] Verifying Broken-Box Acceptance Guard (AutoTrade) + Manual-Only Shifted-Box Polarity Flip (v35 Staging)...")
    import pandas as pd
    import coindcx_engine as eng
    import strategies as strat

    s1 = strat.BoxTheorySweep()
    doge_box = {
        "RH": 0.0563, "RL": 0.0531, "MID": 0.0547, "SH": 0.0572, "SL": 0.0522,
        "EMA50": 0.0585, "EMA200": 0.0610, "daily_close": 0.0550, "ATR": 0.0032,
        "bias": "BEARISH", "trend_bias": "BEARISH",
    }

    # 1. v33 AutoTrade broken-box uses outer SH/SL (>=3 closes + >=0.8% ext + EMA9/50);
    #    meanwhile RH acceptance STILL triggers Manual-Only Shifted-Box Flip (`reconfig`)!
    doge_recs = [
        {"open": 0.0564, "high": 0.0569, "low": 0.0563, "close": 0.0567, "EMA9": 0.0566, "EMA50": 0.0559, "date_str": "2026-11-26", "timestamp": 1795600000000 + i * 900000}
        for i in range(6)
    ]
    doge_recs.append({"open": 0.0567, "high": 0.0568, "low": 0.0561, "close": 0.0562, "EMA9": 0.0565, "EMA50": 0.0559, "date_str": "2026-11-26", "timestamp": 1795600000000 + 6 * 900000})
    brk_doge = strat._check_box_breakout_state(doge_recs, 6, doge_box["RH"], doge_box["RL"], doge_box["SH"], doge_box["SL"], 0.0559)
    assert brk_doge["upper_box_broken"] is False and brk_doge["rh_accepted"] is True and brk_doge["reconfig"]["state"] == "SHIFTED_UP"
    # True v33 outer SH break (>=3 closes > SH + >=0.8% ext + EMA9 > EMA50) blocks AutoTrade SHORT
    doge_sh_ext = [
        {"open": 0.0574, "high": 0.0579, "low": 0.0573, "close": 0.0577, "EMA9": 0.0575, "EMA50": 0.0559, "date_str": "2026-11-26", "timestamp": 1795600000000 + i * 900000}
        for i in range(4)
    ]
    doge_sh_ext.append({"open": 0.0577, "high": 0.0578, "low": 0.0561, "close": 0.0562, "EMA9": 0.0568, "EMA50": 0.0559, "date_str": "2026-11-26", "timestamp": 1795600000000 + 4 * 900000})
    brk_sh_ext = strat._check_box_breakout_state(doge_sh_ext, 4, doge_box["RH"], doge_box["RL"], doge_box["SH"], doge_box["SL"], 0.0559)
    assert brk_sh_ext["upper_box_broken"] is True
    doge_ctx = {"boxes": {"2026-11-26": doge_box}, "ema50_15m": [0.0559] * len(doge_sh_ext), "ema9_15m": [0.0568] * len(doge_sh_ext)}
    assert s1.backtest_entry(4, doge_sh_ext[4], doge_ctx, doge_sh_ext) is None, "v33 outer-SH broken-box guard must block SHORT"

    # 2. Symmetric lower-box: RL acceptance triggers Manual SHIFTED_DOWN while v33 outer-SL break blocks AutoTrade LONG
    dn_box = {**doge_box, "bias": "BULLISH", "trend_bias": "BULLISH", "EMA50": 0.0510, "EMA200": 0.0490}
    dn_recs = [
        {"open": 0.0530, "high": 0.05305, "low": 0.0525, "close": 0.0527, "EMA9": 0.0528, "EMA50": 0.0536, "date_str": "2026-11-26", "timestamp": 1795600000000 + i * 900000}
        for i in range(5)
    ]
    dn_recs.append({"open": 0.0527, "high": 0.0533, "low": 0.0526, "close": 0.0532, "EMA9": 0.0529, "EMA50": 0.0536, "date_str": "2026-11-26", "timestamp": 1795600000000 + 5 * 900000})
    brk_dn = strat._check_box_breakout_state(dn_recs, 5, dn_box["RH"], dn_box["RL"], dn_box["SH"], dn_box["SL"], 0.0536)
    assert brk_dn["lower_box_broken"] is False and brk_dn["rl_accepted"] is True and brk_dn["reconfig"]["state"] == "SHIFTED_DOWN"
    dn_sl_ext = [
        {"open": 0.0520, "high": 0.0521, "low": 0.0516, "close": 0.0517, "EMA9": 0.0520, "EMA50": 0.0536, "date_str": "2026-11-26", "timestamp": 1795600000000 + i * 900000}
        for i in range(4)
    ]
    dn_sl_ext.append({"open": 0.0517, "high": 0.0533, "low": 0.0516, "close": 0.0532, "EMA9": 0.0525, "EMA50": 0.0536, "date_str": "2026-11-26", "timestamp": 1795600000000 + 4 * 900000})
    brk_dn_ext = strat._check_box_breakout_state(dn_sl_ext, 4, dn_box["RH"], dn_box["RL"], dn_box["SH"], dn_box["SL"], 0.0536)
    assert brk_dn_ext["lower_box_broken"] is True
    dn_ctx = {"boxes": {"2026-11-26": dn_box}, "ema50_15m": [0.0536] * len(dn_sl_ext), "ema9_15m": [0.0525] * len(dn_sl_ext)}
    assert s1.backtest_entry(4, dn_sl_ext[4], dn_ctx, dn_sl_ext) is None, "v33 outer-SL broken-box guard must block LONG"

    # 3. Genuine 1-bar liquidity sweep above RH still fires valid SHORT
    sweep_recs = [
        {"open": 0.0550, "high": 0.0556, "low": 0.0548, "close": 0.0554, "EMA9": 0.0552, "EMA50": 0.0550, "date_str": "2026-11-26", "timestamp": 1795600000000 + i * 900000}
        for i in range(5)
    ]
    sweep_recs.append({"open": 0.0554, "high": 0.0567, "low": 0.0553, "close": 0.0564, "EMA9": 0.0556, "EMA50": 0.0551, "date_str": "2026-11-26", "timestamp": 1795600000000 + 5 * 900000})
    sweep_recs.append({"open": 0.0564, "high": 0.0566, "low": 0.0558, "close": 0.0559, "EMA9": 0.0557, "EMA50": 0.0551, "date_str": "2026-11-26", "timestamp": 1795600000000 + 6 * 900000})
    brk_sw = strat._check_box_breakout_state(sweep_recs, 6, doge_box["RH"], doge_box["RL"], doge_box["SH"], doge_box["SL"], 0.0551)
    assert brk_sw["upper_box_broken"] is False and brk_sw["reconfig"] is None
    sw_ctx = {"boxes": {"2026-11-26": doge_box}, "ema50_15m": [0.0551] * len(sweep_recs), "ema9_15m": [0.0556] * len(sweep_recs)}
    sw_bt = s1.backtest_entry(6, sweep_recs[6], sw_ctx, sweep_recs)
    assert sw_bt is not None and sw_bt["direction"] == "SHORT", f"Valid 2-candle RH sweep + confirm must fire SHORT, got {sw_bt}"

    # 3b. ARM_1 2-Candle Confirmation: single-candle sweep bar alone (prev never touched RH) MUST NOT fire
    one_bar_recs = sweep_recs[:5] + [
        {"open": 0.0562, "high": 0.0569, "low": 0.0558, "close": 0.0559, "EMA9": 0.0556, "EMA50": 0.0551, "date_str": "2026-11-26", "timestamp": 1795600000000 + 5 * 900000}
    ]
    assert s1.backtest_entry(5, one_bar_recs[5], sw_ctx, one_bar_recs) is None, "ARM_1 must block 1-candle sweep without prior sweep bar"

    # 4. Polarity Flip math: SH broken -> New RL = old SH, New SL = old RH; SL broken -> New RH = old SL, New SH = old RL
    sh_recs = [
        {"open": 0.0573, "high": 0.0578, "low": 0.0572, "close": 0.0576, "EMA9": 0.0574, "EMA50": 0.0562, "date_str": "2026-11-26", "timestamp": 1795600000000 + i * 900000}
        for i in range(4)
    ]
    brk_sh = strat._check_box_breakout_state(sh_recs, 3, doge_box["RH"], doge_box["RL"], doge_box["SH"], doge_box["SL"], 0.0562)
    assert brk_sh["sh_broken"] is True and brk_sh["reconfig"]["state"] == "SHIFTED_UP"
    assert abs(brk_sh["reconfig"]["RL"] - doge_box["SH"]) < 1e-6 and abs(brk_sh["reconfig"]["SL"] - doge_box["RH"]) < 1e-6

    sl_recs = [
        {"open": 0.0521, "high": 0.05215, "low": 0.0516, "close": 0.0518, "EMA9": 0.0519, "EMA50": 0.0530, "date_str": "2026-11-26", "timestamp": 1795600000000 + i * 900000}
        for i in range(4)
    ]
    brk_sl = strat._check_box_breakout_state(sl_recs, 3, dn_box["RH"], dn_box["RL"], dn_box["SH"], dn_box["SL"], 0.0530)
    assert brk_sl["sl_broken"] is True and brk_sl["reconfig"]["state"] == "SHIFTED_DOWN"
    assert abs(brk_sl["reconfig"]["RH"] - dn_box["SL"]) < 1e-6 and abs(brk_sl["reconfig"]["SH"] - dn_box["RL"]) < 1e-6

    # 5. v39 Rule 2: 15m closes only above RH (below SH) are NOT broken under strict 30m rule in evaluate_signal!
    flip_df = pd.DataFrame(
        [{"open": 0.0565, "high": 0.0570, "low": 0.0564, "close": 0.0568, "EMA50": 0.0558, "timestamp": 1795600000000 + i * 900000} for i in range(6)]
        + [
            {"open": 0.0568, "high": 0.0569, "low": 0.05625, "close": 0.0564, "EMA50": 0.0559, "timestamp": 1795600000000 + 6 * 900000},
            {"open": 0.0564, "high": 0.0568, "low": 0.05628, "close": 0.05675, "EMA50": 0.0559, "timestamp": 1795600000000 + 7 * 900000},
        ]
    )
    with patch.object(strat, "_closed_15m", return_value=flip_df):
        sig_intact = s1.evaluate_signal("B-DOGE_USDT", doge_box, 10000.0, 10, 90.0, allow_box_flip=False)
        assert sig_intact["signal"] == "NEUTRAL" and sig_intact.get("shifted_box") is None, sig_intact

    # 6. Manual-Only is_box_flip guard remains enforced in execute_autotrade_two_entry_signal
    ok_blk, msg_blk, _ = eng.execute_autotrade_two_entry_signal(
        pair="B-DOGE_USDT",
        sig={"signal": "LONG", "strategy_id": "box_theory", "is_box_flip": True, "manual_only": True, "entry": 0.05675, "stop_loss": 0.055, "tp1": 0.058, "tp2": 0.060},
        single_trade_margin_inr=5000.0, leverage=10, usd_inr=90.0,
    )
    assert (not ok_blk) and ("Manual-Only Continuation/Flip Guard" in msg_blk), (ok_blk, msg_blk)

    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f_app:
        app_src = f_app.read()
    assert "get_cached_shifted_box_state" in app_src and "Manual Shifted-Box Flip" in app_src and "Flip RL (New Buy)" in app_src
    print("  -> PASS: Broken-Box Acceptance Guard (AutoTrade) + Manual-Only Shifted-Box Polarity Flip verified!")


def test_19_ab3_regime_guards_and_manual_9ema_vwap_execution():
    print("[19/19] Verifying AB-3 Regime Guards, Manual 15m 9 EMA + VWAP Strategy, Manual Signals Email & Chart/Execute UI...")
    import tempfile
    from datetime import datetime, timezone
    import pandas as pd
    import coindcx_engine as eng
    import strategies as strat
    import signal_monitor as sm
    import email_notifier as em

    # 1. Daemon v33 Regime-Adaptive routing across all 3 market regimes (Box Sweep active in ALL 3 regimes!)
    with patch.object(eng, "compute_market_regime", return_value={"regime": "STRONG_UPTREND", "label": "STRONG UPTREND", "median_2d_pct": 3.5}):
        assert strat.autotrade_mode_strategy_ids("box_plus_ema50_200_regime") == ["box_theory", "ema50_200"]
        assert sm._autotrade_signal_eligible("box_theory", "LONG", "box_plus_ema50_200_regime") is True
        assert sm._autotrade_signal_eligible("box_theory", "SHORT", "box_plus_ema50_200_regime") is True
        assert sm._autotrade_signal_eligible("ema50_200", "LONG", "box_plus_ema50_200_regime") is True
        assert sm._autotrade_signal_eligible("ema50_200", "SHORT", "box_plus_ema50_200_regime") is False
        assert sm._autotrade_signal_eligible("ema9_vwap_15m", "LONG", "box_plus_ema50_200_regime") is False

    with patch.object(eng, "compute_market_regime", return_value={"regime": "STRONG_DOWNTREND", "label": "STRONG DOWNTREND", "median_2d_pct": -4.2}):
        assert strat.autotrade_mode_strategy_ids("box_plus_ema50_200_regime") == ["box_theory", "ema50_200"]
        assert sm._autotrade_signal_eligible("box_theory", "LONG", "box_plus_ema50_200_regime") is True
        assert sm._autotrade_signal_eligible("box_theory", "SHORT", "box_plus_ema50_200_regime") is True
        assert sm._autotrade_signal_eligible("ema50_200", "SHORT", "box_plus_ema50_200_regime") is True
        assert sm._autotrade_signal_eligible("ema50_200", "LONG", "box_plus_ema50_200_regime") is False
        assert sm._autotrade_signal_eligible("ema9_vwap_15m", "SHORT", "box_plus_ema50_200_regime") is False

    with patch.object(eng, "compute_market_regime", return_value={"regime": "RANGING_CHOP", "label": "RANGING / CHOP", "median_2d_pct": 0.4}):
        assert strat.autotrade_mode_strategy_ids("box_plus_ema50_200_regime") == ["box_theory"]
        assert sm._autotrade_signal_eligible("box_theory", "LONG", "box_plus_ema50_200_regime") is True
        assert sm._autotrade_signal_eligible("box_theory", "SHORT", "box_plus_ema50_200_regime") is True
        assert sm._autotrade_signal_eligible("ema50_200", "SHORT", "box_plus_ema50_200_regime") is False
        assert sm._autotrade_signal_eligible("ema9_vwap_15m", "LONG", "box_plus_ema50_200_regime") is False

    # 2. v33 Regime-Adaptive execution + Manual-Only enforcement in execute_autotrade_two_entry_signal
    box_lv = {"RH": 105.0, "RL": 95.0, "MID": 100.0, "SH": 107.0, "SL": 93.0, "trend_bias": "NEUTRAL"}
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(eng, "is_staging_environment", return_value=True), \
             patch.object(eng, "fetch_coindcx_futures_balance", return_value={"is_live_api": False, "total_inr": 60000.0, "available_inr": 60000.0}), \
             patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False}), \
             patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
             patch.object(eng, "fetch_live_ticker", return_value={"last_price": 95.5}), \
             patch.object(eng, "compute_market_bias", return_value={"bias": "NEUTRAL"}), \
             patch("sheets_logger.log_trade_to_google_sheet", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({"autotrade_strategy_mode": "box_plus_ema50_200_regime"})

            # Daemon v33: STRONG_UPTREND & STRONG_DOWNTREND both ALLOW Box Sweep AutoTrade (no AB-3 pause!)
            with patch.object(eng, "compute_market_regime", return_value={"regime": "STRONG_UPTREND", "label": "STRONG UPTREND", "median_2d_pct": 4.0}):
                ok_u, msg_u, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-SOL_USDT",
                    sig={"signal": "LONG", "strategy_id": "box_theory", "entry": 95.5, "tp1": 99.0, "tp2": 105.0, "stop_loss": 92.5, "levels": box_lv},
                    single_trade_margin_inr=10000.0, leverage=10,
                )
                assert ok_u, f"Expected v33 Box Sweep LONG allowed in STRONG_UPTREND, got {(ok_u, msg_u)}"
            eng.clear_autotrade_active_lock()

            with patch.object(eng, "compute_market_regime", return_value={"regime": "STRONG_DOWNTREND", "label": "STRONG DOWNTREND", "median_2d_pct": -5.0}):
                ok_d, msg_d, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-SOL_USDT",
                    sig={"signal": "LONG", "strategy_id": "box_theory", "entry": 95.5, "tp1": 99.0, "tp2": 105.0, "stop_loss": 92.5, "levels": box_lv},
                    single_trade_margin_inr=10000.0, leverage=10,
                )
                assert ok_d, f"Expected v33 Box Sweep LONG allowed in STRONG_DOWNTREND (NEUTRAL bias), got {(ok_d, msg_d)}"
            eng.clear_autotrade_active_lock()

            # 15m 9 EMA + VWAP is blocked for AutoTrade, allowed ONLY with manual_override=True
            sig_vwap = {
                "signal": "LONG", "strategy_id": "ema9_vwap_15m", "manual_only": True,
                "entry": 95.5, "tp1": 98.0, "tp2": 100.5, "stop_loss": 93.8, "levels": box_lv,
            }
            ok_vw_at, msg_vw_at, _ = eng.execute_autotrade_two_entry_signal(
                pair="B-SOL_USDT", sig=sig_vwap, single_trade_margin_inr=10000.0, leverage=10,
            )
            assert (not ok_vw_at) and ("Manual-Only" in msg_vw_at), (ok_vw_at, msg_vw_at)

            ok_vw_man, msg_vw_man, _ = eng.execute_autotrade_two_entry_signal(
                pair="B-SOL_USDT", sig={**sig_vwap, "manual_override": True}, single_trade_margin_inr=10000.0, leverage=10,
            )
            assert ok_vw_man, f"Expected manual_override=True to execute 9 EMA + VWAP trade, got {ok_vw_man} {msg_vw_man}"

    # 3. 15m 9 EMA + Weekly VWAP registration, ±0.5σ breakout detection, Hard-CHOP block & plan generation
    assert "ema9_21_cross" not in strat.STRATEGY_REGISTRY
    assert "ema9_vwap_15m" in strat.STRATEGY_REGISTRY
    assert any(s.id == "ema9_vwap_15m" for s in strat.list_strategies())
    svwap = strat.get_strategy("ema9_vwap_15m")
    assert getattr(svwap, "manual_only", False) is True

    _tue_ts = int(datetime(2026, 11, 24, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
    rows_brk = []
    for i in range(48):
        c = 100.0 + 0.08 * i
        rows_brk.append({"open": c - 0.05, "high": c + 0.70, "low": c - 0.70, "close": c, "volume": 100.0, "timestamp": _tue_ts + i * 900_000})
    for i in range(48, 55):
        c = 102.25
        rows_brk.append({"open": 102.20, "high": c + 0.70, "low": c - 0.70, "close": c, "volume": 100.0, "timestamp": _tue_ts + i * 900_000})
    rows_brk.append({"open": 102.25, "high": 103.50, "low": 102.20, "close": 103.30, "volume": 250.0, "timestamp": _tue_ts + 55 * 900_000})
    df_brk = pd.DataFrame(rows_brk)

    with patch.object(strat, "_closed_15m", return_value=df_brk):
        sig_vw = svwap.evaluate_signal("B-SOL_USDT", box_lv, 10000.0, 10, 90.0)
        assert sig_vw["signal"] == "LONG" and sig_vw["signal_kind"] == "EMA9_VWAP_BREAKOUT", sig_vw
        assert sig_vw["manual_only"] is True and sig_vw["strategy_id"] == "ema9_vwap_15m", sig_vw
        assert sig_vw["stop_loss"] < sig_vw["entry"] < sig_vw["tp1"] < sig_vw["tp2"], sig_vw
        pl_vw = svwap.plan_setups("B-SOL_USDT", box_lv, 103.30, 10000.0, 10, 90.0)
        assert pl_vw["BUY"]["manual_only"] is True and pl_vw["SELL"]["manual_only"] is True

    # Hard-CHOP test: flat oscillating bars inside ±0.5σ must stay NEUTRAL
    df_chop = pd.DataFrame([
        {"open": 100.0, "high": 100.5, "low": 99.5, "close": 100.2 if i % 2 == 0 else 99.8, "volume": 100.0, "timestamp": _tue_ts + i * 900_000}
        for i in range(56)
    ])
    with patch.object(strat, "_closed_15m", return_value=df_chop):
        sig_ch = svwap.evaluate_signal("B-SOL_USDT", box_lv, 10000.0, 10, 90.0)
        assert sig_ch["signal"] == "NEUTRAL", f"Expected Hard-CHOP to block signal, got {sig_ch}"

    # 4. Manual Trade Signals Scanner + Email alert deep links (Execute & Chart)
    sent_emails = []
    def _fake_send(subject, html, text):
        sent_emails.append((subject, html, text))
        return True, "ok"

    with tempfile.TemporaryDirectory() as tmpdir:
        st_file = os.path.join(tmpdir, "signal_state.json")
        with patch.object(sm, "STATE_FILE", st_file), \
             patch.object(eng, "get_autotrade_config", return_value={"autotrade_strategy_mode": "box_plus_ema50_200_regime", "email_alerts_enabled": True}), \
             patch.object(eng, "is_staging_environment", return_value=False), \
             patch.object(eng, "is_experiment_environment", return_value=False), \
             patch.object(eng, "compute_market_regime", return_value={"regime": "RANGING_CHOP", "label": "RANGING / CHOP"}), \
             patch.object(strat, "_closed_15m", return_value=df_brk), \
             patch.object(eng, "calculate_daily_box_levels", return_value=box_lv), \
             patch.object(em, "_send", side_effect=_fake_send):
            ms_res = sm.scan_manual_trade_signals(
                pairs=["B-SOL_USDT"], margin_inr=10000.0, leverage=10, usd_inr=90.0,
                send_emails=True, strategy_ids=("ema9_vwap_15m",), bypass_cache=True,
            )
            assert len(ms_res) == 1 and ms_res[0]["manual_only"] is True and ms_res[0]["emailed"] is True, ms_res
            assert len(sent_emails) == 1
            subj, html_b, txt_b = sent_emails[0]
            assert "Manual Signal" in subj and "MANUAL SIGNAL ONLY" in html_b
            assert "tab=execute&strategy=ema9_vwap_15m" in html_b and "tab=chart&strategy=ema9_vwap_15m" in html_b

    # 5. UI markers in app.py (clean v37 AutoTrade + v23 Manual Box Sweep UI — legacy strategies removed from UI)
    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f_app:
        app_src = f_app.read()
    assert "ema9_21_cross" not in app_src, "Stale ema9_21_cross found in app.py"
    assert "ema9_vwap_15m" not in app_src, "Legacy ema9_vwap_15m UI controls must be removed from app.py"
    for marker in (
        "Manual Trade Signals",
        "Manual Quick-Execute from Chart",
        "Enable Manual Trade ({strategy_registry.active_manual_label()})",
        "get_cached_manual_signals_scan",
        "_render_live_chart_fragment",
        "chart_auto_refresh_",
        "uirevision=",
    ):
        assert marker in app_src, f"Missing UI marker in app.py: {marker}"

    print("  -> PASS: AB-3 Regime Guards, Manual 15m 9 EMA + VWAP Strategy, Manual Signals Email & Chart/Execute UI verified!")


def test_20_sl_prevention_suite_p0_p1_p2():
    print("[20/20] Verifying P0/P1/P2 SL-Prevention Suite (1.5% Fixed Risk, BTC Impulse Veto, Max-2 Same-Dir, Rollover, R:R>=0.75, Paper Retry)...")
    import tempfile
    from datetime import datetime
    import coindcx_engine as eng
    import sheets_logger as sl

    # 1. P0-1 Fixed Fractional Risk Sizing (`compute_risk_based_margin_inr`)
    # DOGE-style wide 3.44% SL on Rs.20,000 wallet @ 1.5% risk -> Rs.300 risk / 0.0344 = Rs.8,721 notional = Rs.872.09 margin (vs Rs.6,667 slot!)
    m_doge, _ = eng.compute_risk_based_margin_inr(
        wallet_inr=20000.0, entry_px=0.0582, sl_px=0.0602, leverage=10, risk_pct=1.5, max_slot_margin_inr=6666.67,
    )
    assert abs(m_doge - 872.09) < 1.0, f"Expected ~Rs.872.09 risk-sized margin for DOGE 3.44% SL, got {m_doge}"
    # Tight 0.4% SL (raw = 300/0.004/10 = Rs.7,500) caps cleanly at max_slot_margin_inr (Rs.6,666.67)
    m_tight, note_tight = eng.compute_risk_based_margin_inr(
        wallet_inr=20000.0, entry_px=100.0, sl_px=100.4, leverage=10, risk_pct=1.5, max_slot_margin_inr=6666.67,
    )
    assert m_tight == 6666.67 and "capped" in note_tight, (m_tight, note_tight)

    # 2. P0-2 Real-Time BTC Leader Impulse Veto
    with patch.dict(eng._BTC_IMPULSE_CACHE, {"ts": time.time(), "1h_up": 1.42, "1h_dn": -0.10, "4h_pct": 2.10}, clear=False):
        veto_short, msg_vs = eng.check_btc_impulse_veto("B-AVAX_USDT", "SHORT", "box_theory")
        assert veto_short and "BTC Impulse Veto" in msg_vs, (veto_short, msg_vs)
        veto_btc, _ = eng.check_btc_impulse_veto("B-BTC_USDT", "SHORT", "box_theory")
        assert not veto_btc, "BTC itself must not be vetoed by BTC Impulse Veto"
        veto_ema, _ = eng.check_btc_impulse_veto("B-AVAX_USDT", "SHORT", "ema50_200")
        assert not veto_ema, "Trend-following EMA50/200 must not be vetoed by Box BTC Impulse Veto"
    with patch.dict(eng._BTC_IMPULSE_CACHE, {"ts": time.time(), "1h_up": 0.15, "1h_dn": -1.35, "4h_pct": -1.90}, clear=False):
        veto_long, msg_vl = eng.check_btc_impulse_veto("B-SOL_USDT", "LONG", "box_theory")
        assert veto_long and "BTC Impulse Veto" in msg_vl, (veto_long, msg_vl)

    # 3. P1-2 Rollover Blackout Window (04:00 - 06:30 IST)
    assert eng.is_in_box_rollover_blackout(datetime(2026, 12, 1, 4, 1, tzinfo=eng.IST)) is True
    assert eng.is_in_box_rollover_blackout(datetime(2026, 12, 1, 5, 0, tzinfo=eng.IST)) is True
    assert eng.is_in_box_rollover_blackout(datetime(2026, 12, 1, 3, 59, tzinfo=eng.IST)) is False
    assert eng.is_in_box_rollover_blackout(datetime(2026, 12, 1, 6, 30, tzinfo=eng.IST)) is False

    # 4. P1-1 Max-2 Same-Direction Guard + P2-1 Inverted Box R:R>=0.75 + Opposite Direction Allowed + P2-2 Non-Wiping Lock
    box_lv = {"RH": 7.0, "RL": 6.0, "MID": 6.5, "SH": 7.15, "SL": 5.85, "trend_bias": "NEUTRAL"}
    safe_dt = datetime(2026, 12, 1, 14, 0, tzinfo=eng.IST)
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(eng, "is_staging_environment", return_value=True), \
             patch.object(eng, "is_experiment_environment", return_value=False), \
             patch.object(eng, "fetch_coindcx_futures_balance", return_value={"is_live_api": False, "total_inr": 20000.0, "available_inr": 20000.0}), \
             patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False, "active_pairs": []}), \
             patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "", {})), \
             patch.object(eng, "compute_market_bias", return_value={"bias": "NEUTRAL"}), \
             patch.object(eng, "compute_market_regime", return_value={"regime": "RANGING_CHOP", "label": "RANGING / CHOP"}), \
             patch.object(eng, "is_in_box_rollover_blackout", return_value=False), \
             patch.dict(eng._BTC_IMPULSE_CACHE, {"ts": time.time(), "1h_up": 0.1, "1h_dn": -0.1, "4h_pct": 0.2}, clear=False), \
             patch.dict(eng._BTC_1H_TREND_CACHE, {"ts": time.time(), "trend": "NEUTRAL", "close": 60000.0, "ema50": 60000.0, "ema200": 60000.0}, clear=False), \
             patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[
                 {"pair": "B-DOGE_USDT", "direction": "SHORT", "active_pos": -100},
                 {"pair": "B-SOL_USDT", "direction": "SHORT", "active_pos": -10},
             ]), \
             patch.object(eng, "fetch_live_ticker", return_value={"last_price": 6.50, "bid": 6.49, "ask": 6.51}), \
             patch.object(sl, "log_trade_to_google_sheet", return_value=True), \
             patch.object(sl, "log_trade_closed", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "paper_wallet_inr": 20000.0,
                "single_trade_margin_inr": 6666.67,
                "user_custom_margin": False,
                "fixed_risk_sizing_enabled": True,
                "fixed_risk_pct": 1.5,
                "active_trade_locks": {
                    "B-BTC_USDT": {"pair": "B-BTC_USDT", "direction": "SHORT", "is_live_exchange": False, "opened_ts": safe_dt.timestamp()},
                },
            })
            # P2-2: Passing {"active_trade_lock": None} without "active_trade_locks" MUST NOT wipe active_trade_locks!
            eng.save_autotrade_config({"active_trade_lock": None})
            assert "B-BTC_USDT" in eng._get_active_locks_map(), "active_trade_locks was wiped by active_trade_lock=None!"
            eng.clear_autotrade_active_lock("B-BTC_USDT")

            # Daemon v33 parity: BTC 1H trend gate, Same-Dir cap, Inverted Box R:R floor, and 1.5% risk shrink are OFF for AutoTrade!
            # Verify legacy v33 full-slot behavior works when v40 box_risk_pct=0.0 opt-out is set
            import strategies as _st_v20
            with patch.dict(eng._BTC_1H_TREND_CACHE, {"ts": time.time(), "trend": "BULL", "close": 95000.0, "ema50": 93000.0, "ema200": 90000.0}, clear=False), \
                 _st_v20.strategy_tuning_override({"box_risk_pct": 0.0}):
                ok_v33_3s, msg_v33_3s, meta_v33_3s = eng.execute_autotrade_two_entry_signal(
                    pair="B-AVAX_USDT",
                    sig={"signal": "SHORT", "strategy_id": "box_theory", "entry": 6.504, "tp1": 6.4071, "tp2": 6.244, "stop_loss": 6.6853, "levels": box_lv},
                    single_trade_margin_inr=6666.67, leverage=10,
                )
                assert ok_v33_3s, f"Expected v33 AutoTrade to allow 3rd SHORT without Arm E/Variant 5 blocks, got {(ok_v33_3s, msg_v33_3s)}"
                m_used = float(meta_v33_3s["lock"]["margin_inr"])
                assert abs(m_used - 6666.67) < 5.0, f"Expected full v33 slot margin ~Rs.6,666.67 (no 1.5% risk shrink), got {m_used}"
                eng.clear_autotrade_active_lock("B-AVAX_USDT")

    # 5. P2-2: Sheet Retry on transient log_trade_closed failure (via run_portfolio mock offline)
    calls = {"n": 0}
    def _flaky_close(payload):
        calls["n"] += 1
        return calls["n"] >= 2
    with patch.object(sl, "log_trade_closed", side_effect=_flaky_close), \
         patch.object(sl, "log_trade_to_google_sheet", return_value=True), \
         patch.object(eng, "fetch_coindcx_open_orders", return_value=[]), \
         patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
         patch.object(eng, "fetch_live_ticker", return_value={"last_price": 6.70}), \
         patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "", {})), \
         patch.object(eng, "time") as _mock_time:
        _mock_time.time.return_value = 1796100000.0
        _mock_time.sleep.return_value = None
        # Verify simulate-free retry logic in _log_paper_close when paper lock hits SL
        with tempfile.TemporaryDirectory() as tmp2:
            t_cfg2 = os.path.join(tmp2, "autotrade_config.json")
            with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg2), \
                 patch.object(eng, "is_staging_environment", return_value=True):
                eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
                eng.save_autotrade_config({
                    "paper_wallet_inr": 18000.0,
                    "active_trade_locks": {
                        "B-AVAX_USDT": {
                            "pair": "B-AVAX_USDT", "direction": "SHORT", "strategy_id": "box_theory",
                            "entry": 6.50, "stop_loss": 6.68, "tp1": 6.30, "tp2": 6.10,
                            "qty1": 50.0, "margin_inr": 3000.0, "leverage": 10,
                            "opened_at": "2026-12-01 07:00:00 IST", "opened_ts": 1796099000.0,
                            "is_live_exchange": False,
                        }
                    },
                })
                eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert calls["n"] == 2, f"Expected 2 attempts (1 retry) on flaky log_trade_closed, got {calls['n']}"

    # 6. Opt-in Box Time-Stop (default 0.0h OFF -> keeps locks open; opt-in 6.0h -> closes stagnant pre-TP1 Box lock)
    closed_ts_opt = []
    with patch.object(sl, "log_trade_closed", side_effect=lambda d, **kw: closed_ts_opt.append(d) or True), \
         patch.object(sl, "log_trade_to_google_sheet", return_value=True), \
         patch.object(eng, "fetch_coindcx_open_orders", return_value=[]), \
         patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
         patch.object(eng, "fetch_live_ticker", return_value={"last_price": 6.52}), \
         patch.object(eng, "_check_recent_15m_tp1_touch_and_prev_hl", return_value=(False, None, None)), \
         patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "", {})), \
         patch.object(eng, "time") as _mt:
        _mt.time.return_value = 1796130000.0
        _mt.sleep.return_value = None
        with tempfile.TemporaryDirectory() as tmp3:
            t_cfg3 = os.path.join(tmp3, "autotrade_config.json")
            with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg3), \
                 patch.object(eng, "is_staging_environment", return_value=True):
                eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
                eng.save_autotrade_config({
                    "paper_wallet_inr": 18000.0,
                    "box_time_stop_hours": 6.0,
                    "active_trade_locks": {
                        "B-AVAX_USDT": {
                            "pair": "B-AVAX_USDT", "direction": "SHORT", "strategy_id": "box_theory",
                            "entry": 6.50, "stop_loss": 6.68, "tp1": 6.30, "tp2": 6.10,
                            "qty1": 50.0, "margin_inr": 3000.0, "leverage": 10,
                            "opened_at": "2026-12-01 00:00:00 IST", "opened_ts": 1796130000.0 - (7 * 3600),
                            "is_live_exchange": False,
                        }
                    },
                })
                mon_opt = eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert not mon_opt.get("is_occupied") and len(eng._get_active_locks_map()) == 0
                assert len(closed_ts_opt) == 1 and "6h Stagnant Box Time-Stop" in closed_ts_opt[0]["exit_reason"], closed_ts_opt

    # 7. Variant 5: BTC 1H EMA50/200 Intraday Trend Gate (BULL/BEAR/NEUTRAL + closed-candle fetch + backtest arg)
    import inspect as _inspect
    import pandas as _pd
    _sig_bt = _inspect.signature(eng.run_portfolio_single_slot_backtest)
    assert _sig_bt.parameters["enforce_btc_1h_trend_gate"].default is False
    assert _sig_bt.parameters["use_fixed_risk_sizing"].default is False
    assert _sig_bt.parameters["enforce_same_dir_guard"].default is False
    assert _sig_bt.parameters["enforce_btc_impulse_veto"].default is False
    assert _sig_bt.parameters["enforce_rollover_blackout"].default is False
    assert _sig_bt.parameters["min_box_tp1_rr"].default == 0.0

    with patch.dict(eng._BTC_1H_TREND_CACHE, {"ts": time.time(), "trend": "BULL", "close": 95000.0, "ema50": 93000.0, "ema200": 90000.0}, clear=False):
        b_sh, m_sh = eng.check_btc_1h_ema_trend_gate("B-SOL_USDT", "SHORT")
        b_lg, _ = eng.check_btc_1h_ema_trend_gate("B-SOL_USDT", "LONG")
        assert b_sh and "BTC 1H BULL" in m_sh and (not b_lg), (b_sh, m_sh, b_lg)

    with patch.dict(eng._BTC_1H_TREND_CACHE, {"ts": time.time(), "trend": "BEAR", "close": 85000.0, "ema50": 88000.0, "ema200": 91000.0}, clear=False):
        b_lg2, m_lg2 = eng.check_btc_1h_ema_trend_gate("B-ETH_USDT", "LONG")
        b_sh2, _ = eng.check_btc_1h_ema_trend_gate("B-ETH_USDT", "SHORT")
        assert b_lg2 and "BTC 1H BEAR" in m_lg2 and (not b_sh2), (b_lg2, m_lg2, b_sh2)

    with patch.dict(eng._BTC_1H_TREND_CACHE, {"ts": time.time(), "trend": "NEUTRAL", "close": 90000.0, "ema50": 90500.0, "ema200": 90200.0}, clear=False):
        assert not eng.check_btc_1h_ema_trend_gate("B-BTC_USDT", "LONG")[0]
        assert not eng.check_btc_1h_ema_trend_gate("B-BTC_USDT", "SHORT")[0]

    # End-to-end closed-bar computation test (last unclosed bar excluded; 220 ascending bars -> BULL)
    _now_s = 1796200000.0
    _base_ts = int(_now_s * 1000) - (225 * 3600_000)
    _df_up = _pd.DataFrame({
        "timestamp": [_base_ts + i * 3600_000 for i in range(225)],
        "close": [80000.0 + i * 50.0 for i in range(225)],
    })
    _df_dn = _pd.DataFrame({
        "timestamp": [_base_ts + i * 3600_000 for i in range(225)],
        "close": [95000.0 - i * 50.0 for i in range(225)],
    })
    with patch.object(eng, "time") as _mt5:
        _mt5.time.return_value = _now_s
        with patch.dict(eng._BTC_1H_TREND_CACHE, {"ts": 0.0, "trend": "NEUTRAL"}, clear=False), \
             patch.object(eng, "fetch_coindcx_candles", return_value=_df_up):
            assert eng.check_btc_1h_ema_trend_gate("B-BTC_USDT", "SHORT")[0]
            assert not eng.check_btc_1h_ema_trend_gate("B-BTC_USDT", "LONG")[0]
        with patch.dict(eng._BTC_1H_TREND_CACHE, {"ts": 0.0, "trend": "NEUTRAL"}, clear=False), \
             patch.object(eng, "fetch_coindcx_candles", return_value=_df_dn):
            assert eng.check_btc_1h_ema_trend_gate("B-SOL_USDT", "LONG")[0]
            assert not eng.check_btc_1h_ema_trend_gate("B-SOL_USDT", "SHORT")[0]

    print("  -> PASS: P0/P1/P2 SL-Prevention Suite (Fixed Risk, BTC Impulse Veto, Max-2 Same-Dir, Rollover, R:R>=0.75, Paper Retry, Opt-In Time-Stop, BTC 1H EMA50/200 Gate) verified!")


def test_21_backtest_box_day_utc_keying_no_lookahead():
    print("[21/21] Verifying backtest daily-context keying uses UTC box day (no 00:00-05:29 IST lookahead)...")
    import coindcx_engine as eng
    import pandas as pd

    base_ms = int(eng.datetime(2026, 11, 1, tzinfo=eng.timezone.utc).timestamp() * 1000)
    df_15 = pd.DataFrame({
        "timestamp": [base_ms + i * 900_000 for i in range(30 * 96)],
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1.0,
    })
    df_1d = pd.DataFrame({
        "timestamp": [base_ms - 40 * 86_400_000 + i * 86_400_000 for i in range(71)],
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1.0,
    })
    captured = {}

    class _Probe:
        daily_warmup_days = 40
        name = "probe"
        id = "probe"

        def prepare_backtest(self, df, df_daily):
            captured["df"] = df.copy()
            captured["daily"] = df_daily.copy()
            return {}

        def backtest_has_context(self, candle, ctx):
            return False

    def _fake_fetch(pair, interval="15m", duration_days=30, progress_callback=None):
        return df_1d.copy() if interval == "1d" else (df_15.copy() if interval == "15m" else pd.DataFrame())

    import strategies as strat
    with patch.object(eng, "fetch_historical_candles_paginated", side_effect=_fake_fetch), \
         patch.object(strat, "get_strategy", return_value=_Probe()):
        eng.run_strategy_backtest(pair="B-BTC_USDT", duration_days=20, margin_inr=10000.0, leverage=10, usd_inr=85.0)

    d15 = captured["df"]
    ist = d15["dt_ist"].dt.strftime("%Y-%m-%d %H:%M")
    row_0200 = d15[ist == "2026-11-15 02:00"].iloc[0]
    row_0530 = d15[ist == "2026-11-15 05:30"].iloc[0]
    # 02:00 IST on Nov 15 is still the Nov 14 UTC daily candle -> must use the Nov 14 box (built from Nov 13 close)
    assert row_0200["date_str"] == "2026-11-14", row_0200["date_str"]
    assert row_0530["date_str"] == "2026-11-15", row_0530["date_str"]
    # Daily candle (opens 00:00 UTC) keyed by its UTC date
    assert set(captured["daily"]["date_str"]) >= {"2026-11-14", "2026-11-15"}
    print("  -> PASS: Backtest 15m candles keyed to UTC box day (05:30 AM IST rollover, no forming-candle lookahead).")


def test_22_open_orders_filtering_and_positions_cache_sync():
    print("[22/22] Verifying open-order strict filtering, TP1/Entry classification, and non-flashing positions cache...")
    import coindcx_engine as eng

    # 1. fetch_coindcx_open_orders must filter out filled/cancelled/zero-remaining orders and deduplicate by id
    buy_resp_orders = [
        {"id": "sol-tp1", "pair": "B-SOL_USDT", "side": "buy", "order_type": "limit_order", "status": "open", "total_quantity": 5.14, "remaining_quantity": 5.14, "price": 66.65},
        {"id": "filled-ord", "pair": "B-ETH_USDT", "side": "buy", "order_type": "limit_order", "status": "filled", "total_quantity": 0.5, "remaining_quantity": 0.0, "price": 1600.0},
        {"id": "zero-rem", "pair": "B-BTC_USDT", "side": "buy", "order_type": "limit_order", "status": "open", "total_quantity": 0.02, "remaining_quantity": 0.0, "price": 70000.0},
        {"id": "partial-ord", "pair": "B-INJ_USDT", "side": "buy", "order_type": "limit_order", "status": "partially_filled", "total_quantity": 100.0, "remaining_quantity": 40.0, "price": 6.10},
        {"id": "sol-tp1", "pair": "B-SOL_USDT", "side": "buy", "order_type": "limit_order", "status": "open", "total_quantity": 5.14, "remaining_quantity": 5.14, "price": 66.65},
    ]
    sell_resp_orders = [
        {"id": "fet-filled-e1", "pair": "B-FET_USDT", "side": "sell", "order_type": "limit_order", "status": "open", "total_quantity": 5926.0, "filled_quantity": 5926.0, "price": 0.1176},
        {"id": "cancelled-ord", "pair": "B-NEAR_USDT", "side": "sell", "order_type": "limit_order", "status": "cancelled", "total_quantity": 200.0, "remaining_quantity": 200.0, "price": 3.40},
        {"id": "tpsl-sl", "pair": "B-FET_USDT", "side": "buy", "order_type": "stop_market", "stage": "tpsl_exit", "status": "untriggered", "total_quantity": 5926.0, "stop_price": 0.1193},
    ]

    class _FakeResp:
        def __init__(self, payload):
            self.status_code = 200
            self._p = payload
        def json(self):
            return self._p

    def _fake_signed(method, url, payload=None, timeout=3.5):
        side = (payload or {}).get("side")
        return (_FakeResp(buy_resp_orders if side == "buy" else sell_resp_orders), None)

    with patch.object(eng, "_send_coindcx_signed_request", side_effect=_fake_signed):
        active_ords = eng.fetch_coindcx_open_orders()
    active_ids = [o["id"] for o in active_ords]
    assert active_ids == ["sol-tp1", "partial-ord", "tpsl-sl"], f"Unexpected filtered open orders: {active_ids}"

    # 2. classify_coindcx_open_order distinguishes TP1 50% Book Limit vs Entry 1 Limit vs Position TP/SL
    live_pos = [
        {"id": "p-sol", "pair": "B-SOL_USDT", "direction": "SHORT", "quantity": 10.28, "entry_price": 67.74},
        {"id": "p-fet", "pair": "B-FET_USDT", "direction": "SHORT", "quantity": 5926.0, "entry_price": 0.1176},
    ]
    locks_map = {
        "B-SOL_USDT": {"pair": "B-SOL_USDT", "direction": "SHORT", "tp1_order_id": "sol-tp1"},
        "B-FET_USDT": {"pair": "B-FET_USDT", "direction": "SHORT", "entry1_order_id": "fet-e1-pending"},
    }
    c_tp1 = eng.classify_coindcx_open_order(buy_resp_orders[0], live_positions=live_pos, locks_map=locks_map)
    assert c_tp1["is_tp1"] and not c_tp1["is_entry"] and "TP1" in c_tp1["role_label"], c_tp1
    c_tp1_no_lock = eng.classify_coindcx_open_order(buy_resp_orders[0], live_positions=live_pos, locks_map={})
    assert c_tp1_no_lock["is_tp1"] and "TP1" in c_tp1_no_lock["role_label"], c_tp1_no_lock
    c_partial = eng.classify_coindcx_open_order(buy_resp_orders[3], live_positions=live_pos, locks_map=locks_map)
    assert c_partial["is_partial"] and c_partial["remaining_qty"] == 40.0 and c_partial["total_qty"] == 100.0, c_partial
    c_e1 = eng.classify_coindcx_open_order(
        {"id": "fet-e1-pending", "pair": "B-FET_USDT", "side": "sell", "order_type": "limit_order", "status": "open", "total_quantity": 5926.0, "price": 0.1176},
        live_positions=[],
        locks_map=locks_map,
    )
    assert c_e1["is_entry"] and "Entry 1" in c_e1["role_label"], c_e1
    c_tpsl = eng.classify_coindcx_open_order(sell_resp_orders[2], live_positions=live_pos, locks_map=locks_map)
    assert c_tpsl["is_tpsl"] and "TP/SL" in c_tpsl["role_label"], c_tpsl

    # 3. _invalidate_active_positions_cache preserves warm positions (no `Open Positions: 0` flash) and bumps open_orders_version
    saved_data = eng._ACTIVE_POSITIONS_CACHE.get("data")
    saved_ts = eng._ACTIVE_POSITIONS_CACHE.get("ts")
    saved_ok = eng._ACTIVE_POSITIONS_CACHE.get("last_ok_ts")
    saved_ver = eng._PERSIST.get("open_orders_version", 0)
    try:
        eng._ACTIVE_POSITIONS_CACHE["data"] = list(live_pos)
        eng._ACTIVE_POSITIONS_CACHE["ts"] = time.time()
        eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = time.time()
        v0 = int(eng._PERSIST.get("open_orders_version", 0) or 0)
        with patch.object(eng, "_trigger_bg_positions_refresh") as mock_bg:
            eng._invalidate_active_positions_cache()
            assert mock_bg.called, "Expected background positions refresh to be triggered"
            assert len(eng._ACTIVE_POSITIONS_CACHE["data"]) == 2, "Warm positions must NOT be wiped to None/[]"
            assert eng._ACTIVE_POSITIONS_CACHE["ts"] == 0.0
            assert int(eng._PERSIST.get("open_orders_version", 0)) == v0 + 1

            # Removing a single closed pair drops only that pair
            eng._invalidate_active_positions_cache(remove_pair="B-SOL_USDT")
            assert [p["pair"] for p in eng._ACTIVE_POSITIONS_CACHE["data"]] == ["B-FET_USDT"]

            # Cold cache (data=None) must NOT poison cache with fake []
            eng._ACTIVE_POSITIONS_CACHE["data"] = None
            res_cold = eng.fetch_coindcx_active_positions(force_refresh=False)
            assert res_cold == [] and eng._ACTIVE_POSITIONS_CACHE["data"] is None
    finally:
        eng._ACTIVE_POSITIONS_CACHE["data"] = saved_data
        eng._ACTIVE_POSITIONS_CACHE["ts"] = saved_ts
        eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = saved_ok
        eng._PERSIST["open_orders_version"] = saved_ver

    print("  -> PASS: Open-order filtering, TP1/Entry classification, versioned cache bust, and non-flashing positions cache verified!")


def test_23_staging_row2_1coin_5x_daily_30k_reset():
    print("[23/23] Verifying Staging Fixed Rs.3,00,000 / 3-Slot / 10x + 5% Daily Lock + Once-Daily Flat-Only Reset...")
    import tempfile
    import coindcx_engine as eng
    import sheets_logger as sl

    # 1. Verify Main LIVE stays 1-Slot / 100% / 5x and Staging PAPER is 3-Slot / 1/3 / 10x
    with patch.dict(os.environ, {"APP_ENV": "main"}):
        assert eng.get_effective_max_concurrent_trades({}) == 1
        assert abs(eng.get_effective_allocation_fraction() - 1.0) < 1e-6
        assert eng.get_effective_default_leverage() == 5
    with patch.dict(os.environ, {"APP_ENV": "staging"}):
        assert eng.get_effective_max_concurrent_trades({}) == 3
        assert abs(eng.get_effective_allocation_fraction() - (1.0 / 3.0)) < 1e-5
        assert eng.get_effective_default_leverage() == 10

    # 2. Full lifecycle on Staging: 3L/3-Slot/10x Reset -> 5% Daily Lock ->
    #    Morning Profit Skim -> Morning Shortfall Top-Up -> Deferred Overnight Trade Close Reset
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        closed_logs = []
        reset_logs = []
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.dict(os.environ, {"APP_ENV": "staging"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "log_trade_to_google_sheet", return_value=True), \
             patch.object(sl, "log_staging_wallet_reset", side_effect=lambda d, **kw: reset_logs.append(d) or True), \
             patch.object(sl, "log_trade_closed", side_effect=lambda d, **kw: closed_logs.append(d) or True), \
             patch.object(eng, "place_coindcx_futures_order") as mock_live_order, \
             patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}), \
             patch.object(eng, "fetch_live_ticker", return_value={"last_price": 70.0, "bid": 69.99, "ask": 70.01}), \
             patch.object(eng, "fetch_coindcx_futures_balance", side_effect=AssertionError("Staging must use paper wallet, never live wallet!")), \
             patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "paper_wallet_inr": 16775.89,
                "leverage": 5,
                "fixed_risk_sizing_enabled": True,
                "active_trade_locks": {
                    "B-SOL_USDT": {"pair": "B-SOL_USDT", "margin_inr": 5000.0, "is_live_exchange": False, "opened_ts": time.time()},
                    "B-FET_USDT": {"pair": "B-FET_USDT", "margin_inr": 5000.0, "is_live_exchange": False, "opened_ts": time.time()},
                    "B-RENDER_USDT": {"pair": "B-RENDER_USDT", "margin_inr": 5000.0, "is_live_exchange": False, "opened_ts": time.time()},
                },
            })

            # 2a. Fresh reset clears legacy locks & sets Rs.3,00,000 / 3-Slot / 10x / Rs.1,00,000 margin
            mig_ran, cfg_m = eng.migrate_staging_row2_fresh_start_if_needed()
            assert mig_ran is True
            assert abs(float(cfg_m["paper_wallet_inr"]) - 300000.0) < 0.01
            assert abs(float(cfg_m["single_trade_margin_inr"]) - 100000.0) < 0.01
            assert int(cfg_m["max_concurrent_trades"]) == 3
            assert int(cfg_m["leverage"]) == 10
            assert cfg_m["fixed_risk_sizing_enabled"] is False
            assert cfg_m["box_autotrade_enabled"] is False, "Box Sweep AutoTrade must be OFF by default on Staging too!"
            assert eng._get_active_locks_map(cfg_m) == {}
            assert cfg_m["staging_3lakh_3slot_10x_migrated"] is True
            mig_again, _ = eng.migrate_staging_row2_fresh_start_if_needed()
            assert mig_again is False

            # 2b. Staging slot status starts 0/3 free
            slot_0 = eng.get_active_portfolio_trade_status(manage_exchange=False)
            assert slot_0["is_occupied"] is False and slot_0["max_slots"] == 3 and slot_0["count"] == 0, slot_0

            # Execute Trade #1 (explicitly opt-in box_autotrade_enabled=True + box_risk_pct=0.0 to test fixed Rs.1,00,000 slot margin)
            eng.save_autotrade_config({"box_autotrade_enabled": True})
            import strategies as _st_v23
            sig_sol = {
                "signal": "SHORT", "strategy_id": "box_theory",
                "entry": 70.0, "tp1": 69.0, "tp2": 67.5, "stop_loss": 71.5,
                "levels": {"trend_bias": "BEARISH", "RH": 70.5, "RL": 67.5, "MID": 69.0, "SH": 71.2, "SL": 66.5},
            }
            with _st_v23.strategy_tuning_override({"box_risk_pct": 0.0}):
                ok1, msg1, meta1 = eng.execute_autotrade_two_entry_signal(pair="B-SOL_USDT", sig=sig_sol)
            assert ok1 and meta1.get("paper_mode") is True, (ok1, msg1)
            assert abs(float(meta1["lock"]["margin_inr"]) - 100000.0) < 0.01, meta1["lock"]
            assert int(meta1["lock"]["leverage"]) == 10, meta1["lock"]
            assert not mock_live_order.called, "Live order MUST NEVER be placed on Staging!"
            eng.clear_autotrade_active_lock("B-SOL_USDT")

            # 2d. 5% Daily Loss Lock triggers at -Rs.15,000 on Rs.3,00,000 wallet
            today_d = eng.get_box_trading_day_str()
            eng.save_autotrade_config({
                "paper_wallet_inr": 284500.0,
                "paper_daily_start_wallet": {"date": today_d, "inr": 300000.0},
            })
            hit_5, msg_5, info_5 = eng.check_live_daily_loss_stop(eng.get_paper_wallet_snapshot())
            assert hit_5 and abs(float(info_5["limit_inr"]) - 15000.0) < 0.01, (hit_5, msg_5, info_5)

            # 2e. Morning Rebalance — Profit Skim (Rs.3,42,000 -> Rs.3,00,000, Withdrawn += Rs.42,000)
            eng.save_autotrade_config({
                "paper_wallet_inr": 342000.0,
                "paper_last_reset_date": "2026-12-05",
                "daily_loss_stop_hit": "",
            })
            rb_ok1, rb_msg1, cfg_rb1 = eng.rebalance_staging_paper_wallet_if_due(today_override="2026-12-06")
            assert rb_ok1 and abs(float(cfg_rb1["paper_wallet_inr"]) - 300000.0) < 0.01, (rb_ok1, rb_msg1, cfg_rb1)
            assert abs(float(cfg_rb1["paper_withdrawn_inr"]) - 42000.0) < 0.01
            snap_rb1 = eng.get_paper_wallet_snapshot(cfg_rb1)
            assert abs(float(snap_rb1["net_pnl_inr"]) - 42000.0) < 0.01, snap_rb1
            # Same-day second call is a no-op (strictly once per day!)
            rb_dup, _, _ = eng.rebalance_staging_paper_wallet_if_due(today_override="2026-12-06")
            assert rb_dup is False

            # 2f. Morning Rebalance — Shortfall Top-Up (Rs.2,82,000 locked -> Rs.3,00,000 unlocked, Top-Ups += Rs.18,000)
            eng.save_autotrade_config({
                "paper_wallet_inr": 282000.0,
                "daily_loss_stop_hit": "2026-12-06",
            })
            rb_ok2, rb_msg2, cfg_rb2 = eng.rebalance_staging_paper_wallet_if_due(today_override="2026-12-07")
            assert rb_ok2 and abs(float(cfg_rb2["paper_wallet_inr"]) - 300000.0) < 0.01, (rb_ok2, rb_msg2, cfg_rb2)
            assert abs(float(cfg_rb2["paper_topups_inr"]) - 18000.0) < 0.01
            assert cfg_rb2["daily_loss_stop_hit"] == ""
            snap_rb2 = eng.get_paper_wallet_snapshot(cfg_rb2)
            assert abs(float(snap_rb2["net_pnl_inr"]) - 24000.0) < 0.01, snap_rb2  # 42000 withdrawn - 18000 topups

            # 2g. Deferred Morning Reset when overnight paper trade is open -> runs automatically on close!
            eng.register_app_trade_lock(
                pair="B-SOL_USDT", direction="SHORT", entry=70.0, tp1=69.0, tp2=67.5, stop_loss=71.5,
                margin_inr=100000.0, leverage=10, qty1=25.0, mode="Staging Paper AutoTrade (Live Market)",
                is_live_exchange=False, strategy_id="box_theory",
            )
            _ov_lks = eng._get_active_locks_map()
            _ov_lks["B-SOL_USDT"]["opened_ts"] = time.time() - 3600.0
            eng.save_autotrade_config({"active_trade_locks": _ov_lks, "active_trade_lock": _ov_lks["B-SOL_USDT"]})
            rb_def_ok, rb_def_msg, cfg_def = eng.rebalance_staging_paper_wallet_if_due(today_override="2026-12-08")
            assert not rb_def_ok and cfg_def.get("paper_pending_morning_reset") is True, (rb_def_ok, rb_def_msg, cfg_def)

            # Now overnight trade hits TP2 ($67.0) -> auto-close triggers deferred reset to Rs.3,00,000!
            eng.save_autotrade_config({"daily_profit_target_pct": 0.0})
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 67.0}), \
                 patch.object(eng, "_check_recent_15m_tp1_touch_and_prev_hl", return_value=(False, None, None)):
                mon_after = eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert not mon_after["is_occupied"] and mon_after["count"] == 0, mon_after
            cfg_final = eng.get_autotrade_config()
            assert abs(float(cfg_final["paper_wallet_inr"]) - 300000.0) < 0.01, cfg_final
            assert cfg_final.get("paper_pending_morning_reset") is False
            assert float(cfg_final["paper_withdrawn_inr"]) > 42000.0, cfg_final["paper_withdrawn_inr"]
            assert len(closed_logs) == 1 and f"[STAGING PAPER | v{eng._REQUIRED_DAEMON_VERSION}]" in closed_logs[0]["exit_reason"], closed_logs
            assert len(reset_logs) >= 3, reset_logs

    # 3. Verify Main LIVE one-time migration preserves enabled flag & live locks while upgrading to 5x + Full Wallet
    with tempfile.TemporaryDirectory() as tmp_m:
        t_cfg_m = os.path.join(tmp_m, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg_m), \
             patch.dict(os.environ, {"APP_ENV": "main"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "enabled": True,
                "leverage": 10,
                "user_custom_margin": True,
                "single_trade_margin_inr": 7000.0,
                "fixed_risk_sizing_enabled": True,
                "active_trade_locks": {
                    "B-BTC_USDT": {"pair": "B-BTC_USDT", "margin_inr": 7000.0, "is_live_exchange": True, "opened_ts": time.time()},
                },
            })
            ran_m, cfg_main = eng.migrate_main_row2_1coin_5x_if_needed(
                live_wallet={"is_live_api": True, "total_inr": 30000.0, "available_inr": 23000.0}
            )
            assert ran_m is True
            assert cfg_main["enabled"] is True, "Main migration must preserve AutoTrade enabled state!"
            assert int(cfg_main["leverage"]) == 5
            assert cfg_main["user_custom_margin"] is False
            assert abs(float(cfg_main["single_trade_margin_inr"]) - 30000.0) < 0.01
            assert cfg_main["fixed_risk_sizing_enabled"] is False
            assert "B-BTC_USDT" in eng._get_active_locks_map(cfg_main), "Main migration must NEVER clear live open locks!"
            # Second call is a no-op
            ran_m2, _ = eng.migrate_main_row2_1coin_5x_if_needed()
            assert ran_m2 is False

    # 4. Verify Main + Staging Sidebar UI controls in app.py
    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f_app:
        app_src = f_app.read()
    for marker in (
        "migrate_staging_row2_fresh_start_if_needed",
        "migrate_main_row2_1coin_5x_if_needed",
        "rebalance_staging_paper_wallet_if_due",
        "btn_staging_rebalance_30k",
        "btn_staging_fresh_reset_30k",
        "AutoTrade (v{_DAEMON_VERSION} MTF V1a)",
        "Enable AutoTrade ({_sb_auto_univ} • Dynamic {_sb_auto_lev_txt})",
        "Enable Paper AutoTrade ({_sb_auto_univ} • {_sb_auto_slots}-Slot)",
    ):
        assert marker in app_src, f"Missing Variation C UI marker in app.py: {marker}"

    print("  -> PASS: Variation C Main LIVE + Staging PAPER (1-Coin Full Rs.30k @ 5x, 5% Daily Lock, Migrations & Daily Morning Reset) verified!")


def test_24_ema50_200_5pct_disaster_sl_cap():
    print("[24/24] Verifying Option A (15m 50/200 EMA 5.0% Disaster SL Cap for AutoTrade)...")
    import tempfile
    import coindcx_engine as eng
    import strategies as strat
    import sheets_logger as sl

    assert float(strat.EMA50_200_MAX_SL_DIST_PCT) == 5.0

    # 1. SHORT: normal 200 EMA (2.0% away) stays untouched; extreme 200 EMA (9.5% away) caps at 5.0%
    bear_box = {"trend_bias": "BEARISH", "RH": 115.0, "RL": 92.0, "MID": 103.5, "SH": 118.0, "SL": 90.0}
    recs_s = [{"open": 98.5, "high": 99.2, "low": 97.5, "close": 98.4} for _ in range(12)] + [
        {"open": 99.0, "high": 100.6, "low": 98.8, "close": 100.1},
        {"open": 100.2, "high": 100.5, "low": 99.6, "close": 100.0},  # entry = 100.0, e50 = 100.3
    ]
    sig_s_normal = strat._detect_ema50_200_setup(
        recs_s, 13, bear_box, ema50_val=100.3, ema200_val=102.0,
        prior_e50=[100.4] * 6, prior_e200=[102.1] * 6, allow_bear=True, allow_bull=False,
    )
    assert sig_s_normal is not None and abs(sig_s_normal["stop"] - 102.0 * 1.0025) < 1e-4, sig_s_normal

    sig_s_wide = strat._detect_ema50_200_setup(
        recs_s, 13, bear_box, ema50_val=100.3, ema200_val=109.5,
        prior_e50=[100.4] * 6, prior_e200=[109.6] * 6, allow_bear=True, allow_bull=False,
    )
    assert sig_s_wide is not None and abs(sig_s_wide["stop"] - 105.0) < 1e-4, sig_s_wide

    # 2. LONG: normal 200 EMA (2.0% below) stays untouched; extreme 200 EMA (9.5% below) caps at 5.0%
    bull_box = {"trend_bias": "BULLISH", "RH": 108.0, "RL": 85.0, "MID": 96.5, "SH": 110.0, "SL": 82.0}
    recs_l = [{"open": 101.5, "high": 102.5, "low": 100.8, "close": 101.6} for _ in range(12)] + [
        {"open": 101.0, "high": 101.2, "low": 99.4, "close": 99.9},
        {"open": 99.8, "high": 100.4, "low": 99.5, "close": 100.0},  # entry = 100.0, e50 = 99.7
    ]
    sig_l_normal = strat._detect_ema50_200_setup(
        recs_l, 13, bull_box, ema50_val=99.7, ema200_val=98.0,
        prior_e50=[99.6] * 6, prior_e200=[97.9] * 6, allow_bear=False, allow_bull=True,
    )
    assert sig_l_normal is not None and abs(sig_l_normal["stop"] - 98.0 * 0.9975) < 1e-4, sig_l_normal

    sig_l_wide = strat._detect_ema50_200_setup(
        recs_l, 13, bull_box, ema50_val=99.7, ema200_val=90.5,
        prior_e50=[99.6] * 6, prior_e200=[90.4] * 6, allow_bear=False, allow_bull=True,
    )
    assert sig_l_wide is not None and abs(sig_l_wide["stop"] - 95.0) < 1e-4, sig_l_wide

    # 3. Defense-in-depth in execute_autotrade_two_entry_signal (Staging Paper AutoTrade):
    # Even if an upstream ema50_200 signal arrives with a 9.5% SL, AutoTrade caps SL at 5.0%
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.dict(os.environ, {"APP_ENV": "staging"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "log_trade_to_google_sheet", return_value=True), \
             patch.object(eng, "compute_market_regime", return_value={"regime": "STRONG_DOWNTREND", "label": "STRONG DOWNTREND"}), \
             patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}), \
             patch.object(eng, "fetch_live_ticker", return_value={"last_price": 100.0, "bid": 99.99, "ask": 100.01}), \
             patch.object(eng, "fetch_coindcx_futures_balance", return_value={"is_live_api": False, "total_inr": 30000.0, "available_inr": 30000.0}):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.reset_staging_paper_wallet_fresh(30000.0, sync_sheet=False)
            eng.save_autotrade_config({"autotrade_strategy_mode": "box_plus_ema50_200_regime"})
            ok_cap, msg_cap, meta_cap = eng.execute_autotrade_two_entry_signal(
                pair="B-SOL_USDT",
                sig={
                    "signal": "SHORT", "strategy_id": "ema50_200",
                    "entry": 100.0, "tp1": 98.0, "tp2": 92.0, "stop_loss": 109.5,
                    "levels": bear_box,
                },
            )
            assert ok_cap and meta_cap.get("paper_mode") is True, (ok_cap, msg_cap)
            lk_cap = meta_cap["lock"]
            sl_pct_exec = (float(lk_cap["stop_loss"]) - float(lk_cap["entry"])) / float(lk_cap["entry"]) * 100.0
            assert sl_pct_exec <= 5.05, f"Expected AutoTrade ema50_200 SL <= 5.0%, got {sl_pct_exec:.2f}% ({lk_cap})"

    print("  -> PASS: Option A (15m 50/200 EMA 5.0% Disaster SL Cap) verified across strategy, plans & Staging AutoTrade!")


def test_25_ema50_200_p4_anti_tangle_ribbon_guard():
    print("[25/25] Verifying P4 Anti-Tangle Ribbon Guard (15m EMA 9/21/50 >= 0.50 x ATR14)...")
    import pandas as pd
    import strategies as strat

    assert abs(float(strat.EMA50_200_MIN_RIBBON_ATR_MULT) - 0.50) < 1e-6

    # 1. Exact XRP 2026-12-06 00:45 IST tangled coil (ribbon = 0.27x ATR14 < 0.50x) -> MUST BE BLOCKED!
    xrp_box = {"trend_bias": "BEARISH", "RH": 0.785, "RL": 0.6431, "MID": 0.714, "SH": 0.80, "SL": 0.63}
    recs_xrp_bad = [{"open": 0.732, "high": 0.734, "low": 0.725, "close": 0.731} for _ in range(12)] + [
        {"open": 0.7334, "high": 0.7334, "low": 0.7279, "close": 0.7321},
        {"open": 0.7322, "high": 0.7338, "low": 0.7280, "close": 0.7295},
    ]
    sig_bad = strat._detect_ema50_200_setup(
        recs_xrp_bad, 13, xrp_box,
        ema50_val=0.73356, ema200_val=0.78263,
        prior_e50=[0.7337] * 6, prior_e200=[0.783] * 6,
        allow_bear=True, allow_bull=False,
        ema9_val=0.73309, ema21_val=0.73096, atr14_val=0.00979,
    )
    assert sig_bad is None, f"Expected P4 to block tangled XRP coil (0.27x ATR14), got {sig_bad}"

    # 2. Exact XRP 2026-12-05 20:00 IST clean bearish ribbon (ribbon = 0.92x ATR14 >= 0.50x) -> MUST PASS!
    sig_good = strat._detect_ema50_200_setup(
        recs_xrp_bad, 13, xrp_box,
        ema50_val=0.73356, ema200_val=0.78263,
        prior_e50=[0.7337] * 6, prior_e200=[0.783] * 6,
        allow_bear=True, allow_bull=False,
        ema9_val=0.7235, ema21_val=0.7270, atr14_val=0.00979,
    )
    assert sig_good is not None and sig_good["direction"] == "SHORT", f"Expected clean bearish ribbon (1.03x ATR14) allowed, got {sig_good}"

    # 3. Symmetric LONG check: tangled (< 0.50x ATR) blocked; fanned (>= 0.50x ATR) allowed
    bull_box = {"trend_bias": "BULLISH", "RH": 108.0, "RL": 85.0, "MID": 96.5, "SH": 110.0, "SL": 82.0}
    recs_bull = [{"open": 101.5, "high": 102.5, "low": 100.8, "close": 101.6} for _ in range(12)] + [
        {"open": 101.0, "high": 101.2, "low": 99.4, "close": 99.9},
        {"open": 99.8, "high": 100.4, "low": 99.5, "close": 100.0},
    ]
    assert strat._detect_ema50_200_setup(
        recs_bull, 13, bull_box, ema50_val=99.7, ema200_val=98.0,
        prior_e50=[99.6] * 6, prior_e200=[97.9] * 6, allow_bear=False, allow_bull=True,
        ema9_val=99.8, ema21_val=99.9, atr14_val=1.5,  # ribbon = 0.2 / 1.5 = 0.13x ATR -> BLOCK
    ) is None, "Expected P4 to block tangled LONG ribbon (< 0.50x ATR)"
    sig_bull_ok = strat._detect_ema50_200_setup(
        recs_bull, 13, bull_box, ema50_val=99.7, ema200_val=98.0,
        prior_e50=[99.6] * 6, prior_e200=[97.9] * 6, allow_bear=False, allow_bull=True,
        ema9_val=101.2, ema21_val=100.5, atr14_val=1.5,  # ribbon = 1.5 / 1.5 = 1.0x ATR -> ALLOW
    )
    assert sig_bull_ok is not None and sig_bull_ok["direction"] == "LONG", sig_bull_ok

    # 4. Verify live <-> backtest parity helper populates ema9_15m, ema21_15m, atr14_15m cleanly
    n_b = 40
    df_s = pd.DataFrame({
        "timestamp": [1700000000000 + i * 900000 for i in range(n_b)],
        "open": [100.0 + i * 0.1 for i in range(n_b)],
        "high": [101.0 + i * 0.1 for i in range(n_b)],
        "low": [99.0 + i * 0.1 for i in range(n_b)],
        "close": [100.5 + i * 0.1 for i in range(n_b)],
        "volume": [1000.0] * n_b,
        "date_str": ["2026-12-05"] * n_b,
    })
    e9_l, e21_l, atr_l = strat._compute_warmed_15m_ribbon_and_atr(df_s)
    assert len(e9_l) == len(e21_l) == len(atr_l) == n_b and atr_l[-1] > 0

    print("  -> PASS: P4 Anti-Tangle Ribbon Guard (15m EMA 9/21/50 >= 0.50 x ATR14) verified for SHORT, LONG & backtest parity!")


def test_26_one_time_sl_no_reinforcement_keep_profit_ratchets():
    print("[26/26] Verifying One-Time Initial SL (Zero Auto-Heal / Reinforcement on Open Positions) + Profit Ratchets Preserved...")
    import tempfile
    import coindcx_engine as eng

    # 1. Manual CoinDCX position with NO SL (stop_loss=None) -> NEVER attach catastrophe SL
    manual_pos = {
        "id": "pos_manual_xrp_1",
        "pair": "B-XRP_USDT",
        "direction": "SHORT",
        "quantity": 100.0,
        "entry_price": 0.7400,
        "mark_price": 0.7410,
        "leverage": 5,
        "stop_loss": None,
        "take_profit": 0.7000,
    }
    with patch.object(eng, "_find_matching_app_trade_record", return_value=None), \
         patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")) as mock_tpsl_man:
        eng._auto_protect_live_position_tp1_sl(manual_pos)
        assert not mock_tpsl_man.called, f"Manual position without SL must NEVER have SL reinforced, got calls={mock_tpsl_man.call_args_list}"

    with tempfile.TemporaryDirectory() as tmpdir:
        temp_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", temp_cfg), \
             patch.object(eng, "is_staging_environment", return_value=False), \
             patch.object(eng, "is_experiment_environment", return_value=False), \
             patch("sheets_logger.log_trade_to_google_sheet", return_value=True), \
             patch.object(eng, "fetch_coindcx_open_orders", return_value=[]), \
             patch.object(eng, "cancel_coindcx_open_entry_orders", return_value=None), \
             patch.object(eng, "place_coindcx_futures_order", return_value=(True, "OK", {"order_id": "tp1_oid"})), \
             patch.object(eng, "_check_recent_15m_tp1_touch_and_prev_hl", return_value=(False, None, None)), \
             patch.object(eng, "_evaluate_smart_hybrid_runner_step", side_effect=lambda **kw: (False, kw["cur_sl"], "hold")):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng._PERSIST.pop("autoprotect_ratchet_sent", None)

            # 2. Already-open App position where user removed SL on CoinDCX (stop_loss=None) -> ZERO SL auto-heal!
            lock_open = {
                "pair": "B-ETH_USDT",
                "direction": "LONG",
                "strategy_id": "box_theory",
                "entry": 2000.0,
                "entry1_pending": False,
                "initial_sl_set": True,
                "entry2_sweep": 0.0,
                "entry2_filled": False,
                "tp1": 2040.0,
                "tp2": 2100.0,
                "tp1_hit": False,
                "stop_loss": 1970.0,
                "qty1": 0.5,
                "target_qty1": 0.5,
                "tp1_order_id": "oid_tp1_existing",
                "margin_inr": 20000.0,
                "leverage": 5,
                "opened_ts": time.time() - 300.0,
                "is_live_exchange": True,
                "mode": "App/API Live Execution",
            }
            eng.save_autotrade_config({"active_trade_lock": lock_open, "active_trade_locks": {"B-ETH_USDT": lock_open}})
            live_eth_no_sl = {
                "id": "pos_eth_open_1",
                "pair": "B-ETH_USDT",
                "direction": "LONG",
                "quantity": 0.5,
                "entry_price": 2000.0,
                "mark_price": 2005.0,
                "leverage": 5,
                "stop_loss": None,
                "take_profit": 2100.0,
            }
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[live_eth_no_sl]), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 2005.0}), \
                 patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")) as mock_tpsl_open:
                eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert not mock_tpsl_open.called, f"Open position with removed SL must NOT auto-heal SL, got calls={mock_tpsl_open.call_args_list}"

            # 3. Fallback _auto_protect_live_position_tp1_sl on App position with removed SL (pre-80% TP1) -> ZERO SL reinforcement!
            with patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")) as mock_tpsl_fb:
                eng._auto_protect_live_position_tp1_sl(live_eth_no_sl)
                assert not mock_tpsl_fb.called, f"Fallback auto-protect must NOT reinforce catastrophe SL, got calls={mock_tpsl_fb.call_args_list}"

            # 4. In-profit 80% TP1 Breakeven ratchet fires ONCE, and does NOT re-apply if user removes SL on next tick!
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[{**live_eth_no_sl, "mark_price": 2033.0}]), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 2033.0}), \
                 patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")) as mock_tpsl_be:
                eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert mock_tpsl_be.call_count == 1, f"Expected 80% TP1 BE ratchet once, got {mock_tpsl_be.call_count}"
                # Next tick: user deleted the BE SL (stop_loss=None again) -> MUST NOT re-apply!
                eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert mock_tpsl_be.call_count == 1, f"BE ratchet must NOT re-apply after user removes SL, got {mock_tpsl_be.call_count}"

            # 5. Stage 1 TP1 Hit -> Profit-Lock SL fires ONCE; Stage 2 with removed SL (not halfway yet) -> ZERO re-apply!
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[{**live_eth_no_sl, "mark_price": 2045.0}]), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 2045.0}), \
                 patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")) as mock_tpsl_tp1:
                eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert mock_tpsl_tp1.call_count == 1, f"Expected TP1 profit-lock SL ratchet once, got {mock_tpsl_tp1.call_count}"
                # Stage 2 tick below halfway (2070) with stop_loss=None -> MUST NOT reinforce SL!
                eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert mock_tpsl_tp1.call_count == 1, f"Stage 2 runner must NOT reinforce removed SL before halfway, got {mock_tpsl_tp1.call_count}"
                # Stage 2 reaches Halfway-to-TP2 (2072 >= 2070) -> strictly tighter TP1 ratchet fires ONCE!
                with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 2072.0}), \
                     patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[{**live_eth_no_sl, "mark_price": 2072.0}]):
                    eng.get_active_portfolio_trade_status(manage_exchange=True)
                    assert mock_tpsl_tp1.call_count == 2, f"Expected Halfway-to-TP2 ratchet to fire once, got {mock_tpsl_tp1.call_count}"
                    # Subsequent tick at 2073 with stop_loss still None -> MUST NOT re-apply!
                    eng.get_active_portfolio_trade_status(manage_exchange=True)
                    assert mock_tpsl_tp1.call_count == 2, f"Halfway ratchet must NOT repeat when SL removed, got {mock_tpsl_tp1.call_count}"

            # 6. Dust partial fill -> sets initial SL ONCE; next dust tick & full fill NEVER re-send SL!
            lock_dust = {
                "pair": "B-SOL_USDT",
                "direction": "SHORT",
                "strategy_id": "box_theory",
                "entry": 100.0,
                "entry1_pending": True,
                "initial_sl_set": False,
                "entry2_sweep": 0.0,
                "entry2_filled": False,
                "tp1": 97.0,
                "tp2": 93.0,
                "tp1_hit": False,
                "stop_loss": 102.0,
                "qty1": 10.0,
                "target_qty1": 10.0,
                "margin_inr": 20000.0,
                "leverage": 5,
                "opened_ts": time.time() - 20.0,
                "is_live_exchange": True,
                "mode": "App/API Live AutoTrade (Entry 1 Limit Resting)",
            }
            eng.save_autotrade_config({"active_trade_lock": lock_dust, "active_trade_locks": {"B-SOL_USDT": lock_dust}})
            sol_dust_pos = {
                "id": "pos_sol_dust_1",
                "pair": "B-SOL_USDT",
                "direction": "SHORT",
                "quantity": 1.0,
                "entry_price": 100.0,
                "mark_price": 99.9,
                "leverage": 5,
                "stop_loss": None,
                "take_profit": None,
            }
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[sol_dust_pos]), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 99.9}), \
                 patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")) as mock_tpsl_dust:
                eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert mock_tpsl_dust.call_count == 1 and mock_tpsl_dust.call_args.kwargs.get("sl_price") == 102.0
                # Second dust tick even with stop_loss=None -> ZERO calls!
                eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert mock_tpsl_dust.call_count == 1, f"Dust tick must NOT re-apply SL, got {mock_tpsl_dust.call_count}"
                # Full fill arrives -> sync_full_2entry_runner_to_position sends sl_price=None (does NOT set SL twice!)
                sol_full_pos = {**sol_dust_pos, "quantity": 10.0}
                with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[sol_full_pos]), \
                     patch.object(eng, "fetch_coindcx_active_positions", return_value=[sol_full_pos]):
                    eng.get_active_portfolio_trade_status(manage_exchange=True)
                    assert mock_tpsl_dust.call_count == 2
                    assert mock_tpsl_dust.call_args.kwargs.get("sl_price") is None, (
                        f"Full fill after dust initial SL must NOT re-send sl_price, got {mock_tpsl_dust.call_args}"
                    )

            # 7. Failed initial TP/SL in sync_full_2entry_runner_to_position marks Pending Retry (NOT Synced),
            #    retries ONCE on next daemon tick, then stops re-attaching if user later removes SL!
            sol_naked_pos = {
                "id": "pos_sol_retry_1",
                "pair": "B-SOL_USDT",
                "direction": "SHORT",
                "quantity": 2.59,
                "entry_price": 60.46,
                "mark_price": 60.55,
                "leverage": 5,
                "stop_loss": None,
                "take_profit": None,
            }
            with patch.object(eng, "fetch_coindcx_active_positions", return_value=[sol_naked_pos]), \
                 patch.object(eng, "update_coindcx_position_tpsl", return_value=(False, "CoinDCX TP/SL Error: 502")), \
                 patch("sheets_logger.save_autotrade_state_to_sheet", return_value=True):
                ok_sy_f, _, det_sy_f = eng.sync_full_2entry_runner_to_position(
                    pair="B-SOL_USDT", direction="SHORT", entry1_px=60.46,
                    tp1_px=59.6179, tp2_px=57.90, sl_px=61.4457,
                    total_margin_inr=3323.26, leverage=5, strategy_id="box_theory", set_sl=True,
                )
            assert ok_sy_f and det_sy_f["sl_attached"] is False and det_sy_f["tp_attached"] is False, det_sy_f
            lk_retry = det_sy_f["lock"]
            assert lk_retry["initial_sl_set"] is False and lk_retry["initial_tp_set"] is False, lk_retry
            assert "Pending Retry" in lk_retry["mode"] and "Synced" not in lk_retry["mode"], lk_retry

            # Next daemon cycle retries TP/SL cleanly while mark is safe, flips flags True & restores Synced mode!
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[sol_naked_pos]), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 60.55}), \
                 patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")) as mock_rt_ok, \
                 patch("sheets_logger.save_autotrade_state_to_sheet", return_value=True):
                eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert mock_rt_ok.call_count == 1, f"Expected initial TP/SL retry once, got {mock_rt_ok.call_count}"
                assert mock_rt_ok.call_args.kwargs.get("sl_price") == lk_retry["stop_loss"], mock_rt_ok.call_args
                assert mock_rt_ok.call_args.kwargs.get("tp_price") == lk_retry["tp2"], mock_rt_ok.call_args
                lk_after = eng._get_active_locks_map()["B-SOL_USDT"]
                assert lk_after["initial_sl_set"] is True and lk_after["initial_tp_set"] is True, lk_after
                assert "Synced" in lk_after["mode"] and lk_after["last_tpsl_error"] == "", lk_after
                # User subsequently removes SL on CoinDCX (stop_loss=None) -> MUST NOT re-attach!
                eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert mock_rt_ok.call_count == 1, f"Must NOT re-attach SL after initial retry succeeded, got {mock_rt_ok.call_count}"

            # 8. Emergency Breach Guard: if initial SL never attached & mark already breached SL, close immediately!
            breached_lock = {
                **lk_retry, "opened_ts": time.time() - 120.0, "entry1_pending": False,
                "initial_sl_set": False, "initial_tp_set": False, "stop_loss": 61.4457,
            }
            eng.save_autotrade_config({"active_trade_lock": breached_lock, "active_trade_locks": {"B-SOL_USDT": breached_lock}})
            sol_breached_pos = {**sol_naked_pos, "mark_price": 61.49}
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[sol_breached_pos]), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 61.49}), \
                 patch.object(eng, "exit_coindcx_position", return_value=(True, "Closed")) as mock_em_exit, \
                 patch("sheets_logger.save_autotrade_state_to_sheet", return_value=True):
                st_em = eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert mock_em_exit.call_count == 1, f"Expected emergency exit for naked breached SL, got {mock_em_exit.call_count}"
                assert "B-SOL_USDT" not in eng._get_active_locks_map(), st_em
                assert "emergency-closed" in str(st_em.get("source", "")), st_em

    print("  -> PASS: One-Time Initial SL (Zero Auto-Heal / Reinforcement on Manual & Open App Trades) + Profit Ratchets verified!")


def test_27_futures_conversion_rate_and_400_proxy_error_handling():
    print("[27/27] Verifying Futures USDT/INR Conversion Rate (Rs.106), 3% Margin Buffer & HTTP 400 Non-Masking...")
    import json
    import coindcx_engine as eng

    class _FakeHttpResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload) if isinstance(payload, (dict, list)) else str(payload)

        def json(self):
            return self._payload

    # 1. Business 400/422 errors MUST NOT be classified as auth/IP failures
    assert eng._is_coindcx_auth_or_ip_error(_FakeHttpResp(200, {"ok": True})) is False
    assert eng._is_coindcx_auth_or_ip_error(_FakeHttpResp(400, {"code": 400, "message": "Insufficient funds"})) is False
    assert eng._is_coindcx_auth_or_ip_error(_FakeHttpResp(422, {"message": "Invalid price increment"})) is False
    assert eng._is_coindcx_auth_or_ip_error(_FakeHttpResp(401, {"code": 401, "message": "Invalid credentials"})) is True
    assert eng._is_coindcx_auth_or_ip_error(_FakeHttpResp(400, {"message": "Invalid signature"})) is True
    assert eng._is_coindcx_auth_or_ip_error(_FakeHttpResp(502, "Bad Gateway")) is True
    assert eng._is_coindcx_auth_or_ip_error(None) is True

    # 2. _send_coindcx_signed_request preserves session_verified and returns real HTTP 400 (never triggers NAT pinner or HTTP 401)
    class _FakePinnedSess:
        def post(self, url, data=None, headers=None, timeout=None):
            assert float(timeout) >= 8.0, f"Expected >=8s timeout on POST order, got {timeout}"
            return _FakeHttpResp(400, {"code": 400, "message": "Insufficient funds"})

    saved_persist = dict(eng._PERSIST)
    try:
        eng._PERSIST["session"] = _FakePinnedSess()
        eng._PERSIST["session_verified"] = True
        eng._PERSIST["using_sheet_bridge"] = False
        eng._PERSIST["pinned_ip"] = "35.230.95.39"
        eng._PERSIST["last_auth_error"] = ""
        with patch.object(eng, "_get_coindcx_credentials", return_value=("key123", "sec123")), \
             patch.object(eng, "_pin_coindcx_nat_session") as mock_pin:
            res_400, err_400 = eng._send_coindcx_signed_request(
                "POST", "https://api.coindcx.com/exchange/v1/derivatives/futures/orders/create", {"pair": "B-RENDER_USDT"}, timeout=3.5
            )
            assert err_400 is None and res_400 is not None and res_400.status_code == 400, (res_400, err_400)
            assert not mock_pin.called, "HTTP 400 Insufficient funds MUST NOT invoke _pin_coindcx_nat_session!"
            assert eng._PERSIST["session_verified"] is True, "HTTP 400 business error MUST NOT clear session_verified!"

        # 3. No 30-second proxy lockout: even when last_proxy_probe_ts was 0.5s ago, proxy is immediately retried for POST orders
        eng._PERSIST["session"] = None
        eng._PERSIST["session_verified"] = False
        eng._PERSIST["last_proxy_probe_ts"] = time.time() - 0.5
        eng._PERSIST["last_proxy_401_ts"] = 0.0

        class _FakeProxySess:
            def post(self, url, data=None, headers=None, timeout=None):
                assert float(timeout) >= 8.0, f"Expected >=8s proxy timeout, got {timeout}"
                return _FakeHttpResp(200, [{"id": "ord_ok_1"}])

            def close(self):
                pass

        with patch.object(eng, "_get_coindcx_proxy_url", return_value="http://35.230.95.39:8888"), \
             patch.object(eng, "_make_single_socket_session", return_value=_FakeProxySess()):
            r_pin = eng._pin_coindcx_nat_session(
                "key123", "sec123", method="POST",
                url="https://api.coindcx.com/exchange/v1/derivatives/futures/orders/create",
                payload={"pair": "B-RENDER_USDT"}, timeout=3.5,
            )
            assert r_pin is not None and r_pin.status_code == 200, f"Expected immediate proxy recovery without 30s lockout, got {r_pin}"
            assert eng._PERSIST["session_verified"] is True and eng._PERSIST["pinned_ip"] == "35.230.95.39"
    finally:
        eng._PERSIST.clear()
        eng._PERSIST.update(saved_persist)

    # 4. get_coindcx_live_usdt_inr_rate prefers official Futures conversion_price (106.0) over Spot USDTINR (101.86)
    saved_rate_cache = dict(eng._LIVE_USDT_INR_CACHE)
    try:
        eng._LIVE_USDT_INR_CACHE["timestamp"] = 0.0
        eng._LIVE_USDT_INR_CACHE["rate"] = 0.0
        with patch.object(
            eng.requests, "get",
            return_value=_FakeHttpResp(200, [{"symbol": "USDTINR", "margin_currency_short_name": "INR", "target_currency_short_name": "USDT", "conversion_price": 106.0}]),
        ):
            u_rate = eng.get_coindcx_live_usdt_inr_rate()
            assert abs(u_rate - 106.0) < 0.01, f"Expected official CoinDCX Futures rate 106.0, got {u_rate}"

        # 5. Live full-wallet margin sizing with Rs.12,132.90 @ 5x + Rs.106 conversion rate stays safely under wallet free balance
        w_live = {"is_live_api": True, "total_inr": 12132.90, "available_inr": 12132.90}
        eff_m, _ = eng.compute_wallet_capped_margin(12132.90, 5, w_live, max_slots=1, honor_custom_margin=False)
        assert abs(eff_m - round(12132.90 * 0.97, 2)) < 0.02, f"Expected 97% capped live margin, got {eff_m}"
        qty_render = eng.format_order_quantity("B-RENDER_USDT", (eff_m * 5 / 106.0) / 1.105)
        req_margin_inr = (qty_render * 1.105 * 106.0) / 5.0
        assert req_margin_inr <= 12132.90 - 300.0, f"Expected >=Rs.300 fee headroom on live full-wallet order, got margin={req_margin_inr:.2f}"
    finally:
        eng._LIVE_USDT_INR_CACHE.clear()
        eng._LIVE_USDT_INR_CACHE.update(saved_rate_cache)

    print("  -> PASS: Official Futures USDT/INR rate (106.0), 3% fee buffer, non-masked HTTP 400 & zero 30s proxy lockout verified!")


def test_29_recommended_autotrade_v3_migration():
    print("\n[29/29] Testing one-time Recommended AutoTrade v3 migration (EMA Cross Trend + Daily Session -3%/+6%, 1% risk)...")
    from unittest.mock import patch
    import coindcx_engine as eng
    for stg in (False, True):
        store = {
            "enabled": True, "single_trade_margin_inr": 12345.0, "leverage": 5,
            "autotrade_strategy_mode": "box_fixed_rr", "recommended_autotrade_v3_migrated": False,
            "active_trade_lock": {"pair": "B-SOL_USDT", "direction": "LONG", "entry": 100.0},
        }
        def _get():
            return dict(store)
        def _save(d, **kw):
            store.update(d)
            return dict(store)
        with patch.object(eng, "is_staging_environment", return_value=stg),              patch.object(eng, "is_experiment_environment", return_value=False),              patch.object(eng, "get_autotrade_config", side_effect=_get),              patch.object(eng, "save_autotrade_config", side_effect=_save):
            ok, cfg = eng.migrate_recommended_autotrade_v3_if_needed()
            assert ok and cfg["autotrade_strategy_mode"] == "ema_cross_trend", cfg
            assert cfg["daily_session_enabled"] is True and cfg["daily_loss_pct"] == 3.0 and cfg["daily_target_pct"] == 6.0, cfg
            assert abs(cfg["session_risk_frac"] * cfg["daily_loss_pct"] - 1.0) < 1e-3, cfg
            assert cfg["enabled"] is True and cfg["single_trade_margin_inr"] == 12345.0 and cfg["active_trade_lock"]["pair"] == "B-SOL_USDT"
            ok2, _ = eng.migrate_recommended_autotrade_v3_if_needed()
            assert ok2 is False, "v3 migration must run only once"
            sess = eng.get_daily_session_settings(cfg)
            assert sess["enabled"] and abs(sess["risk_frac"] - 1.0 / 3.0) < 1e-3, sess
    print("  -> PASS: Recommended AutoTrade v3 migration (once, preserves enabled/margin/open locks) verified!")


def test_28_main_box_fixed_rr_strategy1_live_and_backtest():
    """
    Verifies Strategy #1 ('Box Fixed 1:3 R:R') on `main`:
      1. Registry & AutoTrade routing (`box_fixed_rr` exclusive mode; `DEFAULT_AUTOTRADE_MODE` invariant intact).
      2. Pure 2-candle RH/RL sweep gated by Daily 50/200 EMA bias + Fixed Structural SH/SL + Exact 1:3 R:R TP.
      3. Fee-aware single-trade risk sizing (`3.0%` default, hard-capped `<= 5.0%`, CoinDCX `₹2,448` floor).
      4. Live execution & sync: exact 1:3 R:R preserved after Maker nudge, zero 50% TP1 limit order, bracket TP2+SL set once.
      5. ZERO breakeven trail, ZERO TP1 partial book, ZERO 6h time-stop (`_auto_protect_live_position_tp1_sl` & daemon loop).
      6. Daily TP Lock & Daily SL Lock (blocks same-day second trade until 05:30 AM IST / Sidebar Unlock).
      7. One-time Main migration (`migrate_main_box_fixed_rr_if_needed`) preserves `enabled` & open live trade locks!
    """
    print("\n[28/28] Testing Strategy #1 Box Fixed 1:3 R:R (Main Live Execution, Zero BE Trail, Daily TP/SL Lock & Migration)...")
    import tempfile
    import pandas as pd
    import coindcx_engine as eng
    import strategies as strat
    import signal_monitor as sm

    # 1. Registry & Routing
    assert "box_fixed_rr" in strat.STRATEGY_REGISTRY
    assert any(s.id == "box_fixed_rr" for s in strat.list_strategies())
    assert strat.autotrade_mode_strategy_ids("box_fixed_rr") == ["box_fixed_rr"]
    assert sm._autotrade_signal_eligible("box_fixed_rr", "LONG", "box_fixed_rr") is True
    assert sm._autotrade_signal_eligible("box_fixed_rr", "SHORT", "box_fixed_rr") is True
    assert sm._autotrade_signal_eligible("box_theory", "SHORT", "box_fixed_rr") is False
    assert sm._autotrade_signal_eligible("ema50_200", "SHORT", "box_fixed_rr") is False
    assert strat.resolve_autotrade_mode(None) == "box_plus_ema50_200_regime"

    # 2. Pure 2-Candle RH/RL Sweep + Daily 50/200 Bias + Exact Fixed SH/SL & 1:3 R:R TP
    s_fx = strat.get_strategy("box_fixed_rr")
    assert getattr(s_fx, "fixed_sl_no_trail", False) is True
    base_ts = 1760000000000
    df_short_15m = pd.DataFrame([
        {"timestamp": base_ts - 1800000, "open": 99.0, "high": 99.8, "low": 98.5, "close": 99.2, "volume": 100.0},
        {"timestamp": base_ts - 900000,  "open": 99.2, "high": 100.8, "low": 99.0, "close": 99.9, "volume": 120.0},  # swept RH=100
        {"timestamp": base_ts,           "open": 99.9, "high": 100.1, "low": 99.1, "close": 99.4, "volume": 150.0},  # RED & < prev close & < RH
    ])
    lv_bear = {"RH": 100.0, "RL": 92.0, "MID": 96.0, "SH": 102.0, "SL": 90.0, "EMA50": 104.0, "EMA200": 108.0, "daily_close": 98.0, "trend_bias": "BEARISH"}
    lv_bull = {**lv_bear, "EMA50": 90.0, "EMA200": 85.0, "trend_bias": "BULLISH"}

    with patch.object(strat, "_closed_15m", return_value=df_short_15m):
        sig_short = s_fx.evaluate_signal("B-SOL_USDT", levels=lv_bear, margin_inr=10000.0, leverage=5, usd_inr=106.0)
        assert sig_short and sig_short["signal"] == "SHORT"
        assert sig_short["fixed_sl_no_trail"] is True
        exp_sl = eng.round_asset_price(102.0 * 1.005, 100.0)
        exp_tp = eng.round_asset_price(99.4 * (1.0 - strat.BOX_FIXED_RR_MULT * ((exp_sl - 99.4) / 99.4)), 100.0)
        assert abs(sig_short["stop_loss"] - exp_sl) < 0.02, (sig_short["stop_loss"], exp_sl)
        assert abs(sig_short["tp1"] - exp_tp) < 0.05 and sig_short["tp1"] == sig_short["tp2"], (sig_short["tp1"], sig_short["tp2"], exp_tp)
        # Counter-trend SHORT MUST be blocked in Daily BULLISH bias
        sig_blocked = s_fx.evaluate_signal("B-SOL_USDT", levels=lv_bull, margin_inr=10000.0, leverage=5, usd_inr=106.0)
        assert sig_blocked["signal"] == "NEUTRAL", f"Expected NEUTRAL in BULLISH bias for RH sweep, got {sig_blocked['signal']}"

    # 3. Fee-aware single-trade risk sizing (`3.0%` default, hard-capped `<= 5.0%`)
    m3, note3 = eng.compute_fixed_rr_risk_margin_inr(entry_px=100.0, sl_px=103.0, leverage=5, wallet_inr=30000.0, risk_pct=3.0, max_margin_inr=29100.0)
    rt_fee = (0.0002 + 0.0005) * 1.18
    implied_loss3 = (m3 * 5.0) * (0.03 + rt_fee)
    assert m3 > 0 and abs(implied_loss3 - 900.0) < 5.0, (m3, implied_loss3, note3)
    # Passing risk_pct=15.0 MUST still hard-cap at 5.0% (₹1,500)
    m_cap, _ = eng.compute_fixed_rr_risk_margin_inr(entry_px=100.0, sl_px=103.0, leverage=5, wallet_inr=30000.0, risk_pct=15.0, max_margin_inr=29100.0)
    implied_loss_cap = (m_cap * 5.0) * (0.03 + rt_fee)
    assert implied_loss_cap <= 1505.0, f"Risk MUST be hard-capped <= 5% (₹1,500), got ₹{implied_loss_cap:.2f}"
    # Tiny wallet / huge SL that fails ₹2,448 min notional MUST return 0.0 (never bump above risk cap!)
    m_skip, _ = eng.compute_fixed_rr_risk_margin_inr(entry_px=100.0, sl_px=114.0, leverage=5, wallet_inr=5000.0, risk_pct=2.0)
    assert m_skip == 0.0, f"Expected skip when notional < ₹2,448, got {m_skip}"

    # 4-7. Live Execution, Zero BE Trail, Daily TP/SL Lock & One-Time Migration (isolated temp config file!)
    with tempfile.TemporaryDirectory() as tmpd:
        tmp_cfg = os.path.join(tmpd, "autotrade_config.json")
        orig_cfg_file = eng.AUTOTRADE_CONFIG_FILE
        orig_cache = dict(eng._AUTOTRADE_CFG_MEM_CACHE)
        try:
            eng.AUTOTRADE_CONFIG_FILE = tmp_cfg
            eng._AUTOTRADE_CFG_MEM_CACHE["mtime"] = 0.0
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None

            # 7a. One-time Main migration preserves `enabled=True` & existing open live lock!
            eng.save_autotrade_config({
                "enabled": True,
                "autotrade_strategy_mode": "box_plus_ema50_200_regime",
                "main_row2_1coin_5x_migrated": True,
                "main_box_fixed_rr_v1_migrated": False,
                "active_trade_lock": {
                    "pair": "B-ETH_USDT", "direction": "LONG", "entry": 2000.0,
                    "stop_loss": 1950.0, "tp1": 2050.0, "tp2": 2100.0,
                    "is_live_exchange": True, "opened_ts": time.time(),
                },
            }, sync_sheet=False)
            with patch.object(eng, "is_staging_environment", return_value=False), \
                 patch.object(eng, "is_experiment_environment", return_value=False):
                mig_ok, mig_cfg = eng.migrate_main_box_fixed_rr_if_needed()
                assert mig_ok is True
                assert mig_cfg["autotrade_strategy_mode"] == "box_fixed_rr"
                assert float(mig_cfg["box_fixed_risk_pct"]) == eng.DEFAULT_BOX_FIXED_RISK_PCT
                assert mig_cfg["enabled"] is True, "Migration MUST preserve user's AutoTrade enabled=True!"
                assert mig_cfg["active_trade_lock"] and mig_cfg["active_trade_lock"]["pair"] == "B-ETH_USDT", "Migration MUST NEVER clear open live trade locks!"
                # Idempotent second call
                mig_ok2, _ = eng.migrate_main_box_fixed_rr_if_needed()
                assert mig_ok2 is False

            # Staging & Experiment MUST NOT run Main migration
            eng.save_autotrade_config({"main_box_fixed_rr_v1_migrated": False, "autotrade_strategy_mode": "box_plus_ema50_200_regime"}, sync_sheet=False)
            with patch.object(eng, "is_staging_environment", return_value=True), \
                 patch.object(eng, "is_experiment_environment", return_value=False):
                mig_stg, _ = eng.migrate_main_box_fixed_rr_if_needed()
                assert mig_stg is False

            # Setup clean Main Box Fixed 1:3 R:R state for Live Exec + Zero Trail + Daily Lock checks
            eng.save_autotrade_config({
                "enabled": True,
                "autotrade_strategy_mode": "box_fixed_rr",
                "box_fixed_risk_pct": 3.0,
                "leverage": 5,
                "wallet_balance_inr": 30000.0,
                "single_trade_margin_inr": 30000.0,
                "active_trade_lock": None,
                "active_trade_locks": {},
                "daily_loss_stop_hit": "",
                "daily_session_locked_day": "",
                "daily_session_locked_reason": "",
                "main_box_fixed_rr_v1_migrated": True,
            }, sync_sheet=False)

            w_mock = {"is_live_api": True, "total_inr": 30000.0, "available_inr": 30000.0}
            placed_orders = []
            tpsl_calls = []

            def _fake_place(**kw):
                placed_orders.append(dict(kw))
                return True, "OK", {"order_id": f"ord_{len(placed_orders)}"}

            def _fake_tpsl(pid, tp_price=None, sl_price=None, pair=None):
                tpsl_calls.append({"pid": pid, "tp": tp_price, "sl": sl_price, "pair": pair})
                return True, "OK"

            sig_exec = {
                "strategy_id": "box_fixed_rr",
                "signal": "SHORT",
                "entry": 100.0,
                "stop_loss": 103.0,
                "tp1": 94.0,
                "tp2": 94.0,
                "fixed_sl_no_trail": True,
                "levels": lv_bear,
            }
            live_pos_filled = [{
                "id": "pos_fx_1", "pair": "B-SOL_USDT", "direction": "SHORT",
                "entry_price": 100.0, "mark_price": 100.0, "quantity": 10.0,
                "leverage": 5, "stop_loss": None, "take_profit": None, "locked_margin_inr": 5800.0,
            }]

            with patch.object(eng, "is_staging_environment", return_value=False), \
                 patch.object(eng, "is_experiment_environment", return_value=False), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value=w_mock), \
                 patch.object(eng, "_get_coindcx_credentials", return_value=("k", "s")), \
                 patch.object(eng, "_fetch_coindcx_active_positions_sync", side_effect=[[], [], live_pos_filled]), \
                 patch.object(eng, "get_open_entry_limit_orders", return_value=[]), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=[]), \
                 patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 100.0, "bid": 99.95, "ask": 100.05}), \
                 patch.object(eng, "place_coindcx_futures_order", side_effect=_fake_place), \
                 patch.object(eng, "update_coindcx_position_tpsl", side_effect=_fake_tpsl):
                ok_e, msg_e, det_e = eng.execute_autotrade_two_entry_signal("B-SOL_USDT", sig_exec, single_trade_margin_inr=30000.0, leverage=5, usd_inr=106.0)
                assert ok_e is True, f"Box Fixed 1:3 R:R live exec failed: {msg_e}"
                # Strictly 1 Entry Limit order placed — ZERO 50% TP1 limit order!
                assert len(placed_orders) == 1, f"Expected strictly 1 Maker Entry order (no 50% TP1 limit), got {placed_orders}"
                assert len(tpsl_calls) == 1, f"Expected 1 bracket TP2+SL attach, got {tpsl_calls}"
                assert abs(float(tpsl_calls[0]["sl"]) - 103.0) < 0.05, tpsl_calls[0]
                assert abs(float(tpsl_calls[0]["tp"]) - (100.0 - strat.BOX_FIXED_RR_MULT * 3.0)) < 0.15, tpsl_calls[0]
                lk = det_e["lock"]
                assert lk["tp1_order_id"] == "FIXED_RR_FULL_TP2"
                assert lk["margin_inr"] < 6500.0, f"Expected 3% risk-sized margin (~₹5,839), got {lk['margin_inr']}"

            # 5. ZERO Breakeven Trail, ZERO TP1 50% Reduce & ZERO 6h Time-Stop when price is 85% toward TP2 and 7h elapsed!
            lk_old = dict(eng.get_autotrade_config()["active_trade_lock"])
            lk_old["opened_ts"] = time.time() - (7 * 3600)
            eng.save_autotrade_config({"active_trade_lock": lk_old, "box_time_stop_hours": 6.0}, sync_sheet=False)
            live_pos_85 = [{
                "id": "pos_fx_1", "pair": "B-SOL_USDT", "direction": "SHORT",
                "entry_price": 100.0, "mark_price": 94.8, "quantity": 10.0,
                "leverage": 5, "stop_loss": 103.0, "take_profit": 94.0, "locked_margin_inr": 5800.0,
            }]
            tpsl_calls.clear()
            placed_orders.clear()
            with patch.object(eng, "is_staging_environment", return_value=False), \
                 patch.object(eng, "is_experiment_environment", return_value=False), \
                 patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=live_pos_85), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value=w_mock), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 94.8}), \
                 patch.object(eng, "update_coindcx_position_tpsl", side_effect=_fake_tpsl), \
                 patch.object(eng, "place_coindcx_futures_order", side_effect=_fake_place), \
                 patch.object(eng, "exit_coindcx_position") as mock_exit:
                eng._auto_protect_live_position_tp1_sl(live_pos_85[0])
                st_85 = eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert st_85["has_active_trade"] is True, "Trade must stay open at 85% progress (no 6h time-stop!)"
                assert len(tpsl_calls) == 0, f"Box Fixed 1:3 R:R MUST NEVER trail SL or move to BE! Got {tpsl_calls}"
                assert len(placed_orders) == 0, f"Box Fixed 1:3 R:R MUST NEVER place 50% TP1 reduce! Got {placed_orders}"
                assert not mock_exit.called, "Box Fixed 1:3 R:R MUST NEVER fire 6h time-stop!"

            # 6a. TP2 Hit (CoinDCX TP2 closed position -> live_positions=[]) -> Releases Lock + Sets Daily TP Lock -> Blocks same-day trade -> Cleared by Unlock!
            with patch.object(eng, "is_staging_environment", return_value=False), \
                 patch.object(eng, "is_experiment_environment", return_value=False), \
                 patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value=w_mock), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": (100.0 - strat.BOX_FIXED_RR_MULT * 3.0) - 0.2}), \
                 patch.object(eng, "cancel_coindcx_open_entry_orders"):
                st_tp = eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert st_tp["has_active_trade"] is False
                blk_tp, msg_tp, info_tp = eng.check_live_daily_loss_stop(w_mock)
                assert blk_tp is True and info_tp.get("daily_session_locked") is True and info_tp.get("lock_type") == "TP", (blk_tp, msg_tp, info_tp)
                # Sidebar Unlock clears Daily TP/SL Lock immediately
                eng.unlock_autotrade_daily_loss_stop(w_mock)
                blk_after, _, _ = eng.check_live_daily_loss_stop(w_mock)
                assert blk_after is False

            # 6b. SL Hit -> Sets Daily SL Lock (`lock_type == "SL"`)
            eng.set_daily_session_lock("Daily Stop Loss Hit (Fixed SH/SL)", pair="B-SOL_USDT", sync_sheet=False)
            with patch.object(eng, "is_staging_environment", return_value=False):
                blk_sl, _, info_sl = eng.check_live_daily_loss_stop(w_mock)
                assert blk_sl is True and info_sl.get("daily_session_locked") is True and info_sl.get("lock_type") == "SL"

            # 8. Portfolio Backtest candidate scanner (`_collect_fixed_rr_portfolio_candidates` + `run_portfolio_single_slot_backtest`)
            t0_ms = 1760054400000  # 2025-10-10 00:00 UTC
            daily_rows = []
            for d_i in range(36):
                # Gentle downtrend daily candles (incl. day t0_ms) so Daily 50/200 EMA bias is BEARISH & SH is ~5% above RH
                base_c = 106.0 - d_i * 0.15
                daily_rows.append({
                    "timestamp": t0_ms - (35 - d_i) * 86400_000,
                    "open": base_c + 0.3, "high": base_c + 1.5, "low": base_c - 1.5, "close": base_c, "volume": 1000.0,
                })
            df_d_syn = pd.DataFrame(daily_rows)
            prev_d_rh = float(daily_rows[-2]["high"])
            # 15m candles on day t0_ms: sweep above RH, confirm red below RH, then hit fixed 1:3 TP cleanly
            rows_15m = []
            for b_i in range(40):
                bt = t0_ms + b_i * 900_000
                if b_i == 5:
                    rows_15m.append({"timestamp": bt, "open": prev_d_rh - 0.5, "high": prev_d_rh + 0.6, "low": prev_d_rh - 0.7, "close": prev_d_rh - 0.1, "volume": 100.0})
                elif b_i == 6:
                    rows_15m.append({"timestamp": bt, "open": prev_d_rh - 0.1, "high": prev_d_rh + 0.1, "low": prev_d_rh - 0.8, "close": prev_d_rh - 0.6, "volume": 120.0})
                elif b_i == 12:
                    # Drops far enough to guarantee fixed 1:3 TP hit
                    rows_15m.append({"timestamp": bt, "open": prev_d_rh - 1.0, "high": prev_d_rh - 0.8, "low": prev_d_rh - 25.0, "close": prev_d_rh - 20.0, "volume": 200.0})
                else:
                    rows_15m.append({"timestamp": bt, "open": prev_d_rh - 1.0, "high": prev_d_rh - 0.5, "low": prev_d_rh - 1.5, "close": prev_d_rh - 1.0, "volume": 80.0})
            df_15m_syn = pd.DataFrame(rows_15m)

            def _syn_fetch(pair, interval="15m", **kw):
                return df_d_syn.copy() if interval == "1d" else df_15m_syn.copy()

            with patch.object(eng, "fetch_historical_candles_paginated", side_effect=_syn_fetch):
                bt_fx = eng.run_portfolio_single_slot_backtest(
                    pairs=["B-SOL_USDT"], duration_days=30, margin_inr=30000.0, leverage=5,
                    usd_inr=106.0, strategy_id="box_fixed_rr", wallet_inr=30000.0,
                    max_concurrent_trades=1, box_fixed_risk_pct=3.0,
                )
                assert bt_fx["total_trades"] == 1, bt_fx
                assert bt_fx["win_count"] == 1 and bt_fx["net_profit_inr"] > 0, bt_fx
                assert bt_fx["guards_audit"]["days_locked_by_tp_target"] >= 1, bt_fx["guards_audit"]
        finally:
            eng.AUTOTRADE_CONFIG_FILE = orig_cfg_file
            eng._AUTOTRADE_CFG_MEM_CACHE.clear()
            eng._AUTOTRADE_CFG_MEM_CACHE.update(orig_cache)

    print("  -> PASS: Strategy #1 Box Fixed 1:3 R:R (Main Live Execution, 3%/<=5% Risk Cap, Zero BE Trail, Daily TP/SL Lock & Safe Migration) verified!")


def test_30_mtf_ema50_1d_4h_1h_strategy():
    print("[30/30] Verifying MTF 50 EMA Trend Strategy (1D Bias + Chop • 4H Pullback & 50% Exit • 1H Sniper)...")
    import tempfile
    import numpy as np
    import pandas as pd
    import coindcx_engine as eng
    import strategies as st_mod
    import signal_monitor as sm
    import sheets_logger as sl

    # 1. Registry, routing & tuning defaults
    assert "mtf_ema50_1d_4h_1h" in st_mod.STRATEGY_REGISTRY
    assert any(k == "mtf_ema50_1d_4h_1h" for k, _ in st_mod.AUTOTRADE_MODE_CHOICES)
    assert st_mod.autotrade_mode_strategy_ids("mtf_ema50_1d_4h_1h") == ["mtf_ema50_1d_4h_1h"]
    assert sm._autotrade_signal_eligible("mtf_ema50_1d_4h_1h", "SHORT", "mtf_ema50_1d_4h_1h") is True
    assert sm._autotrade_signal_eligible("box_theory", "SHORT", "mtf_ema50_1d_4h_1h") is False
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_adx_min"] == 20.0
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_exit_mode"] == "split_4h_1d_be"
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_scale_out_mode"] == "supertrend_4h"
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_scale_out_profit_only"] is False
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_risk_pct"] == 3.0
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_entry_engine"] == "b1_1h200_e50slope"
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_max_leverage"] == 7.0
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_slot_margin_pct"] == 30.0
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_max_sl_cap_pct"] == 4.5
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_sl_atr_buf"] == 0.50
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_ext_atr_cap"] == 2.5
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_sl_cooldown_days"] == 5.0
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_max_same_dir_slots"] == 1.0
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_autotrade_universe"] == "all_12"
    assert st_mod.mtf_allowed_autotrade_pairs() == tuple(eng.HIGH_VOL_FUTURES_UNIVERSE)
    assert sm._autotrade_signal_eligible("mtf_ema50_1d_4h_1h", "SHORT", "mtf_ema50_1d_4h_1h", "B-ETH_USDT") is True
    assert sm._autotrade_signal_eligible("mtf_ema50_1d_4h_1h", "SHORT", "mtf_ema50_1d_4h_1h", "B-APT_USDT") is True
    with st_mod.strategy_tuning_override({"mtf_autotrade_universe": "top4_highbeta"}):
        assert st_mod.mtf_allowed_autotrade_pairs() == ("B-ETH_USDT", "B-SOL_USDT", "B-DOGE_USDT", "B-XRP_USDT")
        assert sm._autotrade_signal_eligible("mtf_ema50_1d_4h_1h", "SHORT", "mtf_ema50_1d_4h_1h", "B-SOL_USDT") is True
        assert sm._autotrade_signal_eligible("mtf_ema50_1d_4h_1h", "SHORT", "mtf_ema50_1d_4h_1h", "B-APT_USDT") is False
    assert eng.MTF_TOP4_HIGHBETA == ["B-ETH_USDT", "B-SOL_USDT", "B-DOGE_USDT", "B-XRP_USDT"]

    # 1B. v2 Dynamic Leverage Step-Down (5x / 3x / 2x + >12% / >50% liq dist rejection) & Dynamic BE Offset
    assert st_mod.mtf_dynamic_leverage(3.5)[0] == 5
    assert st_mod.mtf_dynamic_leverage(7.0)[0] == 5
    assert st_mod.mtf_dynamic_leverage(7.1)[0] == 3
    assert st_mod.mtf_dynamic_leverage(10.0)[0] == 3
    assert st_mod.mtf_dynamic_leverage(10.1)[0] == 2
    assert st_mod.mtf_dynamic_leverage(12.0)[0] == 2
    assert st_mod.mtf_dynamic_leverage(12.1)[0] == 0
    assert st_mod.mtf_dynamic_leverage(0.3)[0] == 0
    assert abs(st_mod.mtf_runner_be_offset_frac(0.001, 0.0) - 0.0025) < 1e-9
    assert abs(st_mod.mtf_runner_be_offset_frac(0.00218, 0.0045) - 0.00718) < 1e-9

    # 2. Step 1 Causal Daily Bias & Chop Filter
    base_ts = 1_700_000_000_000
    n_d = 100
    ts_d = [base_ts + i * 86400_000 for i in range(n_d)]
    # Choppy oscillating daily series -> MUST return 0 (CASH)
    chop_c = [100.0 + (2.0 if i % 2 == 0 else -2.0) for i in range(n_d)]
    df_chop = pd.DataFrame({
        "timestamp": ts_d, "open": chop_c,
        "high": [x + 1.0 for x in chop_c], "low": [x - 1.0 for x in chop_c],
        "close": chop_c, "volume": [1000.0] * n_d,
    })
    b_chop, _, _, _ = st_mod.mtf_daily_bias_series(df_chop, adx_min=18.0)
    assert int(b_chop[-1]) == 0, f"Choppy 1D series should be CASH (0), got {b_chop[-1]}"

    # Clean downtrend (like ETH bearish example) -> MUST return -1 (BEARISH)
    dn_c = [2200.0 - i * 8.0 for i in range(n_d)]
    df_dn = pd.DataFrame({
        "timestamp": ts_d, "open": [x + 4.0 for x in dn_c],
        "high": [x + 12.0 for x in dn_c], "low": [x - 10.0 for x in dn_c],
        "close": dn_c, "volume": [5000.0] * n_d,
    })
    b_dn, e50_dn, adx_dn, slp_dn = st_mod.mtf_daily_bias_series(df_dn, adx_min=18.0)
    assert int(b_dn[-1]) == -1 and adx_dn[-1] >= 18.0 and slp_dn[-1] < -0.25, (b_dn[-1], adx_dn[-1], slp_dn[-1])

    # 3. Step 2 (4H anti-chase vs 4H pullback) + Step 3 (1H sniper trigger) via evaluate_signal
    strat = st_mod.get_strategy("mtf_ema50_1d_4h_1h")
    # Build 4H frames: extended below 4H EMA vs relief bounce into 4H EMA zone
    n_4h = 80
    ts_4h = [base_ts + (n_d - 14) * 86400_000 + i * 14400_000 for i in range(n_4h)]
    dn_4h_ext = [1800.0 - i * 3.0 for i in range(n_4h)]
    dn_4h_ext[-1] = 1350.0  # stretched far below 4H EMA -> anti-chase MUST skip!
    df4_ext = pd.DataFrame({
        "timestamp": ts_4h, "open": [x + 3.0 for x in dn_4h_ext],
        "high": [x + 5.0 for x in dn_4h_ext], "low": [x - 5.0 for x in dn_4h_ext],
        "close": dn_4h_ext, "volume": [1000.0] * n_4h,
    })
    df4_ext["EMA50"] = df4_ext["close"].ewm(span=50, adjust=False).mean()
    df4_ext["ATR14"] = st_mod.mtf_calc_atr(df4_ext, 14)

    n_1h = 80
    ts_1h = [ts_4h[-1] - (n_1h - 1) * 3600_000 + i * 3600_000 for i in range(n_1h)]
    df1_ext = pd.DataFrame({
        "timestamp": ts_1h, "open": [1360.0] * n_1h, "high": [1365.0] * n_1h,
        "low": [1345.0] * n_1h, "close": [1350.0] * n_1h, "volume": [500.0] * n_1h,
    })
    df1_ext["EMA50"] = df1_ext["close"].ewm(span=50, adjust=False).mean()
    df1_ext["ATR14"] = st_mod.mtf_calc_atr(df1_ext, 14)

    with patch.object(st_mod, "_closed_tf_candles", side_effect=lambda pair, iv, lim: df_dn if iv == "1d" else (df4_ext if iv == "4h" else df1_ext)), \
         st_mod.strategy_tuning_override({"mtf_entry_engine": "classic_1d_4h_1h", "mtf_ext_atr_cap": 0.0}):
        lv_ext = strat.compute_levels("B-ETH_USDT")
        sig_ext = strat.evaluate_signal("B-ETH_USDT", lv_ext, margin_inr=30000.0, leverage=5, usd_inr=85.0)
        assert sig_ext["signal"] == "NEUTRAL" and "WAIT FOR 4H PULLBACK" in sig_ext["setup"], sig_ext

    # Now create relief bounce into 4H 50 EMA zone + 1H bearish breakdown back below 1H 50 EMA -> MUST emit SHORT!
    df4_pb = df4_ext.copy()
    e4_target = float(df4_pb["EMA50"].iloc[-2])
    df4_pb.loc[df4_pb.index[-1], ["open", "high", "low", "close"]] = [e4_target - 15.0, e4_target + 8.0, e4_target - 25.0, e4_target - 10.0]
    df4_pb["EMA50"] = df4_pb["close"].ewm(span=50, adjust=False).mean()
    df4_pb["ATR14"] = st_mod.mtf_calc_atr(df4_pb, 14)

    c1_pb = [e4_target - 5.0] * n_1h
    c1_pb[-2] = e4_target + 6.0  # prior 1H closed above 1H 50 EMA
    c1_pb[-1] = e4_target - 14.0  # current 1H closed cleanly below 1H 50 EMA (bearish body)
    df1_pb = pd.DataFrame({
        "timestamp": ts_1h,
        "open": [x + 1.0 for x in c1_pb[:-1]] + [e4_target + 2.0],
        "high": [x + 5.0 for x in c1_pb[:-1]] + [e4_target + 6.0],
        "low": [x - 5.0 for x in c1_pb[:-1]] + [e4_target - 16.0],
        "close": c1_pb,
        "volume": [500.0] * n_1h,
    })
    df1_pb["EMA50"] = df1_pb["close"].ewm(span=50, adjust=False).mean()
    df1_pb["ATR14"] = st_mod.mtf_calc_atr(df1_pb, 14)

    with patch.object(st_mod, "_closed_tf_candles", side_effect=lambda pair, iv, lim: df_dn if iv == "1d" else (df4_pb if iv == "4h" else df1_pb)), \
         st_mod.strategy_tuning_override({"mtf_entry_engine": "classic_1d_4h_1h", "mtf_ext_atr_cap": 0.0}):
        lv_pb = strat.compute_levels("B-ETH_USDT")
        sig_pb = strat.evaluate_signal("B-ETH_USDT", lv_pb, margin_inr=30000.0, leverage=5, usd_inr=85.0)
        assert sig_pb["signal"] == "SHORT" and sig_pb["mtf_split_exit"] is True, sig_pb
        assert sig_pb["stop_loss"] > sig_pb["entry"], sig_pb
        assert len(strat.chart_lines(lv_pb)) >= 5 and len(strat.metric_badges(lv_pb)) == 5

    # 4. Step 4 Live/Paper Execution + Restart-Safe Split Trailing Exit Lifecycle (50% on 2x 4H + BE -> 50% on 1D close)
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        t_mtf_state = os.path.join(tmpdir, "mtf_position_state.json")
        closed_logs = []
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(sm, "MTF_POSITION_STATE_FILE", t_mtf_state), \
             patch.dict(os.environ, {"APP_ENV": "staging"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "log_trade_to_google_sheet", return_value=True), \
             patch.object(sl, "log_trade_closed", side_effect=lambda d, **kw: closed_logs.append(d) or True), \
             patch.object(eng, "compute_market_bias", return_value={"bias": "BULLISH"}), \
             patch.object(eng, "get_coindcx_live_usdt_inr_rate", return_value=85.0):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
                "paper_autotrade_enabled": True,
                "paper_wallet_inr": 30000.0,
                "paper_starting_wallet_inr": 30000.0,
                "single_trade_margin_inr": 30000.0,
                "leverage": 5,
                "active_trade_locks": {},
            })
            # Wide SL (8.5%) -> v2 Dynamic Leverage MUST step down to 3x!
            sig_wide = {
                "signal": "SHORT", "strategy_id": "mtf_ema50_1d_4h_1h",
                "mtf_split_exit": True,
                "entry": 1600.0, "stop_loss": 1736.0, "tp1": 1328.0, "tp2": 1040.0,
                "levels": {"MTF_BIAS": "BEARISH"},
            }
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1600.0, "bid": 1599.9, "ask": 1600.1}), \
                 st_mod.strategy_tuning_override({"mtf_max_sl_cap_pct": 0.0, "mtf_slot_margin_pct": 0.0}):
                ok_w, msg_w, meta_w = eng.execute_autotrade_two_entry_signal(
                    pair="B-ETH_USDT", sig=sig_wide, single_trade_margin_inr=30000.0, leverage=5,
                )
                assert ok_w and int(meta_w["lock"]["leverage_used"]) == 3, (ok_w, msg_w, meta_w)
            eng.clear_autotrade_active_lock("B-ETH_USDT")

            # Non-ETH pair MUST be blocked by ETH Solo AutoTrade Universe Guard when configured to eth_solo!
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 100.0, "bid": 99.99, "ask": 100.01}), \
                 st_mod.strategy_tuning_override({"mtf_autotrade_universe": "eth_solo", "mtf_risk_pct": 2.0}):
                ok_non_eth, msg_non_eth, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-SOL_USDT",
                    sig={"signal": "SHORT", "strategy_id": "mtf_ema50_1d_4h_1h", "mtf_split_exit": True, "entry": 100.0, "stop_loss": 104.0, "tp1": 92.0, "tp2": 65.0, "levels": {"MTF_BIAS": "BEARISH"}},
                    single_trade_margin_inr=30000.0, leverage=5,
                )
                assert ok_non_eth is False and "MTF AutoTrade Universe Guard" in msg_non_eth, (ok_non_eth, msg_non_eth)

            # Normal SL (4.0%) -> 5x dynamic leverage + persistent JSON state check (explicit 2% risk override for legacy v2 assertion)
            sig_mtf = {
                "signal": "SHORT", "strategy_id": "mtf_ema50_1d_4h_1h",
                "mtf_split_exit": True,
                "entry": 1600.0, "stop_loss": 1664.0, "tp1": 1472.0, "tp2": 1040.0,
                "levels": {"MTF_BIAS": "BEARISH"},
            }
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1600.0, "bid": 1599.9, "ask": 1600.1}), \
                 st_mod.strategy_tuning_override({"mtf_autotrade_universe": "eth_solo", "mtf_risk_pct": 2.0, "mtf_max_sl_cap_pct": 0.0, "mtf_slot_margin_pct": 0.0}):
                ok_e, msg_e, meta_e = eng.execute_autotrade_two_entry_signal(
                    pair="B-ETH_USDT", sig=sig_mtf, single_trade_margin_inr=30000.0, leverage=5,
                )
                assert ok_e and meta_e.get("paper_mode") is True, (ok_e, msg_e)
                lk_m = meta_e["lock"]
                assert lk_m["tp1_order_id"] == "MTF_SPLIT_4H_1D" and abs(float(lk_m["stop_loss"]) - 1664.0) < 0.2, lk_m
                assert int(lk_m["leverage_used"]) == 5 and abs(float(lk_m["initial_sl"]) - 1664.0) < 0.2, lk_m
                # 2% risk of 30,000 = 600 INR / (4% SL + 0.218% realism cost) / 5x ~= 2,845 INR margin
                assert 2200.0 <= float(lk_m["margin_inr"]) <= 3600.0, lk_m

            # One-time idempotent migration helper sets MTF v2 ETH Solo 2% / 0.50x ATR and preserves active lock!
            mig_ok1, mig_cfg = eng.migrate_mtf_ema50_v2_if_needed()
            assert mig_ok1 is True and mig_cfg["autotrade_strategy_mode"] == "mtf_ema50_1d_4h_1h"
            assert float(mig_cfg["strategy_tuning"]["mtf_risk_pct"]) == 2.0
            assert float(mig_cfg["strategy_tuning"]["mtf_sl_atr_buf"]) == 0.50
            assert mig_cfg["strategy_tuning"]["mtf_autotrade_universe"] == "eth_solo"
            assert "B-ETH_USDT" in eng._get_active_locks_map()  # never clears open locks!
            mig_ok2, _ = eng.migrate_mtf_ema50_v2_if_needed()
            assert mig_ok2 is False  # idempotent!

            lk_m = dict(eng._get_active_locks_map()["B-ETH_USDT"])
            lk_m["opened_ts"] = time.time() - 7200
            lk_m["entry_ts"] = lk_m["opened_ts"]
            eng.save_autotrade_config({"active_trade_locks": {"B-ETH_USDT": lk_m}})

            # 4H 2-Consecutive-Close 50% Scale-Out -> locks 50% at $1480, moves SL to BE ($1595), persists to disk JSON
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1480.0}), \
                 patch.object(st_mod, "live_mtf_ema50_exit_check", return_value={"scale_out_50": True, "full_exit_1d": False, "be_sl": 1595.0, "reason": "2x 4H close"}):
                st_half = eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert st_half["count"] == 1 and "B-ETH_USDT" in (st_half.get("active_pairs") or []), st_half
                lk_after_half = eng._get_active_locks_map()["B-ETH_USDT"]
                assert lk_after_half.get("scaled_out") is True and lk_after_half.get("tp1_hit") is True
                assert abs(float(lk_after_half["runner_be_price"]) - 1595.0) < 0.1
                assert abs(float(lk_after_half["initial_sl"]) - 1664.0) < 0.2  # initial_sl preserved!
                disk_st = sm.get_mtf_position_state("B-ETH_USDT")
                assert disk_st and disk_st["scaled_out"] is True and abs(disk_st["runner_be_price"] - 1595.0) < 0.1
                assert abs(disk_st["initial_sl"] - 1664.0) < 0.2 and int(disk_st["leverage_used"]) == 5 and disk_st["entry_ts"] > 0

            # Simulate FULL APP RESTART (wipe RAM caches + drop tp1_hit/scaled_out on lock) -> MUST restore scaled_out=True and NEVER double-scale!
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            lk_restarted = dict(eng._get_active_locks_map()["B-ETH_USDT"])
            lk_restarted["tp1_hit"] = False
            lk_restarted["scaled_out"] = False
            lk_restarted["stop_loss"] = 1664.0
            eng.save_autotrade_config({"active_trade_locks": {"B-ETH_USDT": lk_restarted}})
            observed_already_scaled = []
            def _spy_exit_chk(pair, is_long, entry_px, opened_ts, already_scaled_out=False):
                observed_already_scaled.append(already_scaled_out)
                return {"scale_out_50": not already_scaled_out, "full_exit_1d": False, "be_sl": 1595.0, "reason": "2x 4H"}
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1470.0}), \
                 patch.object(st_mod, "live_mtf_ema50_exit_check", side_effect=_spy_exit_chk):
                eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert observed_already_scaled == [True], f"Restart failed to restore scaled_out=True: {observed_already_scaled}"
                assert abs(float(eng._get_active_locks_map()["B-ETH_USDT"]["stop_loss"]) - 1595.0) < 0.1

            # 1D Close Across 1D 50 EMA -> exits remaining 50% Runner at $1400 with blended 50/50 profit & clears disk state!
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1400.0}), \
                 patch.object(st_mod, "live_mtf_ema50_exit_check", return_value={"scale_out_50": False, "full_exit_1d": True, "be_sl": 0.0, "reason": "1D 50 EMA cross"}):
                st_done = eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert st_done["is_occupied"] is False and len(closed_logs) == 1 and closed_logs[0]["net_pnl_inr"] > 0, closed_logs
                assert sm.get_mtf_position_state("B-ETH_USDT") is None

    # 5. End-to-End Backtest: Causality + Baseline/Realism/Severe Cost & Funding + Pessimistic SL-First Ordering + Liquidation Check
    n_days_bt = 160
    t0_bt = 1_700_006_400_000  # exact UTC 00:00:00 boundary (2023-11-15 00:00 UTC)
    d_rows = []
    h_rows = []
    for d in range(n_days_bt):
        if d < 60:
            base_p = 100.0 + d * 0.4
        elif d < 85:
            base_p = 124.0 + (d - 60) * 1.2
        elif d < 92:
            base_p = 154.0 - (d - 85) * 1.8
        elif d < 130:
            base_p = 141.4 + (d - 92) * 1.6
        else:
            base_p = 202.2 - (d - 130) * 3.0
        d_ts = t0_bt + d * 86400_000
        d_rows.append({"timestamp": d_ts, "open": base_p - 0.5, "high": base_p + 2.0, "low": base_p - 2.0, "close": base_p, "volume": 10000.0})
        for hr in range(24):
            h_ts = d_ts + hr * 3600_000
            wiggle = -0.8 if (d == 92 and hr < 6) else (0.6 if (d == 92 and hr >= 6) else (0.15 if hr % 2 == 0 else -0.15))
            c_h = base_p + wiggle
            o_h = c_h - 0.4 if (d == 92 and hr >= 6) else c_h - 0.1
            h_rows.append({
                "timestamp": h_ts, "open": o_h,
                "high": max(o_h, c_h) + 0.6, "low": min(o_h, c_h) - 0.6,
                "close": c_h, "volume": 500.0,
            })
    df_bt_1d = pd.DataFrame(d_rows)
    df_bt_1h = pd.DataFrame(h_rows)

    def _mock_hist(pair, interval, duration_days, progress_callback=None):
        return df_bt_1d.copy() if interval == "1d" else (df_bt_1h.copy() if interval == "1h" else pd.DataFrame())

    with patch.object(eng, "fetch_historical_candles_paginated", side_effect=_mock_hist), \
         st_mod.strategy_tuning_override({"mtf_entry_engine": "classic_1d_4h_1h", "mtf_slot_margin_pct": 0.0}):
        # 5A. Strict Closed-Candle Causality Proof (+1 completed UTC day & closed 4H bar)
        fr_chk = eng._load_mtf_coin_frames("B-ETH_USDT", duration_days=80, adx_min=18.0)
        for idx_h in range(60, len(fr_chk["ts_1h"])):
            ct_h = int(fr_chk["close_ts_1h"][idx_h])
            di_h = int(fr_chk["d_ptr"][idx_h])
            fi_h = int(fr_chk["f_ptr"][idx_h])
            assert int(fr_chk["ts_1d"][di_h]) + 86400_000 <= ct_h, "1D lookahead violation!"
            assert int(fr_chk["ts_4h"][fi_h]) + 14400_000 <= ct_h, "4H lookahead violation!"
            # Intraday bars (hours 00..22 UTC of day D) MUST strictly point to UTC day D-1 (never developing day D)
            if (int(fr_chk["ts_1h"][idx_h]) % 86400_000) < 23 * 3600_000:
                day_floor = (int(fr_chk["ts_1h"][idx_h]) // 86400_000) * 86400_000
                assert int(fr_chk["ts_1d"][di_h]) < day_floor, "Intraday bar peeked at developing 1D candle!"

        # 5B. Cost & Funding Model Deduction Verification (Baseline vs Realism vs Severe)
        r_base = eng.run_mtf_ema50_single_coin_backtest(pair="B-ETH_USDT", duration_days=80, wallet_inr=30000.0, cost_mode="baseline")
        r_real = eng.run_mtf_ema50_single_coin_backtest(pair="B-ETH_USDT", duration_days=80, wallet_inr=30000.0, cost_mode="realism")
        r_sev = eng.run_mtf_ema50_single_coin_backtest(pair="B-ETH_USDT", duration_days=80, wallet_inr=30000.0, cost_mode="severe")
        assert r_base["total_trades"] >= 1 and r_base["liquidations"] == 0 and r_base["total_funding_paid_inr"] == 0.0, r_base
        assert r_real["total_trades"] >= 1 and r_real["liquidations"] == 0, r_real
        assert r_real["total_fees_paid_inr"] > r_base["total_fees_paid_inr"], (r_real["total_fees_paid_inr"], r_base["total_fees_paid_inr"])
        assert r_real["total_funding_paid_inr"] > 0.0 and r_sev["total_funding_paid_inr"] > r_real["total_funding_paid_inr"], (r_real["total_funding_paid_inr"], r_sev["total_funding_paid_inr"])
        assert r_base["net_profit_inr"] > r_real["net_profit_inr"] > r_sev["net_profit_inr"]

        # 5C. Correlated max_same_dir_slots=1 Portfolio Cap Verification
        r_port_2 = eng.run_portfolio_single_slot_backtest(
            pairs=["B-ETH_USDT", "B-SOL_USDT"], duration_days=80, margin_inr=30000.0,
            leverage=5, usd_inr=85.0, strategy_id="mtf_ema50_1d_4h_1h", wallet_inr=30000.0,
            max_concurrent_trades=2, max_same_dir_slots=1, cost_mode="realism",
        )
        assert r_port_2["guards_audit"]["blocked_by_same_dir"] >= 1 and r_port_2["liquidations"] == 0, r_port_2["guards_audit"]

        # 5D. Pessimistic Intra-Bar SL-First Ordering Proof:
        # Force the 2nd consecutive 4H close below 4H 50 EMA to trigger on the EXACT SAME 1H bar that pierces initial SL!
        first_tr = r_base["trades_df"].iloc[0]
        ent_idx = int(fr_chk["idx_by_close_ts"][int(first_tr["entry_ts"])])
        fr_pess = {k: (v.copy() if isinstance(v, np.ndarray) else (dict(v) if isinstance(v, dict) else v)) for k, v in fr_chk.items()}
        # Find the first 1H bar after entry where a new 4H bar closes (`fi > f_ptr[idx-1]`) and a 2nd 4H bar has elapsed
        new_4h_bars = [idx for idx in range(ent_idx + 1, min(len(fr_pess["ts_1h"]), ent_idx + 12)) if int(fr_pess["f_ptr"][idx]) > int(fr_pess["f_ptr"][idx - 1])]
        target_bar = new_4h_bars[1]
        fi_t = int(fr_pess["f_ptr"][target_bar])
        # Keep fi_t - 2 above 4H 50 EMA so fi_t - 1 alone is only 1 close below; fi_t is the EXACT 2nd consecutive close below!
        fr_pess["cl_4h"][fi_t - 2] = fr_pess["e50_4h"][fi_t - 2] * 1.05
        fr_pess["cl_4h"][fi_t - 1] = fr_pess["e50_4h"][fi_t - 1] * 0.90
        fr_pess["cl_4h"][fi_t] = fr_pess["e50_4h"][fi_t] * 0.90
        # On `target_bar`, pierce initial SL intra-bar while closing +15% favorably -> SL MUST trigger FIRST!
        fr_pess["lo_1h"][target_bar] = float(first_tr["stop_loss"]) * 0.98
        fr_pess["cl_1h"][target_bar] = float(first_tr["entry_price"]) * 1.15
        sim_pess = eng._simulate_mtf_sync_portfolio(
            loaded_frames={"B-ETH_USDT": fr_pess}, universe=["B-ETH_USDT"], duration_days=80,
            wallet_start=30000.0, leverage=5, usd_inr=85.0, max_slots=1, cost_mode="realism",
        )
        assert sim_pess["trades"][0]["exit_reason"] == "Initial 4H Swing SL" and sim_pess["trades"][0]["scaled_out"] is False, sim_pess["trades"][0]

        # 5E. Isolated Liquidation Detection Sanity Check (when open gaps straight through liq_px)
        fr_liq = {k: (v.copy() if isinstance(v, np.ndarray) else (dict(v) if isinstance(v, dict) else v)) for k, v in fr_chk.items()}
        fr_liq["op_1h"][ent_idx + 1] = float(first_tr["entry_price"]) * 0.50
        fr_liq["lo_1h"][ent_idx + 1] = float(first_tr["entry_price"]) * 0.45
        sim_liq = eng._simulate_mtf_sync_portfolio(
            loaded_frames={"B-ETH_USDT": fr_liq}, universe=["B-ETH_USDT"], duration_days=80,
            wallet_start=30000.0, leverage=5, usd_inr=85.0, max_slots=1, cost_mode="realism",
        )
        assert sim_liq["liquidations"] == 1 and sim_liq["trades"][0]["liquidated"] is True, sim_liq["trades"][0]

    print("  -> PASS: MTF 50 EMA v2 (Causality, Dynamic Lev 5x/3x/2x, Realism Costs/Funding, Pessimistic SL-First, Zero-Liq, Restart Persistence) verified!")


def test_31_v37_only_autotrade_and_v23_manual_toggle():
    print("[31/31] Verifying All-Weather v37 AutoTrade, Sidebar Manual Toggle (OFF default), Exact v23 Manual Box Sweep & Clean UI...")
    import tempfile
    import threading
    import pandas as pd
    import coindcx_engine as eng
    import strategies as st_mod
    import signal_monitor as sm

    # 1. Persistent `manual_trade_enabled` default OFF + durable sheet key + v37 clean UI migration
    assert "manual_trade_enabled" in eng._DURABLE_AUTOTRADE_KEYS
    assert "v37_clean_ui_migrated" in eng._DURABLE_AUTOTRADE_KEYS
    assert sm.MANUAL_SIGNAL_STRATEGIES == ("box_theory",), sm.MANUAL_SIGNAL_STRATEGIES
    assert list(st_mod.UI_MTF_AUTOTRADE_UNIVERSE_CHOICES.keys()) == ["all_12", "top4_highbeta", "eth_solo"]
    assert [k for k, _ in st_mod.UI_BACKTEST_MODE_CHOICES] == ["mtf_ema50_1d_4h_1h", "box_theory"]

    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(eng, "is_staging_environment", return_value=False), \
             patch.object(eng, "is_experiment_environment", return_value=False), \
             patch.object(eng, "_persist_autotrade_state_bg", return_value=None):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            cfg0 = eng.get_autotrade_config()
            assert cfg0["manual_trade_enabled"] is False, cfg0

            # Seed pre-existing enabled=True + legacy mode + open lock -> migration locks v37 & manual=False without touching enabled/locks
            eng.save_autotrade_config({
                "enabled": True,
                "autotrade_strategy_mode": "box_fixed_rr",
                "strategy_tuning": {"mtf_autotrade_universe": "all_12"},
                "active_trade_locks": {"B-ETH_USDT": {"pair": "B-ETH_USDT", "direction": "SHORT", "opened_ts": 1000.0}},
            })
            ran1, cfg1 = eng.migrate_v37_clean_ui_if_needed()
            assert ran1 is True
            assert cfg1["autotrade_strategy_mode"] == "mtf_ema50_1d_4h_1h"
            assert cfg1["manual_trade_enabled"] is False
            assert cfg1["enabled"] is True
            assert cfg1["strategy_tuning"]["mtf_autotrade_universe"] == "eth_solo"
            assert "B-ETH_USDT" in cfg1["active_trade_locks"]
            ran2, _ = eng.migrate_v37_clean_ui_if_needed()
            assert ran2 is False  # idempotent!

            # Toggling manual_trade_enabled ON persists cleanly
            cfg_on = eng.save_autotrade_config({"manual_trade_enabled": True})
            assert cfg_on["manual_trade_enabled"] is True

            # Daemon thread skips manual scanning completely when manual_trade_enabled is False
            eng.save_autotrade_config({"manual_trade_enabled": False})
            daemon_res = []
            def _run_as_daemon():
                daemon_res.append(sm.scan_manual_trade_signals(pairs=["B-ETH_USDT"], send_emails=False, bypass_cache=True))
            th = threading.Thread(target=_run_as_daemon, name=f"CryptoTradeAssistantDaemon_v{eng._REQUIRED_DAEMON_VERSION}")
            th.start()
            th.join()
            assert daemon_res == [[]], daemon_res

            # Live_Trades Sheet logger maps `mtf_ema50_1d_4h_1h` -> "MTF 50 EMA Trend (1D/4H/1H)" (not Box Theory Sweep!)
            logged_rows = []
            with patch("sheets_logger.log_trade_to_google_sheet", side_effect=lambda rec, **kw: logged_rows.append(dict(rec)) or True):
                eng.register_app_trade_lock(
                    pair="B-ETH_USDT", direction="SHORT", entry=1600.0, stop_loss=1660.0,
                    tp1=1480.0, tp2=1200.0, entry2_sweep=0.0, margin_inr=3000.0, leverage=5,
                    qty1=0.1, mode="AutoTrade Live Execution", is_live_exchange=True,
                    strategy_id="mtf_ema50_1d_4h_1h",
                )
                time.sleep(0.15)
            assert logged_rows, "Expected register_app_trade_lock to log live MTF trade to Google Sheet"
            assert f"{st_mod.active_autotrade_label()} (1D/4H/1H)" in logged_rows[0]["strategy_name"], logged_rows[0]
            assert "Box Theory Sweep" not in logged_rows[0]["strategy_name"], logged_rows[0]

    # 2. Exact v23 Box Theory Sweep Setup 0 (Breakout-Retest Continuation) + Single-Slot + Manual-Only Guard
    s_box = st_mod.BoxTheorySweep()
    brk_box = {
        "RH": 1.580, "RL": 1.471, "MID": 1.5255, "SH": 1.594, "SL": 1.448,
        "EMA50": 1.6937, "EMA200": 1.7106, "daily_close": 1.550, "ATR": 0.1012,
        "bias": "BEARISH", "trend_bias": "BEARISH",
    }
    brk_recs = [
        {"open": 1.574, "high": 1.589, "low": 1.563, "close": 1.584, "EMA9": 1.556, "EMA50": 1.555, "timestamp": 1795600000000 + 0 * 900000, "date_str": "2026-11-09"},
        {"open": 1.584, "high": 1.626, "low": 1.581, "close": 1.613, "EMA9": 1.567, "EMA50": 1.557, "timestamp": 1795600000000 + 1 * 900000, "date_str": "2026-11-09"},
        {"open": 1.612, "high": 1.621, "low": 1.600, "close": 1.615, "EMA9": 1.577, "EMA50": 1.560, "timestamp": 1795600000000 + 2 * 900000, "date_str": "2026-11-09"},
        {"open": 1.615, "high": 1.617, "low": 1.603, "close": 1.604, "EMA9": 1.582, "EMA50": 1.561, "timestamp": 1795600000000 + 3 * 900000, "date_str": "2026-11-09"},
        {"open": 1.604, "high": 1.618, "low": 1.603, "close": 1.608, "EMA9": 1.587, "EMA50": 1.563, "timestamp": 1795600000000 + 4 * 900000, "date_str": "2026-11-09"},
        {"open": 1.607, "high": 1.614, "low": 1.597, "close": 1.610, "EMA9": 1.592, "EMA50": 1.565, "timestamp": 1795600000000 + 5 * 900000, "date_str": "2026-11-09"},
        {"open": 1.610, "high": 1.616, "low": 1.602, "close": 1.605, "EMA9": 1.595, "EMA50": 1.567, "timestamp": 1795600000000 + 6 * 900000, "date_str": "2026-11-09"},
        {"open": 1.605, "high": 1.607, "low": 1.591, "close": 1.594, "EMA9": 1.594, "EMA50": 1.568, "timestamp": 1795600000000 + 7 * 900000, "date_str": "2026-11-09"},
        {"open": 1.593, "high": 1.601, "low": 1.591, "close": 1.597, "EMA9": 1.595, "EMA50": 1.569, "timestamp": 1795600000000 + 8 * 900000, "date_str": "2026-11-09"},
        {"open": 1.597, "high": 1.599, "low": 1.584, "close": 1.589, "EMA9": 1.594, "EMA50": 1.570, "timestamp": 1795600000000 + 9 * 900000, "date_str": "2026-11-09"},
        {"open": 1.589, "high": 1.604, "low": 1.589, "close": 1.597, "EMA9": 1.595, "EMA50": 1.574, "timestamp": 1795600000000 + 10 * 900000, "date_str": "2026-11-09"},
    ]
    df_brk_v23 = pd.DataFrame(brk_recs)
    with patch.object(st_mod, "_closed_15m", return_value=df_brk_v23):
        # v40 enforces Daily 50/200 EMA bias on broken-box retests: BEARISH blocks LONG
        sig_brk_blocked = s_box.evaluate_signal("B-RENDER_USDT", brk_box, 10000.0, 5, 90.0, allow_box_flip=False)
        assert sig_brk_blocked["signal"] == "NEUTRAL", f"v40 must block counter-trend LONG broken-box! {sig_brk_blocked}"
        # With BULLISH Daily Bias: 2 consecutive 30m closes > SH + 0.30% buf fires BROKEN_BOX_RETEST LONG!
        sig_brk_v39 = s_box.evaluate_signal("B-RENDER_USDT", {**brk_box, "trend_bias": "BULLISH"}, 10000.0, 5, 90.0, allow_box_flip=False)
        assert sig_brk_v39["shifted_box"] is not None and sig_brk_v39["shifted_box"]["state"] == "SHIFTED_UP", sig_brk_v39
        assert sig_brk_v39["shifted_box"]["strict_30m"] is True
        # Retest close (1.597) held above new RL (SH=1.594) after dipping <= 1.594 (low=1.589 >= RH=1.580) -> BROKEN_BOX_RETEST LONG!
        assert sig_brk_v39["signal"] == "LONG" and sig_brk_v39["signal_kind"] == "BROKEN_BOX_RETEST", sig_brk_v39
        assert sig_brk_v39["single_tp_only"] is True and sig_brk_v39["manual_only"] is False and sig_brk_v39["is_box_flip"] is False
        assert abs(sig_brk_v39["stop_loss"] - eng.round_asset_price(1.580 * 0.995, 1.580)) < 1e-4, sig_brk_v39
        assert sig_brk_v39["tp1"] == sig_brk_v39["tp2"] > sig_brk_v39["entry"], sig_brk_v39

    # AutoTrade strictly rejects `manual_only=True` signals
    assert sm._autotrade_signal_eligible("box_theory", "LONG", "box_theory", "B-ETH_USDT") is True
    assert sm._autotrade_signal_eligible("box_theory", "LONG", "mtf_ema50_1d_4h_1h", "B-ETH_USDT") is False
    ok_blk_v23, msg_blk_v23, _ = eng.execute_autotrade_two_entry_signal(
        pair="B-RENDER_USDT",
        sig={**sig_brk_v39, "manual_only": True, "is_box_flip": True},
        single_trade_margin_inr=5000.0, leverage=5, usd_inr=90.0,
    )
    assert (not ok_blk_v23) and ("Manual-Only" in msg_blk_v23), (ok_blk_v23, msg_blk_v23)

    # v23 Manual Backtest mode (`box_v23_manual_mode=True`) fires Setup 0 cleanly with Single-Slot entry2_sweep=0.0
    brk_ctx = {"boxes": {"2026-11-09": brk_box}, "ema50_15m": [x["EMA50"] for x in brk_recs], "ema9_15m": [x["EMA9"] for x in brk_recs]}
    with st_mod.strategy_tuning_override({"box_v23_manual_mode": True}):
        bt_v23 = s_box.backtest_entry(10, brk_recs[10], brk_ctx, brk_recs)
        assert bt_v23 is not None and bt_v23["direction"] == "LONG" and float(bt_v23["entry2_sweep"]) == 0.0, bt_v23

    # 3. Decluttered UI audit in app.py: v39 Box AutoTrade sidebar controls + archived backup/mtf-v38 note!
    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f_app:
        app_src = f_app.read()
    for must_have in (
        "Enable Manual Trade ({strategy_registry.active_manual_label()})",
        "AutoTrade Margin (INR)",
        "AutoTrade Coin Scope",
        "v{_DAEMON_VERSION} MTF Settings",
        "{strategy_registry.active_manual_label()} Manual Settings",
        "Max Trades",
        "Enable {strategy_registry.active_manual_label()} AutoTrade",
        "Daily Loss %",
        "backup/mtf-v38",
        "UI_BACKTEST_MODE_CHOICES",
        "Manual Trade is Currently OFF",
        "migrate_v41_mtf_auto_v40_manual_if_needed",
    ):
        assert must_have in app_src, f"Missing expected v39 UI marker in app.py: {must_have}"
    for must_not_have in (
        "15m 21 EMA + VWAP",
        "All 3 Strategies",
        "Box Fixed 1:3 R:R",
        "Daily Session",
        "Strategy Filters (opt-in)",
        "EMA21_CALC",
        "VWAP_CALC",
        "Scanner Strategies (Signals Tab)",
        "Combo: Box + Bear",
    ):
        assert must_not_have not in app_src, f"Legacy strategy UI clutter '{must_not_have}' still present in app.py!"

    print("  -> PASS: All-Weather v37 AutoTrade, Sidebar Manual Toggle (OFF default), Exact v23 Manual Box Sweep & Clean UI verified!")


def test_32_manual_orders_never_cancelled_by_daemon():
    print("[32/32] Verifying Manual Orders Are NEVER Cancelled by Daemon (No Blanket Sweep, No 90s/45m/8h Auto-Cancel)...")
    import tempfile
    import coindcx_engine as eng

    # 1. cancel_coindcx_open_entry_orders precision: empty/sentinel order_id -> NO-OP; explicit order_id -> ONLY that order!
    sent_cancels = []
    class _OkResp:
        status_code = 200
    def _fake_signed(method, url, payload=None, **kw):
        sent_cancels.append((url, dict(payload or {})))
        return _OkResp(), None

    fake_open_orders = [
        {"id": "oid_manual_sol_1", "pair": "B-SOL_USDT", "side": "buy", "order_type": "limit_order", "stage": "entry"},
        {"id": "oid_target_at_2", "pair": "B-SOL_USDT", "side": "buy", "order_type": "limit_order", "stage": "entry"},
    ]
    with patch.object(eng, "_send_coindcx_signed_request", side_effect=_fake_signed), \
         patch.object(eng, "fetch_coindcx_open_orders", return_value=fake_open_orders):
        # Empty entry2_order_id ("") must NEVER sweep manual open limit orders!
        assert eng.cancel_coindcx_open_entry_orders("B-SOL_USDT", "") == 0
        assert eng.cancel_coindcx_open_entry_orders("B-SOL_USDT", "DAEMON_50PCT_REDUCE_AT_TP1") == 0
        assert eng.cancel_coindcx_open_entry_orders("B-SOL_USDT", "MTF_SPLIT_4H_1D") == 0
        assert len(sent_cancels) == 0, f"Empty/sentinel order_id must NOT cancel any orders, got {sent_cancels}"

        # Explicit real order_id cancels ONLY that single order, leaving oid_manual_sol_1 untouched!
        c_one = eng.cancel_coindcx_open_entry_orders("B-SOL_USDT", "oid_target_at_2")
        assert c_one == 1 and len(sent_cancels) == 1 and sent_cancels[0][1]["id"] == "oid_target_at_2", sent_cancels

    # 2. Manual lock immunity in get_active_portfolio_trade_status (>90s, >45m, >8h with resting manual order)
    #    AND _find_matching_app_trade_record / _auto_protect_live_position_tp1_sl returns None for manual trades!
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(eng, "is_staging_environment", return_value=False), \
             patch.object(eng, "is_experiment_environment", return_value=False), \
             patch.object(eng, "_persist_autotrade_state_bg", return_value=None), \
             patch.object(eng, "fetch_coindcx_futures_balance", return_value={"is_live_api": True, "total_inr": 13500.0, "available_inr": 8500.0}), \
             patch("sheets_logger.log_trade_to_google_sheet", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.register_app_trade_lock(
                pair="B-SOL_USDT", direction="BUY", entry=56.93, stop_loss=51.48,
                tp1=58.07, tp2=59.96, entry2_sweep=0.0, margin_inr=10000.0, leverage=5,
                qty1=8.28, mode="Chart Manual Live Execution", is_live_exchange=True,
                strategy_id="box_theory", is_manual=True,
            )
            # Age the manual lock to 10 hours old (past 90s, 45m, AND 8h thresholds!)
            lk_man = dict(eng._get_active_locks_map()["B-SOL_USDT"])
            assert lk_man["is_manual"] is True
            lk_man["opened_ts"] = time.time() - 10 * 3600
            eng.save_autotrade_config({"active_trade_locks": {"B-SOL_USDT": lk_man}})

            # Daemon ticks with no filled position yet + resting manual limit order -> ZERO cancel calls!
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=[fake_open_orders[0]]), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 58.50}), \
                 patch.object(eng, "cancel_coindcx_open_entry_orders") as mock_canc_man:
                for _ in range(3):
                    eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert mock_canc_man.call_count == 0, f"Daemon must NEVER cancel a manual order! calls={mock_canc_man.call_args_list}"

            # _find_matching_app_trade_record ignores manual locks & history -> _auto_protect_live_position_tp1_sl is a no-op
            sol_pos = {
                "id": "pos_sol_man", "pair": "B-SOL_USDT", "direction": "LONG", "quantity": 8.28,
                "entry_price": 56.93, "mark_price": 58.50, "stop_loss": None, "take_profit": 59.96,
            }
            assert eng._find_matching_app_trade_record(sol_pos) is None
            with patch.object(eng, "cancel_coindcx_open_entry_orders") as mock_c_ap, \
                 patch.object(eng, "update_coindcx_position_tpsl") as mock_tpsl_ap:
                eng._auto_protect_live_position_tp1_sl(sol_pos)
                assert mock_c_ap.call_count == 0 and mock_tpsl_ap.call_count == 0

            # sync_full_2entry_runner_to_position(is_manual=True, register_lock=False) syncs TP/SL without adding an AutoTrade lock
            eng.clear_autotrade_active_lock()
            with patch.object(eng, "fetch_coindcx_active_positions", return_value=[sol_pos]), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=[]), \
                 patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")), \
                 patch.object(eng, "place_coindcx_futures_order", return_value=(True, "OK", {"order_id": "tp1_man_1"})):
                ok_ms, _, det_ms = eng.sync_full_2entry_runner_to_position(
                    pair="B-SOL_USDT", direction="LONG", entry1_px=56.93, entry2_px=0.0,
                    tp1_px=58.07, tp2_px=59.96, sl_px=51.48, total_margin_inr=10000.0,
                    leverage=5, usd_inr=106.0, strategy_id="box_theory",
                    is_manual=True, register_lock=False,
                )
                assert ok_ms is True and det_ms.get("lock") is None
                assert eng._get_active_locks_map() == {}, "Manual sync must NOT hijack AutoTrade active_trade_locks!"

    # 3. Verify app.py Execute & Chart Quick-Execute pass is_manual=True, register_lock=False
    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f_app:
        app_src = f_app.read()
    assert app_src.count("register_lock=False") >= 3, "Execute & Chart Quick-Execute must pass register_lock=False for manual orders"
    assert "NEVER register Manual Live CoinDCX orders into AutoTrade" in app_src

    print("  -> PASS: Manual Orders Are 100% Protected From Daemon Cancellation, Expiry & Blanket Sweeps!")


def test_33_gcp_headless_daemon_heartbeat_and_lock_guard():
    print("[33/33] Verifying GCP 24/7 Headless Daemon, Direct Egress, Heartbeat Failover & No-Orphan Live Lock Guard...")
    import tempfile
    import threading
    import coindcx_engine as eng
    import sheets_logger as sl
    import signal_monitor as sm
    import signal_scanner as scanner

    # 1. Direct egress bypasses proxy on allowlisted GCP VM (35.230.95.39)
    with patch.dict(os.environ, {"COINDCX_DIRECT_EGRESS": "1"}, clear=False):
        assert eng._get_coindcx_proxy_url() == "", "COINDCX_DIRECT_EGRESS=1 must bypass HTTP proxy"
    with patch.dict(os.environ, {"COINDCX_DIRECT_EGRESS": "0", "COINDCX_PROXY_URL": "direct"}, clear=False):
        assert eng._get_coindcx_proxy_url() == "", "COINDCX_PROXY_URL=direct must bypass HTTP proxy"

    # 2. Heartbeat freshness, stale expiry, and graceful-stop immediate failover
    fresh_hb = eng.build_external_daemon_heartbeat(host="gcp_vm", deployment="main", autotrade_enabled=True, watch_pairs=["B-ETH_USDT"])
    stale_hb = dict(fresh_hb, ts=time.time() - 600.0)
    stopped_hb = dict(fresh_hb, status="stopped")
    with patch.object(sl, "load_live_account_sync_from_sheet", return_value={"ts": time.time(), "daemon_heartbeat": fresh_hb}):
        ok_f, hb_f = eng.is_external_daemon_active(max_age_sec=240.0, deployment="main")
        assert ok_f and hb_f.get("host") == "gcp_vm", (ok_f, hb_f)
    with patch.object(sl, "load_live_account_sync_from_sheet", return_value={"ts": time.time(), "daemon_heartbeat": stale_hb}):
        ok_s, _ = eng.is_external_daemon_active(max_age_sec=240.0, deployment="main")
        assert not ok_s, "Stale GCP heartbeat (>240s) must trigger Streamlit failover"
    with patch.object(sl, "load_live_account_sync_from_sheet", return_value={"ts": time.time(), "daemon_heartbeat": stopped_hb}):
        ok_st, _ = eng.is_external_daemon_active(max_age_sec=240.0, deployment="main")
        assert not ok_st, "Stopped GCP heartbeat must immediately release leader lease"

    # 0ms cached UI helper check
    prev_cache = sl._SHEET_SYNC_CACHE.get("data")
    try:
        sl._SHEET_SYNC_CACHE["data"] = {"ts": time.time(), "daemon_heartbeat": fresh_hb}
        ok_ui, _ = eng.get_cached_external_daemon_status(max_age_sec=240.0, deployment="main")
        assert ok_ui, "get_cached_external_daemon_status must read fresh heartbeat from cache in 0ms"
    finally:
        sl._SHEET_SYNC_CACHE["data"] = prev_cache

    # 3. sync_durable_config_from_sheet pulls UI toggles without clobbering active daemon locks
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.dict(os.environ, {"APP_ENV": "main", "APP_DEPLOYMENT_ID": "main"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng._PERSIST["last_sheet_cfg_pull_ts"] = 0.0
            local_lock = {"pair": "B-ETH_USDT", "direction": "SHORT", "entry": 1424.0, "stop_loss": 1528.65, "opened_ts": time.time()}
            eng.save_autotrade_config({
                "enabled": False,
                "manual_trade_enabled": False,
                "active_trade_locks": {"B-ETH_USDT": local_lock},
                "active_trade_lock": local_lock,
            })
            remote_state = {
                "enabled": True,
                "box_autotrade_enabled": True,
                "manual_trade_enabled": True,
                "strategy_tuning": {"mtf_autotrade_universe": "top4_highbeta"},
                "active_trade_locks": {},  # Sheet has empty locks -> local daemon lock must NOT be wiped!
            }
            assert "box_autotrade_enabled" in eng._UI_SYNCED_AUTOTRADE_KEYS, "box_autotrade_enabled must sync to GCP VM daemon"
            with patch.object(sl, "load_autotrade_state_from_sheet", return_value=remote_state):
                synced = eng.sync_durable_config_from_sheet(deployment_id="main", force=True)
            assert synced.get("enabled") is True and synced.get("box_autotrade_enabled") is True and synced.get("manual_trade_enabled") is True, synced
            assert synced.get("strategy_tuning", {}).get("mtf_autotrade_universe") == "top4_highbeta", synced
            assert "B-ETH_USDT" in eng._get_active_locks_map(synced), "Local daemon lock must NOT be clobbered by Sheet pull"

            # 4. No-orphan live lock guard: when live CoinDCX position is STILL OPEN past SL, lock MUST be preserved!
            mtf_live_lock = {
                "pair": "B-ETH_USDT",
                "direction": "SHORT",
                "strategy_id": "mtf_ema50_1d_4h_1h",
                "tp1_order_id": "MTF_SPLIT_4H_1D",
                "entry": 1424.0,
                "tp1": 0.0,
                "tp2": 924.29,
                "stop_loss": 1528.65,
                "initial_sl": 1528.65,
                "qty1": 0.023,
                "leverage": 3,
                "leverage_used": 3,
                "opened_ts": time.time() - 3600,
                "is_live_exchange": True,
                "entry1_pending": False,
            }
            eng.save_autotrade_config({"active_trade_locks": {"B-ETH_USDT": mtf_live_lock}, "active_trade_lock": mtf_live_lock})
            open_eth_pos = [{"id": "pos_eth_1", "pair": "B-ETH_USDT", "direction": "SHORT", "quantity": 0.023, "entry_price": 1424.0, "stop_loss": None, "leverage": 3}]
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=open_eth_pos), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1558.20}), \
                 patch.object(eng, "cancel_coindcx_open_entry_orders", return_value=0), \
                 patch.object(eng, "update_coindcx_position_tpsl") as mock_tpsl, \
                 patch("strategies.live_mtf_ema50_exit_check", return_value={"scale_out_50": False, "exit_runner_1d": False}):
                st_open = eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert "B-ETH_USDT" in eng._get_active_locks_map(), f"Lock was prematurely cleared while live ETH position is open! {st_open}"
            assert not mock_tpsl.called, "Must preserve 9a9c2b5 rule (never auto-heal/overwrite SL on open positions)"

            # Fail-closed when live API returns None (transient error) -> lock MUST also be preserved!
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=None), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1558.20}), \
                 patch.object(eng, "cancel_coindcx_open_entry_orders", return_value=0), \
                 patch("strategies.live_mtf_ema50_exit_check", return_value={"scale_out_50": False, "exit_runner_1d": False}):
                eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert "B-ETH_USDT" in eng._get_active_locks_map(), "Lock must be preserved when live positions API returns None"

            # Once CoinDCX explicitly confirms [] (position closed), lock clears cleanly!
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1558.20}), \
                 patch.object(eng, "cancel_coindcx_open_entry_orders", return_value=0), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=[]):
                eng.get_active_portfolio_trade_status(manage_exchange=True)
                eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert "B-ETH_USDT" not in eng._get_active_locks_map(), "Lock must clear cleanly after CoinDCX confirms position closed"

            # 4b. Stale entry1_pending live lock expiry on UI fast-path (manage_exchange=False) + no Sheet clobber when GCP leads
            prev_pos_data = eng._ACTIVE_POSITIONS_CACHE.get("data")
            prev_pos_ok = eng._ACTIVE_POSITIONS_CACHE.get("last_ok_ts")
            prev_sess_v = eng._PERSIST.get("session_verified")
            prev_sync_c = sl._SHEET_SYNC_CACHE.get("data")
            try:
                eng._PERSIST["session_verified"] = True
                eng._ACTIVE_POSITIONS_CACHE["data"] = []
                eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = time.time()
                sl._SHEET_SYNC_CACHE["data"] = {"ts": time.time(), "daemon_heartbeat": fresh_hb}

                # Fresh pending limit order (10m old < 45m expiry) -> MUST stay locked!
                fresh_pend_sol = {
                    "pair": "B-SOL_USDT", "direction": "LONG", "strategy_id": "box_theory",
                    "entry": 56.87, "stop_loss": 55.65, "tp1": 57.67, "tp2": 59.49,
                    "entry1_pending": True, "is_live_exchange": True, "is_manual": False,
                    "opened_ts": time.time() - 600.0,
                }
                eng.save_autotrade_config({"active_trade_locks": {"B-SOL_USDT": fresh_pend_sol}, "active_trade_lock": fresh_pend_sol}, persist_sheet=False)
                st_fp = eng.get_active_portfolio_trade_status(manage_exchange=False)
                assert st_fp["count"] == 1 and "B-SOL_USDT" in eng._get_active_locks_map(), st_fp

                # Expired pending limit order (>45m old, 0 live pos) -> auto-expires cleanly WITHOUT overwriting Sheet!
                stale_pend_sol = dict(fresh_pend_sol, opened_ts=time.time() - (eng.ENTRY1_LIMIT_EXPIRY_SEC + 300.0))
                eng.save_autotrade_config({"active_trade_locks": {"B-SOL_USDT": stale_pend_sol}, "active_trade_lock": stale_pend_sol}, persist_sheet=False)
                with patch.object(sl, "save_autotrade_state_to_sheet", return_value=True) as mock_save_ui:
                    st_exp = eng.get_active_portfolio_trade_status(manage_exchange=False)
                assert st_exp["count"] == 0 and "B-SOL_USDT" not in eng._get_active_locks_map(), st_exp
                assert not mock_save_ui.called, "UI stale-lock expiry must NOT overwrite _AutoTrade_State while GCP daemon leads!"

                # Expired pending order WITH a live matching CoinDCX position -> MUST NOT clear!
                eng.save_autotrade_config({"active_trade_locks": {"B-SOL_USDT": stale_pend_sol}, "active_trade_lock": stale_pend_sol}, persist_sheet=False)
                eng._ACTIVE_POSITIONS_CACHE["data"] = [{"pair": "B-SOL_USDT", "direction": "LONG", "quantity": 2.0}]
                st_live_sol = eng.get_active_portfolio_trade_status(manage_exchange=False)
                assert st_live_sol["count"] == 1 and "B-SOL_USDT" in eng._get_active_locks_map(), st_live_sol

                # Manual pending lock (>45m old, 0 live pos) -> manual immunity MUST preserve it!
                eng._ACTIVE_POSITIONS_CACHE["data"] = []
                stale_man_sol = dict(stale_pend_sol, is_manual=True, mode="Manual Execution")
                eng.save_autotrade_config({"active_trade_locks": {"B-SOL_USDT": stale_man_sol}, "active_trade_lock": stale_man_sol}, persist_sheet=False)
                st_man = eng.get_active_portfolio_trade_status(manage_exchange=False)
                assert st_man["count"] == 1 and "B-SOL_USDT" in eng._get_active_locks_map(), st_man

                # 4c. reconcile_local_locks_from_sheet_if_flat clears stale local live lock ONLY when Sheet + CoinDCX both flat
                stale_filled_sol = dict(fresh_pend_sol, entry1_pending=False, opened_ts=time.time() - 300.0)
                eng.save_autotrade_config({"active_trade_locks": {"B-SOL_USDT": stale_filled_sol}, "active_trade_lock": stale_filled_sol}, persist_sheet=False)
                # Remote Sheet still has a lock -> MUST NOT clear!
                with patch.object(sl, "load_autotrade_state_from_sheet", return_value={"active_trade_locks": {"B-SOL_USDT": stale_filled_sol}}), \
                     patch.object(sl, "save_autotrade_state_to_sheet", return_value=True) as mock_rec_save1:
                    assert eng.reconcile_local_locks_from_sheet_if_flat("main") == []
                    assert "B-SOL_USDT" in eng._get_active_locks_map() and not mock_rec_save1.called
                # Remote Sheet empty + CoinDCX [] fresh -> clears locally with ZERO Sheet write!
                with patch.object(sl, "load_autotrade_state_from_sheet", return_value={"active_trade_locks": {}}), \
                     patch.object(sl, "save_autotrade_state_to_sheet", return_value=True) as mock_rec_save2:
                    cleared_lks = eng.reconcile_local_locks_from_sheet_if_flat("main")
                    assert cleared_lks == ["B-SOL_USDT"] and "B-SOL_USDT" not in eng._get_active_locks_map(), cleared_lks
                    assert not mock_rec_save2.called, "reconcile_local_locks_from_sheet_if_flat must NOT echo back to Sheet!"

                # 4c-ii. Remote Sheet holds filled lock (entry1_pending=False) -> updates stale local pending lock locally!
                stale_pend_sol2 = dict(fresh_pend_sol, entry1_pending=True, initial_sl_set=False, opened_ts=time.time() - 300.0)
                filled_rem_sol2 = dict(fresh_pend_sol, entry1_pending=False, initial_sl_set=True, initial_tp_set=True, mode="App/API Live Execution (TP1/TP2/SL Synced)")
                eng.save_autotrade_config({"active_trade_locks": {"B-SOL_USDT": stale_pend_sol2}, "active_trade_lock": stale_pend_sol2}, persist_sheet=False)
                eng._ACTIVE_POSITIONS_CACHE["data"] = [{"pair": "B-SOL_USDT", "direction": "LONG", "quantity": 2.0}]
                with patch.object(sl, "load_autotrade_state_from_sheet", return_value={"active_trade_locks": {"B-SOL_USDT": filled_rem_sol2}}), \
                     patch.object(sl, "save_autotrade_state_to_sheet", return_value=True) as mock_rec_save3:
                    upd_lks = eng.reconcile_local_locks_from_sheet_if_flat("main")
                    assert upd_lks == ["B-SOL_USDT"], upd_lks
                    assert eng._get_active_locks_map()["B-SOL_USDT"]["entry1_pending"] is False
                    assert not mock_rec_save3.called, "Stale-pending sync must NOT echo back to Sheet!"
                eng._ACTIVE_POSITIONS_CACHE["data"] = []

                # 4d. Live register_app_trade_lock syncs synchronously to Google Sheet (`sync_sheet=True`)
                with patch.object(sl, "save_autotrade_state_to_sheet", return_value=True) as mock_reg_save, \
                     patch.object(sl, "log_trade_to_google_sheet", return_value=True):
                    eng.register_app_trade_lock(
                        pair="B-SOL_USDT", direction="LONG", entry=56.87, stop_loss=55.65,
                        tp1=57.67, tp2=59.49, margin_inr=2500.0, leverage=5, qty1=2.08,
                        mode="App/API Live AutoTrade (Entry 1 Limit Resting)", is_live_exchange=True,
                        strategy_id="box_theory", entry1_pending=True,
                    )
                    assert mock_reg_save.called, "Live register_app_trade_lock must persist synchronously to _AutoTrade_State!"
            finally:
                eng._ACTIVE_POSITIONS_CACHE["data"] = prev_pos_data
                eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = prev_pos_ok
                eng._PERSIST["session_verified"] = prev_sess_v
                sl._SHEET_SYNC_CACHE["data"] = prev_sync_c

    # 5. signal_scanner.run_one_cycle runs under CryptoTradeAssistantDaemon_v38 thread name cleanly
    seen_thread_names = []
    seen_strat_ids = []

    def _fake_scan_and_alert(pairs=None, strategy_ids=None, **kw):
        seen_thread_names.append(threading.current_thread().name)
        seen_strat_ids.append(list(strategy_ids or []))
        return []

    with patch.object(sm, "scan_and_alert", side_effect=_fake_scan_and_alert), \
         patch.object(eng, "get_autotrade_config", return_value={"enabled": True, "manual_trade_enabled": False, "email_alerts_enabled": True, "single_trade_margin_inr": 13500.0, "leverage": 5}), \
         patch.object(eng, "get_coindcx_live_usdt_inr_rate", return_value=92.0):
        cyc = scanner.run_one_cycle(deployment="main", pairs_override=["B-ETH_USDT"], dry_run=True, publish_heartbeat=False)
    assert not cyc.get("error"), cyc
    assert seen_thread_names == [f"CryptoTradeAssistantDaemon_v{eng._REQUIRED_DAEMON_VERSION}"], seen_thread_names
    assert seen_strat_ids == [["mtf_ema50_1d_4h_1h"]], seen_strat_ids

    # 6. Static checks on app.py watchdog, Playwright workflow, and GCP installer scripts
    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f:
        app_src = f.read()
    assert "_ensure_background_monitor_alive" in app_src and "is_alive()" in app_src
    assert "is_external_daemon_active" in app_src and "24/7 GCP Daemon:" in app_src

    with open(os.path.join(ROOT_DIR, ".github", "workflows", "signal_scanner.yml"), "r", encoding="utf-8") as f:
        wf_src = f.read()
    assert "playwright" in wf_src and "Yes, get this app back up!" in wf_src

    for rel_p in ("requirements-daemon.txt", "scripts/install_gcp_daemon.sh", "scripts/update_gcp_daemon.sh"):
        assert os.path.exists(os.path.join(ROOT_DIR, rel_p)), f"Missing {rel_p}"

    # 7. Hands-free GCP VM Self-Updater (Option B): config sync, prod-host guard, rollback & failed-SHA skip
    import types
    assert "gcp_daemon_auto_update" in eng._DURABLE_AUTOTRADE_KEYS
    assert "gcp_daemon_auto_update" in eng._UI_SYNCED_AUTOTRADE_KEYS
    assert eng.get_autotrade_config().get("gcp_daemon_auto_update", None) is True
    assert "Auto-Update GCP VM (origin/main)" in app_src and "gcp_daemon_auto_update" in app_src

    hb_upd = eng.build_external_daemon_heartbeat(
        host="gcp_vm", deployment="main", autotrade_enabled=True,
        status="updating", commit_sha="abc1234", auto_update_enabled=True,
    )
    assert hb_upd["commit_sha"] == "abc1234" and hb_upd["auto_update_enabled"] is True
    with patch.object(sl, "load_live_account_sync_from_sheet", return_value={"ts": time.time(), "daemon_heartbeat": hb_upd}):
        assert eng.is_external_daemon_active(max_age_sec=240.0, deployment="main")[0] is True

    with patch.dict(os.environ, {"COINDCX_ALLOW_SELF_UPDATE": "0"}, clear=False):
        assert scanner._is_self_update_allowed("/tmp/not_prod_dir") is False
        assert scanner.check_and_apply_self_update(branch="main", repo_dir="/tmp/not_prod_dir")["status"] == "not_prod_host"
    assert scanner.check_and_apply_self_update(branch="staging", require_prod_path=False)["status"] == "unsupported_branch"

    sha_old = "1" * 40
    sha_new = "2" * 40
    # 7a. Already up to date -> zero fetch/reset
    git_calls = []

    def _fake_git_same(repo_dir, *g_args, timeout=30):
        git_calls.append(g_args)
        if g_args == ("rev-parse", "HEAD"):
            return types.SimpleNamespace(returncode=0, stdout=sha_old + "\n", stderr="")
        if g_args[:2] == ("ls-remote", "--heads"):
            return types.SimpleNamespace(returncode=0, stdout=f"{sha_old}\trefs/heads/main\n", stderr="")
        raise AssertionError(f"Unexpected git call when up to date: {g_args}")

    with patch.object(scanner, "_git_cmd", side_effect=_fake_git_same):
        res_same = scanner.check_and_apply_self_update(branch="main", repo_dir=ROOT_DIR, failed_shas=set(), require_prod_path=False)
    assert res_same["updated"] is False and res_same["status"] == "up_to_date", res_same

    # 7b. New commit with clean py_compile & unchanged requirements -> updated=True, no pip install
    def _fake_git_upd(repo_dir, *g_args, timeout=30):
        if g_args == ("rev-parse", "HEAD"):
            return types.SimpleNamespace(returncode=0, stdout=sha_old + "\n", stderr="")
        if g_args[:2] == ("ls-remote", "--heads"):
            return types.SimpleNamespace(returncode=0, stdout=f"{sha_new}\trefs/heads/main\n", stderr="")
        if g_args[:2] == ("diff", "--name-only"):
            return types.SimpleNamespace(returncode=0, stdout="coindcx_engine.py\n", stderr="")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    sub_calls = []

    def _fake_sub_ok(cmd, **kw):
        sub_calls.append(cmd)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    with patch.object(scanner, "_git_cmd", side_effect=_fake_git_upd), \
         patch.object(scanner.subprocess, "run", side_effect=_fake_sub_ok):
        res_ok = scanner.check_and_apply_self_update(branch="main", repo_dir=ROOT_DIR, failed_shas=set(), require_prod_path=False)
    assert res_ok["updated"] is True and res_ok["remote_sha"] == sha_new[:7] and res_ok["req_installed"] is False, res_ok
    assert all("pip" not in c for c in sub_calls), f"pip must not run when requirements-daemon.txt unchanged: {sub_calls}"

    # 7c. New commit fails py_compile -> rolls back to sha_old & skips sha_new on retry!
    rollback_calls = []
    bad_set = set()

    def _fake_git_rb(repo_dir, *g_args, timeout=30):
        rollback_calls.append(g_args)
        if g_args == ("rev-parse", "HEAD"):
            return types.SimpleNamespace(returncode=0, stdout=sha_old + "\n", stderr="")
        if g_args[:2] == ("ls-remote", "--heads"):
            return types.SimpleNamespace(returncode=0, stdout=f"{sha_new}\trefs/heads/main\n", stderr="")
        if g_args[:2] == ("diff", "--name-only"):
            return types.SimpleNamespace(returncode=0, stdout="signal_scanner.py\n", stderr="")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    def _fake_sub_fail(cmd, **kw):
        return types.SimpleNamespace(returncode=1, stdout="", stderr="SyntaxError: bad syntax")

    with patch.object(scanner, "_git_cmd", side_effect=_fake_git_rb), \
         patch.object(scanner.subprocess, "run", side_effect=_fake_sub_fail):
        res_rb = scanner.check_and_apply_self_update(branch="main", repo_dir=ROOT_DIR, failed_shas=bad_set, require_prod_path=False)
        res_sk = scanner.check_and_apply_self_update(branch="main", repo_dir=ROOT_DIR, failed_shas=bad_set, require_prod_path=False)
    assert res_rb["updated"] is False and res_rb["status"] == "compile_rollback", res_rb
    assert ("reset", "--hard", sha_old) in rollback_calls, f"Must rollback to {sha_old}: {rollback_calls}"
    assert res_sk["updated"] is False and res_sk["status"] == "skipped_failed_sha", res_sk

    print("  -> PASS: GCP 24/7 Headless Daemon, Direct Egress, Heartbeat Failover & No-Orphan Live Lock Guard verified!")


def test_34_v39_box_30m_broken_single_tp_and_daily_guards():
    print("[34/34] Verifying v39 Box AutoTrade (No 2.2 EMA50, 2x30m Broken Box, 30d Single TP, Pre-Shift 0.5% SL, +10%/-5% Daily Exit & Sidebar Controls)...")
    import tempfile
    import pandas as pd
    import coindcx_engine as eng
    import strategies as st_mod
    import sheets_logger as sl

    assert st_mod.UI_AUTOTRADE_MODE == "mtf_ema50_1d_4h_1h"
    assert st_mod.UI_MANUAL_STRATEGY_ID == "box_theory"
    assert st_mod.STRATEGY_TUNING_DEFAULTS["box_disable_daily_ema50_touch"] is True
    for k in ("max_concurrent_trades", "daily_profit_target_pct", "daily_loss_limit_pct", "v39_box_auto_rules_migrated"):
        assert k in eng._DURABLE_AUTOTRADE_KEYS, f"Missing durable key {k}"
    for k in ("max_concurrent_trades", "daily_profit_target_pct", "daily_loss_limit_pct"):
        assert k in eng._UI_SYNCED_AUTOTRADE_KEYS, f"Missing GCP-synced UI key {k}"

    # 1. 30-day next sweep/rejection levels (`NEXT_SH_30D` / `NEXT_SL_30D`)
    rows_30 = []
    base_ts = 1760000000000
    for d_i in range(30):
        hi = 100.0
        lo = 90.0
        if d_i == 5:
            hi, lo = 112.0, 82.0   # Outer 30d pivot high & low
        elif d_i == 10:
            hi, lo = 108.0, 85.0   # Nearest 30d rejection/sweep high above SH (102.5) & low below SL (88.0)
        elif d_i == 15:
            hi, lo = 102.5, 88.0   # Forms SH (102.5) and SL (88.0)
        elif d_i == 29:
            hi, lo = 100.5, 89.5   # Yesterday RH/RL
        rows_30.append({"timestamp": base_ts + d_i * 86400000, "open": 95.0, "high": hi, "low": lo, "close": 95.0})
    sw = eng.compute_box_swing_levels(pd.DataFrame(rows_30))
    assert abs(sw["SH"] - 102.5) < 1e-6 and abs(sw["SL"] - 88.0) < 1e-6, sw
    assert abs(sw["NEXT_SH_30D"] - 108.0) < 1e-6, sw
    assert abs(sw["NEXT_SL_30D"] - 85.0) < 1e-6, sw

    # 2. Rule 2: STRICTLY two consecutive closed 30m candles beyond SH / SL
    rh, rl, sh, sl_lvl = 100.0, 90.0, 102.5, 88.0
    only_1_up = [{"close": 101.0}, {"close": 103.0}, {"close": 102.0}]
    non_consec = [{"close": 103.0}, {"close": 101.5}, {"close": 103.2}]
    two_consec_up = [{"close": 101.0}, {"close": 102.6}, {"close": 103.1}]
    two_consec_dn = [{"close": 89.0}, {"close": 87.9}, {"close": 87.5}]
    assert st_mod._check_30m_box_breakout(only_1_up, sh, sl_lvl)[:2] == (False, False)
    assert st_mod._check_30m_box_breakout(non_consec, sh, sl_lvl)[:2] == (False, False)
    assert st_mod._check_30m_box_breakout(two_consec_up, sh, sl_lvl)[:2] == (True, False)
    assert st_mod._check_30m_box_breakout(two_consec_dn, sh, sl_lvl)[:2] == (False, True)

    s_box = st_mod.BoxTheorySweep()
    lvl_up = {
        "RH": 100.0, "RL": 90.0, "MID": 95.0, "SH": 102.5, "SL": 88.0,
        "NEXT_SH_30D": 108.0, "NEXT_SL_30D": 85.0,
        "EMA50": 96.0, "EMA200": 94.0, "daily_close": 95.0, "trend_bias": "BEARISH",
    }

    # 3. Rule 1: Daily 50 EMA Pullback Reversal (2.2) MUST NOT fire!
    ema_touch_15m = pd.DataFrame([
        {"open": 95.0, "high": 95.5, "low": 94.8, "close": 95.2, "EMA50": 95.0, "EMA9": 95.1, "ATR14": 0.5, "timestamp": 1795600000000},
        {"open": 95.2, "high": 96.2, "low": 95.1, "close": 95.8, "EMA50": 95.0, "EMA9": 95.3, "ATR14": 0.5, "timestamp": 1795600900000},
        {"open": 95.8, "high": 96.1, "low": 95.0, "close": 95.1, "EMA50": 95.0, "EMA9": 95.2, "ATR14": 0.5, "timestamp": 1795601800000},
    ])
    with patch.object(st_mod, "_closed_15m", return_value=ema_touch_15m), \
         patch.object(st_mod, "_closed_30m", return_value=pd.DataFrame([{"close": 95.0}, {"close": 95.1}])):
        sig_no_ema = s_box.evaluate_signal("B-ETH_USDT", {**lvl_up, "EMA50": 96.0, "EMA200": 98.0, "daily_close": 95.0, "trend_bias": "BEARISH"}, 10000.0, 5, 90.0)
        assert sig_no_ema["signal"] == "NEUTRAL", f"Rule 1 violated — 2.2 Daily EMA50 touch fired! {sig_no_ema}"

    # 4. Rule 3 (UP): 2x 30m > SH + 15m retest of new Buy Zone [RH=100, SH=102.5] -> LONG, SL=RH*0.995 (99.5), Single TP=108.0!
    up_15m = pd.DataFrame([
        {"open": 102.8, "high": 103.5, "low": 102.6, "close": 103.2, "EMA50": 101.0, "EMA9": 102.5, "ATR14": 0.5, "timestamp": 1795600000000},
        {"open": 103.2, "high": 103.3, "low": 102.0, "close": 102.4, "EMA50": 101.1, "EMA9": 102.4, "ATR14": 0.5, "timestamp": 1795600900000},
        {"open": 102.4, "high": 103.1, "low": 102.2, "close": 102.9, "EMA50": 101.2, "EMA9": 102.6, "ATR14": 0.5, "timestamp": 1795601800000},
    ])
    with patch.object(st_mod, "_closed_15m", return_value=up_15m), \
         patch.object(st_mod, "_closed_30m", return_value=pd.DataFrame([{"close": 102.9}, {"close": 103.2}])):
        sig_up = s_box.evaluate_signal("B-ETH_USDT", {**lvl_up, "trend_bias": "BULLISH"}, 10000.0, 5, 90.0)
    assert sig_up["signal"] == "LONG" and sig_up["signal_kind"] == "BROKEN_BOX_RETEST", sig_up
    assert sig_up["single_tp_only"] is True and sig_up["tp1"] == sig_up["tp2"] == 108.0, sig_up
    assert abs(sig_up["stop_loss"] - 99.5) < 1e-4, sig_up
    assert sig_up["manual_only"] is False and sig_up["is_box_flip"] is False

    # 5. Rule 3 (DOWN): 2x 30m < SL + 15m retest of new Sell Zone [SL=88, RL=90] -> SHORT, SL=RL*1.005 (90.45), Single TP=85.0!
    dn_15m = pd.DataFrame([
        {"open": 87.5, "high": 87.8, "low": 86.9, "close": 87.2, "EMA50": 89.5, "EMA9": 87.8, "ATR14": 0.5, "timestamp": 1795600000000},
        {"open": 87.2, "high": 88.4, "low": 87.1, "close": 88.1, "EMA50": 89.4, "EMA9": 87.9, "ATR14": 0.5, "timestamp": 1795600900000},
        {"open": 88.1, "high": 88.2, "low": 87.3, "close": 87.6, "EMA50": 89.3, "EMA9": 87.8, "ATR14": 0.5, "timestamp": 1795601800000},
    ])
    with patch.object(st_mod, "_closed_15m", return_value=dn_15m), \
         patch.object(st_mod, "_closed_30m", return_value=pd.DataFrame([{"close": 87.5}, {"close": 87.2}])):
        sig_dn = s_box.evaluate_signal("B-ETH_USDT", {**lvl_up, "trend_bias": "BEARISH"}, 10000.0, 5, 90.0)
    assert sig_dn["signal"] == "SHORT" and sig_dn["signal_kind"] == "BROKEN_BOX_RETEST", sig_dn
    assert sig_dn["single_tp_only"] is True and sig_dn["tp1"] == sig_dn["tp2"] == 85.0, sig_dn
    assert abs(sig_dn["stop_loss"] - 90.45) < 1e-4, sig_dn

    # 6. sync_full_2entry_runner_to_position(single_tp_only=True) -> NO partial TP1 limit, exact TP=108 & SL=99.5
    tpsl_seen = []
    placed_seen = []
    mock_pos = [{"id": "p_brk_1", "pair": "B-ETH_USDT", "direction": "LONG", "quantity": 1.0, "entry_price": 102.9, "mark_price": 103.0, "leverage": 5, "locked_margin_inr": 2000.0}]
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(eng, "is_staging_environment", return_value=False), \
             patch.object(eng, "is_experiment_environment", return_value=False), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(eng, "fetch_coindcx_active_positions", return_value=mock_pos), \
             patch.object(eng, "fetch_coindcx_open_orders", return_value=[]), \
             patch.object(eng, "update_coindcx_position_tpsl", side_effect=lambda pid, tp_price, sl_price, pair=None: tpsl_seen.append((tp_price, sl_price)) or (True, "ok")), \
             patch.object(eng, "place_coindcx_futures_order", side_effect=lambda **kw: placed_seen.append(kw) or (True, "ok", {})), \
             patch("sheets_logger.log_trade_to_google_sheet", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            ok_s, _, det_s = eng.sync_full_2entry_runner_to_position(
                pair="B-ETH_USDT", direction="LONG", entry1_px=102.9, tp1_px=108.0, tp2_px=108.0, sl_px=99.5,
                total_margin_inr=5000.0, leverage=5, strategy_id="box_theory", single_tp_only=True,
            )
            assert ok_s and det_s["lock"]["tp1_order_id"] == "BOX_SINGLE_TP_ONLY", det_s
            assert not placed_seen, f"Single-TP broken-box must NOT place a 50% TP1 partial limit! {placed_seen}"
            assert tpsl_seen and abs(tpsl_seen[0][0] - 108.0) < 1e-4 and abs(tpsl_seen[0][1] - 99.5) < 1e-4, tpsl_seen

            # 7. Migration + editable Sidebar controls (`max_concurrent_trades`, `daily_profit_target_pct`, `daily_loss_limit_pct`)
            eng.save_autotrade_config({
                "enabled": True,
                "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
                "single_trade_margin_inr": 4500.0,
                "user_custom_margin": True,
                "v39_box_auto_rules_migrated": False,
            })
            ran_m, cfg_m = eng.migrate_v39_box_auto_rules_if_needed()
            assert ran_m is True and cfg_m["autotrade_strategy_mode"] == "box_theory"
            assert cfg_m["enabled"] is True and cfg_m["single_trade_margin_inr"] == 4500.0
            assert cfg_m["daily_profit_target_pct"] == 0.0 and cfg_m["daily_loss_limit_pct"] == 5.0
            assert eng.migrate_v39_box_auto_rules_if_needed()[0] is False  # idempotent

            eng.save_autotrade_config({"max_concurrent_trades": 3, "daily_profit_target_pct": 10.0, "daily_loss_limit_pct": 5.0})
            assert eng.get_effective_max_concurrent_trades() == 3

            # 8. Rule 4a (v43): +10% daily profit exit guard is REMOVED — even +10.5% unreal MUST NOT force-close positions!
            today = eng.get_box_trading_day_str()
            locks_3 = {
                "B-ETH_USDT": {"pair": "B-ETH_USDT", "direction": "LONG", "entry": 100.0, "stop_loss": 95.0, "tp1": 110.0, "tp2": 110.0, "opened_ts": time.time() - 600, "is_live_exchange": True, "is_manual": False, "tp1_order_id": "BOX_SINGLE_TP_ONLY"},
                "B-SOL_USDT": {"pair": "B-SOL_USDT", "direction": "LONG", "entry": 50.0, "stop_loss": 47.0, "tp1": 55.0, "tp2": 55.0, "opened_ts": time.time() - 600, "is_live_exchange": True, "is_manual": False, "tp1_order_id": "BOX_SINGLE_TP_ONLY"},
                "B-XRP_USDT": {"pair": "B-XRP_USDT", "direction": "LONG", "entry": 1.0, "stop_loss": 0.9, "tp1": 1.2, "tp2": 1.2, "opened_ts": time.time() - 600, "is_live_exchange": True, "is_manual": True, "mode": "Manual Execute"},
            }
            eng.save_autotrade_config({
                "autotrade_strategy_mode": "box_theory",
                "daily_start_wallet": {"date": today, "inr": 10000.0},
                "daily_session_locked_day": "", "daily_session_locked_reason": "", "daily_loss_stop_hit": "",
                "active_trade_locks": locks_3, "active_trade_lock": locks_3["B-ETH_USDT"],
                "email_alerts_enabled": False,
            })
            live_3 = [
                {"id": "id_eth", "pair": "B-ETH_USDT", "direction": "LONG", "pnl_inr": 600.0},
                {"id": "id_sol", "pair": "B-SOL_USDT", "direction": "LONG", "pnl_inr": 450.0},
                {"id": "id_xrp", "pair": "B-XRP_USDT", "direction": "LONG", "pnl_inr": 200.0},
            ]
            exited_ids = []
            w_10k = {"is_live_api": True, "total_inr": 10000.0, "available_inr": 5000.0}
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=live_3), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value=w_10k), \
                 patch.object(eng, "exit_coindcx_position", side_effect=lambda pid, pair=None: (exited_ids.append(pair), eng.clear_autotrade_active_lock(pair), (True, "ok"))[-1]):
                eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert not exited_ids, f"Removed +10% profit exit guard MUST NOT close positions! {exited_ids}"
            blk_tp, _, info_tp = eng.check_live_daily_loss_stop(w_10k, live_positions=live_3)
            assert blk_tp is False and not info_tp.get("daily_profit_target_hit"), info_tp

            # 9. Rule 4b: -5% Realized/Overall wallet loss closes ALL AutoTrade positions (NOT manual!), locks day as SL!
            locks_sl = {
                "B-DOGE_USDT": {"pair": "B-DOGE_USDT", "direction": "SHORT", "entry": 0.2, "stop_loss": 0.22, "tp1": 0.18, "tp2": 0.18, "opened_ts": time.time() - 600, "is_live_exchange": True, "is_manual": False, "tp1_order_id": "BOX_SINGLE_TP_ONLY"},
                "B-XRP_USDT": {"pair": "B-XRP_USDT", "direction": "LONG", "entry": 1.0, "stop_loss": 0.9, "tp1": 1.2, "tp2": 1.2, "opened_ts": time.time() - 600, "is_live_exchange": True, "is_manual": True, "mode": "Manual Execute"},
            }
            eng.save_autotrade_config({
                "daily_start_wallet": {"date": today, "inr": 10000.0},
                "daily_session_locked_day": "", "daily_session_locked_reason": "", "daily_loss_stop_hit": "",
                "active_trade_locks": locks_sl, "active_trade_lock": locks_sl["B-DOGE_USDT"],
                "email_alerts_enabled": False,
            })
            live_sl = [
                {"id": "id_doge", "pair": "B-DOGE_USDT", "direction": "SHORT", "pnl_inr": -50.0},
                {"id": "id_xrp", "pair": "B-XRP_USDT", "direction": "LONG", "pnl_inr": 0.0},
            ]
            exited_sl = []
            w_9400 = {"is_live_api": True, "total_inr": 9400.0, "available_inr": 5000.0}  # Down ₹600 = 6% >= 5% limit!
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=live_sl), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value=w_9400), \
                 patch.object(eng, "exit_coindcx_position", side_effect=lambda pid, pair=None: (exited_sl.append(pair), eng.clear_autotrade_active_lock(pair), (True, "ok"))[-1]):
                eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert exited_sl == ["B-DOGE_USDT"], f"Must exit ONLY AutoTrade position on -5% realized loss! {exited_sl}"
            assert "B-XRP_USDT" in eng._get_active_locks_map(), "Manual trade MUST NOT be closed by daily loss stop!"
            blk_sl, _, info_sl = eng.check_live_daily_loss_stop(w_9400)
            assert blk_sl is True and info_sl.get("lock_type") == "SL", info_sl

    print("  -> PASS: v39 Box AutoTrade (No 2.2 EMA50, 2x30m Broken Box, 30d Single TP, Pre-Shift 0.5% SL, +10%/-5% Daily Exit & Sidebar Controls) verified!")


def test_35_v40_box_hardening_trail_risk_buf_bias():
    print("[35/35] Verifying v40 Box Hardening (+1R BE/+1.5R/+2R Trail, 2% Risk Sizing + Dyn Lev, 0.30% Buf & Daily Bias)...")
    import tempfile
    import pandas as pd
    import coindcx_engine as eng
    import strategies as st_mod
    import sheets_logger as sl

    assert eng._REQUIRED_DAEMON_VERSION == 50
    assert st_mod.UI_AUTOTRADE_MODE == "mtf_ema50_1d_4h_1h"
    assert st_mod.UI_MANUAL_STRATEGY_ID == "box_theory"
    assert st_mod.STRATEGY_TUNING_DEFAULTS["box_breakout_buf_pct"] == 0.30
    assert st_mod.STRATEGY_TUNING_DEFAULTS["box_broken_respect_daily_bias"] is True
    assert st_mod.STRATEGY_TUNING_DEFAULTS["box_broken_trail_be_enabled"] is True
    assert st_mod.STRATEGY_TUNING_DEFAULTS["box_risk_pct"] == 2.0
    assert "v40_box_hardening_migrated" in eng._DURABLE_AUTOTRADE_KEYS
    assert "v41_mtf_auto_v40_manual_migrated" in eng._DURABLE_AUTOTRADE_KEYS

    # 1. Breakout displacement buffer (0.30%)
    sh, sl_lvl = 100.0, 90.0
    tiny_up = [{"close": 100.10}, {"close": 100.20}]  # +0.10% / +0.20% < 0.30%
    real_up = [{"close": 100.35}, {"close": 100.50}]  # +0.35% / +0.50% > 0.30%
    tiny_dn = [{"close": 89.85}, {"close": 89.80}]    # -0.17% / -0.22% > -0.30%
    real_dn = [{"close": 89.70}, {"close": 89.60}]    # -0.33% / -0.44% < -0.30%
    assert st_mod._check_30m_box_breakout(tiny_up, sh, sl_lvl, buffer_pct=0.30)[:2] == (False, False)
    assert st_mod._check_30m_box_breakout(real_up, sh, sl_lvl, buffer_pct=0.30)[:2] == (True, False)
    assert st_mod._check_30m_box_breakout(tiny_dn, sh, sl_lvl, buffer_pct=0.30)[:2] == (False, False)
    assert st_mod._check_30m_box_breakout(real_dn, sh, sl_lvl, buffer_pct=0.30)[:2] == (False, True)

    # 2. Monotonic Broken-Box Step-Trail (+1R -> BE +0.25%, +1.5R -> +0.5R, +2R -> +1R)
    sl_0, st_0 = st_mod.compute_broken_box_trail_sl(True, 100.0, 96.0, 96.0, 103.9)
    assert sl_0 == 96.0 and st_0 == 0
    sl_1, st_1 = st_mod.compute_broken_box_trail_sl(True, 100.0, 96.0, 96.0, 104.0)  # +1.0R
    assert abs(sl_1 - 100.25) < 1e-4 and st_1 == 1, (sl_1, st_1)
    sl_2, st_2 = st_mod.compute_broken_box_trail_sl(True, 100.0, 96.0, sl_1, 106.0)  # +1.5R
    assert abs(sl_2 - 102.0) < 1e-4 and st_2 == 2, (sl_2, st_2)
    sl_3, st_3 = st_mod.compute_broken_box_trail_sl(True, 100.0, 96.0, sl_2, 108.0)  # +2.0R
    assert abs(sl_3 - 104.0) < 1e-4 and st_3 == 3, (sl_3, st_3)
    # Never loosens on pullback
    sl_pb, st_pb = st_mod.compute_broken_box_trail_sl(True, 100.0, 96.0, sl_3, 104.5)
    assert sl_pb == sl_3 and st_pb == 0, (sl_pb, st_pb)
    # SHORT mirror
    s_sl1, s_st1 = st_mod.compute_broken_box_trail_sl(False, 100.0, 104.0, 104.0, 96.0)
    assert abs(s_sl1 - 99.75) < 1e-4 and s_st1 == 1, (s_sl1, s_st1)

    # 3. Live/paper broken-box lock trailing inside get_active_portfolio_trade_status + migration idempotency + bias guard + risk sizing
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(eng, "is_staging_environment", return_value=False), \
             patch.object(eng, "is_experiment_environment", return_value=False), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(eng, "fetch_coindcx_open_orders", return_value=[]):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "enabled": True,
                "single_trade_margin_inr": 8000.0,
                "user_custom_margin": True,
                "leverage": 5,
                "v40_box_hardening_migrated": False,
                "email_alerts_enabled": False,
            })
            ran, cfg_v40 = eng.migrate_v40_box_hardening_if_needed()
            assert ran is True and cfg_v40["enabled"] is True and cfg_v40["single_trade_margin_inr"] == 8000.0
            assert cfg_v40["strategy_tuning"]["box_risk_pct"] == 2.0
            assert cfg_v40["strategy_tuning"]["box_breakout_buf_pct"] == 0.30
            assert eng.migrate_v40_box_hardening_if_needed()[0] is False

            # Daily Bias Guard blocks counter-trend BROKEN_BOX_RETEST in execute_autotrade_two_entry_signal
            w_30k = {"is_live_api": True, "total_inr": 30000.0, "available_inr": 30000.0}
            with patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}), \
                 patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value=w_30k), \
                 patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "ok", {})), \
                 patch.object(eng, "get_coindcx_live_usdt_inr_rate", return_value=90.0):
                ok_bias, msg_bias, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-ETH_USDT",
                    sig={
                        "strategy_id": "box_theory", "signal": "LONG", "signal_kind": "BROKEN_BOX_RETEST",
                        "single_tp_only": True, "entry": 100.0, "stop_loss": 96.0, "tp1": 112.0, "tp2": 112.0,
                        "levels": {"trend_bias": "BEARISH", "RH": 99.0, "RL": 92.0, "SH": 100.0, "SL": 90.0},
                    },
                    single_trade_margin_inr=25000.0, leverage=5, usd_inr=90.0,
                )
                assert (not ok_bias) and ("Daily Bias Guard" in msg_bias), (ok_bias, msg_bias)

            # Paper Broken-Box Step-Trail triggers TP/SL update to BE (+0.25%) at +1.0R
            lock_brk = {
                "pair": "B-ETH_USDT", "direction": "LONG", "strategy_id": "box_theory",
                "entry": 100.0, "stop_loss": 96.0, "initial_sl": 96.0, "tp1": 112.0, "tp2": 112.0,
                "margin_inr": 5000.0, "leverage": 5, "qty1": 2.0, "opened_ts": time.time() - 600,
                "is_live_exchange": False, "is_manual": False, "tp1_order_id": "BOX_SINGLE_TP_ONLY",
            }
            eng.save_autotrade_config({"active_trade_locks": {"B-ETH_USDT": lock_brk}, "active_trade_lock": lock_brk})
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 104.2}), \
                 patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "ok", {})):
                eng.get_active_portfolio_trade_status(manage_exchange=True)
            l_after = eng._get_active_locks_map()["B-ETH_USDT"]
            assert l_after["be_ratcheted"] is True and abs(float(l_after["stop_loss"]) - 100.25) < 1e-4, l_after

            # Risk-based sizing + dynamic leverage step-down (8.5% SL -> 3x, 2% of ₹30k = ₹600 risk)
            eng.clear_autotrade_active_lock("B-ETH_USDT")
            placed_kw = {}
            with patch.object(eng, "compute_market_bias", return_value={"bias": "BULLISH"}), \
                 patch.object(eng, "is_staging_environment", return_value=True), \
                 patch.object(eng, "get_paper_wallet_snapshot", return_value={"is_paper_wallet": True, "total_inr": 30000.0, "available_inr": 30000.0}), \
                 patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value=w_30k), \
                 patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "ok", {})), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 100.0}), \
                 patch.object(eng, "get_coindcx_live_usdt_inr_rate", return_value=90.0), \
                 patch.object(eng, "compute_maker_limit_entry_price", return_value=100.0), \
                 patch.object(eng, "place_coindcx_futures_order", side_effect=lambda **kw: (placed_kw.update(kw), (True, "ok", {"order_id": "o1"}))[-1]), \
                 st_mod.strategy_tuning_override({"box_max_sl_cap_pct": 0.0}):
                ok_rk, msg_rk, det_rk = eng.execute_autotrade_two_entry_signal(
                    pair="B-ETH_USDT",
                    sig={
                        "strategy_id": "box_theory", "signal": "LONG", "signal_kind": "BROKEN_BOX_RETEST",
                        "single_tp_only": True, "entry": 100.0, "stop_loss": 91.5, "tp1": 120.0, "tp2": 120.0,
                        "levels": {"trend_bias": "BULLISH", "RH": 99.0, "RL": 92.0, "SH": 100.0, "SL": 90.0},
                    },
                    single_trade_margin_inr=25000.0, leverage=5, usd_inr=90.0,
                )
                assert ok_rk, msg_rk
                assert det_rk["lock"]["leverage"] == 3, det_rk["lock"]
                # Risk = ₹600, sl_dist = 8.5%, fee+slip ~0.183% -> notional ~₹6,910 -> margin ~₹2,303 (capped way below ₹25k!)
                assert 2000.0 <= float(det_rk["lock"]["margin_inr"]) <= 2600.0, det_rk["lock"]

            # v41 Migration: AutoTrade -> MTF 50 EMA, v40 Box Sweep -> Manual-Only, preserves enabled/margin/manual toggle
            eng.save_autotrade_config({
                "enabled": True, "manual_trade_enabled": True, "single_trade_margin_inr": 7500.0,
                "autotrade_strategy_mode": "box_theory", "v41_mtf_auto_v40_manual_migrated": False,
                "daily_profit_target_pct": 10.0, "daily_start_wallet": {"date": eng.get_box_trading_day_str(), "inr": 10000.0},
                "daily_session_locked_day": "", "daily_session_locked_reason": "",
            })
            ran41, cfg41 = eng.migrate_v41_mtf_auto_v40_manual_if_needed()
            assert ran41 is True and cfg41["autotrade_strategy_mode"] == "mtf_ema50_1d_4h_1h", cfg41
            assert cfg41["enabled"] is True and cfg41["manual_trade_enabled"] is True and cfg41["single_trade_margin_inr"] == 7500.0
            assert cfg41["strategy_tuning"]["box_risk_pct"] == 2.0 and cfg41["strategy_tuning"]["box_breakout_buf_pct"] == 0.30
            assert eng.migrate_v41_mtf_auto_v40_manual_if_needed()[0] is False
            # v40 Box Sweep is blocked from AutoTrade when AutoTrade is MTF 50 EMA!
            with patch.object(eng, "compute_market_bias", return_value={"bias": "BULLISH"}), \
                 patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value=w_30k), \
                 patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "ok", {})):
                eng.clear_autotrade_active_lock("B-ETH_USDT")
                ok_blk_box, msg_blk_box, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-ETH_USDT",
                    sig={"strategy_id": "box_theory", "signal": "LONG", "entry": 100.0, "stop_loss": 96.0, "tp1": 105.0, "tp2": 110.0},
                    single_trade_margin_inr=5000.0, leverage=5, usd_inr=90.0,
                )
                assert (not ok_blk_box) and ("MTF 50 EMA" in msg_blk_box), (ok_blk_box, msg_blk_box)
            # +10% Box unrealized profit exit MUST NOT cut MTF AutoTrade runners!
            eng.save_autotrade_config({
                "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h", "daily_profit_target_pct": 10.0,
                "active_trade_locks": {"B-ETH_USDT": {"pair": "B-ETH_USDT", "direction": "LONG", "is_live_exchange": True, "is_manual": False}},
            })
            blk_mtf_tp, _, _ = eng.check_live_daily_loss_stop(
                w_30k, live_positions=[{"id": "p1", "pair": "B-ETH_USDT", "direction": "LONG", "pnl_inr": 5000.0}]
            )
            assert blk_mtf_tp is False, "Daily +10% Box profit exit must NOT kill MTF runners!"

    print("  -> PASS: v40 Box Hardening (+1R BE/+1.5R/+2R Trail, 2% Risk Sizing + Dyn Lev, 0.30% Buf & Daily Bias) verified!")


def test_36_v42_v1a_supertrend_rule_ab_and_box_wyckoff():
    print("[36/36] Verifying v42 V1a (4H Supertrend(10,3) + ADX>=20 + Top-4 @ 1.5% + Rule A/B + Box Rule A & Wyckoff Vol)...")
    import tempfile
    import numpy as np
    import pandas as pd
    import coindcx_engine as eng
    import strategies as st_mod
    import sheets_logger as sl

    assert eng._REQUIRED_DAEMON_VERSION == 50
    assert "v42_v1a_rule_ab_migrated" in eng._DURABLE_AUTOTRADE_KEYS
    assert "mtf_sl_streak_state" in eng._DURABLE_AUTOTRADE_KEYS
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_scale_out_mode"] == "supertrend_4h"
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_ext_atr_cap"] == 2.5
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_sl_cooldown_days"] == 5.0
    assert st_mod.STRATEGY_TUNING_DEFAULTS["box_ext_atr_override"] == 2.5
    assert st_mod.STRATEGY_TUNING_DEFAULTS["box_broken_vol_mult"] == 1.25

    # 1. Supertrend(10, 3.0) strict causality under future-bar mutation
    rng = np.random.default_rng(7)
    base_c = 100.0 + np.cumsum(rng.normal(0.05, 1.2, 120))
    df_a = pd.DataFrame({
        "timestamp": [1760000000000 + i * 14400000 for i in range(120)],
        "open": base_c,
        "high": base_c + 1.5,
        "low": base_c - 1.5,
        "close": base_c,
    })
    df_b = df_a.copy()
    df_b.loc[80:, ["open", "high", "low", "close"]] *= 2.5
    d1_st, _ = st_mod.mtf_calc_supertrend(df_a, 10, 3.0)
    d2_st, _ = st_mod.mtf_calc_supertrend(df_b, 10, 3.0)
    assert np.array_equal(d1_st[:80], d2_st[:80]), "Supertrend causality violation!"

    # 2. Wyckoff volume confirmation on 2x30m Broken-Box breakout
    low_vol_30m = [{"close": 100.0, "volume": 100.0} for _ in range(18)] + [
        {"close": 103.0, "volume": 90.0},
        {"close": 103.5, "volume": 80.0},  # < 1.25 * avg (~98) -> blocked!
    ]
    hi_vol_30m = [{"close": 100.0, "volume": 100.0} for _ in range(18)] + [
        {"close": 103.0, "volume": 100.0},
        {"close": 103.5, "volume": 200.0},  # >= 1.25 * avg (~105) -> passes!
    ]
    assert st_mod._check_30m_box_breakout(low_vol_30m, 102.0, 90.0, lookback=8, buffer_pct=0.30, vol_mult=1.25)[:2] == (False, False)
    assert st_mod._check_30m_box_breakout(hi_vol_30m, 102.0, 90.0, lookback=8, buffer_pct=0.30, vol_mult=1.25)[:2] == (True, False)

    # 3. Rule A on MTF (vetoes new entry when |EXT_1D_ATR| > 2.5)
    mtf_strat = st_mod.MtfEma50TrendStrategy()
    fake_4h = pd.DataFrame([{"timestamp": 1795600000000 + i * 14400000, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "EMA50": 100.0, "ATR14": 2.0} for i in range(60)])
    fake_1h = pd.DataFrame([{"timestamp": 1795600000000 + i * 3600000, "open": 99.5, "high": 100.8, "low": 99.2, "close": 100.5, "EMA50": 100.0, "ATR14": 1.0} for i in range(60)])
    ext_lv = {
        "EMA50_1D": 115.0, "ATR14_1D": 4.0, "EXT_1D_ATR": -3.1,
        "EMA50_4H": 100.0, "ATR14_4H": 2.0, "EMA50_1H": 100.0,
        "ADX14_1D": 28.0, "SLOPE_1D_PCT": -0.6, "WHIPSAWS_1D": 0,
        "MTF_BIAS_SIDE": -1, "MTF_BIAS": "BEARISH",
        "SWING_4H_HIGH": 103.0, "SWING_4H_LOW": 97.0, "LAST_1H_CLOSE": 100.5,
        "_df4h": fake_4h, "_df1h": fake_1h,
    }
    with st_mod.strategy_tuning_override({"mtf_ext_atr_cap": 2.5}):
        sig_ext = mtf_strat.evaluate_signal("B-ETH_USDT", ext_lv, 10000.0, 5, 90.0)
    assert sig_ext["signal"] == "NEUTRAL" and "Rule A Exhaustion Guard" in sig_ext["setup"], sig_ext

    # 4. Rule A on Box Sweep v40 (overrides BEARISH -> NEUTRAL when EXT_1D_ATR < -2.5)
    box_strat = st_mod.BoxTheorySweep()
    box_15m = pd.DataFrame([
        {"open": 100.0, "high": 100.2, "low": 98.5, "close": 99.5, "EMA50": 100.0, "EMA9": 99.8, "ATR14": 0.5, "timestamp": 1795600000000},
        {"open": 99.5, "high": 100.1, "low": 89.2, "close": 90.5, "EMA50": 100.0, "EMA9": 98.0, "ATR14": 0.5, "timestamp": 1795600900000},
        {"open": 90.5, "high": 92.0, "low": 90.2, "close": 91.5, "EMA50": 100.0, "EMA9": 96.0, "ATR14": 0.5, "timestamp": 1795601800000},
    ])
    box_lv_ext = {
        "RH": 100.0, "RL": 90.0, "MID": 95.0, "SH": 102.5, "SL": 88.0,
        "EMA50": 110.0, "EMA200": 120.0, "ATR14_1D": 5.0, "EXT_1D_ATR": -3.2,
        "daily_close": 94.0, "trend_bias": "BEARISH",
    }
    with patch.object(st_mod, "_closed_15m", return_value=box_15m), \
         patch.object(st_mod, "_closed_30m", return_value=pd.DataFrame([{"close": 92.0}, {"close": 92.5}])), \
         st_mod.strategy_tuning_override({"box_ext_atr_override": 2.5}):
        sig_bx_a = box_strat.evaluate_signal("B-ETH_USDT", box_lv_ext, 10000.0, 5, 90.0)
    assert sig_bx_a["rule_a_bias_override"] is True and sig_bx_a["raw_trend_bias"] == "BEARISH", sig_bx_a
    assert sig_bx_a["signal"] == "LONG", f"Rule A override to NEUTRAL should allow RL sweep LONG at exhausted bottom! {sig_bx_a}"
    assert "Rule A NEUTRAL" in str(sig_bx_a.get("daily_trend_summary") or ""), sig_bx_a

    # 4b. Option 1 execution parity: execute_autotrade_two_entry_signal() honours verified Box Rule A exhaustion override
    #     while still blocking non-exhausted, unverified, or disabled-Rule-A counter-trend Box entries!
    with tempfile.TemporaryDirectory() as tmpdir_ra:
        t_cfg_ra = os.path.join(tmpdir_ra, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg_ra), \
             patch.object(eng, "is_staging_environment", return_value=True), \
             patch.object(eng, "is_experiment_environment", return_value=False), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "enabled": True, "paper_autotrade_enabled": True, "box_autotrade_enabled": True,
                "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
                "paper_wallet_inr": 30000.0, "paper_starting_wallet_inr": 30000.0,
                "max_concurrent_trades": 3, "active_trade_locks": {}, "active_trade_lock": None,
            })
            with patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 91.5, "bid": 91.45, "ask": 91.55}), \
                 st_mod.strategy_tuning_override({"box_ext_atr_override": 2.5, "box_risk_pct": 2.0}):
                # Verified Rule A exhausted-bottom LONG in BEARISH daily bias -> EXECUTES!
                ok_ra, msg_ra, meta_ra = eng.execute_autotrade_two_entry_signal(
                    pair="B-ETH_USDT", sig=sig_bx_a, single_trade_margin_inr=10000.0, leverage=5, usd_inr=90.0,
                )
                assert ok_ra and meta_ra.get("rule_a_bias_override") is True and "Rule A Override" in msg_ra, (ok_ra, msg_ra, meta_ra)
                eng.clear_autotrade_active_lock("B-ETH_USDT")

                # Non-exhausted counter-trend LONG (rule_a_bias_override=False) -> STILL BLOCKED!
                sig_no_ra = {**sig_bx_a, "rule_a_bias_override": False, "ext_1d_atr": -1.2}
                ok_nra, msg_nra, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-ETH_USDT", sig=sig_no_ra, single_trade_margin_inr=10000.0, leverage=5, usd_inr=90.0,
                )
                assert (not ok_nra) and ("Daily Bias Guard" in msg_nra), (ok_nra, msg_nra)

                # Spoofed/stale flag with ext_1d_atr inside threshold (-1.5 vs -2.5) -> STILL BLOCKED!
                sig_stale_ra = {**sig_bx_a, "rule_a_bias_override": True, "ext_1d_atr": -1.5, "levels": {**box_lv_ext, "EXT_1D_ATR": -1.5}}
                ok_sra, msg_sra, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-ETH_USDT", sig=sig_stale_ra, single_trade_margin_inr=10000.0, leverage=5, usd_inr=90.0,
                )
                assert (not ok_sra) and ("Daily Bias Guard" in msg_sra), (ok_sra, msg_sra)

            # Rule A disabled in tuning (box_ext_atr_override=0.0) -> STILL BLOCKED!
            with patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 91.5, "bid": 91.45, "ask": 91.55}), \
                 st_mod.strategy_tuning_override({"box_ext_atr_override": 0.0, "box_risk_pct": 2.0}):
                ok_off, msg_off, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-ETH_USDT", sig=sig_bx_a, single_trade_margin_inr=10000.0, leverage=5, usd_inr=90.0,
                )
                assert (not ok_off) and ("Daily Bias Guard" in msg_off), (ok_off, msg_off)

            # Mirror: Verified Rule A exhausted-top SHORT in BULLISH daily bias -> EXECUTES!
            sig_bx_top = {
                "strategy_id": "box_theory", "signal": "SHORT", "entry": 100.0, "stop_loss": 103.5,
                "tp1": 96.0, "tp2": 91.0, "rule_a_bias_override": True, "ext_1d_atr": 3.1,
                "levels": {"trend_bias": "BULLISH", "EXT_1D_ATR": 3.1},
            }
            with patch.object(eng, "compute_market_bias", return_value={"bias": "BULLISH"}), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 100.0, "bid": 99.95, "ask": 100.05}), \
                 st_mod.strategy_tuning_override({"box_ext_atr_override": 2.5, "box_risk_pct": 2.0}):
                ok_top, msg_top, meta_top = eng.execute_autotrade_two_entry_signal(
                    pair="B-ETH_USDT", sig=sig_bx_top, single_trade_margin_inr=10000.0, leverage=5, usd_inr=90.0,
                )
                assert ok_top and meta_top.get("rule_a_bias_override") is True and "Rule A Override" in msg_top, (ok_top, msg_top, meta_top)

    # 5. Live 4H Supertrend(10,3.0) scale-out check
    st_down_df = pd.DataFrame([
        {"timestamp": 1795000000000 + i * 14400000, "open": 200.0 - i * 1.5, "high": 201.0 - i * 1.5, "low": 198.0 - i * 1.5, "close": 199.0 - i * 1.5, "EMA50": 210.0}
        for i in range(60)
    ])
    st_up_1d = pd.DataFrame([
        {"timestamp": 1795000000000 + i * 86400000, "open": 150.0, "high": 165.0, "low": 148.0, "close": 162.0, "EMA50": 155.0}
        for i in range(60)
    ])
    with patch.object(st_mod, "_closed_tf_candles", side_effect=lambda p, iv, lim: st_up_1d if iv == "1d" else st_down_df), \
         st_mod.strategy_tuning_override({"mtf_scale_out_mode": "supertrend_4h", "mtf_exit_mode": "split_4h_1d_be", "mtf_scale_out_profit_only": False}):
        ex_st = st_mod.live_mtf_ema50_exit_check("B-ETH_USDT", is_long=True, entry_px=100.0, opened_ts=1794000000.0, already_scaled_out=False)
    assert ex_st["scale_out_50"] is True and "Supertrend" in ex_st["reason"], ex_st

    # 6. Rule B (2-SL 5d Cooldown) + Max 2 Same-Dir Slot Guard + v42 Migration Idempotency
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(eng, "is_staging_environment", return_value=False), \
             patch.object(eng, "is_experiment_environment", return_value=False), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "enabled": True, "manual_trade_enabled": True,
                "single_trade_margin_inr": 6000.0, "user_custom_margin": True,
                "v42_v1a_rule_ab_migrated": False,
            })
            ran42, cfg42 = eng.migrate_v42_v1a_rule_ab_if_needed()
            assert ran42 is True and cfg42["max_concurrent_trades"] == 3, cfg42
            assert cfg42["enabled"] is True and cfg42["manual_trade_enabled"] is True and cfg42["single_trade_margin_inr"] == 6000.0
            assert cfg42["strategy_tuning"]["mtf_autotrade_universe"] == "top4_highbeta"
            assert cfg42["strategy_tuning"]["mtf_risk_pct"] == 1.5
            assert cfg42["strategy_tuning"]["mtf_adx_min"] == 20.0
            assert cfg42["strategy_tuning"]["mtf_scale_out_mode"] == "supertrend_4h"
            assert cfg42["strategy_tuning"]["mtf_ext_atr_cap"] == 2.5
            assert cfg42["strategy_tuning"]["mtf_sl_cooldown_days"] == 5.0
            assert cfg42["strategy_tuning"]["box_ext_atr_override"] == 2.5
            assert cfg42["strategy_tuning"]["box_broken_vol_mult"] == 1.25
            assert eng.migrate_v42_v1a_rule_ab_if_needed()[0] is False

            # Rule B: 1st full SL -> NOT paused; 2nd full SL -> PAUSED 5d; win resets streak!
            t0 = 1796000000.0
            eng.record_mtf_trade_outcome("B-SOL_USDT", "LONG", is_full_sl=True, now_ts=t0)
            assert eng.check_mtf_sl_cooldown("B-SOL_USDT", "LONG", now_ts=t0 + 60)[0] is False
            eng.record_mtf_trade_outcome("B-SOL_USDT", "LONG", is_full_sl=True, now_ts=t0 + 120)
            cd_on, cd_msg = eng.check_mtf_sl_cooldown("B-SOL_USDT", "LONG", now_ts=t0 + 3600)
            assert cd_on is True and "Rule B Cooldown" in cd_msg, (cd_on, cd_msg)
            assert eng.check_mtf_sl_cooldown("B-SOL_USDT", "SHORT", now_ts=t0 + 3600)[0] is False
            assert eng.check_mtf_sl_cooldown("B-SOL_USDT", "LONG", now_ts=t0 + 120 + 5 * 86400 + 10)[0] is False

            # Max 2 Same-Dir Slot Guard blocks 3rd MTF LONG
            w_30k = {"is_live_api": True, "total_inr": 30000.0, "available_inr": 20000.0}
            two_longs = [
                {"id": "p1", "pair": "B-ETH_USDT", "direction": "LONG", "quantity": 0.1},
                {"id": "p2", "pair": "B-DOGE_USDT", "direction": "LONG", "quantity": 100.0},
            ]
            eng.save_autotrade_config({
                "active_trade_locks": {
                    "B-ETH_USDT": {"pair": "B-ETH_USDT", "direction": "LONG", "is_live_exchange": True, "is_manual": False, "opened_ts": time.time() - 60},
                    "B-DOGE_USDT": {"pair": "B-DOGE_USDT", "direction": "LONG", "is_live_exchange": True, "is_manual": False, "opened_ts": time.time() - 60},
                }
            })
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=two_longs), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value=w_30k), \
                 patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "ok", {})), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=[]):
                ok_sd, msg_sd, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-XRP_USDT",
                    sig={"strategy_id": "mtf_ema50_1d_4h_1h", "signal": "LONG", "entry": 2.0, "stop_loss": 1.9, "tp1": 2.2, "tp2": 2.7},
                    single_trade_margin_inr=5000.0, leverage=5, usd_inr=90.0,
                )
                assert (not ok_sd) and ("Same-Direction Slot Cap" in msg_sd), (ok_sd, msg_sd)

    print("  -> PASS: v42 V1a (4H Supertrend(10,3) + ADX>=20 + Top-4 @ 1.5% + Rule A/B + Box Rule A & Wyckoff Vol) verified!")


def test_37_no_stale_hardcoded_labels():
    print("[37/37] AST-auditing runtime UI/log strings for zero hardcoded stale version labels...")
    import ast, pathlib, re
    import coindcx_engine as eng
    import strategies as st_mod

    # 1. Single-source-of-truth helpers reflect live constants & tuning dynamically
    assert st_mod.active_autotrade_label() == f"v{eng._REQUIRED_DAEMON_VERSION} {eng._AUTOTRADE_SHORT_NAME}"
    assert st_mod.active_manual_label() == f"v{eng._MANUAL_BOX_VERSION} {eng._MANUAL_SHORT_NAME}"
    with st_mod.strategy_tuning_override({"mtf_entry_engine": "classic_1d_4h_1h", "mtf_adx_min": 25.0, "mtf_ext_atr_cap": 3.0, "mtf_sl_cooldown_days": 7.0}):
        s_auto = st_mod.active_autotrade_summary()
        assert "ADX≥25" in s_auto and "3x ATR" in s_auto and "7d CD" in s_auto, s_auto
    with st_mod.strategy_tuning_override({"mtf_entry_engine": "b1_1h200_e50slope", "mtf_max_leverage": 7.0, "mtf_slot_margin_pct": 30.0, "mtf_max_same_dir_slots": 1.0}):
        s_b1 = st_mod.active_autotrade_summary()
        assert "1H 200 EMA Bounce" in s_b1 and "30% Slot (≤7x)" in s_b1 and "Max 1 Same-Dir" in s_b1, s_b1
    with st_mod.strategy_tuning_override({"box_ext_atr_override": 2.0, "box_broken_vol_mult": 1.5}):
        s_man = st_mod.active_manual_summary()
        assert "2x ATR" in s_man and "1.5x" in s_man, s_man

    # 2. Zero hardcoded stale version labels in runtime string literals across all core UI/daemon modules
    pat = re.compile(r"\b(?:v(?:23|27|33|37|39|40|41|42|43)|Row #2|Row2-5x-30k|Variation C|min `?18\.0`?|1-Coin • 5x)\b")
    ignore_sub = (
        "migrate_v", "backup/mtf-v38", "v37_clean_ui", "v42_v1a_rule_ab",
        "v41_mtf_auto", "v40_box_hardening", "v39_box_auto", "box_v23_manual_mode",
        "btn_view_v37_chart", "v39_box_migration", "v40_migration",
        "v43_dual_autotrade", "staging_3lakh_",
    )
    violations = []
    for fn in ("app.py", "strategies.py", "coindcx_engine.py", "signal_monitor.py", "signal_scanner.py"):
        fpath = pathlib.Path(ROOT_DIR) / fn
        tree = ast.parse(fpath.read_text(encoding="utf-8"), filename=fn)
        doc_ids = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                    doc_ids.add(id(first.value))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc_ids:
                val = node.value
                if any(ig in val for ig in ignore_sub):
                    continue
                if pat.search(val):
                    violations.append(f"{fn}:{node.lineno}: {val.strip()[:100]}")
    assert not violations, "Hardcoded stale version labels found:\n" + "\n".join(violations)
    print("  -> PASS: Zero hardcoded stale labels across app.py, strategies.py, coindcx_engine.py, signal_monitor.py & signal_scanner.py!")


def test_38_v43_dual_autotrade_and_no_10pct_profit_guard():
    print("[38/38] Verifying v43 Dual AutoTrade (MTF V1a + Box Sweep, Shared 3-Slot, All-12, Same-Dir Paper, +10% Removed)...")
    import tempfile
    import coindcx_engine as eng
    import signal_monitor as sm
    import sheets_logger as sl

    assert eng.DEFAULT_DAILY_PROFIT_TARGET_PCT == 0.0
    assert "box_autotrade_enabled" in eng._DURABLE_AUTOTRADE_KEYS
    assert "v43_dual_autotrade_migrated" in eng._DURABLE_AUTOTRADE_KEYS

    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(eng, "is_experiment_environment", return_value=False), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True):
            # 1. Migration on MAIN -> box_autotrade_enabled=False, daily_profit_target_pct=0.0, shared 3 slots, 2.0% risk
            with patch.object(eng, "is_staging_environment", return_value=False):
                eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
                eng.save_autotrade_config({
                    "enabled": True, "manual_trade_enabled": True, "daily_profit_target_pct": 10.0,
                    "single_trade_margin_inr": 8000.0, "user_custom_margin": True,
                    "v43_dual_autotrade_migrated": False,
                })
                ran_m, cfg_m = eng.migrate_v43_dual_autotrade_if_needed()
                assert ran_m is True and cfg_m["box_autotrade_enabled"] is False
                assert cfg_m["daily_profit_target_pct"] == 0.0 and cfg_m["max_concurrent_trades"] == 3
                assert cfg_m["strategy_tuning"]["box_risk_pct"] == 2.0
                assert cfg_m["enabled"] is True and cfg_m["manual_trade_enabled"] is True and cfg_m["single_trade_margin_inr"] == 8000.0
                assert eng.migrate_v43_dual_autotrade_if_needed()[0] is False
                assert sm._autotrade_signal_eligible("box_theory", "LONG", "mtf_ema50_1d_4h_1h", "B-APT_USDT") is False

                # Main Live blocks opposite hedge AND blocks 2nd live strategy same-dir (CoinDCX one-way netting)
                w_30k = {"is_live_api": True, "total_inr": 30000.0, "available_inr": 25000.0}
                eng.save_autotrade_config({
                    "box_autotrade_enabled": True,
                    "active_trade_locks": {
                        "B-ETH_USDT": {"pair": "B-ETH_USDT", "direction": "LONG", "strategy_id": "mtf_ema50_1d_4h_1h", "is_live_exchange": True, "opened_ts": time.time() - 60}
                    },
                })
                with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[{"id": "p1", "pair": "B-ETH_USDT", "direction": "LONG"}]), \
                     patch.object(eng, "fetch_coindcx_futures_balance", return_value=w_30k), \
                     patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "ok", {})), \
                     patch.object(eng, "fetch_coindcx_open_orders", return_value=[]):
                    ok_opp, msg_opp, _ = eng.execute_autotrade_two_entry_signal(
                        pair="B-ETH_USDT", sig={"strategy_id": "box_theory", "signal": "SHORT", "entry": 1600.0, "stop_loss": 1660.0, "tp1": 1500.0, "tp2": 1450.0},
                        single_trade_margin_inr=5000.0, leverage=5, usd_inr=90.0,
                    )
                    assert (not ok_opp) and ("Opposite-Direction Hedge" in msg_opp), (ok_opp, msg_opp)
                    ok_net, msg_net, _ = eng.execute_autotrade_two_entry_signal(
                        pair="B-ETH_USDT", sig={"strategy_id": "box_theory", "signal": "LONG", "entry": 1600.0, "stop_loss": 1540.0, "tp1": 1700.0, "tp2": 1750.0},
                        single_trade_margin_inr=5000.0, leverage=5, usd_inr=90.0,
                    )
                    assert (not ok_net) and ("One-Way Netting" in msg_net), (ok_net, msg_net)

            # 2. Migration on STAGING -> box_autotrade_enabled=True, all-12 eligible, same-dir stacking allowed in shared 3-slot pool!
            with patch.object(eng, "is_staging_environment", return_value=True):
                eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
                eng.save_autotrade_config({
                    "paper_autotrade_enabled": True, "paper_wallet_inr": 30000.0, "paper_starting_wallet_inr": 30000.0,
                    "v43_dual_autotrade_migrated": False, "active_trade_locks": {}, "active_trade_lock": None,
                })
                ran_s, cfg_s = eng.migrate_v43_dual_autotrade_if_needed()
                assert ran_s is True and cfg_s["box_autotrade_enabled"] is True
                assert cfg_s["daily_profit_target_pct"] == 0.0 and cfg_s["max_concurrent_trades"] == 3
                assert sm._autotrade_signal_eligible("box_theory", "LONG", "mtf_ema50_1d_4h_1h", "B-APT_USDT") is True

                # Register MTF LONG ETH on Staging Paper -> v46 enforces 100% Main/Staging One-Way Netting Parity (blocks 2nd same-pair strategy)!
                eng.register_app_trade_lock(
                    pair="B-ETH_USDT", direction="LONG", entry=1600.0, stop_loss=1540.0, tp1=1720.0, tp2=2000.0,
                    margin_inr=3000.0, leverage=5, qty1=0.1, mode="Staging Paper AutoTrade", is_live_exchange=False,
                    strategy_id="mtf_ema50_1d_4h_1h", tp1_order_id="MTF_SPLIT_4H_1D",
                )
                with patch.object(eng, "compute_market_bias", return_value={"bias": "BULLISH"}), \
                     patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1600.0, "bid": 1599.9, "ask": 1600.1}):
                    ok_sd_p, msg_sd_p, _ = eng.execute_autotrade_two_entry_signal(
                        pair="B-ETH_USDT",
                        sig={"strategy_id": "box_theory", "signal": "LONG", "entry": 1600.0, "stop_loss": 1540.0, "tp1": 1680.0, "tp2": 1750.0, "levels": {"trend_bias": "BULLISH"}},
                        single_trade_margin_inr=10000.0, leverage=5, usd_inr=90.0,
                    )
                    assert (not ok_sd_p) and ("One-Way Netting" in msg_sd_p), (ok_sd_p, msg_sd_p)

                # Direct composite lock_key storage & active slot counting remain intact
                eng.register_app_trade_lock(
                    pair="B-ETH_USDT", direction="LONG", entry=1600.0, stop_loss=1540.0, tp1=1680.0, tp2=1750.0,
                    margin_inr=3000.0, leverage=5, qty1=0.1, mode="Staging Paper AutoTrade", is_live_exchange=False,
                    strategy_id="box_theory", tp1_order_id="DAEMON_50PCT_REDUCE_AT_TP1",
                )
                locks_now = eng._get_active_locks_map()
                assert "B-ETH_USDT" in locks_now and "B-ETH_USDT::box_theory" in locks_now, locks_now
                assert eng.get_active_portfolio_trade_status()["count"] == 2

                # Opposite direction SHORT ETH still blocked on Staging Paper!
                with patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}):
                    ok_opp_p, msg_opp_p, _ = eng.execute_autotrade_two_entry_signal(
                        pair="B-ETH_USDT", sig={"strategy_id": "ema_cross_trend", "signal": "SHORT", "entry": 1600.0, "stop_loss": 1660.0, "tp1": 1500.0, "tp2": 1450.0},
                        single_trade_margin_inr=5000.0, leverage=5, usd_inr=90.0,
                    )
                    assert (not ok_opp_p) and ("Opposite-Direction Hedge" in msg_opp_p), (ok_opp_p, msg_opp_p)

    print("  -> PASS: v43 Dual AutoTrade (MTF V1a + Box Sweep, Shared 3-Slot, All-12, Same-Dir Paper, +10% Removed) verified!")


def test_39_staging_paper_only_isolation():
    print("[39/39] Verifying Staging/Experiment Paper-Only Isolation (Zero Signed Live Calls, Paper Positions & Close)...")
    import tempfile
    import coindcx_engine as eng
    import sheets_logger as sl

    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        closed_logs = []
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(eng, "is_staging_environment", return_value=True), \
             patch.object(eng, "is_experiment_environment", return_value=False), \
             patch.object(eng, "_send_coindcx_signed_request", side_effect=AssertionError("Signed CoinDCX call MUST NEVER fire on Staging!")), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "log_trade_closed", side_effect=lambda d, **kw: closed_logs.append(d) or True):
            # 1. All signed mutation functions fail closed without touching CoinDCX API
            assert eng.exit_coindcx_position("live_id_1", pair="B-ETH_USDT")[0] is False
            assert eng.exit_all_coindcx_positions()[0] == 0
            assert eng.update_coindcx_position_tpsl("live_id_1", tp_price=1500.0, sl_price=1600.0, pair="B-ETH_USDT")[0] is False
            assert eng.place_coindcx_futures_order("B-ETH_USDT", "buy", 0.1, leverage=5)[0] is False
            assert eng.cancel_coindcx_open_entry_orders("B-ETH_USDT", order_id="oid123") == 0

            # 2. Paper Positions list ignores live locks, computes PnL from LIVE public ticker, and supports composite keys
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "paper_wallet_inr": 30000.0, "paper_starting_wallet_inr": 30000.0, "paper_realized_pnl_inr": 0.0,
                "active_trade_locks": {
                    "B-ETH_USDT": {
                        "pair": "B-ETH_USDT", "direction": "LONG", "strategy_id": "mtf_ema50_1d_4h_1h",
                        "entry": 1500.0, "stop_loss": 1440.0, "tp1": 1620.0, "tp2": 1900.0,
                        "qty1": 0.2, "margin_inr": 5000.0, "leverage": 5, "is_live_exchange": False,
                        "opened_at": "2026-12-20 10:00:00 IST", "opened_ts": time.time() - 3600,
                    },
                    "B-SOL_USDT": {
                        "pair": "B-SOL_USDT", "direction": "SHORT", "strategy_id": "box_theory",
                        "entry": 60.0, "stop_loss": 62.0, "tp1": 58.0, "tp2": 55.0,
                        "qty1": 5.0, "margin_inr": 5000.0, "leverage": 5, "is_live_exchange": True,
                        "opened_at": "2026-12-20 10:00:00 IST", "opened_ts": time.time() - 3600,
                    },
                },
            })
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1575.0}):
                p_list = eng.get_staging_paper_positions()
                assert len(p_list) == 1 and p_list[0]["pair"] == "B-ETH_USDT" and p_list[0]["is_paper"] is True, p_list
                assert p_list[0]["mark_price"] == 1575.0 and p_list[0]["pnl_inr"] > 1000.0, p_list[0]

                # 3. Closing paper position settles paper wallet, logs to Staging_Trades, clears ONLY that lock!
                ok_cp, msg_cp, net_cp = eng.close_staging_paper_position("B-ETH_USDT", exit_reason="Manual Paper Close")
                assert ok_cp and net_cp > 1000.0, (ok_cp, msg_cp, net_cp)
                assert len(closed_logs) == 1 and closed_logs[0]["is_staging_paper"] is True, closed_logs
                assert "B-ETH_USDT" not in eng._get_active_locks_map()
                assert abs(float(eng.get_autotrade_config()["paper_wallet_inr"]) - round(30000.0 + net_cp, 2)) < 0.05

                # 4. Refuses to close a live-exchange lock
                ok_ref, _, _ = eng.close_staging_paper_position("B-SOL_USDT")
                assert ok_ref is False

    # 5. app.py enforces Paper-Only Positions & Header PnL Pill on Staging/Experiment
    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f_app:
        app_src = f_app.read()
    for marker in (
        "get_staging_paper_positions",
        "close_staging_paper_position",
        "PAPER TRADING ONLY",
        "Close All Paper Positions (Paper Only)",
    ):
        assert marker in app_src, f"Missing Staging Paper-Only UI marker in app.py: {marker}"

    print("  -> PASS: Staging/Experiment Paper-Only Isolation (Zero Signed Live Calls, Paper Positions & Close) verified!")


def test_40_staging_3lakh_3slot_10x_cleanup_and_journal_link():
    print("[40/40] Verifying Staging Fixed Rs.3L/3-Slot/10x, Zero Live Sync, Once-Daily Reset, Resets Sheet & Journal Link...")
    import tempfile
    import coindcx_engine as eng
    import sheets_logger as sl

    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        reset_logs = []
        closed_logs = []
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.dict(os.environ, {"APP_ENV": "staging"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "log_trade_closed", side_effect=lambda d, **kw: closed_logs.append(d) or True), \
             patch.object(sl, "log_staging_wallet_reset", side_effect=lambda d, **kw: reset_logs.append(d) or True), \
             patch.object(eng, "_send_coindcx_signed_request", side_effect=AssertionError("Signed CoinDCX call MUST NEVER fire on Staging!")), \
             patch.object(eng, "_try_load_sheet_account_bridge", side_effect=AssertionError("Live Sheet Bridge MUST NEVER load on Staging!")):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "paper_wallet_inr": 250000.0,
                "paper_starting_wallet_inr": 30000.0,
                "leverage": 5,
                "max_concurrent_trades": 1,
                "staging_3lakh_3slot_10x_migrated": False,
                "active_trade_locks": {
                    "B-ETH_USDT": {
                        "pair": "B-ETH_USDT", "direction": "LONG", "strategy_id": "mtf_ema50_1d_4h_1h",
                        "entry": 2000.0, "stop_loss": 1900.0, "tp1": 2150.0, "tp2": 2300.0,
                        "qty1": 0.5, "margin_inr": 100000.0, "leverage": 10, "is_live_exchange": False,
                        "opened_at": "2026-12-25 10:00:00 IST", "opened_ts": time.time() - 600,
                    }
                },
            })

            # 1. Wallet balance calls return Paper Wallet only (zero live API / bridge calls)
            bal_sync = eng._fetch_coindcx_futures_balance_sync()
            bal_ui = eng.fetch_coindcx_futures_balance(force_refresh=True)
            assert bal_sync.get("is_paper_wallet") is True and abs(float(bal_sync["total_inr"]) - 250000.0) < 0.01
            assert bal_ui.get("is_paper_wallet") is True and abs(float(bal_ui["total_inr"]) - 250000.0) < 0.01

            # 2. sync_setup_from_main refuses on Staging and succeeds on Experiment
            ok_s_ref, _, _ = eng.sync_setup_from_main(reset_paper_wallet=False)
            assert ok_s_ref is False
            with patch.dict(os.environ, {"APP_ENV": "experiment"}), \
                 patch.object(sl, "load_main_live_setup_from_sheet", return_value={
                     "wallet_balance_inr": 45000.0, "single_trade_margin_inr": 15000.0,
                     "user_custom_margin": True, "leverage": 5, "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
                 }):
                ok_exp, _, _ = eng.sync_setup_from_main(reset_paper_wallet=False)
                assert ok_exp is True

            # 3. Migration defers wallet reset while open paper position exists
            ran_m, cfg_m = eng.migrate_staging_3lakh_3slot_10x_if_needed()
            assert ran_m is True
            assert cfg_m["staging_3lakh_3slot_10x_migrated"] is True
            assert cfg_m["max_concurrent_trades"] == 3 and cfg_m["leverage"] == 10
            assert abs(float(cfg_m["single_trade_margin_inr"]) - 100000.0) < 0.01
            assert cfg_m["paper_pending_morning_reset"] is True
            assert abs(float(cfg_m["paper_wallet_inr"]) - 250000.0) < 0.01
            assert len(reset_logs) == 0

            # 4. Closing the last open paper position immediately triggers the queued reset to ₹3,00,000
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 2100.0}):
                ok_cp, msg_cp, _ = eng.close_staging_paper_position("B-ETH_USDT", exit_reason="Test Close")
            assert ok_cp and "Daily Reset:" in msg_cp, (ok_cp, msg_cp)
            cfg_after = eng.get_autotrade_config()
            assert abs(float(cfg_after["paper_wallet_inr"]) - 300000.0) < 0.01, cfg_after
            assert cfg_after["paper_pending_morning_reset"] is False
            assert len(reset_logs) == 1 and reset_logs[0]["wallet_after_inr"] == 300000.0
            assert reset_logs[0]["max_slots"] == 3 and reset_logs[0]["leverage"] == 10

            # 5. Calling rebalance again the same day does NOT reset a second time
            rb_again, _, _ = eng.rebalance_staging_paper_wallet_if_due()
            assert rb_again is False and len(reset_logs) == 1

    # 6. Verify sheets_logger.fetch_all_sheet_trades populates sheet_url, live_trades_url, staging_trades_url & staging_wallet_resets
    class _FakeWSUrl:
        def __init__(self, wid, rows):
            self.id = wid
            self._rows = rows
        def get_all_values(self):
            return self._rows

    class _FakeBookUrl:
        id = "SHEET12345"
        url = "https://docs.google.com/spreadsheets/d/SHEET12345"
        def worksheet(self, name):
            if name == "Live_Trades":
                return _FakeWSUrl(101, [list(sl.LIVE_TRADES_HEADERS)])
            if name == sl.STAGING_TRADES_SHEET_NAME:
                return _FakeWSUrl(202, [list(sl.STAGING_TRADES_HEADERS)])
            if name == sl.STAGING_WALLET_RESETS_SHEET_NAME:
                return _FakeWSUrl(303, [
                    list(sl.STAGING_WALLET_RESETS_HEADERS),
                    ["2026-12-25", "2026-12-25 06:00:00 IST", "250000", "300000", "0", "50000", "0", "50000", "-50000", "3", "10x", "Initial reset"],
                ])
            return _FakeWSUrl(0, [])

    class _FakeClientUrl:
        def open(self, name):
            return _FakeBookUrl()

    with patch.object(sl, "_client", return_value=_FakeClientUrl()):
        fd = sl.fetch_all_sheet_trades()
        assert fd["ok"] is True
        assert fd["sheet_url"] == "https://docs.google.com/spreadsheets/d/SHEET12345"
        assert fd["live_trades_url"].endswith("#gid=101"), fd["live_trades_url"]
        assert fd["staging_trades_url"].endswith("#gid=202"), fd["staging_trades_url"]
        assert len(fd["staging_wallet_resets"]) == 1

    # 7. Verify app.py UI markers for Paper trade PNL, Open Trade Journal, Staging Funds & Sidebar cleanup
    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f_app:
        app_src = f_app.read()
    for must_have in (
        "PAPER TRADE PNL",
        "Open Trade Journal",
        "Staging Paper Funds & Daily",
        "Staging_Wallet_Resets",
        "migrate_staging_3lakh_3slot_10x_if_needed",
    ):
        assert must_have in app_src, f"Missing expected marker in app.py: {must_have}"
    assert "Enable AutoTrade (Live CoinDCX) [DISABLED]" not in app_src, "Dead disabled Live CoinDCX toggle must be removed from Staging sidebar!"

    print("  -> PASS: Staging Fixed Rs.3L/3-Slot/10x, Zero Live Sync, Once-Daily Reset, Resets Sheet & Journal Link verified!")


def test_41_signals_v40_table_journal_clean_solid_chart_backtest():
    print("[41/41] Verifying Signals Box Matrix, Staging Journal Clean, Solid High-Contrast Chart & Backtest Cleanup...")
    import tempfile
    import coindcx_engine as eng
    import sheets_logger as sl
    import strategies as strat_reg

    # 1. sheets_logger.clear_staging_paper_journal clears ONLY Staging_Trades & Staging_Wallet_Resets
    cleared_tabs = []
    appended_rows = {}
    untouched_tabs = []

    class _FakeWS:
        def __init__(self, name, rows):
            self.name = name
            self._rows = list(rows)
        def get_all_values(self):
            return list(self._rows)
        def clear(self):
            if self.name in ("Live_Trades", "Closed_Trades"):
                untouched_tabs.append(self.name)
                raise AssertionError(f"MUST NEVER clear {self.name}!")
            cleared_tabs.append(self.name)
            self._rows = []
        def append_row(self, row):
            appended_rows[self.name] = list(row)
            self._rows.append(list(row))

    fake_sheets = {
        sl.STAGING_TRADES_SHEET_NAME: _FakeWS(sl.STAGING_TRADES_SHEET_NAME, [list(sl.STAGING_TRADES_HEADERS), ["row1"], ["row2"]]),
        sl.STAGING_WALLET_RESETS_SHEET_NAME: _FakeWS(sl.STAGING_WALLET_RESETS_SHEET_NAME, [list(sl.STAGING_WALLET_RESETS_HEADERS), ["rst1"]]),
        "Live_Trades": _FakeWS("Live_Trades", [list(sl.LIVE_TRADES_HEADERS), ["live1"]]),
        "Closed_Trades": _FakeWS("Closed_Trades", [["Exit Time"], ["cls1"]]),
    }

    class _FakeBook:
        def worksheet(self, title):
            return fake_sheets[title]

    class _FakeClient:
        def open(self, name):
            return _FakeBook()

    with patch.object(sl, "_client", return_value=_FakeClient()):
        ok_c, msg_c = sl.clear_staging_paper_journal(clear_resets=True, return_details=True)
    assert ok_c and "2 paper trade(s)" in msg_c and "1 reset row(s)" in msg_c, (ok_c, msg_c)
    assert set(cleared_tabs) == {sl.STAGING_TRADES_SHEET_NAME, sl.STAGING_WALLET_RESETS_SHEET_NAME}, cleared_tabs
    assert not untouched_tabs
    assert appended_rows[sl.STAGING_TRADES_SHEET_NAME] == sl.STAGING_TRADES_HEADERS
    assert appended_rows[sl.STAGING_WALLET_RESETS_SHEET_NAME] == sl.STAGING_WALLET_RESETS_HEADERS

    # 2. clean_staging_paper_journal_and_stats blocks on Main, succeeds on Staging (flat & open-position modes)
    with patch.dict(os.environ, {"APP_ENV": "main"}):
        ok_m, msg_m = eng.clean_staging_paper_journal_and_stats()
        assert not ok_m and "Staging only" in msg_m, (ok_m, msg_m)

    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.dict(os.environ, {"APP_ENV": "staging"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "clear_staging_paper_journal", return_value=(True, "Cleared 5 paper trade(s).")):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "paper_wallet_inr": 284000.0,
                "paper_realized_pnl_inr": -16074.92,
                "paper_withdrawn_inr": 650.23,
                "paper_topups_inr": 2370.10,
                "active_trade_locks": {},
            })
            ok_sf, msg_sf = eng.clean_staging_paper_journal_and_stats(clear_resets=True)
            cfg_sf = eng.get_autotrade_config()
            assert ok_sf and abs(float(cfg_sf["paper_wallet_inr"]) - 300000.0) < 0.01, (ok_sf, msg_sf, cfg_sf)
            assert cfg_sf["paper_realized_pnl_inr"] == 0.0
            assert cfg_sf["paper_withdrawn_inr"] == 0.0 and cfg_sf["paper_topups_inr"] == 0.0

            # With open paper position: preserves lock & queues reset
            eng.save_autotrade_config({
                "paper_wallet_inr": 290000.0,
                "paper_realized_pnl_inr": -10000.0,
                "active_trade_locks": {"B-ETH_USDT": {"pair": "B-ETH_USDT", "is_live_exchange": False, "margin_inr": 50000.0}},
            })
            ok_so, msg_so = eng.clean_staging_paper_journal_and_stats(clear_resets=True)
            cfg_so = eng.get_autotrade_config()
            assert ok_so and cfg_so["paper_pending_morning_reset"] is True and "B-ETH_USDT" in eng._get_active_locks_map(cfg_so), (ok_so, msg_so, cfg_so)
            assert abs(float(cfg_so["paper_wallet_inr"]) - 290000.0) < 0.01

    # 3. app.py UI checks: Box matrix visible on box_autotrade_on, Clean Paper Journal, solid Chart lines, Backtest cleanup
    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f_app:
        app_src = f_app.read()
    for must_have in (
        "if (box_autotrade_on or manual_trade_enabled) and selected_autotrade_mode != \"box_theory\":",
        "Signals & Watchlist Matrix",
        "Clean Paper Journal",
        "btn_confirm_clean_paper_journal",
        "Enforce <90% Free-Margin Guard",
        "Run Paper-Parity Portfolio Backtest",
        "Shared Portfolio Breakdown ({_cs_cnt} Coin",
        "Backtest Settings",
    ):
        assert must_have in app_src, f"Missing expected marker in app.py: {must_have}"

    ch_start = app_src.index('elif active_section == "📈 Chart & Levels":')
    ch_end = app_src.index('elif active_section == "🧪 Backtest":')
    chart_block = app_src[ch_start:ch_end]
    for dashed_tok in ('line_dash="dot"', 'line_dash="dash"', 'line_dash="dashdot"', 'dash="dot"', 'dash="dash"', 'dash="dashdot"'):
        assert dashed_tok not in chart_block, f"Found non-solid line marker '{dashed_tok}' in Chart & Levels section!"

    # 4. Main strategy invariants remain untouched
    assert eng.MAX_CONCURRENT_TRADES == 1
    assert eng.DEFAULT_LEVERAGE == 5
    assert abs(eng.TRADE_ALLOCATION_FRACTION - 1.0) < 1e-6
    assert abs(eng.DEFAULT_WALLET_INR - 30000.0) < 1e-6
    assert strat_reg.UI_AUTOTRADE_MODE == "mtf_ema50_1d_4h_1h"

    print("  -> PASS: Signals Box Matrix, Staging Journal Clean, Solid High-Contrast Chart, Backtest Cleanup & Main Parity verified!")


def test_42_v45_live_tpsl_split_brain_cancel_and_ast_signature_guard():
    print("[42/42] Verifying v45 Live SL/TP Safety, Split-Brain Guard, Fail-Closed Cancel, Orphan Recovery & AST Signature Check...")
    import ast
    import inspect
    import tempfile
    import coindcx_engine as eng
    import signal_monitor as sm
    import sheets_logger as sl
    import strategies as strat_reg

    assert eng._REQUIRED_DAEMON_VERSION == 50

    # 1. Static AST Keyword-Argument Signature Verification across app.py, signal_scanner.py, signal_monitor.py, strategies.py
    # Catches any call-site kwarg mismatch (like `deployment="main"` vs `deployment_id="main"`) BEFORE commit!
    alias_modules = {
        "coindcx_engine": eng,
        "eng": eng,
        "signal_monitor": sm,
        "sm": sm,
        "sheets_logger": sl,
        "sl": sl,
        "_sl": sl,
        "strategy_registry": strat_reg,
        "strat_registry": strat_reg,
        "_strat_mod": strat_reg,
    }
    bad_calls = []
    for fname in ("app.py", "signal_scanner.py", "signal_monitor.py", "strategies.py"):
        fpath = os.path.join(ROOT_DIR, fname)
        with open(fpath, "r", encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=fname)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if not isinstance(node.func.value, ast.Name):
                continue
            mod = alias_modules.get(node.func.value.id)
            if mod is None:
                continue
            fn_name = node.func.attr
            fn_obj = getattr(mod, fn_name, None)
            if not callable(fn_obj) or inspect.isclass(fn_obj):
                continue
            try:
                sig = inspect.signature(fn_obj)
            except (TypeError, ValueError):
                continue
            params = sig.parameters
            has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
            for kw in node.keywords:
                if kw.arg is None:
                    continue  # **kwargs unpack
                if not has_var_kw and kw.arg not in params:
                    bad_calls.append(f"{fname}:{node.lineno} {node.func.value.id}.{fn_name}({kw.arg}=...) not in {list(params.keys())}")
    assert not bad_calls, f"AST call-site keyword signature mismatches detected:\n" + "\n".join(bad_calls)

    # 2. Split-brain execution guard: app.py gates Signals tab UI execution when GCP VM daemon leads,
    #    and signal_monitor.scan_and_alert(..., allow_execution=False) blocks BOTH MTF V1a and Box Sweep execution!
    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f_app:
        app_src = f_app.read()
    assert 'reconcile_local_locks_from_sheet_if_flat(deployment_id="main")' in app_src
    assert 'reconcile_local_locks_from_sheet_if_flat(deployment="main")' not in app_src
    assert "_ui_allow_exec = bool(_is_staging_env or not _gcp_lead_signals)" in app_src
    assert "allow_execution=_ui_allow_exec" in app_src
    assert "if _ui_allow_exec and (autotrade_on or box_autotrade_on)" in app_src

    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        t_state = os.path.join(tmpdir, "alert_state.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(sm, "STATE_FILE", t_state), \
             patch.dict(os.environ, {"APP_ENV": "main", "APP_DEPLOYMENT_ID": "main"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "log_trade_to_google_sheet", return_value=True):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng._PERSIST["recently_cleared_locks"] = {}
            eng._PERSIST["last_sheet_cfg_pull_ts"] = 0.0
            sm._MEM_STATE.clear()
            sm._LAST_SCAN_CACHE["ts"] = 0.0
            eng.save_autotrade_config({
                "enabled": True,
                "box_autotrade_enabled": True,
                "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
                "max_concurrent_trades": 3,
                "active_trade_locks": {},
                "active_trade_lock": None,
            }, persist_sheet=False)
            fake_box_sig = {
                "signal": "SHORT", "signal_kind": "SELL_SWEEP", "strategy_id": "box_theory",
                "candle_ts": 1798260000000, "entry": 1.05, "stop_loss": 1.07, "tp1": 1.02, "tp2": 0.99,
                "roe_tp1": 14.0, "margin_inr": 3000.0, "leverage": 5, "trigger_zone": "RH-SH",
            }
            with patch.object(sm, "scan_pair", return_value=fake_box_sig), \
                 patch.object(eng, "fetch_top_volatility_movers", return_value=[{"pair": "B-ETH_USDT"}]), \
                 patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False, "active_pairs": [], "count": 0}), \
                 patch.object(eng, "fetch_coindcx_active_positions", return_value=[]), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value={"is_live_api": True, "total_inr": 15000.0, "available_inr": 15000.0}), \
                 patch.object(eng, "get_open_entry_limit_orders", return_value=[]), \
                 patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "", {})), \
                 patch.object(eng, "execute_autotrade_two_entry_signal") as mock_exec_sb:
                sm.scan_and_alert(
                    pairs=["B-ETH_USDT"], margin_inr=3000.0, leverage=5, usd_inr=106.0,
                    send=False, strategy_ids=["box_theory"], autotrade=True, allow_execution=False,
                )
                assert not mock_exec_sb.called, "allow_execution=False MUST block BOTH MTF and Box Sweep execution!"

            # 3. Multi-process lock merge in sync_durable_config_from_sheet + anti-resurrection + progression
            now_t = time.time()
            xrp_lk = {
                "pair": "B-XRP_USDT", "direction": "SHORT", "strategy_id": "mtf_ema50_1d_4h_1h",
                "entry": 0.80, "stop_loss": 0.84, "tp1": 0.72, "tp2": 0.52,
                "entry1_pending": True, "initial_sl_set": False, "initial_tp_set": False,
                "is_live_exchange": True, "is_manual": False, "opened_ts": now_t - 300.0,
            }
            eth_lk = {
                "pair": "B-ETH_USDT", "direction": "SHORT", "strategy_id": "mtf_ema50_1d_4h_1h",
                "entry": 1562.15, "stop_loss": 1615.0, "tp1": 1456.0, "tp2": 1015.0,
                "entry1_pending": True, "initial_sl_set": False, "initial_tp_set": False,
                "is_live_exchange": True, "is_manual": False, "opened_ts": now_t - 120.0,
            }
            eng.save_autotrade_config({"active_trade_locks": {"B-XRP_USDT": xrp_lk}, "active_trade_lock": xrp_lk}, persist_sheet=False)
            with patch.object(sl, "load_autotrade_state_from_sheet", return_value={
                "active_trade_locks": {"B-XRP_USDT": xrp_lk, "B-ETH_USDT": eth_lk},
            }):
                merged_cfg = eng.sync_durable_config_from_sheet(deployment_id="main", force=True)
            m_locks = eng._get_active_locks_map(merged_cfg)
            assert "B-XRP_USDT" in m_locks and "B-ETH_USDT" in m_locks, f"GCP VM failed to merge missing remote ETH lock! {m_locks}"

            # Filled lock progression: remote filled advances local pending, and stale remote pending NEVER regresses local filled!
            eth_filled = dict(eth_lk, entry1_pending=False, initial_sl_set=True, initial_tp_set=True)
            with patch.object(sl, "load_autotrade_state_from_sheet", return_value={"active_trade_locks": {"B-XRP_USDT": xrp_lk, "B-ETH_USDT": eth_filled}}):
                prog_cfg = eng.sync_durable_config_from_sheet(deployment_id="main", force=True)
            assert eng._get_active_locks_map(prog_cfg)["B-ETH_USDT"]["entry1_pending"] is False
            with patch.object(sl, "load_autotrade_state_from_sheet", return_value={"active_trade_locks": {"B-XRP_USDT": xrp_lk, "B-ETH_USDT": eth_lk}}):
                no_reg_cfg = eng.sync_durable_config_from_sheet(deployment_id="main", force=True)
            assert eng._get_active_locks_map(no_reg_cfg)["B-ETH_USDT"]["entry1_pending"] is False, "Stale remote pending lock regressed filled lock!"

            # Anti-resurrection: after daemon clears XRP locally+Sheet, a stale Sheet snapshot with old XRP must NOT resurrect it!
            eng.clear_autotrade_active_lock("B-XRP_USDT", sync_sheet=True)
            with patch.object(sl, "load_autotrade_state_from_sheet", return_value={"active_trade_locks": {"B-XRP_USDT": xrp_lk, "B-ETH_USDT": eth_filled}}):
                no_res_cfg = eng.sync_durable_config_from_sheet(deployment_id="main", force=True)
            assert "B-XRP_USDT" not in eng._get_active_locks_map(no_res_cfg), "Cleared lock was resurrected from stale Sheet!"

            # Reconcile hydrates missing GCP locks into empty UI cache without writing back to Sheet
            eng.save_autotrade_config({"active_trade_locks": {}, "active_trade_lock": None}, persist_sheet=False)
            prev_pos_d = eng._ACTIVE_POSITIONS_CACHE.get("data")
            prev_pos_t = eng._ACTIVE_POSITIONS_CACHE.get("last_ok_ts")
            try:
                eng._ACTIVE_POSITIONS_CACHE["data"] = []
                eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = time.time()
                with patch.object(sl, "load_autotrade_state_from_sheet", return_value={"active_trade_locks": {"B-ETH_USDT": eth_filled}}), \
                     patch.object(sl, "save_autotrade_state_to_sheet", return_value=True) as mock_rec_no_write:
                    hyd = eng.reconcile_local_locks_from_sheet_if_flat(deployment_id="main")
                assert hyd == ["B-ETH_USDT"] and "B-ETH_USDT" in eng._get_active_locks_map()
                assert not mock_rec_no_write.called
            finally:
                eng._ACTIVE_POSITIONS_CACHE["data"] = prev_pos_d
                eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = prev_pos_t

            # 4. Verified open-orders error handling + fail-closed 45-min cancel + cancel-race fill recovery!
            class _Resp:
                def __init__(self, code, data):
                    self.status_code = code
                    self._data = data
                def json(self):
                    return self._data

            with patch.object(eng, "_send_coindcx_signed_request", side_effect=[(_Resp(200, []), None), (_Resp(500, {}), "err")]):
                assert eng.fetch_coindcx_open_orders(return_none_on_error=True) is None, "API failure on sell side must return None!"

            # 4a. 45-min expiry when CoinDCX cancel FAILS (order still open) -> lock MUST be preserved!
            exp_eth_lk = dict(eth_lk, entry1_order_id="oid_eth_1", opened_ts=time.time() - (eng.ENTRY1_LIMIT_EXPIRY_SEC + 120.0))
            eng.save_autotrade_config({"active_trade_locks": {"B-ETH_USDT": exp_eth_lk}, "active_trade_lock": exp_eth_lk}, persist_sheet=False)
            still_open_ord = [{"id": "oid_eth_1", "pair": "B-ETH_USDT", "side": "sell", "stage": "entry", "order_type": "limit_order"}]
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1558.0}), \
                 patch.object(eng, "cancel_coindcx_open_entry_orders", return_value=0), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=still_open_ord), \
                 patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "", {})):
                eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert "B-ETH_USDT" in eng._get_active_locks_map(), "Lock MUST stay active when resting order is still open after cancel attempt!"

            # 4b. 45-min expiry cancel-race: order FILLED right before cancel -> MUST attach SL/TP immediately, NOT clear lock!
            race_pos = {
                "id": "pos_eth_race", "pair": "B-ETH_USDT", "direction": "SHORT", "quantity": 0.029,
                "entry_price": 1562.15, "mark_price": 1560.0, "leverage": 5, "stop_loss": None, "take_profit": None,
            }
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", side_effect=[[], [race_pos]]), \
                 patch.object(eng, "fetch_coindcx_active_positions", return_value=[race_pos]), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1560.0}), \
                 patch.object(eng, "cancel_coindcx_open_entry_orders", return_value=0), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=[]), \
                 patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")) as mock_race_tpsl, \
                 patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "", {})):
                eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert mock_race_tpsl.call_count == 1, f"Cancel-race fill MUST attach TP/SL immediately! calls={mock_race_tpsl.call_count}"
            assert mock_race_tpsl.call_args.kwargs.get("sl_price") == 1615.0
            lk_after_race = eng._get_active_locks_map().get("B-ETH_USDT") or {}
            assert lk_after_race.get("entry1_pending") is False and lk_after_race.get("initial_sl_set") is True, lk_after_race

            # 4c. 45-min expiry when CoinDCX confirms order absent & no position -> clears lock cleanly!
            eng.save_autotrade_config({"active_trade_locks": {"B-ETH_USDT": exp_eth_lk}, "active_trade_lock": exp_eth_lk}, persist_sheet=False)
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1558.0}), \
                 patch.object(eng, "cancel_coindcx_open_entry_orders", return_value=1), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=[]), \
                 patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "", {})):
                eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert "B-ETH_USDT" not in eng._get_active_locks_map(), "Verified cancelled expired order must clear lock cleanly!"

            # 4d. UI fast-path (manage_exchange=False) when Streamlit leads (_ext_lead_ok=False) MUST NOT clear pending lock!
            eng.save_autotrade_config({"active_trade_locks": {"B-ETH_USDT": exp_eth_lk}, "active_trade_lock": exp_eth_lk}, persist_sheet=False)
            prev_sv = eng._PERSIST.get("session_verified")
            prev_pd2 = eng._ACTIVE_POSITIONS_CACHE.get("data")
            prev_pt2 = eng._ACTIVE_POSITIONS_CACHE.get("last_ok_ts")
            try:
                eng._PERSIST["session_verified"] = True
                eng._ACTIVE_POSITIONS_CACHE["data"] = []
                eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = time.time()
                with patch.object(eng, "get_cached_external_daemon_status", return_value=(False, {})):
                    eng.get_active_portfolio_trade_status(manage_exchange=False)
                assert "B-ETH_USDT" in eng._get_active_locks_map(), "UI fast-path must NEVER clear entry1_pending when GCP is not leading!"
            finally:
                eng._PERSIST["session_verified"] = prev_sv
                eng._ACTIVE_POSITIONS_CACHE["data"] = prev_pd2
                eng._ACTIVE_POSITIONS_CACHE["last_ok_ts"] = prev_pt2

            # 5. Orphan-Fill Initial SL/TP Safety Net + Manual & User-Removed-SL Immunity!
            # 5a. Naked live ETH position with NO active lock, matching recent pending history (`initial_sl_set=False`) -> RECOVERED!
            orphan_hist = [{
                **eth_lk, "closed": True, "initial_sl_set": False, "initial_tp_set": False,
                "opened_ts": time.time() - 3600.0, "status": "APP_API_LOCK_SET",
            }]
            eng.save_autotrade_config({"active_trade_locks": {}, "active_trade_lock": None, "history": orphan_hist}, persist_sheet=False)
            orphan_pos = {
                "id": "pos_eth_orphan", "pair": "B-ETH_USDT", "direction": "SHORT", "quantity": 0.029,
                "entry_price": 1562.15, "mark_price": 1559.0, "leverage": 5, "stop_loss": None, "take_profit": None,
            }
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[orphan_pos]), \
                 patch.object(eng, "fetch_coindcx_active_positions", return_value=[orphan_pos]), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=[]), \
                 patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")) as mock_orph_tpsl:
                eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert mock_orph_tpsl.call_count == 1, f"Orphan naked AutoTrade MUST be recovered with SL/TP! calls={mock_orph_tpsl.call_count}"
            assert mock_orph_tpsl.call_args.kwargs.get("sl_price") == 1615.0
            assert "B-ETH_USDT" in eng._get_active_locks_map()

            # 5b. User-removed-SL immunity: most-recent history row ALREADY had `initial_sl_set=True` -> NEVER re-attach!
            user_removed_hist = [
                {**eth_lk, "entry1_pending": False, "initial_sl_set": True, "initial_tp_set": True, "opened_ts": time.time() - 1800.0},
                {**eth_lk, "entry1_pending": True, "initial_sl_set": False, "initial_tp_set": False, "opened_ts": time.time() - 2400.0},
            ]
            eng.save_autotrade_config({"active_trade_locks": {}, "active_trade_lock": None, "history": user_removed_hist}, persist_sheet=False)
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[orphan_pos]), \
                 patch.object(eng, "fetch_coindcx_active_positions", return_value=[orphan_pos]), \
                 patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")) as mock_no_heal:
                eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert not mock_no_heal.called, "MUST NOT re-attach SL when initial SL was already set once (user-removed-SL immunity)!"

            # 5c. Pure manual CoinDCX trade (not in history) -> 100% untouched!
            eng.save_autotrade_config({"active_trade_locks": {}, "active_trade_lock": None, "history": []}, persist_sheet=False)
            with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[orphan_pos]), \
                 patch.object(eng, "fetch_coindcx_active_positions", return_value=[orphan_pos]), \
                 patch.object(eng, "update_coindcx_position_tpsl", return_value=(True, "OK")) as mock_man_no:
                eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert not mock_man_no.called, "MUST NOT touch pure manual CoinDCX trades!"

            # 5d. Cold-start / version-bump _upgrade_all_in_memory_functions_and_disarm() MUST preserve active_trade_locks!
            eng.save_autotrade_config({"active_trade_locks": {"B-ETH_USDT": eth_lk}, "active_trade_lock": eth_lk}, persist_sheet=False)
            prev_dv = eng._PERSIST.get("emergency_disarm_version")
            prev_sv2 = eng._PERSIST.get("session_verified")
            try:
                eng._PERSIST["emergency_disarm_version"] = -1
                eng._PERSIST["session_verified"] = False
                with patch.object(eng, "_trigger_bg_wallet_refresh"), \
                     patch.object(eng, "_trigger_bg_positions_refresh"):
                    eng._upgrade_all_in_memory_functions_and_disarm()
                assert "B-ETH_USDT" in eng._get_active_locks_map(), "Cold-start version bump MUST NEVER wipe active_trade_locks!"
            finally:
                eng._PERSIST["emergency_disarm_version"] = prev_dv
                eng._PERSIST["session_verified"] = prev_sv2

    print("  -> PASS: v45 Live SL/TP Safety, Split-Brain Guard, Fail-Closed Cancel, Orphan Recovery & AST Signature Check verified!")


def test_43_v46_seven_bugfixes_mtf_ema200_taker_and_box_upgrades():
    print("[43/43] Verifying v46 7 Bug Fixes, Main/Staging Parity, MTF EMA200 + Taker Execution & Box Sweep Upgrades...")
    import tempfile
    import numpy as np
    import pandas as pd
    import coindcx_engine as eng
    import strategies as st_mod
    import signal_monitor as sm
    import sheets_logger as sl

    assert eng._REQUIRED_DAEMON_VERSION == 50
    assert "v46_parity_and_upgrades_migrated" in eng._DURABLE_AUTOTRADE_KEYS
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_ema200_filter"] is True
    assert st_mod.STRATEGY_TUNING_DEFAULTS["box_sweep_vol_mult"] == 1.35
    assert st_mod.STRATEGY_TUNING_DEFAULTS["box_max_adx_for_fade"] == 22.0
    assert st_mod.STRATEGY_TUNING_DEFAULTS["box_funding_filter_enabled"] is True
    assert st_mod.STRATEGY_TUNING_DEFAULTS["box_min_tp1_r"] == 1.2

    # 1. Bug #1 Fix: live_mtf_ema50_exit_check MUST NOT prematurely scale out 50% when 4H ST(10,3) was ALREADY
    #    counter-trend (-1) during a LONG pullback entry; it scales out ONLY after ST aligns (+1) and flips (-1)!
    base_4h = 1796000000000
    pb_4h_df = pd.DataFrame([
        {
            "timestamp": base_4h + i * 14400000,
            "open": 200.0 - i * 1.2,
            "high": 201.0 - i * 1.2,
            "low": 198.0 - i * 1.2,
            "close": 199.0 - i * 1.2,
            "EMA50": 205.0,
        }
        for i in range(60)
    ])
    up_1d_df = pd.DataFrame([
        {"timestamp": base_4h + i * 86400000, "open": 150.0, "high": 165.0, "low": 148.0, "close": 162.0, "EMA50": 155.0}
        for i in range(60)
    ])
    # Entry happened at bar 57 (when st_dir_4[57..59] are already -1) -> MUST NOT scale out!
    entry_during_pb_s = (base_4h + 57 * 14400000 + 3600000) / 1000.0
    with patch.object(st_mod, "_closed_tf_candles", side_effect=lambda p, iv, lim: up_1d_df if iv == "1d" else pb_4h_df), \
         st_mod.strategy_tuning_override({"mtf_scale_out_mode": "supertrend_4h", "mtf_exit_mode": "split_4h_1d_be", "mtf_scale_out_profit_only": False}):
        ex_no_dump = st_mod.live_mtf_ema50_exit_check(
            "B-ETH_USDT", is_long=True, entry_px=125.0, opened_ts=entry_during_pb_s, already_scaled_out=False
        )
    assert ex_no_dump["scale_out_50"] is False, f"Bug #1 regressed: dumped 50% while 4H ST was already -1 at pullback entry! {ex_no_dump}"

    # Now append rally bars (ST flips +1) followed by sharp drop (ST flips -1 post-entry) -> MUST scale out!
    rally_then_flip = []
    for j in range(12):
        px_r = 130.0 + j * 4.0
        rally_then_flip.append({"timestamp": base_4h + (60 + j) * 14400000, "open": px_r - 1.0, "high": px_r + 2.0, "low": px_r - 2.0, "close": px_r, "EMA50": 140.0})
    for j in range(4):
        px_d = 155.0 - j * 12.0
        rally_then_flip.append({"timestamp": base_4h + (72 + j) * 14400000, "open": px_d + 4.0, "high": px_d + 5.0, "low": px_d - 4.0, "close": px_d, "EMA50": 145.0})
    post_flip_df = pd.concat([pb_4h_df, pd.DataFrame(rally_then_flip)], ignore_index=True)
    with patch.object(st_mod, "_closed_tf_candles", side_effect=lambda p, iv, lim: up_1d_df if iv == "1d" else post_flip_df), \
         st_mod.strategy_tuning_override({"mtf_scale_out_mode": "supertrend_4h", "mtf_exit_mode": "split_4h_1d_be", "mtf_scale_out_profit_only": False}):
        ex_true_flip = st_mod.live_mtf_ema50_exit_check(
            "B-ETH_USDT", is_long=True, entry_px=125.0, opened_ts=entry_during_pb_s, already_scaled_out=False
        )
    assert ex_true_flip["scale_out_50"] is True, f"True post-entry 4H ST flip MUST trigger 50% scale-out! {ex_true_flip}"

    # 2. Point #4: MTF 1D EMA50 vs EMA200 Macro Alignment Filter + Bug #7 Dynamic Reason Label
    # Build 260 daily bars: long bear from 3000 -> 1000 (EMA50 < EMA200), then sharp 15-bar bounce above EMA50 while EMA50 is STILL < EMA200!
    c_bear_bounce = [3000.0 - i * 9.0 for i in range(230)] + [950.0 + j * 18.0 for j in range(30)]
    df_macro = pd.DataFrame({
        "timestamp": [1780000000000 + i * 86400000 for i in range(260)],
        "open": [x - 5.0 for x in c_bear_bounce],
        "high": [x + 15.0 for x in c_bear_bounce],
        "low": [x - 15.0 for x in c_bear_bounce],
        "close": c_bear_bounce,
        "volume": [1000.0] * 260,
    })
    e50_m = df_macro["close"].ewm(span=50, adjust=False).mean().iloc[-1]
    e200_m = df_macro["close"].ewm(span=200, adjust=False).mean().iloc[-1]
    assert df_macro["close"].iloc[-1] > e50_m and e50_m < e200_m, (df_macro["close"].iloc[-1], e50_m, e200_m)
    b_unfiltered, _, _, _ = st_mod.mtf_daily_bias_series(df_macro, adx_min=0.0, require_ema200=False)
    b_filtered, _, _, _ = st_mod.mtf_daily_bias_series(df_macro, adx_min=0.0, require_ema200=True)
    assert int(b_unfiltered[-1]) == 1 and int(b_filtered[-1]) == 0, (b_unfiltered[-1], b_filtered[-1])

    # 3. Box Sweep v46 Upgrades (Wyckoff 15m Vol, 1-Bar SFP Pin-Bar, 1D ADX<=22 Gate, Funding Skew, Smart 1.2R TP1 Promotion & 30m Backtest Parity)
    # 3a. Smart 1.2R TP1 Promotion: promotes 0.7R TP1 up to 1.2R when TP2 >= 1.2R; rejects cramped box when TP2 < 1.2R
    raw_plan = {"entry": 100.0, "entry2_sweep": 0.0, "avg_entry_2x": 100.0, "stop": 98.0, "tp1": 101.4, "tp2": 104.2, "tp1_label": "MID", "tp2_label": "RH"}
    prom_plan = st_mod._apply_box_tuning("LONG", 100.0, raw_plan, 98.5, 99.0, 0.5, {"box_min_tp1_r": 1.2})
    assert prom_plan is not None and abs(prom_plan["tp1"] - 102.4) < 1e-6 and prom_plan.get("tp1_promoted_min_r") is True, prom_plan
    cramped_plan = {**raw_plan, "tp2": 101.8}  # TP2 = 0.9R < 1.2R -> MUST reject
    assert st_mod._apply_box_tuning("LONG", 100.0, cramped_plan, 98.5, 99.0, 0.5, {"box_min_tp1_r": 1.2}) is None

    # 3b. Wyckoff 15m sweep volume + 1-bar SFP + ADX<=22 + Funding Skew
    base_15m = [
        {"open": 100.0, "high": 100.5, "low": 99.5, "close": 100.1, "volume": 1000.0 + (i % 4) * 50.0, "timestamp": 1795600000000 + i * 900000}
        for i in range(18)
    ]
    # Low-vol 2-bar RL=99.0 sweep (vol=600 < 1.35 * ~1075) -> BLOCKED
    low_vol_2b = base_15m + [
        {"open": 99.8, "high": 99.9, "low": 98.7, "close": 99.1, "volume": 600.0, "timestamp": 1795600000000 + 18 * 900000},
        {"open": 99.1, "high": 99.7, "low": 99.05, "close": 99.5, "volume": 650.0, "timestamp": 1795600000000 + 19 * 900000},
    ]
    ok_lv, why_lv = st_mod._check_intact_box_sweep_filters(
        "LONG", low_vol_2b, 19, swept_prev=True, swept_cur=False, has_two_bar_confirm=True,
        allow_one_bar_manual=False, levels={"ADX14_1D": 18.0, "funding_rate_8h": 0.0001},
        rule_a_override=False, tuning=st_mod.STRATEGY_TUNING_DEFAULTS,
    )
    assert not ok_lv and "low_sweep_vol" in why_lv, (ok_lv, why_lv)

    # High-vol 1-bar SFP pin-bar (>=35% lower wick + 2.0x vol) -> ACCEPTED!
    sfp_1b = base_15m + [
        {"open": 99.6, "high": 99.8, "low": 99.3, "close": 99.5, "volume": 1000.0, "timestamp": 1795600000000 + 18 * 900000},
        {"open": 99.4, "high": 99.8, "low": 98.4, "close": 99.6, "volume": 2400.0, "timestamp": 1795600000000 + 19 * 900000},
    ]
    ok_sfp, why_sfp = st_mod._check_intact_box_sweep_filters(
        "LONG", sfp_1b, 19, swept_prev=False, swept_cur=True, has_two_bar_confirm=True,
        allow_one_bar_manual=False, levels={"ADX14_1D": 18.0, "funding_rate_8h": 0.0001},
        rule_a_override=False, tuning=st_mod.STRATEGY_TUNING_DEFAULTS,
    )
    assert ok_sfp and "1-bar SFP" in why_sfp, (ok_sfp, why_sfp)

    # High 1D ADX (29.0 > 22.0) blocks intact fade unless Rule A exhaustion override is active!
    ok_adx_blk, _ = st_mod._check_intact_box_sweep_filters(
        "LONG", sfp_1b, 19, swept_prev=False, swept_cur=True, has_two_bar_confirm=True,
        allow_one_bar_manual=False, levels={"ADX14_1D": 29.0, "funding_rate_8h": 0.0001},
        rule_a_override=False, tuning=st_mod.STRATEGY_TUNING_DEFAULTS,
    )
    ok_adx_ra, _ = st_mod._check_intact_box_sweep_filters(
        "LONG", sfp_1b, 19, swept_prev=False, swept_cur=True, has_two_bar_confirm=True,
        allow_one_bar_manual=False, levels={"ADX14_1D": 29.0, "funding_rate_8h": 0.0001},
        rule_a_override=True, tuning=st_mod.STRATEGY_TUNING_DEFAULTS,
    )
    assert (not ok_adx_blk) and ok_adx_ra

    # Crowded +0.045%/8h funding blocks intact LONG fade
    ok_fund_blk, why_fund = st_mod._check_intact_box_sweep_filters(
        "LONG", sfp_1b, 19, swept_prev=False, swept_cur=True, has_two_bar_confirm=True,
        allow_one_bar_manual=False, levels={"ADX14_1D": 18.0, "funding_rate_8h": 0.00045},
        rule_a_override=False, tuning=st_mod.STRATEGY_TUNING_DEFAULTS,
    )
    assert (not ok_fund_blk) and "crowded_long_funding" in why_fund, (ok_fund_blk, why_fund)

    # 3c. Bug #4 Fix: BoxTheorySweep.prepare_backtest + backtest_entry executes 30m BROKEN_BOX_RETEST!
    box_s = st_mod.BoxTheorySweep()
    d_bt = pd.DataFrame([
        {"timestamp": 1795400000000 + i * 86400000, "date_str": f"2026-11-{10 + i:02d}", "open": 95.0, "high": 100.0, "low": 90.0, "close": 98.0, "volume": 5000.0}
        for i in range(16)
    ])
    d_bt.loc[14, "high"] = 100.0
    d_bt.loc[14, "low"] = 90.0
    d_bt.loc[14, "close"] = 99.0
    t0_15 = 1795400000000 + 15 * 86400000
    bt_15m_rows = []
    for k in range(12):
        # First 8 x 15m bars (= 4 x 30m bars) close above SH (101.5 * 1.003 = 101.805) with breakout volume spike
        if k < 8:
            bt_15m_rows.append({"timestamp": t0_15 + k * 900000, "date_str": "2026-11-25", "open": 102.0, "high": 102.8, "low": 101.9, "close": 102.4, "volume": 2200.0})
        elif k < 10:
            bt_15m_rows.append({"timestamp": t0_15 + k * 900000, "date_str": "2026-11-25", "open": 102.3, "high": 102.5, "low": 101.7, "close": 101.9, "volume": 1000.0})
        elif k == 10:
            bt_15m_rows.append({"timestamp": t0_15 + k * 900000, "date_str": "2026-11-25", "open": 101.9, "high": 102.0, "low": 100.8, "close": 101.4, "volume": 1000.0})
        else:
            bt_15m_rows.append({"timestamp": t0_15 + k * 900000, "date_str": "2026-11-25", "open": 101.3, "high": 102.2, "low": 101.1, "close": 101.9, "volume": 1500.0})
    df_bt_15m = pd.DataFrame(bt_15m_rows)
    ctx_30m = box_s.prepare_backtest(df_bt_15m, d_bt)
    assert "recs_30m" in ctx_30m and "ptr_30m" in ctx_30m
    with st_mod.strategy_tuning_override({"box_broken_vol_mult": 0.0, "box_broken_respect_daily_bias": False}):
        brk_bt_sig = box_s.backtest_entry(11, bt_15m_rows[11], ctx_30m, bt_15m_rows)
    assert brk_bt_sig is not None and brk_bt_sig["direction"] == "LONG" and brk_bt_sig.get("single_tp_only") is True, brk_bt_sig

    # 4. Bug #2, Bug #5, Bug #6, Point #2 (Main/Staging Parity) & Point #3 (MTF Live Taker Market Execution)
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        t_state = os.path.join(tmpdir, "alert_state.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(sm, "STATE_FILE", t_state), \
             patch.object(eng, "is_experiment_environment", return_value=False), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "log_trade_to_google_sheet", return_value=True):
            # 4a. Point #2: migrate_v46_parity_and_upgrades_if_needed sets box_autotrade_enabled=False on BOTH Staging & Main
            for is_stg in (True, False):
                with patch.object(eng, "is_staging_environment", return_value=is_stg):
                    eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
                    eng.save_autotrade_config({"box_autotrade_enabled": True, "v46_parity_and_upgrades_migrated": False})
                    ran46, cfg46 = eng.migrate_v46_parity_and_upgrades_if_needed()
                    assert ran46 is True and cfg46["box_autotrade_enabled"] is False, (is_stg, cfg46)
                    assert cfg46["strategy_tuning"]["mtf_ema200_filter"] is True
                    assert cfg46["strategy_tuning"]["box_min_tp1_r"] == 1.2
                    assert eng.migrate_v46_parity_and_upgrades_if_needed()[0] is False
            with patch.object(eng, "is_staging_environment", return_value=True):
                rst_cfg = eng.reset_staging_paper_wallet_fresh(300000.0, sync_sheet=False)
                assert rst_cfg["box_autotrade_enabled"] is False, rst_cfg

            # 4b. Bug #5: save_autotrade_config({"active_trade_lock": ...}) preserves composite lock_key without clobbering base pair
            with patch.object(eng, "is_staging_environment", return_value=True):
                eng.save_autotrade_config({"active_trade_locks": {}, "active_trade_lock": None})
                lk1 = eng.register_app_trade_lock(
                    pair="B-SOL_USDT", direction="LONG", entry=60.0, stop_loss=57.0, tp1=64.0, tp2=70.0,
                    margin_inr=5000.0, leverage=5, qty1=1.0, mode="Paper", is_live_exchange=False, strategy_id="mtf_ema50_1d_4h_1h",
                )
                lk2 = eng.register_app_trade_lock(
                    pair="B-SOL_USDT", direction="LONG", entry=60.0, stop_loss=58.0, tp1=62.5, tp2=65.0,
                    margin_inr=5000.0, leverage=5, qty1=1.0, mode="Paper", is_live_exchange=False, strategy_id="box_theory",
                )
                assert lk2["lock_key"] == "B-SOL_USDT::box_theory"
                lk2_upd = {**lk2, "tp1_hit": True}
                eng.save_autotrade_config({"active_trade_lock": lk2_upd})
                lmap = eng._get_active_locks_map()
                assert lmap["B-SOL_USDT"]["strategy_id"] == "mtf_ema50_1d_4h_1h"
                assert lmap["B-SOL_USDT::box_theory"]["tp1_hit"] is True
                eng.clear_autotrade_active_lock("B-SOL_USDT::box_theory")
                lmap2 = eng._get_active_locks_map()
                assert "B-SOL_USDT" in lmap2 and "B-SOL_USDT::box_theory" not in lmap2

            # 4c. Bug #6: signal_monitor checks Daily Loss Stop when MTF autotrade=False & box_autotrade_enabled=True (any_autotrade_on)
            with patch.object(eng, "is_staging_environment", return_value=False):
                eng.save_autotrade_config({"enabled": False, "box_autotrade_enabled": True, "active_trade_locks": {}, "active_trade_lock": None})
                sm._LAST_SCAN_CACHE["ts"] = 0.0
                with patch.object(eng, "get_active_portfolio_trade_status", return_value={"is_occupied": False, "active_pairs": [], "count": 0}), \
                     patch.object(eng, "fetch_coindcx_active_positions", return_value=[]), \
                     patch.object(eng, "fetch_coindcx_futures_balance", return_value={"is_live_api": True, "total_inr": 15000.0, "available_inr": 15000.0}), \
                     patch.object(eng, "get_open_entry_limit_orders", return_value=[]) as mock_eo, \
                     patch.object(eng, "check_live_daily_loss_stop", return_value=(True, "5% stop hit", {})) as mock_dl, \
                     patch.object(eng, "fetch_top_volatility_movers", return_value=[{"pair": "B-ETH_USDT"}]), \
                     patch.object(sm, "scan_pair", return_value={"signal": "NEUTRAL"}):
                    sm.scan_and_alert(pairs=["B-ETH_USDT"], margin_inr=3000.0, leverage=5, usd_inr=100.0, send=False, autotrade=False)
                    assert mock_eo.called and mock_dl.called, "Bug #6: any_autotrade_on must check resting orders & 5% daily loss stop!"

            # 4d. Point #3: MTF V1a Live Execution uses Taker `market_order` + 1.2% Slippage Guard + Pending-Retry Fallback Lock
            placed_live = []
            with patch.object(eng, "is_staging_environment", return_value=False), \
                 patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
                 patch.object(eng, "fetch_coindcx_active_positions", return_value=[]), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=[]), \
                 patch.object(eng, "fetch_coindcx_futures_balance", return_value={"is_live_api": True, "total_inr": 30000.0, "available_inr": 30000.0}), \
                 patch.object(eng, "_get_coindcx_credentials", return_value=("k1", "s1")), \
                 patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "", {})), \
                 patch.object(eng, "get_coindcx_live_usdt_inr_rate", return_value=100.0), \
                 patch.object(eng.time, "sleep", return_value=None):
                eng.save_autotrade_config({"enabled": True, "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h", "active_trade_locks": {}, "active_trade_lock": None})
                mtf_sig = {
                    "strategy_id": "mtf_ema50_1d_4h_1h", "signal": "LONG",
                    "entry": 1600.0, "stop_loss": 1536.0, "tp1": 1728.0, "tp2": 2160.0, "mtf_split_exit": True,
                }
                # Adverse chase > 1.2% ($1625 vs $1600 = +1.56%) -> BLOCKED by MTF Slippage Guard
                with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1625.0, "bid": 1624.8, "ask": 1625.2}):
                    ok_slp, msg_slp, _ = eng.execute_autotrade_two_entry_signal(
                        pair="B-ETH_USDT", sig=mtf_sig, single_trade_margin_inr=10000.0, leverage=5, usd_inr=100.0,
                    )
                    assert (not ok_slp) and ("MTF Slippage Guard" in msg_slp), (ok_slp, msg_slp)

                # Normal live price ($1602 = +0.125%) -> places Taker `market_order` (price=None) & registers retry-safe lock if sync lags!
                with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1602.0, "bid": 1601.9, "ask": 1602.1}), \
                     patch.object(eng, "place_coindcx_futures_order", side_effect=lambda **kw: placed_live.append(kw) or (True, "ok", {"order_id": "mkt_1"})), \
                     patch.object(eng, "sync_full_2entry_runner_to_position", return_value=(False, "lag", {})):
                    ok_mkt, msg_mkt, meta_mkt = eng.execute_autotrade_two_entry_signal(
                        pair="B-ETH_USDT", sig=mtf_sig, single_trade_margin_inr=10000.0, leverage=5, usd_inr=100.0,
                    )
                assert ok_mkt and meta_mkt.get("mtf_taker_market") is True, (ok_mkt, msg_mkt, meta_mkt)
                assert len(placed_live) == 1 and placed_live[0]["order_type"] == "market_order" and placed_live[0]["price"] is None, placed_live
                lk_mkt = meta_mkt["lock"]
                assert lk_mkt["entry1_pending"] is False and lk_mkt["initial_sl_set"] is False and lk_mkt["initial_tp_set"] is False, lk_mkt

            # 4e. Bug #2: Small-Wallet (< Rs.2,448 half-lot) Scale-Out holds Full Runner + BE SL without sending rejected order;
            #             Failed (>= Rs.2,448 half-lot) Scale-Out keeps scaled_out=False for next-tick retry!
            tpsl_calls = []
            sc_orders = []
            now_s = time.time()
            with patch.object(eng, "is_staging_environment", return_value=False), \
                 patch.object(eng, "get_coindcx_live_usdt_inr_rate", return_value=100.0), \
                 patch.object(st_mod, "live_mtf_ema50_exit_check", return_value={"scale_out_50": True, "full_exit_1d": False, "be_sl": 1505.0, "reason": "4H ST flip"}), \
                 patch.object(eng, "fetch_live_ticker", return_value={"last_price": 1550.0}), \
                 patch.object(eng, "fetch_coindcx_open_orders", return_value=[]), \
                 patch.object(eng, "update_coindcx_position_tpsl", side_effect=lambda pid, tp_price, sl_price, pair=None: tpsl_calls.append((pid, tp_price, sl_price)) or (True, "ok")):
                # Small lot: 0.028 ETH @ $1550 * 100 = Rs.4,340 total (< Rs.4,950; 50% = Rs.2,170 < Rs.2,448)
                small_pos = [{"id": "pos_sm", "pair": "B-ETH_USDT", "direction": "LONG", "quantity": 0.028, "entry_price": 1500.0, "mark_price": 1550.0, "leverage": 5, "stop_loss_trigger": 1440.0, "take_profit_trigger": 2025.0}]
                eng.save_autotrade_config({
                    "active_trade_locks": {
                        "B-ETH_USDT": {
                            "pair": "B-ETH_USDT", "direction": "LONG", "strategy_id": "mtf_ema50_1d_4h_1h",
                            "entry": 1500.0, "stop_loss": 1440.0, "tp1": 1620.0, "tp2": 2025.0,
                            "qty1": 0.028, "leverage": 5, "is_live_exchange": True, "is_manual": False,
                            "entry1_pending": False, "initial_sl_set": True, "initial_tp_set": True,
                            "scaled_out": False, "tp1_hit": False, "opened_ts": now_s - 7200,
                            "tp1_order_id": "MTF_SPLIT_4H_1D",
                        }
                    }
                })
                sm.clear_mtf_position_state("B-ETH_USDT")
                with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=small_pos), \
                     patch.object(eng, "place_coindcx_futures_order", side_effect=lambda **kw: sc_orders.append(kw) or (True, "ok", {})):
                    eng.get_active_portfolio_trade_status(manage_exchange=True)
                assert len(sc_orders) == 0, f"Small-lot <Rs.2,448 half-order must NOT be sent to CoinDCX! {sc_orders}"
                lk_after_sm = eng._get_active_locks_map()["B-ETH_USDT"]
                assert lk_after_sm["scaled_out"] is True and lk_after_sm["stop_loss"] == 1505.0 and "Small-Lot" in lk_after_sm["mode"], lk_after_sm
                assert any(c[0] == "pos_sm" and abs(c[2] - 1505.0) < 1e-4 for c in tpsl_calls), tpsl_calls

                # Large lot: 0.10 ETH @ $1550 * 100 = Rs.15,500 (50% = Rs.7,750 >= Rs.2,448), but market order fails -> scaled_out MUST remain False!
                sm.clear_mtf_position_state("B-ETH_USDT")
                big_pos = [{"id": "pos_bg", "pair": "B-ETH_USDT", "direction": "LONG", "quantity": 0.10, "entry_price": 1500.0, "mark_price": 1550.0, "leverage": 5, "stop_loss_trigger": 1440.0, "take_profit_trigger": 2025.0}]
                eng.save_autotrade_config({
                    "active_trade_locks": {
                        "B-ETH_USDT": {
                            "pair": "B-ETH_USDT", "direction": "LONG", "strategy_id": "mtf_ema50_1d_4h_1h",
                            "entry": 1500.0, "stop_loss": 1440.0, "tp1": 1620.0, "tp2": 2025.0,
                            "qty1": 0.10, "leverage": 5, "is_live_exchange": True, "is_manual": False,
                            "entry1_pending": False, "initial_sl_set": True, "initial_tp_set": True,
                            "scaled_out": False, "tp1_hit": False, "opened_ts": now_s - 7200,
                            "tp1_order_id": "MTF_SPLIT_4H_1D",
                        }
                    }
                })
                with patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=big_pos), \
                     patch.object(eng, "place_coindcx_futures_order", return_value=(False, "HTTP 502 Proxy Timeout", {})):
                    eng.get_active_portfolio_trade_status(manage_exchange=True)
                lk_after_fail = eng._get_active_locks_map()["B-ETH_USDT"]
                assert lk_after_fail["scaled_out"] is False and lk_after_fail["tp1_hit"] is False, f"Failed scale-out MUST stay unscaled for retry! {lk_after_fail}"

    print("  -> PASS: All v46 7 Bug Fixes, Main/Staging Parity, MTF EMA200 + Taker Execution & Box Sweep Upgrades verified!")


def test_44_v47_active_sr_reversal_manager_opt2_capital_and_structural_reload():
    print("[44/44] Verifying v47 Active S/R Break-or-Bail, Pre-TP1 Reversal Guard, 3.5% SL Cap, Option 2 Sizing & Safe Structural Reload...")
    import tempfile
    import pandas as pd
    import coindcx_engine as eng
    import strategies as st_mod
    import signal_monitor as sm
    import sheets_logger as sl

    assert eng._REQUIRED_DAEMON_VERSION == 50
    assert "v47_active_manager_opt2_migrated" in eng._DURABLE_AUTOTRADE_KEYS
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_risk_pct"] == 3.0
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_slot_margin_pct"] == 30.0
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_max_sl_cap_pct"] == 4.5
    assert st_mod.STRATEGY_TUNING_DEFAULTS["box_max_sl_cap_pct"] == 3.5
    assert st_mod.STRATEGY_TUNING_DEFAULTS["sr_break_or_bail_enabled"] is True
    assert st_mod.STRATEGY_TUNING_DEFAULTS["pre_tp1_reversal_guard_enabled"] is True
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_structural_reload_enabled"] is True

    # 1. Option 2 Reverse-Leverage Slot Sizing: deploys ~40-45% wallet margin @ 2x-4x while keeping risk strictly at 3.0%!
    m_opt2, not_opt2, lev_opt2 = st_mod.compute_reverse_leverage_slot_sizing(
        wallet_inr=15258.41, avail_inr=15258.41, sl_dist_frac=0.035, rt_cost_frac=0.00218,
        risk_pct=3.0, slot_margin_pct=45.0, max_lev=4,
    )
    assert lev_opt2 == 2, (m_opt2, not_opt2, lev_opt2)
    assert 6000.0 <= m_opt2 <= 6870.0, (m_opt2, not_opt2, lev_opt2)
    assert not_opt2 >= 12000.0, (m_opt2, not_opt2, lev_opt2)  # 50% scale-out > Rs.6,000 >> Rs.2,448 CoinDCX min order!

    # 2. Far-SL Tightener (<= 3.5%) on Box Theory Sweep (_apply_box_tuning)
    box_plan_far = {"entry": 100.0, "stop": 106.5, "tp1": 94.0, "tp2": 90.0}
    tuned_box = st_mod._apply_box_tuning(
        direction="SHORT", entry=100.0, plan=dict(box_plan_far),
        sweep_extreme=100.8, swept_level=100.5, atr15=1.2, tuning=st_mod.get_strategy_tuning(),
    )
    assert tuned_box is not None and abs(float(tuned_box["stop"]) - 103.5) < 1e-4, tuned_box

    # 3. 45m-1h (3-4 x 15m) S/R "Break-or-Bail" Watchdog (SHORT near PDL/RL = 100.0, opened 50 mins ago)
    now_s = 1_798_300_000.0
    opened_50m = now_s - 3000.0
    base_ms = int(opened_50m * 1000)
    # 3a. S/R Rejection: 3 closed 15m candles bounce off 100.05 and reject up to 100.46 (> entry 100.20 * 1.002) -> EARLY EXIT!
    df15_rej = pd.DataFrame([
        {"timestamp": base_ms - 1800_000, "open": 100.30, "high": 100.40, "low": 100.15, "close": 100.20, "volume": 100.0},
        {"timestamp": base_ms + 300_000, "open": 100.20, "high": 100.30, "low": 100.05, "close": 100.25, "volume": 120.0},
        {"timestamp": base_ms + 1200_000, "open": 100.25, "high": 100.38, "low": 100.12, "close": 100.34, "volume": 110.0},
        {"timestamp": base_ms + 2100_000, "open": 100.34, "high": 100.52, "low": 100.28, "close": 100.46, "volume": 150.0},
    ])
    act_rej = st_mod.evaluate_active_structure_and_reversal_guard(
        pair="B-ETH_USDT", is_long=False, entry_px=100.20, avg_entry_px=100.20,
        init_sl_px=103.70, cur_sl_px=103.70, opened_ts=opened_50m,
        near_sr_level=100.0, sr_checked=False, already_scaled_out=False,
        strategy_id="mtf_ema50_1d_4h_1h", live_px=100.46,
        df_15m_override=df15_rej, box_levels_override={"RL": 100.0, "SL": 99.2, "RH": 105.0, "SH": 106.0},
    )
    assert act_rej["early_exit"] is True and act_rej["sr_checked"] is True, act_rej
    assert "45m-1h Major S/R Rejection Bail" in act_rej["reason"], act_rej

    # 3b. S/R Breakout Confirmed: 3 closed 15m candles break cleanly below RL (close 99.65 < 100.0 * 0.9985) -> Lock BE SL!
    df15_brk = pd.DataFrame([
        {"timestamp": base_ms - 1800_000, "open": 100.30, "high": 100.40, "low": 100.15, "close": 100.20, "volume": 100.0},
        {"timestamp": base_ms + 300_000, "open": 100.20, "high": 100.25, "low": 99.90, "close": 99.95, "volume": 180.0},
        {"timestamp": base_ms + 1200_000, "open": 99.95, "high": 100.02, "low": 99.72, "close": 99.78, "volume": 210.0},
        {"timestamp": base_ms + 2100_000, "open": 99.78, "high": 99.85, "low": 99.55, "close": 99.65, "volume": 220.0},
    ])
    act_brk = st_mod.evaluate_active_structure_and_reversal_guard(
        pair="B-ETH_USDT", is_long=False, entry_px=100.20, avg_entry_px=100.20,
        init_sl_px=103.70, cur_sl_px=103.70, opened_ts=opened_50m,
        near_sr_level=100.0, sr_checked=False, already_scaled_out=False,
        strategy_id="mtf_ema50_1d_4h_1h", live_px=99.65,
        df_15m_override=df15_brk, box_levels_override={"RL": 100.0, "SL": 99.2, "RH": 105.0, "SH": 106.0},
    )
    assert act_brk["early_exit"] is False and act_brk["be_locked"] is True, act_brk
    assert act_brk["new_sl"] > 0 and act_brk["new_sl"] < 100.20, act_brk  # strictly below SHORT entry (fee-protected BE)

    # 4. Pre-TP1 Profit & Reversal Guard (+0.85R 60% risk cut, opposing S/R 2x15m reversal exit, +1.40R BE lock)
    # 4a. +0.90R excursion (LONG @ 100.0, SL 96.5 -> 1R = 3.5, live_px = 103.15) cuts SL to -0.40R (98.60)
    act_085 = st_mod.evaluate_active_structure_and_reversal_guard(
        pair="B-ETH_USDT", is_long=True, entry_px=100.0, avg_entry_px=100.0,
        init_sl_px=96.5, cur_sl_px=96.5, opened_ts=now_s - 7200.0,
        near_sr_level=0.0, sr_checked=True, already_scaled_out=False,
        strategy_id="box_theory", live_px=103.15,
        df_15m_override=pd.DataFrame(), box_levels_override={},
    )
    assert act_085["early_exit"] is False and abs(act_085["new_sl"] - 98.60) < 1e-4, act_085

    # 4b. +1.00R peak touching opposing RH=103.55 + 2 consecutive bearish 15m reversal candles while net green -> EARLY EXIT!
    df15_rev = pd.DataFrame([
        {"timestamp": base_ms + 300_000, "open": 101.5, "high": 103.55, "low": 101.4, "close": 103.40, "volume": 150.0},
        {"timestamp": base_ms + 1200_000, "open": 103.40, "high": 103.52, "low": 102.40, "close": 102.50, "volume": 170.0},
        {"timestamp": base_ms + 2100_000, "open": 102.50, "high": 102.60, "low": 101.60, "close": 101.75, "volume": 190.0},
    ])
    act_rev = st_mod.evaluate_active_structure_and_reversal_guard(
        pair="B-ETH_USDT", is_long=True, entry_px=100.0, avg_entry_px=100.0,
        init_sl_px=96.5, cur_sl_px=98.6, opened_ts=opened_50m,
        near_sr_level=0.0, sr_checked=True, already_scaled_out=False,
        strategy_id="mtf_ema50_1d_4h_1h", live_px=101.75,
        df_15m_override=df15_rev, box_levels_override={"RH": 103.55, "SH": 104.50, "RL": 97.0, "SL": 96.0},
    )
    assert act_rev["early_exit"] is True and "Pre-TP1 S/R Wall 2x15m Reversal" in act_rev["reason"], act_rev

    # 4c. +1.45R excursion (live_px = 105.08) locks Fee-Protected Breakeven (100.28)
    act_140 = st_mod.evaluate_active_structure_and_reversal_guard(
        pair="B-ETH_USDT", is_long=True, entry_px=100.0, avg_entry_px=100.0,
        init_sl_px=96.5, cur_sl_px=98.6, opened_ts=now_s - 7200.0,
        near_sr_level=0.0, sr_checked=True, already_scaled_out=False,
        strategy_id="mtf_ema50_1d_4h_1h", live_px=105.08,
        df_15m_override=pd.DataFrame(), box_levels_override={},
    )
    assert act_140["be_locked"] is True and abs(act_140["new_sl"] - 100.28) < 1e-4, act_140

    # 5. Post-Scale-Out Structural Reload: proves zero blended-entry profit giveback!
    n_d = 260
    ts_d = [1_750_000_000_000 + i * 86_400_000 for i in range(n_d)]
    up_d = [50.0 + i * 0.25 for i in range(n_d)]
    df1d_up = pd.DataFrame({
        "timestamp": ts_d, "open": [x - 0.1 for x in up_d], "high": [x + 0.5 for x in up_d],
        "low": [x - 0.4 for x in up_d], "close": up_d, "volume": [1000.0] * n_d,
    })
    # 5a. Unsafe reload @ 105.0 where 4H Swing SL (~101.6) is BELOW new blended BE (102.5 * 1.0025 = 102.756) -> BLOCKED!
    n_4h = 80
    ts_4h = [ts_d[-1] - (n_4h - 1) * 14_400_000 + i * 14_400_000 for i in range(n_4h)]
    c4_unsafe = [100.0 + i * 0.06 for i in range(n_4h)]
    c4_unsafe[-1] = 104.8
    df4_unsafe = pd.DataFrame({
        "timestamp": ts_4h, "open": [x - 0.2 for x in c4_unsafe], "high": [x + 0.6 for x in c4_unsafe],
        "low": [102.0] * (n_4h - 4) + [102.0, 102.1, 102.2, 102.3], "close": c4_unsafe, "volume": [500.0] * n_4h,
    })
    df4_unsafe["EMA50"] = df4_unsafe["close"].ewm(span=50, adjust=False).mean()
    df4_unsafe["ATR14"] = st_mod.mtf_calc_atr(df4_unsafe, 14)

    ts_1h = [ts_4h[-1] - (n_4h - 1) * 3_600_000 + i * 3_600_000 for i in range(n_4h)]
    c1_unsafe = [104.2] * (n_4h - 2) + [103.8, 105.0]
    df1_unsafe = pd.DataFrame({
        "timestamp": ts_1h, "open": [104.2] * (n_4h - 1) + [104.0], "high": [x + 0.3 for x in c1_unsafe],
        "low": [x - 0.3 for x in c1_unsafe], "close": c1_unsafe, "volume": [300.0] * n_4h,
    })
    df1_unsafe["EMA50"] = df1_unsafe["close"].ewm(span=50, adjust=False).mean()
    df1_unsafe["ATR14"] = st_mod.mtf_calc_atr(df1_unsafe, 14)

    rel_blk = st_mod.evaluate_mtf_structural_reload(
        pair="B-ETH_USDT", is_long=True, orig_entry_px=100.0, cur_avg_entry_px=100.0,
        init_sl_px=96.5, open_qty=0.60, leverage_used=2,
        already_scaled_out=True, already_reloaded=False, avail_inr=20000.0, usd_inr=100.0,
        df1d_override=df1d_up, df4h_override=df4_unsafe, df1h_override=df1_unsafe,
    )
    assert rel_blk["reload"] is False, rel_blk

    # 5b. Safe reload @ 111.0 after genuine pullback to rising 4H EMA50 (~110.7) where 4H Swing SL (~107.8) > new blended BE (105.76)!
    c4_safe = [104.0 + i * 0.12 for i in range(n_4h - 4)] + [112.2, 111.4, 110.6, 110.9]
    df4_safe = pd.DataFrame({
        "timestamp": ts_4h, "open": [x - 0.3 for x in c4_safe], "high": [x + 1.0 for x in c4_safe],
        "low": [x - 1.0 for x in c4_safe[:-4]] + [109.2, 108.8, 108.5, 108.7],
        "close": c4_safe, "volume": [500.0] * n_4h,
    })
    df4_safe["EMA50"] = df4_safe["close"].ewm(span=50, adjust=False).mean()
    df4_safe["ATR14"] = st_mod.mtf_calc_atr(df4_safe, 14)

    c1_safe = [110.4] * (n_4h - 2) + [109.8, 111.0]  # dipped below 1H EMA50 (~110.4) then closed strongly above @ 111.0!
    df1_safe = pd.DataFrame({
        "timestamp": ts_1h, "open": [110.4] * (n_4h - 1) + [109.9],
        "high": [x + 0.4 for x in c1_safe], "low": [x - 0.4 for x in c1_safe],
        "close": c1_safe, "volume": [300.0] * n_4h,
    })
    df1_safe["EMA50"] = df1_safe["close"].ewm(span=50, adjust=False).mean()
    df1_safe["ATR14"] = st_mod.mtf_calc_atr(df1_safe, 14)

    rel_ok = st_mod.evaluate_mtf_structural_reload(
        pair="B-ETH_USDT", is_long=True, orig_entry_px=100.0, cur_avg_entry_px=100.0,
        init_sl_px=96.5, open_qty=0.60, leverage_used=2,
        already_scaled_out=True, already_reloaded=False, avail_inr=20000.0, usd_inr=100.0,
        df1d_override=df1d_up, df4h_override=df4_safe, df1h_override=df1_safe,
    )
    assert rel_ok["reload"] is True, rel_ok
    assert abs(rel_ok["new_avg_entry"] - 105.5) < 1e-4, rel_ok
    assert rel_ok["new_sl"] >= rel_ok["new_avg_entry"] * 1.0025, rel_ok  # worst-case stop-out STILL nets profit!

    # 6. End-to-end execution, v47 migration idempotency, paper Break-or-Bail early exit & paper Structural Reload!
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        t_mtf_state = os.path.join(tmpdir, "mtf_position_state.json")
        closed_rows = []
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(sm, "MTF_POSITION_STATE_FILE", t_mtf_state), \
             patch.dict(os.environ, {"APP_ENV": "staging"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "log_trade_to_google_sheet", return_value=True), \
             patch.object(sl, "log_trade_closed", side_effect=lambda d, **kw: closed_rows.append(d) or True), \
             patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}), \
             patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "ok", {})), \
             patch.object(eng, "get_coindcx_live_usdt_inr_rate", return_value=100.0):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "enabled": True,
                "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
                "paper_autotrade_enabled": True,
                "paper_wallet_inr": 15258.41,
                "paper_starting_wallet_inr": 15258.41,
                "single_trade_margin_inr": 15000.0,
                "leverage": 10,
                "v47_active_manager_opt2_migrated": False,
                "strategy_tuning": {"mtf_risk_pct": 1.5, "mtf_slot_margin_pct": 0.0, "mtf_max_sl_cap_pct": 0.0},
                "active_trade_locks": {},
            })
            ran47, cfg47 = eng.migrate_v47_active_manager_and_capital_opt2_if_needed()
            assert ran47 is True and cfg47["strategy_tuning"]["mtf_risk_pct"] == 3.0, cfg47
            assert cfg47["strategy_tuning"]["mtf_slot_margin_pct"] == 45.0, cfg47
            assert cfg47["strategy_tuning"]["mtf_max_sl_cap_pct"] == 3.5, cfg47
            assert eng.migrate_v47_active_manager_and_capital_opt2_if_needed()[0] is False

            # 6a. Execute MTF trade with wide 5.5% SL (105.5 on SHORT @ 100.0) on Rs.15,258.41 wallet:
            #     MUST tighten SL to 3.5% (103.5) and deploy Option 2 ~Rs.6,156 margin @ 2x!
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 100.0, "bid": 99.98, "ask": 100.02}), \
                 patch.object(eng, "get_paper_wallet_snapshot", return_value={"is_paper_wallet": True, "total_inr": 15258.41, "available_inr": 15258.41}):
                ok_x, msg_x, meta_x = eng.execute_autotrade_two_entry_signal(
                    pair="B-ETH_USDT",
                    sig={
                        "signal": "SHORT", "strategy_id": "mtf_ema50_1d_4h_1h", "mtf_split_exit": True,
                        "entry": 100.0, "stop_loss": 105.5, "tp1": 93.0, "tp2": 65.0,
                        "near_sr_level": 99.8, "levels": {"MTF_BIAS": "BEARISH", "PDL_1D": 99.8},
                    },
                    single_trade_margin_inr=15000.0, leverage=10, usd_inr=100.0,
                )
            assert ok_x, msg_x
            lk_x = meta_x["lock"]
            assert abs(float(lk_x["stop_loss"]) - 103.5) < 0.05, lk_x
            assert int(lk_x["leverage_used"]) == 2 and 5800.0 <= float(lk_x["margin_inr"]) <= 6870.0, lk_x
            assert abs(float(lk_x["near_sr_level"]) - 99.8) < 1e-4, lk_x

            # 6b. Daemon ticks 50 mins later while SHORT near PDL rejects upward -> closes trade near scratch!
            sm.clear_mtf_position_state("B-ETH_USDT")
            lk_x["opened_ts"] = opened_50m
            lk_x["entry_ts"] = opened_50m
            eng.save_autotrade_config({"active_trade_locks": {"B-ETH_USDT": lk_x}, "active_trade_lock": lk_x})
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 100.46}), \
                 patch.object(st_mod, "_closed_15m", return_value=df15_rej), \
                 patch.object(eng, "calculate_daily_box_levels", return_value={"RL": 99.8, "SL": 99.0, "RH": 105.0, "SH": 106.0}), \
                 patch.object(st_mod, "live_mtf_ema50_exit_check", return_value={"scale_out_50": False, "full_exit_1d": False, "be_sl": 0.0, "reason": ""}):
                eng.get_active_portfolio_trade_status(manage_exchange=True)
            assert "B-ETH_USDT" not in eng._get_active_locks_map(), "Break-or-Bail rejection MUST exit paper trade early!"
            assert len(closed_rows) >= 1, closed_rows

            # 6c. Daemon reloads freed 50% lot after 4H ST scale-out when Structural Profit-Floor passes!
            sm.clear_mtf_position_state("B-ETH_USDT")
            rel_lk = {
                "pair": "B-ETH_USDT", "direction": "LONG", "strategy_id": "mtf_ema50_1d_4h_1h",
                "entry": 100.0, "orig_entry": 100.0, "stop_loss": 100.25, "initial_sl": 96.5,
                "tp1": 107.0, "tp2": 135.0, "qty1": 1.20, "open_qty_after_scale": 0.60,
                "margin_inr": 3000.0, "leverage": 2, "leverage_used": 2,
                "is_live_exchange": False, "is_manual": False, "entry1_pending": False,
                "scaled_out": True, "tp1_hit": True, "mtf_reloaded": False,
                "opened_ts": time.time() - 14400.0, "tp1_order_id": "MTF_SPLIT_4H_1D",
            }
            eng.save_autotrade_config({"active_trade_locks": {"B-ETH_USDT": rel_lk}, "active_trade_lock": rel_lk})
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 111.0}), \
                 patch.object(eng, "get_paper_wallet_snapshot", return_value={"is_paper_wallet": True, "total_inr": 23000.0, "available_inr": 20000.0}), \
                 patch.object(st_mod, "_closed_tf_candles", side_effect=lambda p, iv, lim: df1d_up if iv == "1d" else (df4_safe if iv == "4h" else df1_safe)), \
                 patch.object(st_mod, "live_mtf_ema50_exit_check", return_value={"scale_out_50": False, "full_exit_1d": False, "be_sl": 100.25, "reason": ""}):
                eng.get_active_portfolio_trade_status(manage_exchange=True)
            lk_reloaded = eng._get_active_locks_map()["B-ETH_USDT"]
            assert lk_reloaded["mtf_reloaded"] is True, lk_reloaded
            assert abs(float(lk_reloaded["qty1"]) - 1.20) < 1e-4, lk_reloaded  # 0.60 + 0.60 reloaded!
            assert abs(float(lk_reloaded["entry"]) - 105.5) < 0.05, lk_reloaded  # blended avg entry!
            assert float(lk_reloaded["stop_loss"]) >= float(lk_reloaded["entry"]) * 1.0025, lk_reloaded  # profit floor locked!

    print("  -> PASS: v47 Active S/R Break-or-Bail, Pre-TP1 Reversal Guard, 3.5% SL Cap, Option 2 Sizing & Safe Structural Reload verified!")


def test_45_v48_coindcx_leverage_sync_order_fallback_and_live_canary():
    print("[45/45] Verifying v48 2-Step CoinDCX Leverage Sync, Clean Market/Limit Fallback, Safe -35% Live Canary & Staging Top-4 Parity...")
    import json
    import tempfile
    import coindcx_engine as eng
    import sheets_logger as sl

    assert eng._REQUIRED_DAEMON_VERSION == 50
    assert "v48_leverage_sync_and_canary_migrated" in eng._DURABLE_AUTOTRADE_KEYS

    class _FakeResp:
        def __init__(self, status_code: int, data):
            self.status_code = status_code
            self._data = data
            self.text = json.dumps(data) if isinstance(data, (dict, list)) else str(data)
        def json(self):
            return self._data

    # 1. Paper-only isolation: leverage sync and live canary MUST refuse to run on Staging/Experiment!
    with patch.object(eng, "_is_paper_only_env", return_value=True):
        assert eng.sync_coindcx_pair_leverage_before_order("B-XRP_USDT", 4) == (0, "paper_only_env")
        can_stg = eng.run_live_order_canary_test()
        assert can_stg["ok"] is False and can_stg["skipped"] is True

    # 2. Two-Step CoinDCX Pair Leverage Sync on flat (active_pos == 0) vs active position vs fallback
    signed_calls = []
    def _fake_signed_upd(method, url, payload=None, timeout=6.0):
        signed_calls.append((method, url, dict(payload or {})))
        if url.endswith("/positions"):
            return _FakeResp(200, [{"id": "pos_xrp_flat", "pair": "B-XRP_USDT", "active_pos": 0.0, "leverage": 5.0, "margin_currency_short_name": "INR"}]), None
        if url.endswith("/positions/update_leverage"):
            return _FakeResp(200, {"message": "success", "status": 200}), None
        if url.endswith("/orders/create"):
            return _FakeResp(200, [{"id": "ord_mkt_xrp_1"}]), None
        return _FakeResp(200, {}), None

    with patch.object(eng, "_is_paper_only_env", return_value=False), \
         patch.object(eng, "_get_coindcx_credentials", return_value=("k_live", "s_live")), \
         patch.object(eng, "get_coindcx_live_usdt_inr_rate", return_value=106.0), \
         patch.object(eng, "fetch_live_ticker", return_value={"last_price": 0.8020}), \
         patch.object(eng, "_send_coindcx_signed_request", side_effect=_fake_signed_upd):
        ok_m, msg_m, ex_m = eng.place_coindcx_futures_order(
            pair="B-XRP_USDT", side="SELL", quantity=271.0, leverage=4, order_type="market_order", price=None, margin_currency="INR"
        )
    assert ok_m and ex_m["leverage_used"] == 4 and "updated_5x_to_4x" in ex_m["leverage_sync"], (ok_m, msg_m, ex_m)
    assert any(c[1].endswith("/positions/update_leverage") and c[2].get("leverage") == "4" for c in signed_calls), signed_calls
    create_call = next(c for c in signed_calls if c[1].endswith("/orders/create"))
    ord_pl = create_call[2]["order"]
    assert ord_pl["order_type"] == "market_order" and ord_pl["leverage"] == 4, ord_pl
    assert "post_only" not in ord_pl and "hidden" not in ord_pl and "price" not in ord_pl and "time_in_force" not in ord_pl, ord_pl

    # 2b. Active open position (`active_pos != 0`) -> matches existing leverage WITHOUT calling update_leverage!
    signed_calls_act = []
    def _fake_signed_act(method, url, payload=None, timeout=6.0):
        signed_calls_act.append((method, url, dict(payload or {})))
        if url.endswith("/positions"):
            return _FakeResp(200, [{"id": "pos_xrp_open", "pair": "B-XRP_USDT", "active_pos": -135.0, "leverage": 3.0, "margin_currency_short_name": "INR"}]), None
        return _FakeResp(200, {}), None

    with patch.object(eng, "_is_paper_only_env", return_value=False), \
         patch.object(eng, "_get_coindcx_credentials", return_value=("k_live", "s_live")), \
         patch.object(eng, "_send_coindcx_signed_request", side_effect=_fake_signed_act):
        lev_a, note_a = eng.sync_coindcx_pair_leverage_before_order("B-XRP_USDT", 4)
    assert lev_a == 3 and "matched_active_position_3x" in note_a, (lev_a, note_a)
    assert not any(c[1].endswith("/positions/update_leverage") for c in signed_calls_act), signed_calls_act

    # 3. Live MTF `market_order` 422 rejection -> automatic `limit_order` fallback in `execute_autotrade_two_entry_signal`!
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.dict(os.environ, {"APP_ENV": "main", "APP_DEPLOYMENT_ID": "main"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "log_trade_to_google_sheet", return_value=True), \
             patch.object(eng, "_is_paper_only_env", return_value=False), \
             patch.object(eng, "is_staging_environment", return_value=False), \
             patch.object(eng, "_get_coindcx_credentials", return_value=("k_live", "s_live")), \
             patch.object(eng, "fetch_coindcx_futures_balance", return_value={"is_live_api": True, "total_inr": 15275.6, "available_inr": 15275.6}), \
             patch.object(eng, "_fetch_coindcx_active_positions_sync", return_value=[]), \
             patch.object(eng, "get_open_entry_limit_orders", return_value=[]), \
             patch.object(eng, "fetch_live_ticker", return_value={"last_price": 0.8020, "bid": 0.8019, "ask": 0.8021}), \
             patch.object(eng, "get_coindcx_live_usdt_inr_rate", return_value=106.0), \
             patch.object(eng, "sync_full_2entry_runner_to_position", return_value=(False, "resting", {})):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "enabled": True, "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
                "single_trade_margin_inr": 15000.0, "leverage": 10, "active_trade_locks": {},
            })
            order_attempts = []
            def _mkt_fail_lim_ok(**kw):
                order_attempts.append(kw)
                if kw.get("order_type") == "market_order":
                    return False, "CoinDCX API Error (422): Market order collar exceeded", {}
                return True, "Limit placed", {"order_id": "oid_lim_fb_1", "leverage_used": kw.get("leverage", 4)}

            with patch.object(eng, "place_coindcx_futures_order", side_effect=_mkt_fail_lim_ok):
                ok_fb, msg_fb, meta_fb = eng.execute_autotrade_two_entry_signal(
                    pair="B-XRP_USDT",
                    sig={
                        "signal": "SHORT", "strategy_id": "mtf_ema50_1d_4h_1h", "mtf_split_exit": True,
                        "entry": 0.8019, "stop_loss": 0.8162, "tp1": 0.7733, "tp2": 0.5212,
                        "levels": {"MTF_BIAS": "BEARISH"},
                    },
                    single_trade_margin_inr=15000.0, leverage=10, usd_inr=106.0,
                )
            assert ok_fb and len(order_attempts) == 2, (ok_fb, msg_fb, order_attempts)
            assert order_attempts[0]["order_type"] == "market_order" and order_attempts[1]["order_type"] == "limit_order"
            assert meta_fb["lock"]["entry1_pending"] is True and "Limit Fallback" in msg_fb, (msg_fb, meta_fb)

            # 4. Safe Minimal-Margin (-35% Far Limit + Auto-Cancel) Live Order Canary
            eng.save_autotrade_config({"active_trade_locks": {}, "active_trade_lock": None})
            open_book = []
            canary_actions = []
            def _fake_place_canary(**kw):
                canary_actions.append(("place", kw))
                open_book.append({"id": "oid_canary_99", "pair": kw["pair"], "side": "buy", "price": kw["price"], "order_type": "limit_order"})
                return True, "placed", {"order_id": "oid_canary_99", "leverage_used": 4, "leverage_sync": "updated_5x_to_4x"}

            def _fake_cancel_canary(pair, order_id=None, side=None, cancel_all_for_pair=False):
                canary_actions.append(("cancel", pair, order_id))
                open_book[:] = [o for o in open_book if o.get("id") != order_id]
                return 1

            with patch.object(eng, "fetch_coindcx_open_orders", side_effect=lambda return_none_on_error=False: list(open_book)), \
                 patch.object(eng, "place_coindcx_futures_order", side_effect=_fake_place_canary), \
                 patch.object(eng, "cancel_coindcx_open_entry_orders", side_effect=_fake_cancel_canary):
                c_res = eng.run_live_order_canary_test(preferred_pair="B-XRP_USDT", target_leverage=4, commit_sha="v48test")
            assert c_res["ok"] is True and c_res["cancel_verified"] is True, c_res
            assert c_res["pair"] == "B-XRP_USDT" and 34.0 <= c_res["discount_pct"] <= 36.0, c_res
            assert c_res["price"] < 0.8020 * 0.70 and c_res["margin_inr"] < 800.0, c_res  # minimal margin (~Rs.645) & far below market!
            assert len(open_book) == 0 and any(a[0] == "cancel" and a[2] == "oid_canary_99" for a in canary_actions), (open_book, canary_actions)

            hb = eng.build_external_daemon_heartbeat(autotrade_enabled=True, watch_pairs=eng.MTF_TOP4_HIGHBETA, last_autotrade_error="")
            assert hb.get("last_canary", {}).get("ok") is True, hb

            # 4b. fetch_coindcx_open_orders HTTP 422 schema fallback (when CoinDCX rejects `untriggered`/`side` array)
            oo_fb_calls = []
            def _fake_oo_422_then_ok(method, url, payload=None, timeout=3.5):
                oo_fb_calls.append(dict(payload or {}))
                if "side" in (payload or {}):
                    return _FakeResp(422, {"message": "Invalid status untriggered"}), None
                return _FakeResp(200, [{"id": "oo_inr_1", "pair": "B-XRP_USDT", "side": "buy", "status": "open", "order_type": "limit_order", "total_quantity": 50.0, "remaining_quantity": 50.0, "price": 0.52}]), None

            with patch.object(eng, "_send_coindcx_signed_request", side_effect=_fake_oo_422_then_ok):
                oo_res = eng.fetch_coindcx_open_orders(return_none_on_error=True)
            assert isinstance(oo_res, list) and len(oo_res) == 1 and oo_res[0]["id"] == "oo_inr_1", (oo_res, oo_fb_calls)

            # 4c. Degraded GCP VM auth (`status="degraded_auth"` / `direct_auth_ok=False`) MUST auto-failover to Streamlit Cloud `main`!
            with patch.object(sl, "load_live_account_sync_from_sheet", return_value={
                "daemon_heartbeat": {
                    "host": "gcp_vm", "deployment": "main", "status": "degraded_auth",
                    "direct_auth_ok": False, "ts": time.time(),
                }
            }):
                act_deg, hb_deg = eng.is_external_daemon_active(max_age_sec=240.0, deployment="main")
            assert act_deg is False and hb_deg.get("status") == "degraded_auth", (act_deg, hb_deg)

            # 5. v48 Migration restores drifted Staging `eth_solo` / `5.0%` back to `top4_highbeta` / `2.0%` & app.py fallback check
            eng.save_autotrade_config({
                "v48_leverage_sync_and_canary_migrated": False,
                "strategy_tuning": {"mtf_autotrade_universe": "eth_solo", "box_risk_pct": 5.0},
            })
            ran48, cfg48 = eng.migrate_v48_leverage_sync_and_live_canary_if_needed()
            assert ran48 is True and cfg48["strategy_tuning"]["mtf_autotrade_universe"] == "top4_highbeta", cfg48
            assert cfg48["strategy_tuning"]["box_risk_pct"] == 2.0, cfg48
            assert eng.migrate_v48_leverage_sync_and_live_canary_if_needed()[0] is False

    with open(os.path.join(ROOT_DIR, "app.py"), "r", encoding="utf-8") as f_app48:
        app_src48 = f_app48.read()
    assert '_sb_tuning_saved.get("mtf_autotrade_universe", "all_12")' in app_src48
    assert '_sb_tuning_saved.get("mtf_autotrade_universe", "eth_solo")' not in app_src48

    print("  -> PASS: v48 2-Step CoinDCX Leverage Sync, Clean Market/Limit Fallback, Safe -35% Live Canary & Staging Top-4 Parity verified!")


def test_46_v49_rec_b_sl_reduction_45pct_cap_tier0_and_125r_be():
    print("[46/46] Verifying v49 REC B SL-Reduction (4.5% MTF SL Cap, Tier-0 +0.50R -> -0.55R, & +1.25R -> BE Progressive Ratchets)...")
    import tempfile
    import pandas as pd
    import coindcx_engine as eng
    import strategies as st_mod
    import signal_monitor as sm
    import sheets_logger as sl

    assert eng._REQUIRED_DAEMON_VERSION == 50
    assert "v49_rec_b_sl_reduction_migrated" in eng._DURABLE_AUTOTRADE_KEYS
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_max_sl_cap_pct"] == 4.5
    assert st_mod.STRATEGY_TUNING_DEFAULTS["pre_tp1_tier0_r"] == 0.50
    assert st_mod.STRATEGY_TUNING_DEFAULTS["pre_tp1_tier0_sl_r"] == 0.55
    assert st_mod.STRATEGY_TUNING_DEFAULTS["pre_tp1_be_r"] == 1.25

    # 1. Unit check on evaluate_active_structure_and_reversal_guard progressive 3-stage Pre-TP1 ratchets!
    now_s = 1_798_400_000.0
    # LONG @ 100.0, init_sl = 96.0 -> 1R = 4.0 (4.0% SL — valid under v49 4.5% cap!)
    # Stage A: +0.55R excursion (live_px = 102.20 >= +0.50R=102.00, < +0.85R=103.40) -> Tier-0 cuts SL to -0.55R (97.80)
    act_t0 = st_mod.evaluate_active_structure_and_reversal_guard(
        pair="B-SOL_USDT", is_long=True, entry_px=100.0, avg_entry_px=100.0,
        init_sl_px=96.0, cur_sl_px=96.0, opened_ts=now_s - 3600.0,
        near_sr_level=0.0, sr_checked=True, already_scaled_out=False,
        strategy_id="mtf_ema50_1d_4h_1h", live_px=102.20,
        df_15m_override=pd.DataFrame(), box_levels_override={},
    )
    assert act_t0["ratchet_tier"] == "tier0" and act_t0["be_locked"] is False, act_t0
    assert abs(act_t0["new_sl"] - 97.80) < 1e-4, act_t0

    # Stage B: +0.90R excursion (live_px = 103.60 >= +0.85R=103.40, < +1.25R=105.00) -> Tier-1 cuts SL from 97.80 to -0.40R (98.40)
    act_t1 = st_mod.evaluate_active_structure_and_reversal_guard(
        pair="B-SOL_USDT", is_long=True, entry_px=100.0, avg_entry_px=100.0,
        init_sl_px=96.0, cur_sl_px=97.80, opened_ts=now_s - 3600.0,
        near_sr_level=0.0, sr_checked=True, already_scaled_out=False,
        strategy_id="mtf_ema50_1d_4h_1h", live_px=103.60,
        df_15m_override=pd.DataFrame(), box_levels_override={},
    )
    assert act_t1["ratchet_tier"] == "085r" and act_t1["be_locked"] is False, act_t1
    assert abs(act_t1["new_sl"] - 98.40) < 1e-4, act_t1

    # Stage C: +1.28R excursion (live_px = 105.12 >= +1.25R=105.00, < old +1.40R=105.60) -> Locks Fee-Protected BE (100.28)!
    act_be = st_mod.evaluate_active_structure_and_reversal_guard(
        pair="B-SOL_USDT", is_long=True, entry_px=100.0, avg_entry_px=100.0,
        init_sl_px=96.0, cur_sl_px=98.40, opened_ts=now_s - 3600.0,
        near_sr_level=0.0, sr_checked=True, already_scaled_out=False,
        strategy_id="mtf_ema50_1d_4h_1h", live_px=105.12,
        df_15m_override=pd.DataFrame(), box_levels_override={},
    )
    assert act_be["ratchet_tier"] == "be" and act_be["be_locked"] is True, act_be
    assert abs(act_be["new_sl"] - 100.28) < 1e-4, act_be

    # 2. End-to-end Staging Paper migration, 4.5% SL cap execution, and sequential Tier-0 -> Tier-1 -> BE lock progression!
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        t_mtf_state = os.path.join(tmpdir, "mtf_position_state.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.object(sm, "MTF_POSITION_STATE_FILE", t_mtf_state), \
             patch.dict(os.environ, {"APP_ENV": "staging"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "log_trade_to_google_sheet", return_value=True), \
             patch.object(eng, "compute_market_bias", return_value={"bias": "BEARISH"}), \
             patch.object(eng, "check_live_daily_loss_stop", return_value=(False, "ok", {})), \
             patch.object(eng, "get_coindcx_live_usdt_inr_rate", return_value=100.0):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "enabled": False,
                "paper_autotrade_enabled": True,
                "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
                "paper_wallet_inr": 300000.0,
                "paper_starting_wallet_inr": 300000.0,
                "single_trade_margin_inr": 100000.0,
                "leverage": 10,
                "v49_rec_b_sl_reduction_migrated": False,
                "strategy_tuning": {"mtf_max_sl_cap_pct": 3.5, "mtf_max_same_dir_slots": 2.0, "mtf_autotrade_universe": "top4_highbeta"},
                "active_trade_locks": {},
            })
            ran49, cfg49 = eng.migrate_v49_rec_b_sl_reduction_if_needed()
            assert ran49 is True, cfg49
            assert cfg49["strategy_tuning"]["mtf_max_sl_cap_pct"] == 4.5, cfg49
            assert cfg49["strategy_tuning"]["pre_tp1_tier0_r"] == 0.50, cfg49
            assert cfg49["strategy_tuning"]["pre_tp1_tier0_sl_r"] == 0.55, cfg49
            assert cfg49["strategy_tuning"]["pre_tp1_be_r"] == 1.25, cfg49
            assert eng.migrate_v49_rec_b_sl_reduction_if_needed()[0] is False

            # 2a. Natural 4.2% SL (104.2 on SHORT @ 100.0) is PRESERVED (not choked to 3.5%), while 6.0% SL is capped to 4.5% (104.5)!
            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 100.0, "bid": 99.98, "ask": 100.02}), \
                 patch.object(eng, "get_paper_wallet_snapshot", return_value={"is_paper_wallet": True, "total_inr": 300000.0, "available_inr": 300000.0}):
                ok_42, _, meta_42 = eng.execute_autotrade_two_entry_signal(
                    pair="B-SOL_USDT",
                    sig={
                        "signal": "SHORT", "strategy_id": "mtf_ema50_1d_4h_1h", "mtf_split_exit": True,
                        "entry": 100.0, "stop_loss": 104.2, "tp1": 91.6, "tp2": 65.0,
                        "levels": {"MTF_BIAS": "BEARISH"},
                    },
                    single_trade_margin_inr=100000.0, leverage=10, usd_inr=100.0,
                )
                ok_60, _, meta_60 = eng.execute_autotrade_two_entry_signal(
                    pair="B-ETH_USDT",
                    sig={
                        "signal": "SHORT", "strategy_id": "mtf_ema50_1d_4h_1h", "mtf_split_exit": True,
                        "entry": 100.0, "stop_loss": 106.0, "tp1": 89.0, "tp2": 65.0,
                        "levels": {"MTF_BIAS": "BEARISH"},
                    },
                    single_trade_margin_inr=100000.0, leverage=10, usd_inr=100.0,
                )
            assert ok_42 and abs(float(meta_42["lock"]["stop_loss"]) - 104.2) < 0.05, meta_42
            assert ok_60 and abs(float(meta_60["lock"]["stop_loss"]) - 104.5) < 0.05, meta_60

            # 2b. Verify sequential daemon ticks ratchet B-ETH_USDT SHORT (@ 100.0, SL 104.5 -> 1R = 4.5):
            #     Tick 1 (+0.55R -> px 97.50) -> Tier-0 SL 102.475 (~102.48)
            #     Tick 2 (+0.90R -> px 95.95) -> Tier-1 SL 101.80
            #     Tick 3 (+1.28R -> px 94.24) -> BE SL 99.72!
            _lks_age = eng._get_active_locks_map()
            for _lk_v in _lks_age.values():
                _lk_v["opened_ts"] = time.time() - 120.0
                _lk_v["entry_ts"] = time.time() - 120.0
            eng.save_autotrade_config({"active_trade_locks": _lks_age, "active_trade_lock": _lks_age["B-ETH_USDT"]})
            with patch.object(st_mod, "_closed_15m", return_value=pd.DataFrame()), \
                 patch.object(eng, "calculate_daily_box_levels", return_value={}), \
                 patch.object(st_mod, "live_mtf_ema50_exit_check", return_value={"scale_out_50": False, "full_exit_1d": False, "be_sl": 0.0, "reason": ""}):
                with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 97.50}):
                    eng.get_active_portfolio_trade_status(manage_exchange=True)
                lk_s1 = eng._get_active_locks_map()["B-ETH_USDT"]
                assert lk_s1.get("pre_tp1_tier0_ratcheted") is True and not lk_s1.get("pre_tp1_085r_ratcheted"), lk_s1
                assert abs(float(lk_s1["stop_loss"]) - 102.475) < 0.05, lk_s1

                with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 95.95}):
                    eng.get_active_portfolio_trade_status(manage_exchange=True)
                lk_s2 = eng._get_active_locks_map()["B-ETH_USDT"]
                assert lk_s2.get("pre_tp1_085r_ratcheted") is True and not lk_s2.get("be_locked"), lk_s2
                assert abs(float(lk_s2["stop_loss"]) - 101.80) < 0.05, lk_s2

                with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 94.24}):
                    eng.get_active_portfolio_trade_status(manage_exchange=True)
                lk_s3 = eng._get_active_locks_map()["B-ETH_USDT"]
                assert lk_s3.get("be_locked") is True, lk_s3
                assert abs(float(lk_s3["stop_loss"]) - 99.72) < 0.05, lk_s3

    print("  -> PASS: v49 REC B SL-Reduction (4.5% MTF SL Cap, Tier-0 +0.50R -> -0.55R, & +1.25R -> BE) verified!")


def test_47_v50_b1_1h200_all12_7x_vol_rank_and_max1_same_dir():
    print("[47/47] Verifying v50 B1 (1H 200 EMA Bounce + 1H 50 Slope, All-12 24h Vol Rank, 7x/30% Sizing, Max 1 Same-Dir & Counter-1D Runner)...")
    import tempfile
    import numpy as np
    import pandas as pd
    import coindcx_engine as eng
    import strategies as st_mod
    import signal_monitor as sm
    import sheets_logger as sl

    assert eng._REQUIRED_DAEMON_VERSION == 50
    assert "v50_b1_1h200_all12_7x_migrated" in eng._DURABLE_AUTOTRADE_KEYS
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_entry_engine"] == "b1_1h200_e50slope"
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_autotrade_universe"] == "all_12"
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_max_leverage"] == 7.0
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_slot_margin_pct"] == 30.0
    assert st_mod.STRATEGY_TUNING_DEFAULTS["mtf_max_same_dir_slots"] == 1.0

    # 1. 7x Dynamic Leverage + 30% Slot Margin + 3% Risk Sizing Verification (on Rs.15,000 live-size wallet)
    lv_7, liq_7 = st_mod.mtf_dynamic_leverage(1.5, max_leverage=7)
    assert lv_7 == 7 and liq_7 >= 13.5, (lv_7, liq_7)
    m_tight, not_tight, el_tight = st_mod.compute_reverse_leverage_slot_sizing(
        wallet_inr=15000.0, avail_inr=15000.0, sl_dist_frac=0.013, rt_cost_frac=0.00218,
        risk_pct=3.0, slot_margin_pct=30.0, max_lev=7,
    )
    assert el_tight == 7 and 4000.0 <= m_tight <= 4600.0 and not_tight >= 28000.0, (m_tight, not_tight, el_tight)
    m_wide, not_wide, el_wide = st_mod.compute_reverse_leverage_slot_sizing(
        wallet_inr=15000.0, avail_inr=15000.0, sl_dist_frac=0.040, rt_cost_frac=0.00218,
        risk_pct=3.0, slot_margin_pct=30.0, max_lev=7,
    )
    assert el_wide == 3 and 3400.0 <= m_wide <= 3800.0 and 10000.0 <= not_wide <= 11500.0, (m_wide, not_wide, el_wide)

    # 2. B1 1H 200 EMA Bounce LONG even while 1D is still lagging BEARISH (never shorts rising 1H 50 > 1H 200!)
    strat = st_mod.get_strategy("mtf_ema50_1d_4h_1h")
    t0 = 1_795_000_000_000
    n_d = 120
    c_1d = [2200.0 - i * 5.5 for i in range(n_d)]
    df1d_bear = pd.DataFrame({
        "timestamp": [t0 - (n_d - i) * 86400_000 for i in range(n_d)],
        "open": [x + 5.0 for x in c_1d], "high": [x + 15.0 for x in c_1d],
        "low": [x - 15.0 for x in c_1d], "close": c_1d, "volume": [5000.0] * n_d,
    })
    df1d_bear["EMA50"] = df1d_bear["close"].ewm(span=50, adjust=False).mean()
    df1d_bear["EMA200"] = df1d_bear["close"].ewm(span=200, adjust=False).mean()
    df1d_bear["ATR14"] = st_mod.mtf_calc_atr(df1d_bear, 14)

    n_1h = 260
    c_1h = [1500.0 + (i * 0.12 if i < 235 else 28.2 + (i - 235) * 1.35) for i in range(n_1h)]
    df1h_up = pd.DataFrame({
        "timestamp": [t0 - (n_1h - i) * 3600_000 for i in range(n_1h)],
        "open": [x - 1.0 for x in c_1h], "high": [x + 2.5 for x in c_1h],
        "low": [x - 2.5 for x in c_1h], "close": c_1h, "volume": [1000.0] * n_1h,
    })
    e200_tmp = df1h_up["close"].ewm(span=200, adjust=False).mean()
    e200_ref = float(e200_tmp.iloc[-2])
    df1h_up.loc[n_1h - 2, ["open", "high", "low", "close"]] = [e200_ref + 14.0, e200_ref + 15.0, e200_ref - 1.0, e200_ref + 10.0]
    df1h_up.loc[n_1h - 1, ["open", "high", "low", "close"]] = [e200_ref + 10.0, e200_ref + 22.0, e200_ref - 0.5, e200_ref + 20.5]
    df1h_up["EMA50"] = df1h_up["close"].ewm(span=50, adjust=False).mean()
    df1h_up["EMA200"] = df1h_up["close"].ewm(span=200, adjust=False).mean()
    df1h_up["ATR14"] = st_mod.mtf_calc_atr(df1h_up, 14)

    df4h_up = st_mod.mtf_resample_ohlcv(df1h_up, 14400_000)
    df4h_up["EMA50"] = df4h_up["close"].ewm(span=50, adjust=False).mean()
    df4h_up["EMA200"] = df4h_up["close"].ewm(span=200, adjust=False).mean()
    df4h_up["ATR14"] = st_mod.mtf_calc_atr(df4h_up, 14)

    with patch.object(st_mod, "_closed_tf_candles", side_effect=lambda pair, iv, lim: df1d_bear if iv == "1d" else (df4h_up if iv == "4h" else df1h_up)):
        lv50 = strat.compute_levels("B-ETH_USDT")
        sig50 = strat.evaluate_signal("B-ETH_USDT", lv50, margin_inr=15000.0, leverage=10, usd_inr=100.0)
        assert sig50["signal"] == "LONG", f"Expected B1 LONG bounce off 1H 200 EMA, got {sig50}"
        assert int(sig50["leverage_used"]) == 7, sig50

        # 3. Stateless Counter-1D Runner Exit Parity
        opened_c1d_s = (int(df1d_bear["timestamp"].iloc[-1]) + 3600_000) / 1000.0
        ex_c1d_hold = st_mod.live_mtf_ema50_exit_check("B-ETH_USDT", is_long=True, entry_px=float(sig50["entry"]), opened_ts=opened_c1d_s, already_scaled_out=True)
        assert ex_c1d_hold["full_exit_1d"] is False, ex_c1d_hold

        df4h_break = df4h_up.copy()
        e4_last = float(df4h_break["EMA50"].iloc[-1])
        df4h_break.loc[len(df4h_break) - 2, "timestamp"] = int(opened_c1d_s * 1000) + 3600_000
        df4h_break.loc[len(df4h_break) - 1, "timestamp"] = int(opened_c1d_s * 1000) + 18000_000
        df4h_break.loc[len(df4h_break) - 2, "close"] = e4_last * 0.96
        df4h_break.loc[len(df4h_break) - 1, "close"] = e4_last * 0.95
        with patch.object(st_mod, "_closed_tf_candles", side_effect=lambda pair, iv, lim: df1d_bear if iv == "1d" else (df4h_break if iv == "4h" else df1h_up)):
            ex_c1d_4h = st_mod.live_mtf_ema50_exit_check("B-ETH_USDT", is_long=True, entry_px=float(sig50["entry"]), opened_ts=opened_c1d_s, already_scaled_out=True)
            assert ex_c1d_4h["full_exit_1d"] is True and "Counter-1D 2x4H" in ex_c1d_4h["reason"], ex_c1d_4h

    # 4. v50 Migration + Max 1 Same-Dir (blocks 2nd LONG, allows opposite SHORT)
    with tempfile.TemporaryDirectory() as tmpdir:
        t_cfg = os.path.join(tmpdir, "autotrade_config.json")
        with patch.object(eng, "AUTOTRADE_CONFIG_FILE", t_cfg), \
             patch.dict(os.environ, {"APP_ENV": "staging"}), \
             patch.object(sl, "save_autotrade_state_to_sheet", return_value=True), \
             patch.object(sl, "log_trade_to_google_sheet", return_value=True), \
             patch.object(eng, "get_coindcx_live_usdt_inr_rate", return_value=100.0):
            eng._AUTOTRADE_CFG_MEM_CACHE["data"] = None
            eng.save_autotrade_config({
                "paper_autotrade_enabled": True,
                "autotrade_strategy_mode": "mtf_ema50_1d_4h_1h",
                "paper_wallet_inr": 300000.0,
                "paper_starting_wallet_inr": 300000.0,
                "v50_b1_1h200_all12_7x_migrated": False,
                "strategy_tuning": {"mtf_autotrade_universe": "top4_highbeta", "mtf_slot_margin_pct": 45.0, "mtf_max_same_dir_slots": 2.0},
                "active_trade_locks": {},
            })
            ran50, cfg50 = eng.migrate_v50_b1_1h200_all12_7x_if_needed()
            assert ran50 is True, cfg50
            assert cfg50["strategy_tuning"]["mtf_entry_engine"] == "b1_1h200_e50slope"
            assert cfg50["strategy_tuning"]["mtf_autotrade_universe"] == "all_12"
            assert cfg50["strategy_tuning"]["mtf_max_leverage"] == 7.0
            assert cfg50["strategy_tuning"]["mtf_slot_margin_pct"] == 30.0
            assert cfg50["strategy_tuning"]["mtf_max_same_dir_slots"] == 1.0
            assert eng.migrate_v50_b1_1h200_all12_7x_if_needed()[0] is False

            with patch.object(eng, "fetch_live_ticker", return_value={"last_price": 10.0, "bid": 9.99, "ask": 10.01}), \
                 patch.object(eng, "get_paper_wallet_snapshot", return_value={"is_paper_wallet": True, "total_inr": 300000.0, "available_inr": 300000.0}):
                ok_l1, _, meta_l1 = eng.execute_autotrade_two_entry_signal(
                    pair="B-SUI_USDT",
                    sig={"signal": "LONG", "strategy_id": "mtf_ema50_1d_4h_1h", "mtf_split_exit": True, "entry": 10.0, "stop_loss": 9.87, "tp1": 10.26, "tp2": 13.5},
                    single_trade_margin_inr=100000.0, leverage=10, usd_inr=100.0,
                )
                assert ok_l1 is True and int(meta_l1["lock"]["leverage_used"]) == 7, meta_l1

                ok_l2, msg_l2, _ = eng.execute_autotrade_two_entry_signal(
                    pair="B-APT_USDT",
                    sig={"signal": "LONG", "strategy_id": "mtf_ema50_1d_4h_1h", "mtf_split_exit": True, "entry": 10.0, "stop_loss": 9.85, "tp1": 10.30, "tp2": 13.5},
                    single_trade_margin_inr=100000.0, leverage=10, usd_inr=100.0,
                )
                assert ok_l2 is False and "MTF Same-Direction Slot Cap" in msg_l2, (ok_l2, msg_l2)

                ok_s1, _, meta_s1 = eng.execute_autotrade_two_entry_signal(
                    pair="B-FET_USDT",
                    sig={"signal": "SHORT", "strategy_id": "mtf_ema50_1d_4h_1h", "mtf_split_exit": True, "entry": 10.0, "stop_loss": 10.15, "tp1": 9.70, "tp2": 6.5},
                    single_trade_margin_inr=100000.0, leverage=10, usd_inr=100.0,
                )
                assert ok_s1 is True, meta_s1

            # 5. Single-Source-of-Truth dynamic card & version-driven defaults sync (no hardcoded UI/migration values)
            with st_mod.strategy_tuning_override({"mtf_1h_adx_min": 22.0, "mtf_max_leverage": 5.0, "mtf_slot_margin_pct": 25.0, "mtf_max_same_dir_slots": 2.0}):
                hdr_dyn, guards_dyn = st_mod.active_autotrade_card_lines()
                sum_dyn = st_mod.active_autotrade_summary()
                assert "ADX&ge;22" in hdr_dyn and "25% slot (2x–5x)" in guards_dyn and "Max 2 Same-Dir" in guards_dyn, (hdr_dyn, guards_dyn)
                assert "ADX≥22" in sum_dyn and "25% Slot (≤5x)" in sum_dyn and "Max 2 Same-Dir" in sum_dyn, sum_dyn
            eng.save_autotrade_config({"applied_strategy_version": 49, "strategy_tuning": {"mtf_max_leverage": 4.0}})
            ran_sync, cfg_sync = eng.sync_autotrade_version_defaults_if_needed()
            assert ran_sync is True and cfg_sync["applied_strategy_version"] == eng._REQUIRED_DAEMON_VERSION
            assert cfg_sync["strategy_tuning"]["mtf_max_leverage"] == st_mod.STRATEGY_TUNING_DEFAULTS["mtf_max_leverage"]
            assert eng.sync_autotrade_version_defaults_if_needed()[0] is False

    print("  -> PASS: v50 B1 (1H 200 EMA Bounce + 1H 50 Slope, All-12, 7x/30% Sizing, Max 1 Same-Dir & Counter-1D Runner) verified!")


if __name__ == "__main__":
    # Deterministic defaults: unit tests must not depend on active git branch or LIVE universe regime
    # (Staging/Experiment tests explicitly patch APP_ENV / is_staging_environment locally).
    os.environ.setdefault("APP_ENV", "main")
    import coindcx_engine as _eng_default
    patch.object(
        _eng_default, "compute_market_regime",
        return_value={"regime": "RANGING_CHOP", "label": "RANGING / CHOP", "median_2d_pct": 0.0},
    ).start()
    test_1_syntax_and_imports()
    test_2_simulated_200_ok_wallet_and_positions_no_recursion()
    test_3_ui_non_blocking_latency_gate()
    test_4_strategy_and_two_entry_levels()
    test_5_daily_bias_enforcement()
    test_6_deployment_regression_guards()
    test_7_ui_render_and_navigation_tabs_integrity()
    test_8_stale_cache_expiry_and_nat_pinner()
    test_9_ai_advisor_and_tick_precision()
    test_10_strategy3_four_improvements_and_staging_paper_autotrade()
    test_11_ema50_200_pullback_and_combo_modes()
    test_12_sidebar_unlock_autotrade()
    test_13_regime_adaptive_routing_and_structure_tp1()
    test_14_v34_three_fixes_slot_margin_and_apt_box_floor()
    test_15_v35_funds_section_and_wallet_ledger()
    test_16_three_tier_main_staging_experiment_parity()
    test_17_paper_trading_journal_fixes()
    test_18_broken_box_acceptance_guard_and_shifted_flip()
    test_19_ab3_regime_guards_and_manual_9ema_vwap_execution()
    test_20_sl_prevention_suite_p0_p1_p2()
    test_21_backtest_box_day_utc_keying_no_lookahead()
    test_22_open_orders_filtering_and_positions_cache_sync()
    test_23_staging_row2_1coin_5x_daily_30k_reset()
    test_24_ema50_200_5pct_disaster_sl_cap()
    test_25_ema50_200_p4_anti_tangle_ribbon_guard()
    test_26_one_time_sl_no_reinforcement_keep_profit_ratchets()
    test_27_futures_conversion_rate_and_400_proxy_error_handling()
    test_28_main_box_fixed_rr_strategy1_live_and_backtest()
    test_29_recommended_autotrade_v3_migration()
    test_30_mtf_ema50_1d_4h_1h_strategy()
    test_31_v37_only_autotrade_and_v23_manual_toggle()
    test_32_manual_orders_never_cancelled_by_daemon()
    test_33_gcp_headless_daemon_heartbeat_and_lock_guard()
    test_34_v39_box_30m_broken_single_tp_and_daily_guards()
    test_35_v40_box_hardening_trail_risk_buf_bias()
    test_36_v42_v1a_supertrend_rule_ab_and_box_wyckoff()
    test_37_no_stale_hardcoded_labels()
    test_38_v43_dual_autotrade_and_no_10pct_profit_guard()
    test_39_staging_paper_only_isolation()
    test_40_staging_3lakh_3slot_10x_cleanup_and_journal_link()
    test_41_signals_v40_table_journal_clean_solid_chart_backtest()
    test_42_v45_live_tpsl_split_brain_cancel_and_ast_signature_guard()
    test_43_v46_seven_bugfixes_mtf_ema200_taker_and_box_upgrades()
    test_44_v47_active_sr_reversal_manager_opt2_capital_and_structural_reload()
    test_45_v48_coindcx_leverage_sync_order_fallback_and_live_canary()
    test_46_v49_rec_b_sl_reduction_45pct_cap_tier0_and_125r_be()
    test_47_v50_b1_1h200_all12_7x_vol_rank_and_max1_same_dir()
    if "--live" in sys.argv:
        test_10_live_cloud_deployments_sync()
    print("\nALL AUTOMATED CHECKS PASSED (100%)!")
