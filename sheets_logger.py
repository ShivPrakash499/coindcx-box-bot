from __future__ import annotations
import os
import json
import zlib
import base64
import gspread
from oauth2client.service_account import ServiceAccountCredentials
from dotenv import load_dotenv

load_dotenv()


def _load_service_account_dict() -> dict | None:
    """Loads Google Service Account JSON dict strictly from Streamlit Secrets, environment, or local untracked credentials.json."""
    # 1. Check Streamlit Secrets
    try:
        import streamlit as _st
        if hasattr(_st, "secrets"):
            if "gcp_service_account" in _st.secrets:
                sa = dict(_st.secrets["gcp_service_account"])
                if sa.get("private_key") and "YOUR_PRIVATE_KEY" not in sa.get("private_key", ""):
                    return sa
            if "GOOGLE_CREDENTIALS_JSON" in _st.secrets:
                sa = json.loads(str(_st.secrets["GOOGLE_CREDENTIALS_JSON"]))
                if sa.get("private_key"):
                    return sa
    except Exception:
        pass

    # 2. Check environment variable (synced from Streamlit Secrets for background threads)
    env_json = os.getenv("GOOGLE_CREDENTIALS_JSON", "").strip()
    if env_json:
        try:
            sa = json.loads(env_json)
            if isinstance(sa, dict) and sa.get("private_key"):
                return sa
        except Exception:
            pass

    # 3. Check local untracked credentials.json in repo directory or current directory
    repo_creds = os.path.join(os.path.dirname(os.path.abspath(__file__)), "credentials.json")
    for candidate in (repo_creds, "credentials.json"):
        if os.path.exists(candidate):
            try:
                with open(candidate, "r", encoding="utf-8") as f:
                    sa = json.load(f)
                if "your-gcp-project-id" not in sa.get("project_id", "") and "YOUR_PRIVATE_KEY" not in sa.get("private_key", ""):
                    return sa
            except Exception:
                pass

    return None


def _get_ws(book, title, min_cols: int = 25):
    try:
        ws = book.worksheet(title)
        if getattr(ws, "col_count", 25) < min_cols:
            try:
                ws.resize(cols=min_cols)
            except Exception:
                pass
        return ws
    except gspread.exceptions.WorksheetNotFound:
        return book.add_worksheet(title=title, rows=1000, cols=max(25, min_cols))


def _client():
    scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
    sa_dict = _load_service_account_dict()
    if not sa_dict:
        raise FileNotFoundError("credentials.json missing or unconfigured.")
    creds = ServiceAccountCredentials.from_json_keyfile_dict(sa_dict, scope)
    return gspread.authorize(creds)


