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
import re
import signal
import subprocess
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
_AUTO_UPDATE_INTERVAL_SEC = 300.0
_FAILED_UPDATE_SHAS: set[str] = set()
_LAST_DAEMON_AUTOTRADE_ERR: str = ""
_LAST_DAEMON_CANARY: dict | None = None
_COMPILE_CHECK_FILES = (
    "signal_scanner.py",
    "coindcx_engine.py",
    "strategies.py",
    "signal_monitor.py",
    "sheets_logger.py",
)
_SHA40_RE = re.compile(r"^[0-9a-f]{40}$")


def _is_self_update_allowed(repo_dir: str = ROOT_DIR) -> bool:
    """Strictly restricts self-update resets to the production GCP VM install path (or explicit opt-in)."""
    if str(os.getenv("COINDCX_ALLOW_SELF_UPDATE", "")).strip() == "1":
        return True
    try:
        return os.path.realpath(repo_dir) == "/opt/coindcx-box-bot"
    except Exception:
        return False


def _git_cmd(repo_dir: str, *args: str, timeout: int = 30) -> subprocess.CompletedProcess:
    cmd = ["git", "-c", f"safe.directory={repo_dir}", "-C", repo_dir, *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def check_and_apply_self_update(
    branch: str = "main",
    repo_dir: str = ROOT_DIR,
    failed_shas: set[str] | None = None,
    require_prod_path: bool = True,
) -> dict:
    """
    Hands-free, rollback-safe self-updater for the 24/7 GCP VM daemon.
    Compares local HEAD against `origin/<branch>` via `git ls-remote`; if a new commit exists:
      1. Fetches `origin/<branch>`, checks whether `requirements-daemon.txt` changed.
      2. Hard-resets to `origin/<branch>`.
      3. Installs dependencies ONLY if `requirements-daemon.txt` changed.
      4. Runs `py_compile` across core daemon modules; rolls back to `local_sha` on any error.
    Returns status dict with `updated=True` only when verified and ready for systemd restart.
    """
    branch = str(branch or "main").strip()
    if branch != "main":
        return {"updated": False, "status": "unsupported_branch", "branch": branch}
    if require_prod_path and not _is_self_update_allowed(repo_dir):
        return {"updated": False, "status": "not_prod_host"}
    bad_shas = failed_shas if failed_shas is not None else _FAILED_UPDATE_SHAS
    try:
        loc_r = _git_cmd(repo_dir, "rev-parse", "HEAD", timeout=10)
        local_sha = loc_r.stdout.strip().lower()
        if loc_r.returncode != 0 or not _SHA40_RE.match(local_sha):
            return {"updated": False, "status": "local_sha_error", "error": (loc_r.stderr or "").strip()[:200]}

        rem_r = _git_cmd(repo_dir, "ls-remote", "--heads", "origin", branch, timeout=20)
        if rem_r.returncode != 0 or not rem_r.stdout.strip():
            return {"updated": False, "status": "ls_remote_error", "error": (rem_r.stderr or "").strip()[:200]}
        remote_sha = rem_r.stdout.strip().split()[0].lower()
        if not _SHA40_RE.match(remote_sha):
            return {"updated": False, "status": "bad_remote_sha", "remote_sha": remote_sha[:16]}
        if remote_sha == local_sha:
            return {"updated": False, "status": "up_to_date", "local_sha": local_sha[:7], "remote_sha": remote_sha[:7]}
        if remote_sha in bad_shas:
            return {"updated": False, "status": "skipped_failed_sha", "local_sha": local_sha[:7], "remote_sha": remote_sha[:7]}

        f_r = _git_cmd(repo_dir, "fetch", "origin", branch, timeout=45)
        if f_r.returncode != 0:
            return {"updated": False, "status": "fetch_error", "error": (f_r.stderr or "").strip()[:200]}

        diff_r = _git_cmd(repo_dir, "diff", "--name-only", local_sha, remote_sha, timeout=15)
        req_changed = "requirements-daemon.txt" in (diff_r.stdout or "").splitlines()

        co_r = _git_cmd(repo_dir, "checkout", branch, timeout=15)
        if co_r.returncode != 0:
            return {"updated": False, "status": "checkout_error", "error": (co_r.stderr or "").strip()[:200]}
        rs_r = _git_cmd(repo_dir, "reset", "--hard", f"origin/{branch}", timeout=20)
        if rs_r.returncode != 0:
            return {"updated": False, "status": "reset_error", "error": (rs_r.stderr or "").strip()[:200]}

        if req_changed:
            req_path = os.path.join(repo_dir, "requirements-daemon.txt")
            if os.path.exists(req_path):
                pip_r = subprocess.run(
                    [sys.executable, "-m", "pip", "install", "--quiet", "-r", req_path],
                    capture_output=True, text=True, timeout=180,
                )
                if pip_r.returncode != 0:
                    _git_cmd(repo_dir, "reset", "--hard", local_sha, timeout=20)
                    bad_shas.add(remote_sha)
                    return {
                        "updated": False, "status": "pip_rollback",
                        "local_sha": local_sha[:7], "remote_sha": remote_sha[:7],
                        "error": (pip_r.stderr or pip_r.stdout or "").strip()[:200],
                    }

        chk_files = [os.path.join(repo_dir, fn) for fn in _COMPILE_CHECK_FILES if os.path.exists(os.path.join(repo_dir, fn))]
        if chk_files:
            comp_r = subprocess.run(
                [sys.executable, "-m", "py_compile", *chk_files],
                capture_output=True, text=True, timeout=45,
            )
            if comp_r.returncode != 0:
                _git_cmd(repo_dir, "reset", "--hard", local_sha, timeout=20)
                bad_shas.add(remote_sha)
                return {
                    "updated": False, "status": "compile_rollback",
                    "local_sha": local_sha[:7], "remote_sha": remote_sha[:7],
                    "error": (comp_r.stderr or comp_r.stdout or "").strip()[:200],
                }

        return {
            "updated": True,
            "status": "updated",
            "local_sha": local_sha[:7],
            "remote_sha": remote_sha[:7],
            "req_installed": bool(req_changed),
        }
    except Exception as exc:
        return {"updated": False, "status": "exception", "error": str(exc)[:200]}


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

        # 2. Refresh live CoinDCX Futures wallet & open positions synchronously (Main live only)
        wallet_data = None
        positions_data = None
        direct_auth_ok = True
        if not dry_run:
            if eng.is_staging_environment():
                wallet_data = eng.get_paper_wallet_snapshot()
                positions_data = eng.get_staging_paper_positions()
                summary["wallet_live"] = True
                summary["open_positions"] = len(positions_data)
            else:
                wallet_data = eng._fetch_coindcx_futures_balance_sync()
                positions_data = eng._fetch_coindcx_active_positions_sync(return_none_on_error=True)
                direct_auth_ok = bool(
                    isinstance(wallet_data, dict)
                    and wallet_data.get("is_live_api")
                    and (not eng._PERSIST.get("using_sheet_bridge"))
                    and ("Synced via" not in str(wallet_data.get("source") or ""))
                )
                summary["wallet_live"] = direct_auth_ok
                summary["open_positions"] = len(positions_data) if isinstance(positions_data, list) else -1

        # 3. Apply idempotent migrations (keeps headless daemon aligned with Streamlit UI)
        if not dry_run:
            if eng.is_staging_environment():
                eng.migrate_staging_row2_fresh_start_if_needed()
                eng.migrate_staging_3lakh_3slot_10x_if_needed()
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
            eng.migrate_v46_parity_and_upgrades_if_needed()
            eng.migrate_v47_active_manager_and_capital_opt2_if_needed()
            eng.migrate_v48_leverage_sync_and_live_canary_if_needed()
            eng.migrate_v49_rec_b_sl_reduction_if_needed()
            eng.migrate_v50_b1_1h200_all12_7x_if_needed()
            eng.sync_autotrade_version_defaults_if_needed()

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
            if (dry_run or (not _is_stg and not direct_auth_ok))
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
        global _LAST_DAEMON_AUTOTRADE_ERR
        summary["signals_processed"] = len(res)
        for r in res:
            sig = r.get("signal") or {}
            tag = f"{sig.get('signal', '?')} ({sig.get('strategy_name', sig.get('strategy_id', 'box_theory'))})"
            print(f"[{now_ist}] {r.get('pair', '?')} {tag} -> {r.get('message', '')}", flush=True)
            if r.get("autotraded"):
                _LAST_DAEMON_AUTOTRADE_ERR = ""
            elif r.get("autotrade_error"):
                _LAST_DAEMON_AUTOTRADE_ERR = f"[{now_ist}] {r.get('pair', '?')}: {r.get('autotrade_error')}"
        summary["last_autotrade_error"] = _LAST_DAEMON_AUTOTRADE_ERR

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
        #    CRITICAL: If direct CoinDCX auth failed on this VM (`not direct_auth_ok`, e.g. stale VM `.env` key),
        #    yield leadership (`status="degraded_auth"`, `direct_auth_ok=False`) so Streamlit Cloud `main`
        #    (with valid `st.secrets` key via Static IP Proxy) takes over live order execution immediately!
        if publish_heartbeat and not dry_run and not _is_stg:
            if not direct_auth_ok:
                _k_pref = str((wallet_data or {}).get("_key_prefix") or (eng._get_coindcx_credentials()[0] or "")[:8])
                _hb_status = "degraded_auth"
                _hb_err = (
                    f"GCP VM .env API key ({_k_pref}...) returned HTTP 401 on CoinDCX — "
                    f"auto-failed over live execution to Streamlit Cloud main."
                )
                # Do NOT overwrite a verified `ok: true` canary from Streamlit Cloud with a 401 VM canary
                _hb_canary = _LAST_DAEMON_CANARY if (isinstance(_LAST_DAEMON_CANARY, dict) and _LAST_DAEMON_CANARY.get("ok")) else None
                if _hb_canary is None:
                    try:
                        import sheets_logger as _sl_prev
                        _prev_snap = _sl_prev.load_live_account_sync_from_sheet(max_age_sec=86400.0) or {}
                        _prev_c = ((_prev_snap.get("daemon_heartbeat") or {}).get("last_canary"))
                        if isinstance(_prev_c, dict) and _prev_c.get("ok"):
                            _hb_canary = _prev_c
                    except Exception:
                        pass
            else:
                _hb_status = "running"
                _hb_err = _LAST_DAEMON_AUTOTRADE_ERR
                _hb_canary = _LAST_DAEMON_CANARY
            summary["heartbeat_ok"] = eng.publish_external_daemon_heartbeat(
                wallet_data=wallet_data if direct_auth_ok else None,
                positions_data=positions_data if direct_auth_ok else None,
                host=host_label,
                deployment=deployment,
                autotrade_enabled=_auto_flag,
                watch_pairs=watch_pairs,
                status=_hb_status,
                auto_update_enabled=bool(auto_cfg.get("gcp_daemon_auto_update", True)),
                last_autotrade_error=_hb_err,
                last_canary=_hb_canary,
                direct_auth_ok=direct_auth_ok,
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
    ap.add_argument("--canary", action="store_true", help="Run a one-shot minimal-margin far-limit (-35%) live CoinDCX order + auto-cancel canary and exit")
    ap.add_argument("--pairs", nargs="*", default=None, help="Optional override list of pairs")
    args = ap.parse_args()

    os.environ["APP_DEPLOYMENT_ID"] = str(args.deployment or "main").strip()
    if args.direct_egress or ((args.daemon or args.canary) and not os.getenv("COINDCX_PROXY_URL")):
        os.environ["COINDCX_DIRECT_EGRESS"] = "1"

    if args.canary:
        import json as _json_c
        canary_res = eng.run_live_order_canary_test()
        print(_json_c.dumps(canary_res, indent=2), flush=True)
        if not args.dry_run and not eng.is_staging_environment():
            eng.publish_external_daemon_heartbeat(
                host=args.host_label,
                deployment=os.environ["APP_DEPLOYMENT_ID"],
                autotrade_enabled=bool(eng.get_autotrade_config().get("enabled", False)),
                watch_pairs=list(eng.MTF_TOP4_HIGHBETA),
                status="running",
                last_canary=canary_res,
            )
        sys.exit(0 if (canary_res.get("ok") or canary_res.get("skipped")) else 1)

    signal.signal(signal.SIGTERM, _handle_stop_signal)
    signal.signal(signal.SIGINT, _handle_stop_signal)

    print(
        f"[GCP Daemon] Starting v{_ver} Headless AutoTrade Daemon "
        f"(deployment={os.environ['APP_DEPLOYMENT_ID']}, direct_egress={os.getenv('COINDCX_DIRECT_EGRESS', '0')}, "
        f"interval={args.interval}s, dry_run={args.dry_run})",
        flush=True,
    )

    cycle_num = 0
    last_update_check_ts = 0.0
    restarting_for_update = False
    global _LAST_DAEMON_CANARY
    if args.daemon and not args.dry_run and os.environ["APP_DEPLOYMENT_ID"] == "main" and not eng.is_staging_environment():
        try:
            _LAST_DAEMON_CANARY = eng.run_live_order_canary_test()
            print(
                f"[GCP Startup Canary] ok={_LAST_DAEMON_CANARY.get('ok')} skipped={_LAST_DAEMON_CANARY.get('skipped')} "
                f"pair={_LAST_DAEMON_CANARY.get('pair')} px=${_LAST_DAEMON_CANARY.get('price')} "
                f"lev={_LAST_DAEMON_CANARY.get('leverage')}x ({_LAST_DAEMON_CANARY.get('leverage_sync')}) "
                f"margin=₹{_LAST_DAEMON_CANARY.get('margin_inr')} cancel_verified={_LAST_DAEMON_CANARY.get('cancel_verified')} "
                f"err={_LAST_DAEMON_CANARY.get('error')}",
                flush=True,
            )
        except Exception as _can_err:
            print(f"[GCP Startup Canary Notice]: {_can_err}", flush=True)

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

        # Hands-free auto-update (every 5 min when enabled via Sidebar toggle on production GCP VM)
        if args.daemon and not args.dry_run and os.environ["APP_DEPLOYMENT_ID"] == "main":
            if (time.time() - last_update_check_ts) >= _AUTO_UPDATE_INTERVAL_SEC:
                last_update_check_ts = time.time()
                try:
                    import coindcx_engine as eng
                    if bool(eng.get_autotrade_config().get("gcp_daemon_auto_update", True)):
                        upd_res = check_and_apply_self_update(branch="main", repo_dir=ROOT_DIR)
                        if upd_res.get("updated"):
                            print(
                                f"[GCP Auto-Update] Verified & updated {upd_res.get('local_sha')} -> "
                                f"{upd_res.get('remote_sha')} (req_installed={upd_res.get('req_installed')}); "
                                f"exiting cleanly for systemd restart...",
                                flush=True,
                            )
                            eng.publish_external_daemon_heartbeat(
                                host=args.host_label,
                                deployment=os.environ["APP_DEPLOYMENT_ID"],
                                autotrade_enabled=bool(summary.get("autotrade_enabled")),
                                watch_pairs=summary.get("watch_pairs"),
                                status="updating",
                                commit_sha=str(upd_res.get("remote_sha") or ""),
                                auto_update_enabled=True,
                            )
                            restarting_for_update = True
                            break
                        elif upd_res.get("status") not in ("up_to_date", "not_prod_host"):
                            print(f"[GCP Auto-Update Notice] {upd_res}", flush=True)
                except Exception as upd_exc:
                    print(f"[GCP Auto-Update Error]: {upd_exc}", flush=True)

        sleep_rem = max(5.0, float(args.interval) - elapsed)
        deadline = time.time() + sleep_rem
        while not _STOP_REQUESTED and time.time() < deadline:
            time.sleep(min(2.0, max(0.2, deadline - time.time())))

    # On graceful shutdown (e.g. systemctl stop/restart), publish status="stopped" so Streamlit failover activates immediately.
    # Skip status="stopped" when exiting for self-update so Streamlit stays in warm standby during the 10s systemd restart.
    if not args.dry_run and args.daemon and not restarting_for_update:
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
    print("[GCP Daemon] Restarting onto updated commit..." if restarting_for_update else "[GCP Daemon] Stopped cleanly.", flush=True)


if __name__ == "__main__":
    main()
