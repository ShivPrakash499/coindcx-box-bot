"""
Zero-Lookahead Exhaustion / Reversal-Transition Filter A/B Test on `Experiment` Branch.
Tests 3 classic book/quant protections against lagging-Daily-Bias top/bottom whipsaws:
  - Rule A (Minervini / Connors): 1D Overextension Cap `|close - 1D_EMA50| / 1D_ATR14 <= X`
      * For MTF V1a: hard veto on NEW late entries beyond X * ATR14 (existing runners untouched).
      * For Box Sweep v40: overrides extreme Daily Bias -> NEUTRAL (allows Spring/Upthrust fades, stops chasing bottom/top).
  - Rule B (Clenow / Carver): 2-SL Same-Direction Cooldown (pause coin+direction for 5 days after 2 consecutive full SLs).
  - Rule C (Grimes / Wyckoff):
      * For MTF V1a: ADX Exhaustion / Climax Gate — freeze new entries if (1D ADX > 35 & falling vs 3d ago)
        OR within 2 days after a 1D climax bar (range >= 2.0 * ATR14 & vol >= 2.0 * SMA20(vol)).
      * For Box Sweep v40: Wyckoff Volume Gate on 2x30m Broken-Box breakouts (break bar vol >= 1.25 * SMA20(vol)).

Strict Causality:
  - All 1D / 4H / 1H / 30m indicators strictly completed (`searchsorted(..., side="right") - 1`).
  - Pessimistic intra-bar order (Liq -> SL -> Scale-Out -> Exit).
  - Realism costs (+0.05%/side slip + 0.01%/8h funding).
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd

REPO_DIR = os.path.dirname(os.path.abspath(__file__))
if REPO_DIR not in sys.path:
    sys.path.insert(0, REPO_DIR)

import coindcx_engine as eng
import mtf_ab_variants as m
import strategies as st_mod

DATA_DIR = os.path.join(REPO_DIR, ".cache", "historical_candles_3yr")
TOP4 = [
    ("B-ETH_USDT", "ETHUSDT"),
    ("B-SOL_USDT", "SOLUSDT"),
    ("B-DOGE_USDT", "DOGEUSDT"),
    ("B-XRP_USDT", "XRPUSDT"),
]
PAIRS_12 = [
    ("B-BTC_USDT", "BTCUSDT"), ("B-ETH_USDT", "ETHUSDT"), ("B-SOL_USDT", "SOLUSDT"),
    ("B-XRP_USDT", "XRPUSDT"), ("B-DOGE_USDT", "DOGEUSDT"), ("B-SUI_USDT", "SUIUSDT"),
    ("B-APT_USDT", "APTUSDT"), ("B-AVAX_USDT", "AVAXUSDT"), ("B-NEAR_USDT", "NEARUSDT"),
    ("B-INJ_USDT", "INJUSDT"), ("B-FET_USDT", "FETUSDT"), ("B-RENDER_USDT", "RENDERUSDT"),
]


def prepare_mtf_bundle(d1_raw: pd.DataFrame, d15_raw: pd.DataFrame) -> dict:
    b = m.prepare_coin_bundle(d1_raw, d15_raw)
    d1s = d1_raw.sort_values("timestamp").reset_index(drop=True)
    h = d1s["high"].to_numpy(np.float64)
    l = d1s["low"].to_numpy(np.float64)
    c = d1s["close"].to_numpy(np.float64)
    v = d1s["volume"].to_numpy(np.float64) if "volume" in d1s.columns else np.ones(len(c))
    atr14 = m.compute_atr_wilder(h, l, c, 14)
    e50 = b["d1"]["e50"]
    adx = b["d1"]["adx"]
    vol_sma20 = pd.Series(v).rolling(20, min_periods=1).mean().to_numpy(np.float64)

    with np.errstate(divide="ignore", invalid="ignore"):
        ext_atr = np.where(atr14 > 0, (c - e50) / atr14, 0.0)

    # Rule C: ADX > 35 and falling vs 3 days ago OR 1D climax bar (within last 2 completed days)
    adx_exhaust = np.zeros(len(c), dtype=bool)
    climax_raw = (h - l >= 2.0 * atr14) & (vol_sma20 > 0) & (v >= 2.0 * vol_sma20)
    climax_cool = np.zeros(len(c), dtype=bool)
    for i in range(3, len(c)):
        if adx[i] > 35.0 and adx[i] < adx[i - 3]:
            adx_exhaust[i] = True
        if climax_raw[i] or climax_raw[i - 1]:
            climax_cool[i] = True

    b["d1"]["bias_prod_18"] = st_mod.mtf_daily_bias_series(d1s, adx_min=18.0)[0].astype(np.int8)
    b["d1"]["bias_prod_20"] = st_mod.mtf_daily_bias_series(d1s, adx_min=20.0)[0].astype(np.int8)
    b["d1"]["ext_atr"] = ext_atr
    b["d1"]["rule_c_block"] = adx_exhaust | climax_cool
    return b


def verify_mtf_filter_causality(d1_raw: pd.DataFrame, d15_raw: pd.DataFrame):
    d1_a = d1_raw.sort_values("timestamp").reset_index(drop=True).copy()
    d1_b = d1_a.copy()
    cut = 250
    d1_b.loc[cut:, ["open", "high", "low", "close", "volume"]] *= 2.5
    ba = prepare_mtf_bundle(d1_a, d15_raw)
    bb = prepare_mtf_bundle(d1_b, d15_raw)
    assert np.allclose(ba["d1"]["ext_atr"][:cut], bb["d1"]["ext_atr"][:cut], rtol=1e-12, atol=1e-12)
    assert np.array_equal(ba["d1"]["rule_c_block"][:cut], bb["d1"]["rule_c_block"][:cut])
    print("[CAUSALITY PASS] 1D ATR Overextension & ADX/Climax Exhaustion Gate verified zero-lookahead.")


def sim_mtf_v1a(
    bundles: dict,
    bias_key: str = "bias_prod_20",
    exit_kind: str = "st",
    risk_pct: float = 2.0,
    max_slots: int = 3,
    max_same_dir: int | None = 2,
    rule_a_ext_cap: float | None = None,
    rule_b_cooldown_days: int = 0,
    rule_c_exhaust: bool = False,
) -> dict:
    start_ms = int(pd.Timestamp("2024-12-02", tz="UTC").timestamp() * 1000)
    end_ms = int(pd.Timestamp("2026-12-02", tz="UTC").timestamp() * 1000)
    coin_sigs, coin_bars, all_ts = {}, {}, set()
    for pair, bdl in bundles.items():
        d1, d4, d1h = bdl["d1"], bdl["d4"], bdl["d1h"]
        ct_arr = d1h["close_ts"]
        i1d_a = np.searchsorted(d1["close_ts"], ct_arr, side="right") - 1
        i4_a = np.searchsorted(d4["close_ts"], ct_arr, side="right") - 1
        sigs, bars = {}, {}
        prev_i4 = prev_i1d = -1
        c4_l = c4_s = 0
        for i in range(25, len(ct_arr)):
            ct = int(ct_arr[i])
            if ct < start_ms or ct > end_ms:
                continue
            i1d, i4 = int(i1d_a[i]), int(i4_a[i])
            if i1d < 55 or i4 < 20:
                continue
            new4, new1 = (i4 != prev_i4), (i1d != prev_i1d)
            if new4:
                prev_i4 = i4
                c4_l = c4_l + 1 if d4["c"][i4] < d4["e50"][i4] else 0
                c4_s = c4_s + 1 if d4["c"][i4] > d4["e50"][i4] else 0
            if new1:
                prev_i1d = i1d
            st4 = int(d4["st_dir"][i4])
            sc_l = (new4 and c4_l >= 2) if exit_kind == "ema" else (new4 and st4 == -1)
            sc_s = (new4 and c4_s >= 2) if exit_kind == "ema" else (new4 and st4 == 1)
            ex_l = new1 and d1["c"][i1d] < d1["e50"][i1d]
            ex_s = new1 and d1["c"][i1d] > d1["e50"][i1d]
            bars[ct] = {
                "h": float(d1h["h"][i]), "l": float(d1h["l"][i]), "c": float(d1h["c"][i]),
                "sc_l": bool(sc_l), "sc_s": bool(sc_s), "ex_l": bool(ex_l), "ex_s": bool(ex_s),
            }
            bs = int(d1[bias_key][i1d])
            if bs == 0:
                continue
            # Rule A: block NEW entries when already stretched > X * 1D ATR14 from 1D 50 EMA
            if rule_a_ext_cap is not None:
                ext_1d = float(d1["ext_atr"][i1d])
                if (bs == 1 and ext_1d > rule_a_ext_cap) or (bs == -1 and ext_1d < -rule_a_ext_cap):
                    continue
            # Rule C: ADX > 35 & falling OR post-climax 2-day cool-off
            if rule_c_exhaust and bool(d1["rule_c_block"][i1d]):
                continue
            atr4, ma4 = float(d4["atr"][i4]), float(d4["e50"][i4])
            if atr4 <= 0 or ma4 <= 0:
                continue
            touched = any(
                (bs == 1 and d4["l"][k] <= d4["e50"][k] + 0.5 * d4["atr"][k] and d4["h"][k] >= d4["e50"][k] - 1.5 * d4["atr"][k])
                or (bs == -1 and d4["h"][k] >= d4["e50"][k] - 0.5 * d4["atr"][k] and d4["l"][k] <= d4["e50"][k] + 1.5 * d4["atr"][k])
                for k in range(max(0, i4 - 3), i4 + 1)
            )
            if not touched:
                continue
            ext = bs * (float(d1h["c"][i]) - ma4) / atr4
            if ext > 2.0 or ext < -1.5:
                continue
            co, ch, cl, cc = float(d1h["o"][i]), float(d1h["h"][i]), float(d1h["l"][i]), float(d1h["c"][i])
            pc, pe, ec = float(d1h["c"][i - 1]), float(d1h["e50"][i - 1]), float(d1h["e50"][i])
            ok = ((pc <= pe or cl <= ec) and cc > ec and cc > co) if bs == 1 else ((pc >= pe or ch >= ec) and cc < ec and cc < co)
            if not ok:
                continue
            sw_hi = float(np.max(d4["h"][max(0, i4 - 4):i4 + 1]))
            sw_lo = float(np.min(d4["l"][max(0, i4 - 4):i4 + 1]))
            raw_sl = (
                min(sw_lo, float(np.min(d1h["l"][max(0, i - 3):i + 1]))) - 0.5 * atr4
                if bs == 1
                else max(sw_hi, float(np.max(d1h["h"][max(0, i - 3):i + 1]))) + 0.5 * atr4
            )
            sl_p = abs(cc - raw_sl) / cc * 100.0
            if 0.8 <= sl_p <= 12.0:
                sigs[ct] = {"direction": "LONG" if bs == 1 else "SHORT", "entry": cc, "sl": raw_sl, "sl_pct": sl_p}
        coin_sigs[pair], coin_bars[pair] = sigs, bars
        all_ts.update(bars.keys())

    wallet = peak = 30000.0
    max_dd = 0.0
    open_pos, trades = [], []
    consec_sl: dict[tuple[str, str], int] = {}
    pause_until: dict[tuple[str, str], int] = {}

    def _cl(pos, px, frac, ts, full=True, is_full_sl=False):
        nonlocal wallet
        is_l = pos["d"] == "LONG"
        ex = px * (1 - m.REALISM_SLIP_SIDE if is_l else 1 + m.REALISM_SLIP_SIDE)
        nl = pos["notional"] * frac
        raw = nl * (((ex - pos["e"]) / pos["e"]) if is_l else ((pos["e"] - ex) / pos["e"]))
        ef = nl * (ex / pos["e"]) * m.REALISM_EXIT_FEE
        wallet += raw - ef
        pos["rnet"] += raw - ef - pos["efee"] * frac
        if full:
            net_pnl = pos["rnet"] - pos["ftot"]
            trades.append({"pnl": net_pnl, "entry_ts": pos["ets"]})
            if rule_b_cooldown_days > 0:
                key = (pos["p"], pos["d"])
                if is_full_sl:
                    consec_sl[key] = consec_sl.get(key, 0) + 1
                    if consec_sl[key] >= 2:
                        pause_until[key] = ts + rule_b_cooldown_days * 86400_000
                        consec_sl[key] = 0
                elif net_pnl > 0:
                    consec_sl[key] = 0

    for ts in sorted(all_ts):
        st_open = []
        for pos in open_pos:
            bar = coin_bars[pos["p"]].get(ts)
            if not bar:
                st_open.append(pos)
                continue
            pos["last"] = bar["c"]
            is_l = pos["d"] == "LONG"
            if ts - pos["lf"] >= 8 * 3600_000:
                fc = pos["notional"] * pos["rf"] * m.REALISM_FUNDING_8H
                wallet -= fc
                pos["ftot"] += fc
                pos["lf"] = ts
            liq_d = max(0.01, (1.0 / pos["lev"]) - m.COINDCX_TIER1_MMR)
            liq_px = pos["e"] * (1 - liq_d if is_l else 1 + liq_d)
            if (bar["l"] <= liq_px) if is_l else (bar["h"] >= liq_px):
                _cl(pos, liq_px, pos["rf"], ts, True, is_full_sl=True)
                continue
            if (bar["l"] <= pos["sl"]) if is_l else (bar["h"] >= pos["sl"]):
                _cl(pos, pos["sl"], pos["rf"], ts, True, is_full_sl=(not pos["sc"]))
                continue
            if not pos["sc"] and ((bar["sc_l"] and is_l) or (bar["sc_s"] and not is_l)):
                _cl(pos, bar["c"], 0.5, ts, False)
                pos["rf"], pos["sc"] = 0.5, True
                be_off = max(
                    0.0025,
                    m.REALISM_ENTRY_FEE + m.REALISM_EXIT_FEE + 2 * m.REALISM_SLIP_SIDE
                    + pos["ftot"] / max(1, pos["notional"]) + 0.0005,
                )
                pos["sl"] = pos["e"] * (1 + be_off if is_l else 1 - be_off)
            if (bar["ex_l"] and is_l) or (bar["ex_s"] and not is_l):
                _cl(pos, bar["c"], pos["rf"], ts, True, is_full_sl=False)
                continue
            st_open.append(pos)
        open_pos = st_open

        eq = wallet + sum(
            p["notional"] * p["rf"] * (((p["last"] - p["e"]) / p["e"]) if p["d"] == "LONG" else ((p["e"] - p["last"]) / p["e"]))
            for p in open_pos
        )
        peak = max(peak, eq)
        max_dd = max(max_dd, (peak - eq) / peak * 100.0 if peak > 0 else 0.0)

        if len(open_pos) < max_slots:
            op = {p["p"] for p in open_pos}
            for pair, sm in coin_sigs.items():
                if len(open_pos) >= max_slots:
                    break
                if pair in op:
                    continue
                sig = sm.get(ts)
                if not sig:
                    continue
                if rule_b_cooldown_days > 0 and ts < pause_until.get((pair, sig["direction"]), 0):
                    continue
                if max_same_dir and sum(1 for p in open_pos if p["d"] == sig["direction"]) >= max_same_dir:
                    continue
                lev, _ = m.dynamic_leverage(sig["sl_pct"], 5)
                if lev <= 0:
                    continue
                is_l = sig["direction"] == "LONG"
                ee = sig["entry"] * (1 + m.REALISM_SLIP_SIDE if is_l else 1 - m.REALISM_SLIP_SIDE)
                sd = abs(ee - sig["sl"]) / ee
                if sd <= 0 or (is_l and sig["sl"] >= ee) or ((not is_l) and sig["sl"] <= ee):
                    continue
                free_m = max(0.0, wallet - sum(p["margin"] * p["rf"] for p in open_pos))
                notl = (wallet * risk_pct / 100.0) / (sd + m.REALISM_ENTRY_FEE + m.REALISM_EXIT_FEE + 2 * m.REALISM_SLIP_SIDE)
                mgn = min(free_m * 0.98, notl / lev)
                notl = mgn * lev
                if notl < 2448.0:
                    continue
                efee = notl * m.REALISM_ENTRY_FEE
                wallet -= efee
                open_pos.append({
                    "p": pair, "d": sig["direction"], "e": ee, "sl": sig["sl"], "lev": lev,
                    "margin": mgn, "notional": notl, "rf": 1.0, "sc": False, "ets": ts, "lf": ts,
                    "last": ee, "efee": efee, "rnet": -efee, "ftot": 0.0,
                })
                op.add(pair)

    for pos in open_pos:
        _cl(pos, pos["last"], pos["rf"], end_ms, True)

    return _summarize(trades, wallet, 30000.0, max_dd)


def _summarize(trades: list[dict], end_eq: float, start_eq: float, max_dd: float) -> dict:
    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [abs(t["pnl"]) for t in trades if t["pnl"] <= 0]
    pf = sum(wins) / sum(losses) if losses else (99.9 if wins else 0.0)
    wr = len(wins) / len(trades) * 100.0 if trades else 0.0
    roi = (end_eq - start_eq) / start_eq * 100.0
    ann = ((end_eq / start_eq) ** 0.5 - 1.0) * 100.0 if end_eq > 0 else -100.0
    calmar = (ann / max_dd) if max_dd > 0 else 0.0
    hy, grn = [], 0
    for ws, we in [
        ("2024-12-02", "2025-06-01"),
        ("2025-06-01", "2025-12-01"),
        ("2025-12-01", "2026-06-01"),
        ("2026-06-01", "2026-12-03"),
    ]:
        sm_ = int(pd.Timestamp(ws, tz="UTC").timestamp() * 1000)
        em_ = int(pd.Timestamp(we, tz="UTC").timestamp() * 1000)
        p = sum(t["pnl"] for t in trades if sm_ <= t["entry_ts"] < em_)
        if p > 0:
            grn += 1
        hy.append(round(p))
    return dict(tr=len(trades), wr=wr, pf=pf, eq=end_eq, roi=roi, dd=max_dd, calmar=calmar, grn=grn, hy=hy)


# ----------------------------------------------------------------------------------------------
# Part B: Box Sweep v40 (12 Coins, 2-Year Realism, +1R BE/+1.5R/+2R, 2% Risk, 0.30% Buf, Bias)
# ----------------------------------------------------------------------------------------------
def load_box_coin(pair: str, sym: str):
    df15 = pd.read_parquet(f"{DATA_DIR}/{sym}_15m.parquet").sort_values("timestamp").reset_index(drop=True)
    dfd = pd.read_parquet(f"{DATA_DIR}/{sym}_1d.parquet").sort_values("timestamp").reset_index(drop=True)
    dfd["EMA50"] = dfd["close"].ewm(span=50, adjust=False).mean()
    dfd["EMA200"] = dfd["close"].ewm(span=200, adjust=False).mean()
    h, l, c = dfd["high"].to_numpy(float), dfd["low"].to_numpy(float), dfd["close"].to_numpy(float)
    dfd["ATR14"] = m.compute_atr_wilder(h, l, c, 14)
    dfd["date_str"] = pd.to_datetime(dfd["timestamp"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")
    boxes = {}
    for i in range(1, len(dfd)):
        prev = dfd.iloc[i - 1]
        rh, rl, pc = float(prev["high"]), float(prev["low"]), float(prev["close"])
        e50, e200, atr = float(prev["EMA50"]), float(prev["EMA200"]), float(prev["ATR14"])
        sw = eng.compute_box_swing_levels(dfd.iloc[max(0, i - 30):i])
        boxes[str(dfd["date_str"].iloc[i])] = {
            "RH": eng.round_asset_price(rh), "RL": eng.round_asset_price(rl),
            "MID": eng.round_asset_price((rh + rl) / 2.0, rh),
            "SH": eng.round_asset_price(sw["SH"], rh), "SL": eng.round_asset_price(sw["SL"], rl),
            "NEXT_SH_30D": eng.round_asset_price(sw.get("NEXT_SH_30D", sw["SH"] * 1.015), rh),
            "NEXT_SL_30D": eng.round_asset_price(sw.get("NEXT_SL_30D", sw["SL"] * 0.985), rl),
            "bias": st_mod.classify_daily_ema_bias(pc, e50, e200),
            "ext_atr": ((pc - e50) / atr) if atr > 0 else 0.0,
        }
    df15["EMA50"] = df15["close"].ewm(span=50, adjust=False).mean()
    df15["date_str"] = pd.to_datetime(df15["timestamp"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")
    if "volume" not in df15.columns:
        df15["volume"] = 1.0
    return df15, boxes


def box_trail_sl(is_long: bool, entry: float, init_sl: float, cur_sl: float, px: float) -> tuple[float, int]:
    r_d = abs(entry - init_sl)
    if r_d <= 1e-12:
        return cur_sl, 0
    fav = ((px - entry) / r_d) if is_long else ((entry - px) / r_d)
    be = entry * (1.0025 if is_long else 0.9975)
    if fav >= 2.0:
        cand, stg = (max(be, entry + 1.0 * r_d) if is_long else min(be, entry - 1.0 * r_d)), 3
    elif fav >= 1.5:
        cand, stg = (max(be, entry + 0.5 * r_d) if is_long else min(be, entry - 0.5 * r_d)), 2
    elif fav >= 1.0:
        cand, stg = be, 1
    else:
        return cur_sl, 0
    if (is_long and cand <= cur_sl) or ((not is_long) and cand >= cur_sl):
        return cur_sl, 0
    return cand, stg


def sim_box_v40(loaded_box: dict, rule_a_ext_override: float | None = None, rule_b_cd_days: int = 0, rule_c_vol_mult: float = 0.0) -> dict:
    start_ms = int(pd.Timestamp("2024-12-02", tz="UTC").timestamp() * 1000)
    end_ms = int(pd.Timestamp("2026-12-02", tz="UTC").timestamp() * 1000)
    MAKER = 0.0002 * 1.18
    TAKER = 0.0005 * 1.18
    SLIP = 0.0005
    FUND = 0.0001
    RT_BUF = MAKER + TAKER + 0.0010

    coin_bars, sig_by_ts, all_ts = {}, {}, set()
    for pair, (df15, boxes) in loaded_box.items():
        sub = df15[(df15["timestamp"] >= start_ms - 5 * 86400_000) & (df15["timestamp"] <= end_ms)].reset_index(drop=True)
        ts_a = sub["timestamp"].to_numpy(np.int64)
        o_a, h_a, l_a, c_a = sub["open"].to_numpy(float), sub["high"].to_numpy(float), sub["low"].to_numpy(float), sub["close"].to_numpy(float)
        v_a = sub["volume"].to_numpy(float)
        e50_a = sub["EMA50"].to_numpy(float)
        d_a = sub["date_str"].tolist()
        ts_map = {}
        c30 = []  # (close, vol)
        cur_b = -1
        cur_cnt = 0
        cur_vol = 0.0
        cur_c = 0.0
        for i in range(1, len(sub)):
            ts = int(ts_a[i])
            if ts >= start_ms:
                ts_map[ts] = (h_a[i], l_a[i], c_a[i])
                all_ts.add(ts)
            b_ts = (ts // 1800_000) * 1800_000
            if b_ts != cur_b:
                cur_b, cur_cnt, cur_vol, cur_c = b_ts, 1, v_a[i], c_a[i]
            else:
                cur_cnt += 1
                cur_vol += v_a[i]
                cur_c = c_a[i]
                if cur_cnt == 2:
                    c30.append((float(cur_c), float(cur_vol)))
                    if len(c30) > 24:
                        c30.pop(0)
            if ts < start_ms:
                continue
            box = boxes.get(d_a[i])
            if not box:
                continue
            rh, rl, sh, sl, mid = box["RH"], box["RL"], box["SH"], box["SL"], box["MID"]
            bias = box["bias"]
            if rule_a_ext_override is not None:
                if bias == "BEARISH" and box["ext_atr"] < -rule_a_ext_override:
                    bias = "NEUTRAL"
                elif bias == "BULLISH" and box["ext_atr"] > rule_a_ext_override:
                    bias = "NEUTRAL"
            win = c30[-8:]
            vol_avg = float(np.mean([x[1] for x in c30[-20:]])) if len(c30) >= 5 else 0.0
            up_th, dn_th = sh * 1.003, sl * 0.997
            ru = rd = bu = bd = 0
            last_uv = last_dv = 0.0
            for cl30, v30 in win:
                if sh > 0 and cl30 > up_th:
                    ru += 1
                    if ru >= bu:
                        bu, last_uv = ru, v30
                else:
                    ru = 0
                if sl > 0 and cl30 < dn_th:
                    rd += 1
                    if rd >= bd:
                        bd, last_dv = rd, v30
                else:
                    rd = 0
            up_brk = sh > 0 and bu >= 2 and (rule_c_vol_mult <= 0 or (vol_avg > 0 and last_uv >= rule_c_vol_mult * vol_avg))
            dn_brk = sl > 0 and bd >= 2 and (rule_c_vol_mult <= 0 or (vol_avg > 0 and last_dv >= rule_c_vol_mult * vol_avg))
            co, ch, cl, cc = o_a[i], h_a[i], l_a[i], c_a[i]
            ph, pl, pc = h_a[i - 1], l_a[i - 1], c_a[i - 1]
            rng = ch - cl
            bull_w = (cc > co and cc > pc) or (cc > co and rng > 0 and (min(co, cc) - cl) / rng >= 0.30)
            bear_w = (cc < co and cc < pc) or (cc < co and rng > 0 and (ch - max(co, cc)) / rng >= 0.30)
            sig = None
            box_h = max(rh - rl, rh * 0.015)
            if up_brk and not dn_brk and bias in ("BULLISH", "NEUTRAL"):
                if (pl <= sh or cl <= sh) and min(pl, cl) >= rh * 0.995 and cc > sh and bull_w:
                    entry = eng.round_asset_price(cc, rh)
                    stop = eng.round_asset_price(rh * 0.995, rh)
                    tp = box["NEXT_SH_30D"] if box["NEXT_SH_30D"] > entry * 1.006 else max(sh + box_h, entry * 1.012)
                    if stop < entry < tp:
                        sig = {"pair": pair, "d": "LONG", "single": True, "entry": entry, "stop": stop, "tp1": tp, "tp2": tp}
            elif dn_brk and not up_brk and bias in ("BEARISH", "NEUTRAL"):
                if (ph >= sl or ch >= sl) and max(ph, ch) <= rl * 1.005 and cc < sl and bear_w:
                    entry = eng.round_asset_price(cc, rl)
                    stop = eng.round_asset_price(rl * 1.005, rl)
                    tp = box["NEXT_SL_30D"] if (0 < box["NEXT_SL_30D"] < entry * 0.994) else max(sl * 0.5, min(sl - box_h, entry * 0.988))
                    if stop > entry > tp > 0:
                        sig = {"pair": pair, "d": "SHORT", "single": True, "entry": entry, "stop": stop, "tp1": tp, "tp2": tp}
            if sig is None:
                e50 = e50_a[i]
                sw_rh = (not up_brk) and ph >= rh and cc < rh and max(ph, ch) <= sh * 1.005
                sw_sh = (not up_brk) and ph >= sh and cc < sh and cc <= rh * 1.001 and max(ph, ch) <= sh * 1.012
                sw_rl = (not dn_brk) and pl <= rl and cc > rl and min(pl, cl) >= sl * 0.995
                sw_sl = (not dn_brk) and pl <= sl and cc > sl and cc >= rl * 0.999 and min(pl, cl) >= sl * 0.988
                if bias in ("BEARISH", "NEUTRAL") and (sw_rh or sw_sh) and (cc < co and cc < pc):
                    entry = eng.round_asset_price(cc, rh)
                    t1, _ = st_mod._nearest_box_tp1("SHORT", entry, mid, e50, rl)
                    plan = st_mod.build_two_entry_runner_plan("SHORT", entry, max(sh, ph, ch, entry * 1.008), t1, rl if entry > rl * 1.012 else sl, 5)
                    if plan and plan["stop"] > entry > plan["tp1"] > 0:
                        sig = {"pair": pair, "d": "SHORT", "single": False, "entry": entry, "stop": plan["stop"], "tp1": plan["tp1"], "tp2": plan["tp2"]}
                elif bias in ("BULLISH", "NEUTRAL") and (sw_rl or sw_sl) and (cc > co and cc > pc):
                    entry = eng.round_asset_price(cc, rl)
                    t1, _ = st_mod._nearest_box_tp1("LONG", entry, mid, e50, rh)
                    plan = st_mod.build_two_entry_runner_plan("LONG", entry, min(sl, pl, cl, entry * 0.992), t1, rh if entry < rh * 0.988 else sh, 5)
                    if plan and plan["stop"] < entry < plan["tp1"]:
                        sig = {"pair": pair, "d": "LONG", "single": False, "entry": entry, "stop": plan["stop"], "tp1": plan["tp1"], "tp2": plan["tp2"]}
            if sig is not None:
                sig_by_ts.setdefault(ts, []).append(sig)
        coin_bars[pair] = ts_map

    wallet = peak = 30000.0
    max_dd = 0.0
    open_pos, trades = [], []
    consec_sl, pause_until = {}, {}

    def _cl(pos, px, ts, is_full_sl=False):
        nonlocal wallet
        is_l = pos["d"] == "LONG"
        ex = px * (1 - SLIP if is_l else 1 + SLIP)
        raw = ((ex - pos["e"]) / pos["e"]) if is_l else ((pos["e"] - ex) / pos["e"])
        fc = max(0.0, (ts - pos["ets"]) / 28800_000.0) * FUND * (0.5 if (pos["tp1_hit"] and not pos["single"]) else 1.0)
        if pos["tp1_hit"] and not pos["single"]:
            et1 = pos["tp1"] * (1 - SLIP if is_l else 1 + SLIP)
            r1 = ((et1 - pos["e"]) / pos["e"]) if is_l else ((pos["e"] - et1) / pos["e"])
            net_r = 0.5 * r1 + 0.5 * raw - (MAKER + TAKER) - fc
        else:
            net_r = raw - (MAKER + TAKER) - fc
        pnl = pos["m"] * pos["lev"] * net_r
        wallet += pnl
        trades.append({"pnl": pnl, "entry_ts": pos["ets"]})
        if rule_b_cd_days > 0:
            k = (pos["p"], pos["d"])
            if is_full_sl:
                consec_sl[k] = consec_sl.get(k, 0) + 1
                if consec_sl[k] >= 2:
                    pause_until[k] = ts + rule_b_cd_days * 86400_000
                    consec_sl[k] = 0
            elif pnl > 0:
                consec_sl[k] = 0

    for ts in sorted(all_ts):
        still = []
        for pos in open_pos:
            bar = coin_bars[pos["p"]].get(ts)
            if not bar:
                still.append(pos)
                continue
            bh, bl, bc = bar
            pos["last"] = bc
            is_l = pos["d"] == "LONG"
            if (bl <= pos["sl"]) if is_l else (bh >= pos["sl"]):
                _cl(pos, pos["sl"], ts, is_full_sl=(not pos["tp1_hit"] and pos["stg"] == 0))
                continue
            if pos["single"]:
                if (bh >= pos["tp2"]) if is_l else (bl <= pos["tp2"]):
                    _cl(pos, pos["tp2"], ts)
                    continue
                nsl, stg = box_trail_sl(is_l, pos["e"], pos["isl"], pos["sl"], bc)
                if stg > 0:
                    pos["sl"], pos["stg"] = nsl, max(pos["stg"], stg)
            else:
                if not pos["tp1_hit"] and ((bh >= pos["tp1"]) if is_l else (bl <= pos["tp1"])):
                    pos["tp1_hit"] = True
                    pos["sl"] = (pos["e"] + pos["tp1"]) / 2.0
                if (bh >= pos["tp2"]) if is_l else (bl <= pos["tp2"]):
                    _cl(pos, pos["tp2"], ts)
                    continue
            still.append(pos)
        open_pos = still
        eq = wallet + sum(
            p["m"] * p["lev"] * ((((p["last"] - p["e"]) / p["e"]) if p["d"] == "LONG" else ((p["e"] - p["last"]) / p["e"])) * (0.5 if (p["tp1_hit"] and not p["single"]) else 1.0))
            for p in open_pos
        )
        peak = max(peak, eq)
        max_dd = max(max_dd, (peak - eq) / peak * 100.0 if peak > 0 else 0.0)
        if len(open_pos) < 1 and ts in sig_by_ts:
            for s in sig_by_ts[ts]:
                if len(open_pos) >= 1:
                    break
                if rule_b_cd_days > 0 and ts < pause_until.get((s["pair"], s["d"]), 0):
                    continue
                is_l = s["d"] == "LONG"
                ee = s["entry"] * (1 + SLIP if is_l else 1 - SLIP)
                if (is_l and s["stop"] >= ee) or ((not is_l) and s["stop"] <= ee):
                    continue
                sd = abs(ee - s["stop"]) / ee
                lev, _ = m.dynamic_leverage(sd * 100.0, 5)
                if lev <= 0:
                    continue
                mgn = min(wallet * 0.98, (wallet * 0.02) / (sd + RT_BUF) / lev)
                if mgn * lev < 2448.0:
                    continue
                open_pos.append({
                    "p": s["pair"], "d": s["d"], "single": s["single"], "e": ee, "sl": s["stop"], "isl": s["stop"],
                    "tp1": s["tp1"], "tp2": s["tp2"], "m": mgn, "lev": lev, "tp1_hit": False, "stg": 0, "ets": ts, "last": ee,
                })
    for pos in open_pos:
        _cl(pos, pos["last"], end_ms)
    return _summarize(trades, wallet, 30000.0, max_dd)


def print_row(lbl: str, r: dict):
    hy_s = " / ".join(f"{x:+,}" for x in r["hy"])
    print(
        f"| {lbl} | {r['tr']} | {r['wr']:.1f}% | {r['pf']:.2f} | ₹{r['eq']:,.0f} | "
        f"{r['roi']:+.1f}% | {r['dd']:.1f}% | {r['calmar']:.2f} | {r['grn']}/4 | {hy_s} |"
    )


def main():
    t0 = time.time()
    mtf_b = {}
    for pair, sym in TOP4:
        d1 = pd.read_parquet(f"{DATA_DIR}/{sym}_1d.parquet")
        d15 = pd.read_parquet(f"{DATA_DIR}/{sym}_15m.parquet")
        mtf_b[pair] = prepare_mtf_bundle(d1, d15)
        if pair == "B-ETH_USDT":
            verify_mtf_filter_causality(d1, d15)

    hdr = "| Config | Trades | WR | PF | End Eq | 2Y ROI | Max DD | Calmar | Green HY | H1 / H2 / H3 / H4 (₹) |"
    sep = "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"

    print("\n=== TABLE 1: MTF V1a PROD-BIAS (Top-4, 3-Slot, Max 2 Same-Dir, 2.0% Risk, Realism, 2024-12->2026-12) ===")
    print(hdr)
    print(sep)
    for lbl, kw in [
        ("Control: V1a Prod-Bias (as-is)", dict()),
        ("+ Rule A: 1D Ext <= 2.0x ATR", dict(rule_a_ext_cap=2.0)),
        ("+ Rule A: 1D Ext <= 2.5x ATR", dict(rule_a_ext_cap=2.5)),
        ("+ Rule A: 1D Ext <= 3.0x ATR", dict(rule_a_ext_cap=3.0)),
        ("+ Rule B: 2-SL Cooldown (3d)", dict(rule_b_cooldown_days=3)),
        ("+ Rule B: 2-SL Cooldown (5d)", dict(rule_b_cooldown_days=5)),
        ("+ Rule C: ADX>35 Falling / Climax", dict(rule_c_exhaust=True)),
        ("Combo A(2.5) + B(5d)", dict(rule_a_ext_cap=2.5, rule_b_cooldown_days=5)),
        ("Combo A(2.5) + C", dict(rule_a_ext_cap=2.5, rule_c_exhaust=True)),
        ("Combo B(5d) + C", dict(rule_b_cooldown_days=5, rule_c_exhaust=True)),
        ("Combo A(2.5) + B(5d) + C (2.0% risk)", dict(rule_a_ext_cap=2.5, rule_b_cooldown_days=5, rule_c_exhaust=True)),
        ("Combo A(2.5) + B(5d) + C (1.5% risk)", dict(rule_a_ext_cap=2.5, rule_b_cooldown_days=5, rule_c_exhaust=True, risk_pct=1.5)),
    ]:
        print_row(lbl, sim_mtf_v1a(mtf_b, **kw))

    print("\n=== TABLE 2: CONTROL MTF ETH SOLO (ADX>=18, 2.0% Risk, Realism) — SANITY CHECK ===")
    print(hdr)
    print(sep)
    eth_b = {"B-ETH_USDT": mtf_b["B-ETH_USDT"]}
    for lbl, kw in [
        ("Control ETH Solo (as-is)", dict(bias_key="bias_prod_18", exit_kind="ema", max_slots=1, max_same_dir=1)),
        ("ETH Solo + A(2.5)+B(5d)+C", dict(bias_key="bias_prod_18", exit_kind="ema", max_slots=1, max_same_dir=1, rule_a_ext_cap=2.5, rule_b_cooldown_days=5, rule_c_exhaust=True)),
    ]:
        print_row(lbl, sim_mtf_v1a(eth_b, **kw))

    print("\n=== TABLE 3: BOX SWEEP v40 (12 Coins, 1-Slot, 2.0% Risk, Realism, 2024-12->2026-12) ===")
    print(hdr)
    print(sep)
    box_l = {p: load_box_coin(p, s) for p, s in PAIRS_12}
    for lbl, kw in [
        ("Control: v40 FULL (as-is)", dict()),
        ("+ Rule A: 1D Ext>2.5 ATR -> NEUTRAL", dict(rule_a_ext_override=2.5)),
        ("+ Rule B: 2-SL Cooldown (5d)", dict(rule_b_cd_days=5)),
        ("+ Rule C: Wyckoff Vol >= 1.25x on Brk", dict(rule_c_vol_mult=1.25)),
        ("Combo A(2.5) + B(5d) + C(1.25x)", dict(rule_a_ext_override=2.5, rule_b_cd_days=5, rule_c_vol_mult=1.25)),
    ]:
        print_row(lbl, sim_box_v40(box_l, **kw))

    print(f"\nCompleted in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