def log_failed_trade_diagnostic(trade: dict, return_details: bool = False):
    """Logs any trade that hit its structural SL to 'Failed_Trade_Diagnostics' for the 15-day review."""
    try:
        book = _client().open(os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal"))
        ws = _get_ws(book, "Failed_Trade_Diagnostics")
        if len(ws.get_all_values()) == 0:
            ws.append_row(["Entry Time", "Exit Time", "Pair", "Direction", "Session", "Entry", "Stop Loss",
                           "Exit", "Exit Reason", "Net PnL (INR)", "Duration (candles)"])
        keys = ("entry_time", "exit_time", "pair", "direction", "session", "entry_price", "stop_loss",
                "exit_price", "exit_reason", "net_pnl_inr", "duration_candles")
        ws.append_row([trade.get(k, "") for k in keys])
        return (True, "logged") if return_details else True
    except Exception as e:
        print(f"[!] Failed-trade log error: {e}")
        return (False, str(e)) if return_details else False


STAGING_TRADES_SHEET_NAME = "Staging_Trades"
STAGING_WALLET_RESETS_SHEET_NAME = "Staging_Wallet_Resets"

STAGING_WALLET_RESETS_HEADERS = [
    "Reset Date (IST Box Day)",
    "Timestamp (IST)",
    "Wallet Before (INR)",
    "Wallet After (INR)",
    "Profit Skimmed (INR)",
    "Top-Up Added (INR)",
    "Cumulative Withdrawn (INR)",
    "Cumulative Top-Ups (INR)",
    "Net Paper PnL (INR)",
    "Slots",
    "Default Leverage",
    "Notes",
]

_JOURNAL_URL_CACHE: dict = {"ts": 0.0, "sheet_url": "", "ws_urls": {}}


def get_trade_journal_url(worksheet_name: str | None = None, force_refresh: bool = False) -> str:
    """Returns a clickable Google Sheets URL to Crypto_Trades_Journal (or a specific worksheet tab)."""
    env_url = os.getenv("GOOGLE_SHEET_URL", "").strip()
    now_t = _time.time()
    cached_base = str(_JOURNAL_URL_CACHE.get("sheet_url") or "")
    ws_map = _JOURNAL_URL_CACHE.setdefault("ws_urls", {})
    if not force_refresh and (now_t - float(_JOURNAL_URL_CACHE.get("ts", 0.0) or 0.0)) < 21600.0:
        if worksheet_name and ws_map.get(worksheet_name):
            return str(ws_map[worksheet_name])
        if cached_base and not worksheet_name:
            return cached_base

    target_sheet = os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
    try:
        book = _client().open(target_sheet)
        book_id = str(getattr(book, "id", "") or "").strip()
        base_url = str(
            getattr(book, "url", "")
            or (f"https://docs.google.com/spreadsheets/d/{book_id}" if book_id else "")
        ).strip()
        if base_url:
            _JOURNAL_URL_CACHE["sheet_url"] = base_url
            _JOURNAL_URL_CACHE["ts"] = now_t
        if worksheet_name:
            try:
                ws = book.worksheet(worksheet_name)
                gid = getattr(ws, "id", None)
                if book_id and gid is not None:
                    tab_url = f"https://docs.google.com/spreadsheets/d/{book_id}/edit#gid={gid}"
                    ws_map[worksheet_name] = tab_url
                    return tab_url
            except Exception:
                pass
        return base_url or env_url
    except Exception:
        if worksheet_name and ws_map.get(worksheet_name):
            return str(ws_map[worksheet_name])
        return cached_base or env_url


def log_staging_wallet_reset(reset_info: dict, return_details: bool = False):
    """Appends a once-a-day ₹3,00,000 Staging Paper Wallet refresh/rebalance record to 'Staging_Wallet_Resets'."""
    target_sheet = os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
    try:
        book = _client().open(target_sheet)
        ws = _get_ws(book, STAGING_WALLET_RESETS_SHEET_NAME)
        vals = ws.get_all_values()
        if not vals:
            ws.append_row(STAGING_WALLET_RESETS_HEADERS)
        elif len(vals[0]) < len(STAGING_WALLET_RESETS_HEADERS):
            for col in range(len(vals[0]) + 1, len(STAGING_WALLET_RESETS_HEADERS) + 1):
                ws.update_cell(1, col, STAGING_WALLET_RESETS_HEADERS[col - 1])
        lev_raw = reset_info.get("leverage", 10)
        lev_str = str(lev_raw) if str(lev_raw).endswith("x") else f"{lev_raw}x"
        row = [
            str(reset_info.get("reset_date", "")),
            str(reset_info.get("timestamp") or _dt.now(_IST).strftime("%Y-%m-%d %H:%M:%S IST")),
            reset_info.get("wallet_before_inr", ""),
            reset_info.get("wallet_after_inr", ""),
            reset_info.get("skimmed_inr", 0.0),
            reset_info.get("topup_inr", 0.0),
            reset_info.get("withdrawn_total_inr", 0.0),
            reset_info.get("topups_total_inr", 0.0),
            reset_info.get("net_pnl_inr", 0.0),
            reset_info.get("max_slots", 3),
            lev_str,
            str(reset_info.get("notes", "")),
        ]
        ws.append_row(row)
        msg = f"Logged staging wallet reset to '{STAGING_WALLET_RESETS_SHEET_NAME}'."
        return (True, msg) if return_details else True
    except Exception as e:
        print(f"[!] Staging wallet reset log error: {e}")
        return (False, str(e)) if return_details else False


def clear_staging_paper_journal(clear_resets: bool = True, return_details: bool = False):
    """
    Clears ALL previous paper trade rows strictly inside 'Staging_Trades' (and optionally
    'Staging_Wallet_Resets'), re-writing clean header rows.
    NEVER reads, modifies, or clears 'Live_Trades', 'Closed_Trades', 'Failed_Trade_Diagnostics',
    '_Live_Account_Sync', or Main's '_AutoTrade_State'.
    """
    target_sheet = os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
    try:
        book = _client().open(target_sheet)
        ws_tr = _get_ws(book, STAGING_TRADES_SHEET_NAME)
        old_tr_vals = ws_tr.get_all_values()
        removed_trades = max(0, len(old_tr_vals) - 1) if old_tr_vals else 0
        ws_tr.clear()
        ws_tr.append_row(STAGING_TRADES_HEADERS)

        removed_resets = 0
        if clear_resets:
            ws_rs = _get_ws(book, STAGING_WALLET_RESETS_SHEET_NAME)
            old_rs_vals = ws_rs.get_all_values()
            removed_resets = max(0, len(old_rs_vals) - 1) if old_rs_vals else 0
            ws_rs.clear()
            ws_rs.append_row(STAGING_WALLET_RESETS_HEADERS)

        msg = (
            f"Cleared {removed_trades} paper trade(s) from {STAGING_TRADES_SHEET_NAME}"
            + (f" and {removed_resets} reset row(s) from {STAGING_WALLET_RESETS_SHEET_NAME}." if clear_resets else ".")
        )
        return (True, msg) if return_details else True
    except Exception as e:
        print(f"[!] Staging journal cleanup error: {e}")
        return (False, str(e)) if return_details else False

LIVE_TRADES_HEADERS = [
    "Timestamp (IST)", "Pair", "Direction", "Entry ($)",
    "Stop Loss ($)", "TP1 Mid ($)", "TP2 Target ($)", "Qty",
    "Margin (INR)", "Leverage", "Proj Profit TP1 (INR)", "Proj Loss SL (INR)", "Status",
    "Strategy", "Trigger Reason",
]

STAGING_TRADES_HEADERS = LIVE_TRADES_HEADERS + [
    "Exit Time (IST)", "Exit Price ($)", "Net PnL (INR)", "ROE (%)",
    "Paper Wallet After (INR)", "Exit Reason",
]


def _is_staging_paper_record(data: dict) -> bool:
    """Returns True if a trade entry/exit dict belongs to Staging Live-Market Paper Trading."""
    if not isinstance(data, dict):
        return False
    if data.get("is_staging_paper"):
        return True
    ws_hint = str(data.get("worksheet_name") or "").strip().lower()
    if ws_hint in ("staging_trades", "staging trades"):
        return True
    strat_s = str(data.get("strategy_name") or "").lower()
    stat_s = str(data.get("status") or data.get("update_live_sheet_status") or "").upper()
    reason_s = str(data.get("exit_reason") or data.get("trigger_reason") or "").lower()
    return (
        "staging paper" in strat_s
        or "staging paper" in reason_s
        or stat_s.startswith("PAPER_")
    )


def ensure_staging_trades_sheet(sheet_name: str | None = None) -> tuple[bool, str]:
    """Ensures the dedicated 'Staging_Trades' worksheet exists with full headers in Crypto_Trades_Journal."""
    target_sheet = sheet_name or os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
    try:
        book = _client().open(target_sheet)
        ws = _get_ws(book, STAGING_TRADES_SHEET_NAME)
        vals = ws.get_all_values()
        if not vals:
            ws.append_row(STAGING_TRADES_HEADERS)
        elif len(vals[0]) < len(STAGING_TRADES_HEADERS):
            for col in range(len(vals[0]) + 1, len(STAGING_TRADES_HEADERS) + 1):
                ws.update_cell(1, col, STAGING_TRADES_HEADERS[col - 1])
        return True, f"Worksheet '{STAGING_TRADES_SHEET_NAME}' ready in '{target_sheet}'."
    except Exception as e:
        return False, str(e)


def log_trade_to_google_sheet(trade_data: dict, return_details: bool = False, worksheet_name: str | None = None):
    """
    Logs executed signals or trade plans to Google Sheets ('Crypto_Trades_Journal').
    - Staging Paper AutoTrade entries route cleanly to the dedicated 'Staging_Trades' worksheet.
    - Main Live Trading entries route to 'Live_Trades' (never polluted by Staging paper orders).
    """
    sheet_name = os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
    sa_dict = _load_service_account_dict()

    if not sa_dict:
        msg = "[!] Google Service Account credentials missing. Please configure credentials.json or Streamlit Secrets."
        print(msg)
        return (False, msg) if return_details else False

    is_stg_tab = (worksheet_name == STAGING_TRADES_SHEET_NAME) or _is_staging_paper_record(trade_data)
    target_ws_name = worksheet_name or (STAGING_TRADES_SHEET_NAME if is_stg_tab else "Live_Trades")
    headers = STAGING_TRADES_HEADERS if target_ws_name == STAGING_TRADES_SHEET_NAME else LIVE_TRADES_HEADERS

    try:
        scope = [
            "https://spreadsheets.google.com/feeds",
            "https://www.googleapis.com/auth/drive"
        ]
        creds = ServiceAccountCredentials.from_json_keyfile_dict(sa_dict, scope)
        client = gspread.authorize(creds)
        sheet = _get_ws(client.open(sheet_name), target_ws_name)

        # Check if headers exist; if empty, insert them (older sheets get the new columns appended)
        records = sheet.get_all_values()
        if len(records) == 0:
            sheet.append_row(headers)
        elif len(records[0]) < len(headers):
            for col in range(len(records[0]) + 1, len(headers) + 1):
                sheet.update_cell(1, col, headers[col - 1])

        margin_val = trade_data.get("margin_inr", 100000)
        default_lev_sheet = 10 if is_stg_tab else 5
        leverage_val = f"{trade_data.get('leverage', default_lev_sheet)}x"

        row = [
            trade_data["timestamp"],
            trade_data["pair"],
            trade_data["signal"],
            trade_data["entry"],
            trade_data["stop_loss"],
            trade_data["tp1"],
            trade_data["tp2"],
            trade_data["crypto_qty"],
            margin_val,
            leverage_val,
            trade_data["profit_tp1_inr"],
            trade_data["loss_sl_inr"],
            trade_data.get("status", "PAPER_AUTOTRADE_OPEN" if is_stg_tab else "LOGGED_PENDING"),
            trade_data.get("strategy_name", "Box Theory Sweep"),
            trade_data.get("trigger_reason", ""),
        ]
        if target_ws_name == STAGING_TRADES_SHEET_NAME:
            row.extend(["", "", "", "", trade_data.get("paper_wallet_inr", ""), ""])
        sheet.append_row(row)
        success_msg = (
            f"[OK] Trade successfully logged to Google Sheet '{sheet_name}' ({target_ws_name}): "
            f"{trade_data['signal']} on {trade_data['pair']}"
        )
        print(success_msg)
        return (True, success_msg) if return_details else True
    except gspread.exceptions.SpreadsheetNotFound:
        msg = f"[!] Google Sheet '{sheet_name}' was not found. Please ensure you have created this sheet and shared it with {sa_dict.get('client_email', 'your service account email')}."
        print(msg)
        return (False, msg) if return_details else False
    except Exception as e:
        msg = f"[!] Error logging to Google Sheets: {e}"
        print(msg)
        return (False, msg) if return_details else False


def log_trade_closed(trade: dict, return_details: bool = False):
    """
    Logs the final result of a closed position:
      - Staging Paper AutoTrade closes update/append strictly inside 'Staging_Trades' (never polluting Main).
      - Main Live closes append to 'Closed_Trades' and update 'Live_Trades'.
    """
    try:
        book = _client().open(os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal"))
        if _is_staging_paper_record(trade):
            ws_stg = _get_ws(book, STAGING_TRADES_SHEET_NAME)
            rows_stg = ws_stg.get_all_values()
            if not rows_stg:
                ws_stg.append_row(STAGING_TRADES_HEADERS)
                rows_stg = [STAGING_TRADES_HEADERS]
            elif len(rows_stg[0]) < len(STAGING_TRADES_HEADERS):
                for col in range(len(rows_stg[0]) + 1, len(STAGING_TRADES_HEADERS) + 1):
                    ws_stg.update_cell(1, col, STAGING_TRADES_HEADERS[col - 1])

            status_txt = str(
                trade.get("update_live_sheet_status")
                or ("PAPER_WIN" if float(trade.get("net_pnl_inr", 0.0) or 0.0) >= 0 else "PAPER_LOSS")
            )
            exit_t = str(trade.get("exit_time", ""))
            exit_p = trade.get("exit_price", "")
            net_p = trade.get("net_pnl_inr", 0.0)
            roe_p = trade.get("roe_pct", "")
            wallet_after = trade.get("paper_wallet_after_inr", "")
            exit_r = str(trade.get("exit_reason", ""))

            updated_row = False
            pair_target = str(trade.get("pair", "")).strip()
            dir_target = str(trade.get("direction", "")).strip().upper()
            entry_t_target = str(trade.get("entry_time", "")).strip()

            def _row_matches_open(r_vals: list, require_exact_ts: bool = False) -> bool:
                if len(r_vals) < 13 or str(r_vals[1]).strip() != pair_target:
                    return False
                if not str(r_vals[12]).strip().startswith(("PAPER_AUTOTRADE_OPEN", "LOGGED_PENDING")):
                    return False
                if dir_target and str(r_vals[2]).strip().upper() != dir_target:
                    return False
                if require_exact_ts:
                    return bool(entry_t_target) and str(r_vals[0]).strip() == entry_t_target
                return True

            match_idx = None
            if entry_t_target:
                for r_idx in range(len(rows_stg), 1, -1):
                    if _row_matches_open(rows_stg[r_idx - 1], require_exact_ts=True):
                        match_idx = r_idx
                        break
            if match_idx is None:
                for r_idx in range(len(rows_stg), 1, -1):
                    if _row_matches_open(rows_stg[r_idx - 1], require_exact_ts=False):
                        match_idx = r_idx
                        break

            if match_idx is not None:
                ws_stg.update_cell(match_idx, 13, status_txt)
                ws_stg.update(
                    f"P{match_idx}:U{match_idx}",
                    [[exit_t, exit_p, net_p, roe_p, wallet_after, exit_r]],
                )
                updated_row = True

            if not updated_row:
                ws_stg.append_row([
                    trade.get("entry_time") or exit_t,
                    pair_target,
                    trade.get("direction", ""),
                    trade.get("entry_price", ""),
                    trade.get("stop_loss", ""),
                    trade.get("tp1", ""),
                    trade.get("tp2", ""),
                    trade.get("qty", ""),
                    trade.get("margin_inr", ""),
                    f"{trade.get('leverage', 10)}x" if trade.get("leverage") else "",
                    "",
                    "",
                    status_txt,
                    trade.get("strategy_name", "Staging Paper AutoTrade"),
                    "Closed Staging Paper Trade",
                    exit_t,
                    exit_p,
                    net_p,
                    roe_p,
                    wallet_after,
                    exit_r,
                ])
            return (True, "logged to Staging_Trades") if return_details else True

        ws = _get_ws(book, "Closed_Trades")
        if len(ws.get_all_values()) == 0:
            ws.append_row(["Exit Time", "Pair", "Direction", "Entry", "Stop Loss", "Exit", "Exit Reason", "Net PnL (INR)"])
        ws.append_row([trade.get(k, "") for k in ("exit_time", "pair", "direction", "entry_price", "stop_loss",
                                                  "exit_price", "exit_reason", "net_pnl_inr")])
        if trade.get("update_live_sheet_status"):
            try:
                ws_live = _get_ws(book, "Live_Trades")
                rows_live = ws_live.get_all_values()
                for r_idx in range(len(rows_live), 1, -1):
                    r = rows_live[r_idx - 1]
                    if len(r) >= 13 and r[1] == str(trade.get("pair", "")) and str(r[12]).startswith(("PAPER_", "LOGGED_PENDING")):
                        ws_live.update_cell(r_idx, 13, str(trade["update_live_sheet_status"]))
                        break
            except Exception:
                pass
        return (True, "logged") if return_details else True
    except Exception as e:
        print(f"[!] Closed-trade log error: {e}")
        return (False, str(e)) if return_details else False


HISTORICAL_APP_EXECUTED_TRADES = [
    {
        "timestamp": "2026-10-30 18:45:00 IST",
        "exit_time": "2026-10-31 11:20:00 IST",
        "pair": "B-INJ_USDT",
        "signal": "LONG",
        "entry": 7.1100,
        "stop_loss": 7.0200,
        "tp1": 7.2100,
        "tp2": 7.2800,
        "exit_price": 7.2100,
        "crypto_qty": 276.6,
        "margin_inr": 20129,
        "leverage": 10,
        "profit_tp1_inr": 2800.0,
        "loss_sl_inr": -2500.0,
        "net_pnl_inr": 2800.0,
        "status": "WIN (+14.0% ROE | +Rs.2,800)",
        "strategy_name": "Box Theory Sweep (V1 827536a)",
        "trigger_reason": "App Live Order (E1 $7.11, E2 $7.03) -> Held above $7.03 SL and hit $7.21-$7.28 TP target",
    },
    {
        "timestamp": "2026-10-30 23:15:00 IST",
        "exit_time": "2026-10-31 09:45:00 IST",
        "pair": "B-SOL_USDT",
        "signal": "LONG",
        "entry": 96.5600,
        "stop_loss": 92.2600,
        "tp1": 97.6000,
        "tp2": 99.0900,
        "exit_price": 94.9700,
        "crypto_qty": 10.09,
        "margin_inr": 9937,
        "leverage": 10,
        "profit_tp1_inr": 1050.0,
        "loss_sl_inr": -1389.0,
        "net_pnl_inr": -1389.0,
        "status": "LOSS (-13.98% ROE | -Rs.1,389)",
        "strategy_name": "Box Theory Sweep",
        "trigger_reason": "Entered at $96.56 (E2 $92.73); price drifted down to $94.97",
    },
    {
        "timestamp": "2026-11-01 05:15:00 IST",
        "exit_time": "2026-11-01 11:30:00 IST",
        "pair": "B-FET_USDT",
        "signal": "LONG",
        "entry": 0.1596,
        "stop_loss": 0.1580,
        "tp1": 0.1628,
        "tp2": 0.1684,
        "exit_price": 0.1648,
        "crypto_qty": 13448.0,
        "margin_inr": 20000,
        "leverage": 10,
        "profit_tp1_inr": 2000.0,
        "loss_sl_inr": -1800.0,
        "net_pnl_inr": 3200.0,
        "status": "WIN (+20% to +32% ROE | +Rs.3,200)",
        "strategy_name": "Box Theory Sweep (AutoTrade 10x)",
        "trigger_reason": "AutoTrade E1 $0.1596 / E2 $0.1586 -> Hit TP1 ($0.1628) at 09:00 IST and rallied to $0.1648",
    },
    {
        "timestamp": "2026-11-01 19:36:00 IST",
        "exit_time": "2026-11-02 00:30:00 IST",
        "pair": "B-SOL_USDT",
        "signal": "LONG",
        "entry": 94.9000,
        "stop_loss": 93.9000,
        "tp1": 96.0700,
        "tp2": 96.9900,
        "exit_price": 93.9000,
        "crypto_qty": 22.6,
        "margin_inr": 20000,
        "leverage": 10,
        "profit_tp1_inr": 2400.0,
        "loss_sl_inr": -2000.0,
        "net_pnl_inr": -2000.0,
        "status": "LOSS (-10.0% ROE | -Rs.2,000)",
        "strategy_name": "Box Theory Sweep (AutoTrade 10x)",
        "trigger_reason": "Counter-trend LONG in bearish daily trend; broke down at 00:15 IST, filled E2 ($94.33), hit SL ($93.90)",
    },
    {
        "timestamp": "2026-11-01 21:34:00 IST",
        "exit_time": "2026-11-02 06:30:00 IST",
        "pair": "B-ETH_USDT",
        "signal": "SHORT",
        "entry": 2267.01,
        "stop_loss": 2301.12,
        "tp1": 2251.29,
        "tp2": 2234.58,
        "exit_price": 2297.79,
        "crypto_qty": 0.948,
        "margin_inr": 20000,
        "leverage": 10,
        "profit_tp1_inr": 1400.0,
        "loss_sl_inr": -2000.0,
        "net_pnl_inr": -2000.0,
        "status": "LOSS (-10.0% ROE | -Rs.2,000)",
        "strategy_name": "Box Theory Sweep (V2 Test - Reverted)",
        "trigger_reason": "Reached $2,244.48 (past TP1 $2,251.29) at 03:45 IST, V2 didn't book 50% at TP1, reversed to $2,297.79 SL",
    },
    {
        "timestamp": "2026-11-02 03:51:00 IST",
        "exit_time": "2026-11-02 05:30:00 IST",
        "pair": "B-AVAX_USDT",
        "signal": "SHORT",
        "entry": 8.6200,
        "stop_loss": 8.7100,
        "tp1": 8.5200,
        "tp2": 8.4000,
        "exit_price": 8.7100,
        "crypto_qty": 346.0,
        "margin_inr": 20000,
        "leverage": 10,
        "profit_tp1_inr": 2300.0,
        "loss_sl_inr": -1500.0,
        "net_pnl_inr": -1500.0,
        "status": "LOSS (-7.52% ROE | -Rs.1,500)",
        "strategy_name": "Box Theory Sweep (AutoTrade 10x)",
        "trigger_reason": "Order Executed (115 AVAX E1 @ $8.62 + 231 AVAX E2 @ $8.67); 05:15 IST bounce hit SL ($8.71)",
    },
    {
        "timestamp": "2026-11-02 05:30:00 IST",
        "exit_time": "2026-11-02 06:30:00 IST",
        "pair": "B-RENDER_USDT",
        "signal": "SHORT",
        "entry": 1.5900,
        "stop_loss": 1.6100,
        "tp1": 1.5700,
        "tp2": 1.5500,
        "exit_price": 1.6100,
        "crypto_qty": 1350.0,
        "margin_inr": 20000,
        "leverage": 10,
        "profit_tp1_inr": 2500.0,
        "loss_sl_inr": -2000.0,
        "net_pnl_inr": -2000.0,
        "status": "LOSS (-10.0% ROE | -Rs.2,000)",
        "strategy_name": "Box Theory Sweep (V2 Add-on at TP1 - Reverted)",
        "trigger_reason": "Hit TP1 ($1.57) at 05:50 IST; V2 added 2nd trade at TP1 instead of booking 50%, 06:30 IST bounce hit SL",
    },
    {
        "timestamp": "2026-11-02 14:20:00 IST",
        "exit_time": "2026-11-03 05:45:00 IST",
        "pair": "B-FET_USDT",
        "signal": "LONG",
        "entry": 0.1585,
        "stop_loss": 0.1510,
        "tp1": 0.1617,
        "tp2": 0.1648,
        "exit_price": 0.1532,
        "crypto_qty": 13550.0,
        "margin_inr": 30000,
        "leverage": 10,
        "profit_tp1_inr": 4000.0,
        "loss_sl_inr": -5000.0,
        "net_pnl_inr": -5960.79,
        "status": "LOSS (-19.99% ROE | -Rs.5,960.79)",
        "strategy_name": "Box Theory Sweep (Pre-Revert Stale Daemon)",
        "trigger_reason": "Counter-trend LONG taken against Bearish daily bias; price dropped from $0.1585 to $0.1532",
    },
]


def sync_historical_app_trades_to_sheet(extra_trades: list[dict] | None = None) -> tuple[bool, str]:
    """
    Ensures all executed App trades (from the Friday-Monday audit and any runtime trade locks)
    are synced into 'Live_Trades' and 'Closed_Trades' in Crypto_Trades_Journal without duplicates.
    """
    sheet_name = os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
    try:
        book = _client().open(sheet_name)
        ws_live = _get_ws(book, "Live_Trades")
        ws_closed = _get_ws(book, "Closed_Trades")

        live_rows = ws_live.get_all_values()
        headers = [
            "Timestamp (IST)", "Pair", "Direction", "Entry ($)",
            "Stop Loss ($)", "TP1 Mid ($)", "TP2 Target ($)", "Qty",
            "Margin (INR)", "Leverage", "Proj Profit TP1 (INR)", "Proj Loss SL (INR)", "Status",
            "Strategy", "Trigger Reason"
        ]
        if not live_rows or not live_rows[0] or live_rows[0][0] != "Timestamp (IST)":
            ws_live.insert_row(headers, 1)
            live_rows = ws_live.get_all_values()

        closed_rows = ws_closed.get_all_values()
        closed_headers = [
            "Exit Time", "Pair", "Direction", "Entry", "Stop Loss", "Exit", "Exit Reason", "Net PnL (INR)"
        ]
        if not closed_rows or not closed_rows[0] or closed_rows[0][0] != "Exit Time":
            ws_closed.insert_row(closed_headers, 1)
            closed_rows = ws_closed.get_all_values()

        existing_live_keys = {
            f"{r[0]}|{r[1]}|{r[2]}" for r in live_rows[1:] if len(r) >= 3
        }
        existing_closed_keys = {
            f"{r[0]}|{r[1]}|{r[2]}" for r in closed_rows[1:] if len(r) >= 3
        }

        all_to_sync = list(HISTORICAL_APP_EXECUTED_TRADES)
        if extra_trades:
            all_to_sync.extend(extra_trades)

        new_live_batch = []
        new_closed_batch = []
        for t in all_to_sync:
            ts = str(t.get("timestamp", ""))
            pair = str(t.get("pair", ""))
            sig = str(t.get("signal", t.get("direction", "LONG")))
            l_key = f"{ts}|{pair}|{sig}"
            if l_key not in existing_live_keys:
                new_live_batch.append([
                    ts,
                    pair,
                    sig,
                    t.get("entry", 0.0),
                    t.get("stop_loss", 0.0),
                    t.get("tp1", 0.0),
                    t.get("tp2", 0.0),
                    t.get("crypto_qty", 0.0),
                    t.get("margin_inr", 20000),
                    f"{t.get('leverage', 10)}x",
                    t.get("profit_tp1_inr", 0.0),
                    t.get("loss_sl_inr", 0.0),
                    t.get("status", "EXECUTED"),
                    t.get("strategy_name", "Box Theory Sweep"),
                    t.get("trigger_reason", ""),
                ])
                existing_live_keys.add(l_key)

            ext_t = str(t.get("exit_time", ""))
            if ext_t:
                c_key = f"{ext_t}|{pair}|{sig}"
                if c_key not in existing_closed_keys:
                    new_closed_batch.append([
                        ext_t,
                        pair,
                        sig,
                        t.get("entry", 0.0),
                        t.get("stop_loss", 0.0),
                        t.get("exit_price", 0.0),
                        f"{t.get('status', '')} - {t.get('trigger_reason', '')}",
                        t.get("net_pnl_inr", 0.0),
                    ])
                    existing_closed_keys.add(c_key)

        if new_live_batch:
            ws_live.append_rows(new_live_batch)
        if new_closed_batch:
            ws_closed.append_rows(new_closed_batch)

        msg = (
            f"[OK] Synced {len(new_live_batch)} Live_Trades row(s) and "
            f"{len(new_closed_batch)} Closed_Trades row(s) to '{sheet_name}'."
        )
        return True, msg
    except Exception as e:
        return False, f"[!] Error syncing trades to Google Sheet: {e}"


def fetch_all_sheet_trades(sheet_name: str | None = None) -> dict:
    """
    Reads all trades from 'Live_Trades', 'Closed_Trades', and 'Failed_Trade_Diagnostics'
    in 'Crypto_Trades_Journal' and returns structured records + a markdown summary for Gemini.
    """
    target_sheet = sheet_name or os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
    result = {
        "ok": False,
        "sheet_name": target_sheet,
        "sheet_url": os.getenv("GOOGLE_SHEET_URL", "").strip(),
        "live_trades_url": "",
        "staging_trades_url": "",
        "error": None,
        "live_trades": [],
        "closed_trades": [],
        "staging_trades": [],
        "staging_wallet_resets": [],
        "failed_diagnostics": [],
        "total_logged": 0,
        "total_closed": 0,
        "staging_total_logged": 0,
        "staging_total_closed": 0,
        "staging_win_count": 0,
        "staging_loss_count": 0,
        "staging_net_realized_pnl_inr": 0.0,
        "net_realized_pnl_inr": 0.0,
        "win_count": 0,
        "loss_count": 0,
        "markdown_summary": "",
    }
    try:
        book = _client().open(target_sheet)
        book_id = str(getattr(book, "id", "") or "").strip()
        book_url = str(
            getattr(book, "url", "")
            or (f"https://docs.google.com/spreadsheets/d/{book_id}" if book_id else "")
        ).strip()
        if book_url:
            result["sheet_url"] = book_url
            _JOURNAL_URL_CACHE["sheet_url"] = book_url
            _JOURNAL_URL_CACHE["ts"] = _time.time()

        def _ws_url(title: str) -> str:
            try:
                ws_u = book.worksheet(title)
                gid = getattr(ws_u, "id", None)
                if book_id and gid is not None:
                    u = f"https://docs.google.com/spreadsheets/d/{book_id}/edit#gid={gid}"
                    _JOURNAL_URL_CACHE.setdefault("ws_urls", {})[title] = u
                    return u
            except Exception:
                pass
            return book_url

        def _read_ws_records(title: str) -> list[dict]:
            try:
                ws = book.worksheet(title)
                vals = ws.get_all_values()
                if not vals or len(vals) < 2:
                    return []
                hdrs = [str(h).strip() or f"Col_{i}" for i, h in enumerate(vals[0])]
                rows = []
                for r in vals[1:]:
                    if not any(str(cell).strip() for cell in r):
                        continue
                    row_dict = {}
                    for idx, h in enumerate(hdrs):
                        row_dict[h] = r[idx] if idx < len(r) else ""
                    rows.append(row_dict)
                return rows
            except Exception:
                return []

        live_rows = _read_ws_records("Live_Trades")
        closed_rows = _read_ws_records("Closed_Trades")
        staging_rows = _read_ws_records(STAGING_TRADES_SHEET_NAME)
        staging_reset_rows = _read_ws_records(STAGING_WALLET_RESETS_SHEET_NAME)
        failed_rows = _read_ws_records("Failed_Trade_Diagnostics")

        result["live_trades_url"] = _ws_url("Live_Trades") if book_url else ""
        result["staging_trades_url"] = _ws_url(STAGING_TRADES_SHEET_NAME) if book_url else ""
        result["live_trades"] = live_rows
        result["closed_trades"] = closed_rows
        result["staging_trades"] = staging_rows
        result["staging_wallet_resets"] = staging_reset_rows
        result["failed_diagnostics"] = failed_rows
        result["total_logged"] = len(live_rows)
        result["total_closed"] = len(closed_rows)
        result["staging_total_logged"] = len(staging_rows)

        stg_net, stg_w, stg_l, stg_closed = 0.0, 0, 0, 0
        for sr in staging_rows:
            raw_sp = str(sr.get("Net PnL (INR)", "")).replace(",", "").replace("₹", "").replace("Rs.", "").strip()
            if raw_sp:
                try:
                    sv = float(raw_sp)
                    stg_closed += 1
                    stg_net += sv
                    if sv > 0:
                        stg_w += 1
                    elif sv < 0:
                        stg_l += 1
                except Exception:
                    pass
        result["staging_total_closed"] = stg_closed
        result["staging_win_count"] = stg_w
        result["staging_loss_count"] = stg_l
        result["staging_net_realized_pnl_inr"] = round(stg_net, 2)

        net_pnl = 0.0
        wins = 0
        losses = 0
        for cr in closed_rows:
            raw_pnl = str(cr.get("Net PnL (INR)", "0")).replace(",", "").replace("₹", "").replace("Rs.", "").strip()
            try:
                val = float(raw_pnl)
                net_pnl += val
                if val > 0:
                    wins += 1
                elif val < 0:
                    losses += 1
            except Exception:
                pass

        result["net_realized_pnl_inr"] = round(net_pnl, 2)
        result["win_count"] = wins
        result["loss_count"] = losses
        result["ok"] = True

        # Build concise Markdown summary for Gemini LLM context
        md_lines = [
            f"### Google Sheet `{target_sheet}` Trade Ledger Summary",
            f"- **Total Logged Trades (`Live_Trades` tab)**: {len(live_rows)}",
            f"- **Total Closed/Audited Trades (`Closed_Trades` tab)**: {len(closed_rows)} (Wins: {wins}, Losses: {losses}, Win Rate: {round(wins / len(closed_rows) * 100, 1) if closed_rows else 0.0}%)",
            f"- **Net Realized PnL Across Closed Trades**: Rs. {round(net_pnl, 2):,.2f}",
            "",
            "#### 1. `Live_Trades` Worksheet (Most Recent 25 Rows):",
        ]
        for idx, r in enumerate(live_rows[-25:], 1):
            md_lines.append(
                f"{idx}. [{r.get('Timestamp (IST)', '')}] **{r.get('Pair', '')}** `{r.get('Direction', '')}` | "
                f"Entry: `${r.get('Entry ($)', '')}` | SL: `${r.get('Stop Loss ($)', '')}` | "
                f"TP1: `${r.get('TP1 Mid ($)', '')}` | TP2: `${r.get('TP2 Target ($)', '')}` | "
                f"Qty: `{r.get('Qty', '')}` | Margin: `Rs.{r.get('Margin (INR)', '')}` ({r.get('Leverage', '')}) | "
                f"Status: `{r.get('Status', '')}` | Strategy: `{r.get('Strategy', '')}` | "
                f"Reason: {r.get('Trigger Reason', '')}"
            )

        if closed_rows:
            md_lines.append("")
            md_lines.append("#### 2. `Closed_Trades` Worksheet (Realized Outcomes):")
            for idx, r in enumerate(closed_rows[-25:], 1):
                md_lines.append(
                    f"{idx}. [Exit: {r.get('Exit Time', '')}] **{r.get('Pair', '')}** `{r.get('Direction', '')}` | "
                    f"Entry: `${r.get('Entry', '')}` -> Exit: `${r.get('Exit', '')}` (SL: `${r.get('Stop Loss', '')}`) | "
                    f"Net PnL: `Rs.{r.get('Net PnL (INR)', '')}` | Outcome: {r.get('Exit Reason', '')}"
                )

        if failed_rows:
            md_lines.append("")
            md_lines.append("#### 3. `Failed_Trade_Diagnostics` Worksheet:")
            for idx, r in enumerate(failed_rows[-15:], 1):
                md_lines.append(
                    f"{idx}. [{r.get('Entry Time', '')} -> {r.get('Exit Time', '')}] **{r.get('Pair', '')}** `{r.get('Direction', '')}` | "
                    f"Entry: `${r.get('Entry', '')}`, SL: `${r.get('Stop Loss', '')}`, Exit: `${r.get('Exit', '')}` | "
                    f"Net PnL: `Rs.{r.get('Net PnL (INR)', '')}` | Reason: {r.get('Exit Reason', '')}"
                )

        if staging_rows:
            md_lines.append("")
            md_lines.append(
                f"#### 4. `{STAGING_TRADES_SHEET_NAME}` Worksheet (Staging Live-Market Paper Trading — "
                f"{len(staging_rows)} Logged, {stg_closed} Closed: {stg_w}W/{stg_l}L, Net Rs.{round(stg_net, 2):,.2f}):"
            )
            for idx, r in enumerate(staging_rows[-20:], 1):
                md_lines.append(
                    f"{idx}. [{r.get('Timestamp (IST)', '')}] **{r.get('Pair', '')}** `{r.get('Direction', '')}` | "
                    f"Entry: `${r.get('Entry ($)', '')}` -> Exit: `${r.get('Exit Price ($)', '')}` | "
                    f"Margin: `Rs.{r.get('Margin (INR)', '')}` ({r.get('Leverage', '')}) | "
                    f"Net PnL: `Rs.{r.get('Net PnL (INR)', '')}` | Status: `{r.get('Status', '')}` | "
                    f"Strategy: `{r.get('Strategy', '')}`"
                )

        result["markdown_summary"] = "\n".join(md_lines)
        return result
    except Exception as e:
        result["error"] = str(e)
        result["markdown_summary"] = f"[!] Unable to read Google Sheet '{target_sheet}': {e}"
        return result


import time as _time
from datetime import datetime as _dt, timezone as _tz, timedelta as _td

_IST = _tz(_td(hours=5, minutes=30))
_SHEET_SYNC_CACHE = {
    "ts": 0.0,
    "data": None,
    "proxy_url": "",
    "last_wallet": None,
    "last_positions": None,
}


def save_live_account_sync_to_sheet(
    wallet: dict | None = None,
    positions: list | None = None,
    pinned_ip: str = "",
    proxy_url: str | None = None,
    daemon_heartbeat: dict | None = None,
) -> bool:
    """
    Saves the latest verified live CoinDCX Futures wallet & positions snapshot (plus optional Static IP Proxy URL
    and external 24/7 daemon heartbeat) into the '_Live_Account_Sync' worksheet of 'Crypto_Trades_Journal' so that
    any other deployment (e.g. main vs staging vs GCP VM daemon) stays 100% synced.
    """
    try:
        if isinstance(wallet, dict) and wallet.get("is_live_api"):
            _SHEET_SYNC_CACHE["last_wallet"] = dict(wallet)
        if isinstance(positions, list):
            _SHEET_SYNC_CACHE["last_positions"] = list(positions)

        target_sheet = os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
        book = _client().open(target_sheet)
        ws = _get_ws(book, "_Live_Account_Sync")
        vals = ws.get_all_values()

        existing_payload = {}
        existing_proxy = _SHEET_SYNC_CACHE.get("proxy_url", "")
        if len(vals) >= 2 and vals[1]:
            if len(vals[1]) >= 1 and vals[1][0]:
                try:
                    existing_payload = json.loads(vals[1][0])
                except Exception:
                    existing_payload = {}
            if len(vals[1]) >= 2 and str(vals[1][1]).strip():
                existing_proxy = str(vals[1][1]).strip()

        eff_wallet = _SHEET_SYNC_CACHE.get("last_wallet") or existing_payload.get("wallet")
        eff_positions = (
            _SHEET_SYNC_CACHE.get("last_positions")
            if _SHEET_SYNC_CACHE.get("last_positions") is not None
            else existing_payload.get("positions", [])
        )
        eff_ip = pinned_ip or existing_payload.get("pinned_ip", "")
        eff_proxy = proxy_url.strip() if isinstance(proxy_url, str) else existing_proxy
        if eff_proxy:
            _SHEET_SYNC_CACHE["proxy_url"] = eff_proxy

        eff_hb = (
            dict(daemon_heartbeat)
            if isinstance(daemon_heartbeat, dict)
            else (dict(existing_payload["daemon_heartbeat"]) if isinstance(existing_payload.get("daemon_heartbeat"), dict) else None)
        )

        prev_verified_canary = existing_payload.get("last_verified_canary")
        new_can = (eff_hb or {}).get("last_canary") if isinstance(eff_hb, dict) else None
        if isinstance(new_can, dict) and (new_can.get("ok") or str((eff_hb or {}).get("host", "")) == "streamlit_main"):
            eff_verified_canary = dict(new_can)
        else:
            eff_verified_canary = prev_verified_canary if isinstance(prev_verified_canary, dict) else None

        now_ts = _time.time()
        ist_str = _dt.now(_IST).strftime("%Y-%m-%d %H:%M:%S IST")
        payload = {
            "ts": now_ts,
            "updated_ist": ist_str,
            "pinned_ip": eff_ip,
            "wallet": eff_wallet,
            "positions": eff_positions if isinstance(eff_positions, list) else [],
        }
        if isinstance(eff_verified_canary, dict):
            payload["last_verified_canary"] = eff_verified_canary
            if isinstance(eff_hb, dict) and not (isinstance(eff_hb.get("last_canary"), dict) and eff_hb["last_canary"].get("ok")):
                eff_hb["last_canary"] = eff_verified_canary
        if isinstance(eff_hb, dict):
            payload["daemon_heartbeat"] = eff_hb
        headers = ["Live_Account_JSON", "Static_Proxy_URL", "Updated_IST", "Pinned_IP"]
        row2 = [json.dumps(payload, separators=(",", ":")), eff_proxy, ist_str, eff_ip]
        ws.update("A1:D2", [headers, row2])
        _SHEET_SYNC_CACHE["data"] = {**payload, "proxy_url": eff_proxy}
        _SHEET_SYNC_CACHE["ts"] = now_ts
        return True
    except Exception:
        return False


def load_live_account_sync_from_sheet(max_age_sec: float = 900.0, force: bool = False) -> dict | None:
    """
    Reads the latest verified live CoinDCX Futures wallet & positions snapshot (and optional Static IP Proxy URL)
    from the '_Live_Account_Sync' worksheet of 'Crypto_Trades_Journal'.
    Uses a 12-second in-memory read cache so UI calls never hit Google Sheets rate limits.
    """
    now_ts = _time.time()
    cached = _SHEET_SYNC_CACHE.get("data")
    if not force and isinstance(cached, dict) and (now_ts - float(_SHEET_SYNC_CACHE.get("ts", 0.0))) < 45.0:
        snap_ts = float(cached.get("ts", 0.0) or 0.0)
        if (now_ts - snap_ts) <= max_age_sec:
            return dict(cached)

    try:
        target_sheet = os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
        book = _client().open(target_sheet)
        ws = book.worksheet("_Live_Account_Sync")
        vals = ws.get_all_values()
        _SHEET_SYNC_CACHE["ts"] = now_ts
        if not vals or len(vals) < 2 or not vals[1]:
            return None

        raw_json = str(vals[1][0]).strip() if len(vals[1]) >= 1 else ""
        raw_proxy = str(vals[1][1]).strip() if len(vals[1]) >= 2 else ""
        if raw_proxy:
            _SHEET_SYNC_CACHE["proxy_url"] = raw_proxy

        payload = json.loads(raw_json) if raw_json else {}
        if not isinstance(payload, dict):
            payload = {}
        payload["proxy_url"] = raw_proxy
        _SHEET_SYNC_CACHE["data"] = payload

        snap_ts = float(payload.get("ts", 0.0) or 0.0)
        if snap_ts > 0 and (now_ts - snap_ts) <= max_age_sec:
            return dict(payload)
        if raw_proxy:
            return {"proxy_url": raw_proxy, "stale": True}
        return None
    except Exception:
        _SHEET_SYNC_CACHE["ts"] = now_ts
        return None


def save_autotrade_state_to_sheet(deployment_id: str, state: dict) -> bool:
    """
    Persists AutoTrade ON/OFF, single-trade margin, leverage and the daily-loss-stop baseline for one deployment
    (e.g. 'main' or 'staging') into the '_AutoTrade_State' tab, so a Streamlit Cloud restart can restore it.
    """
    try:
        if not deployment_id:
            return False
        target_sheet = os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
        book = _client().open(target_sheet)
        ws = _get_ws(book, "_AutoTrade_State")
        vals = ws.get_all_values()
        ist_str = _dt.now(_IST).strftime("%Y-%m-%d %H:%M:%S IST")
        row = [deployment_id, json.dumps(state, separators=(",", ":")), ist_str]
        if not vals:
            ws.update("A1:C2", [["Deployment", "State_JSON", "Updated_IST"], row])
            return True
        for idx, r in enumerate(vals[1:], start=2):
            if r and str(r[0]).strip() == deployment_id:
                ws.update(f"A{idx}:C{idx}", [row])
                return True
        ws.update(f"A{len(vals) + 1}:C{len(vals) + 1}", [row])
        return True
    except Exception:
        return False


def load_autotrade_state_from_sheet(deployment_id: str) -> dict | None:
    """Reads the persisted AutoTrade state for one deployment from the '_AutoTrade_State' tab (None if absent)."""
    try:
        if not deployment_id:
            return None
        target_sheet = os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
        book = _client().open(target_sheet)
        ws = book.worksheet("_AutoTrade_State")
        for r in ws.get_all_values()[1:]:
            if r and str(r[0]).strip() == deployment_id and len(r) >= 2 and str(r[1]).strip():
                data = json.loads(r[1])
                return data if isinstance(data, dict) else None
        return None
    except Exception:
        return None


_MAIN_SETUP_MIRROR_CACHE: dict = {"ts": 0.0, "data": None}


def load_main_live_setup_from_sheet(force_refresh: bool = False) -> dict | None:
    """
    Reads Main's exact live trading setup (`_AutoTrade_State` ['main'] + live CoinDCX wallet balance
    from `_Live_Account_Sync`) so both `staging` (Live-Market Paper Trading) and `Experiment`
    (Backtesting Lab) mirror Main's exact Funds, Margin-per-Trade, Leverage, and Strategy Mode!
    Cached for 120 seconds.
    """
    now_t = _time.time()
    if (
        not force_refresh
        and isinstance(_MAIN_SETUP_MIRROR_CACHE.get("data"), dict)
        and (now_t - float(_MAIN_SETUP_MIRROR_CACHE.get("ts", 0.0))) < 120.0
    ):
        return dict(_MAIN_SETUP_MIRROR_CACHE["data"])

    try:
        target_sheet = os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
        book = _client().open(target_sheet)
        main_state = {}
        try:
            ws_st = book.worksheet("_AutoTrade_State")
            for r in ws_st.get_all_values()[1:]:
                if r and str(r[0]).strip().lower() == "main" and len(r) >= 2 and str(r[1]).strip():
                    d_st = json.loads(r[1])
                    if isinstance(d_st, dict):
                        main_state = d_st
                    break
        except Exception:
            pass

        main_wallet_inr = 0.0
        main_wallet_ts = ""
        try:
            ws_sync = book.worksheet("_Live_Account_Sync")
            vals_s = ws_sync.get_all_values()
            if len(vals_s) >= 2 and vals_s[1] and str(vals_s[1][0]).strip():
                snap = json.loads(str(vals_s[1][0]).strip())
                w_obj = snap.get("wallet") if isinstance(snap, dict) else None
                if isinstance(w_obj, dict) and float(w_obj.get("total_inr", 0.0) or 0.0) > 0:
                    main_wallet_inr = round(float(w_obj["total_inr"]), 2)
                    main_wallet_ts = str(snap.get("updated_ist") or "")
        except Exception:
            pass

        if main_wallet_inr <= 0 and isinstance(main_state.get("daily_start_wallet"), dict):
            main_wallet_inr = round(float(main_state["daily_start_wallet"].get("inr", 0.0) or 0.0), 2)

        if not main_state and main_wallet_inr <= 0:
            return None

        setup = {
            "wallet_balance_inr": main_wallet_inr,
            "wallet_updated_ist": main_wallet_ts,
            "single_trade_margin_inr": round(float(main_state.get("single_trade_margin_inr", 0.0) or 0.0), 2),
            "user_custom_margin": bool(main_state.get("user_custom_margin", False)),
            "leverage": int(main_state.get("leverage", 10) or 10),
            "autotrade_strategy_mode": str(main_state.get("autotrade_strategy_mode") or "box_plus_ema50_200_regime"),
            "source": "Main Live Sheet Sync",
        }
        _MAIN_SETUP_MIRROR_CACHE.update({"ts": now_t, "data": setup})
        return dict(setup)
    except Exception:
        return None


def log_coindcx_notification_to_sheet(raw_text: str, parsed: dict) -> tuple[bool, str]:
    """Logs an incoming CoinDCX mobile push notification (from iPhone Air Shortcut or UI) to 'CoinDCX_Notifications'."""
    try:
        target_sheet = os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
        book = _client().open(target_sheet)
        ws = _get_ws(book, "CoinDCX_Notifications")
        vals = ws.get_all_values()
        headers = [
            "Timestamp (IST)", "Raw Notification Text", "Parsed Pair", "Direction",
            "Entry ($)", "Entry 2 Sweep ($)", "TP1 ($)", "TP2 ($)", "Stop Loss ($)",
            "Daily Bias", "Source / Summary"
        ]
        if not vals:
            ws.append_row(headers)
        ist_str = _dt.now(_IST).strftime("%Y-%m-%d %H:%M:%S IST")
        row = [
            ist_str,
            str(raw_text or "").strip()[:500],
            str(parsed.get("pair", "")),
            str(parsed.get("direction", "")),
            str(parsed.get("entry", "")),
            str(parsed.get("entry2_sweep", "")),
            str(parsed.get("tp1", "")),
            str(parsed.get("tp2", "")),
            str(parsed.get("stop_loss", "")),
            str(parsed.get("daily_bias", "")),
            str(parsed.get("summary", "iPhone Air Shortcut")),
        ]
        ws.append_row(row)
        return True, "Logged to CoinDCX_Notifications tab"
    except Exception as e:
        return False, str(e)


def fetch_coindcx_notifications_from_sheet(limit: int = 15) -> list[dict]:
    """Fetches the most recent CoinDCX push notifications logged from the user's iPhone Air."""
    try:
        target_sheet = os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
        book = _client().open(target_sheet)
        ws = book.worksheet("CoinDCX_Notifications")
        rows = ws.get_all_records()
        return list(reversed(rows[-limit:])) if rows else []
    except Exception:
        return []


_OWNER_PHOTO_CACHE: dict = {"ts": 0.0, "url": ""}


def fetch_sheet_owner_photo_url(force_refresh: bool = False) -> str:
    """
    Dynamically reads the Google Account profile picture (`photoLink`) of the owner of
    `Crypto_Trades_Journal` via Google Drive API v3 (cached for 6 hours, zero hardcoded URLs).
    """
    import time as _t
    import re as _re
    import requests as _req

    now = _t.time()
    if (not force_refresh) and _OWNER_PHOTO_CACHE.get("url") and (now - float(_OWNER_PHOTO_CACHE.get("ts", 0.0))) < 21600.0:
        return str(_OWNER_PHOTO_CACHE["url"])

    try:
        sa_dict = _load_service_account_dict()
        if not sa_dict:
            return str(_OWNER_PHOTO_CACHE.get("url") or "")
        creds = ServiceAccountCredentials.from_json_keyfile_dict(sa_dict, ["https://www.googleapis.com/auth/drive"])
        tok = creds.get_access_token().access_token
        target_sheet = os.getenv("GOOGLE_SHEET_NAME", "Crypto_Trades_Journal")
        book = gspread.authorize(creds).open(target_sheet)
        resp = _req.get(
            f"https://www.googleapis.com/drive/v3/files/{book.id}",
            params={"fields": "owners(displayName,emailAddress,photoLink)"},
            headers={"Authorization": f"Bearer {tok}"},
            timeout=6,
        )
        if resp.status_code == 200:
            owners = (resp.json() or {}).get("owners") or []
            for ow in owners:
                link = str((ow or {}).get("photoLink") or "").strip()
                if link:
                    link = _re.sub(r"=s\d+(-c)?$", "=s128", link)
                    _OWNER_PHOTO_CACHE.update({"ts": now, "url": link})
                    return link
    except Exception:
        pass
    return str(_OWNER_PHOTO_CACHE.get("url") or "")
