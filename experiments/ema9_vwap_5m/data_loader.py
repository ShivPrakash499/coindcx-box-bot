"""
Self-contained historical 5m OHLCV fetcher, validator, and Parquet cache
for B-BTC_USDT, B-ETH_USDT, and B-SOL_USDT. Zero imports from existing repo modules.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests

from .config import DataConfig

COINDCX_CANDLESTICKS_URL = "https://public.coindcx.com/market_data/candlesticks"
BINANCE_FAPI_KLINES_URL = "https://fapi.binance.com/fapi/v1/klines"
BAR_MS = 5 * 60 * 1000  # 300,000 ms


def _pair_to_binance_symbol(pair: str) -> str:
    return pair.replace("B-", "").replace("I-", "").replace("_", "").upper()


def _request_with_backoff(
    session: requests.Session,
    url: str,
    params: dict[str, Any],
    max_retries: int = 5,
    base_pause: float = 0.15,
    timeout: int = 15,
) -> requests.Response | None:
    for attempt in range(max_retries):
        try:
            resp = session.get(url, params=params, timeout=timeout)
            if resp.status_code == 200:
                return resp
            if resp.status_code in (429, 418, 500, 502, 503, 504):
                sleep_s = min(12.0, (2.0 ** attempt) * max(0.4, base_pause * 2.0))
                time.sleep(sleep_s)
                continue
            return resp
        except requests.RequestException:
            sleep_s = min(12.0, (2.0 ** attempt) * 0.5)
            time.sleep(sleep_s)
    return None


def _fetch_coindcx_chunk(
    pair: str,
    from_sec: int,
    to_sec: int,
    cfg: DataConfig,
) -> list[dict[str, Any]]:
    session = requests.Session()
    resp = _request_with_backoff(
        session,
        COINDCX_CANDLESTICKS_URL,
        params={
            "pair": pair,
            "from": int(from_sec),
            "to": int(to_sec),
            "resolution": str(cfg.interval_minutes),
            "pcode": "f",
        },
        max_retries=cfg.max_retries,
        base_pause=cfg.request_pause_sec,
    )
    time.sleep(cfg.request_pause_sec)
    if resp is None or resp.status_code != 200:
        return []
    try:
        payload = resp.json()
        data = payload.get("data", []) if isinstance(payload, dict) else []
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _fetch_coindcx_range(pair: str, start_sec: int, end_sec: int, cfg: DataConfig) -> pd.DataFrame:
    chunk_span_sec = cfg.coindcx_batch_bars * cfg.interval_minutes * 60
    windows: list[tuple[int, int]] = []
    cur_end = int(end_sec)
    while cur_end > start_sec:
        cur_start = max(int(start_sec), cur_end - chunk_span_sec)
        windows.append((cur_start, cur_end))
        cur_end = cur_start

    rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, cfg.max_workers)) as pool:
        futs = {
            pool.submit(_fetch_coindcx_chunk, pair, w_start, w_end, cfg): (w_start, w_end)
            for (w_start, w_end) in windows
        }
        for fut in as_completed(futs):
            chunk = fut.result()
            if chunk:
                rows.extend(chunk)

    if not rows:
        return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])

    df = pd.DataFrame(rows)
    if "time" in df.columns:
        df = df.rename(columns={"time": "timestamp"})
    for col in ("timestamp", "open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["timestamp", "open", "high", "low", "close", "volume"])
    if not df.empty and df["timestamp"].iloc[0] < 1e11:
        df["timestamp"] = df["timestamp"] * 1000
    df["timestamp"] = df["timestamp"].astype("int64")
    return df[["timestamp", "open", "high", "low", "close", "volume"]]


def _fetch_binance_fapi_chunk(
    symbol: str,
    start_ms: int,
    end_ms: int,
    cfg: DataConfig,
) -> list[list[Any]]:
    session = requests.Session()
    resp = _request_with_backoff(
        session,
        BINANCE_FAPI_KLINES_URL,
        params={
            "symbol": symbol,
            "interval": cfg.interval,
            "startTime": int(start_ms),
            "endTime": int(end_ms),
            "limit": cfg.binance_batch_bars,
        },
        max_retries=cfg.max_retries,
        base_pause=cfg.request_pause_sec,
    )
    time.sleep(cfg.request_pause_sec)
    if resp is None or resp.status_code != 200:
        return []
    try:
        data = resp.json()
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _fetch_binance_fapi_range(pair: str, start_sec: int, end_sec: int, cfg: DataConfig) -> pd.DataFrame:
    symbol = _pair_to_binance_symbol(pair)
    chunk_span_ms = (cfg.binance_batch_bars - 10) * BAR_MS
    start_ms = int(start_sec) * 1000
    end_ms = int(end_sec) * 1000
    windows: list[tuple[int, int]] = []
    cur = start_ms
    while cur < end_ms:
        nxt = min(end_ms, cur + chunk_span_ms)
        windows.append((cur, nxt))
        cur = nxt + BAR_MS

    rows: list[list[Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, cfg.max_workers)) as pool:
        futs = [pool.submit(_fetch_binance_fapi_chunk, symbol, w0, w1, cfg) for (w0, w1) in windows]
        for fut in as_completed(futs):
            chunk = fut.result()
            if chunk:
                rows.extend(chunk)

    if not rows:
        return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])

    df = pd.DataFrame(
        rows,
        columns=[
            "timestamp", "open", "high", "low", "close", "volume",
            "close_time", "quote_vol", "trades", "taker_base", "taker_quote", "ignore",
        ],
    )
    for col in ("timestamp", "open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["timestamp", "open", "high", "low", "close", "volume"])
    df["timestamp"] = df["timestamp"].astype("int64")
    return df[["timestamp", "open", "high", "low", "close", "volume"]]


def validate_and_clean_ohlcv(df: pd.DataFrame, pair: str, source: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    raw_count = len(df)
    if df.empty:
        return df, {
            "pair": pair,
            "source": source,
            "raw_rows": 0,
            "clean_rows": 0,
            "duplicates_dropped": 0,
            "earliest_utc": None,
            "latest_utc": None,
            "coverage_days": 0.0,
            "gap_count": 0,
            "missing_bars_total": 0,
            "largest_gap_minutes": 0,
            "sample_gaps": [],
        }

    clean = df.copy()
    clean["timestamp"] = clean["timestamp"].astype("int64")
    for col in ("open", "high", "low", "close", "volume"):
        clean[col] = clean[col].astype("float64")
    clean = clean.sort_values("timestamp", kind="mergesort")
    clean = clean.drop_duplicates(subset=["timestamp"], keep="last").reset_index(drop=True)
    dups = raw_count - len(clean)

    ts = clean["timestamp"].to_numpy(dtype=np.int64)
    diffs = np.diff(ts)
    gap_indices = np.where(diffs > BAR_MS)[0]
    missing_bars_each = ((diffs[gap_indices] // BAR_MS) - 1) if len(gap_indices) > 0 else np.array([], dtype=np.int64)
    sample_gaps = []
    for idx_pos in gap_indices[:10]:
        t0 = datetime.fromtimestamp(int(ts[idx_pos]) / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        t1 = datetime.fromtimestamp(int(ts[idx_pos + 1]) / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        miss_n = int((diffs[idx_pos] // BAR_MS) - 1)
        sample_gaps.append({"from": t0, "to": t1, "missing_bars": miss_n})

    earliest_ms = int(ts[0])
    latest_ms = int(ts[-1])
    coverage_days = round((latest_ms - earliest_ms) / (1000.0 * 86400.0), 2)
    meta = {
        "pair": pair,
        "source": source,
        "raw_rows": int(raw_count),
        "clean_rows": int(len(clean)),
        "duplicates_dropped": int(dups),
        "earliest_utc": datetime.fromtimestamp(earliest_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "latest_utc": datetime.fromtimestamp(latest_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "coverage_days": coverage_days,
        "gap_count": int(len(gap_indices)),
        "missing_bars_total": int(missing_bars_each.sum()) if len(missing_bars_each) else 0,
        "largest_gap_minutes": int(diffs[gap_indices].max() // 60000) if len(gap_indices) else 0,
        "sample_gaps": sample_gaps,
    }
    return clean, meta


def load_or_fetch_symbol(
    pair: str,
    cfg: DataConfig = DataConfig(),
    force_refresh: bool = False,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    parquet_path = cfg.data_dir / f"{pair}_{cfg.interval}.parquet"
    meta_path = cfg.data_dir / f"{pair}_{cfg.interval}_meta.json"

    if parquet_path.exists() and not force_refresh:
        df = pd.read_parquet(parquet_path)
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        else:
            df, meta = validate_and_clean_ohlcv(df, pair, source="cached_parquet")
        return df, meta

    end_sec = int(time.time())
    # Align end_sec to last completed 5m candle
    end_sec = (end_sec // 300) * 300
    start_sec = end_sec - int(cfg.years * 365 * 86400)

    print(f"[DataLoader] Fetching {cfg.years}y of {cfg.interval} candles for {pair} from CoinDCX Futures...")
    t0 = time.time()
    raw_dcx = _fetch_coindcx_range(pair, start_sec, end_sec, cfg)
    df, meta = validate_and_clean_ohlcv(raw_dcx, pair, source="coindcx_futures")

    min_days = cfg.min_required_years * 365.0 - 5.0
    if meta["coverage_days"] < min_days:
        print(
            f"[DataLoader] WARNING: CoinDCX returned only {meta['coverage_days']} days "
            f"(earliest={meta['earliest_utc']}) for {pair} (< {cfg.min_required_years}y). "
            f"Backfilling from Binance Futures public klines..."
        )
        raw_bin = _fetch_binance_fapi_range(pair, start_sec, end_sec, cfg)
        combined = pd.concat([raw_bin, raw_dcx], ignore_index=True) if not raw_dcx.empty else raw_bin
        df, meta = validate_and_clean_ohlcv(
            combined,
            pair,
            source="coindcx_futures+binance_fapi_fallback" if not raw_dcx.empty else "binance_fapi_fallback",
        )
        meta["coindcx_fallback_triggered"] = True
    else:
        meta["coindcx_fallback_triggered"] = False

    df.to_parquet(parquet_path, index=False, compression="snappy")
    meta["fetch_seconds"] = round(time.time() - t0, 2)
    meta["parquet_path"] = str(parquet_path)
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(
        f"[DataLoader] Saved {pair}: {meta['clean_rows']:,} bars "
        f"({meta['earliest_utc']} -> {meta['latest_utc']}, {meta['coverage_days']}d, "
        f"gaps={meta['gap_count']}, missing_bars={meta['missing_bars_total']}, {meta['fetch_seconds']}s)"
    )
    return df, meta


def load_all_symbols(
    cfg: DataConfig = DataConfig(),
    force_refresh: bool = False,
) -> tuple[dict[str, pd.DataFrame], dict[str, dict[str, Any]]]:
    datasets: dict[str, pd.DataFrame] = {}
    metadata: dict[str, dict[str, Any]] = {}
    for pair in cfg.symbols:
        df, meta = load_or_fetch_symbol(pair, cfg=cfg, force_refresh=force_refresh)
        datasets[pair] = df
        metadata[pair] = meta
    summary_path = cfg.data_dir / "integrity_report.json"
    summary_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return datasets, metadata
