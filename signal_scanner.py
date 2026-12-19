"""
24/7 Headless AutoTrade & Signal Daemon (`v42 MTF V1a 1D/4H/1H` + optional `v40` Manual Box Sweep Alerts).

Designed to run continuously as a `systemd` service on the allowlisted GCP Static IP VM
(`coindcx-static-proxy`, `35.230.95.39`) so AutoTrade, 4H 50% scale-outs, BE SL ratchets, and
1D 50 EMA runner exits never pause when Streamlit Community Cloud hibernates.

Usage:
    python signal_scanner.py --daemon --deployment main --direct-egress --interval 60
    python signal_scanner.py --once --deployment main --dry-run
"""
from __future__ import annotations

import argparse
import os
import signal
import sys
import threading
import time
from datetime import datetime

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT_DIR, ".env"))
except Exception:
    pass


_STOP_REQUESTED = False


def _handle_stop_signal(signum, _frame):
    global _STOP_REQUESTED
    _STOP_REQUESTED = True
    print(f"[GCP Daemon] Received signal {signum}; shutting down cleanly after current cycle...", flush=True)


def run_one_cycle(
    deployment: str = "main",
    host_label: str = "gcp_vm",
    pairs_override: list[str] | None = None,
    dry_run: bool = False,
    publish_heartbeat: bool = True,
) -> dict:
    """
    Executes one full 24/7 headless daemon scan + position-management + heartbeat cycle.
    Sets the active thread name to `CryptoTradeAssistantDaemon_v{N}` so `signal_monitor`
    runs full `manage_exchange=True` live position & 4H/1D split-exit checks.
    """
    import coindcx_engine as eng
    import signal_monitor as sm
    import strategies as strategy_registry

    prev_tname = threading.current_thread().name
    threading.current_thread().name = f"CryptoTradeAssistantDaemon_v{eng._REQUIRED_DAEMON_VERSION}"
    now_ist = datetime.now(eng.IST).strftime("%Y-%m-%d %H:%M:%S IST")
    summary: dict = {
        "ts_ist": now_ist,
        "deployment": deployment,
        "daemon_version": int(eng._REQUIRED_DAEMON_VERSION),
        "wallet_live": False,
        "open_positions": 0,
        "autotrade_enabled": False,
        "watch_pairs": [],
        "signals_processed": 0,
        "manual_signals": 0,
        "heartbeat_ok": False,
        "error": "",
    }
    try:
        # 1. Pull latest UI toggles (`enabled`, `manual_trade_enabled`, `strategy_tuning`, etc.) from Google Sheet
        if not dry_run:
            eng.sync_durable_config_from_sheet(deployment_id=deployment, force=True)

        # 2. Refresh live CoinDCX Futures wallet & open positions synchronously
        wallet_data = None
        positions_data = None
        if not dry_run:
            wallet_data = eng._fetch_coindcx_futures_balance_sync()
            positions_data = eng._fetch_coindcx_active_positions_sync(return_none_on_error=True)
            summary["wallet_live"] = bool(isinstance(wallet_data, dict) and wallet_data.get("is_live_api"))
            summary["open_positions"] = len(positions_data) if isinstance(positions_data, list) else -1

        # 3. Apply idempotent migrations (keeps headless daemon aligned with Streamlit UI)
        if not dry_run:
            if eng.is_staging_environment():
                eng.migrate_staging_row2_fresh_start_if_needed()
                eng.rebalance_staging_paper_wallet_if_due()
            else:
                eng.migrate_main_row2_1coin_5x_if_needed()
                eng.migrate_main_box_fixed_rr_if_needed()
            eng.migrate_recommended_autotrade_v3_if_needed()
            eng.migrate_mtf_ema50_v2_if_needed()
            eng.migrate_v37_clean_ui_if_needed()
            eng.migrate_v39_box_auto_rules_if_needed()
            eng.migrate_v40_box_hardening_if_needed()
            eng.migrate_v41_mtf_auto_v40_manual_if_needed()
            eng.migrate_v42_v1a_rule_ab_if_needed()
            eng.migrate_v43_dual_autotrade_if_needed()

        # 4. Resolve AutoTrade parameters (MTF V1a + optional Box Sweep AutoTrade)
        auto_cfg = eng.get_autotrade_config()
        _is_stg = eng.is_staging_environment()
        _def_lev = eng.get_effective_default_leverage()
        rot = eng.get_rotational_margin_inr(leverage=_def_lev)
        _fallback_m = eng.STAGING_DAILY_RESET_WALLET_INR if _is_stg else eng.DEFAULT_WALLET_INR
        m_inr = float(auto_cfg.get("single_trade_margin_inr") or rot.get("margin_inr", _fallback_m))
        lev = int(auto_cfg.get("leverage") or _def_lev)
        u_inr = float(eng.get_coindcx_live_usdt_inr_rate())
        _auto_mode = strategy_registry.UI_AUTOTRADE_MODE
        _box_auto_on = bool(auto_cfg.get("box_autotrade_enabled", False))
        if pairs_override:
            watch_pairs = list(pairs_override)
        elif _auto_mode == "mtf_ema50_1d_4h_1h" and not _box_auto_on:
            watch_pairs = list(strategy_registry.mtf_allowed_autotrade_pairs())
        else:
            watch_pairs = eng.get_high_volatility_watchlist(top_n=12)
        _auto_flag = (
            False
            if dry_run
            else (
                bool(auto_cfg.get("paper_autotrade_enabled", True))
                if _is_stg
                else bool(auto_cfg.get("enabled", False))
            )
        )
        _send_flag = False if dry_run else bool(auto_cfg.get("email_alerts_enabled", False if _is_stg else True))
        _scan_strat_ids = list(strategy_registry.autotrade_mode_strategy_ids(_auto_mode))
        if _auto_mode == "mtf_ema50_1d_4h_1h" and _box_auto_on and "box_theory" not in _scan_strat_ids:
            _scan_strat_ids.append("box_theory")

        summary["autotrade_enabled"] = bool(_auto_flag or (not dry_run and _box_auto_on))
        summary["watch_pairs"] = watch_pairs

        # 5. Run AutoTrade scan + active position management
        res = sm.scan_and_alert(
            pairs=watch_pairs,
            margin_inr=m_inr,
            leverage=lev,
            usd_inr=u_inr,
            send=_send_flag,
            strategy_ids=_scan_strat_ids,
            autotrade=_auto_flag,
        ) or []
        summary["signals_processed"] = len(res)
        for r in res:
            sig = r.get("signal") or {}
            tag = f"{sig.get('signal', '?')} ({sig.get('strategy_name', sig.get('strategy_id', 'box_theory'))})"
            print(f"[{now_ist}] {r.get('pair', '?')} {tag} -> {r.get('message', '')}", flush=True)

        # 6. Optional v40 Hardened Box Sweep Manual Trade signal alerts (NEVER AutoTraded)
        if (
            _auto_mode != "box_theory"
            and bool(auto_cfg.get("manual_trade_enabled", False))
            and hasattr(sm, "scan_manual_trade_signals")
        ):
            _manual_watch = eng.get_high_volatility_watchlist(top_n=12)
            m_res = sm.scan_manual_trade_signals(
                pairs=_manual_watch,
                margin_inr=m_inr,
                leverage=lev,
                usd_inr=u_inr,
                send_emails=_send_flag,
                bypass_cache=True,
            ) or []
            summary["manual_signals"] = len(m_res)

        # 7. Publish live account snapshot + GCP daemon heartbeat lease to `_Live_Account_Sync`
        if publish_heartbeat and not dry_run and not _is_stg:
            summary["heartbeat_ok"] = eng.publish_external_daemon_heartbeat(
                wallet_data=wallet_data,
                positions_data=positions_data,
                host=host_label,
                deployment=deployment,
                autotrade_enabled=_auto_flag,
                watch_pairs=watch_pairs,
                status="running",
            )
    except Exception as exc:
        summary["error"] = str(exc)
        print(f"[{now_ist}] [GCP Daemon Cycle Error]: {exc}", flush=True)
    finally:
        threading.current_thread().name = prev_tname

    return summary


def main():
    import coindcx_engine as eng
    _ver = int(getattr(eng, "_REQUIRED_DAEMON_VERSION", 42))
    ap = argparse.ArgumentParser(description=f"24/7 Headless CoinDCX v{_ver} AutoTrade Daemon")
    ap.add_argument("--daemon", action="store_true", help="Run continuously as the primary 24/7 GCP VM daemon")
    ap.add_argument("--once", action="store_true", help="Execute a single scan cycle and exit")
    ap.add_argument("--dry-run", action="store_true", help="Skip live CoinDCX mutations, emails, and Sheet heartbeat writes")
    ap.add_argument("--interval", type=int, default=60, help="Seconds between scan cycles (default: 60)")
    ap.add_argument("--deployment", type=str, default=os.getenv("APP_DEPLOYMENT_ID", "main"), help="Deployment ID in _AutoTrade_State (default: main)")
    ap.add_argument("--host-label", type=str, default=os.getenv("DAEMON_HOST_LABEL", "gcp_vm"), help="Heartbeat host label (default: gcp_vm)")
    ap.add_argument("--direct-egress", action="store_true", help="Connect directly to api.coindcx.com (use when running on allowlisted GCP VM 35.230.95.39)")
    ap.add_argument("--pairs", nargs="*", default=None, help="Optional override list of pairs")
    args = ap.parse_args()

    os.environ["APP_DEPLOYMENT_ID"] = str(args.deployment or "main").strip()
    if args.direct_egress or (args.daemon and not os.getenv("COINDCX_PROXY_URL")):
        os.environ["COINDCX_DIRECT_EGRESS"] = "1"

    signal.signal(signal.SIGTERM, _handle_stop_signal)
    signal.signal(signal.SIGINT, _handle_stop_signal)

    print(
        f"[GCP Daemon] Starting v{_ver} Headless AutoTrade Daemon "
        f"(deployment={os.environ['APP_DEPLOYMENT_ID']}, direct_egress={os.getenv('COINDCX_DIRECT_EGRESS', '0')}, "
        f"interval={args.interval}s, dry_run={args.dry_run})",
        flush=True,
    )

    cycle_num = 0
    while not _STOP_REQUESTED:
        cycle_num += 1
        t0 = time.time()
        summary = run_one_cycle(
            deployment=os.environ["APP_DEPLOYMENT_ID"],
            host_label=args.host_label,
            pairs_override=args.pairs,
            dry_run=bool(args.dry_run),
            publish_heartbeat=bool(args.daemon or not args.dry_run),
        )
        elapsed = time.time() - t0
        print(
            f"[{summary['ts_ist']}] Cycle #{cycle_num} done in {elapsed:.1f}s | "
            f"wallet_live={summary['wallet_live']} | open_pos={summary['open_positions']} | "
            f"autotrade={summary['autotrade_enabled']} | pairs={summary['watch_pairs']} | "
            f"signals={summary['signals_processed']} | hb_ok={summary['heartbeat_ok']}"
            + (f" | err={summary['error']}" if summary.get("error") else ""),
            flush=True,
        )
        if args.once or _STOP_REQUESTED:
            break
        sleep_rem = max(5.0, float(args.interval) - elapsed)
        deadline = time.time() + sleep_rem
        while not _STOP_REQUESTED and time.time() < deadline:
            time.sleep(min(2.0, max(0.2, deadline - time.time())))

    # On graceful shutdown (e.g. systemctl stop/restart), publish status="stopped" so Streamlit failover activates immediately
    if not args.dry_run and args.daemon:
        try:
            import coindcx_engine as eng
            eng.publish_external_daemon_heartbeat(
                host=args.host_label,
                deployment=os.environ["APP_DEPLOYMENT_ID"],
                autotrade_enabled=False,
                watch_pairs=[],
                status="stopped",
            )
        except Exception:
            pass
    print("[GCP Daemon] Stopped cleanly.", flush=True)


if __name__ == "__main__":
    main()
